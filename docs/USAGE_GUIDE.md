# Usage Guide

How to go from province boundaries and a national elevation model to a set of
STL files that print and fit together into a physical relief map.

The map is printed as separate pieces:

- **one terrain solid per province**, with its real elevation on top, cut to
  its coastline;
- **a border bar**, a narrow strip that runs along every border between the
  provinces. Dovetail connectors on the bar's underside drop into pockets cut
  into the bottom of the province pieces, which holds the map together.

Everything is sized at one map scale, **1:8,000,000** by default, so a
millimetre of print is 8 km of ground, and every setting in the tools is
given in printed millimetres.

---

## 1. Setup

You need Python 3.15: the pinned requirements are tested on that version only.
TerrainPrint is developed on Windows; the commands below are for PowerShell,
and `py -0` lists the Python versions you have installed. For Linux, see
[On Linux](#on-linux) below. macOS has never been tried.

```powershell
py -3.15 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Check that everything works by running the test suite. Run it with pytest;
`unittest` silently skips the Qt UI tests:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

### On Linux

The full test suite passes on Ubuntu 26.04 (under WSL) and on Debian (the
`python:3.15-slim` image), and CI runs it on Ubuntu as well as Windows. The
editors themselves have only been run on Windows so far.

Qt, OpenGL and Tk need some system libraries. On Ubuntu or Debian:

```bash
sudo apt-get install libegl1 libgl1 libxkbcommon0 libxkbcommon-x11-0 \
  libfontconfig1 libdbus-1-3 libxcb-cursor0 libtk8.6
python3.15 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pytest -q
```

If your distribution has no Python 3.15 package,
[uv](https://docs.astral.sh/uv/) can install one: `uv python install 3.15`.

Without a display (a server, a container, CI), set
`QT_QPA_PLATFORM=offscreen` for the Qt tests, and run the suite under
`xvfb-run -a`: `ScreenRuler`'s tests use Tk, which has no offscreen mode. Or
run the whole suite in Docker, with no setup at all:

```bash
docker build -f docker/Dockerfile.test -t terrainprint-test .
docker run --rm terrainprint-test
```

## 2. The data

| Folder | What is in it |
|---|---|
| `Data/JSon-Provinces-Orig/` | The province and state GeoJSONs as downloaded. Never edit these. |
| `Data/JSonProvinces-Cleaned/` | Provinces after the island editor: where you save to. |
| `Data/Canada120m-Orig/Canada120m.tif` | The national DEM, 120 m pixels, in EPSG:3979. |
| `Data/Canada120m-3347/Canada120m_3347.tif` | The same DEM already in the print CRS (EPSG:3347). |
| `Data/Border/` | Saved borders: the corridor, trimmed provinces, connectors, splits, bridges, print groups. |
| `Data/STL/` | Where the STLs are written. |

The US states in `JSon-Provinces-Orig` (`US_*.geojson`) are there as
**surrounding** regions: they shape the borders along the frontier but are
never printed.

### Getting the elevation model

The DEM is the only input not in the repository. `Canada120m.tif` is Natural
Resources Canada's **Medium Resolution Digital Elevation Model (MRDEM)**,
downsampled from 30 m to 120 m pixels.

| | |
|---|---|
| Dataset | [MRDEM, CanElevation Series](https://open.canada.ca/data/en/dataset/18752265-bda3-498c-a4ba-9dfe68cb98da) (open.canada.ca) |
| Layer | **DTM**, the bare-earth terrain model. Not the DSM, which includes trees and buildings. |
| File | `https://datacube-prod-data-public.s3.ca-central-1.amazonaws.com/store/elevation/mrdem/mrdem-30/mrdem-30-dtm.tif` |
| CRS | EPSG:3979 (Canada Atlas Lambert), heights in metres (CGVD2013) |
| Licence | [Open Government Licence – Canada](https://open.canada.ca/en/open-government-licence-canada) |

The 30 m file is a Cloud-Optimized GeoTIFF that NRCan intends to be streamed,
not downloaded. Both routes below read it over the network and write only the
120 m result. They need GDAL, which comes with QGIS. On Windows, run the GDAL
commands in the **OSGeo4W Shell** that QGIS installs.

**In QGIS.** Choose **Layer ▸ Add Layer ▸ Add Raster Layer**, set **Source
type** to **Protocol: HTTP(S), cloud, etc.**, and paste the file URL. Then choose
**Raster ▸ Projections ▸ Warp (Reproject)** and set:

- **Target CRS**: EPSG:3979, the same as the source;
- **Resampling method**: Average;
- **Output file resolution in target georeferenced units**: 120;
- **Nodata value for output bands**: -32767;
- **Reprojected**: save to `Data/Canada120m-Orig/Canada120m.tif`.

**With GDAL.** The same thing in one command:

```powershell
gdalwarp -tr 120 120 -tap -r average -dstnodata -32767 -ot Float32 `
  -co COMPRESS=DEFLATE -co TILED=YES -co BIGTIFF=YES `
  /vsicurl/https://datacube-prod-data-public.s3.ca-central-1.amazonaws.com/store/elevation/mrdem/mrdem-30/mrdem-30-dtm.tif `
  Data/Canada120m-Orig/Canada120m.tif
```

- `-tr 120 120` sets the 120 m pixel and `-tap` snaps the grid to multiples of it.
- `-r average` averages each 4 × 4 block of 30 m pixels. This is the same
  default the project uses when it resamples
  ([why](USING_RASTER_REPROJECT.md#resampling-why-the-default-is-average)).
- `-dstnodata -32767` is the nodata value the project's libraries expect.

The terrain editor warps each province into the print CRS (EPSG:3347) as it
crops it, so `Canada120m.tif` is all you need. If you also want the optional
pre-warped copy, add `-t_srs EPSG:3347`. The result is large: the whole country
at 120 m in EPSG:3347 is a 47,831 × 42,126 grid.

```powershell
gdalwarp -t_srs EPSG:3347 -tr 120 120 -tap -r average -dstnodata -32767 -ot Float32 `
  -co COMPRESS=DEFLATE -co TILED=YES -co BIGTIFF=YES `
  Data/Canada120m-Orig/Canada120m.tif Data/Canada120m-3347/Canada120m_3347.tif
```

## 3. The workflow at a glance

```
ScreenRuler.py           (once per monitor, optional)   measure the screen
       │
UI_island_editor.py      (once per province)            clean up the coastline
       │                                                 → Data/JSonProvinces-Cleaned
       ▼
UI_terrain_editor.py
   1 · Import            the DEM, the provinces to print, the regions around them
   2 · Borders           carve the border corridor, place the connectors, plan splits
   3 · STL               crop, mesh and pocket each province; build the bar
                         Process All … writes every piece  → Data/STL
       │
       ▼
your slicer
```

Start both editors from the project folder:

```powershell
.\.venv\Scripts\python.exe UI_island_editor.py
.\.venv\Scripts\python.exe UI_terrain_editor.py
```

To keep a whole map in one place, start `UI_terrainprint.py` instead of the two
editors. It opens on a list of your projects, showing how many provinces
each has, how many are cleaned, its GeoTIFF, whether its STLs are up to date and
when it last changed. Double-click
one to open it, press **New Project …** to make one in `Projects/`, or press
**Open Folder …** to use a folder anywhere else, which then stays on the list.
**Close Project** returns to the list.

The bar along the top of a project takes you through the work in four phases:
**1 · Inputs**, **2 · Clean Up**, **3 · Borders** and **4 · STLs**. **Next**
(Ctrl+PgDown) goes on and **Back** (Ctrl+PgUp) returns; a phase's own button
(Ctrl+1 to Ctrl+4) goes straight to it. You can always go back. You can go on only
when nothing is wrong, and the bar says what to put right; point at it for the
whole list. **Build STLs** and the **3 · STL** tab wait for the same.

| Phase | What stops you |
|---|---|
| Inputs | No provinces or no GeoTIFF, a file that is missing or will not read, a province the GeoTIFF does not cover |
| Clean Up | A cleaned file that will not read. A province not cleaned yet is pointed out, but does not stop you |
| Borders | No borders defined, a province or the print scale changed since they were, a connector in red, a border piece or print group too big for the bed |

In a project, choose the province files, the surrounding regions and the GeoTIFF.
Select a province and press **Clean Up** to work on it in the island editor. **Save & Return** saves and comes back, and **Discard & Return** comes back without
your unsaved edits. Either way the project shows the land removed and
added against the original. Cleaned files are saved in `cleaned/` inside the
project folder, and the input files are never changed. To start from provinces
you have already cleaned, copy them into `cleaned/` under the same file names.

**Projection** in the Print box sets the map projection the project is worked and
printed in: Canada (EPSG:3347) or Norway (EPSG:25833). Set it before anything
else. Another country's projection prints the map turned and off its scale. Each
project keeps its own, and cleaned provinces survive a change. Saved borders are
carried over, but define them again to get their widths exact. For another
country, close the project and add a line such as `"crs": "EPSG:3035"` to its
`project.json`; it has to be a projection in metres.

**Print scale** in the Print box sets the scale the project prints at. It is saved
with the project, each project keeps its own, and both editors use it. Changing it
in the island editor changes the project's as well. **Real Size** (Ctrl+R) zooms
the map so that 1 mm on screen is 1 mm on the print. If the screen has not been
measured, it opens the screen ruler first (see
[Measure your screen](#4-measure-your-screen-optional)). Saved borders keep
the scale they were made at. After a scale change the terrain page says so, and
you define the borders again to use the new scale.

**Build STLs** opens the whole project in the terrain editor, with its three tabs
as described below. It reads each province's cleaned file, or its source if it
has none, so there is nothing to import. **Process All** writes to `stl/` without
asking where, and **Back to Project** saves the borders, connectors and splits in
`borders/`, ready for next time. If a province changes after that, the borders stay
in use and the page names what changed. Press **Reload Provinces** when you want
the new shape. The borders are defined again on it, and your connectors, splits,
removed pieces, bridges and print groups are put back:

- A connector you placed, turned or resized follows its border if that moved a
  little (up to two corridor widths). If it no longer fits, it stays, in red:
  move, turn, resize or delete it before you build.
- A connector Define placed is replaced if it no longer fits. One you deleted
  stays deleted.
- A split, removed piece, bridge or group that no longer means anything is
  dropped, and the status line says how many were.

Borders saved before this was added do not record who placed each connector, so
all of theirs count as yours. Only **Reload Provinces** does this: changing a
border setting and pressing **Define Borders** still starts the connectors afresh.

**What you changed.** Saved borders also keep where Define put each connector, so
your changes can be used to improve the defaults. To see them for every project:

```powershell
.\.venv\Scripts\python.exe -m lib.LIB_connector_overrides
```

It lists the border settings you changed, how many connectors you kept,
adjusted, removed and added, and how those places differ: how near a junction,
the bar's open end or the next connector, and how much the edge bends. It changes
nothing and sends nothing anywhere. Name project folders after the command to
review only those. Borders saved before this was added have no record to compare
with: **Reload Provinces** starts one, working out as well as it can where
Define's connectors were.

The two editors work the same way:

- Every button has a keyboard shortcut, named at the end of its tooltip. A key
  works only when its button is enabled.
- On the map, left-drag pans, the wheel zooms, and the arrow keys pan (with
  Shift for a long step, Ctrl for a small one). **Home** resets the view, and
  **Alt+Left** / **Alt+Right** step back and forward through views. Neither is
  Undo.
- Every setting you change is saved as you change it, so the next launch starts
  where you left off. See [Settings](#7-settings).

---

## 4. Measure your screen (optional)

The island editor's **Real Size** button shows the province at the exact size
it will print, held up to the glass. To do that it needs to know your monitor's
real pixel density, which monitors usually report wrongly.

```powershell
.\.venv\Scripts\python.exe ScreenRuler.py
```

Hold a credit card or a ruler against the on-screen bar and nudge it until they
match (**Left/Right** or **+/-**), then press **Enter**. **r** resets to the
operating system's guess, **c** recalibrates from the ruler view, and **q** or
**Esc** quits.

Calibrations are kept per monitor. Changing a monitor's resolution needs a new
one.

You don't have to start it yourself. Pressing **Real Size** on a monitor that
has not been measured opens the ruler. Measure the screen with the ruler on the
same monitor as the editor, close it, and the map zooms to real size.

---

## 5. Clean up each province: the island editor

Raw province files are full of things a printer cannot make: islets smaller
than the nozzle, spits narrower than a line of plastic, necks of land that will
snap when the piece is handled. The island editor is where you fix those, one
province at a time.

![The island editor with Nova Scotia open. Thin land is marked red along the coast, and the one neck at risk, at the Strait of Canso, is ringed.](images/island_editor.png)

*Nova Scotia as imported, with **Printability** and **Stress** shown: red marks
land under 1 mm wide, and the ring marks the one neck at risk of breaking.*

### Open and save

- **Import GeoJSON …** (Ctrl+O) opens one province from
  `Data/JSon-Provinces-Orig`. Each separate piece of land becomes an *island*
  you can select.
- **Save GeoJSON …** (Ctrl+S) writes it to `Data/JSonProvinces-Cleaned`, in the
  same coordinate system and with the same attributes the file came in with.

### Select

- **Click** an island to select it, or click it again to deselect it.
- **Shift+drag** a box to add every island it touches; **Ctrl+drag** removes
  them from the selection.
- **All** (Ctrl+A), **None** (Ctrl+Shift+A) and **Invert** (Ctrl+I) work on the
  whole selection.

### Edit

Every edit is one step that **Undo** (Ctrl+Z) and **Redo** (Ctrl+Shift+Z) can
take back.

| Edit | Key | What it does |
|---|---|---|
| **Merge** | M | Joins the selected islands with necks of land, up to the *Buffer* distance. |
| **From Gap** | G | Sets *Buffer* to the smallest value that joins the two closest selected islands. |
| **Bridge** | B | Joins the selected islands with straight bridges of a fixed printed width: the cheapest set that connects them all. Use this when the width of the join matters. |
| **Draw Bridge** | D | Paint land by hand with the brush, for gaps nothing else closes. Esc cancels. |
| **Erase** | E | The same brush in reverse: rub land out. |
| **Remove** | Delete | Drops the selected islands. |
| **Remove Small** | S | Drops every island below *Min area*. |
| **Amputate** | A | Drops every piece of land narrower than *Min width*: islets, spits and thin necks alike. Usually the best single fix for a ragged coast. |
| **Remove Lakes** | L | Fills every lake in the province. |

*Buffer*, *Brush*, *Min area* and *Min width* are all **printed millimetres**.
Change **Print scale** (under the map) and the numbers stay the same, but what
they mean on the ground changes with it.

### Read the side panel

Down the right of the map are three checks of the province as it stands now:

- **Scores**: what your edits have cost compared with the file as imported.
  This covers how much coastline and land are left, and, after **Recalculate**
  (F5), how much of the print still matches the original.
  **Original** (O) lays the imported shape over the edited one in purple, so
  you can see what moved.
- **Printability**: marks in red every piece of land narrower than *Min width*,
  which is exactly what **Amputate** would remove. **Show** is F6, and **Worst
  patch** (W) zooms to the biggest one.
- **Stress**: marks every neck that is *holding land up*, coloured by how close
  it is to breaking. **1.0** means the neck is exactly as wide as its load needs.
  Below that it is sound; above it, it is at risk. **Show** is F7, and **Worst
  neck** (Shift+W) zooms to the most likely break. It updates by itself after
  every edit, so you can widen a neck with **Bridge** or the brush and watch
  the colour come down. [Stress points](USING_STRESS_POINTS.md) explains how
  necks are found and how far to trust a severity.

**Real Size** zooms the map to its printed size on your screen (see section 4).

### A good order

1. **Remove Small** to clear the islets.
2. **Amputate** at the printer's minimum width.
3. Join the islands that should print as one piece: **From Gap** then
   **Merge**, or **Bridge** where the width of the join matters.
4. Check **Stress** and widen any neck that is at risk.
5. Save to `Data/JSonProvinces-Cleaned`.

---

## 6. Build the pieces: the terrain editor

The terrain editor has three tabs, worked left to right. The map always shows
the latest result of the tab you're on.

### Tab 1 · Import

![The Import tab with New Brunswick, Nova Scotia and Prince Edward Island added to print, and Québec and Maine as surrounding regions.](images/terrain_editor_import.png)

*Three Maritime provinces to print (red), with Québec and Maine around them
(grey). No DEM is loaded yet: the Borders tab works without one.*

- **Import GeoTIFF …** (Ctrl+O) opens the DEM. Only a small overview is read, so
  even the 7 GB national file opens in under a second. Use
  `Data/Canada120m-3347/Canada120m_3347.tif` if you have it: it is already in
  the print CRS, so no warp is needed.
- **Add Provinces …** (Ctrl+P) adds the provinces to **print**, normally the
  cleaned files from section 5.
- **Add Surrounding …** (Ctrl+Shift+P) adds regions that shape the borders but
  are never printed, such as the US states along the frontier.
- **Remove** (Shift+Del) takes a region out of the list.
- **Printer** is what you print on. **Bed width** and **Margin** (kept clear
  along each edge) decide which pieces of the border bar are too big and drawn
  red. The bed is taken as square, so enter the shorter side of one that is
  not. **Nozzle** sets the thinnest connector neck allowed. They are kept for
  every project on this computer, and changing one leaves your borders as they
  are.

### Tab 2 · Borders

This tab carves the **corridor** between the provinces (the space the border bar
fills) and places the **connectors** that lock the bar to them.

![The Borders tab after Define: a dark 2 mm corridor runs along New Brunswick's borders, with four green connectors reaching into the province.](images/terrain_editor_borders.png)

*The same provinces after **Define**: the 2 mm corridor (dark grey) and four
connectors (green). The report under the controls says what Define changed and
dropped.*

1. **Set the borders up.** These are the tolerances for coastlines and for
   shared borders, the seam clean-up, the corridor **Width**, **Enclaves** (bits
   of province cut off by the corridor that are smaller than this go into the
   bar instead of printing loose), **Bridge** (how wide a gap between a
   province and a surrounding region the corridor will close), and **Fill gaps**
   (inlets in the bar narrower than this are filled, so a bar that meets a
   broken coast prints solid; 0 leaves them open).
2. **Define** (D) simplifies every outline together, carves the corridor and
   places the connectors. One that does not fit its place is slid along the
   edge to the nearest place it does, up to half the **Spacing** either way;
   if there is none, it is turned (up to 45°), and then made smaller (down to
   0.6). One there is still no room for is dropped. The report underneath says
   what it changed and what it dropped.
3. **Shape the connectors.** **Place** turns connectors on or off. **Spacing**,
   **Height**, **Depth**, **Width** and **Ratio** set their size, and
   **Clearance** and **Height clear.** set how loosely they fit their pockets.
   Changing these on defined borders reshapes the connectors where they stand,
   so hand edits are kept.
4. **Edit by hand.** With **Edit Connectors** (E) on:
   - click a connector to select it, drag it to move it along the corridor, and
     click beside the corridor to add one;
   - **Delete** (Del) removes the selected one, and **Reset** (R) squares it to
     the corridor at the size the Shape group sets;
   - **]** / **[** turn it by 5°, **}** / **{** by 1°, and **+** / **-** change
     its depth.

   A connector that breaks a rule (it reaches two provinces, runs out of its
   province, or crowds another) turns **red**. It stays until you fix it, and
   nothing is built while one is red.
5. **Plan the splits.** The bar is usually longer than the print bed. **Auto
   Split** (Shift+X) adds the fewest splits it can find that make every piece fit,
   clear of the connectors and junctions, and never leaves a piece without a
   connector. It keeps the splits you already have, and one Undo takes its own
   away. To place them yourself, or change what it did, turn on **Edit Splits** (X)
   and click across the corridor to cut it there; select a split and press
   **Remove** (Backspace) to take it away. A piece that will not fit the bed at any
   angle is drawn red. **Pieces** lets you click a piece of bar to leave it out of
   the build.
6. **Group small provinces (optional).** Some provinces are too small to
   print well on their own, and the bar pieces between them are smaller still.
   Nova Scotia, New Brunswick and PEI are an example. Under **Print groups**,
   **Group …** (G) asks for a name and the provinces to print together. Process
   All then writes them as one multi-colour model, with each province on its
   own filament:
   - Every piece of bar that runs only along the group's provinces, or along
     regions that aren't printed (like Maine), is **fused** in with them. It
     has no connectors, the provinces get no pockets for it, and it prints on
     one more filament of its own. The map draws the group's provinces pale
     teal and the fused pieces dark teal.
   - Where the group meets a province outside it (New Brunswick and Québec),
     the bar stays a loose piece with dovetails, as usual. So **split the bar
     where the group's border meets that province's**. A loose piece that
     still holds a seam between two of the group's provinces is edged
     **orange** until you do.

   **Ungroup** (U) dissolves the group shown. **Bambu Settings …**
   (Ctrl+Shift+E) picks a project you have saved in Bambu Studio: see
   [Process All](#process-all).
   To work from a sketch or a plan, use **Import …** (I) under
   **Background**: the picture goes behind this map, with the land see-through
   over it. A world file beside it (`plan.pgw` for `plan.png`, in metres of
   the project's projection) places it exactly. Any other picture is fitted round the provinces;
   line it up with **Size**, **Right** and **Up**. **Show** (H) hides it, and
   the project remembers it. It is never built.
7. **Bridge islands (optional).** An island has no border with anything, so
   nothing holds it to the rest of the print. Under **Bridges**, turn on
   **Draw Bridge** (W). Click a point on the island, click across the water
   (add more points to go round a headland), and click on the other coast.
   Then double-click that last point (clicking it once more is enough), or
   press Enter. Esc lets a half-drawn bridge go.
   - The bridge is the corridor's width and stops at both coasts. It becomes
     a piece of the bar like any other: you can split it, and the map draws
     it slate.
   - In a print group it is **fused**, like the seams. PEI is held to New
     Brunswick across the Confederation Bridge's strait (about 13 km) and to
     Nova Scotia across the Wood Islands ferry route (about 22 km).
   - Outside a group nothing holds it: its ends are too narrow for a
     connector's pocket. It is drawn pale and not built, so put the
     provinces it joins in a print group.
   - A bridge must start and end on printed provinces, or on the corridor,
     and cross one stretch of water. If it crosses land on the way, draw one
     bridge for each stretch.

   Click a bridge to select it; **Remove** (Shift+W) takes it away. Defining
   the borders again keeps the bridges, as long as each still reaches land.
   Over the sea the bridge's top sits at the base height.
8. **Save …** (Ctrl+B) writes the borders, connectors, splits, bridges and
   print groups to a folder such as `Data/Border`. **Load …** (Ctrl+L) reads them back so you
   can carry on later. Import the same provinces first.

Every edit on this tab can be undone (**Undo** Ctrl+Z, **Redo** Ctrl+Shift+Z).

### Tab 3 · STL

Pick a province under **Province**, then:

1. **Warp and crop.** Keep **CRS** at the project's projection: terrain cropped
   in any other CRS will not line up with the borders, and pocketing is refused.
   With **Auto** ticked, **Res** is set to the finest resolution whose STL stays
   under the triangle limit. **Resample** `max` keeps mountain tops when the DEM
   is coarsened. The status line shows the size of the crop before you run it.
2. **Reproject + Crop** (C) produces the province's DEM. **Save GeoTIFF …**
   (Ctrl+Shift+S) keeps it if you want it.
3. **Set the solid up.** **Exag** is the vertical exaggeration (×10 by default),
   **Base** is the flat plate under the terrain, and **Floor** is the elevation
   that sits on the base. **Cut coastline** trims the solid to the province's
   outline, and **Pockets** cuts the connector pockets into its underside.
4. **Build STL** (S), then **Save STL …** (Ctrl+S).
5. **Build Border STL** (B) builds the bar in its planned pieces, draped over
   the DEM so it is as tall as the terrain either side. **Save Border Pieces …**
   (Ctrl+Shift+B) writes them.
6. The 3D view's **Show** menu switches between **Terrain**, **Border bar** and
   **Assembly** (the pieces together, to check they meet).

### Process All

**Process All …** (Ctrl+E), in the **Everything** group, does all of tab 3 for
every province and the border bar in one run, into one folder. It asks before
replacing files, and a province that fails is reported while the rest carry
on.

The last run's pieces are moved into `previous_run/` inside that folder, and each
is deleted once its replacement is written. If a piece fails, or you stop the
run, its old version stays in `previous_run/`. It may not fit the new pieces, so
don't print the two together.

**Open Output Folder** (Ctrl+Shift+O), under it, shows that folder in your file
browser. It is available whenever there are pieces there, including ones built
before you opened the project.

### One 3MF for the whole map

Tick **Also one 3MF** under **Process All** and the run also writes
`everything.3mf`, a Bambu Studio project of the whole map:

- each province is on its own plate, turned to fit if it has to be;
- a province too big for the bed goes on several plates, parted between its
  islands. The islands on a plate keep their places relative to each other. Land
  is never cut, so a single island bigger than the bed still sticks out, and the
  run says so. The province's STL stays in one piece;
- a print group is one model, so its provinces share a plate;
- the loose border pieces are packed onto the last plates, each lying in the
  open space of the others.

The provinces are coloured as a map is: no two that share a border match. Four
colours are enough for any map. The file has five filaments, all Bambu Studio's
**Generic PLA**: up to four for the provinces, and the darkest for the border
bar. The printer and the print settings come from the project you picked with
**Bambu Settings …** on the Borders tab, which this needs, and so do the colours,
as far as it has them. If two of the filaments used are the same colour, distinct
colours are set on them. Generic PLA is read from the Bambu Studio on your
computer; if it has none for that printer, the project's own filaments are used
and the status line says so.

If anything fails to build, the file is not written, so it is never missing a
piece.

### Are the STLs still good?

Process All notes beside the pieces what they were built from. The **STLs** box on
the project page and on tab 3 compares that with the project as it is now:

| It says | Meaning |
|---|---|
| ○ Not built | There are no STLs. |
| ● Up to date | Process All would build the same pieces again. |
| ⚠ Out of date | Something they were built from has changed. It says what. |
| ⚠ Incomplete | A piece failed, is missing, or the run was stopped. |
| ? Not known | They were built before TerrainPrint kept this note. Process All again to start it. |

Point at it for the whole list of changes. Settings that do not alter a piece, such
as the bed, the nozzle or the filaments, never make it out of date. Exag, Base and
Floor start from the settings files each time a project is opened, so STLs built with
other values read as out of date then.

### What Process All writes


- `<province>.stl` with `<province>.frame.json` beside it, for each province;
- `border_<province>_01.stl`, `_02` … for the bar's pieces, each named after the
  province it runs along most;
- `group_<name>.3mf` for each print group: its provinces and the bar pieces
  fused into them, as one object with a part per province plus one for the
  bar. A province in a group gets no `<province>.stl` of its own, so nothing is
  printed twice.

Bambu Studio keeps a filament per part only in a file that carries a full set
of its own settings. So a group's 3MF copies them from a project you saved in
Bambu Studio, which you pick with **Bambu Settings …** on the Borders tab. The
project needs as many filaments as your biggest group has provinces, plus one
for the bar. The group's colours are set on those filaments, and you can change
them in Bambu Studio. Without a project the group still loads, with every part
on the first filament.

Each province is meshed from its pixel centres, so along a straight edge it
stops half a pixel short of the bar. A fused piece therefore reaches a little
way under the provinces beside it (half the coarsest crop pixel, plus 0.05 mm,
and at least 0.1 mm), so the seam cannot open.

The `.frame.json` sidecar records the settings the piece was built with. A piece
built under different map-wide settings (scale, exaggeration, base, floor,
spacing) will not meet its neighbours, so rebuild every piece after changing
one of those.

To print the pieces and put the map together, see
[Printing and Assembly](PRINTING.md).

---

## 7. Settings

Settings live in two files, and the second wins:

- `project_config.json`: the project's settings, tracked in git.
- `project_config.local.json`: what you have changed on this computer. It is not
  tracked, and the windows write to it as you turn their controls.

Most settings are on screen. A few are only in the files: edit
`project_config.local.json` to change them, then restart the editor.

| Setting | Default | What it is |
|---|---|---|
| `print.scale` | 8000000 | The map scale, 1 : this. |
| `print.border_thickness_mm` | 2.0 | The border bar's minimum height. |
| `print.dovetail_mm` | 1.0 | The connector layer's height, and the pocket depth. |
| `print.border_res_m` | 1000 | The DEM resolution the bar's top is draped at. |
| `print.bambu_project` | (none) | The Bambu Studio project print groups copy their printer and filaments from (**Bambu Settings …**). |
| `print.single_3mf` | false | Whether Process All also writes the whole map as one 3MF (**Also one 3MF**). |
| `terrain.max_triangles` | 3000000 | The most triangles a province STL may have. |

For example, a border bar at least 3 mm tall:

```json
{ "print": { "border_thickness_mm": 3.0 } }
```

---

## 8. Troubleshooting

**Something failed and the message is too short to help**: each window keeps a
log in the `logs/` folder (`terrainprint.log`, `island_editor.log`,
`terrain_editor.log`), with the full error. It can name folders on your
computer, so read it before posting it anywhere.

**"Pockets need the terrain built in EPSG:3347"** (or your project's projection):
set **CRS** on the STL tab back to the one it names and run **Reproject + Crop** again.

**"The pockets … cut through the Base"**: the pocket depth (connector
**Height** plus **Height clear.**) must be less than **Base**. Raise **Base** or
make the connectors shallower.

**A connector is red**: select it; the status line says which rule it breaks.
Move, turn or shrink it until it turns back, or delete it.

**A piece of bar is red**: it will not fit the bed at any angle. Press
**Auto Split** on the Borders tab, or add a split across it yourself.

**A bridge is dashed red**: it no longer reaches from one province to
another. That can happen when a saved folder is loaded with different
provinces. Remove it and draw it again.

**A bridge is drawn pale**: nothing holds it. Put the provinces it joins in
a print group.

**A piece of bar is edged orange**: it holds a seam between two provinces of a
print group but also runs along a province outside the group, so the seam
prints loose. Split it where the group meets the outside province.

**A group's 3MF loads all on one filament**: pick a project saved in Bambu
Studio with **Bambu Settings …**, and run Process All again.

**Saved borders will not load**: import the same provinces on the Import tab
first; the borders are matched to them by name.

**A province opens as "Nothing to show"**: the file holds no polygons, or its
coordinates are not longitude/latitude. A GeoJSON with no CRS is always read
as WGS 84.

**`ModuleNotFoundError`**: run `pip install -r requirements.txt` in the venv.

---

## 9. Other tools

- **`harnesses/`**: one small window per library, for checking that library
  on real geometry by itself. They are developer tools, described in
  [BUILDING_UI_HARNESSES.md](BUILDING_UI_HARNESSES.md).
- **Command lines**: some libraries run on their own, for example
  `python -m lib.LIB_geotiff_clip` ([USING_GEOTIFF_CLIP.md](USING_GEOTIFF_CLIP.md)),
  `python -m lib.LIB_raster_reproject` ([USING_RASTER_REPROJECT.md](USING_RASTER_REPROJECT.md))
  and `python -m lib.LIB_terrain_stl` ([USING_TERRAIN_STL.md](USING_TERRAIN_STL.md)).
- **QGIS route**: [USING_DEMTO3D.md](USING_DEMTO3D.md) describes building
  terrain with the DEMto3D plugin instead, and trimming it with
  `LIB_terrain_trim`.
