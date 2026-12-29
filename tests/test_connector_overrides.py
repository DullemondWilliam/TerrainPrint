"""
test_connector_overrides.py

What the user changed of the connectors Define placed, read off a saved folder.
"""

import copy
import json

import pytest
from shapely.geometry import box

from lib import LIB_border_plan as BP
from lib import LIB_connector_overrides as O
from lib.LIB_border_carry import _anchor, _pose, redefine_borders
from lib.LIB_connector_rules import place_connector

S = BP.BorderSettings()
MM = S.mpm
MAP = {"W": box(-100 * MM, 0, 0, 100 * MM), "E": box(0, 0, 100 * MM, 100 * MM)}


@pytest.fixture(scope="module")
def made():
    return BP.define_borders(MAP, {}, S)


@pytest.fixture
def edited(made):
    """One connector moved 3 mm, one turned, one removed and one added."""
    d = copy.copy(made)
    east = [i for i, lobe in enumerate(made.lobes)
            if lobe.intersects(made.targets["E"])]
    lobes = list(made.lobes)
    x, y = _anchor(lobes[east[0]], made)
    lobes[east[0]] = place_connector(made, x, y + 3 * MM, ignore=east[0],
                                     allow_faults=True)[0]
    x, y = _anchor(lobes[east[2]], made)
    lobes[east[2]] = place_connector(made, x, y, ignore=east[2], angle_deg=12,
                                     allow_faults=True)[0]
    x, y = _anchor(lobes[east[4]], made)
    del lobes[east[4]]
    west = place_connector(made, -1 * MM, 99 * MM, allow_faults=True)[0]
    d.lobes = lobes + [west]
    d.lobes_edited = True
    return d


def counts(found):
    return {a: sum(o.action == a for o in found)
            for a in (O.KEPT, O.ADJUSTED, O.REMOVED, O.ADDED)}


def test_untouched_is_all_kept(made):
    found = O.overrides(made)
    assert counts(found) == {"kept": len(made.lobes), "adjusted": 0,
                             "removed": 0, "added": 0}
    assert "Nothing to learn" in O.review(found)


def test_each_change_is_told_apart(edited, made):
    found = O.overrides(edited)
    assert counts(found) == {"kept": len(made.lobes) - 3, "adjusted": 2,
                             "removed": 1, "added": 1}
    moved, turned = sorted((o for o in found if o.action == O.ADJUSTED),
                           key=lambda o: o.angle_deg)
    assert moved.moved_mm == pytest.approx(3, abs=0.01) and moved.scale == 1
    assert turned.angle_deg == pytest.approx(12, abs=0.1)
    assert turned.moved_mm < 0.05
    assert {o.province for o in found} == {"E", "W"}


def test_places_are_measured(edited):
    added = next(o for o in O.overrides(edited) if o.action == O.ADDED)
    assert added.default is None
    assert added.chosen.open_end_mm == pytest.approx(1, abs=0.2)
    assert added.chosen.bend_deg > 20            # beside the bar's corner
    assert added.chosen.third_mm is None         # two provinces, no junction


def test_a_junction_is_near_a_third_region(made):
    north = box(-100 * MM, 100 * MM, 100 * MM, 200 * MM)
    d = BP.define_borders({**MAP, "N": north}, {}, S)
    thirds = [o.default.third_mm for o in O.overrides(d)]
    assert min(thirds) < 15 and max(thirds) > 50


def test_a_saved_folder_gives_the_same_answer(edited, tmp_path):
    BP.write_borders(edited, tmp_path)
    assert counts(O.overrides(BP.read_borders(tmp_path))) \
        == counts(O.overrides(edited))


def test_a_reload_does_not_forget_what_was_changed(edited):
    new, _ = redefine_borders(MAP, {}, S, edited)
    assert counts(O.overrides(new)) == counts(O.overrides(edited))


def test_a_folder_from_before_is_unknown_not_unchanged(edited, tmp_path):
    BP.write_borders(edited, tmp_path)
    (tmp_path / BP.DEFAULTS_NAME).unlink()
    assert O.overrides(BP.read_borders(tmp_path)) is None


def test_a_reload_starts_the_record_of_one_without(edited, made, tmp_path):
    """And counts as the user's only what they changed, on a map where Define
    places them as it did then."""
    BP.write_borders(edited, tmp_path)
    (tmp_path / BP.DEFAULTS_NAME).unlink()
    new, _ = redefine_borders(MAP, {}, S, BP.read_borders(tmp_path))
    assert counts(O.overrides(new)) == counts(O.overrides(edited))
    BP.write_borders(new, tmp_path)
    assert O.overrides(BP.read_borders(tmp_path)) is not None


def test_one_define_turned_and_shrank_is_kept_not_adjusted(made, tmp_path):
    """The default is the pose it was given, not square and full size."""
    d = copy.copy(made)
    x, y = _anchor(made.lobes[0], made)
    d.lobes = [place_connector(made, x, y, ignore=0, angle_deg=30, scale=0.8,
                               allow_faults=True)[0]] + made.lobes[1:]
    d.placed = d.proposed = [_pose(lobe, d) for lobe in d.lobes]
    BP.write_borders(d, tmp_path)
    back = BP.read_borders(tmp_path)
    assert not any(back.by_hand())
    assert counts(O.overrides(back))["kept"] == len(d.lobes)
    again, _ = redefine_borders(MAP, {}, S, back)
    assert not any(again.by_hand())
    assert counts(O.overrides(again))["kept"] == len(d.lobes)


def test_a_record_without_turns_reads_as_square(made, tmp_path):
    BP.write_borders(made, tmp_path)
    path = tmp_path / BP.DEFAULTS_NAME
    data = json.loads(path.read_text(encoding="utf-8"))
    for feature in data["features"]:
        del feature["properties"]["angle_deg"], feature["properties"]["scale"]
    path.write_text(json.dumps(data), encoding="utf-8")
    assert counts(O.overrides(BP.read_borders(tmp_path)))["kept"] \
        == len(made.lobes)


def test_changed_settings_leave_the_printer_out():
    used = BP.replace(S, width_mm=3.0, bed_mm=300.0)
    assert O.changed_settings(used) == {"borders.width_mm": (S.width_mm, 3.0)}


def test_the_command_reviews_projects_and_survives_a_bad_one(
        edited, made, tmp_path, capsys):
    BP.write_borders(edited, tmp_path / "One" / "borders")
    BP.write_borders(made, tmp_path / "Two" / "borders")
    bad = tmp_path / "Bad"
    bad.mkdir()
    (bad / "borders.geojson").write_text("no", encoding="utf-8")
    assert O.main([str(tmp_path / n) for n in ("Bad", "One", "Two")]) == 0
    said = capsys.readouterr().out
    assert "Not read" in said and "== All 2 together" in said
    assert "1 removed" in said and "too few" in said
    assert O.main([str(tmp_path)]) == 1
