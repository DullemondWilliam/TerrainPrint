"""
test_terrainprint.py

The window around the island editor (UI_terrainprint.py): the start page, a
project, its inputs on the map, into the editor and back, and the difference that shows afterwards.
"""

import geopandas as gpd
import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import MultiPolygon, box

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox, QPushButton

import UI_terrainprint as M
from lib.LIB_project_config import get, load_files, settings_files
from lib.LIB_project_state import CLEANED, RAW

pytestmark = pytest.mark.usefixtures("qapp")

CRS = "EPSG:3347"
X, Y = 6_000_000, 2_000_000
MAIN = box(X, Y, X + 100_000, Y + 100_000)
ISLET = box(X + 300_000, Y, X + 310_000, Y + 10_000)
SKERRY = box(X + 300_000, Y + 50_000, X + 305_000, Y + 55_000)
#: Long enough for a key's ``animateClick`` to have landed if it was going to.
KEY_SETTLE_MS = 300


@pytest.fixture(autouse=True)
def projects_dir(tmp_path, monkeypatch):
    """Keep the repository's Projects folder out of every test."""
    folder = tmp_path / "Projects"
    folder.mkdir()
    monkeypatch.setattr(M, "PROJECTS_DIR", folder)
    return folder


@pytest.fixture(autouse=True)
def no_real_prompt(monkeypatch):
    """A test left with unsaved edits is closed by pytest-qt, which would prompt."""
    monkeypatch.setattr(M.QMessageBox, "question",
                        lambda *a, **k: QMessageBox.StandardButton.Discard)


def write_province(path, geom):
    frame = gpd.GeoDataFrame([{"name": path.stem, "geometry": geom}],
                             geometry="geometry", crs=CRS)
    frame.to_crs("EPSG:4326").to_file(path, driver="GeoJSON")
    return path


@pytest.fixture
def inputs(tmp_path):
    folder = tmp_path / "inputs"
    folder.mkdir()
    return {
        "province": write_province(folder / "CAN_Test.geojson",
                                   MultiPolygon([MAIN, ISLET, SKERRY])),
        "other": write_province(folder / "CAN_Other.geojson",
                                box(X - 200_000, Y, X - 100_000, Y + 100_000)),
        "state": write_province(folder / "US_test.geojson",
                                box(X, Y - 200_000, X + 100_000, Y - 100_000)),
    }


def settle(qtbot, window):
    qtbot.waitUntil(lambda: not window._jobs, timeout=20_000)


@pytest.fixture
def shell(qtbot):
    window = M.TerrainPrint()
    qtbot.addWidget(window)
    window.resize(1100, 700)
    window.show()
    qtbot.waitExposed(window)
    window.activateWindow()
    yield window
    window.editor.undo_stack.clear()
    settle(qtbot, window)


@pytest.fixture
def project(shell, qtbot, tmp_path, inputs):
    """A shell with a project holding two provinces and a surrounding region."""
    shell.open_folder(tmp_path / "project")
    shell.set_inputs(provinces=[inputs["province"], inputs["other"]],
                     surrounding=[inputs["state"]])
    settle(qtbot, shell)
    return shell


def answer(monkeypatch, button):
    asked = []
    monkeypatch.setattr(M.QMessageBox, "question",
                        lambda *a, **k: asked.append(a) or button)
    return asked


def remove_part(editor, shape):
    """Select and remove the island lying over ``shape``."""
    point = shape.representative_point()
    editor.selected = [i for i, p in enumerate(editor.parts) if p.contains(point)]
    editor.remove_selected()


def clean_and_return(shell, qtbot):
    """Open the selected province, take its islet off, save, and come back."""
    shell.clean_up()
    remove_part(shell.editor, ISLET)
    shell.save_and_return()
    settle(qtbot, shell)


class TestStartPage:
    def test_the_window_opens_on_the_start_page(self, shell):
        assert shell.stack.currentWidget() is shell.start_page
        assert shell.project is None
        assert shell.project_list.count() == 0
        assert shell.start_status.text() == M.NO_PROJECTS
        assert shell.windowTitle() == "TerrainPrint"

    def test_new_project_goes_in_projects_and_opens(self, shell, projects_dir,
                                                    monkeypatch):
        monkeypatch.setattr(M.QInputDialog, "getText", lambda *a: ("Atlantic", True))
        shell.new_project()
        assert (projects_dir / "Atlantic" / "project.json").is_file()
        assert shell.stack.currentWidget() is shell.project_page
        assert shell.project.folder.name == "Atlantic"

    def test_cancelling_the_name_makes_nothing(self, shell, projects_dir, monkeypatch):
        monkeypatch.setattr(M.QInputDialog, "getText", lambda *a: ("Atlantic", False))
        shell.new_project()
        assert not list(projects_dir.iterdir())
        assert shell.stack.currentWidget() is shell.start_page

    def test_a_name_taken_is_refused_and_stays_on_the_list(self, shell, projects_dir,
                                                           monkeypatch):
        (projects_dir / "Atlantic").mkdir()
        shown = []
        monkeypatch.setattr(M.QMessageBox, "critical", lambda *a: shown.append(a[2]))
        monkeypatch.setattr(M.QInputDialog, "getText", lambda *a: ("Atlantic", True))
        shell.new_project()
        assert "already exists" in shown[0]
        assert shell.stack.currentWidget() is shell.start_page

    def test_closing_comes_back_with_the_project_listed(self, project, qtbot):
        project.close_project()
        settle(qtbot, project)
        assert project.stack.currentWidget() is project.start_page
        assert project.project is None and project.province_list.count() == 0
        assert project.layers.provinces == {}
        text = project.project_list.item(0).text()
        assert text.startswith("project\n2 provinces · 0 cleaned · no GeoTIFF")
        assert project.start_status.text() == M.SOME_PROJECTS

    def test_a_project_from_elsewhere_stays_listed(self, shell, tmp_path):
        shell.open_folder(tmp_path / "away")
        shell.open_folder(tmp_path / "away")
        assert get("project.elsewhere", config=load_files(*settings_files())) \
            == [str(tmp_path / "away")]
        shell.close_project()
        assert shell.project_list.count() == 1

    def test_a_project_in_projects_is_not_recorded(self, shell, projects_dir):
        shell.open_folder(projects_dir / "here")
        assert get("project.elsewhere", config=load_files(*settings_files())) is None

    def test_activating_a_row_opens_that_project(self, shell, projects_dir):
        shell.open_folder(projects_dir / "here")
        shell.close_project()
        shell.project_list.itemActivated.emit(shell.project_list.item(0))
        assert shell.project.folder == projects_dir / "here"
        assert shell.stack.currentWidget() is shell.project_page

    def test_a_damaged_project_is_listed_and_will_not_open(self, shell, projects_dir,
                                                           monkeypatch):
        (projects_dir / "bad").mkdir()
        (projects_dir / "bad" / "project.json").write_text("{", encoding="utf-8")
        shown = []
        monkeypatch.setattr(M.QMessageBox, "critical", lambda *a: shown.append(a))
        shell._fill_projects()
        assert "cannot be read" in shell.project_list.item(0).text()
        shell.project_list.itemActivated.emit(shell.project_list.item(0))
        assert shown and shell.stack.currentWidget() is shell.start_page

    def test_a_read_from_a_closed_project_changes_nothing(self, shell, qtbot, tmp_path,
                                                          inputs):
        shell.open_folder(tmp_path / "p")
        shell.set_inputs(provinces=[inputs["province"]])
        shell.close_project()
        settle(qtbot, shell)
        assert shell.layers.provinces == {}

    def test_closing_clears_a_difference_on_show(self, project, qtbot):
        clean_and_return(project, qtbot)
        assert project.btn_diff.isChecked()
        project.close_project()
        settle(qtbot, project)
        assert not project.btn_diff.isChecked() and project.diff is None


class TestProjectPage:
    def test_opening_a_folder_shows_the_project(self, shell, tmp_path):
        assert shell.open_folder(tmp_path / "p")
        assert shell.stack.currentWidget() is shell.project_page
        assert not shell.btn_clean.isEnabled()
        assert (tmp_path / "p" / "project.json").is_file()

    def test_a_bad_project_is_reported_and_changes_nothing(self, shell, tmp_path,
                                                          monkeypatch):
        (tmp_path / "p").mkdir()
        (tmp_path / "p" / "project.json").write_text("{", encoding="utf-8")
        shown = []
        monkeypatch.setattr(M.QMessageBox, "critical", lambda *a: shown.append(a))
        assert not shell.open_folder(tmp_path / "p")
        assert shown and shell.project is None

    def test_inputs_reach_the_map_and_the_list(self, project):
        assert set(project.layers.provinces) == {"CAN_Test", "CAN_Other"}
        assert len(project.layers.surrounding) == 1
        assert project.province_list.count() == 2
        assert "○ CAN_Test — Raw" == project.province_list.item(0).text()
        assert project.ax.collections
        assert project.lbl_provinces.text() == "2 files"

    def test_the_inputs_come_back_with_the_project(self, project, qtbot, tmp_path):
        again = M.TerrainPrint()
        qtbot.addWidget(again)
        again.open_folder(tmp_path / "project")
        settle(qtbot, again)
        assert again.province_list.count() == 2

    def test_an_unreadable_input_is_named_and_the_rest_load(self, shell, qtbot, tmp_path,
                                                           inputs, monkeypatch):
        shown = []
        monkeypatch.setattr(M.QMessageBox, "warning", lambda *a: shown.append(a[2]))
        broken = tmp_path / "broken.geojson"
        broken.write_text("not json", encoding="utf-8")
        shell.open_folder(tmp_path / "p")
        shell.set_inputs(provinces=[inputs["province"], broken])
        settle(qtbot, shell)
        assert set(shell.layers.provinces) == {"CAN_Test"}
        assert "broken.geojson" in shown[0]

    def test_clicking_the_map_selects_a_province(self, project):
        project._select_at(X - 150_000, Y + 50_000)
        assert project._source().stem == "CAN_Other"
        project._select_at(X + 50_000, Y + 50_000)
        assert project._source().stem == "CAN_Test"

    def test_a_click_on_nothing_keeps_the_selection(self, project):
        project._select_at(X + 900_000, Y)
        assert project._source().stem == "CAN_Test"

    def test_a_newer_job_replaces_the_older_answer(self, project, qtbot, inputs):
        project.set_inputs(provinces=[inputs["province"], inputs["other"]])
        project.set_inputs(provinces=[inputs["other"]])
        settle(qtbot, project)
        assert set(project.layers.provinces) == {"CAN_Other"}


@pytest.fixture
def tiff(tmp_path):
    path = tmp_path / "dem.tif"
    with rasterio.open(path, "w", driver="GTiff", width=40, height=40, count=1,
                       dtype="float32", crs=CRS, nodata=-1.0,
                       transform=from_origin(X, Y + 400_000, 10_000, 10_000)) as dst:
        dst.write(np.full((40, 40), 300.0, dtype="float32"), 1)
    return path


class TestGeoTIFF:
    def test_a_read_from_the_last_project_stays_out_of_this_one(self, project, qtbot,
                                                                tiff, tmp_path):
        project.set_inputs(geotiff=tiff)
        project.open_folder(tmp_path / "another")
        settle(qtbot, project)
        assert project.raster is None
        assert not project.layers.provinces

    def test_it_is_drawn_and_cached_in_the_project(self, project, qtbot, tiff):
        project.set_inputs(geotiff=tiff)
        settle(qtbot, project)
        assert project.raster is not None and project.ax.images
        assert list(project.project.preview_dir.glob("raster_*.npz"))
        assert project.lbl_geotiff.text() == "dem.tif"

    def test_one_that_misses_the_provinces_is_questioned(self, project, qtbot, tmp_path,
                                                         monkeypatch):
        path = tmp_path / "far.tif"
        with rasterio.open(path, "w", driver="GTiff", width=4, height=4, count=1,
                           dtype="float32", crs=CRS,
                           transform=from_origin(100, 100, 1, 1)) as dst:
            dst.write(np.ones((4, 4), dtype="float32"), 1)
        shown = []
        monkeypatch.setattr(M.QMessageBox, "warning", lambda *a: shown.append(a[1]))
        project.set_inputs(geotiff=path)
        settle(qtbot, project)
        assert shown == ["GeoTIFF is elsewhere"]

    def test_a_missing_file_is_reported(self, shell, tmp_path, monkeypatch):
        shown = []
        monkeypatch.setattr(M.QMessageBox, "warning", lambda *a: shown.append(a[1]))
        shell.open_folder(tmp_path / "p")
        shell.set_inputs(geotiff=tmp_path / "nothing.tif")
        assert shown == ["GeoTIFF not found"]


class TestIntoTheEditorAndBack:
    def test_clean_up_opens_the_province_in_the_editor(self, project, inputs):
        project.clean_up()
        assert project.stack.currentWidget() is project.editor_page
        assert project.editor.source_path == inputs["province"]
        assert len(project.editor.parts) == 3
        assert "CAN_Test" in project.windowTitle()

    def test_a_double_click_does_the_same(self, project):
        project.province_list.itemActivated.emit(project.province_list.item(0))
        assert project.stack.currentWidget() is project.editor_page

    def test_save_writes_to_the_project_with_no_dialog(self, project, monkeypatch):
        monkeypatch.setattr("UI_island_editor.QFileDialog.getSaveFileName",
                            lambda *a, **k: pytest.fail("a dialog opened"))
        project.clean_up()
        remove_part(project.editor, ISLET)
        project.editor.save_geojson()
        cleaned = project.project.cleaned_path(project._source())
        assert len(gpd.read_file(cleaned).geometry[0].geoms) == 2
        assert not project.editor.dirty

    def test_the_source_file_is_never_written(self, project, qtbot, inputs):
        before = inputs["province"].read_bytes()
        clean_and_return(project, qtbot)
        assert inputs["province"].read_bytes() == before

    def test_import_is_gone_while_hosted(self, project):
        project.clean_up()
        assert not project.editor.btn_import.isVisible()
        assert project.editor.btn_save.text() == "Save"

    def test_returning_shows_the_status_and_the_difference(self, project, qtbot):
        clean_and_return(project, qtbot)
        assert project.stack.currentWidget() is project.project_page
        assert project.province_list.item(0).text() == "● CAN_Test — Cleaned"
        assert project.btn_diff.isChecked()
        assert project.diff.removed_km2 == pytest.approx(100.0, rel=1e-3)
        assert project.diff.added_km2 == 0.0
        assert "Removed 100" in project.readout.text()
        assert "Islands 3 → 2" in project.readout.text()

    def test_returning_with_nothing_saved_stays_raw(self, project):
        project.clean_up()
        project.discard_and_return()
        assert project.project.status(project._source()) == RAW
        assert not project.btn_diff.isChecked()

    def test_a_cleaned_province_reopens_on_its_cleaned_file(self, project, qtbot):
        clean_and_return(project, qtbot)
        project.clean_up()
        assert len(project.editor.parts) == 2
        assert len(project.editor.original_doc.geoms) == 3   # judged against the raw
        assert not project.editor.dirty

    def test_a_second_round_refreshes_the_difference(self, project, qtbot):
        clean_and_return(project, qtbot)
        project.clean_up()
        remove_part(project.editor, SKERRY)
        project.save_and_return()
        settle(qtbot, project)
        assert project.diff.removed_km2 == pytest.approx(125.0, rel=1e-3)

    def test_save_and_return_writes_without_asking(self, project, qtbot, monkeypatch):
        asked = answer(monkeypatch, QMessageBox.StandardButton.Cancel)
        project.clean_up()
        remove_part(project.editor, ISLET)
        project.save_and_return()
        settle(qtbot, project)
        assert not asked
        assert project.stack.currentWidget() is project.project_page
        assert project.project.cleaned_path(project._source()).is_file()

    def test_save_and_return_with_no_edits_marks_it_cleaned(self, project, qtbot):
        project.clean_up()
        project.save_and_return()
        settle(qtbot, project)
        assert project.project.status(project._source()) == CLEANED
        assert project.diff.identical

    def test_save_and_return_leaves_a_saved_file_alone(self, project, qtbot, monkeypatch):
        clean_and_return(project, qtbot)
        project.clean_up()
        monkeypatch.setattr(project.editor, "save_to",
                            lambda path: pytest.fail("rewrote the file"))
        project.save_and_return()
        assert project.stack.currentWidget() is project.project_page

    def test_a_failed_save_stays_in_the_editor(self, project, monkeypatch):
        project.clean_up()
        remove_part(project.editor, ISLET)
        monkeypatch.setattr(project.editor, "save_to", lambda path: False)
        project.save_and_return()
        assert project.stack.currentWidget() is project.editor_page

    def test_discard_asks_and_writes_nothing(self, project, monkeypatch):
        asked = answer(monkeypatch, QMessageBox.StandardButton.Discard)
        project.clean_up()
        remove_part(project.editor, ISLET)
        project.discard_and_return()
        assert asked
        assert project.stack.currentWidget() is project.project_page
        assert not project.project.cleaned_path(project._source()).exists()
        assert not project.editor.dirty

    def test_discard_can_be_cancelled(self, project, monkeypatch):
        answer(monkeypatch, QMessageBox.StandardButton.Cancel)
        project.clean_up()
        remove_part(project.editor, ISLET)
        project.discard_and_return()
        assert project.stack.currentWidget() is project.editor_page
        assert project.editor.dirty

    def test_discard_with_no_edits_does_not_ask(self, project, monkeypatch):
        asked = answer(monkeypatch, QMessageBox.StandardButton.Cancel)
        project.clean_up()
        project.discard_and_return()
        assert not asked
        assert project.stack.currentWidget() is project.project_page

    def test_discard_keeps_what_was_already_saved(self, project, qtbot, monkeypatch):
        answer(monkeypatch, QMessageBox.StandardButton.Discard)
        clean_and_return(project, qtbot)
        project.clean_up()
        remove_part(project.editor, SKERRY)
        project.discard_and_return()
        cleaned = project.project.cleaned_path(project._source())
        assert len(gpd.read_file(cleaned).geometry[0].geoms) == 2

    @pytest.mark.parametrize("leave", ["save_and_return", "discard_and_return"])
    def test_a_running_bridge_plan_holds_both_buttons(self, project, monkeypatch, leave):
        project.clean_up()
        monkeypatch.setattr(type(project.editor), "planning", True)
        getattr(project, leave)()
        assert project.stack.currentWidget() is project.editor_page

    def test_the_buttons_read_as_one_ampersand(self, shell):
        assert shell.btn_save_return.text().replace("&&", "&") == "Save & Return"
        assert shell.btn_discard_return.text().replace("&&", "&") == "Discard & Return"

    @pytest.mark.parametrize("button, colour", [("btn_clean", M.GO_COLOUR),
                                                ("btn_save_return", M.GO_COLOUR),
                                                ("btn_discard_return", M.DISCARD_COLOUR)])
    def test_the_action_buttons_are_coloured(self, shell, button, colour):
        assert f"background-color: {colour}" in getattr(shell, button).styleSheet()

    def test_closing_with_edits_can_be_cancelled(self, project, monkeypatch):
        answer(monkeypatch, QMessageBox.StandardButton.Cancel)
        project.clean_up()
        remove_part(project.editor, ISLET)
        assert not project.close()
        assert project.isVisible()

    def test_closing_during_a_read_waits_for_the_job(self, project, tiff):
        project.set_inputs(geotiff=tiff)
        project.close()
        assert not project._jobs

    def test_a_province_the_editor_cannot_open_stays_on_the_project(self, project,
                                                                   monkeypatch):
        monkeypatch.setattr(project.editor, "open_path", lambda *a, **k: False)
        project.clean_up()
        assert project.stack.currentWidget() is project.project_page

    def test_a_missing_source_cannot_be_cleaned(self, project, inputs):
        inputs["province"].unlink()
        project._sync_buttons()
        assert not project.btn_clean.isEnabled()


class TestDifferenceView:
    def test_it_is_only_offered_for_a_cleaned_province(self, project, qtbot):
        assert not project.btn_diff.isEnabled()
        clean_and_return(project, qtbot)
        assert project.btn_diff.isEnabled()
        project.province_list.setCurrentRow(1)
        assert not project.btn_diff.isEnabled() and not project.btn_diff.isChecked()
        assert project.diff is None

    def test_turning_it_off_returns_to_the_overview(self, project, qtbot):
        clean_and_return(project, qtbot)
        project.btn_diff.setChecked(False)
        assert project.diff is None
        assert len(project.ax.collections) >= 3

    def test_a_click_on_the_difference_selects_nothing(self, project, qtbot):
        clean_and_return(project, qtbot)
        project._on_press(type("E", (), dict(button=1, inaxes=project.ax, xdata=X,
                                             ydata=Y, x=5, y=5))())
        project._on_release(type("E", (), dict(inaxes=project.ax, xdata=X - 150_000,
                                               ydata=Y + 50_000))())
        assert project._source().stem == "CAN_Test"

    def test_an_identical_file_says_so(self, project, qtbot):
        project.clean_up()
        project.save_and_return()
        settle(qtbot, project)
        assert project.diff.identical
        assert "no difference" in project.status.text()


class TestPrintScale:
    def test_it_waits_for_a_project(self, shell):
        assert not shell.scale_spin.isEnabled()

    def test_a_new_project_starts_on_the_configs_scale(self, project):
        assert project.scale_spin.isEnabled()
        assert project.scale_spin.value() == get("print.scale")
        assert project.project.scale is None
        assert "km/mm" in project.perkm_box.text()

    def test_setting_it_is_kept_with_the_project(self, project, qtbot, tmp_path):
        project.scale_spin.setValue(2_000_000)
        assert project.perkm_box.text() == "2 km/mm"
        project.close_project()
        project.scale_spin.setValue(5_000_000)        # no project: not kept
        project.open_folder(tmp_path / "project")
        settle(qtbot, project)
        assert project.scale_spin.value() == 2_000_000

    def test_it_reaches_the_settings_and_the_editor(self, project):
        project.scale_spin.setValue(3_000_000)
        assert project.editor.scale_spin.value() == 3_000_000
        config = load_files(*settings_files())
        assert get("print.scale", config=config) == 3_000_000

    def test_turned_in_the_editor_it_is_the_projects(self, project):
        project.clean_up()
        project.editor.scale_spin.setValue(4_000_000)
        assert project.scale_spin.value() == 4_000_000
        assert project.project.scale == 4_000_000

    def test_each_project_opens_on_its_own(self, project, qtbot, tmp_path):
        project.scale_spin.setValue(2_000_000)
        project.open_folder(tmp_path / "second")
        project.scale_spin.setValue(6_000_000)
        project.open_folder(tmp_path / "project")
        settle(qtbot, project)
        assert project.scale_spin.value() == 2_000_000
        assert project.editor.scale_spin.value() == 2_000_000


class TestRealSize:
    def test_it_waits_for_the_map(self, shell, qtbot, tmp_path):
        assert not shell.btn_real.isEnabled()
        shell.open_folder(tmp_path / "empty")
        assert not shell.btn_real.isEnabled()

    def test_an_unmeasured_screen_opens_the_ruler(self, project, monkeypatch,
                                                  ruler_launches):
        monkeypatch.setattr(M, "load_saved_ppi", lambda *a: None)
        before = project.ax.get_xlim()
        project.zoom_to_real_size()
        assert project.ax.get_xlim() == before
        assert ruler_launches == [project.editor.ruler]
        assert "ScreenRuler is open" in project.status.text()

    def test_measured_in_the_ruler_it_zooms_when_that_closes(
            self, project, monkeypatch, ruler_launches):
        ppi = []
        monkeypatch.setattr(M, "load_saved_ppi", lambda *a: ppi[0] if ppi else None)
        project.scale_spin.setValue(1_000_000)
        project.canvas.draw()
        project.zoom_to_real_size()
        ppi.append(96.0)
        ruler = project.editor.ruler
        ruler._finish(ruler._on_closed)
        project.canvas.draw()
        origin = project.ax.transData.transform((0.0, 0.0))
        px_per_km = project.ax.transData.transform((1000.0, 0.0))[0] - origin[0]
        assert px_per_km == pytest.approx(96.0 / 25.4, rel=1e-3)

    def test_one_ruler_serves_both_pages(self, project, monkeypatch, ruler_launches):
        monkeypatch.setattr(M, "load_saved_ppi", lambda *a: None)
        monkeypatch.setattr(project.editor, "_screen_calibration",
                            lambda: (None, project._screen_calibration()[1]))
        project.zoom_to_real_size()
        project.clean_up()
        project.editor.zoom_to_real_size()
        assert len(ruler_launches) == 1
        assert "already open" in project.editor.status.text()

    def test_a_millimetre_on_screen_is_one_on_paper(self, project, monkeypatch):
        ppi = 96.0
        monkeypatch.setattr(M, "load_saved_ppi", lambda *a: ppi)
        project.scale_spin.setValue(1_000_000)        # 1 km of ground to the mm
        project.canvas.draw()
        project.zoom_to_real_size()
        project.canvas.draw()
        origin = project.ax.transData.transform((0.0, 0.0))
        px_per_km = project.ax.transData.transform((1000.0, 0.0))[0] - origin[0]
        assert px_per_km == pytest.approx(ppi / 25.4, rel=1e-3)
        assert f"Real size at 1:{M.grouped(1_000_000)}" in project.status.text()


class TestKeys:
    def test_every_button_has_a_key_and_says_so(self, shell):
        for button in (shell.btn_new, shell.btn_open, shell.btn_close,
                       shell.btn_provinces, shell.btn_surrounding, shell.btn_geotiff,
                       shell.btn_real, shell.btn_clean, shell.btn_diff, shell.btn_save_return,
                       shell.btn_discard_return):
            assert not button.shortcut().isEmpty()
            assert "Shortcut:" in button.toolTip()

    def test_ctrl_n_works_on_the_start_page_only(self, project, qtbot, monkeypatch):
        asked = []
        monkeypatch.setattr(M.QInputDialog, "getText",
                            lambda *a: asked.append(a) or ("", False))
        qtbot.keyClick(project.canvas, Qt.Key.Key_N, Qt.KeyboardModifier.ControlModifier)
        qtbot.wait(KEY_SETTLE_MS)
        assert asked == []
        project.close_project()
        settle(qtbot, project)
        qtbot.keyClick(project.project_list, Qt.Key.Key_N,
                       Qt.KeyboardModifier.ControlModifier)
        qtbot.wait(KEY_SETTLE_MS)
        assert len(asked) == 1

    def test_ctrl_w_closes_the_project(self, project, qtbot):
        qtbot.keyClick(project.canvas, Qt.Key.Key_W, Qt.KeyboardModifier.ControlModifier)
        qtbot.wait(KEY_SETTLE_MS)
        assert project.stack.currentWidget() is project.start_page

    def test_c_opens_from_the_list(self, project, qtbot):
        project.province_list.setFocus()
        qtbot.keyClick(project.province_list, Qt.Key.Key_C)
        qtbot.wait(KEY_SETTLE_MS)
        assert project.stack.currentWidget() is project.editor_page

    def test_d_on_the_editor_page_is_the_editors(self, project, qtbot):
        project.clean_up()
        qtbot.keyClick(project.editor.canvas, Qt.Key.Key_D)
        qtbot.wait(KEY_SETTLE_MS)
        assert project.editor.btn_draw.isChecked()
        assert not project.btn_diff.isChecked()

    def test_ctrl_b_comes_back(self, project, qtbot):
        project.clean_up()
        qtbot.keyClick(project.editor.canvas, Qt.Key.Key_B,
                       Qt.KeyboardModifier.ControlModifier)
        qtbot.wait(KEY_SETTLE_MS)
        assert project.stack.currentWidget() is project.project_page

    def test_the_project_keys_do_nothing_for_the_editor(self, project, qtbot):
        """Hidden from this page, M must not reach the editor's Merge."""
        hits = []
        project.editor.btn_merge.clicked.connect(lambda: hits.append("merge"))
        project.editor.btn_merge.setEnabled(True)
        qtbot.keyClick(project.canvas, Qt.Key.Key_M)
        qtbot.wait(KEY_SETTLE_MS)
        assert hits == []

    def test_a_key_clashes_with_nothing_on_its_page(self, shell):
        project_keys = [b.shortcut().toString() for b in shell.project_page.findChildren(QPushButton)
                        if not b.shortcut().isEmpty()]
        assert len(project_keys) == len(set(project_keys))
        editor_keys = {b.shortcut().toString() for b in shell.editor.findChildren(QPushButton)}
        assert shell.btn_save_return.shortcut().toString() not in editor_keys
        assert shell.btn_discard_return.shortcut().toString() not in editor_keys


class TestEditorSeams:
    """What the host needs of the editor, and that a stray run cannot cross over."""

    def test_a_late_stress_run_leaves_no_raster_behind(self, project, inputs):
        project.clean_up()
        editor = project.editor
        editor._stress_opened = object()     # began on the file before this one
        report = type("R", (), dict(grid="the old province's raster"))()
        editor._on_stress_done(report, 0.1)
        assert editor._stress_grid is None

    def test_a_baseline_that_cannot_be_read_falls_back(self, project, inputs, tmp_path,
                                                       monkeypatch):
        shown = []
        monkeypatch.setattr("UI_island_editor.QMessageBox.warning",
                            lambda *a: shown.append(a[1]))
        project.editor.open_path(inputs["province"], baseline=tmp_path / "none.geojson")
        assert shown == ["No baseline"]
        assert project.editor.original_doc is project.editor.doc
