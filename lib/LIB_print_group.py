#!/usr/bin/env python3
"""
LIB_print_group.py

A few touching provinces printed as one multi-colour model: each province a
part on its own filament, and the border bar between and around them a part of
its own, all where they lie on the map.

Printed apart, a border piece a few millimetres long is too small to handle
and its dovetails smaller still. Printed together, the parts touch along the
corridor and fuse where they meet, so the group needs no connectors at all.
The borders are defined with the group alone as targets, so every corridor
belongs to the group: between two members it is the seam, and against a
region left out (Québec, Maine) it is the group's land frontier, on the far
side as always.

Every solid already knows where it lies -- a province's ``origin_m`` and the
bar's are the metres points at their print-mm (0, 0) -- so bringing them into
one frame is a translation each, by the same metres per millimetre.

Run as a script, this builds one group and writes it as a Bambu Studio 3MF
(``LIB_threemf``):

    python -m lib.LIB_print_group --raster DEM.tif --out Maritimes.3mf \\
        --target "CAN_New Brunswick.geojson" --target ... \\
        --surrounding "CAN_Québec.geojson" --surrounding ... \\
        --settings-from "a project saved in Bambu Studio.3mf"

Pure (no Qt).
"""

import argparse
import time
from dataclasses import dataclass, field, replace
from pathlib import Path

import geopandas as gpd
import rasterio
import trimesh
from rasterio.crs import CRS
from rasterio.enums import Resampling

from lib.LIB_border_bar import build_draped_bar
from lib.LIB_border_plan import (EPSG_WORKING, BorderSettings, _safe_name,
                                 define_borders, load_border_settings,
                                 load_region)
from lib.LIB_print_all import build_terrain, prepare_dem
from lib.LIB_project_config import get as cfg, load_files, settings_files
from lib.LIB_project_config import shipped
from lib.LIB_raster_plan import finest_res, needs_warp, plan_run
from lib.LIB_raster_reproject import ReprojectParams
from lib.LIB_terrain_stl import TerrainParams, load_terrain_params
from lib.LIB_threemf import Part, read_project_settings, write_bambu_3mf

#: The colours a group is printed in when none are given: the provinces in
#: turn, then the border. Distinct on the bed and in the slicer.
PROVINCE_COLOURS = ("#C0392B", "#2E86C1", "#F1C40F", "#27AE60", "#8E44AD",
                    "#E67E22")
BORDER_COLOUR = "#161616"
BORDER_PART = "Borders"
#: How far the border part reaches under its neighbours, in print-mm. A solid
#: is meshed from pixel centres, so along an edge that runs with the grid it
#: stops half a pixel short of the corridor; a slicer gives an overlap of two
#: parts to one of them, so a little overlap is a seam that cannot open.
OVERLAP_MM = 0.1


@dataclass
class GroupPart:
    """One solid of the group, in the group's print-mm frame."""
    name: str
    mesh: object
    origin_m: tuple               #: where its own (0, 0) was, in metres


@dataclass
class GroupResult:
    """What :func:`build_group` made."""
    provinces: list = field(default_factory=list)   #: GroupPart each
    border: GroupPart = None                        #: the bar, all its pieces
    origin_m: tuple = (0.0, 0.0)                    #: the group's (0, 0)
    mpm: float = 0.0
    extent_mm: tuple = (0.0, 0.0, 0.0)
    seconds: float = 0.0

    @property
    def parts(self) -> list:
        return self.provinces + ([self.border] if self.border else [])


def _to_group(parts, mpm: float):
    """Move every part into one frame: the lowest corner of them all."""
    origin = (min(p.origin_m[0] for p in parts),
              min(p.origin_m[1] for p in parts))
    for part in parts:
        part.mesh = part.mesh.copy()
        part.mesh.apply_translation(((part.origin_m[0] - origin[0]) / mpm,
                                     (part.origin_m[1] - origin[1]) / mpm, 0.0))
    return origin


def build_group(raster_path, targets: dict, surrounding: dict, work_dir, *,
                border_settings=None, terrain=None, res_m=None, bar_res_m=None,
                overlap_mm: float = OVERLAP_MM,
                resampling: str = "max", config=None,
                progress=None) -> GroupResult:
    """
    The group's solids, one frame for all of them.

    ``targets`` and ``surrounding`` map name -> geometry in the working CRS,
    as ``define_borders`` takes them. ``res_m`` is the crop's pitch for every
    province (0 for the DEM's own; None for each one's finest under
    ``terrain.max_triangles``); ``bar_res_m`` the bar's top (None for
    ``print.border_res_m``). ``border_settings`` and ``terrain`` are the
    shipped ones unless given; the connectors are always turned off.
    ``config`` is what each solid's frame fingerprints
    (``LIB_print_all.build_terrain``).
    """
    started = time.perf_counter()
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    tell = progress or (lambda text: None)
    settings = replace(border_settings or BorderSettings(),
                       connectors=False)
    terrain = terrain or TerrainParams()

    tell("defining the borders")
    definition = define_borders(targets, surrounding, settings)
    dst = CRS.from_user_input(EPSG_WORKING)
    with rasterio.open(str(raster_path)) as ds:
        raster_crs, native = ds.crs, float(ds.res[0])
    frame = dst if needs_warp(raster_crs, dst) else raster_crs

    result = GroupResult(mpm=settings.mpm)
    for name, geom in definition.targets.items():
        tell(f"{name}: cropping and meshing")

        def boundary(crs, geom=geom):
            if crs is None or CRS.from_user_input(crs) == dst:
                return geom
            return gpd.GeoSeries([geom], crs=EPSG_WORKING).to_crs(crs).iloc[0]

        res = res_m if res_m is not None else finest_res(
            raster_path, raster_crs, native, dst, boundary, True,
            terrain.max_triangles)
        warp, clip = plan_run(raster_crs, native, dst, res, boundary,
                              resampling=resampling)
        stem = _safe_name(name)
        crop = work_dir / f"{stem}_crop.tif"
        prepare_dem(raster_path, dst, boundary(frame), warp, clip,
                    work_dir / f"{stem}_warp.tif", crop)
        solid = build_terrain(str(crop), boundary(frame), None, terrain,
                              config=config)
        result.provinces.append(GroupPart(name, solid.mesh, tuple(solid.origin_m)))

    if definition.border is not None:
        tell("the border bar")
        if overlap_mm > 0:
            definition.border = definition.border.buffer(
                overlap_mm * settings.mpm, join_style="mitre")
        bar_res = (shipped("print.border_res_m") if bar_res_m is None
                   else bar_res_m)
        bar = build_draped_bar(
            definition, str(raster_path),
            ReprojectParams(dst_res_m=bar_res or native,
                            resampling=Resampling[resampling]),
            terrain, str(work_dir / "border_surface.tif"))
        mesh = bar.pieces[0] if len(bar.pieces) == 1 \
            else trimesh.util.concatenate(bar.pieces)
        result.border = GroupPart(BORDER_PART, mesh, tuple(bar.origin_m))

    result.origin_m = _to_group(result.parts, settings.mpm)
    low = min(p.mesh.bounds[0][0] for p in result.parts), \
        min(p.mesh.bounds[0][1] for p in result.parts)
    high = [max(p.mesh.bounds[1][i] for p in result.parts) for i in range(3)]
    result.extent_mm = (high[0] - low[0], high[1] - low[1], high[2])
    result.seconds = time.perf_counter() - started
    return result


def group_parts(result: GroupResult, colours=None, border_colour=BORDER_COLOUR):
    """The group as ``LIB_threemf`` parts: a filament per province, in order,
    and the next one for the border."""
    colours = list(colours or PROVINCE_COLOURS)
    if len(colours) < len(result.provinces):
        raise ValueError(f"{len(result.provinces)} provinces and only "
                         f"{len(colours)} colours.")
    parts = [Part(p.name, p.mesh, slot, colours[slot - 1])
             for slot, p in enumerate(result.provinces, start=1)]
    if result.border is not None:
        parts.append(Part(BORDER_PART, result.border.mesh, len(parts) + 1,
                          border_colour))
    return parts


def _names(paths) -> dict:
    """name -> geometry in the working CRS, a file each, named by its stem."""
    return {Path(p).stem: load_region(p)[0] for p in paths}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[1])
    ap.add_argument("--raster", required=True, help="the DEM")
    ap.add_argument("--out", required=True, help="the .3mf to write")
    ap.add_argument("--target", action="append", required=True,
                    help="a province of the group (repeat)")
    ap.add_argument("--surrounding", action="append", default=[],
                    help="a region beside it, not printed (repeat)")
    ap.add_argument("--settings-from",
                    help="a Bambu Studio 3MF to borrow the printer and "
                         "filaments from; without it the parts load all on "
                         "one filament")
    ap.add_argument("--res", type=float, default=None,
                    help="crop pitch, ground metres (default: the finest "
                         "under terrain.max_triangles)")
    ap.add_argument("--name", default=None, help="the object's name")
    ap.add_argument("--work", default=None, help="folder for the crops")
    args = ap.parse_args(argv)

    out = Path(args.out)
    work = Path(args.work) if args.work else out.with_suffix("")
    files = settings_files()
    config = load_files(*files)
    result = build_group(args.raster, _names(args.target),
                         _names(args.surrounding), work, res_m=args.res,
                         border_settings=load_border_settings(*files),
                         terrain=load_terrain_params(*files),
                         bar_res_m=cfg("print.border_res_m", config=config),
                         config=config, progress=lambda t: print(f"  {t}"))
    settings = read_project_settings(args.settings_from) \
        if args.settings_from else None
    write_bambu_3mf(out, group_parts(result), args.name or out.stem,
                    bed_mm=cfg("print.bed_mm", config=config),
                    project_settings=settings)
    w, d, h = result.extent_mm
    print(f"Wrote {out}: {len(result.parts)} parts, {w:.1f} x {d:.1f} x "
          f"{h:.1f} mm, in {result.seconds:.0f} s.")
    for part in group_parts(result):
        print(f"  filament {part.filament} {part.colour}  {part.name}  "
              f"{len(part.mesh.faces):,} triangles")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["BORDER_PART", "GroupPart", "GroupResult", "build_group",
           "group_parts"]
