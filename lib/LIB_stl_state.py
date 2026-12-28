"""
LIB_stl_state.py

Whether the STLs in a project are still what Process All would build.

Process All leaves ``build.json`` beside the pieces it writes
(:func:`record_build`): the shapes, connectors, settings, elevation model and
province files they were built from, and the files themselves.
:func:`stl_state` holds that against the project as it is now.

Shapes are compared by area, length and centre rather than byte for byte, with
room for rounding only: borders read back from disk are the same borders.  What
does not reach a piece (the bed, the nozzle, the GDAL cache, the filaments) is
not recorded, so changing it dates nothing.
"""

import json
import logging
import math
import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from pyproj import CRS

from lib.LIB_print_all import outputs

log = logging.getLogger(__name__)

#: Beside the pieces: what they were built from.
RECORD_NAME = "build.json"
#: Beside saved borders: :func:`describe_borders` of them, so that asking after
#: a project's STLs does not mean reading its borders.
SHAPES_NAME = "shapes.json"
RECORD_VERSION = 1

#: What a project's STLs can be.
NOT_BUILT = "Not built"
CURRENT = "Up to date"
STALE = "Out of date"
INCOMPLETE = "Incomplete"
UNKNOWN = "Not known"

#: How far two shapes' figures may differ and be the same shape: rounding.
REL_TOL = 1e-8
ABS_TOL = 1e-6
#: How far a file's time may drift and be the same file (FAT keeps 2 s).
TIME_SLOP_S = 2.0
#: The most names a reason lists before it counts the rest.
MAX_NAMED = 3

#: Each setting recorded, as the STL tab names it.
SETTING_LABELS = {
    "scale": "Print scale", "exag": "Exag", "base_mm": "Base",
    "floor_m": "Floor", "simplify_mm": "Simplify", "buffer_mm": "Buffer",
    "crs": "CRS", "res_m": "Res", "max_triangles": "Max triangles",
    "resampling": "Resample", "all_touched": "All-touched", "crop": "Crop",
    "cut": "Cut coastline", "pockets": "Pockets", "bar_res_m": "Border bar Res",
}


@dataclass(frozen=True)
class StlState:
    """What became of the STLs, and why."""
    state: str = NOT_BUILT
    reasons: list = field(default_factory=list)   #: sentences
    built: float | None = None                    #: when, as a timestamp

    def headline(self) -> str:
        if self.built is None:
            return self.state
        when = datetime.fromtimestamp(self.built)
        return f"{self.state} — built {when.day} {when:%b %Y %H:%M}"


# -- what a build is made from ---------------------------------------------
def _shape(geom) -> list:
    if geom is None or geom.is_empty:
        return []
    return [geom.area, geom.length, geom.centroid.x, geom.centroid.y]


def describe_borders(definition) -> dict | None:
    """What of a ``BorderDefinition`` reaches the pieces, or None without one."""
    if definition is None:
        return None
    s = definition.settings
    return {
        "provinces": {name: _shape(geom)
                      for name, geom in definition.targets.items()},
        "connectors": [_shape(lobe) for lobe in definition.lobes],
        "corridor": _shape(definition.corridor()),
        "splits": [[list(xy[:2]) for xy in line.coords]
                   for line in definition.splits],
        "removed": [_shape(point) for point in definition.removed],
        "groups": [[g.name, list(g.members)] for g in definition.groups],
        "fit": {"scale": s.scale, "connectors": s.connectors,
                "width_mm": s.width_mm, "lobe_height_mm": s.lobe_height_mm,
                "clearance_mm": s.clearance_mm,
                "height_clearance_mm": s.height_clearance_mm},
    }


def describe_settings(terrain, *, dst_crs, res_m=None, crop=True,
                      all_touched=False, resampling="max", cut=True,
                      pockets=True, bar_res_m=None) -> dict:
    """``print_all``'s settings that change what comes out.  The defaults are
    its own, which are also what the STL tab starts with."""
    return {
        "scale": terrain.scale, "exag": terrain.z_exaggeration,
        "base_mm": terrain.base_height_mm, "floor_m": terrain.floor_m,
        "simplify_mm": terrain.simplify_mm, "buffer_mm": terrain.buffer_mm,
        "crs": CRS.from_user_input(dst_crs).to_string(),
        "res_m": "Auto" if res_m is None else res_m,
        # Only Auto works to it; past that it refuses, and changes nothing.
        "max_triangles": terrain.max_triangles if res_m is None else None,
        "resampling": resampling, "all_touched": all_touched, "crop": crop,
        "cut": cut, "pockets": pockets, "bar_res_m": bar_res_m,
    }


def describe_raster(path) -> dict | None:
    """The elevation model by name, size and time: it is too big to hash."""
    if path is None:
        return None
    try:
        stat = Path(path).stat()
    except OSError:
        return None
    return {"name": Path(path).name, "size": stat.st_size,
            "time": stat.st_mtime}


def describe_build(raster, borders: dict | None, settings: dict,
                   sources: dict) -> dict:
    """Everything a build is made from.  ``sources`` is
    ``LIB_project_state.hash_files`` of the region files."""
    return {"raster": describe_raster(raster), "borders": borders,
            "settings": settings, "sources": sources}


# -- on disk ----------------------------------------------------------------
def _write(path: Path, data) -> None:
    """Whole or not at all."""
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(data, indent=1, ensure_ascii=False),
                         encoding="utf-8")
    os.replace(temporary, path)


def _read(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def write_shapes(folder, definition) -> None:
    """Note beside saved borders what of them reaches the pieces."""
    _write(Path(folder) / SHAPES_NAME, describe_borders(definition))


def read_shapes(folder, settings_name) -> dict | None:
    """What :func:`write_shapes` noted, or None if the borders have been saved
    again since (``settings_name`` is a file every save writes)."""
    shapes = Path(folder) / SHAPES_NAME
    try:
        if shapes.stat().st_mtime < (Path(folder) / settings_name).stat().st_mtime:
            return None
    except OSError:
        return None
    return _read(shapes)


def record_build(out_dir, build: dict, report) -> None:
    """Leave beside the pieces of ``report`` (a ``PrintAllReport``) what they
    were built from, and what of the run went wrong."""
    problems = [f"{p.name} failed to build." for p in report.failed]
    if report.bar_error:
        problems.append("The border bar failed to build.")
    problems += [f"{g.name} failed to build." for g in report.groups if g.error]
    if report.everything is not None and report.everything.error:
        problems.append("The single 3MF failed to build.")
    if report.cancelled:
        problems.append("The run was stopped before the end.")
    files = {}
    for path in map(Path, report.written):
        stat = path.stat()
        files[path.name] = [stat.st_size, stat.st_mtime]
    _write(Path(out_dir) / RECORD_NAME,
           {"version": RECORD_VERSION, "built": time.time(), "build": build,
            "files": files, "problems": problems})


# -- then and now -----------------------------------------------------------
def _same(a, b) -> bool:
    """Equal, give or take the rounding of a number."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, rel_tol=REL_TOL, abs_tol=ABS_TOL)
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(map(_same, a, b))
    return a == b


def _names(names) -> str:
    names = sorted(names)
    shown = ", ".join(names[:MAX_NAMED])
    more = len(names) - MAX_NAMED
    return f"{shown} and {more} more" if more > 0 else shown


def _value(value) -> str:
    if isinstance(value, bool):
        return "on" if value else "off"
    return f"{value:,.6g}" if isinstance(value, float) else (
        f"{value:,}" if isinstance(value, int) else str(value))


def _differing(before: dict, after: dict) -> set:
    return {k for k in before.keys() | after.keys()
            if k not in before or k not in after
            or not _same(before[k], after[k])}


def differences(before: dict, after: dict) -> list:
    """Why pieces built from ``before`` are not what ``after`` would build,
    one sentence each; empty if they are.  Both are :func:`describe_build`'s."""
    reasons = []
    old, new = before["sources"], after["sources"]
    added, gone = new.keys() - old.keys(), old.keys() - new.keys()
    edited = {k for k in old.keys() & new.keys() if old[k] != new[k]}
    for names, what in ((edited, "Changed since"), (added, "Added since"),
                        (gone, "Taken out since")):
        if names:
            reasons.append(f"{what}: {_names(names)}.")

    was, now = before["raster"], after["raster"]
    if now is None:
        if was is not None:
            reasons.append(f"The GeoTIFF is not there: {was['name']}.")
    elif was is None or was["size"] != now["size"] \
            or abs(was["time"] - now["time"]) > TIME_SLOP_S:
        reasons.append(f"The GeoTIFF is another file: {now['name']}.")

    was, now = before["borders"], after["borders"]
    if (was is None) != (now is None):
        reasons.append("The borders are not defined now." if now is None else
                       "The borders have been defined since.")
    elif was is not None:
        shapes = _differing(was["provinces"], now["provinces"]) \
            - edited - added - gone
        if shapes:
            reasons.append(f"Outline changed: {_names(shapes)}.")
        for key, what in (("connectors", "The connectors have changed."),
                          ("corridor", "The border bar has changed shape."),
                          ("groups", "The print groups have changed.")):
            if not _same(was[key], now[key]):
                reasons.append(what)
        if not (_same(was["splits"], now["splits"])
                and _same(was["removed"], now["removed"])):
            reasons.append("The bar is split differently.")
        if not _same(was["fit"], now["fit"]):
            reasons.append("The border or connector settings have changed.")

    was, now = before["settings"], after["settings"]
    for key, label in SETTING_LABELS.items():
        a, b = was.get(key), now.get(key)
        if not _same(a, b) and a is not None and b is not None:
            reasons.append(f"{label} was {_value(a)}, now {_value(b)}.")
    return reasons


def _file_problems(folder: Path, files: dict) -> tuple:
    """The recorded pieces that have gone, and those no longer as written."""
    gone, replaced = [], []
    for name, (size, when) in files.items():
        try:
            stat = (folder / name).stat()
        except OSError:
            gone.append(name)
            continue
        if stat.st_size != size or abs(stat.st_mtime - when) > TIME_SLOP_S:
            replaced.append(name)
    return gone, replaced


def _unrecorded(folder: Path, inputs) -> StlState:
    """The state of pieces with no record: newer than their inputs or not."""
    pieces = [p for p in outputs(folder, [Path(i).stem for i in inputs])
              if p.suffix != ".json"]
    if not pieces:
        return StlState()
    built = min(p.stat().st_mtime for p in pieces)
    newer = {p.stem for p in map(Path, inputs)
             if p.is_file() and p.stat().st_mtime > built + TIME_SLOP_S}
    if newer:
        return StlState(STALE, [f"Saved since: {_names(newer)}."], built)
    return StlState(UNKNOWN, [
        "These were built before TerrainPrint noted what STLs are built "
        "from. Process All again to keep track."], built)


def stl_state(folder, inputs, now) -> StlState:
    """
    How the pieces in ``folder`` stand.

    ``inputs`` are the region files a build would read, and ``now()`` gives
    :func:`describe_build` of one; it is asked only if there is a record to
    hold it against.
    """
    folder = Path(folder)
    record = _read(folder / RECORD_NAME)
    if record is None or record.get("version") != RECORD_VERSION:
        return _unrecorded(folder, inputs)
    files = record["files"]
    gone, replaced = _file_problems(folder, files)
    if files and len(gone) == len(files):
        return StlState()                       # cleared out by hand
    stale = differences(record["build"], now())
    if replaced:
        stale.append(f"Replaced by another file since: {_names(replaced)}.")
    lacking = list(record["problems"])
    if gone:
        lacking.append(f"Missing: {_names(gone)}.")
    state = STALE if stale else INCOMPLETE if lacking else CURRENT
    return StlState(state, stale + lacking, record["built"])


__all__ = ["CURRENT", "INCOMPLETE", "NOT_BUILT", "RECORD_NAME", "SHAPES_NAME",
           "STALE", "UNKNOWN", "StlState", "describe_borders",
           "describe_build", "describe_settings", "differences",
           "read_shapes", "record_build", "stl_state", "write_shapes"]
