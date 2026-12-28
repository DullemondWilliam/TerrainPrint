"""
test_terrainprint_phases.py

Back, Next and the phases in UI_terrainprint.py: where each goes, and that no
way on is open while something is wrong with the phase in hand.
"""

from dataclasses import replace

import pytest
from shapely.geometry import box

from PySide6.QtWidgets import QPushButton

import UI_terrainprint as M
from lib.LIB_border_plan import PrintGroup
from test_terrainprint_build import (X, Y, clean, define, files,   # noqa: F401
                                     no_real_dialog, settle, shell,
                                     write_province)

pytestmark = pytest.mark.usefixtures("qapp")


def press(qtbot, window, button):
    """Click ``button``, which has to be live, and let the work it starts end."""
    window._sync_phases()
    assert button.isEnabled(), window.lbl_phase.text()
    button.click()
    settle(qtbot, window)
    window._sync_phases()


def stuck(window, *words):
    """Whether Next is off, and the bar says all of ``words`` about why."""
    window._sync_phases()
    tip = window.lbl_phase.toolTip()
    assert all(word in tip for word in words), tip
    assert window.lbl_phase.text().startswith("⚠")
    return not window.btn_phase_next.isEnabled()


@pytest.fixture
def borders(shell, qtbot):                                       # noqa: F811
    """A project on the Borders phase, with sound borders defined."""
    shell.go_to_phase(M.BORDERS)
    define(shell, qtbot)
    shell._sync_phases()
    assert shell.terrain.border_problems() == []
    return shell


class TestThrough:
    def test_next_goes_through_every_phase_and_back_returns(self, shell, qtbot):  # noqa: F811
        assert shell.phase() == M.INPUTS
        press(qtbot, shell, shell.btn_phase_next)
        assert shell.phase() == M.CLEAN_UP
        assert "2 of 2 province(s) not cleaned" in shell.lbl_phase.text()
        press(qtbot, shell, shell.btn_phase_next)
        assert shell.phase() == M.BORDERS
        assert shell.terrain.tabs.currentIndex() == M.BORDERS_TAB
        assert stuck(shell, "Press Define")
        define(shell, qtbot)
        press(qtbot, shell, shell.btn_phase_next)
        assert shell.phase() == M.STLS
        assert not shell.btn_phase_next.isEnabled()
        assert "Process All" in shell.lbl_phase.text()
        for phase in (M.BORDERS, M.CLEAN_UP, M.INPUTS):
            press(qtbot, shell, shell.btn_phase_back)
            assert shell.phase() == phase
        assert not shell.btn_phase_back.isEnabled()
        assert (shell.project.borders_dir / "borders.geojson").is_file()

    def test_a_phase_button_goes_straight_there(self, borders, qtbot):
        press(qtbot, borders, borders.phase_buttons[M.INPUTS])
        assert borders.phase() == M.INPUTS
        press(qtbot, borders, borders.phase_buttons[M.STLS])
        assert borders.phase() == M.STLS

    def test_the_phase_on_screen_is_marked(self, borders, qtbot):
        def marked():
            return [p for p, b in borders.phase_buttons.items() if b.isChecked()]
        assert marked() == [M.BORDERS]
        borders.terrain.tabs.setCurrentIndex(M.STL_TAB)
        qtbot.waitUntil(lambda: marked() == [M.STLS])
        press(qtbot, borders, borders.phase_buttons[M.STLS])   # pressed again
        assert marked() == [M.STLS]

    def test_the_bar_is_only_on_the_pages_with_phases(self, shell, qtbot):    # noqa: F811
        def shown():
            shell._sync_phases()
            return shell.phase_bar.isVisible()
        assert shown()
        shell.clean_up()
        assert not shown()
        shell.discard_and_return()
        assert shown() and shell.phase() == M.CLEAN_UP
        shell.close_project()
        assert not shown()

    def test_every_button_has_a_key_and_no_two_the_same(self, borders):
        mine = borders.phase_bar.findChildren(QPushButton)
        keys = [b.shortcut().toString() for b in mine]
        assert all(keys) and len(set(keys)) == len(keys)
        assert all(f"Shortcut: {b.shortcut().toString()}" in b.toolTip()
                   for b in mine)
        others = {b.shortcut().toString() for page in (
            borders.project_page, borders.terrain_page)
            for b in page.findChildren(QPushButton)}
        assert not others & set(keys)


class TestInputs:
    def test_an_empty_project(self, qtbot, tmp_path):
        window = M.TerrainPrint()
        qtbot.addWidget(window)
        window.open_folder(tmp_path / "empty")
        settle(qtbot, window)
        assert stuck(window, "Choose the province files")
        assert not window.btn_build.isEnabled()

    def test_no_geotiff(self, qtbot, tmp_path, files):                        # noqa: F811
        window = M.TerrainPrint()
        qtbot.addWidget(window)
        window.open_folder(tmp_path / "project")
        window.set_inputs(provinces=[files["east"]])
        assert not window.btn_phase_next.isEnabled()             # still reading
        settle(qtbot, window)
        assert stuck(window, "Choose the GeoTIFF")

    def test_a_file_that_has_gone(self, shell, files):                        # noqa: F811
        files["west"].unlink()
        assert stuck(shell, "Files not found: CAN_West.geojson")
        assert not shell.btn_build.isEnabled()
        assert not shell.phase_buttons[M.CLEAN_UP].isEnabled()
        shell.go_to_phase(M.BORDERS)
        assert shell.phase() == M.INPUTS and shell.terrain is None

    def test_a_file_that_will_not_read(self, shell, qtbot, files):            # noqa: F811
        files["state"].write_text("not a map")
        shell.set_inputs(surrounding=[files["state"]])
        settle(qtbot, shell)
        assert stuck(shell, "Could not be read: US_South.geojson")

    def test_a_province_off_the_geotiff(self, shell, qtbot, files, tmp_path):  # noqa: F811
        far = write_province(tmp_path / "CAN_Far.geojson",
                             box(X - 2_000_000, Y, X - 1_900_000, Y + 100_000))
        shell.set_inputs(provinces=[files["east"], far])
        settle(qtbot, shell)
        assert stuck(shell, "does not cover CAN_Far")

    def test_all_that_is_wrong_is_in_the_tooltip(self, shell, files):         # noqa: F811
        files["west"].unlink()
        files["tiff"].rename(files["tiff"].with_name("moved.tif"))
        assert stuck(shell, "CAN_West.geojson", "GeoTIFF not found: dem.tif")
        assert "(+1 more)" in shell.lbl_phase.text()

    def test_one_going_wrong_later_stops_the_phases_after(self, borders, qtbot,
                                                          files):             # noqa: F811
        press(qtbot, borders, borders.phase_buttons[M.CLEAN_UP])
        files["west"].unlink()
        assert stuck(borders, "Files not found")
        assert "Inputs:" in borders.lbl_phase.text()


class TestCleanUp:
    def test_a_cleaned_file_that_will_not_read(self, shell, qtbot, files):    # noqa: F811
        cleaned = shell.project.cleaned_path(files["west"])
        cleaned.parent.mkdir(exist_ok=True)
        cleaned.write_text("not a map")
        press(qtbot, shell, shell.btn_phase_next)
        press(qtbot, shell, shell.btn_phase_next)
        assert shell.phase() == M.CLEAN_UP and shell.terrain is None
        assert stuck(shell, "Could not be read: CAN_West.geojson")
        clean(shell, files["west"], box(X - 300_000, Y, X, Y + 300_000))
        press(qtbot, shell, shell.btn_phase_next)
        assert shell.phase() == M.BORDERS

    def test_it_selects_a_province_still_to_clean(self, shell, qtbot, files):  # noqa: F811
        clean(shell, files["east"], box(X, Y, X + 300_000, Y + 300_000))
        shell._fill_list()
        press(qtbot, shell, shell.btn_phase_next)
        assert shell._source() == files["west"]
        assert "1 of 2" in shell.lbl_phase.text()


class TestBorders:
    def locked(self, window):
        return not window.terrain.tabs.isTabEnabled(M.STL_TAB) \
            and not window.phase_buttons[M.STLS].isEnabled()

    def test_the_stl_tab_waits_for_borders(self, shell, qtbot):               # noqa: F811
        shell.build()
        assert stuck(shell, "Press Define") and self.locked(shell)
        define(shell, qtbot)
        shell._sync_phases()
        assert shell.btn_phase_next.isEnabled() and not self.locked(shell)

    def test_a_red_connector(self, borders, monkeypatch):
        monkeypatch.setattr(borders.terrain, "_invalid_lobes", lambda lobes: 2)
        assert stuck(borders, "2 connector(s) are invalid") and self.locked(borders)

    def test_pieces_and_groups_too_big_for_the_bed(self, borders):
        d = borders.terrain.borders
        d.settings = replace(d.settings, bed_mm=40.0, bed_margin_mm=0.0)
        d.groups = [
            PrintGroup("Both", ("CAN_East", "CAN_West"))]
        assert stuck(borders, "Too big for the bed: Both") and self.locked(borders)
        d.groups = []
        assert stuck(borders, "border piece(s) are too big", "add splits")

    def test_a_province_changed_since(self, borders, qtbot, files):           # noqa: F811
        press(qtbot, borders, borders.btn_phase_next)
        assert borders.phase() == M.STLS
        press(qtbot, borders, borders.phase_buttons[M.CLEAN_UP])
        clean(borders, files["east"], box(X, Y, X + 300_000, Y + 250_000))
        press(qtbot, borders, borders.phase_buttons[M.STLS])
        assert borders.phase() == M.BORDERS                 # as far as it goes
        assert stuck(borders, "CAN_East", "Reload Provinces") and self.locked(borders)
        borders.reload_provinces()
        settle(qtbot, borders)
        press(qtbot, borders, borders.btn_phase_next)
        assert borders.phase() == M.STLS

    def test_the_scale_changed_since(self, borders, qtbot):
        press(qtbot, borders, borders.btn_phase_back)
        borders.scale_spin.setValue(borders.scale_spin.value() + 1_000_000)
        press(qtbot, borders, borders.btn_phase_next)
        assert stuck(borders, "The borders were made at 1:", "Press Define")
        define(borders, qtbot)
        press(qtbot, borders, borders.btn_phase_next)
        assert borders.phase() == M.STLS

    def test_nothing_moves_while_it_works(self, borders, qtbot):
        borders.terrain.define()
        borders._sync_phases()
        assert "Wait" in borders.lbl_phase.text()
        assert not borders.btn_phase_next.isEnabled()
        assert not borders.btn_phase_back.isEnabled()
        settle(qtbot, borders)
        qtbot.waitUntil(borders.btn_phase_next.isEnabled)

    def test_a_geotiff_chosen_later_reaches_the_page(self, borders, qtbot, files):  # noqa: F811
        press(qtbot, borders, borders.phase_buttons[M.INPUTS])
        other = files["tiff"].with_name("other.tif")
        other.write_bytes(files["tiff"].read_bytes())
        borders.set_inputs(geotiff=other)
        settle(qtbot, borders)
        press(qtbot, borders, borders.phase_buttons[M.BORDERS])
        assert borders.terrain.raster_path == other
        assert borders.terrain.borders is not None


def test_the_last_phase_says_when_it_is_done(borders, qtbot):
    press(qtbot, borders, borders.btn_phase_next)
    borders.terrain.start_print_all(
        borders.terrain.print_all_request(borders.project.stl_dir))
    borders._sync_phases()
    assert borders.phase() == M.STLS                 # not turned out by the run
    settle(qtbot, borders)
    qtbot.waitUntil(lambda: "All done" in borders.lbl_phase.text())
