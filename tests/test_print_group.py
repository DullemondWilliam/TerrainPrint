"""
test_print_group.py

Print groups: provinces printed together as one multi-colour model -- which
pieces of the bar are fused in with them (LIB_border_plan), how those are
built (LIB_border_bar), how Process All writes a group (LIB_print_all,
LIB_print_group), and the Bambu Studio 3MF it is written as (LIB_threemf).

The map: West and East are a group, touching along a seam; North, printed
on its own, lies along both; the Isle, in the group, touches nothing; South
is not printed. A split just below the North corridor parts the seam from
the frontier with North.

Run with:  ./.venv/Scripts/python.exe -m pytest tests/test_print_group.py -v
"""

import json
import re
import zipfile
from dataclasses import replace

import numpy as np
import pytest
import rasterio
import trimesh
from affine import Affine
from shapely.affinity import affine_transform
from shapely.geometry import LineString, Polygon, box
from shapely.ops import unary_union

from lib import LIB_border_plan as BP
from lib.LIB_border_bar import GROUP_OVERLAP_MM, bar_vertex_colours, build_bar
from lib.LIB_print_all import outputs, print_all
from lib.LIB_print_group import (BORDER_PART, GroupPart, _to_group,
                                 group_file_name, write_group)
from lib.LIB_terrain_stl import TerrainParams
from lib.LIB_threemf import Part, read_project_settings, write_bambu_3mf

X, Y, S = 6_000_000, 2_000_000, 200_000
TARGETS = {"West": box(X - S, Y, X, Y + S), "East": box(X, Y, X + S, Y + S),
           "North": box(X - S, Y + S, X + S, Y + 2 * S),
           "Isle": box(X + S + 50_000, Y + 50_000, X + S + 110_000,
                       Y + 90_000)}
SURROUNDING = {"South": box(X - S, Y - S, X + S, Y)}
#: Across the seam, 2.5 mm below the North corridor's edge at 1:8M.
SPLIT = LineString([(X - 30_000, Y + S - 20_000), (X + 30_000, Y + S - 20_000)])
GROUP = BP.PrintGroup("Pair", ("West", "East", "Isle"))
RES = 2000.0
TERRAIN = TerrainParams(expect_crs=None, z_exaggeration=50.0,
                        base_height_mm=3.0)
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


def to_mm(geom, origin, mpm):
    return affine_transform(geom, [1 / mpm, 0, 0, 1 / mpm,
                                   -origin[0] / mpm, -origin[1] / mpm])


@pytest.fixture(scope="module")
def base():
    return BP.define_borders(TARGETS, SURROUNDING, BP.BorderSettings())


@pytest.fixture
def defined(base):
    """The borders, split at the junction, with West, East and the Isle a
    group -- fresh for each test, which may change them."""
    return replace(base, lobes=list(base.lobes), splits=[SPLIT],
                   removed=[], groups=BP.check_groups([GROUP], base.targets))


def seam_and_frontier(d):
    """The index of the fused piece and of the loose one."""
    along = d.piece_provinces()
    fused = along.index(frozenset({"West", "East"}))
    return fused, 1 - fused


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


class TestWriteGroup:
    def test_parts_move_by_their_origins_in_print_mm(self):
        a = GroupPart("a", cube(0), (1000.0, 2000.0))
        b = GroupPart("b", cube(0), (9000.0, 2000.0))
        assert _to_group([a, b], mpm=8000.0) == (1000.0, 2000.0)
        assert b.mesh.bounds[0][0] - a.mesh.bounds[0][0] == pytest.approx(1.0)

    def test_a_filament_per_member_and_the_next_for_the_border(self, tmp_path):
        done = write_group(tmp_path / "g.3mf", "G",
                           [GroupPart("a", cube(0), (0.0, 0.0)),
                            GroupPart("b", cube(0), (80_000.0, 0.0))],
                           GroupPart("x", cube(0, height=1), (0.0, 0.0)),
                           8000.0, project_settings=SETTINGS)
        config = read(done.path, "Metadata/model_settings.config")
        assert re.findall(r'key="extruder" value="(\d+)"', config)[1:] == \
            ["1", "2", "3"]
        assert f'value="{BORDER_PART}"' in config
        assert done.extent_mm[:2] == pytest.approx((20.0, 10.0))
        assert done.filaments

    def test_without_bambu_settings_it_loads_on_one_filament(self, tmp_path):
        done = write_group(tmp_path / "g.3mf", "G",
                           [GroupPart("a", cube(0), (0.0, 0.0))], None, 8000.0)
        assert not done.filaments and not done.border
        assert "Application" not in read(done.path, "3D/3dmodel.model")

    def test_the_file_is_named_for_the_group(self):
        assert group_file_name("The Maritimes") == "group_The_Maritimes.3mf"


class TestGroupRules:
    @pytest.mark.parametrize("groups, says", [
        ([BP.PrintGroup("One", ("West",))], "two provinces or more"),
        ([BP.PrintGroup("Far", ("West", "Gone"))], "not a province printed"),
        ([BP.PrintGroup("A", ("West", "East")),
          BP.PrintGroup("B", ("East", "North"))], "East is already in A"),
        ([BP.PrintGroup("A", ("West", "East")),
          BP.PrintGroup("a", ("North", "Isle"))], "already a print group"),
        ([BP.PrintGroup(" ", ("West", "East"))], "needs a name"),
    ])
    def test_a_bad_group_is_refused_with_the_reason(self, groups, says):
        with pytest.raises(ValueError, match=says):
            BP.check_groups(groups, TARGETS)

    def test_a_seam_only_members_lie_along_is_fused(self, defined):
        fused, loose = seam_and_frontier(defined)
        flags = defined.group_flags()
        assert flags[fused] == 0 and flags[loose] is None
        assert not any(defined.straddle_flags())

    def test_unsplit_the_seam_straddles(self, defined):
        """One piece runs along North too, so nothing is fused -- and the
        seam that should have been is named."""
        defined.splits = []
        assert defined.group_flags() == [None]
        assert defined.straddle_flags() == [True]

    def test_the_fused_piece_loses_its_connectors(self, defined):
        fused, loose = seam_and_frontier(defined)
        held = defined.piece_lobes()
        assert held[fused] and held[loose]
        kept = set(map(id, defined.kept_lobes()))
        assert not any(id(lobe) in kept for lobe in held[fused])
        assert all(id(lobe) in kept for lobe in held[loose])

    def test_members_keep_the_pockets_of_loose_pieces(self, defined):
        fused, loose = seam_and_frontier(defined)
        loose_lobes = set(map(id, defined.piece_lobes()[loose]))
        pockets = defined.province_lobes("West")
        assert pockets and all(id(lobe) in loose_lobes for lobe in pockets)

    def test_a_fused_piece_is_never_bare(self, defined):
        fused, loose = seam_and_frontier(defined)
        defined.lobes = []
        bare = defined.bare_flags()
        assert not bare[fused] and bare[loose]

    def test_a_fused_piece_is_measured_with_its_group(self, defined):
        fused, _ = seam_and_frontier(defined)
        assert fused not in defined.too_big(bed_mm=20, margin_mm=0)
        assert defined.group_too_big(bed_mm=20, margin_mm=0) == [0]
        assert defined.group_too_big() == []

    def test_groups_survive_saving_and_loading(self, defined, tmp_path):
        BP.write_borders(defined, tmp_path)
        loaded = BP.read_borders(tmp_path)
        assert loaded.groups == [GROUP]
        assert loaded.group_flags() == defined.group_flags()

    def test_a_member_no_longer_printed_is_dropped_on_loading(self, defined,
                                                              tmp_path):
        BP.write_borders(defined, tmp_path)
        (tmp_path / BP.GROUPS_NAME).write_text(json.dumps(
            [{"name": "Pair", "members": ["West", "Gone"]},
             {"name": "Rest", "members": ["East", "Isle", "Gone"]}]),
            encoding="utf-8")
        assert BP.read_borders(tmp_path).groups == [
            BP.PrintGroup("Rest", ("East", "Isle"))]

    def test_no_groups_leaves_no_file(self, defined, tmp_path):
        BP.write_borders(defined, tmp_path)
        defined.groups = []
        BP.write_borders(defined, tmp_path)
        assert not (tmp_path / BP.GROUPS_NAME).exists()


class TestFusedBar:
    def test_fused_pieces_are_built_apart(self, defined):
        bar = build_bar(defined)
        assert list(bar.groups) == [0]
        assert len(bar.pieces) == 1                       # the loose one
        assert bar.lobes == len(defined.kept_lobes())
        assert bar.groups[0].is_watertight

    def test_it_reaches_under_the_members_and_nowhere_else(self, defined):
        fused, _ = seam_and_frontier(defined)
        bar = build_bar(defined)
        mpm = defined.settings.mpm
        piece = to_mm(defined.pieces()[fused], bar.origin_m, mpm)
        grown = footprint(bar.groups[0]).difference(piece)
        assert grown.area > 0
        assert piece.buffer(GROUP_OVERLAP_MM + 1e-3, join_style="mitre") \
            .contains(footprint(bar.groups[0]))
        north = to_mm(defined.targets["North"], bar.origin_m, mpm)
        assert grown.intersection(north).area < 1e-6

    def test_the_3d_view_colours_fused_pieces_apart(self, defined):
        bar = build_bar(defined)
        fit, big, group = (1, 1, 1, 1), (1, 0, 0, 1), (0, 0, 1, 1)
        colours = bar_vertex_colours(bar, fit, big, group)
        assert len(colours) == len(bar.mesh.vertices)
        assert tuple(colours[-1]) == group and tuple(colours[0]) == fit
        assert bar_vertex_colours(bar, fit, big) is None    # all one colour


@pytest.fixture(scope="module")
def dem(tmp_path_factory):
    path = tmp_path_factory.mktemp("dem") / "dem.tif"
    x0, y0 = X - S - 20_000, Y + 2 * S + 20_000
    cols = int((2 * S + 150_000) / RES)
    rows = int((3 * S + 40_000) / RES)
    data = np.tile(np.linspace(50, 900, cols, dtype="float32"), (rows, 1))
    with rasterio.open(path, "w", driver="GTiff", width=cols, height=rows,
                       count=1, dtype="float32", crs="EPSG:3347",
                       nodata=-32767.0, transform=Affine.translation(x0, y0)
                       @ Affine.scale(RES, -RES)) as ds:
        ds.write(data, 1)
    return path


@pytest.fixture(scope="module")
def printed(base, dem, tmp_path_factory):
    """Process All on the map, into a folder an earlier run left a member's
    STL and a dissolved group's model in."""
    d = replace(base, lobes=list(base.lobes), splits=[SPLIT], removed=[],
                groups=BP.check_groups([GROUP], base.targets))
    root = tmp_path_factory.mktemp("printed")
    out = root / "out"
    out.mkdir()
    for stale in ("West.stl", "West.frame.json", "group_Old.3mf"):
        (out / stale).write_text("old", encoding="utf-8")
    there = outputs(out, d.targets)
    report = print_all(dem, out, dict(d.targets), root / "work",
                       definition=d, res_m=RES, terrain=TERRAIN,
                       bambu_settings=SETTINGS)
    return d, out, report, there


class TestProcessAll:
    def test_it_asks_before_writing_over_a_group(self, printed):
        _, out, _, there = printed
        assert out / "group_Old.3mf" in there

    def test_members_go_in_the_group_and_nowhere_else(self, printed):
        _, out, report, _ = printed
        assert not report.failed and not report.bar_error
        assert (out / "group_Pair.3mf").exists()
        for member in GROUP.members:
            assert not (out / f"{member}.stl").exists(), member
        assert not (out / "West.frame.json").exists()
        assert (out / "North.stl").exists()
        assert len(report.bar_paths) == 1                 # the loose piece

    def test_a_dissolved_group_leaves_no_model(self, printed):
        _, out, _, _ = printed
        assert sorted(p.name for p in out.glob("group_*.3mf")) == \
            ["group_Pair.3mf"]

    def test_a_part_per_member_and_one_for_the_border(self, printed):
        _, out, report, _ = printed
        (group,) = report.groups
        assert group.members == GROUP.members and group.border
        assert group.filaments and group.bed_fits and not group.error
        path = out / "group_Pair.3mf"
        config = read(path, "Metadata/model_settings.config")
        assert re.findall(r'<metadata key="name" value="([^"]+)"/>', config) \
            == ["Pair", "West", "East", "Isle", BORDER_PART]
        assert all(m.is_watertight for m in meshes(path))
        assert {p.name: p.group for p in report.provinces} == {
            "West": "Pair", "East": "Pair", "North": "", "Isle": "Pair"}

    def test_members_are_pocketed_only_for_loose_pieces(self, printed):
        d, _, report, _ = printed
        pockets = {p.name: p.pockets for p in report.provinces}
        assert pockets["West"] == len(d.province_lobes("West")) > 0
        every = [lobe for lobe in d.lobes if lobe.intersects(d.targets["West"])]
        assert pockets["West"] < len(every)

    def test_the_members_lie_where_they_do_on_the_map(self, printed):
        d, _, report, _ = printed
        west, east = (footprint(p.mesh) for p in report.groups[0].parts[:2])
        gap = east.bounds[0] - west.bounds[2]            # the seam's corridor
        assert d.settings.width_mm <= gap <= d.settings.width_mm \
            + RES / d.settings.mpm + 1e-6

    def test_the_border_reaches_under_the_members_it_runs_between(self,
                                                                 printed):
        """Past the half pixel the solid stops short of the corridor by."""
        _, _, report, _ = printed
        half_pixel = 0.5 * RES / BP.BorderSettings().mpm
        assert report.group_overlap_mm > half_pixel
        west, east, isle, border = (footprint(p.mesh)
                                    for p in report.groups[0].parts)
        assert isle.intersection(border).is_empty
        reach = report.group_overlap_mm - half_pixel
        for land in (west, east):
            shared = land.intersection(border)
            # Along two sides of each box: the seam and the South frontier.
            assert 0 < shared.area <= 1.01 * reach * land.length / 2
