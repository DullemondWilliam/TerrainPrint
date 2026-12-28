"""
test_terrainprint_build.py

The terrain editor hosted in UI_terrainprint.py: what it opens with, where it
writes, and what becomes of the borders when a province changes.
"""

import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import box

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QMessageBox, QPushButton

import UI_terrain_editor as U
import UI_terrainprint as M
from lib.LIB_project_state import changed_files, hash_files, read_sources

pytestmark = pytest.mark.usefixtures("qapp")

CRS = "EPSG:3347"
X, Y = 6_000_000, 2_000_000
SIZE = 300_000
#: Long enough for a key's ``animateClick`` to have landed if it was going to.
KEY_SETTLE_MS = 300


@pytest.fixture(autouse=True)
def no_real_dialog(tmp_path, monkeypatch):
    """Keep Projects out of it, and let no test wait on the person at the desk."""
    monkeypatch.setattr(M, "PROJECTS_DIR", tmp_path / "Projects")
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: QMessageBox.StandardButton.Yes)
    for name in ("critical", "warning"):
        monkeypatch.setattr(QMessageBox, name, lambda *a, **k: None)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory",
                        lambda *a, **k: pytest.fail("a folder dialog opened"))


def write_province(path, geom):
    gpd.GeoDataFrame([{"name": path.stem, "geometry": geom}], geometry="geometry",
                     crs=CRS).to_crs("EPSG:4326").to_file(path, driver="GeoJSON")
    return path


@pytest.fixture
def files(tmp_path):
    folder = tmp_path / "inputs"
    folder.mkdir()
    tiff = folder / "dem.tif"
    with rasterio.open(tiff, "w", driver="GTiff", width=80, height=80, count=1,
                       dtype="float32", crs=CRS,
                       transform=from_origin(X - 100_000, Y + 700_000, 10_000, 10_000)) as ds:
        ds.write(np.full((80, 80), 100.0, dtype="float32"), 1)
    return {
        "east": write_province(folder / "CAN_East.geojson", box(X, Y, X + SIZE, Y + SIZE)),
        "west": write_province(folder / "CAN_West.geojson",
                               box(X - SIZE, Y, X, Y + SIZE)),
        "state": write_province(folder / "US_South.geojson",
                                box(X - SIZE, Y - SIZE, X + SIZE, Y)),
        "tiff": tiff,
    }


def settle(qtbot, window):
    def quiet():
        return not window._jobs and (window.terrain is None or not window.terrain.busy)
    qtbot.waitUntil(quiet, timeout=60_000)


@pytest.fixture
def shell(qtbot, tmp_path, files):
    window = M.TerrainPrint()
    qtbot.addWidget(window)
    window.resize(1200, 800)
    window.show()
    qtbot.waitExposed(window)
    window.open_folder(tmp_path / "project")
    window.set_inputs(provinces=[files["east"], files["west"]],
                      surrounding=[files["state"]], geotiff=files["tiff"])
    settle(qtbot, window)
    yield window
    settle(qtbot, window)


def define(shell, qtbot):
    shell.terrain.define()
    settle(qtbot, shell)
    assert shell.terrain.borders is not None


def clean(shell, source, geom):
    """As though the island editor had saved this shape for the province."""
    write_province(shell.project.cleaned_path(source), geom)


class TestEntering:
    def test_build_waits_for_a_province(self, qtbot, tmp_path):
        window = M.TerrainPrint()
        qtbot.addWidget(window)
        window.open_folder(tmp_path / "empty")
        assert not window.btn_build.isEnabled()

    def test_the_page_opens_with_the_project_in_it(self, shell):
        shell.build()
        assert shell.stack.currentWidget() is shell.terrain_page
        assert set(shell.terrain.targets) == {"CAN_East", "CAN_West"}
        assert set(shell.terrain.surrounding) == {"US_South"}
        assert shell.terrain.raster_path == shell.project.geotiff
        assert shell.windowTitle().endswith("project — Build")

    def test_a_cleaned_file_is_used_over_its_source(self, shell, files):
        clean(shell, files["east"], box(X, Y, X + 100_000, Y + 100_000))
        shell.build()
        assert shell.terrain.region_paths["CAN_East"] \
            == shell.project.cleaned_path(files["east"])
        assert shell.terrain.region_paths["CAN_West"] == files["west"]

    def test_the_bar_counts_what_is_not_cleaned(self, shell, files):
        clean(shell, files["east"], box(X, Y, X + 100_000, Y + 100_000))
        shell.build()
        assert "1 province(s) are not cleaned" in shell.lbl_terrain.text()

    def test_a_province_whose_source_has_gone_is_left_out(self, shell, files):
        files["west"].unlink()
        shell.build()
        assert set(shell.terrain.targets) == {"CAN_East"}

    def test_the_map_comes_from_the_project_preview(self, shell, monkeypatch):
        monkeypatch.setattr(rasterio.io.DatasetReader, "read",
                            lambda *a, **k: pytest.fail("read the whole raster"))
        shell.build()
        assert shell.terrain.overview.shape == shell.raster.values.shape
        assert shell.terrain.overview_extent == shell.raster.extent

    def test_a_preview_in_another_crs_is_not_used(self, shell, files, qtbot):
        terrain = U.TerrainEditorTester()
        qtbot.addWidget(terrain)
        terrain.open_raster(files["tiff"],
                            ("EPSG:3979", np.zeros((3, 3)), (0, 1, 0, 1)))
        assert terrain.overview.shape != (3, 3)

    def test_build_waits_for_the_preview(self, shell, qtbot, files):
        shell.set_inputs(geotiff=files["tiff"])
        assert not shell.btn_build.isEnabled()
        settle(qtbot, shell)
        assert shell.btn_build.isEnabled()

    def test_a_missing_geotiff_is_said(self, shell, files):
        files["tiff"].unlink()
        shell.build()
        assert shell.terrain.raster_path is None
        assert "No GeoTIFF" in shell.lbl_terrain.text()

    def test_the_project_supplies_the_inputs(self, shell):
        shell.build()
        terrain = shell.terrain
        assert not terrain.grp_dem.isVisible() and not terrain.grp_regions.isVisible()
        for button in (terrain.btn_raster, terrain.btn_add_targets,
                       terrain.btn_add_surrounding, terrain.btn_remove):
            assert not button.isVisible()
        assert "2 province(s)" in terrain.status.text()

    def test_back_and_in_again_keeps_the_page(self, shell):
        shell.build()
        terrain = shell.terrain
        shell.leave_terrain()
        assert shell.stack.currentWidget() is shell.project_page
        shell.build()
        assert shell.terrain is terrain


class TestOutputs:
    def test_saves_start_in_the_project(self, shell):
        shell.build()
        assert shell.terrain._save_dir() == str(shell.project.stl_dir)
        assert shell.terrain._borders_dir() == str(shell.project.borders_dir)

    def test_standalone_saves_are_unchanged(self, qtbot):
        window = U.TerrainEditorTester()
        qtbot.addWidget(window)
        assert window._save_dir() == U.TerrainEditorTester._save_dir()
        assert window._save_dir() == str(U.DEFAULT_SAVE_DIR)

    def test_process_all_writes_to_the_project_with_no_dialog(self, shell, monkeypatch):
        shell.build()
        started = []
        monkeypatch.setattr(shell.terrain, "start_print_all", started.append)
        shell.terrain.process_all()
        assert started[0]["out_dir"] == shell.project.stl_dir


class TestOpenOutputFolder:
    @pytest.fixture
    def opened(self, monkeypatch):
        """The folders shown; none really is."""
        shown = []
        monkeypatch.setattr(U.QDesktopServices, "openUrl",
                            lambda url: shown.append(Path(url.toLocalFile())) or True)
        return shown

    @pytest.mark.parametrize("name", ["A.stl", "group_West.3mf"])
    def test_a_project_already_built_can_open_it(self, shell, opened, name):
        shell.project.stl_dir.mkdir(parents=True, exist_ok=True)
        (shell.project.stl_dir / name).write_text("built earlier")
        shell.build()
        button = shell.terrain.btn_open_output
        assert button.isEnabled()
        button.click()
        assert opened == [shell.project.stl_dir]

    def test_nothing_built_nothing_to_open(self, shell, opened):
        shell.build()
        shell.terrain.btn_open_output.click()
        assert not shell.terrain.btn_open_output.isEnabled() and not opened

    def test_it_lights_when_a_run_ends(self, shell):
        shell.build()
        shell.terrain._set_busy(True)
        shell.project.stl_dir.mkdir(parents=True, exist_ok=True)
        (shell.project.stl_dir / "A.stl").write_text("new")
        shell.terrain._set_busy(False)
        assert shell.terrain.btn_open_output.isEnabled()

    def test_a_folder_deleted_since_is_reported(self, shell, opened):
        shell.project.stl_dir.mkdir(parents=True, exist_ok=True)
        piece = shell.project.stl_dir / "A.stl"
        piece.write_text("built earlier")
        shell.build()
        piece.unlink()
        shell.project.stl_dir.rmdir()
        shell.terrain.btn_open_output.click()
        assert not opened and "no longer there" in shell.terrain.status.text()
        assert not shell.terrain.btn_open_output.isEnabled()

    def test_standalone_opens_where_the_run_wrote(self, qtbot, opened, tmp_path,
                                                  monkeypatch):
        window = U.TerrainEditorTester()
        qtbot.addWidget(window)
        monkeypatch.setattr(window, "_launch", lambda *a: None)
        (tmp_path / "A.stl").write_text("new")
        window.start_print_all({"out_dir": tmp_path, "provinces": {}, "bar": False})
        window._set_busy(False)
        window.btn_open_output.click()
        assert opened == [tmp_path]


class TestBorders:
    def test_they_are_saved_on_the_way_back(self, shell, qtbot, files):
        shell.build()
        define(shell, qtbot)
        shell.leave_terrain()
        folder = shell.project.borders_dir
        assert (folder / "borders.geojson").is_file()
        assert read_sources(folder)["CAN_East"] \
            == hash_files([files["east"]])["CAN_East"]

    def test_nothing_is_saved_with_no_borders(self, shell):
        shell.build()
        shell.leave_terrain()
        assert not shell.project.borders_dir.exists()

    def test_a_failed_define_stops_saying_it_is_working(self, shell, qtbot, monkeypatch):
        def fail(*args):
            raise ValueError("no")
        monkeypatch.setattr(U, "define_borders", fail)
        shell.build()
        shell.terrain.define()
        settle(qtbot, shell)
        assert shell.terrain.borders is None
        assert "Simplifying" not in shell.terrain.border_report.text()

    def test_a_failed_save_stays_on_the_page(self, shell, qtbot, monkeypatch):
        shell.build()
        define(shell, qtbot)
        monkeypatch.setattr(shell.terrain, "write_borders",
                            lambda folder: (_ for _ in ()).throw(OSError("full")))
        shell.leave_terrain()
        assert shell.stack.currentWidget() is shell.terrain_page

    def test_a_failed_save_leaves_the_old_ones_whole(self, shell, qtbot, monkeypatch):
        shell.build()
        define(shell, qtbot)
        shell.leave_terrain()
        before = sorted(p.name for p in shell.project.borders_dir.iterdir())
        shell.build()
        monkeypatch.setattr(shell.terrain, "write_borders",
                            lambda folder: (_ for _ in ()).throw(OSError("full")))
        shell.leave_terrain()
        assert sorted(p.name for p in shell.project.borders_dir.iterdir()) == before

    def test_they_come_back_with_the_project(self, shell, qtbot, tmp_path):
        shell.build()
        define(shell, qtbot)
        lobes = len(shell.terrain.borders.lobes)
        shell.leave_terrain()
        shell.close_project()
        shell.open_folder(tmp_path / "project")
        settle(qtbot, shell)
        shell.build()
        assert shell.terrain.borders is not None
        assert len(shell.terrain.borders.lobes) == lobes
        assert not shell.btn_reload.isEnabled()

    def test_a_new_scale_rebuilds_the_page_at_it(self, shell, qtbot):
        shell.build()
        old = shell.terrain
        shell.leave_terrain()
        shell.scale_spin.setValue(4_000_000)
        assert shell.terrain is None
        shell.build()
        assert shell.terrain is not old
        assert shell.terrain.border_settings().scale == 4_000_000

    def test_borders_from_another_scale_are_named(self, shell, qtbot):
        shell.build()
        define(shell, qtbot)
        shell.leave_terrain()
        shell.scale_spin.setValue(4_000_000)
        shell.build()
        assert shell.terrain.borders is not None
        assert f"made at 1:{M.grouped(8_000_000)}" in shell.lbl_terrain.text()

    def test_a_change_keeps_the_borders_and_is_named(self, shell, qtbot, files):
        shell.build()
        define(shell, qtbot)
        definition = shell.terrain.borders
        shell.leave_terrain()
        clean(shell, files["east"], box(X, Y, X + SIZE, Y + 200_000))
        shell.build()
        assert shell.terrain.borders is definition
        assert "CAN_East" in shell.lbl_terrain.text()
        assert shell.btn_reload.isEnabled()

    def test_the_change_is_still_known_after_reopening(self, shell, qtbot, files, tmp_path):
        shell.build()
        define(shell, qtbot)
        shell.leave_terrain()
        shell.close_project()
        shell.open_folder(tmp_path / "project")
        settle(qtbot, shell)
        clean(shell, files["east"], box(X, Y, X + SIZE, Y + 200_000))
        shell.build()
        assert shell.terrain.borders is not None
        assert "CAN_East" in shell.lbl_terrain.text()

    def test_a_declined_reload_changes_nothing(self, shell, qtbot, files, monkeypatch):
        shell.build()
        define(shell, qtbot)
        terrain = shell.terrain
        clean(shell, files["east"], box(X, Y, X + SIZE, Y + 200_000))
        monkeypatch.setattr(QMessageBox, "question",
                            lambda *a, **k: QMessageBox.StandardButton.Cancel)
        shell.reload_provinces()
        assert shell.terrain is terrain and terrain.borders is not None

    def test_reloading_puts_a_hand_placed_connector_back(self, shell, qtbot, files):
        shell.build()
        define(shell, qtbot)
        terrain = shell.terrain
        assert terrain.add_connector(X + 8_000, Y + 100_000)
        mine = terrain.borders.lobes[-1]
        clean(shell, files["east"], box(X, Y, X + SIZE, Y + 200_000))
        shell.reload_provinces()               # straight from an unsaved edit
        settle(qtbot, shell)
        assert shell.terrain is not terrain
        assert shell.terrain.region_paths["CAN_East"] \
            == shell.project.cleaned_path(files["east"])
        new = shell.terrain.borders
        assert new.by_hand().count(True) == 1
        assert min(lobe.hausdorff_distance(mine) for lobe in new.lobes) < 1.0
        assert "1 connector(s) of yours kept" in shell.terrain.status.text()
        assert not shell.btn_reload.isEnabled()

    def test_one_that_no_longer_fits_comes_back_red(self, shell, qtbot, files):
        shell.build()
        define(shell, qtbot)
        assert shell.terrain.add_connector(X + 8_000, Y + 250_000)
        clean(shell, files["east"], box(X, Y, X + SIZE, Y + 200_000))
        shell.reload_provinces()
        settle(qtbot, shell)
        terrain = shell.terrain
        assert sum(bool(code) for code in terrain.borders.faults()) == 1
        assert "no longer fitting (red)" in terrain.status.text()

    def test_reloading_keeps_the_settings_the_borders_had(self, shell, qtbot, files):
        shell.build()
        shell.terrain.width_spin.setValue(3.0)
        define(shell, qtbot)
        clean(shell, files["east"], box(X, Y, X + SIZE, Y + 200_000))
        shell.reload_provinces()
        settle(qtbot, shell)
        assert shell.terrain.borders.settings.width_mm == 3.0

    def test_a_failed_reload_keeps_the_work_for_the_next_define(
            self, shell, qtbot, files, monkeypatch):
        shell.build()
        define(shell, qtbot)
        shell.terrain.add_connector(X + 8_000, Y + 100_000)
        clean(shell, files["east"], box(X, Y, X + SIZE, Y + 200_000))
        with monkeypatch.context() as patch:
            patch.setattr(U, "redefine_borders",
                          lambda *a: (_ for _ in ()).throw(ValueError("no")))
            shell.reload_provinces()
            settle(qtbot, shell)
        assert shell.terrain.borders is None
        saved = gpd.read_file(shell.project.borders_dir / "connectors.geojson")
        assert saved["by_hand"].sum() == 1     # saved before anything was closed
        shell.leave_terrain()
        clean(shell, files["east"], box(X, Y, X + SIZE, Y + 210_000))
        shell.build()                          # changed again: still not lost
        settle(qtbot, shell)
        assert shell.terrain.borders.by_hand().count(True) == 1

    def test_borders_that_cannot_be_saved_stop_the_reload(self, shell, qtbot, files,
                                                          monkeypatch):
        shell.build()
        define(shell, qtbot)
        terrain = shell.terrain
        clean(shell, files["east"], box(X, Y, X + SIZE, Y + 200_000))
        monkeypatch.setattr(terrain, "write_borders",
                            lambda folder: (_ for _ in ()).throw(OSError("full")))
        shell.reload_provinces()
        assert shell.terrain is terrain and terrain.borders is not None

    def test_with_no_borders_a_change_is_simply_read(self, shell, files):
        shell.build()
        shell.leave_terrain()
        clean(shell, files["east"], box(X, Y, X + SIZE, Y + 200_000))
        shell.build()
        assert shell.terrain.region_paths["CAN_East"] \
            == shell.project.cleaned_path(files["east"])

    def test_a_province_taken_out_leaves_no_file_behind(self, shell, qtbot, files):
        shell.build()
        define(shell, qtbot)
        shell.leave_terrain()
        stale = shell.project.borders_dir / "name_CAN_Gone.geojson"
        stale.write_text("{}", encoding="utf-8")
        shell.build()
        shell.leave_terrain()
        assert not stale.exists()

    def test_unreadable_saved_borders_are_reported(self, shell, monkeypatch):
        folder = shell.project.borders_dir
        folder.mkdir()
        (folder / "borders.geojson").write_text("not json", encoding="utf-8")
        shown = []
        monkeypatch.setattr(QMessageBox, "warning", lambda *a: shown.append(a[1]))
        shell.build()
        assert shown == ["Saved borders not loaded"]
        assert shell.stack.currentWidget() is shell.terrain_page


class TestLeaving:
    def test_a_running_job_holds_every_way_out(self, shell, monkeypatch):
        shell.build()
        terrain = shell.terrain
        with monkeypatch.context() as patch:
            patch.setattr(type(terrain), "busy", True)
            shell.leave_terrain()
            assert shell.stack.currentWidget() is shell.terrain_page
            shell.reload_provinces()
            assert shell.terrain is terrain
            assert not shell.close()
            assert "Wait" in terrain.status.text()

    def test_closing_the_project_drops_the_page(self, shell, tmp_path, qtbot):
        shell.build()
        folder = shell.terrain._tempdir
        shell.leave_terrain()
        shell.close_project()
        assert shell.terrain is None
        assert not folder.exists()

    def test_the_next_project_starts_clean(self, shell, tmp_path, files, qtbot):
        shell.build()
        shell.leave_terrain()
        shell.close_project()
        shell.open_folder(tmp_path / "second")
        shell.set_inputs(provinces=[files["east"]])
        settle(qtbot, shell)
        shell.build()
        assert set(shell.terrain.targets) == {"CAN_East"}

    def test_closing_the_window_saves_the_borders(self, shell, qtbot):
        shell.build()
        define(shell, qtbot)
        assert shell.close()
        assert (shell.project.borders_dir / "borders.geojson").is_file()


class TestKeys:
    def test_the_buttons_say_their_keys(self, shell):
        for button in (shell.btn_build, shell.btn_terrain_back, shell.btn_reload):
            assert "Shortcut:" in button.toolTip()

    def test_b_goes_in_and_ctrl_w_comes_back(self, shell, qtbot):
        qtbot.keyClick(shell.canvas, Qt.Key.Key_B)
        qtbot.wait(KEY_SETTLE_MS)
        assert shell.stack.currentWidget() is shell.terrain_page
        qtbot.keyClick(shell.terrain.canvas, Qt.Key.Key_W,
                       Qt.KeyboardModifier.ControlModifier)
        qtbot.wait(KEY_SETTLE_MS)
        assert shell.stack.currentWidget() is shell.project_page

    def test_the_host_keys_clash_with_nothing_on_the_page(self, shell):
        shell.build()
        keys = {b.shortcut().toString() for b in shell.terrain.findChildren(QPushButton)}
        assert shell.btn_terrain_back.shortcut().toString() not in keys
        assert shell.btn_reload.shortcut().toString() not in keys

    def test_the_terrain_keys_are_live_only_on_their_page(self, shell, qtbot, monkeypatch):
        shell.build()
        hits = []
        shell.terrain.btn_define.clicked.connect(lambda: hits.append("define"))
        shell.leave_terrain()
        qtbot.keyClick(shell.canvas, Qt.Key.Key_D)
        qtbot.wait(KEY_SETTLE_MS)
        assert hits == []

    def test_the_clean_keys_stay_off_the_terrain_page(self, shell, qtbot):
        shell.build()
        qtbot.keyClick(shell.terrain.canvas, Qt.Key.Key_C)
        qtbot.wait(KEY_SETTLE_MS)
        assert shell.stack.currentWidget() is shell.terrain_page


class TestHashes:
    def test_the_same_bytes_are_the_same_hash(self, tmp_path):
        one, two = tmp_path / "a" , tmp_path / "b"
        one.mkdir(), two.mkdir()
        (one / "x.geojson").write_text("{}", encoding="utf-8")
        (two / "x.geojson").write_text("{}", encoding="utf-8")
        assert not changed_files(hash_files([one / "x.geojson"]),
                                 hash_files([two / "x.geojson"]))

    def test_a_province_gained_or_lost_counts(self):
        assert changed_files({"a": "1", "b": "2"}, {"a": "1", "c": "2"}) == ["b", "c"]

    def test_sources_written_are_plain_json(self, shell, qtbot):
        shell.build()
        define(shell, qtbot)
        shell.leave_terrain()
        text = (shell.project.borders_dir / "sources.json").read_text(encoding="utf-8")
        assert set(json.loads(text)) == {"CAN_East", "CAN_West", "US_South"}
