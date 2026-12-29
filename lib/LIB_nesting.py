"""
LIB_nesting.py

Flat outlines packed onto as few plates as found, each lying in the open space
of the others.

A piece of border bar is a thin branching thing: the rectangle round it is
nearly all empty bed, and another piece can lie inside.  So outlines are packed
by the bed they cover, not by their size.  The bed is a grid of cells about a
millimetre across, and an outline lies wherever none of the cells it touches is
one another touches with the gap round it; every such place is found at once by
convolution.  Cells are counted whole, so the gap is never less than asked for.

Each plate is begun with the largest outline left, tried at turns all round and
in each corner, up to :data:`TRIES` layouts; the others are laid in, largest first, as low or as far left as
they go; and the plate that takes the most is kept.

Pure (no Qt).
"""

from dataclasses import dataclass

import numpy as np
from rasterio.features import rasterize
from scipy.fft import irfft2, next_fast_len, rfft2
from scipy.spatial import ConvexHull
from shapely import affinity
from shapely.geometry import MultiPoint, Polygon, box
from shapely.ops import unary_union

from lib.LIB_border_split import BED_TURN_STEP_DEG

#: Kept clear between two pieces of bar on one plate (mm).
PIECE_GAP_MM = 5.0
#: How big a cell of the bed is, about (mm).
CELL_MM = 1.0
#: The turns an outline is tried at, in degrees.
TURN_STEP_DEG = 15.0
#: The turns the first outline on a plate is tried at, in degrees.
FIRST_STEP_DEG = 5.0
#: The most layouts tried for a plate: on all of Canada's bar, a tenth of a
#: second or so each.
TRIES = 72


@dataclass(frozen=True)
class Spot:
    """Where an outline lies: which, turned how far (clockwise, in degrees),
    and its lowest corner on the bed."""
    index: int
    angle: float
    x: float
    y: float


@dataclass
class _Turned:
    """An outline at one turn, its lowest corner at the origin."""
    angle: float
    shape: object
    last: tuple                   #: the furthest cell it can start in, (row, col)
    cells: np.ndarray             #: the transform of the cells it touches


def hull_points(points) -> np.ndarray:
    """The corners of the convex hull of plan ``points``: all that fitting a
    bed depends on."""
    points = np.asarray(points, dtype=float)[:, :2]
    return points[ConvexHull(points).vertices]


def clear_turn(outline, bed, usable: float, reserved=None) -> float | None:
    """The angle, as :func:`bed_turn` means it, at which ``outline`` fits the
    middle of the bed clear of ``reserved``, or None.  The least turn there is,
    so the map stays the way up it can."""
    angles = np.arange(0.0, 360.0, BED_TURN_STEP_DEG)
    angles = angles[np.argsort(np.minimum(angles, 360 - angles), kind="stable")]
    cos, sin = np.cos(np.radians(angles)), np.sin(np.radians(angles))
    u = np.outer(cos, outline[:, 0]) + np.outer(sin, outline[:, 1])
    v = np.outer(cos, outline[:, 1]) - np.outer(sin, outline[:, 0])
    fits = np.flatnonzero(np.maximum(np.ptp(u, axis=1), np.ptp(v, axis=1))
                          <= usable * (1 + 1e-9))
    if reserved is None:
        return float(angles[fits[0]]) if len(fits) else None
    keep_out = box(*reserved)
    for i in fits:
        laid = np.column_stack([
            side[i] - (side[i].min() + side[i].max()) / 2 + middle / 2
            for side, middle in ((u, bed[0]), (v, bed[1]))])
        if not MultiPoint(laid).convex_hull.intersects(keep_out):
            return float(angles[i])
    return None


def footprint(mesh):
    """The bed ``mesh`` covers: its faces that look down, seen from above."""
    down = mesh.face_normals[:, 2] < -1e-6
    faces = [Polygon(t) for t in mesh.triangles[down][:, :, :2]]
    return unary_union([f for f in faces if f.area > 0])


class _Bed:
    """The part of the bed that may be printed on, in cells."""

    def __init__(self, usable: float, taken, gap: float):
        self.usable, self.gap = usable, gap
        self.count = max(1, round(usable / CELL_MM))
        self.cell = usable / self.count
        self.grid = (next_fast_len(self.count, real=True),) * 2
        self.taken = None if taken is None else taken.buffer(gap)

    def cells(self, shape) -> np.ndarray:
        """The transform of the cells ``shape`` touches."""
        scaled = affinity.scale(shape, 1 / self.cell, 1 / self.cell,
                                origin=(0, 0))
        touched = np.zeros((self.count,) * 2, np.uint8) if scaled.is_empty \
            else rasterize([scaled], out_shape=(self.count,) * 2,
                           all_touched=True, dtype=np.uint8)
        return rfft2(touched.astype(np.float32), self.grid)

    def turned(self, shape, angles) -> list:
        """``shape`` at each of ``angles`` it fits the bed at."""
        found = []
        for angle in angles:
            laid = affinity.rotate(shape, -angle, origin=(0, 0))
            x0, y0, x1, y1 = laid.bounds
            if max(x1 - x0, y1 - y0) > self.usable * (1 + 1e-9):
                continue
            laid = affinity.translate(laid, -x0, -y0)
            last = tuple(max(0, int((self.usable - side) / self.cell + 1e-6))
                         for side in (y1 - y0, x1 - x0))
            found.append(_Turned(float(angle), laid, last,
                                 np.conj(self.cells(laid))))
        return found

    def filled(self, placed) -> np.ndarray:
        """The cells no other outline may touch once ``placed`` lie there."""
        shapes = [shape.buffer(self.gap) for shape in placed]
        if self.taken is not None:
            shapes.append(self.taken)
        return self.cells(unary_union(shapes) if shapes else Polygon())

    def free(self, filled, turned) -> np.ndarray:
        """The cells ``turned`` can start in, as rows of ``(row, col)``."""
        over = irfft2(filled * turned.cells, self.grid)
        return np.argwhere(over[:turned.last[0] + 1, :turned.last[1] + 1] < 0.5)

    def at(self, turned, start):
        """``turned`` moved to start in the cell ``start``."""
        return affinity.translate(turned.shape, start[1] * self.cell,
                                  start[0] * self.cell)


def _lay_in(bed, first, rest, across: int) -> list:
    """What goes on a plate with ``first`` on it: ``(index, turned, start)``
    for each of ``rest`` that finds a place, each as low (``across`` 0) or as
    far left (1) as it goes."""
    laid = [first]
    shapes = [bed.at(*first[1:])]
    filled = bed.filled(shapes)
    for index, turns in rest:
        best = None
        for turned in turns:
            free = bed.free(filled, turned)
            if not len(free):
                continue
            reach = free[:, across] + 0.01 * free[:, 1 - across]
            k = int(np.argmin(reach))
            # By where its far side comes to.
            side = turned.shape.bounds[3 - across] / bed.cell
            if best is None or reach[k] + side < best[0]:
                best = reach[k] + side, turned, tuple(free[k])
        if best is not None:
            laid.append((index, *best[1:]))
            shapes.append(bed.at(*best[1:]))
            filled = bed.filled(shapes)
    return laid


def nest(shapes, usable: float, gap: float, taken=None, turns=None,
         tries: int = TRIES) -> tuple:
    """
    ``shapes`` on as few plates as found: ``(plates, left)``, each plate a list
    of :class:`Spot`, and the indices of those that fit no plate.

    ``usable`` is the side of the square that may be printed on, whose corner
    is ``(0, 0)``; ``taken`` a rectangle of it, as (left, bottom, right, top),
    to keep clear of.  ``turns`` adds a turn for each shape (or None) to those
    tried: a long one may fit only at a turn between them.  ``tries`` is the
    most layouts tried for a plate.
    """
    bed = _Bed(usable, None if taken is None else box(*taken), gap)
    empty = bed.filled([])
    todo = sorted(range(len(shapes)),
                  key=lambda i: -shapes[i].convex_hull.area)

    def angles(i, step):
        own = [] if turns is None or turns[i] is None else [turns[i]]
        return own + [a for a in np.arange(0.0, 360.0, step) if a not in own]

    at_turns = {i: bed.turned(shapes[i], angles(i, TURN_STEP_DEG))
                for i in todo}
    plates, left = [], []
    while todo:
        lead, rest = todo[0], [(i, at_turns[i]) for i in todo[1:]]
        best, most = None, -1.0
        layouts = [(first, across) for first in _starts(
            bed, empty, bed.turned(shapes[lead], angles(lead, FIRST_STEP_DEG)))
            for across in (0, 1)]
        if len(layouts) > tries:             # some at every turn, not the first
            layouts = [layouts[int(k)] for k in
                       np.linspace(0, len(layouts) - 1, tries)]
        for first, across in layouts:
            laid = _lay_in(bed, (lead, *first), rest, across)
            area = sum(shapes[i].area for i, _, _ in laid)
            if area > most:
                best, most = laid, area
            if len(laid) == len(todo):
                break
        if best is None:
            left.append(lead)
            todo.remove(lead)
            continue
        plates.append([Spot(i, turned.angle, float(start[1] * bed.cell),
                            float(start[0] * bed.cell))
                       for i, turned, start in best])
        for i, _, _ in best:
            todo.remove(i)
    return plates, left


def _starts(bed, empty, turns):
    """Where the first outline is tried: in each corner, at each turn."""
    for turned in turns:
        free = bed.free(empty, turned)
        if not len(free):
            continue
        total, apart = free.sum(axis=1), free[:, 0] - free[:, 1]
        yield from ((turned, tuple(free[k])) for k in dict.fromkeys(
            int(k) for k in (np.argmin(total), np.argmax(total),
                             np.argmin(apart), np.argmax(apart))))


__all__ = ["PIECE_GAP_MM", "Spot", "clear_turn", "footprint", "hull_points",
           "nest"]
