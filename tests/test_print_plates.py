"""
test_print_plates.py

The whole map in one Bambu Studio project: its colours
(``LIB_map_colours``), its plates (``LIB_print_plates``) and the run that
writes it (``LIB_print_all``).
"""

import json
import re
import zipfile
from itertools import combinations

import numpy as np
import pytest
import trimesh
from shapely import affinity
from shapely.geometry import Point, box
from shapely.ops import unary_union

from lib import LIB_print_plates as PP
from lib.LIB_border_bar import BarResult
from lib.LIB_border_plan import PrintGroup
from lib.LIB_map_colours import colour_map, neighbours
from lib.LIB_nesting import footprint
from lib.LIB_print_all import EVERYTHING_NAME, print_all
from lib.LIB_print_group import GroupPart
from lib.LIB_threemf import plate_corners
from test_print_all import A, B, RES, TERRAIN, dem, defined   # noqa: F401

HELD = ["#057748", "#161616", "#AF7933", "#FFF144"]
SETTINGS = {"filament_colour": HELD,
            "printable_area": ["0x0", "256x0", "256x256", "0x256"]}


def pair(a, b):
    return frozenset((a, b))


def slab(width, depth, height=3.0):
    mesh = trimesh.creation.box((width, depth, height))
    mesh.apply_translation((width / 2, depth / 2, height / 2))
    return mesh


class TestNeighbours:
    GRID = {"NW": box(0, 11, 10, 21), "NE": box(11, 11, 21, 21),
            "SW": box(0, 0, 10, 10), "SE": box(11, 0, 21, 10),
            "far": box(50, 0, 60, 10)}

    def test_sides_are_borders_and_diagonals_corners(self):
        borders, corners = neighbours(self.GRID, 1.1)
        assert borders == {pair("NW", "NE"), pair("SW", "SE"),
                           pair("NW", "SW"), pair("NE", "SE")}
        assert corners == {pair("NW", "SE"), pair("NE", "SW")}


class TestColourMap:
    def test_no_neighbours_match(self):
        names = "abcdefgh"
        ring = {pair(x, y) for x, y in zip(names, names[1:] + names[0])}
        spokes = {pair("hub", n) for n in names}
        answer = colour_map([*names, "hub"], ring | spokes)
        assert set(answer) == {*names, "hub"}
        assert all(answer[a] != answer[b] for a, b in map(tuple, ring | spokes))

    def test_a_map_needing_four_says_no_to_three(self):
        all_touch = {pair(a, b) for a, b in combinations("abcd", 2)}
        assert colour_map("abcd", all_touch, colours=3) is None
        assert len(set(colour_map("abcd", all_touch).values())) == 4

    def test_a_corner_is_kept_apart_only_if_it_can_be(self):
        ring = {pair(*p) for p in ("ab", "bc", "cd", "da")}
        corner = {pair("a", "c")}
        three = colour_map("abcd", ring, corner, 3)
        assert three["a"] != three["c"]
        two = colour_map("abcd", ring, corner, 2)
        assert two["a"] == two["c"] and two["a"] != two["b"]

    def test_the_same_map_comes_out_the_same(self):
        edges = {pair(*p) for p in ("ab", "bc", "ca", "cd", "de")}
        assert colour_map("abcde", edges) == colour_map("abcde", edges)


class TestFilaments:
    TRIANGLE = {pair(a, b) for a, b in combinations("abc", 2)}

    def test_the_bar_has_the_darkest_and_the_map_the_rest(self):
        f = PP.choose_filaments("abc", self.TRIANGLE, set(), HELD, True)
        assert f.bar == 2 and not f.shares
        assert set(f.provinces.values()) == {1, 3, 4}
        assert f.colours == dict(enumerate(HELD, start=1))   # left as loaded

    def test_four_colours_on_four_filaments_share_with_the_bar(self):
        edges = {pair(a, b) for a, b in combinations("abcd", 2)}
        f = PP.choose_filaments("abcd", edges, set(), HELD, True)
        assert f.shares and set(f.provinces.values()) == {1, 2, 3, 4}
        five = PP.choose_filaments("abcd", edges, set(), [*HELD, "#FFFFFF"], True)
        assert not five.shares and five.bar == 2
        assert set(five.provinces.values()) == {1, 3, 4, 5}

    def test_filaments_that_look_alike_are_given_colours(self):
        f = PP.choose_filaments("abc", self.TRIANGLE, set(), ["#FFFFFF"] * 4, True)
        assert len(set(f.colours.values())) == 4
        assert f.bar not in f.provinces.values()

    def test_too_few_filaments_is_said(self):
        with pytest.raises(ValueError, match="at least four"):
            PP.choose_filaments("abc", self.TRIANGLE, set(), HELD[:2], True)


def test_plates_lie_as_bambu_studio_draws_them():
    assert plate_corners(1, (256, 256)) == [(0, 0)]
    corners = plate_corners(5, (250, 200))              # three to a row
    assert corners[2] == (600, 0) and corners[3] == (0, -240)


def read(path):
    """The plates of a written file: name -> (names, filaments, box) per
    object, the box measured on the plate."""
    with zipfile.ZipFile(path) as package:
        assert package.testzip() is None
        files = {n: package.read(n).decode("utf-8") for n in package.namelist()}
    model = files["3D/3dmodel.model"]
    config = files["Metadata/model_settings.config"]
    meshes, wanted = {}, files["3D/_rels/3dmodel.model.rels"]
    for name, text in files.items():
        if not name.startswith("3D/Objects/"):
            continue
        assert f'"/{name}"' in wanted
        for number, body in re.findall(
                r'<object id="(\d+)".*?>(.*?)</object>', text, re.S):
            assert number not in meshes                 # ids are never reused
            meshes[number] = np.array([[float(v) for v in xyz] for xyz in re.findall(
                r'<vertex x="(\S+)" y="(\S+)" z="(\S+)"/>', body)])
    held = {o: re.findall(r'objectid="(\d+)"', body) for o, body in re.findall(
        r'<object id="(\d+)"[^>]*>\s*<components>(.*?)</components>', model, re.S)}
    lies = {o: np.array([float(v) for v in t.split()]).reshape(4, 3)
            for o, t in re.findall(r'<item objectid="(\d+)".*?transform="(.*?)"', model)}
    parts = dict(re.findall(r'<part id="(\d+)".*?key="extruder" value="(\d+)"',
                            config, re.S))
    names = dict(re.findall(r'<object id="(\d+)">\s*<metadata key="name" '
                            r'value="(.*?)"', config))
    plates = re.findall(r"<plate>(.*?)</plate>", config, re.S)
    corners, out = plate_corners(len(plates), (256, 256)), {}
    for text, corner in zip(plates, corners):
        found = []
        for o in re.findall(r'key="object_id" value="(\d+)"', text):
            points = np.vstack([meshes[m] for m in held[o]])
            laid = points @ lies[o][:3] + lies[o][3] - (*corner, 0)
            found.append((names[o], [int(parts[m]) for m in held[o]],
                          (laid.min(axis=0), laid.max(axis=0))))
        out[re.search(r'plater_name" value="(.*?)"', text)[1]] = found
    return out, json.loads(files["Metadata/project_settings.config"])


def on_the_bed(low, high, margin=10.0):
    return min(low[:2]) >= margin - 1e-3 and max(high[:2]) <= 256 - margin + 1e-3 \
        and abs(low[2]) < 1e-3


def lies(placed):
    """The bed a :class:`PlateObject` covers where it lies."""
    covered = unary_union([footprint(p.mesh) for p in placed.parts])
    return affinity.translate(
        affinity.rotate(covered, -placed.angle_deg, origin=(0, 0)),
        *placed.shift[:2])


class TestPackingTheBar:
    """Pieces lie in each other's open space, not in rows of rectangles."""

    BED, USABLE = (256.0, 256.0), 236.0

    @staticmethod
    def _corner(size, width=4):
        """An L of bar: two arms, nearly all of the square round it empty."""
        shape = box(0, 0, size, width).union(box(0, 0, width, size))
        return trimesh.creation.extrude_polygon(shape, 2.0)

    def _pack(self, meshes, reserved=None):
        return PP.pack([(str(i), [PP.Part("p", m)])
                        for i, m in enumerate(meshes)],
                       self.BED, self.USABLE, reserved)

    def test_corners_nest(self):
        """In rows each of these has a plate to itself."""
        plates = self._pack([self._corner(s) for s in (230, 200, 170, 140)])
        assert [len(p.objects) for p in plates] == [4]

    def test_a_piece_goes_inside_a_ring(self):
        ring = trimesh.creation.extrude_polygon(
            box(0, 0, 230, 230).difference(box(4, 4, 226, 226)), 2.0)
        plates = self._pack([ring, slab(200, 40)])
        assert [len(p.objects) for p in plates] == [2]

    def test_the_gap_is_kept_and_nothing_leaves_the_bed(self):
        area = (0.0, 0.0, 18.0, 28.0)
        plates = self._pack([self._corner(s) for s in (230, 200, 170, 90)]
                            + [slab(120, 30), slab(61, 7)], area)
        assert sum(len(p.objects) for p in plates) == 6
        for plate in plates:
            on = [lies(o) for o in plate.objects]
            assert all(a.distance(b) >= PP.PIECE_GAP_MM - 1e-6
                       for a, b in combinations(on, 2))
            for shape in on:
                assert box(10, 10, 246, 246).buffer(1e-6).covers(shape)
                assert not shape.intersects(box(*area))

    def test_the_same_pieces_lie_the_same(self):
        meshes = [self._corner(s) for s in (230, 200, 90)]
        one, two = self._pack(meshes), self._pack(meshes)
        assert [[(o.name, o.angle_deg, o.shift) for o in p.objects] for p in one] \
            == [[(o.name, o.angle_deg, o.shift) for o in p.objects] for p in two]

    def test_one_alone_is_in_the_middle(self):
        (plate,) = self._pack([slab(60, 20)])
        assert lies(plate.objects[0]).centroid.distance(Point(128, 128)) < 1e-6

    def test_no_pieces(self):
        assert self._pack([]) == []


class TestWriteEverything:
    @pytest.fixture
    def written(self, tmp_path):
        shapes = {n: box(i * 100, 0, i * 100 + 98, 98) for i, n in enumerate("abc")}
        solids = {n: GroupPart(n, slab(98, 98), (i * 100.0, 0.0))
                  for i, n in enumerate("abc")}
        # Longer than the bed is wide, so it only goes on corner to corner.
        bar = BarResult(pieces=[slab(290, 4), slab(60, 20), slab(60, 20)],
                        provinces=["a", "b", "c"], origin_m=(98.0, 0.0),
                        groups={0: slab(2, 98)}, mpm=1.0)
        path = tmp_path / EVERYTHING_NAME
        result = PP.write_everything(
            path, "Map", shapes, solids, [PrintGroup("Pair", ("a", "b"))], bar,
            reach_mm=2.0, mpm=1.0, margin_mm=10.0, project_settings=SETTINGS)
        return result, *read(path)

    def test_a_plate_each_with_a_group_on_one(self, written):
        result, plates, _ = written
        assert list(plates)[:2] == ["Pair", "c"]
        assert result.plates == len(plates)
        assert len(plates["Pair"][0][1]) == 3           # a, b and their bar

    def test_everything_lies_on_its_bed(self, written):
        _, plates, _ = written
        for objects in plates.values():
            for name, _, (low, high) in objects:
                assert on_the_bed(low, high), name

    def test_bar_pieces_share_a_plate_and_do_not_overlap(self, written):
        _, plates, _ = written
        bars = [objects for name, objects in plates.items() if "Borders" in name]
        assert sum(map(len, bars)) == 3 and max(map(len, bars)) > 1
        for objects in bars:
            assert len({name for name, _, _ in objects}) == len(objects)

    def test_bar_pieces_keep_out_of_the_printers_own_corner(self):
        corner = {"bed_exclude_area": ["0x0", "18x0", "18x28", "0x28"]}
        area = PP.reserved_area(corner, (256, 256))
        assert area == (0, 0, 18, 28)
        for sizes in ([(60, 20)] * 5, [(225, 60), (225, 60)], [(100, 200)] * 3,
                      [(236, 236), (30, 10)]):
            items = [(str(i), [PP.Part("p", slab(*size))])
                     for i, size in enumerate(sizes)]
            plates = PP.pack(items, (256.0, 256.0), 236.0, area)
            assert sum(len(p.objects) for p in plates) == len(sizes)
            for plate in plates:
                taken = [lies(o) for o in plate.objects]
                assert not any(a.intersects(b) for a, b in combinations(taken, 2))
                assert all(box(10, 10, 246, 246).buffer(1e-6).covers(t)
                           for t in taken)
                if sizes[int(plate.objects[0].name)] != (236, 236):
                    assert not any(t.intersects(box(*area)) for t in taken)

    @pytest.mark.parametrize("area", [None, ["0x0"], [], ["0x0", "256x256"]])
    def test_a_printer_that_keeps_nothing(self, area):
        assert PP.reserved_area({"bed_exclude_area": area}, (256, 256)) is None

    def test_neighbours_and_the_bar_differ(self, written):
        _, plates, settings = written
        a, b, bar = plates["Pair"][0][1]
        c = plates["c"][0][1][0]
        assert len({a, b, bar}) == 3 and c not in (b, bar)
        assert all(f == [bar] for name, objects in plates.items()
                   if "Borders" in name for _, f, _ in objects)
        assert settings["filament_colour"] == HELD

    def test_a_group_keeps_its_parts_together(self, written):
        _, plates, _ = written
        _, _, (low, high) = plates["Pair"][0]
        assert high[0] - low[0] == pytest.approx(198)     # a, gap, b

    def test_it_needs_bambu_settings(self, tmp_path):
        with pytest.raises(ValueError, match="saved in Bambu"):
            PP.write_everything(tmp_path / "x.3mf", "Map", {}, {}, [], None,
                                reach_mm=2, mpm=1, margin_mm=0,
                                project_settings=None)


def islands(*places):
    """One mesh of slabs, each ``(x, y, width, depth)``."""
    out = []
    for x, y, width, depth in places:
        out.append(slab(width, depth))
        out[-1].apply_translation((x, y, 0))
    return trimesh.util.concatenate(out)


class TestPartIslands:
    BED = (256.0, 256.0)

    def parted(self, mesh, reserved=None):
        return PP.part_islands(mesh, self.BED, 236.0, reserved)

    def test_one_that_fits_is_left_whole(self):
        mesh = islands((0, 0, 100, 100), (120, 0, 50, 50))
        assert self.parted(mesh) == [mesh]

    def test_land_is_never_cut(self):
        mesh = islands((0, 0, 300, 200))
        assert self.parted(mesh) == [mesh]

    def test_islands_go_on_the_fewest_plates_in_their_places(self):
        # Like Nunavut: three that fit alone, and two of them together.
        mesh = islands((0, 0, 160, 150), (170, 40, 70, 100), (90, 170, 98, 100),
                       (165, 10, 3, 3))
        parts = self.parted(mesh)
        assert len(parts) == 2
        assert sum(len(p.faces) for p in parts) == len(mesh.faces)
        assert sum(p.volume for p in parts) == pytest.approx(mesh.volume)
        before = {tuple(v) for v in np.round(mesh.vertices, 6)}
        for p in parts:
            assert PP.bed_turn(p.vertices, 236.0) is not None
            assert {tuple(v) for v in np.round(p.vertices, 6)} <= before

    def test_the_cut_goes_through_the_widest_water(self):
        parts = self.parted(islands((0, 0, 100, 100), (105, 0, 100, 100),
                                    (260, 0, 100, 100)))
        assert [len(p.split()) for p in parts] == [2, 1]

    def test_an_island_too_big_does_not_keep_the_rest(self):
        parts = self.parted(islands((0, 0, 300, 230), (0, 240, 50, 50)))
        assert [len(p.split()) for p in parts] == [1, 1]

    def test_islands_keep_out_of_the_printers_own_corner(self):
        mesh = islands((0, 0, 110, 236), (126, 0, 110, 236))
        assert len(self.parted(mesh)) == 1
        assert len(self.parted(mesh, (0, 0, 18, 28))) == 2

    def test_the_plates_of_a_parted_province(self, tmp_path):
        shapes = {"a": box(0, 0, 300, 100), "b": box(302, 0, 400, 98)}
        solids = {"a": GroupPart("a", islands((0, 0, 140, 100), (160, 0, 140, 100)),
                                 (0.0, 0.0)),
                  "b": GroupPart("b", slab(98, 98), (302.0, 0.0))}
        path = tmp_path / EVERYTHING_NAME
        result = PP.write_everything(
            path, "Map", shapes, solids, [], None, reach_mm=2.0, mpm=1.0,
            margin_mm=10.0, project_settings=SETTINGS)
        plates, _ = read(path)
        assert list(plates) == ["a 1", "a 2", "b"]
        assert result.parted == {"a": 2} and not result.too_big
        assert plates["a 1"][0][1] == plates["a 2"][0][1] != plates["b"][0][1]
        for objects in plates.values():
            assert all(on_the_bed(*spot) for _, _, spot in objects)

    def test_one_still_too_big_is_said(self, tmp_path):
        result = PP.write_everything(
            tmp_path / "x.3mf", "Map", {"a": box(0, 0, 300, 230)},
            {"a": GroupPart("a", islands((0, 0, 300, 230)), (0.0, 0.0))}, [],
            None, reach_mm=2.0, mpm=1.0, margin_mm=10.0,
            project_settings=SETTINGS)
        assert result.too_big == ["a"] and not result.parted


class TestProcessAll:
    def run(self, dem, out, definition, tmp_path, **kw):          # noqa: F811
        return print_all(dem, out, kw.pop("provinces", dict(definition.targets)),
                         tmp_path / "work", definition=definition, res_m=RES,
                         terrain=TERRAIN, bambu_settings=SETTINGS, **kw)

    def test_it_is_written_beside_the_stls(self, dem, defined, tmp_path):  # noqa: F811
        out = tmp_path / "out"
        report = self.run(dem, out, defined, tmp_path, single_3mf=True)
        assert (out / "A.stl").exists() and (out / "B.stl").exists()
        assert out / EVERYTHING_NAME in report.written
        plates, _ = read(out / EVERYTHING_NAME)
        assert list(plates)[:2] == ["A", "B"]
        assert plates["A"][0][1] != plates["B"][0][1]
        assert sum(len(o) for n, o in plates.items() if "Borders" in n) \
            == len(report.bar_paths)
        # Not asked for the next time, so the old one goes with its map.
        again = self.run(dem, out, defined, tmp_path)
        assert again.everything is None and not again.set_aside
        assert not (out / EVERYTHING_NAME).exists()

    def test_a_map_with_a_piece_missing_is_not_written(self, dem, defined, tmp_path):  # noqa: F811
        out = tmp_path / "out"
        out.mkdir()
        (out / EVERYTHING_NAME).write_text("old")
        far = box(0, 0, 10_000, 10_000)                  # nowhere near the DEM
        report = self.run(dem, out, defined, tmp_path, single_3mf=True,
                          provinces={"A": A, "far": far})
        assert "far" in report.everything.error
        assert not (out / EVERYTHING_NAME).exists()
        assert [p.name for p in report.set_aside] == [EVERYTHING_NAME]
