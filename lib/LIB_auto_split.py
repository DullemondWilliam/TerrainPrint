"""
LIB_auto_split.py

Splits that cut the border bar into pieces the print bed takes, chosen for the
user: the Borders tab's **Auto Split**.

The bar is a network, not a strip.  Where corridors run right round a province
it is a ring, which one cut does not part, so halving a piece until it fits
does not work.  Instead:

1. every clear place for a split along the piece is found, each one a split a
   click could have made (``LIB_border_bar.split_at``: square across, clear of
   the connectors and junctions);
2. cut at all of them, the piece falls into short stretches, joined end to end
   where the cuts are;
3. the stretches are gathered back into pieces that fit the bed, keeping as few
   of the cuts as that takes.

A piece is never left with no connector: nothing would hold it, so it would not
be built, and the map would have a gap there.  One with a single connector is
avoided.  Splits already placed are kept.

Pure (no Qt).
"""

import math
from collections import defaultdict
from dataclasses import dataclass, field, replace

import numpy as np
from shapely import STRtree
from shapely.ops import polygonize, unary_union

from lib.LIB_border_bar import split_at
from lib.LIB_border_split import bed_turn

#: How far apart along the bar's edge a place for a split is looked for (mm).
STEP_MM = 3.0
#: Places are at least this many corridor widths apart.
APART_WIDTHS = 2.0
#: The directions a piece is parted across, in degrees.
SWEEP_STEP_DEG = 15.0
#: Beyond this a connector is no nearer than any other (mm).
CLEAR_MM = 3.0
#: What a piece held by a single connector counts as, in splits.
WEAK_COST = 0.5


@dataclass
class AutoSplit:
    """The splits to add, and what they do not solve."""
    splits: list = field(default_factory=list)
    #: Pieces still too big for the bed.
    left: int = 0


@dataclass
class _Stretches:
    """A piece of bar cut at every place there is."""
    hulls: list                   #: per stretch, its outline with connectors
    middles: np.ndarray           #: per stretch, a point in it
    lobes: list                   #: per stretch, how many connectors
    joints: list                  #: ``(a, b, cut, merit)`` between two of them
    usable: float                 #: the bed, in ground metres
    held: bool                    #: pieces need a connector to be built

    def __post_init__(self):
        self.next_to = defaultdict(list)
        for j, (a, b, _, _) in enumerate(self.joints):
            self.next_to[a].append((b, j))
            self.next_to[b].append((a, j))
        self._sizes = {}

    def oversize(self, piece: frozenset) -> float:
        """0 for a piece that fits the bed, else how many beds long it is."""
        if piece not in self._sizes:
            points = np.vstack([self.hulls[i] for i in piece])
            self._sizes[piece] = 0.0 if bed_turn(points, self.usable) \
                is not None else max(1.0, float(np.max(np.ptp(points, axis=0)))
                                     / self.usable)
        return self._sizes[piece]

    def parted(self, among, side) -> list:
        """The pieces the stretches ``among`` make when each is joined only to
        neighbours on its own ``side``."""
        left, pieces = set(among), []
        while left:
            piece, reach = set(), [left.pop()]
            while reach:
                at = reach.pop()
                piece.add(at)
                for other, _ in self.next_to[at]:
                    if other in left and side[other] == side[at]:
                        left.discard(other)
                        reach.append(other)
            pieces.append(frozenset(piece))
        return pieces

    def cuts(self, pieces) -> list:
        """The joints between different ``pieces``."""
        of = {i: n for n, piece in enumerate(pieces) for i in piece}
        return [j for j, (a, b, _, _) in enumerate(self.joints)
                if a in of and b in of and of[a] != of[b]]

    def cost(self, pieces) -> tuple:
        """How far ``pieces`` are from what is wanted; the least is best."""
        cuts = self.cuts(pieces)
        counts = [sum(self.lobes[i] for i in piece) for piece in pieces]
        bare = sum(n == 0 for n in counts) if self.held else 0
        weak = sum(n == 1 for n in counts) if self.held else 0
        over = [self.oversize(piece) for piece in pieces]
        # One too big takes a split more at the least, and more the longer.
        return (bare, round(len(cuts) + WEAK_COST * weak
                            + sum(1 + o for o in over if o), 6),
                -round(sum(self.joints[j][3] for j in cuts), 6))


def _places(definition, piece, lobes) -> list:
    """Every clear place for a split across ``piece``, as ``(cut, merit)``,
    the best first and none crowding another."""
    mpm = definition.settings.mpm
    width = definition.settings.width_mm * mpm
    tree = STRtree(lobes) if lobes else None

    def room(shape) -> float:
        return CLEAR_MM if tree is None else min(
            CLEAR_MM, lobes[tree.nearest(shape)].distance(shape) / mpm)

    found = []
    for ring in (piece.exterior, *piece.interiors):
        if ring.length < 4 * width:                    # round a speck of land
            continue
        steps = max(1, round(ring.length / (STEP_MM * mpm)))
        for k in range(steps):
            at = ring.interpolate((k + 0.5) / steps, normalized=True)
            # The other edge is tried too, so skip what is plainly in the way.
            if room(at) <= 0 or any(cut.distance(at) < 0.25 * width
                                    for cut, _ in found):
                continue
            cut, _ = split_at(definition, at.x, at.y)
            if cut is not None and piece.intersects(cut):
                # Away from connectors, and square across.
                found.append((cut, room(cut) - CLEAR_MM * max(
                    0.0, cut.length / width - 1)))
    kept = []
    for cut, merit in sorted(found, key=lambda f: -f[1]):
        if all(cut.distance(other) >= APART_WIDTHS * width for other, _ in kept):
            kept.append((cut, merit))
    return kept


def _stretches(definition, piece, lobes) -> _Stretches:
    """``piece`` cut at every place :func:`_places` finds."""
    s = definition.settings
    places = _places(definition, piece, lobes)
    parts = [face for face in polygonize(unary_union(
        [piece.boundary, *(cut for cut, _ in places)]))
        if piece.contains(face.representative_point())]
    tree = STRtree(parts)
    carried = [[] for _ in parts]
    for lobe in lobes:
        shares = [(lobe.intersection(parts[i]).area, i) for i in tree.query(lobe)]
        if shares:
            carried[max(shares)[1]].append(lobe)
    near = 0.02 * s.mpm
    joints = []
    for cut, merit in places:
        strip = cut.buffer(near)
        beside = sorted(((parts[i].intersection(strip).area, i)
                         for i in tree.query(strip)), reverse=True)[:2]
        if len(beside) == 2 and beside[1][0] > 0.25 * beside[0][0]:
            joints.append((int(beside[0][1]), int(beside[1][1]), cut, merit))
    hulls = [np.asarray(unary_union([part, *held]).convex_hull.exterior.coords)
             for part, held in zip(parts, carried)]
    middles = np.array([part.centroid.coords[0] for part in parts])
    return _Stretches(hulls, middles, [len(held) for held in carried], joints,
                      (s.bed_mm - 2 * s.bed_margin_mm) * s.mpm, s.connectors)


def _part(bar: _Stretches, among) -> list:
    """``among`` in pieces that fit the bed, as far as they can be made to."""
    if not bar.oversize(frozenset(among)):
        return [frozenset(among)]
    best = None
    for angle in np.radians(np.arange(0.0, 180.0, SWEEP_STEP_DEG)):
        way = bar.middles @ (math.cos(angle), math.sin(angle))
        order = sorted(among, key=lambda i: way[i])
        side = dict.fromkeys(among, 0)
        for i in order[:-1]:
            side[i] = 1
            pieces = bar.parted(among, side)
            # Its splits alone may be more than the best has come to.
            if best is not None and len(bar.cuts(pieces)) > best[0][1]:
                continue
            cost = bar.cost(pieces)
            if best is None or cost < best[0]:
                best = cost, pieces
    if best is None or best[0][0] or len(best[1]) < 2:
        return [frozenset(among)]              # nowhere to part it
    out = []
    for piece in best[1]:
        out += _part(bar, piece) if len(piece) < len(among) else [piece]
    return out


def _settle(bar: _Stretches, pieces) -> list:
    """``pieces`` with two joined, or a stretch passed from one to the next,
    for as long as that saves a split or finds a better place for one."""
    cost = bar.cost(pieces)
    while True:
        side = {i: n for n, piece in enumerate(pieces) for i in piece}
        moves = []
        for j in bar.cuts(pieces):
            a, b = bar.joints[j][:2]
            moves += [{a: side[b]}, {b: side[a]},
                      dict.fromkeys(pieces[side[a]], side[b])]
        best = None
        for move in moves:
            trial = bar.parted(side, side | move)
            answer = bar.cost(trial)
            if answer < cost:
                cost, best = answer, trial
        if best is None:
            return pieces
        pieces = best


def auto_split(definition) -> AutoSplit:
    """The splits that bring every piece of ``definition``'s bar down to its
    bed, as few as found.  ``definition`` is left as it is."""
    added = []
    pieces, held = definition.pieces(), definition.piece_lobes()
    before = definition.too_big()
    for index in before:
        bar = _stretches(definition, pieces[index], held[index])
        if bar.joints:
            whole = range(len(bar.hulls))
            made = _settle(bar, _part(bar, whole))
            added += [bar.joints[j][2] for j in bar.cuts(made)]
    if not added:
        return AutoSplit(left=len(before))
    after = replace(definition, splits=[*definition.splits, *added])
    after.share_corridor(definition)
    # Fused into a print group, a new piece has no connectors and makes the
    # group bigger: neither may cost the map a piece.
    if sum(after.bare_flags()) > sum(definition.bare_flags()) \
            or len(after.group_too_big()) > len(definition.group_too_big()):
        return AutoSplit(left=len(before))
    return AutoSplit(added, len(after.too_big()))


__all__ = ["AutoSplit", "auto_split"]
