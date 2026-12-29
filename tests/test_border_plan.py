"""
test_border_plan.py

``lib.LIB_border_plan``: the Borders stage as data -- settings, Define, the
definition's answers (faults, pieces, what fits the bed), and Save / Load --
tested without the editor.

Run with:  ./.venv/Scripts/python.exe -m pytest tests/test_border_plan.py -v
"""

import json
from dataclasses import replace

import geopandas as gpd
import pytest
import shapely
from shapely.geometry import LineString, box

from lib import LIB_border_plan as BP
from lib.LIB_border_connectors import lobe_at

KM = 1000.0
MPM = BP.BorderSettings().mpm
A = box(7_000 * KM, 1_000 * KM, 7_400 * KM, 1_400 * KM)
B = box(7_400 * KM, 1_000 * KM, 7_800 * KM, 1_400 * KM)
C = box(7_000 * KM, 1_400 * KM, 7_800 * KM, 1_800 * KM)
FREE_A = (A.bounds[2] - 2 * MPM, A.bounds[1] + 25 * MPM)


@pytest.fixture(scope="module")
def defined():
    return BP.define_borders({"A": A, "B": B}, {"C": C}, BP.BorderSettings())


def _copy(defined, **changes):
    changes.setdefault("lobes", list(defined.lobes))
    return replace(defined, **changes)


def _seam_cut(y_km=1_200):
    """A split straight across the A/B corridor at ``y_km``."""
    half = BP.BorderSettings().width_mm * MPM / 2 + 0.01 * MPM
    return LineString([(7_400 * KM - half, y_km * KM),
                       (7_400 * KM + half, y_km * KM)])


class TestSettings:

    def test_the_shipped_values(self):
        s = BP.BorderSettings()
        assert s.width_mm > 0 and s.enclave_mm2 >= 0
        assert s.mpm == pytest.approx(s.scale / 1000.0)

    def test_files_and_overrides(self, tmp_path):
        local = tmp_path / "local.json"
        local.write_text(json.dumps({"borders": {"width_mm": 3.5}}))
        s = BP.load_border_settings(local, lobe_ratio=1.8)
        assert s.width_mm == 3.5 and s.lobe_ratio == 1.8


class TestDefine:

    def test_a_corridor_and_trimmed_provinces(self, defined):
        assert defined.border is not None and defined.border.is_valid
        assert set(defined.targets) == {"A", "B"}
        assert not defined.targets["A"].intersects(defined.targets["B"])
        for geom in defined.targets.values():
            assert defined.border.intersection(geom).area < 1.0

    def test_every_connector_it_places_is_valid(self, defined):
        assert defined.lobes and not any(defined.faults())

    def test_no_splits_to_start(self, defined):
        assert defined.splits == [] and len(defined.pieces()) == 1

    def test_needs_a_target(self):
        with pytest.raises(ValueError):
            BP.define_borders({}, {"C": C})

    def test_the_border_line_is_the_printed_provinces_shared_edge(self,
                                                                  defined):
        line = defined.border_line()
        assert line.length == pytest.approx(400 * KM, rel=0.01)


class TestFillingGaps:
    """Inlets where a border meets a broken coast are holes and notches in
    the bar; the narrow ones are filled (Victoria Island, NWT / Nunavut)."""

    def test_a_hole_is_filled(self):
        bar = box(0, 0, 20, 20).difference(box(9, 9, 10, 10))
        filled, area = BP._fill_gaps(bar, [], 1.6, 0.01)
        assert not filled.interiors and area == pytest.approx(1.0)

    def test_wide_water_is_left(self):
        bar = box(0, 0, 20, 20).difference(box(5, 5, 15, 15))
        filled, _ = BP._fill_gaps(bar, [], 1.6, 0.5)
        assert filled.equals(bar)

    def test_land_is_never_taken(self):
        land = box(9, 9, 10, 10)
        bar = box(0, 0, 20, 20).difference(land)
        filled, area = BP._fill_gaps(bar, [land, None], 1.6, 0.01)
        assert area == 0 and filled.intersection(land).area == 0


class TestFillingAnInlet:
    """Define on a border an inlet 1 mm wide all but cuts through: the bar
    there is a strand 0.2 mm wide until the inlet is filled."""

    @staticmethod
    def _defined(fill):
        x, y = A.bounds[2], A.bounds[1] + 25 * MPM
        inlet = box(A.bounds[0] - 1, y, x + 0.8 * MPM, y + MPM)
        return BP.define_borders(
            {"A": A.difference(inlet), "B": B.difference(inlet)}, {"C": C},
            BP.BorderSettings(gap_fill_mm=fill))

    @staticmethod
    def _solid_parts(d):
        """The parts of the bar left once every strand under two nozzle
        widths is gone."""
        thinned = d.border.buffer(-0.4 * MPM)
        return [part for part in getattr(thinned, "geoms", [thinned])
                if part.area > MPM ** 2]

    def test_unfilled_it_hangs_by_a_strand(self):
        d = self._defined(0.0)
        assert d.filled_mm2 == 0 and len(self._solid_parts(d)) == 2

    def test_filled_it_is_one_solid_bar(self):
        d = self._defined(1.6)
        assert d.filled_mm2 > 0 and len(self._solid_parts(d)) == 1

    def test_the_provinces_keep_their_land(self):
        filled, bare = self._defined(1.6), self._defined(0.0)
        for name, geom in filled.targets.items():
            assert geom.equals(bare.targets[name])
            assert filled.border.intersection(geom).area < 1.0


class TestBridgingGaps:
    """A province and a surrounding region from different datasets never
    quite meet (Quebec and the US states); the corridor bridges the gap so
    the connectors have the province's edge to key into."""

    @staticmethod
    def _apart(gap_km, ratio=None):
        north = box(7_000 * KM, 1_400 * KM + gap_km * KM,
                    7_800 * KM, 1_800 * KM)
        s = BP.BorderSettings() if ratio is None             else BP.BorderSettings(bridge_gap_ratio=ratio)
        return BP.define_borders({"A": A, "B": B}, {"C": north}, s)

    @staticmethod
    def _against(d, name):
        """How much of a province's north edge the corridor runs against."""
        top = d.targets[name].bounds[3]
        edge = d.targets[name].boundary.intersection(
            box(0, top - 1, 1e8, top + 1))
        return edge.intersection(d.border.buffer(1.0)).length / edge.length

    def test_by_default_half_the_corridor_width(self):
        assert BP.BorderSettings().bridge_gap_ratio == 0.5

    def test_a_gap_is_bridged(self):
        d = self._apart(3)                       # 3 km; half the width is 8
        assert self._against(d, "A") == pytest.approx(1.0, abs=0.02)
        assert any(lobe.intersects(d.targets["A"]) and
                   lobe.distance(box(0, 1_399 * KM, 1e8, 1e8)) < 20 * KM
                   for lobe in d.lobes)

    def test_without_bridging_the_bar_never_reaches(self):
        d = self._apart(3, ratio=0.0)
        assert self._against(d, "A") < 0.05

    def test_a_gap_wider_than_the_limit_is_left(self):
        d = self._apart(12)                      # wider than 8 km
        assert self._against(d, "A") < 0.05
        assert self._apart(12, ratio=1.0) is not None
        assert self._against(self._apart(12, ratio=1.0), "A") ==             pytest.approx(1.0, abs=0.02)


class TestAnswers:

    def test_land_is_merged_once(self, defined):
        d = _copy(defined)
        assert d.land() is d.land()

    def test_a_split_cuts_the_bar_in_two(self, defined):
        d = _copy(defined, splits=[_seam_cut()])
        assert len(d.pieces()) == 2
        assert sum(p.area for p in d.pieces()) == pytest.approx(
            d.border.area, rel=1e-6)

    def test_each_connector_goes_with_one_piece(self, defined):
        d = _copy(defined, splits=[_seam_cut()])
        assert sum(map(len, d.piece_lobes())) == len(d.lobes)

    def test_too_big_turns_the_piece_to_fit(self, defined):
        """The T of bar is 100 x 52 mm: too big for 60 at any turn, and fits
        100 square -- the long arm goes along the bed."""
        assert defined.too_big(bed_mm=60.0, margin_mm=0.0) == [0]
        assert defined.too_big(bed_mm=101.0, margin_mm=0.0) == []

    def test_a_connector_on_a_split_is_at_fault(self, defined):
        p = defined.settings.connector_params()
        lobe = lobe_at(defined.border, *FREE_A, p)
        x = lobe.centroid.x
        cut = LineString([(x, FREE_A[1] - 5 * MPM), (x, FREE_A[1] + 5 * MPM)])
        d = _copy(defined, lobes=list(defined.lobes) + [lobe], splits=[cut])
        assert d.faults()[-1] in ("on_split", "crowded")
        assert "on_split" in d.faults()

    def test_the_answers_follow_a_change(self, defined):
        d = _copy(defined)
        assert len(d.pieces()) == 1 and d.too_big(60.0, 0.0) == [0]
        d.splits = [_seam_cut()]
        assert len(d.pieces()) == 2


class TestSaveAndLoad:

    def test_a_round_trip_keeps_everything(self, defined, tmp_path):
        d = _copy(defined, splits=[_seam_cut()],
                  settings=replace(defined.settings, lobe_ratio=1.9))
        written = BP.write_borders(d, tmp_path / "saved")
        names = {path.name for path in written}
        assert {"borders.geojson", "name_A.geojson", "name_B.geojson",
                BP.BORDER_SETTINGS_NAME, BP.SPLITS_NAME} <= names
        back = BP.read_borders(tmp_path / "saved")
        assert back.settings == d.settings
        assert len(back.lobes) == len(d.lobes)
        assert len(back.splits) == 1
        assert back.border.symmetric_difference(d.border).area < 1.0
        assert back.loaded_from == "saved"

    def test_written_in_the_working_crs(self, defined, tmp_path):
        BP.write_borders(defined, tmp_path / "out")
        for name in ("borders.geojson", "name_A.geojson",
                     "connectors.geojson"):
            frame = gpd.read_file(tmp_path / "out" / name)
            assert frame.crs.to_epsg() == 3347

    def test_saving_without_splits_removes_stale_ones(self, defined, tmp_path):
        BP.write_borders(_copy(defined, splits=[_seam_cut()]), tmp_path)
        BP.write_borders(defined, tmp_path)
        assert not (tmp_path / BP.SPLITS_NAME).exists()

    def test_a_save_reloads_exactly(self, defined, tmp_path):
        """No reprojection on the way: what comes back is what went out."""
        BP.write_borders(defined, tmp_path / "exact")
        back = BP.read_borders(tmp_path / "exact")
        # Same vertices, to a millionth of a metre, whatever ring they start.
        same = lambda a, b: shapely.normalize(a).equals_exact(
            shapely.normalize(b), 1e-6)
        assert same(back.border, defined.border)
        for name, geom in defined.targets.items():
            assert same(back.targets[name], geom)

    def test_an_old_save_with_broken_shapes_still_loads(self, defined,
                                                        tmp_path):
        """Folders saved before 2026-10 went through EPSG:4326 and back, and
        came back with outlines crossing themselves.  Loading them threw
        (merging before repairing), and once that was fixed the repair threw
        the corridor away.  A broken corridor and province, in 4326, must
        load whole."""
        from shapely.affinity import scale, translate
        from shapely.geometry import MultiPolygon, Polygon
        spiked = Polygon([(0, 0), (10, 0), (10, 10), (5, 10), (5, 15),
                          (5, 10), (0, 10)])
        broken = MultiPolygon([spiked, Polygon([(20, 0), (30, 0), (30, 10),
                                                (20, 10)])])
        broken = translate(scale(broken, 2_000, 2_000, origin=(0, 0)),
                           7_000 * KM, 1_000 * KM)
        assert not broken.is_valid
        folder = tmp_path / "old"
        BP.write_borders(defined, folder)
        for name in ("borders.geojson", "name_A.geojson"):
            gpd.GeoDataFrame({"name": ["border" if "borders" in name else "A"]},
                             geometry=[broken], crs="EPSG:3347").to_crs(
                "EPSG:4326").to_file(folder / name, driver="GeoJSON")
        back = BP.read_borders(folder)
        assert back.border is not None and back.border.is_valid
        assert back.border.area == pytest.approx(broken.area, rel=1e-3)
        assert back.targets["A"].area == pytest.approx(broken.area, rel=1e-3)

    def test_the_printer_is_the_desks_not_the_folders(self, defined,
                                                      tmp_path):
        """A folder saved for one bed is printed on the bed this desk has
        now; the borders themselves come back as they were saved."""
        BP.write_borders(_copy(defined, settings=replace(
            defined.settings, lobe_ratio=1.9, bed_mm=60.0)), tmp_path)
        desk = replace(BP.BorderSettings(), bed_mm=300.0, nozzle_mm=0.25)
        back = BP.read_borders(tmp_path, desk)
        assert back.settings.lobe_ratio == 1.9
        assert back.settings.bed_mm == 300.0
        assert back.settings.nozzle_mm == 0.25

    def test_a_folder_without_borders_is_refused(self, tmp_path):
        with pytest.raises(ValueError):
            BP.read_borders(tmp_path)


class TestLoadRegion:

    def test_into_the_working_crs_and_repaired(self, tmp_path):
        bowtie = box(0, 0, 1, 1).union(box(1, 1, 2, 2))
        path = tmp_path / "r.geojson"
        gpd.GeoDataFrame(geometry=[bowtie], crs="EPSG:3347").to_file(
            path, driver="GeoJSON")
        geom, source = BP.load_region(path)
        assert geom.is_valid and str(source) == "EPSG:3347"
