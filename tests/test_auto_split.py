"""
test_auto_split.py

``lib.LIB_auto_split`` -- the splits that make the border bar fit the bed --
and the Borders tab's Auto Split button.
"""

from dataclasses import replace

import pytest
from shapely.geometry import box

from lib import LIB_auto_split as AS
from lib import LIB_border_plan as BP
from test_border_bar import A, B, C, KM
from test_terrain_editor_borders import _window

MPM = BP.BorderSettings().mpm


@pytest.fixture(scope="module")
def defined():
    """A T of bar about 100 mm across."""
    return BP.define_borders({"A": A, "B": B}, {"C": C}, BP.BorderSettings())


@pytest.fixture(scope="module")
def ringed():
    """One province with bar on every side, as Alberta has."""
    land = box(3_000 * KM, 3_000 * KM, 3_800 * KM, 3_800 * KM)
    return BP.define_borders(
        {"In": land}, {"Out": land.buffer(400 * KM, join_style="mitre")
                       .difference(land)}, BP.BorderSettings())


def on_bed(d, bed_mm, **changes):
    changes.setdefault("lobes", list(d.lobes))
    return replace(d, settings=replace(d.settings, bed_mm=float(bed_mm),
                                       bed_margin_mm=0.0), **changes)


def split(d):
    """What Auto Split finds for ``d``, and ``d`` with it."""
    found = AS.auto_split(d)
    return found, replace(d, splits=[*d.splits, *found.splits])


def sound(d):
    """Every piece fits, holds a connector, and cuts none."""
    return (not d.too_big() and not any(d.bare_flags())
            and not any(d.faults()))


class TestAutoSplit:
    def test_a_bar_that_fits_is_left_alone(self, defined):
        found = AS.auto_split(on_bed(defined, 256))
        assert not found.splits and not found.left

    @pytest.mark.parametrize("bed", [70, 60, 45, 30])
    def test_every_piece_comes_to_fit(self, defined, bed):
        d = on_bed(defined, bed)
        assert d.too_big()
        found, after = split(d)
        assert found.splits and not found.left
        assert sound(after)
        assert d.splits == []                       # the original is untouched

    def test_one_split_where_one_will_do(self, defined):
        found, after = split(on_bed(defined, 70))
        assert len(found.splits) == 1 and len(after.pieces()) == 2

    def test_every_split_is_needed(self, defined):
        d = on_bed(defined, 45)
        after = replace(d, splits=AS.fit_splits(d).splits)
        for i in range(len(after.splits)):
            fewer = replace(after, splits=after.splits[:i] + after.splits[i + 1:])
            assert not sound(fewer)

    def test_a_ring_comes_apart(self, ringed):
        d = on_bed(ringed, 90)
        assert len(d.pieces()) == 1 and d.pieces()[0].interiors
        found, after = split(d)
        assert sound(after)
        # The first cut on a ring parts nothing, so there is one a piece.
        assert len(found.splits) == len(after.pieces()) >= 2

    def test_splits_already_there_are_kept(self, defined):
        first = split(on_bed(defined, 70))[1]
        smaller = on_bed(first, 45)
        found, after = split(smaller)
        assert after.splits[:1] == first.splits and found.splits
        assert sound(after)

    def test_connectors_in_the_way_everywhere(self, defined):
        """Nowhere clear: it says so, and adds nothing."""
        d = on_bed(defined, 60)
        d.lobes = [defined.border.buffer(1.0)]
        found = AS.auto_split(d)
        assert not found.splits and found.left == 1

    def test_no_piece_is_left_without_a_connector(self, defined):
        """Every connector at one end: the other cannot be cut off."""
        lobes = [min(defined.lobes, key=lambda lobe: lobe.centroid.x)]
        d = on_bed(defined, 60, lobes=lobes)
        found, after = split(d)
        assert not found.splits and found.left == 1
        assert sum(after.bare_flags()) == 0

    def test_with_connectors_turned_off(self, defined):
        d = on_bed(defined, 60, lobes=[])
        d.settings = replace(d.settings, connectors=False)
        found, after = split(d)
        assert found.splits and not after.too_big()


class TestSavingAPlate:
    @staticmethod
    def plates(d):
        parts, held = d.pieces(), d.piece_lobes()
        return AS._plates(d, [AS._outline(d, parts[i], held[i])
                              for i in AS._loose(d)], None)

    @pytest.fixture(scope="class")
    def saved(self, defined):
        """The first bed the T's pieces fit, but on more plates than with a
        split more."""
        for bed in (45, 50, 55, 60, 65, 70):
            d = on_bed(defined, bed)
            found = AS.auto_split(d)
            if found.saving:
                return d, found
        pytest.fail("no bed where a split saves a plate")

    def test_the_split_saves_a_plate(self, saved):
        d, found = saved
        fitted = replace(d, splits=AS.fit_splits(d).splits)
        after = replace(d, splits=list(found.splits))
        assert len(found.splits) == len(fitted.splits) + found.saving
        assert self.plates(after) <= self.plates(fitted) - found.saving
        assert sound(after)

    def test_no_piece_hangs_by_one_connector_for_it(self, saved):
        d, found = saved
        fitted = replace(d, splits=AS.fit_splits(d).splits)
        after = replace(d, splits=list(found.splits))
        assert min(map(len, after.piece_lobes())) \
            >= min(2, *map(len, fitted.piece_lobes()))

    def test_pressed_again_it_adds_nothing(self, saved):
        d, found = saved
        again = AS.auto_split(replace(d, splits=list(found.splits)))
        assert not again.splits and not again.saving


class TestButton:
    @pytest.fixture
    def window(self, qtbot, tmp_path, defined):
        window = _window(tmp_path)
        window.apply_borders(on_bed(defined, 256))
        window.bed_margin_spin.setValue(20.0)
        window.bed_spin.setValue(100.0)
        window.tabs.setCurrentIndex(1)
        yield window
        window.close()

    def press(self, qtbot, window):
        window.btn_auto_split.click()
        qtbot.waitUntil(lambda: not window.busy, timeout=30_000)

    def test_it_adds_them_as_one_step(self, qtbot, window):
        assert "press Auto Split" in window.border_problems()[0]
        self.press(qtbot, window)
        added = len(window.borders.splits)
        assert added and window.border_problems() == []
        assert f"Added {added} split(s)" in window.status.text()
        window.undo_connectors()
        assert window.borders.splits == [] and window.borders.too_big()

    def test_nothing_to_do_is_said(self, qtbot, window):
        self.press(qtbot, window)
        before = list(window.borders.splits)
        self.press(qtbot, window)
        assert window.borders.splits == before
        assert "fits the bed already" in window.status.text()

    def test_it_waits_for_borders(self, tmp_path):
        assert not _window(tmp_path).btn_auto_split.isEnabled()

    def test_what_it_cannot_split_is_said(self, qtbot, window):
        window.borders.lobes = [window.borders.border.buffer(1.0)]
        self.press(qtbot, window)
        assert "No splits added" in window.status.text()
        assert "1 piece(s) are still too big" in window.status.text()
