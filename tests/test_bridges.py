"""
test_bridges.py

Bridges: strips of bar drawn by hand across water, so an island prints held
to the rest -- what bridge_shape makes of a line (LIB_border_plan), how the
bar takes them in (pieces, connectors, print groups, build_bar), how they
are saved, and drawing them on the Borders tab.

The map is test_print_group.py's: West and East touch along a seam, North
lies along both, and the Isle lies 50 km east of East across open water.
The bridge runs from East to the Isle.

Run with:  ./.venv/Scripts/python.exe -m pytest tests/test_bridges.py -v
"""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from shapely.geometry import LineString

from lib import LIB_border_plan as BP
from lib.LIB_border_bar import build_bar, split_at
from lib.LIB_print_all import print_all
from test_print_group import (GROUP, RES, SPLIT, SURROUNDING, TARGETS,  # noqa: F401
                              TERRAIN, X, Y, S, dem, footprint, to_mm)

#: East coast of East to the Isle, starting and ending on land.
BRIDGE = LineString([(X + S - 10_000, Y + 70_000), (X + S + 60_000, Y + 70_000)])


@pytest.fixture(scope="module")
def base():
    return BP.define_borders(TARGETS, SURROUNDING, BP.BorderSettings())


@pytest.fixture
def defined(base):
    """The borders split at the junction, with the bridge drawn and no
    groups -- fresh for each test."""
    return replace(base, lobes=list(base.lobes), splits=[SPLIT], removed=[],
                   groups=[], bridges=[BP.Bridge(BRIDGE, 2.0)])


def bridge_index(d):
    return d.piece_provinces().index(frozenset({"East", "Isle"}))


class TestBridgeShape:
    def test_it_spans_the_water_and_stops_at_the_coasts(self, base):
        shape, why = BP.bridge_shape(base, BRIDGE, 2.0)
        assert why == ""
        x0, y0, x1, y1 = shape.bounds
        assert (x0, x1) == pytest.approx((X + S, X + S + 50_000))
        assert y1 - y0 == pytest.approx(2.0 * base.settings.mpm)
        for geom in base.targets.values():
            assert shape.intersection(geom).area < 1.0

    def test_running_on_past_the_far_coast_is_let_go(self, base):
        longer = LineString([(X + S - 10_000, Y + 70_000),
                             (X + S + 200_000, Y + 70_000)])
        shape, _ = BP.bridge_shape(base, longer, 2.0)
        assert shape.bounds[2] == pytest.approx(X + S + 50_000)

    @pytest.mark.parametrize("points, says", [
        ([(X + S + 60_000, Y + 70_000), (X + S + 200_000, Y + 70_000)],
         "start and end it on land"),
        ([(X - 150_000, Y + 70_000), (X - 50_000, Y + 70_000)],
         "all on land"),
        ([(X + S + 80_000, Y + 80_000), (X + S - 20_000, Y + 80_000),
          (X + S - 20_000, Y + 55_000), (X + S + 80_000, Y + 55_000)],
         "a bridge for each stretch of water"),
        ([(X + S - 10_000, Y + 70_000), (X + S - 9_000, Y + 70_000)],
         "from one coast to another"),
    ])
    def test_a_bad_bridge_is_refused_with_the_reason(self, base, points, says):
        shape, why = BP.bridge_shape(base, LineString(points), 2.0)
        assert shape is None and says in why


class TestTheBar:
    def test_the_bridge_is_a_piece_of_its_own(self, base, defined):
        assert len(defined.pieces()) == len(replace(
            defined, bridges=[]).pieces()) + 1
        assert defined.corridor().area > base.border.area
        assert defined.border is base.border          # Define's, untouched

    def test_without_a_group_it_is_loose_and_bare(self, defined):
        i = bridge_index(defined)
        assert defined.group_flags()[i] is None
        assert defined.bare_flags()[i]                 # nothing holds it

    def test_in_a_group_it_is_fused_in(self, defined):
        defined.groups = BP.check_groups([GROUP], defined.targets)
        i = bridge_index(defined)
        assert defined.group_flags()[i] == 0
        assert not defined.bare_flags()[i]
        assert i in defined.group_pieces(0)

    def test_the_fused_bar_reaches_the_island(self, defined):
        defined.groups = BP.check_groups([GROUP], defined.targets)
        bar = build_bar(defined)
        mpm = defined.settings.mpm
        isle = to_mm(defined.targets["Isle"], bar.origin_m, mpm)
        fused = footprint(bar.groups[0])
        assert fused.intersection(isle).area > 0        # reaches under it
        assert bar.groups[0].is_watertight

    def test_it_can_be_split(self, defined):
        cut, why = split_at(defined, X + S + 25_000, Y + 70_000 + 8_000)
        assert why == ""
        before = len(defined.pieces())
        defined.splits = defined.splits + [cut]
        assert len(defined.pieces()) == before + 1

    def test_a_bridge_left_joining_nothing_is_not_bar(self, defined):
        defined.bridges = [BP.Bridge(LineString(
            [(X + S + 60_000, Y + 70_000), (X + S + 200_000, Y + 70_000)]),
            2.0)]
        assert defined.bridge_shapes() == [None]
        assert defined.corridor() is defined.border


class TestSaved:
    def test_bridges_come_back_with_the_borders(self, defined, tmp_path):
        defined.bridges = [BP.Bridge(BRIDGE, 1.5)]
        BP.write_borders(defined, tmp_path)
        loaded = BP.read_borders(tmp_path, defined.settings)
        (bridge,) = loaded.bridges
        assert bridge.width_mm == 1.5
        assert bridge.line.equals_exact(BRIDGE, 1e-6)
        assert loaded.bridge_shapes()[0] is not None
        assert len(loaded.pieces()) == len(defined.pieces())

    def test_the_saved_corridor_has_no_bridge_in_it(self, defined, tmp_path):
        BP.write_borders(defined, tmp_path)
        loaded = BP.read_borders(tmp_path, defined.settings)
        assert loaded.border.area == pytest.approx(defined.border.area,
                                                   rel=1e-6)

    def test_no_bridges_leaves_no_file(self, defined, tmp_path):
        BP.write_borders(defined, tmp_path)
        defined.bridges = []
        BP.write_borders(defined, tmp_path)
        assert not (tmp_path / BP.BRIDGES_NAME).exists()


class TestProcessAll:
    def test_the_island_is_held_by_the_group_border(self, base, dem,  # noqa: F811
                                                    tmp_path):
        d = replace(base, lobes=list(base.lobes), splits=[SPLIT], removed=[],
                    groups=BP.check_groups([GROUP], base.targets),
                    bridges=[BP.Bridge(BRIDGE, 2.0)])
        report = print_all(dem, tmp_path / "out", dict(d.targets),
                           tmp_path / "work", definition=d, res_m=RES,
                           terrain=TERRAIN)
        assert not report.failed and not report.bar_error
        (group,) = report.groups
        assert not group.error and group.bed_fits
        west, east, isle, border = (footprint(p.mesh) for p in group.parts)
        assert isle.intersection(border).area > 0
        assert east.intersection(border).area > 0


# -- the Borders tab ---------------------------------------------------------
import UI_terrain_editor as U                              # noqa: E402
from test_print_group_ui import _regions                   # noqa: E402


@pytest.fixture
def window(tmp_path, base, qtbot, qapp, monkeypatch):
    monkeypatch.setattr(U.QMessageBox, "critical", lambda *a, **k: None)
    monkeypatch.setattr(U.QMessageBox, "warning", lambda *a, **k: None)
    w = U.TerrainEditorTester()
    qtbot.addWidget(w)
    w.add_regions(_regions(tmp_path, TARGETS), "target")
    w.add_regions(_regions(tmp_path, SURROUNDING), "surrounding")
    w.apply_borders(replace(base, lobes=list(base.lobes), splits=[SPLIT],
                            removed=[], groups=[], bridges=[]))
    w.tabs.setCurrentIndex(1)
    w.btn_draw_bridge.setChecked(True)
    return w


def draw(window, *points):
    for x, y in points[:-1]:
        window.click_bridges(x, y)
    window.click_bridges(*points[-1], finish=True)


ACROSS = ((X + S - 10_000, Y + 70_000), (X + S + 60_000, Y + 70_000))


class TestDrawing:
    def test_the_tool_waits_for_the_borders(self, tmp_path, qtbot, qapp):
        w = U.TerrainEditorTester()
        qtbot.addWidget(w)
        w.add_regions(_regions(tmp_path, TARGETS), "target")
        assert not w.btn_draw_bridge.isEnabled()

    def test_clicks_then_a_double_click_lay_a_bridge(self, window):
        draw(window, *ACROSS)
        (bridge,) = window.borders.bridges
        assert bridge.width_mm == window.borders.settings.width_mm
        assert "Added a bridge" in window.status.text()
        assert "1 bridge(s)" in window.border_report.text()
        assert window._selected_bridge == 0
        assert window.btn_remove_bridge.isEnabled()

    def test_outside_a_group_it_says_nothing_holds_it(self, window):
        draw(window, *ACROSS)
        assert "put the provinces it joins in a print group" in             window.status.text()
        window.btn_draw_bridge.setChecked(False)
        window.add_group("Pair", ("West", "East", "Isle"))
        window.btn_draw_bridge.setChecked(True)
        window.borders.bridges = []
        draw(window, *ACROSS)
        assert window.status.text().startswith("Added a bridge.")
        assert "Nothing holds it" not in window.status.text()

    def test_a_click_back_on_the_last_point_finishes(self, window):
        window.click_bridges(*ACROSS[0])
        window.click_bridges(*ACROSS[0])            # one point: not a bridge
        assert window._bridge_points == [ACROSS[0]]
        window.click_bridges(*ACROSS[1])
        window.click_bridges(ACROSS[1][0] + 1.0, ACROSS[1][1])
        (bridge,) = window.borders.bridges
        assert list(bridge.line.coords) == list(ACROSS)
        assert window._bridge_points == []

    def test_the_tail_of_that_double_click_starts_nothing(self, window):
        for point in (ACROSS[0], ACROSS[1], ACROSS[1]):
            window.click_bridges(*point)
        window.click_bridges(*ACROSS[1], finish=True)
        assert window._bridge_points == []
        assert window.status.text().startswith("Added a bridge.")

    def test_double_clicking_the_last_point_on_the_map(self, window, qtbot):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        window.resize(1800, 1100)
        window.show()
        qtbot.waitExposed(window)
        window.ax.set_xlim(X + S - 60_000, X + S + 110_000)
        window.ax.set_ylim(Y, Y + 140_000)
        window.canvas.draw()

        def at(x, y):
            px, py = window.ax.transData.transform((x, y))
            ratio = window.canvas.devicePixelRatioF()
            return QPoint(round(px / ratio),
                          round(window.canvas.height() - py / ratio))

        QTest.mouseClick(window.canvas, Qt.LeftButton, pos=at(*ACROSS[0]))
        QTest.mouseClick(window.canvas, Qt.LeftButton, pos=at(*ACROSS[1]))
        assert len(window._bridge_points) == 2 and not window.borders.bridges
        last = at(*ACROSS[1])                     # double-click it
        QTest.mouseClick(window.canvas, Qt.LeftButton, pos=last)
        QTest.mouseDClick(window.canvas, Qt.LeftButton, pos=last)
        QTest.mouseRelease(window.canvas, Qt.LeftButton, pos=last)
        (bridge,) = window.borders.bridges
        assert len(bridge.line.coords) == 2
        assert window._bridge_points == []
        assert window.status.text().startswith("Added a bridge.")

    def test_enter_finishes_and_esc_lets_go(self, window):
        window.click_bridges(*ACROSS[0])
        window._on_key(SimpleNamespace(key="escape"))
        assert window._bridge_points == [] and not window.borders.bridges
        for point in ACROSS:
            window.click_bridges(*point)
        window._on_key(SimpleNamespace(key="enter"))
        assert len(window.borders.bridges) == 1

    def test_a_bad_bridge_is_refused_with_the_reason(self, window):
        draw(window, (X + S + 60_000, Y + 70_000), (X + S + 200_000, Y + 70_000))
        assert window.borders.bridges == []
        assert "No bridge added" in window.status.text()

    def test_a_click_on_a_bridge_selects_it_and_remove_takes_it(self, window):
        draw(window, *ACROSS)
        window.select_bridge(None)
        window.click_bridges(X + S + 25_000, Y + 70_000)
        assert window._selected_bridge == 0 and not window._bridge_points
        window.remove_bridge()
        assert window.borders.bridges == []

    def test_drawing_and_removing_are_undo_steps(self, window):
        draw(window, *ACROSS)
        window.remove_bridge()
        window.undo_connectors()
        assert len(window.borders.bridges) == 1
        window.undo_connectors()
        assert window.borders.bridges == []
        window.redo_connectors()
        assert len(window.borders.bridges) == 1

    def test_it_is_drawn_and_the_bar_goes_stale(self, window):
        window.bar = object()
        draw(window, *ACROSS)
        assert window.bar is None
        shape = window.borders.bridge_shapes()[0]
        drawn = [a for a in window._lobe_artists if isinstance(a, U.PathPatch)
                 and a.get_zorder() == 1.1]
        assert len(drawn) == 1
        assert drawn[0].get_path().get_extents().width == pytest.approx(
            shape.bounds[2] - shape.bounds[0])

    def test_one_tool_at_a_time(self, window):
        window.btn_edit_splits.setChecked(True)
        assert not window.btn_draw_bridge.isChecked()
        window.btn_draw_bridge.setChecked(True)
        assert not window.btn_edit_splits.isChecked()

    def test_define_again_keeps_the_bridges(self, window, base):
        draw(window, *ACROSS)
        window._on_borders(replace(base, lobes=list(base.lobes), splits=[],
                                   removed=[], groups=[], bridges=[]))
        assert len(window.borders.bridges) == 1

    def test_they_outlast_a_setting_changed_before_define(self, window, base):
        draw(window, *ACROSS)
        window._invalidate_borders()
        assert window.borders is None
        window._on_borders(replace(base, lobes=list(base.lobes), splits=[],
                                   removed=[], groups=[], bridges=[]))
        assert len(window.borders.bridges) == 1
