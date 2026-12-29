"""The TerrainPrint icon: a mountain in two pieces, joined by a dovetail.

``set_app_icon(app)`` puts it on every window of a Qt application, and on the
Windows taskbar button.

The drawings are ``assets/terrainprint.svg`` and, for 32 px and under,
``assets/terrainprint_small.svg``, which has a wider gap and a bigger dovetail.
``assets/terrainprint.ico`` holds both at every size Windows asks for. After
editing a drawing, rebuild it with::

    python -m lib.LIB_app_icon
"""

from __future__ import annotations

import logging
import sys
from io import BytesIO
from pathlib import Path

log = logging.getLogger(__name__)

ASSETS = Path(__file__).resolve().parent.parent / "assets"
ICON_PATH = ASSETS / "terrainprint.ico"
DRAWING = ASSETS / "terrainprint.svg"
SMALL_DRAWING = ASSETS / "terrainprint_small.svg"

#: The sizes in the .ico, in pixels.
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
#: The largest size drawn from ``SMALL_DRAWING``.
SMALL_MAX = 32

#: What Windows groups taskbar buttons by. Without one of its own, a script run
#: by python.exe is grouped under Python and shows Python's icon.
APP_ID = "TerrainPrint.TerrainPrint"


def set_app_icon(app) -> None:
    """Give every window of ``app`` the icon. Call before showing a window."""
    from PySide6.QtGui import QIcon

    if sys.platform == "win32":
        import ctypes
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except (AttributeError, OSError):
            log.warning("could not set the taskbar identity", exc_info=True)
    if not ICON_PATH.is_file():
        log.warning("no icon at %s", ICON_PATH)
        return
    app.setWindowIcon(QIcon(str(ICON_PATH)))


def build_ico(path: Path = ICON_PATH) -> Path:
    """Draw the .ico from the two SVGs."""
    from PIL import Image
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    images = []
    for size in SIZES:
        drawing = SMALL_DRAWING if size <= SMALL_MAX else DRAWING
        image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        QSvgRenderer(str(drawing)).render(painter)
        painter.end()
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, "PNG")
        images.append(Image.open(BytesIO(buffer.data().data())).convert("RGBA"))
    images[-1].save(path, format="ICO", sizes=[(s, s) for s in SIZES],
                    append_images=images[:-1])
    return path


if __name__ == "__main__":
    print(build_ico())
