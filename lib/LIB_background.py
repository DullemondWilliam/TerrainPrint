"""
LIB_background.py

A picture laid behind the map in the terrain editor: a sketch, a scan, or a
plan of where the bar is to be split.  It is only ever looked at; nothing is
built from it.

Where it goes comes from the world file beside it (``plan.pgw`` for
``plan.png``), read as ``crs.working`` metres, when there is one that lands on
the map.  Any other picture is fitted round the provinces, and is moved and
sized from there.  A project keeps its picture's path and place in
``background.json``; the picture itself stays where it is.
"""

import json
import logging
import os
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

log = logging.getLogger(__name__)

BACKGROUND_NAME = "background.json"
#: A picture's longer side is brought down to this for the map.
MAX_SIDE_PX = 3000
#: How solid the land is drawn over a picture, in per cent.
DEFAULT_LAND = 50


class BackgroundError(Exception):
    """The picture cannot be used; the message says why."""


@dataclass(frozen=True)
class Background:
    """A picture and where it lies, in ``crs.working`` metres."""
    path: Path
    #: Where it was first put: (left, bottom, right, top).
    base: tuple
    size: float = 100.0         #: per cent of ``base``, about its centre
    right_km: float = 0.0       #: moved from there
    up_km: float = 0.0
    land: float = DEFAULT_LAND
    show: bool = True

    @property
    def extent(self) -> tuple:
        """(left, right, bottom, top), as ``imshow`` takes it."""
        left, bottom, right, top = self.base
        x = (left + right) / 2 + self.right_km * 1000
        y = (bottom + top) / 2 + self.up_km * 1000
        half_w = (right - left) / 2 * self.size / 100
        half_h = (top - bottom) / 2 * self.size / 100
        return x - half_w, x + half_w, y - half_h, y + half_h


def world_file(path) -> Path | None:
    """The world file beside a picture, or None: ``.pgw``, ``.pngw``, ``.wld``."""
    path = Path(path)
    ext = path.suffix.lstrip(".")
    names = [f".{ext}w", ".wld"]
    if len(ext) >= 3:
        names.insert(0, f".{ext[0]}{ext[-1]}w")
    for name in names:
        if path.with_suffix(name).is_file():
            return path.with_suffix(name)
    return None


def _world_bounds(path: Path, width: int, height: int) -> tuple | None:
    """The bounds a world file gives a picture, or None if it cannot be used."""
    try:
        a, d, b, e, c, f = map(float, path.read_text().split()[:6])
    except (OSError, ValueError):
        log.warning("%s not read as a world file", path)
        return None
    values = (a, b, c, d, e, f)
    if not np.isfinite(values).all() or a <= 0 or e >= 0 or b or d:
        log.warning("%s turns or flips its picture, so it is not used", path)
        return None
    left, top = c - a / 2, f - e / 2       # it gives the first pixel's centre
    return left, top + e * height, left + a * width, top


def _fit(width: int, height: int, bounds) -> tuple:
    """The smallest frame of the picture's shape round ``bounds``."""
    x0, y0, x1, y1 = bounds
    scale = max((x1 - x0) / width, (y1 - y0) / height)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    return (cx - width * scale / 2, cy - height * scale / 2,
            cx + width * scale / 2, cy + height * scale / 2)


def _overlaps(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def read_picture(path) -> tuple:
    """``(pixels, (width, height))``: RGBA for the map, and the full size."""
    path = Path(path)
    try:
        with Image.open(path) as image:
            if world_file(path) is None:      # a photo's own idea of upright
                image = ImageOps.exif_transpose(image)
            size = image.size
            image = image.convert("RGBA")
            image.thumbnail((MAX_SIDE_PX, MAX_SIDE_PX))
            return np.asarray(image), size
    except (OSError, ValueError, SyntaxError,
            Image.DecompressionBombError) as exc:
        raise BackgroundError(f"Cannot read {path.name}: {exc}") from exc


def place_picture(path, size, bounds) -> tuple:
    """``(Background, placed)``: a picture put on a map covering ``bounds``.

    ``placed`` is whether its world file put it there.
    """
    path = Path(path)
    world = world_file(path)
    base = _world_bounds(world, *size) if world is not None else None
    placed = base is not None and _overlaps(base, bounds)
    return (Background(path, base if placed else _fit(*size, bounds)), placed)


def save_background(file, background: Background | None) -> None:
    """Keep ``background`` in ``file``; None forgets the one there."""
    file = Path(file)
    if background is None:
        file.unlink(missing_ok=True)
        return
    temporary = file.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps({**asdict(background), "path": str(background.path)},
                   indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, file)


def load_background(file) -> Background | None:
    """The background kept in ``file``, or None if there is none to read."""
    file = Path(file)
    if not file.is_file():
        return None
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
        base = tuple(float(v) for v in data["base"])
        if len(base) != 4:
            raise ValueError("base is not four numbers")
        found = Background(Path(data["path"]), base)
        return replace(found, show=bool(data.get("show", True)),
                       **{key: float(data.get(key, getattr(found, key)))
                          for key in ("size", "right_km", "up_km", "land")})
    except (OSError, ValueError, KeyError, TypeError) as exc:
        log.warning("%s not read: %s", file, exc)
        return None
