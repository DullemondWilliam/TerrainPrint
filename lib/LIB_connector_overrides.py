#!/usr/bin/env python3
"""
LIB_connector_overrides.py

What the user changed of the connectors Define placed, kept so the defaults
can be learned from it.

Nothing is logged click by click: most clicks are on the way to somewhere, and
undone ones say nothing.  A saved Borders folder holds where Define put each
connector (``connector_defaults.geojson``) beside where they ended up
(``connectors.geojson``), and ``overrides`` reads one against the other:

* **kept** -- still where Define put it;
* **adjusted** -- moved, turned or resized;
* **removed** -- Define's, and not there any more;
* **added** -- the user's, near none of Define's.

Which was moved is worked out from where they ended up: one of the user's
within a spacing of one of Define's that is gone, on the same province, counts
as that one moved.  A connector deleted and another added close by therefore
reads as a move, which for a default comes to the same thing.

Each is measured where Define put it and where the user did -- how far to a
third region, to the open end of the bar and to the next connector, and how
much the edge bends there -- so a pattern has something to show up in.

    python -m lib.LIB_connector_overrides [project or borders folder ...]

prints the review of those folders, or of every project in ``Projects``.
Everything stays on this computer.
"""

import argparse
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import median

import numpy as np
import shapely
from shapely.geometry import Point

from lib.LIB_border_connectors import _rings, _safe_union, lobe_at, lobe_pose
from lib.LIB_border_plan import (_BORDER_SETTINGS_KEYS, PRINTER_FIELDS,
                                 BorderSettings, read_borders, saved_crs)
from lib.LIB_connector_rules import owner_of

PROJECTS_DIR = Path(__file__).resolve().parent.parent / "Projects"

KEPT, ADJUSTED, REMOVED, ADDED = "kept", "adjusted", "removed", "added"
#: Below these a connector has not been moved, turned or resized.
_MOVED_MM, _TURNED_DEG, _SIZED = 0.05, 0.5, 0.01
#: Fewer overrides than this and the review says not to read much into it.
ENOUGH = 20


@dataclass(frozen=True)
class Site:
    """A place on the bar's edge.  Lengths are print-mm; None is no such
    thing on this map."""
    third_mm: float | None      #: to the third nearest region: a junction
    open_end_mm: float | None   #: to where the bar ends at water
    next_mm: float | None       #: to the next connector on the same side
    bend_deg: float             #: how much the edge turns over a mouth's width


@dataclass(frozen=True)
class Override:
    """One connector: what became of it, from where to where."""
    action: str
    province: str | None
    default: Site | None        #: None for one the user added
    chosen: Site | None         #: None for one removed
    #: Slid, turned and resized this much from the default.
    moved_mm: float = 0.0
    angle_deg: float = 0.0
    scale: float = 1.0


def overrides(definition) -> list | None:
    """An :class:`Override` for every connector of ``definition``, or None
    where Define's own places were never recorded (saved before 2026-12-27)
    or there is no bar."""
    d = definition
    if d.proposed is None or d.corridor() is None:
        return None
    p = d.settings.connector_params()
    mpm = p.mpm
    defaults = []
    for x, y, angle, scale in d.proposed:
        lobe = lobe_at(d.border, x, y, p, angle, scale)
        defaults.append((Point(x, y), None if lobe is None
                         else owner_of(lobe, d)))
    ended = []
    for lobe in d.lobes:
        x, y, angle, scale = lobe_pose(lobe, d.corridor(), p)
        ended.append((Point(x, y), owner_of(lobe, d), angle, scale))

    # Nearest first, so one left alone is never taken for a neighbour moved.
    reach = d.settings.lobe_spacing_mm * mpm
    pairs = sorted((at.distance(spot), i, j)
                   for i, (at, side) in enumerate(defaults)
                   for j, (spot, owner, _, _) in enumerate(ended)
                   if side == owner and at.distance(spot) <= reach)
    match, taken = {}, set()
    for _, i, j in pairs:
        if i not in match and j not in taken:
            match[i] = j
            taken.add(j)

    site = _Sites(d)
    out = []
    for i, (at, side) in enumerate(defaults):
        was = site(at, [q for k, (q, s) in enumerate(defaults)
                        if k != i and s == side])
        if i not in match:
            out.append(Override(REMOVED, side, was, None))
            continue
        out.append(_ended(site, ended, match[i], was, at, mpm,
                          *d.proposed[i][2:]))
    out += [_ended(site, ended, j, None, None, mpm)
            for j in range(len(ended)) if j not in taken]
    return out


def _ended(site, ended, j, was, at, mpm, turn=0.0, size=1.0) -> Override:
    """Connector ``j`` as it ended up, from ``at`` (None if added), where
    Define had it at ``turn`` and ``size``."""
    spot, owner, angle, scale = ended[j]
    angle, scale = angle - turn, scale / size
    now = site(spot, [q for k, (q, s, _, _) in enumerate(ended)
                      if k != j and s == owner])
    moved = 0.0 if at is None else at.distance(spot) / mpm
    changed = (moved > _MOVED_MM or abs(angle) > _TURNED_DEG
               or abs(scale - 1) > _SIZED)
    action = ADDED if at is None else ADJUSTED if changed else KEPT
    return Override(action, owner, was, now, round(moved, 3),
                    round(angle, 2), round(scale, 3))


class _Sites:
    """Measures places on one definition's bar."""

    def __init__(self, definition):
        d = definition
        self.mpm = d.settings.mpm
        self.half = d.settings.connector_params().mouth_mm * self.mpm / 2
        # The provinces as trimmed, and the regions round them as they came.
        self.regions = [g for g in d.targets.values() if g is not None]
        self.regions += [g for n, g in d.simplified.items()
                         if n not in d.targets and g is not None]
        self.rings = _rings(d.corridor())
        land = _safe_union(self.regions).buffer(0.05 * self.mpm)
        self.open = d.corridor().boundary.difference(land)

    def __call__(self, at, others) -> Site:
        gaps = np.sort(shapely.distance(self.regions, at)) / self.mpm
        ring = min(self.rings, key=at.distance)
        s = ring.project(at)
        a, b, c = (ring.interpolate((s + k * self.half) % ring.length)
                   for k in (-1, 0, 1))
        turn = np.degrees(np.arctan2(c.y - b.y, c.x - b.x)
                          - np.arctan2(b.y - a.y, b.x - a.x))
        return Site(
            third_mm=round(float(gaps[2]), 2) if len(gaps) > 2 else None,
            open_end_mm=None if self.open.is_empty
            else round(self.open.distance(at) / self.mpm, 2),
            next_mm=round(min(map(at.distance, others)) / self.mpm, 2)
            if others else None,
            bend_deg=round(float(abs((turn + 180) % 360 - 180)), 1))


def changed_settings(settings) -> dict:
    """The border settings that are not the shipped ones: config key ->
    (shipped, used).  The printer's own are left out."""
    shipped, used = asdict(BorderSettings()), asdict(settings)
    return {_BORDER_SETTINGS_KEYS[k]: (shipped[k], used[k]) for k in shipped
            if k not in PRINTER_FIELDS and used[k] != shipped[k]}


# ---------------------------------------------------------------------------
# The review
# ---------------------------------------------------------------------------
_MEASURES = (("third_mm", "to a third region (mm)"),
             ("open_end_mm", "to the bar's open end (mm)"),
             ("next_mm", "to the next connector (mm)"),
             ("bend_deg", "bend of the edge (deg)"))


def _middle(sites, name) -> str:
    values = [getattr(s, name) for s in sites if getattr(s, name) is not None]
    return f"{median(values):.1f}" if values else "-"


def review(found: list) -> str:
    """What a list of :class:`Override` adds up to, as text."""
    count = Counter(o.action for o in found)
    proposed = count[KEPT] + count[ADJUSTED] + count[REMOVED]
    if not found:
        return "No connectors."
    share = f" ({100 * count[KEPT] / proposed:.0f}%)" if proposed else ""
    lines = [f"Define placed {proposed}: {count[KEPT]} kept{share}, "
             f"{count[ADJUSTED]} adjusted, {count[REMOVED]} removed. "
             f"{count[ADDED]} added by hand."]
    changed = count[ADJUSTED] + count[REMOVED] + count[ADDED]
    if not changed:
        return lines[0] + " Nothing to learn from yet."
    if changed < ENOUGH:
        lines.append(f"Only {changed} change(s): too few to draw much from.")
    of = {a: [o for o in found if o.action == a]
          for a in (KEPT, ADJUSTED, REMOVED, ADDED)}
    columns = (("kept", [o.default for o in of[KEPT]]),
               ("removed", [o.default for o in of[REMOVED]]),
               ("adjusted from", [o.default for o in of[ADJUSTED]]),
               ("adjusted to", [o.chosen for o in of[ADJUSTED]]),
               ("added", [o.chosen for o in of[ADDED]]))
    lines += ["", "Median place".ljust(30)
              + "".join(name.rjust(15) for name, _ in columns)]
    lines += [label.ljust(30) + "".join(_middle(sites, name).rjust(15)
                                        for _, sites in columns)
              for name, label in _MEASURES]
    if of[ADJUSTED]:
        moved = [o.moved_mm for o in of[ADJUSTED] if o.moved_mm > _MOVED_MM]
        turned = [abs(o.angle_deg) for o in of[ADJUSTED]
                  if abs(o.angle_deg) > _TURNED_DEG]
        sized = [o.scale for o in of[ADJUSTED] if abs(o.scale - 1) > _SIZED]
        told = [f"{len(v)} {what} (median {median(v):.{n}f}{unit})"
                for v, what, n, unit in ((moved, "moved", 1, " mm"),
                                         (turned, "turned", 0, " deg"),
                                         (sized, "resized", 2, "x")) if v]
        lines += ["", "Adjusted: " + ", ".join(told) + "."]
    return "\n".join(lines)


def _folders(paths) -> list:
    """``(name, borders folder)`` for each project or borders folder given."""
    out = []
    for path in map(Path, paths):
        inner = path / "borders"
        folder = inner if (inner / "borders.geojson").is_file() else path
        if (folder / "borders.geojson").is_file():
            out.append((path.resolve().name, folder))
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="What was changed of the connectors Define placed.")
    parser.add_argument("folders", nargs="*",
                        help="projects or saved borders folders "
                             "(default: every project)")
    given = parser.parse_args(argv).folders
    if not given and PROJECTS_DIR.is_dir():
        given = sorted(p for p in PROJECTS_DIR.iterdir() if p.is_dir())
    folders = _folders(given)
    if not folders:
        print("No saved borders found.")
        return 1
    everything, counted = [], 0
    for name, folder in folders:
        print(f"== {name}")
        try:
            definition = read_borders(folder, crs=saved_crs(folder))
            found = overrides(definition)
        except Exception as exc:               # one bad folder is not the rest
            print(f"Not read: {exc}\n")
            continue
        changed = changed_settings(definition.settings)
        if changed:
            print("Settings changed from the shipped ones: " + ", ".join(
                f"{key} {was:g} -> {now:g}"
                for key, (was, now) in changed.items()))
        if found is None:
            print("Saved before Define's own places were recorded: define the "
                  "borders again to start.\n")
            continue
        print(review(found) + "\n")
        everything += found
        counted += 1
    if counted > 1:
        print(f"== All {counted} together\n{review(everything)}")
    return 0


if __name__ == "__main__":
    # A province's name must not stop the review on a console without it.
    sys.stdout.reconfigure(errors="replace")
    raise SystemExit(main())
