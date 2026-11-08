#!/usr/bin/env python3
"""
LIB_print_group.py

A print group (``LIB_border_plan.PrintGroup``) as one multi-colour model:
each member province a part on its own filament, and the bar pieces fused
into the group a part of their own, all where they lie on the map.

Printed apart, a border piece a few millimetres long is too small to handle
and its dovetails smaller still. Printed together, the parts touch along the
corridor and fuse where they meet, so the pieces inside a group carry no
connectors (``LIB_border_plan.BorderDefinition.group_flags``). Where the group
meets a province outside it the bar stays loose, with dovetails, as anywhere.

Every solid already knows where it lies -- a province's ``origin_m`` and the
bar's are the metres points at their print-mm (0, 0) -- so bringing them into
one frame is a translation each, by the same metres per millimetre.
``LIB_print_all`` builds the solids and calls :func:`write_group`, which
writes the group as a Bambu Studio 3MF (``LIB_threemf``).

Pure (no Qt).
"""

from dataclasses import dataclass, field
from pathlib import Path

from lib.LIB_border_plan import _safe_name
from lib.LIB_threemf import Part, write_bambu_3mf

#: The colours a group is printed in: the members in turn, then the border.
#: Distinct on the bed and in the slicer; Bambu Studio can recolour them.
PROVINCE_COLOURS = ("#C0392B", "#2E86C1", "#F1C40F", "#27AE60", "#8E44AD",
                    "#E67E22")
BORDER_COLOUR = "#161616"
BORDER_PART = "Borders"
#: Every group's file name starts with it.
GROUP_STEM = "group"


def group_file_name(name: str) -> str:
    """``group_<name>.3mf``."""
    return f"{GROUP_STEM}_{_safe_name(name)}.3mf"


@dataclass
class GroupPart:
    """One solid of the group, and where its print-mm (0, 0) lies."""
    name: str
    mesh: object
    origin_m: tuple               #: metres point at its print-mm (0, 0)


@dataclass
class GroupPrint:
    """What became of one print group."""
    name: str
    members: tuple = ()
    path: Path = None             #: the 3MF written, or None
    border: bool = False          #: whether fused bar pieces are in it
    extent_mm: tuple = (0.0, 0.0, 0.0)
    bed_fits: bool = True
    filaments: bool = False       #: written with Bambu Studio's settings
    error: str = ""
    parts: list = field(default_factory=list, repr=False)


def _to_group(parts, mpm: float):
    """Move every part into one frame -- the lowest corner of them all --
    copying each mesh; returns that corner in metres."""
    origin = (min(p.origin_m[0] for p in parts),
              min(p.origin_m[1] for p in parts))
    for part in parts:
        part.mesh = part.mesh.copy()
        part.mesh.apply_translation(((part.origin_m[0] - origin[0]) / mpm,
                                     (part.origin_m[1] - origin[1]) / mpm, 0.0))
    return origin


def group_parts(provinces, border=None, colours=None,
                border_colour=BORDER_COLOUR) -> list:
    """The group as ``LIB_threemf`` parts: a filament per province, in
    order, and the next one for the border."""
    colours = list(colours or PROVINCE_COLOURS)
    if len(colours) < len(provinces):
        raise ValueError(f"{len(provinces)} provinces and only "
                         f"{len(colours)} colours.")
    parts = [Part(p.name, p.mesh, slot, colours[slot - 1])
             for slot, p in enumerate(provinces, start=1)]
    if border is not None:
        parts.append(Part(BORDER_PART, border.mesh, len(parts) + 1,
                          border_colour))
    return parts


def write_group(path, name: str, provinces, border, mpm: float, *,
                bed_mm: float = 256.0, project_settings=None) -> GroupPrint:
    """
    Write ``provinces`` (:class:`GroupPart` each, in filament order) and the
    fused ``border`` (a :class:`GroupPart`, or None) as one object in a
    Bambu Studio 3MF at ``path``. ``project_settings``
    (``LIB_threemf.read_project_settings``) keeps each part on its own
    filament; without them every part loads on the first.
    """
    parts = [GroupPart(p.name, p.mesh, tuple(p.origin_m)) for p in provinces]
    if border is not None:
        parts.append(GroupPart(BORDER_PART, border.mesh,
                               tuple(border.origin_m)))
    _to_group(parts, mpm)
    members = parts[:len(provinces)]
    fused = parts[len(provinces)] if border is not None else None
    write_bambu_3mf(path, group_parts(members, fused), name, bed_mm=bed_mm,
                    project_settings=project_settings)
    low = [min(p.mesh.bounds[0][i] for p in parts) for i in range(3)]
    high = [max(p.mesh.bounds[1][i] for p in parts) for i in range(3)]
    return GroupPrint(name=name, members=tuple(p.name for p in provinces),
                      path=Path(path), border=border is not None,
                      extent_mm=(high[0] - low[0], high[1] - low[1], high[2]),
                      filaments=project_settings is not None, parts=parts)


__all__ = ["BORDER_PART", "GROUP_STEM", "GroupPart", "GroupPrint",
           "group_file_name", "group_parts", "write_group"]
