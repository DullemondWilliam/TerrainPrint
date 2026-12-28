"""
LIB_print_plates.py

The whole map as one Bambu Studio project, ``everything.3mf``: a plate for
each province, then the border bar's loose pieces packed onto as few plates as
they take.  A province too big for the bed is parted between its islands onto
as few plates as they take; land is never cut.  A print group is one model, so
it is one plate.

The provinces are coloured as a map is, no two that share a border alike
(``LIB_map_colours``), in the filaments of the project the settings are
borrowed from.  The bar has the darkest filament to itself while there is one
to spare.

Pure (no Qt).  ``LIB_print_all`` builds the solids and calls
:func:`write_everything`.
"""

import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import trimesh
from scipy.spatial import ConvexHull
from shapely.geometry import MultiPoint, box

from lib.LIB_border_split import BED_TURN_STEP_DEG, bed_turn
from lib.LIB_map_colours import colour_map, neighbours
from lib.LIB_print_group import (BORDER_COLOUR, BORDER_PART, PROVINCE_COLOURS,
                                 GroupPart, _to_group)
from lib.LIB_threemf import Part, Plate, PlateObject, write_bambu_plates

EVERYTHING_NAME = "everything.3mf"
#: Four are enough for any map.
MAP_COLOURS = 4
#: The most plates Bambu Studio opens.
MAX_PLATES = 36
#: Kept clear between two pieces of bar on one plate (mm).
PIECE_GAP_MM = 5.0
#: The largest share of the bed a printer can be keeping for itself.
MAX_RESERVED = 0.25
#: Provinces with no corridor between them meet within this (print-mm).
TOUCH_MM = 0.5
#: The directions islands are gathered onto plates along, in degrees.
SWEEP_STEP_DEG = 15.0


@dataclass
class EverythingPrint:
    """What became of the single 3MF."""
    path: Path = None
    plates: int = 0
    colours: int = 0              #: how many the provinces use
    bar_shares: bool = False      #: the bar is in one of the provinces' colours
    #: Provinces parted between their islands -> how many plates each is on.
    parted: dict = field(default_factory=dict)
    #: Provinces with an island, or a mainland, that sticks out over its plate.
    too_big: list = field(default_factory=list)
    error: str = ""


@dataclass(frozen=True)
class Filaments:
    """Which slot (from 1) each province and the bar print in."""
    provinces: dict
    bar: int
    colours: dict                 #: slot -> "#RRGGBB"
    shares: bool = False


def _darkness(colour: str) -> float:
    r, g, b = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
    return -(0.299 * r + 0.587 * g + 0.114 * b)


def choose_filaments(names, borders, corners, held, has_bar: bool) -> Filaments:
    """
    A filament for every province and one for the bar, from ``held``: the
    colours of the filaments there are.

    They keep their colours, unless two of those used are the same: then the
    map would not show, and distinct ones are set on them.
    """
    count = len(held)
    spare = 1 if has_bar else 0
    answer = None
    if count > spare:
        answer = colour_map(names, borders, corners,
                            min(MAP_COLOURS, count - spare))
    shares = False
    if answer is None and has_bar and count > 1:
        answer = colour_map(names, borders, corners, min(MAP_COLOURS, count))
        shares = answer is not None
    if answer is None:
        raise ValueError(
            f"The map cannot be coloured in the {count} filament(s) of the "
            "Bambu Studio project: use one with at least four.")

    used = max(answer.values()) + 1
    slots = list(range(1, count + 1))
    bar = max(slots, key=lambda s: _darkness(held[s - 1]))
    mine = slots[:used] if shares or not has_bar \
        else [s for s in slots if s != bar][:used]
    printing = set(mine) | ({bar} if has_bar else set())
    colours = {s: held[s - 1] for s in printing}
    if len({c[:7].upper() for c in colours.values()}) < len(colours):
        mine = slots[:used]
        bar = 1 if shares else min(used + 1, count)
        colours = dict(zip(mine, PROVINCE_COLOURS))
        if has_bar and not shares:
            colours[bar] = BORDER_COLOUR
    return Filaments({n: mine[c] for n, c in answer.items()}, bar, colours,
                     shares)


def _laid(name, parts, angle: float) -> tuple:
    """``parts`` turned to ``angle`` as :func:`bed_turn` means it, with where
    that leaves their lowest corner and their size."""
    cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    lows, highs = [], []
    for part in parts:
        v = np.asarray(part.mesh.vertices)
        turned = np.column_stack((v[:, 0] * cos + v[:, 1] * sin,
                                  v[:, 1] * cos - v[:, 0] * sin, v[:, 2]))
        lows.append(turned.min(axis=0))
        highs.append(turned.max(axis=0))
    low, high = np.min(lows, axis=0), np.max(highs, axis=0)
    return PlateObject(name, parts, angle), low, high - low


def _turn(parts, usable: float) -> float:
    """The angle ``parts`` fit the bed at, or 0 if they fit at none."""
    points = np.vstack([np.asarray(p.mesh.vertices)[:, :2] for p in parts])
    return bed_turn(points, usable) or 0.0


def _outline(points) -> np.ndarray:
    """The corners of the convex hull of plan ``points``: all that fitting a
    bed depends on."""
    points = np.asarray(points, dtype=float)[:, :2]
    return points[ConvexHull(points).vertices]


def _clear_turn(outline, bed, usable: float, reserved=None) -> float | None:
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


def part_islands(mesh, bed, usable: float, reserved=None) -> list:
    """
    ``mesh`` as the meshes to print one to a plate: itself if it fits the bed
    or is all one piece, else its islands on as few plates as they take.

    The islands on a plate stay as they lie on the map.  They are gathered in
    order along a line across it, so the plates are neighbouring stretches of
    the map; of the directions that need the fewest plates, the one with the
    widest water between them.  An island too big by itself has its own plate.
    """
    if _clear_turn(_outline(mesh.vertices), bed, usable, reserved) is not None:
        return [mesh]
    islands = mesh.split(only_watertight=False)
    if len(islands) < 2:
        return [mesh]
    outlines = [_outline(i.vertices) for i in islands]
    best = None
    for angle in np.arange(0.0, 360.0, SWEEP_STEP_DEG):
        way = (math.cos(math.radians(angle)), math.sin(math.radians(angle)))
        along = [o @ way for o in outlines]
        lows, highs = [a.min() for a in along], [a.max() for a in along]
        plates, held = [], None
        for i in sorted(range(len(islands)), key=lambda i: lows[i] + highs[i]):
            both = outlines[i] if held is None else _outline(
                np.vstack((held, outlines[i])))
            if held is None or _clear_turn(both, bed, usable, reserved) is None:
                plates.append([])
                both = outlines[i]
            plates[-1].append(i)
            held = both
        water = min((min(lows[i] for i in after) - max(highs[i] for i in before)
                     for before, after in zip(plates, plates[1:])), default=0.0)
        score = (len(plates), -round(water, 3))
        if best is None or score < best[0]:
            best = score, plates
    # Biggest first, so plate 1 is the mainland's.
    parted = [trimesh.util.concatenate([islands[i] for i in plate])
              for plate in best[1]]
    return sorted(parted, key=lambda m: -m.area)


def _place(item, x: float, y: float) -> PlateObject:
    """The object with its lowest corner at ``(x, y)`` on its plate."""
    placed, low, _ = item
    placed.shift = (x - low[0], y - low[1], -low[2])
    return placed


def _centred(name, parts, bed, usable: float, reserved=None) -> Plate:
    angle = _clear_turn(_outline(np.vstack(
        [np.asarray(p.mesh.vertices)[:, :2] for p in parts])),
        bed, usable, reserved)
    item = _laid(name, parts, _turn(parts, usable) if angle is None else angle)
    size = item[2]
    return Plate(name, [_place(item, (bed[0] - size[0]) / 2,
                               (bed[1] - size[1]) / 2)])


def pack(items, bed, usable: float, reserved=None) -> list:
    """The bar's pieces on as few plates as rows of them take, deepest first,
    clear of ``reserved`` (:func:`reserved_area`).  One that fits nowhere has
    a plate to itself, in the middle."""
    left, bottom = (bed[0] - usable) / 2, (bed[1] - usable) / 2

    def free(x, y, size) -> bool:
        x1, y1 = x + size[0], y + size[1]
        if x1 > left + usable + 1e-6 or y1 > bottom + usable + 1e-6:
            return False
        return reserved is None or not (
            x < reserved[2] + PIECE_GAP_MM and x1 > reserved[0] - PIECE_GAP_MM
            and y < reserved[3] + PIECE_GAP_MM and y1 > reserved[1] - PIECE_GAP_MM)

    def spots(x, y):
        """A row begun at ``(x, y)``, or where the reserved area lets it."""
        yield x, y
        if reserved is not None:
            yield max(x, reserved[2] + PIECE_GAP_MM), y
            yield x, max(y, reserved[3] + PIECE_GAP_MM)

    plates, alone = [], []
    x = y = depth = None                       # the row being filled
    for item in sorted(items, key=lambda i: -i[2][1]):
        size = item[2]
        spot = None
        if x is not None:
            spot = next((s for s in ((x, y), *spots(left, y + depth + PIECE_GAP_MM))
                         if free(*s, size)), None)
        if spot is None:
            spot = next((s for s in spots(left, bottom) if free(*s, size)), None)
            if spot is None:
                alone.append([_place(item, (bed[0] - size[0]) / 2,
                                     (bed[1] - size[1]) / 2)])
                continue
            plates.append([])
            y = None
        if spot[1] != y:
            y, depth = spot[1], size[1]
        depth = max(depth, size[1])
        plates[-1].append(_place(item, *spot))
        x = spot[0] + size[0] + PIECE_GAP_MM
    plates = alone + plates
    many = len(plates) > 1
    return [Plate(f"{BORDER_PART} {n}" if many else BORDER_PART, objects)
            for n, objects in enumerate(plates, start=1)]


def reserved_area(settings: dict, bed) -> tuple | None:
    """The part of the bed the printer keeps for itself, as (left, bottom,
    right, top), or None: the P1 and X1 wipe the nozzle in a front corner, and
    Bambu Studio will not slice a plate with something printed there."""
    try:
        corners = np.array([[float(v) for v in corner.split("x")]
                            for corner in settings["bed_exclude_area"]])
        low, high = corners.min(axis=0), corners.max(axis=0)
    except (KeyError, ValueError, AttributeError, TypeError):
        return None
    # Areas scattered over the bed come as one list; the box round them all
    # would be most of it.
    if not 0 < np.prod(high - low) <= bed[0] * bed[1] * MAX_RESERVED:
        return None
    return (*map(float, low), *map(float, high))


def bed_size(settings: dict) -> tuple:
    """The width and depth of the bed of a Bambu Studio project's printer."""
    try:
        corners = np.array([[float(v) for v in corner.split("x")]
                            for corner in settings["printable_area"]])
        size = corners.max(axis=0) - corners.min(axis=0)
        return float(size[0]), float(size[1])
    except (KeyError, ValueError, AttributeError, IndexError):
        raise ValueError("The Bambu Studio project does not say how big its "
                         "printer's bed is.") from None


def write_everything(path, title: str, shapes: dict, solids: dict, groups,
                     bar, *, reach_mm: float, mpm: float, margin_mm: float,
                     project_settings: dict) -> EverythingPrint:
    """
    Write ``solids`` (name -> ``GroupPart``) and the ``bar`` (a ``BarResult``,
    or None) as one project at ``path``.

    ``shapes`` are the provinces on the ground, which say who is next to whom
    across a corridor ``reach_mm`` wide.  ``groups`` (``PrintGroup``) are each
    printed as one model.
    """
    if project_settings is None:
        raise ValueError("The single 3MF needs a project saved in Bambu "
                         "Studio to take its printer and filaments from.")
    bed = bed_size(project_settings)
    usable = min(bed) - 2 * margin_mm
    reserved = reserved_area(project_settings, bed)
    # A little over the width: the corridor's sides are not quite parallel.
    borders, corners = neighbours(shapes, max(1.1 * reach_mm, TOUCH_MM) * mpm)
    for group in groups:                 # fused side by side, so told apart
        borders |= {frozenset((a, b)) for a in group.members
                    for b in group.members if a != b}
    corners -= borders
    has_bar = bar is not None and bool(bar.pieces or bar.groups)
    chosen = choose_filaments(list(shapes), borders, corners,
                              project_settings["filament_colour"], has_bar)

    def part(name, mesh, slot):
        return Part(name, mesh, slot, chosen.colours[slot])

    plates, grouped, parted, too_big = [], {}, {}, []
    for index, group in enumerate(groups):
        members = [GroupPart(m, solids[m].mesh, solids[m].origin_m)
                   for m in group.members]
        if bar is not None and index in bar.groups:
            members.append(GroupPart(BORDER_PART, bar.groups[index],
                                     tuple(bar.origin_m)))
        _to_group(members, mpm)
        parts = [part(p.name, p.mesh, chosen.provinces.get(p.name, chosen.bar))
                 for p in members]
        grouped[group.members[0]] = (group.name, parts)
    inside = {m for g in groups for m in g.members}
    for name in shapes:
        if name in grouped:
            plates.append(_centred(*grouped[name], bed, usable, reserved))
        elif name not in inside:
            meshes = part_islands(solids[name].mesh, bed, usable, reserved)
            if len(meshes) > 1:
                parted[name] = len(meshes)
            if any(bed_turn(m.vertices, usable) is None for m in meshes):
                too_big.append(name)
            for number, mesh in enumerate(meshes, start=1):
                label = f"{name} {number}" if len(meshes) > 1 else name
                plates.append(_centred(
                    label, [part(label, mesh, chosen.provinces[name])],
                    bed, usable, reserved))
    if bar is not None:
        items = []
        for mesh, file_name in zip(bar.pieces, bar.file_names()):
            parts = [part(Path(file_name).stem, mesh, chosen.bar)]
            items.append(_laid(parts[0].name, parts, _turn(parts, usable)))
        plates += pack(items, bed, usable, reserved)
    if len(plates) > MAX_PLATES:
        raise ValueError(f"The map takes {len(plates)} plates and Bambu Studio "
                         f"opens {MAX_PLATES} at most.")
    write_bambu_plates(path, plates, title, bed, project_settings)
    return EverythingPrint(Path(path), len(plates),
                           len(set(chosen.provinces.values())), chosen.shares,
                           parted, too_big)


__all__ = ["EVERYTHING_NAME", "EverythingPrint", "bed_size",
           "choose_filaments", "pack", "part_islands", "write_everything"]
