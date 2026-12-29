"""
test_background.py

The picture behind the map: read, placed by its world file or fitted round the
provinces, kept with the project, and drawn under the Borders map without
moving the view or changing anything that is built.

Run with:  ./.venv/Scripts/python.exe -m pytest tests/test_background.py -v
"""

import geopandas as gpd
import numpy as np
import pytest
from PIL import Image
from shapely.geometry import box

import UI_terrain_editor as U
from lib import LIB_background as BG

X, Y, S = 6_000_000, 2_000_000, 200_000
BOUNDS = (X, Y, X + 2 * S, Y + S)


@pytest.fixture
def picture(tmp_path):
    path = tmp_path / "plan.png"
    Image.new("RGB", (400, 100), "red").save(path)
    return path


def _world(picture, *lines, name="plan.pgw"):
    (picture.parent / name).write_text("\n".join(map(str, lines)))


class TestPlacing:
    def test_a_plain_picture_is_fitted_round_the_provinces(self, picture):
        found, placed = BG.place_picture(picture, (400, 100), BOUNDS)
        left, right, bottom, top = found.extent
        assert not placed
        assert (right - left) / (top - bottom) == pytest.approx(4)
        assert box(left, bottom, right, top).buffer(1).covers(box(*BOUNDS))
        assert ((left + right) / 2, (bottom + top) / 2) == pytest.approx(
            (X + S, Y + S / 2))

    @pytest.mark.parametrize("name", ["plan.pgw", "plan.pngw", "plan.wld"])
    def test_a_world_file_places_it(self, picture, name):
        # The first pixel's centre, so its corner is half a pixel up and left.
        _world(picture, 1000, 0, 0, -1000, X + 500, Y + S - 500, name=name)
        found, placed = BG.place_picture(picture, (400, 100), BOUNDS)
        assert placed
        assert found.extent == pytest.approx(
            (X, X + 400_000, Y + S - 100_000, Y + S))

    @pytest.mark.parametrize("lines", [
        (0.01, 0, 0, -0.01, -100, 60),              # degrees: off the map
        (1000, 200, 200, -1000, X, Y + S),          # turned
        (1000, 0, 0, 1000, X, Y),                   # upside down
        ("not", "a", "world", "file"),
    ])
    def test_a_world_file_that_will_not_do_is_passed_over(self, picture, lines):
        _world(picture, *lines)
        found, placed = BG.place_picture(picture, (400, 100), BOUNDS)
        assert not placed
        assert found.base == BG.place_picture(
            picture, (400, 100), BOUNDS)[0].base

    def test_size_and_moves_are_about_the_centre(self):
        moved = BG.Background("p", (0, 0, 4000, 2000), size=50, right_km=1,
                              up_km=-1)
        assert moved.extent == (2000, 4000, -500, 500)


class TestReading:
    def test_a_big_picture_is_brought_down(self, tmp_path):
        path = tmp_path / "big.png"
        Image.new("L", (BG.MAX_SIDE_PX * 2, 100)).save(path)
        pixels, size = BG.read_picture(path)
        assert size == (BG.MAX_SIDE_PX * 2, 100)
        assert pixels.shape == (50, BG.MAX_SIDE_PX, 4)

    def test_what_is_not_a_picture_says_so(self, tmp_path):
        path = tmp_path / "notes.png"
        path.write_text("hello")
        with pytest.raises(BG.BackgroundError, match="notes.png"):
            BG.read_picture(path)


class TestKeeping:
    def test_round_trip(self, tmp_path, picture):
        file = tmp_path / "background.json"
        kept = BG.Background(picture, (1.0, 2.0, 3.0, 4.0), 80.0, 5.0, -6.0,
                             30.0, False)
        BG.save_background(file, kept)
        assert BG.load_background(file) == kept
        BG.save_background(file, None)
        assert BG.load_background(file) is None and picture.is_file()

    @pytest.mark.parametrize("text", ["", "[]", "{}", '{"path": "a", "base": [1]}'])
    def test_a_damaged_file_is_no_background(self, tmp_path, text):
        file = tmp_path / "background.json"
        file.write_text(text)
        assert BG.load_background(file) is None


@pytest.fixture
def window(tmp_path, qtbot):
    w = U.TerrainEditorTester()
    qtbot.addWidget(w)
    w.pin_project(tmp_path / "stl", tmp_path / "borders",
                  tmp_path / "background.json")
    paths = []
    for name, geom in {"West": box(X, Y, X + S, Y + S),
                       "East": box(X + S, Y, X + 2 * S, Y + S)}.items():
        paths.append(tmp_path / f"{name}.geojson")
        gpd.GeoDataFrame(geometry=[geom], crs="EPSG:3347").to_file(
            paths[-1], driver="GeoJSON")
    w.add_regions(paths, "target")
    w.tabs.setCurrentIndex(1)
    return w


class TestEditor:
    def test_it_goes_under_see_through_land(self, window, picture):
        view = window.ax.get_xlim(), window.ax.get_ylim()
        assert window.import_background(picture)
        image, = window.ax.images
        assert image.get_extent() == pytest.approx(window.background.extent)
        lands = [p for p in window.ax.patches + window.ax.artists
                 if p.get_alpha() == 0.5]
        assert lands and all(image.get_zorder() < p.get_zorder() for p in lands)
        assert (window.ax.get_xlim(), window.ax.get_ylim()) == view

    def test_the_full_view_is_still_the_provinces(self, window, picture):
        window._draw_map(preserve_view=False)
        view = window.ax.get_xlim(), window.ax.get_ylim()
        window.import_background(picture)
        window.background_size_spin.setValue(900)
        window._draw_map(preserve_view=False)
        np.testing.assert_allclose(
            (window.ax.get_xlim(), window.ax.get_ylim()), view)

    def test_the_controls_move_it_and_are_kept(self, window, picture):
        window.import_background(picture)
        x0, x1 = window.background.extent[:2]
        window.background_right_spin.setValue(30)
        window.land_spin.setValue(20)
        assert window.ax.images[0].get_extent()[:2] == pytest.approx(
            [x0 + 30_000, x1 + 30_000])
        assert BG.load_background(window._background_file) == window.background

    def test_hidden_it_leaves_the_map_as_it_was(self, window, picture):
        window.import_background(picture)
        window.btn_background_show.click()
        assert not window.ax.images and not window.background.show

    def test_a_project_opens_with_its_picture(self, window, picture, tmp_path,
                                              qtbot):
        window.import_background(picture)
        window.background_size_spin.setValue(150)
        again = U.TerrainEditorTester()
        qtbot.addWidget(again)
        again.pin_project(tmp_path, tmp_path, window._background_file)
        assert again.background == window.background
        assert again.background_size_spin.value() == 150
        assert again.background_size_spin.isEnabledTo(again.grp_background)

    def test_a_picture_that_has_gone_keeps_its_place(self, window, picture,
                                                     tmp_path, qtbot):
        window.import_background(picture)
        picture.unlink()
        again = U.TerrainEditorTester()
        qtbot.addWidget(again)
        again.pin_project(tmp_path, tmp_path, window._background_file)
        assert again.background is not None and window._background_file.is_file()
        assert not again.btn_background_show.isEnabledTo(
            again.grp_background)
        assert again.btn_background_clear.isEnabledTo(
            again.grp_background)

    def test_remove_forgets_it_and_leaves_the_file(self, window, picture):
        window.import_background(picture)
        window.btn_background_clear.click()
        assert window.background is None and not window.ax.images
        assert not window._background_file.exists() and picture.is_file()

    def test_a_bad_picture_leaves_the_one_there(self, window, picture, tmp_path,
                                                monkeypatch):
        said = []
        monkeypatch.setattr(U.QMessageBox, "warning",
                            lambda *a, **k: said.append(a[-1]))
        window.import_background(picture)
        before = window.background
        bad = tmp_path / "bad.png"
        bad.write_text("no")
        assert not window.import_background(bad)
        assert said and window.background == before

    def test_it_shows_under_defined_borders(self, window, picture):
        window.import_background(picture)
        window.apply_borders(U.define_borders(
            window.targets, window.surrounding, window.border_settings()))
        assert len(window.ax.images) == 1
        window._draw_lobes()
        assert len(window.ax.images) == 1
