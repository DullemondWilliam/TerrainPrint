# Documentation

Start with the [Usage Guide](USAGE_GUIDE.md). The rest are for when you need
them.

## Using TerrainPrint

| Document | What it covers |
|---|---|
| [Usage Guide](USAGE_GUIDE.md) | Setup, getting the elevation model, and the whole workflow from province files to STLs, step by step. Includes troubleshooting. |
| [Printing and Assembly](PRINTING.md) | Printer settings, which way up, sizes and fit, and how the pieces go together. |
| [Stress points](USING_STRESS_POINTS.md) | How the island editor finds the necks that will break, how to read a severity, and the library behind it. |
| [Reference](REFERENCE.md) | Directory layout, settings files, file formats, coordinate systems and command-line tools. |

## Command-line tools

Each of these libraries also runs on its own. You only need them outside the
editors.

| Document | Library |
|---|---|
| [Clipping the DEM to a province](USING_GEOTIFF_CLIP.md) | `LIB_geotiff_clip` |
| [Warping the DEM into the print CRS](USING_RASTER_REPROJECT.md) | `LIB_raster_reproject` |
| [Building a printable terrain solid](USING_TERRAIN_STL.md) | `LIB_terrain_stl` |
| [Converting a DEM with the DEMto3D QGIS plugin](USING_DEMTO3D.md) | `LIB_terrain_trim`. Superseded by `LIB_terrain_stl`; kept for the QGIS route. |

## Working on the code

| Document | What it covers |
|---|---|
| [Contributing](../CONTRIBUTING.md) | Setting up, running the tests, and the commit and pull-request routine. |
| [Changelog](../CHANGELOG.md) | What changed, release by release. |
| [UI Guide](UI_GUIDE.md) | The rules every window follows: layout, labels, keyboard, colour, long work. |
| [Building UI Harnesses](BUILDING_UI_HARNESSES.md) | How to build a small inspection window for a library. |
| [Performance](PERFORMANCE.md) | Measured optimizations, the benchmarks, and findings deferred for follow-up. |

## Design records

These record why things were built the way they were. Each says at the top
whether it has been built, and what changed since.

| Document | What it designs |
|---|---|
| [Island editor requirements](REQUIREMENTS_ISLAND_EDITOR.md) | `UI_island_editor`: every operation, undo, and the decisions behind them. |
| [Borders in the terrain editor](PLANNING_TERRAIN_EDITOR_BORDERS.md) | The Import, Borders and STL tabs, the border bar and the connectors. |
| [Terrain STL](PLANNING_TERRAIN_STL.md) | `LIB_terrain_stl`: from a DEM to a watertight, coastline-cut solid. |
| [Stress points](PLANNING_STRESS_POINTS.md) | `LIB_stress_points`: finding the necks where a printed piece will break. |
