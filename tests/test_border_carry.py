"""
test_border_carry.py

Defining the borders again after a province changed: what was done by hand is
put back, and what no longer fits is kept in red rather than dropped.
"""

import copy
import json

import geopandas as gpd
import pytest
from shapely.geometry import Point, box

from lib import LIB_border_carry
from lib import LIB_border_plan as BP
from lib.LIB_border_bar import split_at
from lib.LIB_border_carry import _anchor, redefine_borders
from lib.LIB_connector_rules import place_connector, reshape_connectors

S = BP.BorderSettings()
MM = S.mpm
#: Two provinces 100 mm square, meeting along x = 0.
W, E = box(-100 * MM, 0, 0, 100 * MM), box(0, 0, 100 * MM, 100 * MM)


def moved_border(mm):
    """The two of them with the border between them ``mm`` further east."""
    x = mm * MM
    return {"W": box(-100 * MM, 0, x, 100 * MM), "E": box(x, 0, 100 * MM, 100 * MM)}


@pytest.fixture(scope="module")
def made():
    return BP.define_borders({"W": W, "E": E}, {}, S)


@pytest.fixture
def old(made):
    """The module's definition, free to be edited."""
    d = copy.copy(made)
    d.lobes, d.placed, d.splits = list(made.lobes), list(made.placed), []
    d.removed, d.bridges, d.groups = [], [], []
    d.proposed = list(made.proposed)
    return d


def by_hand(d, x_mm, y_mm, **pose):
    """Put a connector on ``d`` there, whatever the rules say of it."""
    lobe, _ = place_connector(d, x_mm * MM, y_mm * MM, allow_faults=True, **pose)
    d.lobes = d.lobes + [lobe]
    d.lobes_edited = True
    return lobe


def spots(d):
    """Each connector's place on the edge, in print-mm."""
    return sorted(tuple(round(v / MM, 2) for v in _anchor(lobe, d))
                  for lobe in d.lobes)


def on_side(d, name):
    return [lobe for lobe in d.lobes if lobe.intersects(d.targets[name])]


class TestByHand:
    def test_define_places_none_by_hand(self, made):
        assert made.lobes and not any(made.by_hand())

    def test_one_added_moved_or_turned_is(self, old):
        old.lobes = old.lobes[:1]
        x, y = _anchor(old.lobes[0], old)
        by_hand(old, 1, 50)
        turned, _ = place_connector(old, x, y, ignore=0, angle_deg=10,
                                    allow_faults=True)
        assert old.by_hand() == [False, True]
        old.lobes = [turned]
        assert old.by_hand() == [True]

    def test_a_new_shape_does_not_make_them_so(self, old):
        new = BP.replace(S, lobe_depth_mm=4.0, lobe_width_mm=2.0)
        old.lobes, _ = reshape_connectors(old, new)
        old.settings = new
        assert not any(old.by_hand())

    def test_a_saved_folder_remembers(self, old, tmp_path):
        by_hand(old, 1, 50)
        BP.write_borders(old, tmp_path)
        back = BP.read_borders(tmp_path)
        assert back.by_hand() == old.by_hand()
        assert sum(back.by_hand()) == 1

    def test_an_older_folder_counts_them_all(self, old, tmp_path):
        BP.write_borders(old, tmp_path)
        path = tmp_path / "connectors.geojson"
        data = json.loads(path.read_text(encoding="utf-8"))
        for feature in data["features"]:
            del feature["properties"]["by_hand"]
        path.write_text(json.dumps(data), encoding="utf-8")
        assert "by_hand" not in gpd.read_file(path).columns
        assert all(BP.read_borders(tmp_path).by_hand())


class TestConnectors:
    def test_nothing_changed_puts_everything_back(self, old):
        del old.lobes[2]
        by_hand(old, 1, 46, angle_deg=8)       # between two of Define's own
        before = spots(old)
        new, report = redefine_borders({"W": W, "E": E}, {}, S, old)
        assert spots(new) == before
        assert new.by_hand().count(True) == report.by_hand == 1
        assert report.misfits == 0 and new.lobes_edited

    def test_a_deleted_one_stays_deleted(self, old):
        gone = _anchor(old.lobes.pop(3), old)
        new, _ = redefine_borders(moved_border(1), {}, S, old)
        assert len(new.lobes) == len(old.lobes)
        assert all(abs(y - gone[1] / MM) > 1 or (x > 1) != (gone[0] > 0)
                   for x, y in spots(new))

    @pytest.mark.parametrize("mm", [-2, -0.5, 0.5, 2])
    def test_they_follow_the_border_on_the_same_side(self, old, mm):
        # Two millimetres is the corridor's width: the bar's other edge is
        # then exactly where this one was.
        old.lobes = []
        by_hand(old, 1, 50, angle_deg=8, scale=0.9)
        new, report = redefine_borders(moved_border(mm), {}, S, old)
        assert spots(new) == [(1 + mm, 50)]
        assert on_side(new, "E") == new.lobes and not on_side(new, "W")
        _, _, angle, scale = BP.lobe_pose(new.lobes[0], new.border,
                                          S.connector_params())
        assert angle == pytest.approx(8, abs=0.01)
        assert scale == pytest.approx(0.9, abs=1e-3)
        assert report.misfits == 0

    def test_one_whose_border_has_gone_is_kept_in_red(self, old):
        old.lobes = []
        lobe = by_hand(old, 1, 50)
        new, report = redefine_borders(moved_border(30), {}, S, old)
        assert new.lobes[0].equals(lobe)
        assert new.faults()[0] and report.misfits == 1
        assert "1 no longer fitting (red)" in report.text()

    def test_one_that_no_longer_fits_is_kept_in_red(self, old):
        """The border still runs there, but the land behind it has gone."""
        old.lobes = []
        by_hand(old, 1, 50)
        bay = E.difference(box(2 * MM, 45 * MM, 100 * MM, 55 * MM))
        new, report = redefine_borders({"W": W, "E": bay}, {}, S, old)
        assert new.faults()[0] and report.misfits == 1

    def test_defines_own_are_let_go_instead(self, old):
        old.lobes_edited = True
        new, report = redefine_borders(moved_border(30), {}, S, old)
        assert new.lobes and not any(new.faults())
        assert report.by_hand == report.misfits == 0

    def test_a_new_stretch_of_border_gets_defines_own(self, old):
        old.lobes = []                         # all deleted: that is respected
        north = box(-100 * MM, 100 * MM, 100 * MM, 200 * MM)
        new, _ = redefine_borders({"W": W, "E": E, "N": north}, {}, S, old)
        assert on_side(new, "N")
        assert not [xy for xy in spots(new) if xy[1] < 90]
        assert not any(new.faults()) and not any(new.by_hand())

    def test_the_old_definition_is_left_alone(self, old):
        by_hand(old, 1, 50)
        lobes, splits = list(old.lobes), list(old.splits)
        redefine_borders(moved_border(1), {}, S, old)
        assert old.lobes == lobes and old.splits == splits

    def test_at_another_scale_they_keep_their_printed_size(self, old):
        old.lobes = []
        by_hand(old, 1, 50)
        half = BP.replace(S, scale=S.scale / 2)
        new, _ = redefine_borders({"W": W, "E": E}, {}, half, old)
        _, _, _, scale = BP.lobe_pose(new.lobes[0], new.border,
                                      half.connector_params())
        assert scale == pytest.approx(1.0, abs=1e-3)

    def test_with_no_corridor_left_nothing_is_put_back(self, old):
        cut, why = split_at(old, 0, 50 * MM)
        old.lobes, old.splits = [], [cut] if cut is not None else []
        apart = {"W": W, "E": box(50 * MM, 0, 100 * MM, 100 * MM)}
        new, report = redefine_borders(apart, {}, S, old)
        assert new.border is None and not new.lobes
        assert report.splits_lost == len(old.splits)


class TestTheRest:
    @pytest.fixture
    def split(self, old):
        """The bar without connectors, cut at 30 and 60 mm, the end off."""
        old.lobes = []
        for y in (30, 60):
            cut, why = split_at(old, 0, y * MM)
            assert cut is not None, why
            old.splits = old.splits + [cut]
        old.removed = [Point(0, 80 * MM)]
        return old

    def test_splits_and_removed_pieces_come_back(self, split):
        new, report = redefine_borders({"W": W, "E": E}, {}, S, split)
        assert [c.equals(o) for c, o in zip(new.splits, split.splits)] == [True] * 2
        assert new.removed_flags().count(True) == 1 and len(new.pieces()) == 3
        assert report.splits_lost == report.removals_lost == 0

    def test_a_split_is_cut_afresh_where_the_border_moved(self, split):
        new, report = redefine_borders(moved_border(1.5), {}, S, split)
        assert len(new.pieces()) == 3 and report.splits_lost == 0

    def test_what_is_lost_is_counted(self, split):
        new, report = redefine_borders(moved_border(30), {}, S, split)
        assert not new.splits and not new.removed
        assert "2 split(s), 1 removed piece(s)" in report.text()

    def test_a_removal_never_takes_more_than_it_did(self, split, monkeypatch):
        """With the splits beside it lost, its point lies in the whole bar."""
        monkeypatch.setattr(LIB_border_carry, "_carry_splits", lambda old, new: 2)
        new, report = redefine_borders({"W": W, "E": E}, {}, S, split)
        assert len(new.pieces()) == 1
        assert not new.removed and report.removals_lost == 1

    def test_groups_keep_the_members_still_printed(self, old):
        old.groups = [BP.PrintGroup("Both", ("W", "E"))]
        new, report = redefine_borders({"W": W, "E": E}, {}, S, old)
        assert new.groups == old.groups and report.groups_lost == 0
        new, report = redefine_borders({"W": W}, {"E": E}, S, old)
        assert not new.groups and report.groups_lost == 1


def test_provinces_a_hair_apart_still_get_their_corridor():
    """BC and the NWT, as cleaned: the same border to a few micrometres."""
    west = box(-100 * MM, 0, 5e-6, 100 * MM)
    east = box(0, 3e-6, 100 * MM, 100 * MM)
    d = BP.define_borders({"W": west, "E": east}, {}, S)
    assert d.border.area == pytest.approx(100 * S.width_mm * MM ** 2, rel=0.01)
    assert on_side(d, "W") and on_side(d, "E")
