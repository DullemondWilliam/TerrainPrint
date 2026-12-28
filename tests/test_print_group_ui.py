"""
test_print_group_ui.py

Print groups in the terrain editor: made and dissolved on the Borders tab as
Undo steps, drawn on the map, saved with the borders, and written by Process
All with the Bambu Studio settings picked under Print groups.

The map is test_print_group.py's: West and East grouped with the Isle,
North printed on its own, South not printed, and a split parting the
West/East seam from the frontier with North.

Run with:  ./.venv/Scripts/python.exe -m pytest tests/test_print_group_ui.py -v
"""

import json
import zipfile
from dataclasses import replace
from types import SimpleNamespace

import geopandas as gpd
import numpy as np
import pytest
import rasterio
from affine import Affine
from matplotlib.colors import to_rgba
from shapely.geometry import LineString, box

import UI_terrain_editor as U
from lib import LIB_border_plan as BP
from lib.LIB_print_group import GroupPrint

pytestmark = pytest.mark.usefixtures("qapp")

X, Y, S = 6_000_000, 2_000_000, 200_000
TARGETS = {"West": box(X - S, Y, X, Y + S), "East": box(X, Y, X + S, Y + S),
           "North": box(X - S, Y + S, X + S, Y + 2 * S),
           "Isle": box(X + S + 50_000, Y + 50_000, X + S + 110_000,
                       Y + 90_000)}
SURROUNDING = {"South": box(X - S, Y - S, X + S, Y)}
SPLIT = LineString([(X - 30_000, Y + S - 20_000), (X + 30_000, Y + S - 20_000)])
MEMBERS = ("West", "East", "Isle")
SETTINGS = {"filament_colour": ["#000000", "#111111", "#222222", "#333333"],
            "printer_settings_id": "Some printer"}
RES = 2000.0


@pytest.fixture(autouse=True)
def _no_modal_dialogs(monkeypatch):
    monkeypatch.setattr(U.QMessageBox, "critical", lambda *a, **k: None)
    monkeypatch.setattr(U.QMessageBox, "warning", lambda *a, **k: None)


@pytest.fixture(scope="module")
def defined():
    return BP.define_borders(TARGETS, SURROUNDING, BP.BorderSettings())


def _regions(tmp_path, regions):
    paths = []
    for name, geom in regions.items():
        path = tmp_path / f"{name}.geojson"
        gpd.GeoDataFrame(geometry=[geom], crs="EPSG:3347").to_file(
            path, driver="GeoJSON")
        paths.append(path)
    return paths


@pytest.fixture
def window(tmp_path, defined, qtbot):
    w = U.TerrainEditorTester()
    qtbot.addWidget(w)
    w.add_regions(_regions(tmp_path, TARGETS), "target")
    w.add_regions(_regions(tmp_path, SURROUNDING), "surrounding")
    w.apply_borders(replace(defined, lobes=list(defined.lobes),
                            splits=[SPLIT], removed=[], groups=[]))
    w.tabs.setCurrentIndex(1)
    return w


@pytest.fixture
def bambu_project(tmp_path):
    path = tmp_path / "saved.3mf"
    with zipfile.ZipFile(path, "w") as package:
        package.writestr("Metadata/project_settings.config",
                         json.dumps(SETTINGS))
    return path


def _drawn(window, colour):
    return [a for a in window._lobe_artists if isinstance(a, U.PathPatch)
            and np.allclose(a.get_facecolor()[:3], to_rgba(colour)[:3])]


class TestMakingGroups:
    def test_group_waits_for_the_borders(self, tmp_path, qtbot):
        w = U.TerrainEditorTester()
        qtbot.addWidget(w)
        w.add_regions(_regions(tmp_path, TARGETS), "target")
        assert not w.btn_group.isEnabled()
        assert not w.btn_ungroup.isEnabled()

    def test_a_group_is_made_listed_and_reported(self, window):
        assert window.btn_group.isEnabled()
        assert window.add_group("Pair", MEMBERS)
        assert window.borders.groups == [BP.PrintGroup("Pair", MEMBERS)]
        assert window.group_combo.currentText() == "Pair: West, East, Isle"
        assert window.btn_ungroup.isEnabled()
        assert "Grouped West, East, Isle" in window.status.text()
        assert "1 print group, 1 piece of bar fused in" in \
            window.border_report.text()

    def test_a_bad_group_is_refused_with_the_reason(self, window):
        assert not window.add_group("One", ["West"])
        assert window.borders.groups == []
        assert "two provinces or more" in window.status.text()

    def test_a_province_goes_in_one_group_only(self, window):
        window.add_group("Pair", MEMBERS)
        assert window._ungrouped() == ["North"]
        assert not window.btn_group.isEnabled()        # one left: no pair

    def test_the_dialog_makes_the_group_ticked(self, window, monkeypatch):
        def accept(dialog):
            assert dialog.name() == "Group 1"
            dialog.name_edit.setText("Maritimes")
            dialog.tick("West", "East")
            return U.QDialog.DialogCode.Accepted
        monkeypatch.setattr(U.GroupDialog, "exec", accept)
        window.new_group()
        assert window.borders.groups == [
            BP.PrintGroup("Maritimes", ("West", "East"))]

    def test_a_cancelled_dialog_makes_nothing(self, window, monkeypatch):
        monkeypatch.setattr(U.GroupDialog, "exec",
                            lambda d: U.QDialog.DialogCode.Rejected)
        window.new_group()
        assert window.borders.groups == []

    def test_grouping_and_ungrouping_are_undo_steps(self, window):
        window.add_group("Pair", MEMBERS)
        window.ungroup()
        assert window.borders.groups == []
        assert window.group_combo.count() == 0
        window.undo_connectors()
        assert window.borders.groups == [BP.PrintGroup("Pair", MEMBERS)]
        window.undo_connectors()
        assert window.borders.groups == []
        window.redo_connectors()
        assert window.group_combo.currentText().startswith("Pair")

    def test_a_group_stales_the_bar(self, window):
        window.bar = object()
        window.add_group("Pair", MEMBERS)
        assert window.bar is None


class TestTheMap:
    def test_members_and_the_fused_piece_are_teal(self, window):
        window.add_group("Pair", MEMBERS)
        assert len(_drawn(window, U.GROUP_LAND_COLOUR)) == 3
        assert len(_drawn(window, U.GROUP_COLOUR)) == 1

    def test_a_seam_left_loose_is_edged_orange(self, window):
        window.borders.splits = []
        window.add_group("Pair", MEMBERS)
        edged = [a for a in window._lobe_artists
                 if isinstance(a, U.PathPatch)
                 and np.allclose(a.get_edgecolor()[:3],
                                 to_rgba(U.STRADDLE_COLOUR)[:3])]
        assert len(edged) == 1
        assert not _drawn(window, U.GROUP_COLOUR)
        assert "1 seam between members still loose" in \
            window.border_report.text()

    def test_the_fused_pieces_connectors_are_drawn_pale(self, window):
        window.add_group("Pair", MEMBERS)
        kept = set(map(id, window.borders.kept_lobes()))
        assert len(kept) < len(window.borders.lobes)


class TestSavedWithTheBorders:
    def test_groups_come_back_with_the_borders(self, window, tmp_path):
        window.add_group("Pair", MEMBERS)
        window.write_borders(tmp_path / "saved")
        loaded = BP.read_borders(tmp_path / "saved",
                                 window.border_settings())
        assert window.adopt_borders(loaded)
        assert window.group_combo.currentText() == "Pair: West, East, Isle"


class TestBambuSettings:
    def test_a_project_is_kept_for_next_time(self, window, bambu_project,
                                             _fixed_config):
        assert window.set_bambu_project(bambu_project)
        saved = json.loads(_fixed_config.read_text(encoding="utf-8"))
        assert saved["print"]["bambu_project"] == str(bambu_project)
        assert "Some printer, 4 filament(s)" in window.status.text()

    def test_a_file_without_settings_is_refused(self, window, tmp_path,
                                                _fixed_config):
        bare = tmp_path / "bare.3mf"
        with zipfile.ZipFile(bare, "w") as package:
            package.writestr("3D/3dmodel.model", "<model/>")
        assert not window.set_bambu_project(bare)
        assert "bambu_project" not in _fixed_config.read_text(encoding="utf-8")
        assert "no project settings" in window.status.text()

    def test_process_all_borrows_them_only_for_a_group(self, window,
                                                       bambu_project,
                                                       tmp_path):
        window._load_raster(_dem(tmp_path))
        window.set_bambu_project(bambu_project)
        assert window.print_all_request(tmp_path / "o")["bambu_settings"] \
            is None
        window.add_group("Pair", MEMBERS)
        assert window.print_all_request(tmp_path / "o")["bambu_settings"] \
            == SETTINGS


def _dem(tmp_path):
    path = tmp_path / "dem.tif"
    x0, y0 = X - S - 20_000, Y + 2 * S + 20_000
    cols, rows = int((2 * S + 150_000) / RES), int((3 * S + 40_000) / RES)
    data = np.tile(np.linspace(50, 900, cols, dtype="float32"), (rows, 1))
    with rasterio.open(path, "w", driver="GTiff", width=cols, height=rows,
                       count=1, dtype="float32", crs="EPSG:3347",
                       nodata=-32767.0, transform=Affine.translation(x0, y0)
                       @ Affine.scale(RES, -RES)) as ds:
        ds.write(data, 1)
    return path


class TestProcessAll:
    def test_a_run_writes_the_group_and_says_so(self, window, bambu_project,
                                               tmp_path, qtbot):
        window._load_raster(_dem(tmp_path))
        window.chk_res_auto.setChecked(False)
        window.res_spin.setValue(RES)
        window.base_spin.setValue(3.0)
        window.set_bambu_project(bambu_project)
        window.add_group("Pair", MEMBERS)
        out = tmp_path / "out"
        window.start_print_all(window.print_all_request(out))
        qtbot.waitUntil(lambda: window._thread is None, timeout=120_000)
        assert (out / "group_Pair.3mf").exists()
        assert not (out / "West.stl").exists()
        text = window.status.text()
        assert "1 province STL(s)" in text and "1 group model(s)" in text
        assert "FAILED" not in text and "one filament" not in text

    def test_the_report_names_what_went_wrong(self):
        report = SimpleNamespace(
            provinces=[], bar_paths=[], bar_too_big=0, bar_error="",
            cancelled=False, seconds=1.0, failed=[], set_aside=[],
            everything=None,
            groups=[GroupPrint("Pair", path="g.3mf", bed_fits=False),
                    GroupPrint("Rest", error="Isle did not build")])
        text = U.TerrainEditorTester._print_all_text(report)
        assert "1 group model(s)" in text
        assert "Group Pair is too big for the bed" in text
        assert "Group Rest FAILED: Isle did not build" in text
        assert "load on one filament" in text

    def test_the_report_says_where_old_pieces_went(self):
        report = SimpleNamespace(
            provinces=[], bar_paths=[], bar_too_big=0, bar_error="",
            cancelled=True, seconds=1.0, failed=[], groups=[],
            everything=None,
            set_aside=["A.stl", "A.frame.json"])
        text = U.TerrainEditorTester._print_all_text(report)
        assert "2 file(s) from earlier runs were not replaced" in text
        assert "previous_run" in text

    def test_a_seam_left_loose_is_named_after_the_run(self, window):
        window.borders.splits = []
        window.add_group("Pair", MEMBERS)
        window._thread = None
        report = SimpleNamespace(
            provinces=[], bar_paths=[], bar_too_big=0, bar_error="",
            cancelled=False, seconds=1.0, failed=[], set_aside=[],
            everything=None,
            groups=[])
        window._on_printed_all(report)
        assert "1 seam(s) between members of a group printed loose" in \
            window.status.text()
