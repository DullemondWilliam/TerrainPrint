# Changelog

Notable changes to TerrainPrint. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## Unreleased

### Changed

- **Define looks for room for a connector that does not fit.** It used to drop one
  whose place was on a bend or a stub of coast, and leave a gap. Now it slides it
  along the edge to the nearest place it fits, up to half the spacing, then tries
  it turned, then smaller. On the Canada map 250 connectors stand where 195 did.
- **Reload Provinces starts the record of your connector changes** where a project
  had none, so what you changed can be reviewed from then on.
- **Border pieces share plates by their real outline** in `everything.3mf`. They
  were laid in rows as if each filled the rectangle round it, which left most of
  the bed empty; now one lies in the open space of another, 5 mm apart.
- **`everything.3mf` has five Generic PLA filaments**, four for the map and one for
  the border bar, instead of the brands in the Bambu Studio project it takes its
  printer from. Your colours are kept.

### Added

- **Fill gaps**, in the Simplify box on the Borders tab. Where a border met a
  broken coast, every inlet became a hole or a notch in the border bar: the north
  end of the Nunavut piece was strands too thin to print. Water in the bar or along
  its edge narrower than 1.6 mm is now filled when the borders are defined. No land
  is taken from a province, and 0 turns it off.
- **Auto Split**, on the Borders tab, adds the fewest splits it can find that make
  every border piece fit the bed. It keeps clear of connectors and junctions,
  never leaves a piece without a connector, and is one step to undo. Where one
  more split would let the pieces pack onto a plate fewer, it adds that too. Placing a
  split by hand no longer takes a second or more on a map with bridges.
- **Back and Next through the phases of a project**: Inputs, Clean Up, Borders,
  STLs. You can go on only when nothing is wrong with the phase you are in, and the
  bar says what to put right. **Build STLs** and the STL tab wait for the same.
- **Maps of Norway.** **Projection**, in the Print box of the project page, sets
  the map projection a project is worked and printed in: Canada (EPSG:3347, as
  before) or Norway (EPSG:25833). It is kept with the project. Another projection
  in metres can be written as `crs` in `project.json`.
- **One 3MF for the whole map.** Tick **Also one 3MF** under **Process All** and it
  also writes `everything.3mf`, a Bambu Studio project with each province on its
  own plate. The provinces are coloured so that no two neighbours match, in at
  most four colours, and the border bar has a filament to itself. A province too
  big for the bed, such as Nunavut, is parted between its islands onto as few
  plates as they take.
- **Whether the STLs still hold.** The project page, the STL tab and the list of
  projects say if a project has STLs, and if they are up to date, out of date or
  incomplete, with what has changed since. **Process All** now notes beside the
  pieces what they were built from (`build.json`).
- **Open Output Folder**, under **Process All** on the STL tab, shows the folder
  the pieces are in. It works as soon as a project with STLs already built is
  opened.
- **An icon**, on TerrainPrint's windows and its taskbar button: a mountain in two
  pieces joined by a dovetail. The drawings are in `assets/`.
- **Printer settings on the Import tab.** **Bed width**, **Margin** and
  **Nozzle** could only be changed by editing a settings file. Changing one
  checks the border pieces and connectors against it straight away, without
  defining the borders again.
- **A picture behind the map.** **Import …** under **Background**, on the
  Borders tab, lays a PNG, JPEG, WebP, BMP or TIFF under the map and draws the
  land see-through over it. A world file beside the picture places it exactly;
  any other is fitted round the provinces and can be moved and sized. A project
  remembers its picture. Nothing is built from it.

## 0.2.0 — 2026-12-27

### Changed

- **Python 3.15**, up from 3.10, which reached end of life in October 2026.
  Every dependency is re-pinned to a release with 3.15 wheels: among them
  numpy 2.5, pandas 3.1, shapely 2.2, geopandas 1.2, rasterio 1.5, trimesh 5.2
  and PySide6 6.12.
- geopandas reads and writes files through **pyogrio** instead of fiona, which
  has no 3.15 wheels.
- manifold3d 4.0. It fills cross-sections by winding only, so the connector
  extrusion now orients each polygon (exterior counter-clockwise, holes
  clockwise). Its simplify may move a vertex by up to the tolerance
  (0.01 mm) instead of keeping only original vertices.
- CI runs on Python 3.15, and a new lint job fails on unused imports and
  variables, undefined names and syntax errors (ruff, pyflakes rules only).
- The package is named `terrainprint` (was `3d-terrain`), and declares its
  licence as an SPDX expression, as setuptools requires from February 2027.
- Affine transforms compose and apply with `@`, as affine 3.0 asks, instead of
  the deprecated `*`.

### Added

- **One window for the whole job** (`UI_terrainprint.py`). It opens on a list of
  your projects, each with its own folder for its inputs, cleaned provinces,
  borders and STLs. It holds both editors, shows what cleaning a province
  changed, sets the print scale, and names the provinces that changed since the
  borders were made. The two editors still run on their own.
- **Print groups.** Provinces can be printed together as one multi-colour
  Bambu Studio 3MF, with the border bar between them fused in rather than held
  by connectors.
- **Bridges.** Draw a strip of border bar across water, so that an island is
  printed held to the rest.
- **Reload Provinces keeps the work done by hand.** The borders are defined
  again on the changed provinces, and connectors, splits, removed pieces,
  bridges and print groups go back where they still fit. A connector you placed
  that no longer fits is kept, in red, to fix or delete. `connectors.geojson`
  now records which connectors were placed by hand (`by_hand`).
- **A review of the connectors you change.** Saved borders keep where Define put
  each connector (`connector_defaults.geojson`), and
  `python -m lib.LIB_connector_overrides` says how many were kept, moved,
  removed or added, and what those places have in common.
- **A log file for each window**, in `logs/`: warnings, and the full traceback
  of the errors the windows report or that nothing caught.
- Where the elevation model comes from (NRCan's MRDEM), with the QGIS steps
  and `gdalwarp` commands that make `Canada120m.tif`.
- [Printing and Assembly](docs/PRINTING.md): what the pieces have been printed
  with, which way up, sizes and fit, how they go together, and what no print
  has recorded yet.
- [Stress points](docs/USING_STRESS_POINTS.md): how necks are found, how to
  read a severity, the library API and its settings, and how far to trust it.
- A [documentation index](docs/README.md), this changelog and
  [CONTRIBUTING.md](CONTRIBUTING.md).
- **Linux.** The suite passes on Ubuntu 26.04 (WSL) and Debian, CI runs it on
  Ubuntu as well as Windows, and `docker/Dockerfile.test` runs it in a
  container. The Usage Guide has the Linux setup. The editors themselves have
  only been run on Windows; macOS has never been tried.
- Stress necks say when they face a lake: `Neck.lake_sides` (0, 1 or 2), in
  the neck's summary and the island editor's status line, because widening such
  a neck means filling or shrinking the lake.
- Screenshots of the island editor and of the terrain editor's Import and
  Borders tabs, in the README and the Usage Guide.

### Fixed

- **Provinces cleaned separately get their whole border bar.** Their shared
  edges could differ by a few micrometres, and Define then saw no shared border
  and left the corridor out: most of the NWT's borders with Alberta and
  Saskatchewan, for instance. Edges within a metre on the ground now count as
  one.
- **Process All could leave old pieces among new ones.** After a province
  failed, or a run was stopped, the last run's STLs stayed in the folder and
  need not fit the new ones. They now move into `previous_run/`, and each is
  deleted once its replacement is written.
- **The island editor could lose unsaved edits.** Opened on its own, it now
  asks before it closes or imports another file.
- **Stress results depended on the tile size.** The pre-filter's "upper bound"
  on a side's mass was not one, and dropped real necks (a 2 mm bar between two
  36 mm² squares, whenever it fell in one tile); the candidates were also
  ranked on it. The bound is now the whole land mass less the other side, and
  candidates are ranked on standing mass. British Columbia and Newfoundland
  report the same neck count at every tile size from 16 cells to one tile.
- **The border bar's top stood off the terrain.** The height sampler blended
  four grid corners bilinearly, but the terrain mesh splits each cell into two
  triangles, so the bar could stand up to 2.5 mm off a solid's surface
  (one-cell 8 km rise, ×10, 1:8,000,000). It now interpolates on the mesh's own
  triangles. The bar still matches a province exactly only where both were
  sampled at the same resolution.
- Design records that still described the removed province viewer, the seam
  conditioner and split keep-out as unbuilt, and references to docs that do
  not exist.
- The amputate report test no longer depends on how GEOS bevels one wedge.
- Eleven unused imports, two imports shadowed by a later name, and an unused
  variable.

## 0.1.0 — 2026-11-01

The state of the project when it went public: the first pull request merged,
on the version `pyproject.toml` has carried since. Not tagged.

- **Island editor** (`UI_island_editor.py`): remove small islands, amputate
  land too thin to print, merge and bridge islands, draw and erase by hand,
  remove lakes, box selection, undo and redo. A side panel scores the edits
  against the original and marks thin land and the necks at risk of breaking.
  **Real Size** shows a province at its printed size, calibrated by
  `ScreenRuler.py`.
- **Terrain editor** (`UI_terrain_editor.py`) in three tabs:
  - **Import** the DEM, the provinces to print and the regions around them;
  - **Borders**: simplify every outline in one topology, carve the border
    corridor, place dovetail connectors (and edit them by hand), plan where the
    border bar is split;
  - **STL**: warp and crop the DEM to EPSG:3347, mesh a watertight solid, cut
    it to the coastline, pocket it for the connectors, and drape the border bar
    over the terrain. **Process All** builds every piece in one run.
- **Libraries** in `lib/` that take their settings as structures and never read
  the config themselves, with a harness for each in `harnesses/`.
- Settings in `project_config.json`, with per-computer changes in
  `project_config.local.json`.
- A pytest suite of about 2,000 tests, run by CI on Windows.
- Measured optimizations of the geometry and raster code, recorded in
  [Performance](docs/PERFORMANCE.md).
