"""
test_print_group.py

A group of provinces as one multi-colour model (LIB_print_group), and the
Bambu Studio 3MF it is written as (LIB_threemf).
"""

import json
import re
import zipfile

import numpy as np
import pytest
import rasterio
import trimesh
from rasterio.transform import from_origin
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from lib.LIB_print_group import (BORDER_PART, OVERLAP_MM, GroupPart, _to_group,
                                 build_group, group_parts)
from lib.LIB_threemf import Part, read_project_settings, write_bambu_3mf

X, Y = 6_000_000, 2_000_000
SIZE = 200_000
SETTINGS = {"filament_colour": ["#000000", "#111111", "#222222", "#333333"],
            "printer_settings_id": "Some printer"}


def cube(x, size=10.0, height=5.0):
    mesh = trimesh.creation.box((size, size, height))
    mesh.apply_translation((x + size / 2, size / 2, height / 2))
    return mesh


def read(path, name):
    with zipfile.ZipFile(path) as package:
        return package.read(name).decode("utf-8")


def meshes(path):
    """The parts as trimeshes, in the order they were written."""
    xml = read(path, "3D/Objects/object_1.model")
    out = []
    for body in re.findall(r"<mesh>(.*?)</mesh>", xml, re.S):
        v = np.array(re.findall(r'x="([^"]+)" y="([^"]+)" z="([^"]+)"', body), float)
        f = np.array(re.findall(r'v1="(\d+)" v2="(\d+)" v3="(\d+)"', body), int)
        out.append(trimesh.Trimesh(v, f, process=False))
    return out


def footprint(mesh):
    down = mesh.face_normals[:, 2] < -0.5
    return unary_union([Polygon(t[:, :2]).buffer(0) for t in mesh.triangles[down]])


class TestThreeMF:
    @pytest.fixture
    def parts(self):
        return [Part("Left", cube(0), 1, "#C0392B"),
                Part("Right", cube(10, height=8), 2, "#2850E0")]

    def test_each_part_keeps_its_filament_and_name(self, tmp_path, parts):
        path = write_bambu_3mf(tmp_path / "a.3mf", parts, "Pair",
                               project_settings=SETTINGS)
        config = read(path, "Metadata/model_settings.config")
        assert re.findall(r'<part id="(\d+)"', config) == ["1", "2"]
        assert re.findall(r'key="extruder" value="(\d+)"', config) == ["1", "1", "2"]
        assert '<metadata key="name" value="Right"/>' in config

    def test_the_colours_go_on_the_borrowed_filaments(self, tmp_path, parts):
        path = write_bambu_3mf(tmp_path / "a.3mf", parts, "Pair",
                               project_settings=SETTINGS)
        settings = json.loads(read(path, "Metadata/project_settings.config"))
        assert settings["filament_colour"] == ["#C0392B", "#2850E0",
                                               "#222222", "#333333"]
        assert settings["printer_settings_id"] == "Some printer"
        assert SETTINGS["filament_colour"][0] == "#000000"     # not changed

    def test_with_settings_it_says_bambu_studio_wrote_it(self, tmp_path, parts):
        path = write_bambu_3mf(tmp_path / "a.3mf", parts, "Pair",
                               project_settings=SETTINGS)
        assert 'name="Application">BambuStudio' in read(path, "3D/3dmodel.model")

    def test_without_settings_it_is_plain_3mf(self, tmp_path, parts):
        """Claiming Bambu Studio without its settings crashes it on load."""
        path = write_bambu_3mf(tmp_path / "a.3mf", parts, "Pair")
        assert "Application" not in read(path, "3D/3dmodel.model")
        with zipfile.ZipFile(path) as package:
            assert "Metadata/project_settings.config" not in package.namelist()

    def test_the_parts_keep_their_places_and_sit_mid_bed(self, tmp_path, parts):
        path = write_bambu_3mf(tmp_path / "a.3mf", parts, "Pair", bed_mm=200)
        left, right = meshes(path)
        assert right.bounds[0][0] - left.bounds[0][0] == pytest.approx(10.0)
        item = re.search(r'<item [^>]*transform="([^"]+)"',
                         read(path, "3D/3dmodel.model")).group(1).split()
        assert [float(v) for v in item[9:]] == pytest.approx([90.0, 95.0, 0.0])

    def test_more_filaments_than_the_settings_have_is_refused(self, tmp_path):
        parts = [Part("Five", cube(0), 5)]
        with pytest.raises(ValueError, match="5 filaments"):
            write_bambu_3mf(tmp_path / "a.3mf", parts, "One",
                            project_settings=SETTINGS)

    def test_settings_are_read_from_a_bambu_project(self, tmp_path):
        project = tmp_path / "saved.3mf"
        with zipfile.ZipFile(project, "w") as package:
            package.writestr("Metadata/project_settings.config", json.dumps(SETTINGS))
        assert read_project_settings(project) == SETTINGS

    def test_a_project_with_no_settings_is_named(self, tmp_path):
        project = tmp_path / "bare.3mf"
        with zipfile.ZipFile(project, "w") as package:
            package.writestr("3D/3dmodel.model", "<model/>")
        with pytest.raises(ValueError, match="bare.3mf has no project settings"):
            read_project_settings(project)


class TestGroupFrame:
    def test_parts_move_by_their_origins_in_print_mm(self):
        a = GroupPart("a", cube(0), (1000.0, 2000.0))
        b = GroupPart("b", cube(0), (9000.0, 2000.0))
        assert _to_group([a, b], mpm=8000.0) == (1000.0, 2000.0)
        assert b.mesh.bounds[0][0] - a.mesh.bounds[0][0] == pytest.approx(1.0)


@pytest.fixture
def maps(tmp_path):
    """East and West touch; the Isle touches nothing; South is not printed."""
    tiff = tmp_path / "dem.tif"
    with rasterio.open(tiff, "w", driver="GTiff", width=600, height=600,
                       count=1, dtype="float32", crs="EPSG:3347",
                       transform=from_origin(X - 300_000, Y + 600_000,
                                             1_000, 1_000)) as ds:
        ds.write(np.full((600, 600), 400.0, dtype="float32"), 1)
    targets = {"East": box(X, Y, X + SIZE, Y + SIZE),
               "West": box(X - SIZE, Y, X, Y + SIZE),
               "Isle": box(X - 100_000, Y + 260_000, X - 40_000, Y + 300_000)}
    surrounding = {"South": box(X - SIZE, Y - SIZE, X + SIZE, Y)}
    return tiff, targets, surrounding


@pytest.fixture
def group(maps, tmp_path):
    tiff, targets, surrounding = maps
    return build_group(tiff, targets, surrounding, tmp_path / "work",
                       res_m=1_000)


class TestBuildGroup:
    def test_every_member_and_the_border_is_a_part(self, group):
        assert [p.name for p in group.parts] == ["East", "West", "Isle", BORDER_PART]
        assert all(p.mesh.is_watertight for p in group.parts)

    def test_the_border_reaches_under_the_members_it_runs_between(self, group):
        """A sliver of overlap, so the seam cannot open; never more."""
        border = footprint(group.border.mesh)
        for part in group.provinces:
            land = footprint(part.mesh)
            shared = land.intersection(border)
            if part.name == "Isle":
                assert shared.is_empty
                continue
            reach = shared.area / (land.length / 4)      # one side of a box
            assert 0 < reach <= OVERLAP_MM

    def test_without_overlap_a_grid_edge_stops_short(self, maps, tmp_path):
        """Why there is an overlap: half a pixel back from the corridor."""
        tiff, targets, surrounding = maps
        flush = build_group(tiff, targets, surrounding, tmp_path / "flush",
                            res_m=1_000, overlap_mm=0)
        border = footprint(flush.border.mesh)
        gap = footprint(flush.provinces[0].mesh).distance(border)
        assert gap == pytest.approx(500 / flush.mpm, rel=0.01)

    def test_the_members_lie_where_they_do_on_the_map(self, group):
        east, west = (footprint(p.mesh) for p in group.provinces[:2])
        gap = east.bounds[0] - west.bounds[2]          # the corridor between
        pixel = 1_000 / group.mpm
        assert 2.0 <= gap <= 2.0 + pixel + 1e-6        # borders.width_mm
        assert group.extent_mm[0] == pytest.approx(2 * SIZE / group.mpm, rel=0.02)

    def test_no_member_is_pocketed(self, group):
        """Printed together the parts fuse, so nothing has a dovetail."""
        for part in group.parts:
            mesh = part.mesh
            down = mesh.face_normals[:, 2] < -0.5     # a pocket's roof faces down
            assert np.allclose(mesh.triangles[down][:, :, 2], mesh.bounds[0][2])

    def test_it_writes_a_filament_per_member_and_one_for_the_border(
            self, group, tmp_path):
        parts = group_parts(group)
        assert [p.filament for p in parts] == [1, 2, 3, 4]
        path = write_bambu_3mf(tmp_path / "g.3mf", parts, "Group",
                               project_settings=SETTINGS)
        assert len(meshes(path)) == 4
