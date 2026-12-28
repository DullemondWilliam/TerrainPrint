"""
test_print_all.py

``lib.LIB_print_all``: every province's solid and the border bar's pieces in
one run, into one folder -- on the two-province map the border tests use,
over a small DEM written for it.

Run with:  ./.venv/Scripts/python.exe -m pytest tests/test_print_all.py -v
"""

from dataclasses import replace

import numpy as np
import pytest
import rasterio
import trimesh
from affine import Affine
from shapely.geometry import box

from lib import LIB_border_plan as BP
from lib import LIB_print_all as PA
from lib.LIB_terrain_stl import TerrainParams

KM = 1000.0
A = box(7_000 * KM, 1_000 * KM, 7_400 * KM, 1_400 * KM)
B = box(7_400 * KM, 1_000 * KM, 7_800 * KM, 1_400 * KM)
C = box(7_000 * KM, 1_400 * KM, 7_800 * KM, 1_800 * KM)
RES = 3200.0
#: The solid's settings: a scale a sloping DEM reads at, and the Base deep
#: enough for the connectors' pockets.
TERRAIN = TerrainParams(expect_crs=None, z_exaggeration=50.0,
                        base_height_mm=3.0)


@pytest.fixture(scope="module")
def dem(tmp_path_factory):
    """A sloping DEM in the print CRS over both provinces, with a margin."""
    path = tmp_path_factory.mktemp("dem") / "dem.tif"
    x0, y0 = 6_960 * KM, 1_440 * KM
    cols, rows = int(880 * KM / RES), int(480 * KM / RES)
    data = np.tile(np.linspace(50, 900, cols, dtype="float32"), (rows, 1))
    with rasterio.open(path, "w", driver="GTiff", width=cols, height=rows,
                       count=1, dtype="float32", crs="EPSG:3347",
                       nodata=-32767.0, transform=Affine.translation(x0, y0)
                       @ Affine.scale(RES, -RES)) as ds:
        ds.write(data, 1)
    return path


@pytest.fixture(scope="module")
def defined():
    return BP.define_borders({"A": A, "B": B}, {"C": C}, BP.BorderSettings())


def _run(dem, tmp_path, definition, **kw):
    provinces = {n: definition.targets[n] for n in definition.targets} \
        if definition is not None else {"A": A, "B": B}
    kw.setdefault("res_m", RES)
    kw.setdefault("terrain", TERRAIN)
    return PA.print_all(dem, tmp_path / "out", provinces, tmp_path / "work",
                        definition=definition, **kw)


class TestPrepareDem:
    """The crop every solid is built from: the editor's and print_all's."""

    def test_without_a_warp_it_only_clips(self, dem, tmp_path):
        from lib.LIB_raster_plan import plan_run
        warp, clip = plan_run("EPSG:3347", RES, "EPSG:3347", 0.0,
                              lambda crs: A)
        assert warp is None
        result = PA.prepare_dem(dem, "EPSG:3347", A, warp, clip,
                                tmp_path / "w.tif", tmp_path / "c.tif",
                                keep_array=True)
        assert (tmp_path / "c.tif").exists()
        assert not (tmp_path / "w.tif").exists()
        assert result.data is not None

    def test_with_a_warp_it_clips_the_warped_raster(self, dem, tmp_path):
        from lib.LIB_raster_plan import plan_run
        warp, clip = plan_run("EPSG:3347", RES, "EPSG:3347", 2 * RES,
                              lambda crs: A)
        assert warp is not None
        PA.prepare_dem(dem, "EPSG:3347", A, warp, clip,
                       tmp_path / "w.tif", tmp_path / "c.tif")
        assert (tmp_path / "w.tif").exists()
        with rasterio.open(tmp_path / "c.tif") as ds:
            assert ds.res[0] == pytest.approx(2 * RES)


class TestEverything:

    def test_every_province_and_the_bar(self, dem, tmp_path, defined):
        report = _run(dem, tmp_path, defined)
        out = tmp_path / "out"
        assert not report.failed and not report.bar_error
        for name in ("A", "B"):
            stl = out / f"{name}.stl"
            assert stl.exists() and (out / f"{name}.frame.json").exists()
            assert trimesh.load(stl).is_watertight
        assert report.bar_paths
        assert all(trimesh.load(p).is_watertight for p in report.bar_paths)
        # One piece, as long beside A as beside B: named for one of them.
        assert report.bar_paths[0].name in ("border_A_01.stl",
                                            "border_B_01.stl")

    def test_each_is_pocketed_for_its_connectors(self, dem, tmp_path,
                                                 defined):
        report = _run(dem, tmp_path, defined)
        for done in report.provinces:
            assert done.pockets == len(defined.province_lobes(done.name))
            assert done.pockets > 0

    def test_without_borders_plain_solids_and_no_bar(self, dem, tmp_path):
        report = _run(dem, tmp_path, None)
        assert [p.pockets for p in report.provinces] == [0, 0]
        assert report.bar_paths == [] and not report.failed

    def test_auto_resolution_fits_each_province(self, dem, tmp_path,
                                                defined):
        limited = replace(TERRAIN, max_triangles=20_000)
        report = _run(dem, tmp_path, defined, res_m=None, terrain=limited)
        for done in report.provinces:
            assert done.res_m > RES and not done.error
            assert done.triangles <= 20_000 * 2      # cut solid, plus pockets


class TestWhatGoesWrong:

    def test_one_province_failing_does_not_stop_the_rest(self, dem,
                                                         tmp_path):
        far = box(1_000 * KM, 1_000 * KM, 1_100 * KM, 1_100 * KM)   # no DEM
        report = PA.print_all(dem, tmp_path / "out", {"A": A, "far": far},
                              tmp_path / "work", res_m=RES, terrain=TERRAIN)
        assert [p.name for p in report.failed] == ["far"]
        assert (tmp_path / "out" / "A.stl").exists()

    def test_it_can_be_stopped(self, dem, tmp_path, defined):
        steps = []
        report = _run(dem, tmp_path, defined,
                      progress=lambda step, total, text: steps.append(step),
                      cancelled=lambda: len(steps) >= 1)
        assert report.cancelled
        assert len(report.provinces) == 1 and report.bar_paths == []

    def test_progress_counts_every_piece(self, dem, tmp_path, defined):
        seen = []
        _run(dem, tmp_path, defined,
             progress=lambda step, total, text: seen.append((step, total)))
        assert seen[0] == (0, 3) and seen[-1] == (3, 3)


def _old_run(out, *names):
    out.mkdir(exist_ok=True)
    for name in names:
        (out / name).write_text("old", encoding="utf-8")


class TestAnEarlierRun:
    """Its pieces never lie among the new ones, and none is lost until the
    piece that replaces it is written."""

    def test_a_full_run_leaves_nothing_of_it(self, dem, tmp_path, defined):
        out = tmp_path / "out"
        _old_run(out, "A.stl", "A.frame.json", "border_A_09.stl",
                 "group_Old.3mf")
        report = _run(dem, tmp_path, defined)
        assert report.set_aside == []
        assert not (out / PA.PREVIOUS_DIR).exists()
        assert (out / "A.stl").read_bytes() != b"old"

    def test_a_failed_province_leaves_no_old_solid(self, dem, tmp_path):
        out = tmp_path / "out"
        _old_run(out, "A.stl", "far.stl", "far.frame.json")
        far = box(1_000 * KM, 1_000 * KM, 1_100 * KM, 1_100 * KM)   # no DEM
        report = PA.print_all(dem, out, {"A": A, "far": far},
                              tmp_path / "work", res_m=RES, terrain=TERRAIN)
        assert not (out / "far.stl").exists()
        assert {p.name for p in report.set_aside} == {"far.stl",
                                                      "far.frame.json"}
        assert all(p.read_text() == "old" for p in report.set_aside)

    def test_a_half_written_solid_is_not_left(self, dem, tmp_path,
                                              monkeypatch):
        def breaks(raster, boundary, out_path, *rest):
            PA.Path(out_path).write_text("half", encoding="utf-8")
            raise OSError("disk full")

        monkeypatch.setattr(PA, "build_terrain", breaks)
        report = _run(dem, tmp_path, None)
        assert len(report.failed) == 2
        assert not list((tmp_path / "out").glob("*.stl"))

    def test_a_stopped_run_keeps_what_it_did_not_reach(self, dem, tmp_path,
                                                       defined):
        out = tmp_path / "out"
        _old_run(out, "A.stl", "B.stl", "border_A_01.stl", "group_Old.3mf")
        steps = []
        report = _run(dem, tmp_path, defined,
                      progress=lambda step, total, text: steps.append(step),
                      cancelled=lambda: len(steps) >= 1)
        assert report.cancelled
        assert {p.name for p in out.glob("*.*")} == {"A.stl", "A.frame.json"}
        assert {p.name for p in report.set_aside} == {
            "B.stl", "border_A_01.stl", "group_Old.3mf"}

    def test_a_second_stopped_run_does_not_lose_them(self, dem, tmp_path,
                                                     defined):
        _old_run(tmp_path / "out", "A.stl", "B.stl")
        for _ in range(2):
            report = _run(dem, tmp_path, defined, cancelled=lambda: True)
        assert {p.name for p in report.set_aside} == {"A.stl", "B.stl"}

    def test_one_that_cannot_be_moved_stops_the_run_untouched(
            self, dem, tmp_path, defined, monkeypatch):
        out = tmp_path / "out"
        _old_run(out, "A.stl", "B.stl")
        replace_file = PA.os.replace

        def locked(src, dst):
            if PA.Path(src).name == "B.stl":
                raise PermissionError("in use")
            replace_file(src, dst)

        monkeypatch.setattr(PA.os, "replace", locked)
        with pytest.raises(OSError, match="B.stl"):
            _run(dem, tmp_path, defined)
        assert (out / "A.stl").read_text() == "old"
        assert (out / "B.stl").read_text() == "old"

    def test_other_files_stay_where_they_are(self, dem, tmp_path, defined):
        _old_run(tmp_path / "out", "notes.txt", "other.stl")
        _run(dem, tmp_path, defined)
        assert (tmp_path / "out" / "notes.txt").exists()
        assert (tmp_path / "out" / "other.stl").exists()


class TestTheBar:

    def test_the_bar_is_draped_at_its_own_resolution(self, dem, tmp_path,
                                                     defined):
        report = _run(dem, tmp_path, defined, bar_res_m=4 * RES)
        assert report.bar_res_m == 4 * RES
        with rasterio.open(tmp_path / "work" / "border_surface.tif") as ds:
            assert ds.res[0] == pytest.approx(4 * RES)
        for done in report.provinces:
            assert done.res_m == RES

    def test_by_default_at_print_border_res_m(self, dem, tmp_path, defined,
                                              monkeypatch):
        monkeypatch.setattr(PA, "_shipped", lambda key: {
            "print.border_res_m": 5 * RES}[key])
        assert _run(dem, tmp_path, defined).bar_res_m == 5 * RES

    def test_stale_pieces_are_cleared(self, dem, tmp_path, defined):
        out = tmp_path / "out"
        out.mkdir()
        (out / "border_009.stl").write_text("old")
        (out / "border_A_09.stl").write_text("old")
        report = _run(dem, tmp_path, defined)
        assert not (out / "border_009.stl").exists()
        assert not (out / "border_A_09.stl").exists()
        assert len(list(out.glob("border_*.stl"))) == len(report.bar_paths)

    def test_removed_pieces_are_not_written(self, dem, tmp_path, defined):
        """Split the A/B arm off, take it out: one piece fewer is written."""
        from shapely.geometry import LineString
        cut = LineString([(7_391.9 * KM, 1_200 * KM),
                          (7_408.1 * KM, 1_200 * KM)])
        split = replace(defined, lobes=list(defined.lobes), splits=[cut])
        whole = _run(dem, tmp_path / "1", split)
        assert len(whole.bar_paths) == 2
        arm = split.pieces()[[p.bounds[1] for p in split.pieces()].index(
            min(p.bounds[1] for p in split.pieces()))]
        gone = replace(split, removed=[arm.representative_point()])
        report = _run(dem, tmp_path / "2", gone)
        assert len(report.bar_paths) == 1 and not report.bar_error

    def test_with_every_piece_removed_it_says_so(self, dem, tmp_path,
                                                 defined):
        gone = replace(defined, lobes=list(defined.lobes),
                       removed=[defined.pieces()[0].representative_point()])
        report = _run(dem, tmp_path, gone)
        assert report.bar_paths == []
        assert "removed" in report.bar_error


class TestOutputs:

    def test_it_lists_what_would_be_written_over(self, tmp_path):
        (tmp_path / "A.stl").write_text("x")
        (tmp_path / "A.frame.json").write_text("{}")
        (tmp_path / "border_002.stl").write_text("x")
        (tmp_path / "border_B_01.stl").write_text("x")
        (tmp_path / "other.stl").write_text("x")
        names = {p.name for p in PA.outputs(tmp_path, ["A", "B"])}
        assert names == {"A.stl", "A.frame.json", "border_002.stl",
                         "border_B_01.stl"}
