"""
LIB_raster_preview.py

A small picture of a GeoTIFF, to put behind a map.

The national DEM is 47,831 x 42,126 pixels with no overviews, so even a coarse
read decompresses the whole file: a minute, every time.  The preview is
therefore read in strips, so it can be cancelled between them, and kept in a
cache keyed on the file's path, size and modification time.
"""

import hashlib
import logging
import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rasterio
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.vrt import WarpedVRT
from rasterio.windows import Window

log = logging.getLogger(__name__)

#: Longest side of the preview (pixels).
PREVIEW_PX = 1200
#: How many strips it is read in, so cancelling takes a second or two.
PREVIEW_STRIPS = 40


class PreviewCancelled(Exception):
    """The caller asked the read to stop."""


@dataclass(frozen=True)
class RasterPreview:
    """``values`` is float32 with NaN for nodata, north up.  ``extent`` is
    ``(left, right, bottom, top)`` in the CRS asked for."""
    values: np.ndarray
    extent: tuple


def _cache_file(path, crs, cache_dir) -> Path:
    stat = os.stat(path)
    key = f"{Path(path).resolve()}|{stat.st_size}|{stat.st_mtime_ns}|{crs}|{PREVIEW_PX}"
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
    return Path(cache_dir) / f"raster_{digest}.npz"


def _read_cache(path):
    """The preview cached at ``path``, or None; a bad cache is just a miss."""
    try:
        with np.load(path) as data:
            return RasterPreview(data["values"], tuple(data["extent"].tolist()))
    except (OSError, ValueError, KeyError) as exc:
        log.warning("Ignoring preview cache %s: %s", path, exc)
        return None


def _write_cache(path, preview) -> None:
    """Keep ``preview``; failing to costs the next read, never this one."""
    temporary = Path(f"{path}.tmp")
    try:
        with open(temporary, "wb") as f:
            np.savez_compressed(f, values=preview.values,
                                extent=np.array(preview.extent))
        os.replace(temporary, path)
    except OSError as exc:
        log.warning("Could not cache the preview: %s", exc)


def _read_strips(src, width, height, cancelled) -> np.ndarray:
    """``src`` read down to ``height`` x ``width``, a strip at a time."""
    values = np.full((height, width), np.nan, dtype="float32")
    row_scale = src.height / height
    strips = np.array_split(np.arange(height), min(PREVIEW_STRIPS, height))
    for rows in strips:
        if cancelled():
            raise PreviewCancelled()
        top, count = int(rows[0]), len(rows)
        window = Window(0, top * row_scale, src.width, count * row_scale)
        strip = src.read(1, window=window, out_shape=(count, width),
                         resampling=Resampling.nearest, masked=True)
        values[top:top + count] = strip.astype("float32").filled(np.nan)
    return values


def raster_preview(path, crs, cache_dir=None, cancelled=lambda: False) -> RasterPreview:
    """
    A preview of the GeoTIFF at ``path`` in ``crs``, from the cache if it has one.

    Raises ``ValueError`` for a raster with no CRS, and
    :class:`PreviewCancelled` once ``cancelled()`` turns true.
    """
    cache = _cache_file(path, crs, cache_dir) if cache_dir is not None else None
    if cache is not None and cache.exists():
        preview = _read_cache(cache)
        if preview is not None:
            return preview

    with rasterio.open(path) as dataset:
        if dataset.crs is None:
            raise ValueError(f"{path} has no coordinate system.")
        vrt = None
        if dataset.crs != CRS.from_user_input(crs):
            vrt = WarpedVRT(dataset, crs=crs, resampling=Resampling.nearest)
        src = vrt or dataset
        try:
            ratio = PREVIEW_PX / max(src.width, src.height)
            width = max(1, min(src.width, round(src.width * ratio)))
            height = max(1, min(src.height, round(src.height * ratio)))
            values = _read_strips(src, width, height, cancelled)
            b = src.bounds
            preview = RasterPreview(values, (b.left, b.right, b.bottom, b.top))
        finally:
            if vrt is not None:
                vrt.close()

    if cache is not None:
        _write_cache(cache, preview)
    return preview
