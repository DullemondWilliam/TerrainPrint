"""
test_project_state.py

The project folder (LIB_project_state), the difference between an original and
a cleaned province (LIB_province_diff), and the GeoTIFF preview
(LIB_raster_preview).
"""

import json
import os

import geopandas as gpd
import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import MultiPolygon, Polygon, box

from lib import LIB_raster_preview as preview
from lib.LIB_project_state import (CLEANED, MISSING, RAW, Project, ProjectError,
                                   create_project, find_projects, open_project,
                                   summarize_project)
from lib.LIB_province_diff import diff_files, diff_provinces, read_province

CRS = "EPSG:3347"
#: Somewhere in Canada, in EPSG:3347 metres.
X, Y = 6_000_000, 2_000_000


def square(dx=0, dy=0, size=100_000):
    return box(X + dx, Y + dy, X + dx + size, Y + dy + size)


def write_province(path, geom, crs="EPSG:4326"):
    frame = gpd.GeoDataFrame([{"name": path.stem, "geometry": geom}],
                             geometry="geometry", crs=CRS)
    frame.to_crs(crs).to_file(path, driver="GeoJSON")
    return path


class TestProjectList:
    def inputs(self, tmp_path):
        paths = [tmp_path / f"CAN_{name}.geojson" for name in "ABC"]
        for path in paths:
            path.write_text("{}", encoding="utf-8")
        return paths

    def test_a_summary_counts_the_provinces(self, tmp_path):
        project = open_project(tmp_path / "map")
        a, b, c = self.inputs(tmp_path)
        project.set_provinces([a, b, c])
        project.set_geotiff(tmp_path / "dem.tif")
        project.cleaned_path(a).write_text("{}", encoding="utf-8")
        c.unlink()
        summary = summarize_project(project.folder)
        assert (summary.provinces, summary.cleaned, summary.missing) == (3, 1, 1)
        assert summary.geotiff == "dem.tif" and summary.problem is None

    def test_a_summary_writes_nothing(self, tmp_path):
        folder = tmp_path / "map"
        folder.mkdir()
        (folder / "project.json").write_text("{", encoding="utf-8")
        assert summarize_project(folder).problem
        assert [p.name for p in folder.iterdir()] == ["project.json"]

    def test_only_projects_are_found_newest_first(self, tmp_path):
        older = open_project(tmp_path / "older")
        open_project(tmp_path / "newer")
        (tmp_path / "plain").mkdir()
        (tmp_path / "file.txt").write_text("", encoding="utf-8")
        os.utime(older.folder / "project.json", (1_000, 1_000))
        assert [s.folder.name for s in find_projects(tmp_path)] == ["newer", "older"]

    def test_a_cleaned_file_counts_as_a_change(self, tmp_path):
        project = open_project(tmp_path / "map")
        (project.cleaned_dir / "CAN_A.geojson").write_text("{}", encoding="utf-8")
        os.utime(project.folder / "project.json", (1_000, 1_000))
        assert summarize_project(project.folder).changed > 1_000

    def test_elsewhere_is_listed_once_and_a_lost_one_left_out(self, tmp_path):
        root = tmp_path / "Projects"
        here = open_project(root / "here")
        away = open_project(tmp_path / "away")
        found = find_projects(root, [str(away.folder), str(here.folder),
                                     str(tmp_path / "gone")])
        assert sorted(s.folder.name for s in found) == ["away", "here"]

    def test_a_missing_root_is_an_empty_list(self, tmp_path):
        assert find_projects(tmp_path / "none") == []

    def test_create_makes_the_folder(self, tmp_path):
        assert create_project(tmp_path / "Projects", "  Atlantic ").folder \
            == tmp_path / "Projects" / "Atlantic"
        assert (tmp_path / "Projects" / "Atlantic" / "project.json").is_file()

    @pytest.mark.parametrize("name", ["", "   ", "a/b", "a\\b", "a:b", "..", "end.",
                                      "con", "NUL.txt", "lpt1"])
    def test_create_refuses_a_bad_name(self, tmp_path, name):
        root = tmp_path / "Projects"
        root.mkdir()
        with pytest.raises(ProjectError):
            create_project(root, name)
        assert not list(root.iterdir())

    def test_create_refuses_a_name_taken(self, tmp_path):
        (tmp_path / "Atlantic").mkdir()
        with pytest.raises(ProjectError, match="already exists"):
            create_project(tmp_path, "Atlantic")


class TestProject:
    def test_a_new_folder_becomes_a_project(self, tmp_path):
        folder = tmp_path / "map"
        project = open_project(folder)
        assert (folder / "project.json").is_file()
        assert project.cleaned_dir.is_dir() and project.preview_dir.is_dir()

    def test_opening_leaves_other_files_alone(self, tmp_path):
        (tmp_path / "notes.txt").write_text("mine", encoding="utf-8")
        open_project(tmp_path)
        assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "mine"

    def test_inputs_survive_reopening(self, tmp_path):
        project = open_project(tmp_path)
        project.set_provinces(["a/CAN_Québec.geojson"])
        project.set_surrounding(["a/US_maine.geojson"])
        project.set_geotiff("b/dem.tif")
        again = open_project(tmp_path)
        assert [p.stem for p in again.provinces] == ["CAN_Québec"]
        assert [p.stem for p in again.surrounding] == ["US_maine"]
        assert again.geotiff.name == "dem.tif"

    @pytest.mark.parametrize("text", ["{not json", "[]", '{"provinces": []}'])
    def test_a_bad_manifest_is_refused_not_overwritten(self, tmp_path, text):
        manifest = tmp_path / "project.json"
        manifest.write_text(text, encoding="utf-8")
        with pytest.raises(ProjectError):
            open_project(tmp_path)
        assert manifest.read_text(encoding="utf-8") == text

    def test_a_file_is_not_province_and_surrounding_at_once(self, tmp_path):
        project = open_project(tmp_path)
        project.set_provinces(["a/X.geojson"])
        project.set_surrounding(["a/X.geojson", "a/Y.geojson"])
        assert [p.stem for p in project.surrounding] == ["Y"]
        project.set_provinces(["a/X.geojson", "a/Y.geojson"])
        assert project.surrounding == []

    def test_status_follows_the_files(self, tmp_path):
        project = open_project(tmp_path / "map")
        source = tmp_path / "CAN_Test.geojson"
        assert project.status(source) == MISSING
        source.write_text("{}", encoding="utf-8")
        assert project.status(source) == RAW
        project.cleaned_path(source).write_text("{}", encoding="utf-8")
        assert project.status(source) == CLEANED

    def test_dropping_a_province_keeps_its_cleaned_file(self, tmp_path):
        project = open_project(tmp_path / "map")
        source = tmp_path / "CAN_Test.geojson"
        source.write_text("{}", encoding="utf-8")
        project.set_provinces([source])
        project.cleaned_path(source).write_text("{}", encoding="utf-8")
        project.set_provinces([])
        project.set_provinces([source])
        assert project.status(source) == CLEANED

    def test_the_print_scale_survives_reopening(self, tmp_path):
        project = open_project(tmp_path)
        assert project.scale is None
        project.set_scale(2_000_000)
        assert open_project(tmp_path).scale == 2_000_000
        project.set_scale(None)
        assert open_project(tmp_path).scale is None

    @pytest.mark.parametrize("scale", [0, -5, 2.5])
    def test_a_print_scale_that_is_not_1_to_n_is_refused(self, tmp_path, scale):
        project = open_project(tmp_path)
        with pytest.raises(ProjectError):
            project.set_scale(scale)
        assert open_project(tmp_path).scale is None

    def test_the_projection_survives_reopening(self, tmp_path):
        project = open_project(tmp_path)
        assert project.crs is None and project.work_crs == "EPSG:3347"
        project.set_crs("EPSG:25833")
        assert open_project(tmp_path).work_crs == "EPSG:25833"
        project.set_crs(None)
        assert open_project(tmp_path).work_crs == "EPSG:3347"

    @pytest.mark.parametrize("crs", ["EPSG:4326", "EPSG:2263", "Norway"])
    def test_a_projection_not_in_metres_is_refused(self, tmp_path, crs):
        project = open_project(tmp_path)
        with pytest.raises(ProjectError):
            project.set_crs(crs)
        assert open_project(tmp_path).crs is None

    def test_a_save_that_cannot_land_says_so(self, tmp_path):
        project = Project(folder=tmp_path / "gone")
        with pytest.raises(ProjectError):
            project.save()


class TestDiff:
    def test_a_round_trip_through_a_file_is_no_difference(self, tmp_path):
        """Lat/lon and back moves every vertex; none of that may count."""
        shape = MultiPolygon([Polygon([(X, Y), (X + 90_000, Y + 7_123),
                                       (X + 81_000, Y + 94_321), (X + 3_333, Y + 70_001)])])
        a = write_province(tmp_path / "a.geojson", shape)
        b = write_province(tmp_path / "b.geojson", read_province(a, CRS))
        diff = diff_files(a, b, CRS)
        assert diff.identical
        assert diff.removed_km2 == diff.added_km2 == 0.0

    def test_land_removed_and_added_are_measured(self):
        islands = MultiPolygon([square(), square(dx=300_000, size=10_000)])
        grown = square().union(square(dx=100_000, size=20_000))
        diff = diff_provinces(islands, MultiPolygon([grown]))
        assert diff.removed_km2 == pytest.approx(100.0)
        assert diff.added_km2 == pytest.approx(400.0)
        assert (diff.islands_before, diff.islands_after) == (2, 1)
        assert diff.land_after_km2 - diff.land_before_km2 == pytest.approx(300.0)
        assert not diff.identical

    def test_lakes_are_counted(self):
        lake = square().difference(square(dx=40_000, dy=40_000, size=10_000))
        diff = diff_provinces(MultiPolygon([lake]), MultiPolygon([square()]))
        assert (diff.lakes_before, diff.lakes_after) == (1, 0)
        assert diff.added_km2 == pytest.approx(100.0)

    def test_a_file_with_no_crs_is_refused(self, tmp_path):
        frame = gpd.GeoDataFrame({"geometry": [square()]}, geometry="geometry")
        frame.to_file(tmp_path / "none.shp")
        with pytest.raises(ValueError, match="no coordinate system"):
            read_province(tmp_path / "none.shp", CRS)

    def test_a_file_with_no_polygons_is_refused(self, tmp_path):
        path = tmp_path / "points.geojson"
        path.write_text(json.dumps({"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {},
             "geometry": {"type": "Point", "coordinates": [-90, 55]}}]}),
            encoding="utf-8")
        with pytest.raises(ValueError, match="no polygon"):
            read_province(path, CRS)


@pytest.fixture
def tiff(tmp_path):
    """A 40 x 20 raster with its west half nodata."""
    path = tmp_path / "dem.tif"
    values = np.full((20, 40), 500.0, dtype="float32")
    values[:, :20] = -32767.0
    with rasterio.open(path, "w", driver="GTiff", width=40, height=20, count=1,
                       dtype="float32", crs=CRS, nodata=-32767.0,
                       transform=from_origin(X, Y, 1000, 1000)) as dst:
        dst.write(values, 1)
    return path


class TestRasterPreview:
    def test_values_nodata_and_extent(self, tiff):
        result = preview.raster_preview(tiff, CRS)
        assert result.values.shape == (20, 40)
        assert np.isnan(result.values[:, :20]).all()
        assert (result.values[:, 20:] == 500.0).all()
        assert result.extent == (X, X + 40_000, Y - 20_000, Y)

    def test_a_big_raster_comes_down_to_size(self, tmp_path, monkeypatch, tiff):
        monkeypatch.setattr(preview, "PREVIEW_PX", 10)
        result = preview.raster_preview(tiff, CRS)
        assert result.values.shape == (5, 10)
        assert np.isnan(result.values[:, 0]).all() and not np.isnan(result.values[:, 9]).any()

    def test_it_is_warped_into_the_crs_asked_for(self, tiff):
        result = preview.raster_preview(tiff, "EPSG:4326")
        left, right, bottom, top = result.extent
        assert -180 < left < right < 180 and 0 < bottom < top < 90

    def test_the_cache_serves_the_second_read(self, tiff, tmp_path, monkeypatch):
        cache = tmp_path / "cache"
        cache.mkdir()
        first = preview.raster_preview(tiff, CRS, cache)
        monkeypatch.setattr(preview.rasterio, "open", None)
        second = preview.raster_preview(tiff, CRS, cache)
        assert np.array_equal(first.values, second.values, equal_nan=True)
        assert second.extent == first.extent

    def test_a_changed_file_misses_the_cache(self, tiff, tmp_path):
        cache = tmp_path / "cache"
        cache.mkdir()
        preview.raster_preview(tiff, CRS, cache)
        with rasterio.open(tiff, "r+") as dst:
            dst.write(np.full((20, 40), 9.0, dtype="float32"), 1)
        assert np.nanmax(preview.raster_preview(tiff, CRS, cache).values) == 9.0

    def test_a_corrupt_cache_is_read_past(self, tiff, tmp_path):
        cache = tmp_path / "cache"
        cache.mkdir()
        preview.raster_preview(tiff, CRS, cache)
        for file in cache.iterdir():
            file.write_bytes(b"not a cache")
        assert preview.raster_preview(tiff, CRS, cache).values.shape == (20, 40)

    def test_a_read_can_be_cancelled(self, tiff):
        with pytest.raises(preview.PreviewCancelled):
            preview.raster_preview(tiff, CRS, cancelled=lambda: True)

    def test_a_raster_with_no_crs_is_refused(self, tmp_path):
        path = tmp_path / "bare.tif"
        with rasterio.open(path, "w", driver="GTiff", width=4, height=4, count=1,
                           dtype="float32") as dst:
            dst.write(np.zeros((4, 4), dtype="float32"), 1)
        with pytest.raises(ValueError, match="no coordinate system"):
            preview.raster_preview(path, CRS)
