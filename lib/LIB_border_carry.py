#!/usr/bin/env python3
"""
LIB_border_carry.py

Defining the borders again after a province has changed, without losing what
was done to them by hand.

``redefine_borders`` runs Define on the new shapes and then puts the old
definition's work back on the new corridor (``carry_over``):

* a connector placed, turned or resized by hand goes back on the edge it hung
  from, following it up to ``FOLLOW_WIDTHS`` corridor widths, on the same
  province.  One that breaks a rule there, or whose edge has gone, is kept
  all the same: it is drawn red until it is fixed or deleted;
* a connector Define placed goes back too, but one that no longer fits is
  let go, and Define's new ones may fill its place;
* where the old bar had no connector, none is added, since it may have been
  deleted on purpose.  Define's new ones go only on stretches of bar that
  were not there before;
* splits, removed pieces, bridges and print groups go back where they still
  mean the same thing, and are counted as lost where they do not.

Pure geometry, no Qt.
"""

import math
from dataclasses import dataclass

from shapely import affinity
from shapely.geometry import LineString, Point

from lib.LIB_border_bar import split_at
from lib.LIB_border_connectors import (_rings, generate_lobes, lobe_at,
                                       lobe_pose)
from lib.LIB_border_plan import (EPSG_WORKING, PrintGroup, bridge_shape,
                                 define_borders)
from lib.LIB_connector_rules import _standing_lobes, owner_of

#: How far an edge may have moved, in corridor widths, and still be taken for
#: the same edge.
FOLLOW_WIDTHS = 2.0
#: How much of a split's old crossing it must still cross to stay as it was.
_CROSSING_FRAC = 0.9
#: How much bigger the piece under a removal may be than the one taken out.
#: Past this a split beside it has gone, and more bar would go than was asked.
_PIECE_GROWTH = 1.5
#: Two connectors are in one of Define's rows if they are a whole number of
#: spacings apart, up to this many, to within this (mm).
_ROW_REACH = 3
_ROW_MM = 0.12


@dataclass(frozen=True)
class CarryReport:
    """What :func:`carry_over` put back, and what it could not."""
    by_hand: int = 0            #: connectors placed by hand, all of them kept
    misfits: int = 0            #: how many of those are red
    splits_lost: int = 0
    removals_lost: int = 0
    bridges_lost: int = 0
    groups_lost: int = 0

    def text(self) -> str:
        """The status line's account of it."""
        text = "Borders defined again from the new shapes."
        if self.by_hand:
            text += f" {self.by_hand} connector(s) of yours kept"
            if self.misfits:
                text += (f", {self.misfits} no longer fitting (red): move, "
                         "turn, resize or delete them")
            text += "."
        lost = [f"{n} {what}" for n, what in (
            (self.splits_lost, "split(s)"),
            (self.removals_lost, "removed piece(s)"),
            (self.bridges_lost, "bridge(s)"),
            (self.groups_lost, "print group(s)")) if n]
        if lost:
            text += f" Could not be put back: {', '.join(lost)}."
        return text


def redefine_borders(targets: dict, surrounding: dict, settings, old,
                     crs=EPSG_WORKING) -> tuple:
    """``define_borders``, with the hand work in ``old`` put back:
    ``(definition, CarryReport)``.  All of it is in ``crs``."""
    new = define_borders(targets, surrounding, settings, crs)
    return new, carry_over(old, new)


def carry_over(old, new) -> CarryReport:
    """Put ``old``'s hand work on ``new``, a definition Define has just made,
    in place.  ``old`` is not changed."""
    new.bridges = [b for b in old.bridges
                   if bridge_shape(new, b.line, b.width_mm)[0] is not None]
    new.groups = _groups(old.groups, new.targets)
    new.lobes_edited = old.lobes_edited
    mine = splits_lost = removals_lost = 0
    if new.corridor() is None or old.corridor() is None:
        splits_lost, removals_lost = len(old.splits), len(old.removed)
    else:
        fresh = new.lobes
        by_hand, placed, gaps = [], [], []
        if new.settings.connectors:
            for lobe, hand in zip(old.lobes, old.by_hand()):
                moved = _follow(lobe, old, new)
                if hand:
                    by_hand.append(moved or _left_behind(lobe, old, new))
                elif moved is not None:
                    placed.append(moved)
                else:
                    gaps.append(_anchor(lobe, old))
        mine = len(by_hand)
        # The splits before Define's own connectors: a split was put where
        # it is on purpose, and one of those is not worth losing it for.
        new.lobes = by_hand
        splits_lost = _carry_splits(old, new)
        kept = _stand(placed, new)
        standing = set(map(id, kept))
        gaps += [_anchor(lobe, new) for lobe in placed
                 if id(lobe) not in standing]
        new.lobes = by_hand + kept
        added = _stand(_wanted(fresh, old, new, gaps), new)
        new.lobes = new.lobes + added
        new.placed = [_pose(lobe, new) for lobe in kept + added]
        new.proposed = _proposed(old, new)
        removals_lost = _carry_removals(old, new)
    return CarryReport(
        by_hand=mine, misfits=sum(1 for code in new.faults()[:mine] if code),
        splits_lost=splits_lost, removals_lost=removals_lost,
        bridges_lost=len(old.bridges) - len(new.bridges),
        groups_lost=len(old.groups) - len(new.groups))


# ---------------------------------------------------------------------------
# Connectors
# ---------------------------------------------------------------------------
def _reach_m(definition) -> float:
    """How far from its old place an edge is still looked for (metres)."""
    s = definition.settings
    return FOLLOW_WIDTHS * s.width_mm * s.mpm


def _pose(lobe, definition) -> tuple:
    """Where ``lobe`` meets the corridor edge, its turn and its size."""
    return lobe_pose(lobe, definition.corridor(),
                     definition.settings.connector_params())


def _anchor(lobe, definition) -> tuple:
    """Where ``lobe`` meets the corridor edge."""
    return _pose(lobe, definition)[:2]


def _direction(lobe) -> tuple:
    """Root to far end, not normalised."""
    c = lobe.exterior.coords
    return ((c[1][0] + c[2][0] - c[0][0] - c[3][0]) / 2,
            (c[1][1] + c[2][1] - c[0][1] - c[3][1]) / 2)


def _follow(lobe, old, new):
    """
    ``lobe`` on the new corridor, turned and sized as it was, or None where
    the edge it hung from has gone.

    The edge is looked for straight across the old one, so a turned connector
    does not slip along the border as it follows.  The nearest edge would not
    do: a border that moved by a corridor's width puts the bar's
    other edge there, and the connector would face the wrong province.
    """
    x, y, angle, scale = lobe_pose(lobe, old.corridor(),
                                   old.settings.connector_params())
    dx, dy = _direction(lobe)
    length = (dx * dx + dy * dy) ** 0.5
    ux, uy = dx / length, dy / length
    turn = math.radians(-angle)                # back to square to the edge
    nx = ux * math.cos(turn) - uy * math.sin(turn)
    ny = ux * math.sin(turn) + uy * math.cos(turn)
    reach = _reach_m(new)
    across = LineString([(x - nx * reach, y - ny * reach),
                         (x + nx * reach, y + ny * reach)])
    here = Point(x, y)
    owner = owner_of(lobe, old)
    if owner is not None and owner not in new.targets:
        return None
    crossings = across.intersection(new.corridor().boundary)
    points = [Point(g.coords[0]) for g in getattr(crossings, "geoms",
                                                  [crossings])
              if not g.is_empty]
    for point in sorted(points, key=here.distance):
        moved = lobe_at(new.corridor(), point.x, point.y,
                        new.settings.connector_params(), angle, scale)
        if moved is None:
            continue
        mx, my = _direction(moved)
        if mx * ux + my * uy > 0 and (owner is None
                                      or owner_of(moved, new) == owner):
            return moved
    return None


def _left_behind(lobe, old, new):
    """``lobe`` where it was, at the new print scale: its edge has gone, but
    it was placed by hand and is the user's to delete."""
    ratio = new.settings.mpm / old.settings.mpm
    if ratio == 1.0:
        return lobe
    return affinity.scale(lobe, ratio, ratio, origin=Point(_anchor(lobe, old)))


def _stand(lobes, new) -> list:
    """Those of ``lobes``, none placed by hand, that may stand beside the
    connectors and splits ``new`` has already."""
    p = new.settings.connector_params()
    gap = p.clearance_mm * p.mpm
    clear = [lobe for lobe in lobes
             if all(cut.distance(lobe) >= gap for cut in new.splits)]
    return _standing_lobes(clear, new, p, beside=new.lobes)[0]


def _wanted(fresh, old, new, gaps) -> list:
    """
    The connectors Define placed on ``new`` that belong there: on a stretch
    of bar the old one did not have, or in the place of one let go (``gaps``,
    their anchors).  Never closer than half the spacing to one on the same
    side, or a stretch half new would be crowded where the two meet.
    """
    reach = _reach_m(new)
    spacing = new.settings.lobe_spacing_mm * new.settings.mpm
    edge = old.corridor().boundary
    gaps = [Point(xy) for xy in gaps]
    held = [(owner_of(lobe, new), Point(_anchor(lobe, new)))
            for lobe in new.lobes]
    out = []
    for lobe in fresh:
        at, owner = Point(_anchor(lobe, new)), owner_of(lobe, new)
        before = old.targets.get(owner)
        known = (before is not None and edge.distance(at) <= reach
                 and before.distance(at) <= reach)
        if known and not any(gap.distance(at) <= spacing for gap in gaps):
            continue
        if any(side == owner and at.distance(point) < spacing / 2
               for side, point in held):
            continue
        out.append(lobe)
    return out


def _proposed(old, new):
    """How Define's connectors stood before anyone touched them: those now
    standing, and those of ``old`` that were taken away or moved by hand,
    where their edge is still there."""
    if old.proposed is None:
        return _presumed(old, new)
    near = 1e-3 * old.settings.mpm
    p = old.settings.connector_params()
    standing = [Point(xy) for xy in old.placed_now()]
    out = list(new.placed)
    for x, y, angle, scale in old.proposed:
        if any(Point(x, y).distance(spot) <= near for spot in standing):
            continue                    # Define's still: in new.placed, if kept
        lobe = lobe_at(old.border, x, y, p, angle, scale)
        moved = None if lobe is None else _follow(lobe, old, new)
        if moved is not None:
            out.append(_pose(moved, new))
    return out


def _presumed(old, new) -> list:
    """The same for an ``old`` that never recorded them, so that the record
    starts here: its connectors still in Define's even rows, and where there
    are none of those, what Define placed when ``old`` was made.  That was
    before it looked for room (:func:`fitted_lobes`), and one it finds room
    for only now was never there to be taken away.

    The rows are counted off from wherever an edge begins, so on a coast
    changed since they start elsewhere: today's alone would have every
    connector moved."""
    if not new.settings.connectors:
        return []
    rows = [moved for lobe in _in_rows(old)
            if (moved := _follow(lobe, old, new)) is not None]
    held = [(owner_of(lobe, new), Point(_anchor(lobe, new))) for lobe in rows]
    half = new.settings.lobe_spacing_mm * new.settings.mpm / 2
    p = new.settings.connector_params()
    out = [_pose(lobe, new) for lobe in rows]
    spaced = generate_lobes(new.border, new.land(), p)
    for lobe in _standing_lobes(spaced, new, p)[0]:
        owner, at = owner_of(lobe, new), Point(_anchor(lobe, new))
        if not any(side == owner and spot.distance(at) < half
                   for side, spot in held):
            out.append(_pose(lobe, new))
    return out


def _in_rows(definition) -> list:
    """The connectors as Define spaces them: square, full size, and a whole
    number of spacings along the edge from another such."""
    p = definition.settings.connector_params()
    spacing, near = p.spacing_mm * p.mpm, _ROW_MM * p.mpm
    rings = _rings(definition.corridor())
    on = {}
    for lobe in definition.lobes:
        x, y, angle, scale = _pose(lobe, definition)
        if abs(angle) > 0.5 or abs(scale - 1) > 0.01:
            continue
        at = Point(x, y)
        ring = min(range(len(rings)), key=lambda k: rings[k].distance(at))
        on.setdefault(ring, []).append((rings[ring].project(at), lobe))
    out = []
    for ring, row in on.items():
        length = rings[ring].length
        for s, lobe in row:
            apart = (abs(s - other) for other, one in row if one is not lobe)
            apart = [min(gap, length - gap) for gap in apart]
            if any(0.5 < gap / spacing < _ROW_REACH + 0.5
                   and abs(gap - round(gap / spacing) * spacing) <= near
                   for gap in apart):
                out.append(lobe)
    return out


# ---------------------------------------------------------------------------
# Splits, removed pieces, print groups
# ---------------------------------------------------------------------------
def _carry_splits(old, new) -> int:
    """Put the splits back on ``new``; how many could not be.  One that still
    crosses the bar stays exactly as it was, and one whose bar moved is cut
    afresh where it stood."""
    bar, was, lost = new.corridor(), old.corridor(), 0
    for cut in old.splits:
        crossed = cut.intersection(was).length
        ends = [Point(cut.coords[0]), Point(cut.coords[-1])]
        if not any(bar.intersects(end) for end in ends) and \
                cut.intersection(bar).length >= _CROSSING_FRAC * crossed > 0:
            new.splits = new.splits + [cut]
            continue
        middle = cut.interpolate(0.5, normalized=True)
        again = split_at(new, middle.x, middle.y)[0] \
            if bar.distance(middle) <= _reach_m(new) else None
        if again is None:
            lost += 1
        else:
            new.splits = new.splits + [again]
    return lost


def _carry_removals(old, new) -> int:
    """Take the removed pieces out of ``new``; how many could not be."""
    def under(definition, point):
        return next((piece for piece in definition.pieces()
                     if piece.covers(point)), None)

    lost = 0
    for point in old.removed:
        before, after = under(old, point), under(new, point)
        if before is None or after is None \
                or after.area > _PIECE_GROWTH * before.area:
            lost += 1
        else:
            new.removed = new.removed + [point]
    return lost


def _groups(groups, targets) -> list:
    """``groups`` with only the members still printed, where two are left."""
    kept = [PrintGroup(g.name, tuple(m for m in g.members if m in targets))
            for g in groups]
    return [g for g in kept if len(g.members) >= 2]
