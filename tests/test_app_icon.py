"""The application icon: the file is whole, and the apps put it on."""

import pytest

import UI_island_editor
import UI_terrain_editor
import UI_terrainprint
from lib import LIB_app_icon as I


def test_the_ico_holds_every_size(qapp):
    from PySide6.QtGui import QIcon

    sizes = {s.width() for s in QIcon(str(I.ICON_PATH)).availableSizes()}
    assert sizes == set(I.SIZES)


def test_the_ico_matches_the_drawings(qapp, tmp_path):
    from PIL import Image, ImageChops

    built = I.build_ico(tmp_path / "built.ico")
    with Image.open(built) as new, Image.open(I.ICON_PATH) as kept:
        for size in I.SIZES:
            a = new.ico.getimage((size, size)).convert("RGBA")
            b = kept.ico.getimage((size, size)).convert("RGBA")
            # A few levels of slack: antialiasing may differ between Qt builds.
            worst = max(hi for _, hi in ImageChops.difference(a, b).getextrema())
            assert worst <= 8, f"{size} px is out of date: run lib.LIB_app_icon"


class _App:
    icon = None

    def __init__(self, *_):
        _App.icon = None

    def setWindowIcon(self, icon):
        _App.icon = icon

    def exec(self):
        return 0


class _Window:
    icon_when_shown = None

    def show(self):
        _Window.icon_when_shown = _App.icon


@pytest.mark.parametrize("module, window", [
    (UI_terrainprint, "TerrainPrint"),
    (UI_terrain_editor, "TerrainEditorTester"),
    (UI_island_editor, "IslandEditor"),
])
def test_each_app_has_the_icon_before_its_window_shows(
        qapp, monkeypatch, module, window):
    monkeypatch.setattr(module, "QApplication", _App)
    monkeypatch.setattr(module, window, _Window)
    monkeypatch.setattr(module, "start_logging", lambda *_: None)
    _Window.icon_when_shown = None
    assert module.main() == 0
    assert _Window.icon_when_shown is not None
    assert not _Window.icon_when_shown.isNull()


def test_a_missing_icon_does_not_stop_the_app(monkeypatch, tmp_path):
    monkeypatch.setattr(I, "ICON_PATH", tmp_path / "gone.ico")
    app = _App()
    I.set_app_icon(app)
    assert _App.icon is None
