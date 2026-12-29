"""
LIB_province_diff.py

What cleaning did to a province: the land taken away, the land added, and what
that came to.

Both files are read into the working metre CRS and compared there.  A cleaned
file has been to metres and back, so even an untouched coast differs from its
source by a fraction of a millimetre, and a plain difference returns that as
thousands of hairline slivers.  A piece counts only if it is wider than
``MIN_WIDTH_M``, far below anything a printed map can show.
"""

import logging
from dataclasses import dataclass

import geopandas as gpd
import shapely
from shapely.geometry import MultiPolygon
from shapely.ops import unary_union

from lib.LIB_island_merging import _polygons

log = logging.getLogger(__name__)

#: Narrower than this is rounding, not an edit (ground metres).  1 m is
#: 0.000125 mm at 1:8,000,000.
MIN_WIDTH_M = 1.0
_M2_PER_KM2 = 1e6
_M_PER_KM = 1e3


def read_province(path, crs):
    """
    The province at ``path`` as one polygonal geometry in ``crs``.

    Raises ``ValueError`` for a file that holds no polygons or names no CRS:
    without one there is nothing to place it against.
    """
    gdf = gpd.read_file(path)
    if gdf.crs is None:
        raise ValueError(f"{path} has no coordinate system.")
    geoms = [shapely.make_valid(g) for g in gdf.to_crs(crs).geometry
             if g is not None]
    parts = _polygons(unary_union(geoms)) if geoms else []
    if not parts:
        raise ValueError(f"{path} holds no polygon geometry.")
    return MultiPolygon(parts)


def _real_pieces(geom):
    """The pieces of ``geom`` wider than the rounding, or None if there are none."""
    pieces = _polygons(geom)
    if not pieces:
        return None
    inset = shapely.buffer(pieces, -MIN_WIDTH_M / 2.0)
    real = [p for p, core in zip(pieces, inset) if not core.is_empty]
    return MultiPolygon(real) if real else None


def _lakes(parts) -> int:
    return sum(len(p.interiors) for p in parts)


@dataclass(frozen=True)
class ProvinceDiff:
    """Cleaned against original.  Geometries are None where there is nothing."""
    kept: object
    removed: object
    added: object
    land_before_km2: float
    land_after_km2: float
    removed_km2: float
    added_km2: float
    islands_before: int
    islands_after: int
    lakes_before: int
    lakes_after: int
    coast_before_km: float
    coast_after_km: float

    @property
    def identical(self) -> bool:
        return self.removed is None and self.added is None


def diff_provinces(original, cleaned) -> ProvinceDiff:
    """Compare two geometries in the same metre CRS."""
    before, after = _polygons(original), _polygons(cleaned)
    removed = _real_pieces(original.difference(cleaned))
    added = _real_pieces(cleaned.difference(original))
    return ProvinceDiff(
        kept=original.intersection(cleaned),
        removed=removed,
        added=added,
        land_before_km2=original.area / _M2_PER_KM2,
        land_after_km2=cleaned.area / _M2_PER_KM2,
        removed_km2=removed.area / _M2_PER_KM2 if removed else 0.0,
        added_km2=added.area / _M2_PER_KM2 if added else 0.0,
        islands_before=len(before),
        islands_after=len(after),
        lakes_before=_lakes(before),
        lakes_after=_lakes(after),
        coast_before_km=original.boundary.length / _M_PER_KM,
        coast_after_km=cleaned.boundary.length / _M_PER_KM,
    )


def diff_files(original_path, cleaned_path, crs) -> ProvinceDiff:
    """Compare the province files at the two paths, in metre CRS ``crs``."""
    return diff_provinces(read_province(original_path, crs),
                          read_province(cleaned_path, crs))
