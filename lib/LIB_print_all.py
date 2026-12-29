#!/usr/bin/env python3
"""
LIB_print_all.py

Every printed piece of a map in one run: each province's solid, pocketed for
its connectors, and the border bar in its planned pieces -- written to one
folder, ready for the slicer.

``print_all`` does for every province what the terrain editor's STL tab does
for one -- plan the crop (``LIB_raster_plan``), warp and clip it, mesh it and
carve its pockets (``build_terrain``) -- and then builds the bar
(``LIB_border_bar``), draped over the same DEM so it stands as tall as the
solids either side.  A province that fails is reported and the rest go on.

Files written, into ``out_dir``:

* ``<province>.stl`` + ``<province>.frame.json`` per province -- the frame
  sidecar each solid carries, so a later tool can recover its metres frame;
* ``border_<province>_01.stl`` ... -- the bar's pieces, each named for the
  province with the largest share of its edge and numbered within it;
  removed pieces, and pieces with no connector, left out;
* ``group_<name>.3mf`` per print group (``LIB_border_plan.PrintGroup``) --
  its members and the bar pieces fused into it, one multi-colour model
  (``LIB_print_group``). A member is written there and nowhere else: no
  ``<province>.stl`` of its own, so nothing is printed twice;
* ``everything.3mf``, if asked for -- all of the above again as one Bambu
  Studio project, a plate per province or group, the provinces coloured so
  that no two neighbours match (``LIB_print_plates``).

What an earlier run left there is moved into ``previous_run`` first, and a
piece leaves that folder only once its replacement is written.  So ``out_dir``
never mixes two runs: after a failure or a stop, a piece still missing is
missing, not an old one that no longer meets its neighbours.

Pure (no Qt): the editor runs it off the UI thread, and tests call it.
"""

import logging
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

import geopandas as gpd
import rasterio
from rasterio.crs import CRS
from rasterio.enums import Resampling

from lib.LIB_border_bar import (BORDER_STEM, GROUP_OVERLAP_MM, build_bar,
                                 build_draped_bar, group_overlap_mm)
from lib.LIB_border_connectors import ConnectorParams, notch_province
from lib.LIB_border_plan import EPSG_WORKING, _safe_name
from lib.LIB_geotiff_clip import clip_geotiff
from lib.LIB_bambu_filament import find_preset, generic_pla
from lib.LIB_print_group import (GROUP_STEM, PROVINCE_COLOURS, GroupPart,
                                 GroupPrint, group_file_name, write_group)
from lib.LIB_print_plates import (EVERYTHING_NAME, EverythingPrint,
                                  write_everything)
from lib.LIB_project_config import shipped as _shipped
from lib.LIB_raster_plan import finest_res, needs_warp, plan_run
from lib.LIB_raster_reproject import ReprojectParams, reproject_geotiff
from lib.LIB_terrain_stl import (TerrainParams, _finish, _validate, _write,
                                 terrain_to_stl)

log = logging.getLogger(__name__)

#: Inside the output folder: pieces of earlier runs not yet built again.
PREVIOUS_DIR = "previous_run"


def prepare_dem(raster, dst_crs, boundary, warp, clip, warp_path, crop_path,
                keep_array: bool = False):
    """
    The crop a solid is built from: ``raster`` warped to ``dst_crs`` (into
    ``warp_path``) when ``warp`` is given, then clipped to ``boundary`` (into
    ``crop_path``).  Returns the ``ClipResult``.

    ``warp`` and ``clip`` are ``LIB_raster_plan.plan_run``'s.  ``boundary``
    is a geometry already in the CRS the clip reads -- ``dst_crs`` when
    warping, the raster's own when not -- so neither lib re-projects it.
    The editor's STL tab and ``print_all`` both crop through this, so a
    preview and a full run cut the same raster.
    """
    source = str(raster)
    if warp is not None:
        reproject_geotiff(source, dst_crs, str(warp_path), warp)
        source = str(warp_path)
    return clip_geotiff(source, boundary, str(crop_path), clip,
                        keep_array=keep_array)


def build_terrain(raster, boundary, out_path, params, lobes=None,
                  connector=None, config=None, work_crs=EPSG_WORKING):
    """
    ``terrain_to_stl``, then the dovetail pockets when ``lobes`` are given.

    The solid's ``origin_m`` *is* its metres -> print-mm frame, so the pockets
    go straight in with ``notch_province`` -- no reconciliation.  That only
    holds when the solid was built in the CRS the lobes were, ``work_crs``.

    ``config`` is the merged configuration the piece is built under
    (``LIB_project_config.load_files``), which its sidecar fingerprints; a
    window passes this desk's.  Without one, and without ``connector``, the
    shipped settings.
    """
    if not lobes:
        return terrain_to_stl(raster, boundary, out_path, params, config)
    result = terrain_to_stl(raster, boundary, None, params, config)
    if CRS.from_user_input(result.crs) != CRS.from_user_input(work_crs):
        raise ValueError(
            f"Pockets need the terrain built in {work_crs}, where the "
            f"connectors are; this crop is in {result.crs}. Set CRS to "
            f"{work_crs} and re-run the crop.")
    connector = connector or ConnectorParams(scale=params.scale)
    if connector.pocket_depth_mm >= params.base_height_mm:
        raise ValueError(
            f"The pockets are {connector.pocket_depth_mm:g} mm deep (Height "
            f"plus Height clear.), which cuts through the "
            f"{params.base_height_mm:g} mm Base. Raise the Base or make the "
            "connectors shallower.")
    mesh = notch_province(result.mesh, lobes, *result.origin_m, connector)
    _finish(mesh, result, params)
    _validate(result, raster)          # FR-4.7 again: the boolean can break it
    if out_path is not None:
        _write(mesh, result, out_path)
    return result


@dataclass
class ProvincePrint:
    """What became of one province."""
    name: str
    path: Path = None              #: the STL written, or None if it failed
    res_m: float = 0.0             #: the resolution it was cropped at (0: native)
    triangles: int = 0
    pockets: int = 0
    bed_fits: bool = False
    error: str = ""
    group: str = ""                #: the print group it is written into


@dataclass
class PrintAllReport:
    """What ``print_all`` wrote, and what it could not."""
    provinces: list = field(default_factory=list)   #: ProvincePrint each
    bar_paths: list = field(default_factory=list)   #: border_*.stl written
    bar_too_big: int = 0                            #: pieces over the bed
    bar_res_m: float = 0.0                          #: its top's pitch, draped
    #: How far the pieces fused into groups reach under their members.
    group_overlap_mm: float = 0.0
    bar_error: str = ""
    groups: list = field(default_factory=list)      #: GroupPrint each
    #: The whole map in one 3MF, if it was asked for.
    everything: EverythingPrint = None
    cancelled: bool = False
    seconds: float = 0.0
    #: Pieces of an earlier run this one did not replace, in PREVIOUS_DIR.
    set_aside: list = field(default_factory=list)

    @property
    def failed(self) -> list:
        return [p for p in self.provinces if p.error]

    @property
    def written(self) -> list:
        return [p.path for p in self.provinces if p.path is not None] \
            + list(self.bar_paths) \
            + [g.path for g in self.groups if g.path is not None] \
            + ([self.everything.path] if self.everything is not None
               and self.everything.path is not None else [])


def outputs(out_dir, names) -> list:
    """The files ``print_all`` would write over in ``out_dir``: each
    province's STL and frame, every ``border_*.stl`` and ``group_*.3mf``
    there, and the single 3MF."""
    out_dir = Path(out_dir)
    found = []
    for name in names:
        found += [p for p in _solid_files(out_dir, name) if p.exists()]
    found += sorted(out_dir.glob(f"{BORDER_STEM}_*.stl"))
    found += sorted(out_dir.glob(f"{GROUP_STEM}_*.3mf"))
    found += [p for p in [out_dir / EVERYTHING_NAME] if p.exists()]
    return found


def _set_aside(out_dir, names) -> Path:
    """Move what an earlier run left in ``out_dir`` into its PREVIOUS_DIR,
    all of it or none, and return that folder."""
    aside = Path(out_dir) / PREVIOUS_DIR
    moved = []
    for path in outputs(out_dir, names):
        try:
            aside.mkdir(exist_ok=True)
            os.replace(path, aside / path.name)
        except OSError as exc:
            for done in moved:
                os.replace(aside / done.name, done)
            raise OSError(
                f"Nothing processed: {path.name} from the last run could not "
                f"be moved. Close any program using it. ({exc})") from exc
        moved.append(path)
    return aside


def _drop(paths) -> None:
    """Delete ``paths``, those there are. One held open elsewhere is left:
    it is in PREVIOUS_DIR, where nobody takes it for a new piece."""
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def _solid_files(folder, name) -> list:
    """Where a province's STL and its frame are in ``folder``."""
    return [Path(folder) / f"{_safe_name(name)}{suffix}"
            for suffix in (".stl", ".frame.json")]


def print_all(raster_path, out_dir, provinces: dict, work_dir, *,
              definition=None, work_crs=EPSG_WORKING, dst_crs=None,
              res_m=None,
              crop: bool = True, all_touched: bool = False,
              resampling: str = "max", cache_mb: int = 0,
              terrain: TerrainParams = None, cut: bool = True,
              pockets: bool = True, bar: bool = True, bar_res_m=None,
              bambu_settings=None, single_3mf: bool = False,
              title: str = "Map", config=None, progress=None,
              cancelled=None) -> PrintAllReport:
    """
    Write every province's solid and the border bar's pieces to ``out_dir``.

    ``provinces`` maps name -> geometry in ``work_crs``: what each solid
    is cut to (the trimmed province, once borders are defined).
    ``definition`` -- a ``BorderDefinition`` -- supplies the connectors each
    province is pocketed for and the bar; without one the solids are built
    plain and no bar is made.  It is in ``work_crs`` too, and the solids are
    built there unless ``dst_crs`` names another.

    ``res_m`` is the crop's metres per pixel for every province (0 for the
    DEM's own), or None for each province's own finest under
    ``terrain.max_triangles`` (``LIB_raster_plan.finest_res``).
    ``bar_res_m`` is the bar's own -- the pitch its draped top is read at
    (0 for the DEM's own) -- or None for the shipped ``print.border_res_m``.
    ``config`` is the merged configuration each solid's sidecar records
    (see :func:`build_terrain`).  ``bambu_settings`` -- a Bambu Studio
    project's settings (``LIB_threemf.read_project_settings``) -- keep each
    part of a print group on its own filament; without them its 3MF loads
    on one.  ``single_3mf`` also writes the whole map as one Bambu Studio
    project named ``title``, a plate per province (``LIB_print_plates``),
    which needs those settings.  The other
    settings are the editor's STL tab's.  ``progress(step, total, text)`` is
    told before each step; ``cancelled()`` is asked between them, and a run
    stopped early reports what it had written.
    """
    started = time.perf_counter()
    out_dir, work_dir = Path(out_dir), Path(work_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    terrain = terrain or TerrainParams()
    dst = CRS.from_user_input(dst_crs or work_crs)
    report = PrintAllReport()
    names = list(provinces)
    make_bar = bool(bar and definition is not None
                    and definition.corridor() is not None)
    groups = list(definition.groups) if definition is not None else []
    grouped = {m: g.name for g in groups for m in g.members}
    solids = {}      # name -> GroupPart, for its group or the single 3MF
    total = len(names) + (1 if make_bar else 0) + len(groups) \
        + (1 if single_3mf else 0)
    tell = progress or (lambda step, total, text: None)
    stop = cancelled or (lambda: False)

    with rasterio.open(str(raster_path)) as ds:
        raster_crs, native = ds.crs, float(ds.res[0])
    frame = dst if needs_warp(raster_crs, dst) else raster_crs
    aside = _set_aside(out_dir, names)
    used = []
    pitches = []                         # each member's crop, ground m/px

    for step, name in enumerate(names):
        if stop():
            report.cancelled = True
            break
        tell(step, total, f"{name}: cropping and meshing")
        done = ProvincePrint(name=name)
        report.provinces.append(done)
        geom = provinces[name]

        def boundary(crs, geom=geom):
            if crs is None or CRS.from_user_input(crs) == \
                    CRS.from_user_input(work_crs):
                return geom
            return gpd.GeoSeries([geom], crs=work_crs).to_crs(
                crs).iloc[0]

        try:
            res = res_m if res_m is not None else finest_res(
                raster_path, raster_crs, native, dst, boundary, crop,
                terrain.max_triangles)
            done.res_m = res
            warp, clip = plan_run(raster_crs, native, dst, res, boundary,
                                  crop=crop, all_touched=all_touched,
                                  resampling=resampling, cache_mb=cache_mb)
            stem = _safe_name(name)
            crop_path = work_dir / f"{stem}_crop.tif"
            prepare_dem(raster_path, dst, boundary(frame), warp, clip,
                        work_dir / f"{stem}_warp.tif", crop_path)
            lobes = []
            if definition is not None and pockets \
                    and definition.settings.connectors:
                lobes = definition.province_lobes(name)
            member = name in grouped
            done.group = grouped.get(name, "")
            solid = build_terrain(
                str(crop_path), boundary(frame) if cut else None,
                None if member else str(out_dir / f"{stem}.stl"), terrain,
                lobes,
                definition.settings.connector_params() if lobes else None,
                config, work_crs)
            if member or single_3mf:
                solids[name] = GroupPart(name, solid.mesh,
                                         tuple(solid.origin_m))
            if not member:
                done.path = out_dir / f"{stem}.stl"
                _drop(_solid_files(aside, name))
            done.triangles = solid.triangles
            done.pockets = len(lobes)
            done.bed_fits = solid.bed_fits
            used.append(res)
            if member:
                pitches.append(res or native)
        except Exception as exc:          # one province's failure is reported
            log.exception("%s failed", done.name)
            done.error = str(exc) or type(exc).__name__
            _drop(_solid_files(out_dir, name))       # one half written

    built_bar = None
    if make_bar and not report.cancelled and not stop():
        tell(len(names), total, "the border bar")
        try:
            if used:
                # Its own resolution: the bar's surface is read once over
                # the whole corridor, where a province's could be a
                # whole-country raster.
                bar_res = (_shipped("print.border_res_m") if bar_res_m is None
                           else bar_res_m) or native
                report.bar_res_m = bar_res
                # Past the half pixel the coarsest member stops short by.
                report.group_overlap_mm = group_overlap_mm(
                    max(pitches, default=0.0), definition.settings.mpm)
                result = build_draped_bar(
                    definition, str(raster_path),
                    ReprojectParams(dst_res_m=bar_res,
                                    resampling=Resampling[resampling],
                                    gdal_cache_mb=cache_mb),
                    terrain, str(work_dir / "border_surface.tif"),
                    overlap_mm=report.group_overlap_mm)
            else:
                report.group_overlap_mm = GROUP_OVERLAP_MM
                result = build_bar(definition)
            built_bar = result
            report.bar_too_big = result.too_big
            for piece, name in zip(result.pieces, result.file_names()):
                path = out_dir / name
                piece.export(str(path))
                report.bar_paths.append(path)
            # Every piece, not only those written again: this bar may be
            # split into fewer.
            _drop(aside.glob(f"{BORDER_STEM}_*.stl"))
        except Exception as exc:
            log.exception("border bar failed")
            report.bar_error = str(exc) or type(exc).__name__
    elif report.cancelled or stop():
        report.cancelled = True

    for index, group in enumerate(groups):
        if report.cancelled or stop():
            report.cancelled = True
            break
        tell(len(names) + (1 if make_bar else 0) + index, total,
             f"{group.name}: one model")
        written = _write_group(
            out_dir, definition, index, group, solids, built_bar,
            bambu_settings)
        report.groups.append(written)
        if not written.error:
            # Printed in the group now, not as solids of their own.
            for member in group.members:
                _drop(_solid_files(aside, member))
    if single_3mf and not report.cancelled and not stop():
        tell(total - 1, total, "the single 3MF")
        report.everything = _write_everything(
            out_dir, title, provinces, solids, groups, built_bar,
            definition, terrain, bambu_settings, report.bar_error)
    if not report.cancelled and (report.everything is None
                                 or not report.everything.error):
        # Written again, or not asked for: it is of the last map.
        _drop([aside / EVERYTHING_NAME])
    if not report.cancelled:
        # Written again, or dissolved since; one that failed is kept.
        failed = {group_file_name(g.name) for g in report.groups if g.error}
        _drop(p for p in aside.glob(f"{GROUP_STEM}_*.3mf")
              if p.name not in failed)
    report.set_aside = outputs(aside, names)
    try:
        aside.rmdir()                    # only if it is empty
    except OSError:
        pass

    tell(total, total, "done")
    report.seconds = time.perf_counter() - started
    return report


def _write_everything(out_dir, title, provinces, solids, groups, bar,
                      definition, terrain, bambu_settings,
                      bar_error: str) -> EverythingPrint:
    """The whole map in one 3MF, or what stopped it: a part missing from it
    is easily not noticed until the rest is printed."""
    missing = [name for name in provinces if name not in solids]
    if missing or bar_error:
        what = ", ".join(missing + (["the border bar"] if bar_error else []))
        return EverythingPrint(error=f"{what} did not build")
    try:
        # Generic PLA rather than the brands the project was saved with.
        preset = None if bambu_settings is None else find_preset(
            bambu_settings.get("printer_settings_id"))
        if preset is not None:
            bambu_settings = generic_pla(bambu_settings, preset,
                                         PROVINCE_COLOURS)
        done = write_everything(
            out_dir / EVERYTHING_NAME, title, provinces, solids, groups, bar,
            reach_mm=0.0 if definition is None else definition.settings.width_mm,
            mpm=terrain.mpm, margin_mm=terrain.bed_margin_mm,
            project_settings=bambu_settings)
        done.generic = preset is not None
        return done
    except Exception as exc:
        log.exception("the single 3MF failed")
        return EverythingPrint(error=str(exc) or type(exc).__name__)


def _write_group(out_dir, definition, index, group, solids, bar,
                 bambu_settings) -> GroupPrint:
    """Group ``index`` of ``definition`` written into ``out_dir``, from the
    members' solids and the bar's fused pieces -- or what stopped it."""
    done = GroupPrint(name=group.name, members=tuple(group.members))
    missing = [m for m in group.members if m not in solids]
    if missing:
        done.error = f"{', '.join(missing)} did not build"
        return done
    border = None
    if bar is not None and index in bar.groups:
        border = GroupPart("Borders", bar.groups[index], tuple(bar.origin_m))
    try:
        written = write_group(
            out_dir / group_file_name(group.name), group.name,
            [solids[m] for m in group.members], border,
            definition.settings.mpm, bed_mm=definition.settings.bed_mm,
            project_settings=bambu_settings)
    except Exception as exc:
        log.exception("%s failed", done.name)
        done.error = str(exc) or type(exc).__name__
        return done
    written.bed_fits = index not in definition.group_too_big()
    return written


__all__ = ["BORDER_STEM", "PREVIOUS_DIR", "PrintAllReport", "ProvincePrint", "build_terrain",
           "outputs", "print_all"]
