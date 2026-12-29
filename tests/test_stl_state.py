"""
test_stl_state.py

Whether a project's STLs are still what Process All would build
(``LIB_stl_state``), and what each page of UI_terrainprint.py says of it.
"""

import os
import time

import pytest
from shapely.geometry import box

import UI_terrainprint as M
from lib import LIB_stl_state as S
from lib.LIB_print_all import PrintAllReport, ProvincePrint
from lib.LIB_project_state import summarize_project
from test_terrainprint_build import (SIZE, X, Y, clean, define, files,  # noqa: F401
                                     no_real_dialog, settle, shell)

pytestmark = pytest.mark.usefixtures("qapp")


def build(shell):                                                  # noqa: F811
    """As though Process All had run: a file per province, and its record."""
    folder = shell.project.stl_dir
    folder.mkdir(parents=True, exist_ok=True)
    report = PrintAllReport()
    for name in shell.terrain.targets:
        (folder / f"{name}.stl").write_text("solid")
        report.provinces.append(ProvincePrint(name, folder / f"{name}.stl"))
    shell.terrain.printed.emit(report)
    return report


def says(shell):                                                   # noqa: F811
    shell._show_stls()
    return shell.lbl_stls.text(), shell.lbl_stls.toolTip()


@pytest.fixture
def built(shell, qtbot):                                           # noqa: F811
    shell.build()
    define(shell, qtbot)
    build(shell)
    return shell


class TestThenAndNow:
    def test_nothing_built(self, shell):                           # noqa: F811
        assert says(shell)[0] == "○ Not built"

    def test_just_built(self, built):
        assert says(built)[0].startswith("● Up to date — built ")

    def test_it_holds_through_saving_and_opening_again(self, built, tmp_path):
        built.leave_terrain()
        assert built.lbl_stls.text().startswith("● Up to date")
        folder = built.project.folder
        built.close_project()
        assert "● STLs up to date" in M.project_stats(summarize_project(folder))
        built.open_folder(folder)
        assert built.lbl_stls.text().startswith("● Up to date")
        built.build()                       # and with the borders read back
        assert says(built)[0].startswith("● Up to date"), says(built)[1]

    def test_borders_saved_by_an_older_version_are_read(self, built):
        built.leave_terrain()
        folder = built.project.folder
        (built.project.borders_dir / S.SHAPES_NAME).unlink()
        built.close_project()
        built.open_folder(folder)
        assert built.lbl_stls.text().startswith("● Up to date"), \
            built.lbl_stls.toolTip()

    def test_a_province_cleaned_since(self, built, files):         # noqa: F811
        built.leave_terrain()
        clean(built, files["east"], box(X, Y, X + SIZE, Y + SIZE - 40_000))
        text, _ = says(built)
        assert text.startswith("⚠ Out of date")
        assert "Changed since: CAN_East." in text

    def test_a_setting_turned_and_turned_back(self, built, qtbot):
        exag = built.terrain.exag_spin
        was = exag.value()
        exag.setValue(was + 5)
        qtbot.waitUntil(lambda: "Exag was" in built.terrain.lbl_output.text())
        assert not built.terrain.grp_output.isHidden()
        exag.setValue(was)
        qtbot.waitUntil(lambda: "Up to date" in built.terrain.lbl_output.text())

    @pytest.mark.parametrize("control, by", [("bed_spin", 40), ("nozzle_spin", 0.2),
                                             ("cache_spin", 64)])
    def test_what_does_not_reach_a_piece_dates_nothing(self, built, control, by):
        spin = getattr(built.terrain, control)
        spin.setValue(spin.value() + by)
        assert says(built)[0].startswith("● Up to date"), says(built)[1]

    def test_connectors_and_the_borders(self, built):
        terrain = built.terrain
        terrain.borders.lobes.pop()
        assert "The connectors have changed." in says(built)[1]
        terrain.width_spin.setValue(terrain.width_spin.value() + 1)
        assert terrain.borders is None
        assert "not defined now" in says(built)[1]

    def test_another_scale(self, built):
        built.leave_terrain()
        built.scale_spin.setValue(built.scale_spin.value() + 1_000_000)
        assert "Print scale was" in built.lbl_stls.toolTip()

    def test_a_piece_deleted_or_replaced(self, built):
        first, second = sorted(built.project.stl_dir.glob("*.stl"))
        first.unlink()
        text, _ = says(built)
        assert text.startswith("⚠ Incomplete") and first.name in text
        second.write_text("another solid")
        assert "Replaced" in says(built)[1]
        second.unlink()
        assert says(built)[0] == "○ Not built"

    def test_a_run_that_went_wrong(self, built):
        report = build(built)
        report.provinces[0].error, report.cancelled = "no land", True
        built.terrain.printed.emit(report)
        text, tip = says(built)
        assert text.startswith("⚠ Incomplete")
        assert "failed to build" in tip and "stopped before the end" in tip


class TestStartingSettings:
    def test_they_are_what_the_page_opens_with(self, shell):       # noqa: F811
        """Compared with no terrain page open, so they must not drift apart."""
        built = {}

        def catch(folder, inputs, now):
            built.update(now())
            return S.StlState()

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(M, "stl_state", catch)
            M.project_stl_state(shell.project)
        shell.build()
        assert built["settings"] == S.describe_settings(
            **shell.terrain.build_settings())


class TestNoRecord:
    """STLs from before builds were noted."""

    def test_older_than_an_input_is_out_of_date(self, shell, files):  # noqa: F811
        shell.project.stl_dir.mkdir(parents=True, exist_ok=True)
        piece = shell.project.stl_dir / "CAN_East.stl"
        piece.write_text("solid")
        assert says(shell)[0].startswith("? Not known")
        past = time.time() - 3600
        os.utime(piece, (past, past))
        assert "Saved since" in says(shell)[1]

    def test_a_file_of_the_users_own_is_not_a_build(self, shell):  # noqa: F811
        shell.project.stl_dir.mkdir(parents=True, exist_ok=True)
        (shell.project.stl_dir / "Mine.3mf").write_text("x")
        assert says(shell)[0] == "○ Not built"


class TestSingle3mf:
    def test_it_is_kept_and_asked_for(self, shell):                # noqa: F811
        shell.build()
        assert not shell.terrain.chk_single.isChecked()
        shell.terrain.chk_single.setChecked(True)
        request = shell.terrain.print_all_request(shell.project.stl_dir)
        assert request["single_3mf"] and request["title"] == "project"
        shell.terrain._write_settings()
        assert M.cfg("print.single_3mf", config=M.load_files(*M.settings_files()))

    def test_without_bambu_settings_nothing_starts(self, shell, monkeypatch):  # noqa: F811
        shell.build()
        shell.terrain.chk_single.setChecked(True)
        started = []
        monkeypatch.setattr(shell.terrain, "start_print_all", started.append)
        shell.terrain.process_all()
        assert not started and "Bambu Settings" in shell.terrain.status.text()
