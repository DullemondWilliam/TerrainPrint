"""
UI_terrain_editor.py

A standalone visual harness for the whole terrain pipeline, in three stages:

1 · Import   the DEM, the provinces to print (*targets*), and the regions
             around them (*surrounding* -- context that shapes the borders but
             is never printed).
2 · Borders  ``LIB_border_simplification`` -> ``LIB_border_regions`` ->
             ``LIB_border_connectors.generate_lobes``: simplify every outline in
             one topology (seams cleaned for printing), carve the corridor, place
             the dovetails.
3 · STL      ``LIB_raster_reproject`` -> ``LIB_geotiff_clip`` ->
             ``LIB_terrain_stl`` per province, cut to the province *after* the
             corridor was carved out of it and pocketed for the dovetails; and
             the border bar, in the pieces the splits planned on tab 2.

Stage 3 is the original single-province harness, and still runs on its own:
with no borders defined it cuts to the province as imported.  The workflow
below is that stage; the Borders stage is described under "Borders" further
down.

Workflow (stage 3)
------------------
1. **Import GeoTIFF …**   — open the DEM.  Only its metadata and a small
                            decimated overview are read, never the whole file,
                            so pointing this at the 7.3 GB ``Canada120m.tif``
                            takes well under a second.
2. **Add Provinces …**    — load the province GeoJSON(s), on tab 1, and pick
                            one under **Province**.  It is drawn over the DEM
                            in red, so you can see what is about to be cut
                            before cutting.
3. **Target CRS**         — the projection the output is built in.  Leave it at
                            EPSG:3347 (the print CRS) unless you know why not;
                            see "Why the projection matters" below.
4. **Resolution / Buffer / Resample / All-touched / Crop** — the sampling and
                            cut parameters.  The status line live-costs each
                            change ("453 x 328 px, 0.6 MB") *before* you commit.
                            **Res** above the DEM's native pitch reduces terrain
                            resolution, and **Resample** decides what survives
                            it: coarsening Labrador 120 m -> 3200 m keeps
                            1578 m of Mount Caubvick with ``max`` and 1175 m
                            with ``bilinear``, against a true 1652 m.  Both
                            apply whether or not the CRS changes.
                            **Auto**, ticked by default, sets **Res** to the
                            finest the province can be built at: the finest
                            whose STL fits ``terrain.max_triangles``, never
                            finer than the DEM -- 3 million by default,
                            set under **Max triangles**.  That limit, not the GDAL
                            **Cache** (6 GB by default, which only makes the
                            run faster), is what bounds the resolution.
5. **Reproject + Crop**   — run the raster stage off the UI thread.
6. **Exag / Base / Floor / Cut** — the solid's parameters.  Defaults come from
                            ``project_config.json``'s ``terrain`` section, so
                            every piece of a map is built the same way.
7. **Build STL**          — mesh the cropped DEM into a watertight solid.
8. **Save GeoTIFF … / Save STL …** — keep either stage's output.  Every
                            save starts in ``paths.stl`` (Data/STL).
9. **Process All …**      — every province and the border bar in one run,
                            into one folder: ``<province>.stl`` with its
                            frame, pocketed, each at its own Auto resolution
                            (or at Res), and ``border_<province>_01.stl``
                            onward, draped over the DEM (``LIB_print_all``).  Asks before
                            writing over files; a province that fails is
                            reported and the rest go on.  Each print group
                            is written as ``group_<name>.3mf`` instead of
                            its members' STLs; **Bambu Settings …**, under
                            Print groups, picks the Bambu Studio project
                            its printer and filaments are borrowed from.
                            **Open Output Folder** shows the files, from this
                            run or an earlier one.

The whole run is here: national DEM in, printable province solid out, without
leaving the window or touching QGIS.

Keyboard
--------
The window follows ``docs/UI_GUIDE.md``: every button carries a key, named at
the foot of its tooltip, and a key is live exactly when its button is.
Ctrl+O imports the DEM, Ctrl+P / Ctrl+Shift+P add provinces / surrounding,
Shift+Del removes a region; D defines the borders, E edits connectors, R
resets and Del deletes the selected one; C reproject-and-crops, S builds the
STL and B the border bar; Ctrl+S, Ctrl+Shift+S, Ctrl+B and Ctrl+Shift+B save
the STL, the GeoTIFF, the borders and the border pieces, Ctrl+L loads
saved borders back, Ctrl+E processes everything and Ctrl+Shift+O opens the
folder it wrote to; G groups provinces
for printing, U ungroups them, and Ctrl+Shift+E picks the Bambu Studio
project a group borrows its settings from.  Home, Alt+Left /
Alt+Right, P and Z work the map's view, and the arrow keys pan it (Shift for
a long stride, Ctrl for a nudge).  Left-drag pans the map too, and the wheel
zooms it.

There is one map, and it shows the latest state of the stage on screen: the
regions as imported until the borders are defined and the borders after; the
DEM until the crop has run and the crop after.  The view is kept while the
CRS stays the same.

Run with:  python UI_terrain_editor.py

See ``docs/USAGE_GUIDE.md`` for the workflow it is part of.

Why the projection matters
--------------------------
``Canada120m.tif`` is EPSG:3979; every border corridor and dovetail in this
project is built in EPSG:3347.  The same province is 175.7 x 137.0 print-mm in
one and 181.1 x 131.1 in the other — a 5.4 x 5.9 mm disagreement against a 1.6 mm
dovetail neck.  Terrain cropped in the DEM's own CRS cannot key into a border
built in the print CRS, which is the failure this harness exists to make visible:
switch **Target CRS** between the two and watch the result change shape.

Order of operations
-------------------
Warp first, cut second.  The coastline cut then happens in the frame that gets
printed, at the resolution that gets printed, so it is exact there rather than
being a source-CRS cut dragged through a warp afterwards.  When a warp runs, the
warp is given the boundary's bounds, so it *is* the bbox crop and the clip only
has to apply the polygon mask.

Two stages, two results
-----------------------
The raster stage (reproject + crop) and the mesh stage (build) are separate
buttons on purpose: the intermediate raster is worth inspecting before spending
seconds meshing it, and changing an exaggeration should not re-warp 7 GB.  So a
raster-parameter change invalidates **both** results, while a mesh-parameter
change invalidates only the solid.

Three things differ from the 2-D geometry harnesses, all forced by the input
being a **very large raster**:

*Nothing is ever read whole.*  The map shows a decimated overview (GDAL
seeks past the scanlines it does not need, so a full-Canada overview costs
~0.4 s); the warp streams through a ``WarpedVRT`` and the clip in row bands.

*The run writes the file, and Save copies it.*  The libs are what write
GeoTIFFs, so the harness runs straight to a temporary file and Save copies it.
What you inspect is byte-for-byte what you save.

*The map may be showing you less than you saved.*  A native-resolution
province is a 400 MB array; matplotlib is handed a strided-down copy above
``MAX_DISPLAY_PX``.  The map's title says so whenever it happens, because a
harness that quietly showed a coarser image than it wrote would be lying about
the thing it exists to check.

Borders
-------
*One topology, every region.*  Targets and surrounding go through
``topo_simplify_two_tolerances`` together, so a seam -- target/target or
target/surrounding -- is one arc both sides reference, and cannot open a gap.
Tolerances are **print-mm** (converted through ``print.scale``), because the
question is what survives the nozzle.  Shared arcs then get
``LIB_shared_border``'s seam clean-up (``seam.min_segment_mm`` /
``seam.min_angle_deg``), and the report measures what is left against the
printer limits (``seam.nozzle_mm`` / ``seam.spike_angle_deg``).

*The printer is on the Import tab.*  **Printer** there holds the bed's width,
the margin kept clear of its edges and the nozzle (``print.bed_mm``,
``print.bed_margin_mm``, ``seam.nozzle_mm``).  Turned on a defined map they
re-check its pieces and connectors at once, without defining it again; they
are this desk's, so neither Undo nor a loaded borders folder changes them.

*The settings are kept.*  Every control on the Borders tab -- the tolerances,
the seam clean-up, the corridor width, enclave limit and gap bridge, the
Connectors
group's Place tick,
and the connectors' spacing and shape -- opens on what the config files say and is
written back to ``project_config.local.json`` as it is turned
(``SAVED_BORDER_SETTINGS`` lists the keys), so the next launch starts where
this one left off.

*Simplify, then carve, then cut the terrain.*  ``LIB_border_regions`` wants
simplified input, and the terrain must be cut by the province *after* the
corridor came out of it -- otherwise the solid and the border bar overlap by
half the corridor.  So once borders are defined, stage 3 cuts to the trimmed
province and **Buffer** is locked at 0: growing the cut outward is growing it
into the corridor.

*Neighbours that never quite meet.*  A province and a surrounding region
from different datasets share no line -- Quebec and the US states overlap in
places and leave slivers a kilometre wide in others, and rivers between --
and a corridor carved only out of surrounding land stopped at the
surrounding's edge, short of the province: connectors had nothing to key
into.  Gaps up to **Bridge** times the corridor width (``borders.
bridge_gap_ratio``, half by default) are now bridged, so the bar starts at
the province's edge; wider ones -- open sea -- are not.  On Quebec / US the
bar now runs against 89% of the frontier, from 16%.

*No crumbs.*  Carving the corridor can cut pieces off a province: between
two arms of a zig-zag border the bar all but closes and leaves crumbs in
holes in it, and where a border meets the coast it cuts slivers off between
itself and the sea (both happen on the Quebec / Labrador border).  A piece
the carving cut off, under **Enclaves** (``borders.enclave_mm2``, 5 mm²), is
added to the border bar instead of printed loose; an island that was an
island before carving is never touched.  Specks of hole the carving leaves in
the bar with no province in them are filled.

*No lace.*  The corridor is carved out of land, so where a border meets a
broken coast every inlet is a hole or a notch in the bar -- the north end of
the NWT / Nunavut border was strands under 0.8 mm.  Water in the bar or along
its edge narrower than **Fill gaps** (``borders.gap_fill_mm``, 1.6 mm) is
filled; no land is taken from a province.

*A connector belongs to one province.*  A lobe whose far end lands in two
targets (near a triple junction) has no single pocket to key into, so it is
dropped and counted (FR-3.7).  So is one whose pocket would run out of its
province -- past the coast at a seam's end, or into a neighbour -- and one
that would touch another connector or bring its pocket within a clearance of
another's, and one that would meet the corridor in two places -- near a bend
or a junction its far end can run back into the bar.  Placed by Define, by
hand or by a reshape, every connector is held
to these same rules, and the report says how many each one dropped.
Define holds the ones it places to one more: none may cross the border line
between two printed provinces, as one in the inside corner of Victoria
Island's bend did.  By hand that graze is allowed -- a connector turned past
about 18 degrees puts its root corner over the line by design.

*Connectors have a shape.*  **Height** (the lobe layer, and so the pocket
depth), **Depth** (how far a lobe reaches into its province), **Width** (its
neck at the corridor) and **Ratio** (mouth over neck; above 1 the wide end is
captured) sit in the **Shape** group, beside **Spacing**.  Turned on a defined
map, they reshape every connector where it stands rather than defining the
borders again, so hand edits survive; a connector the new shape no longer
lets stand stays where it was and turns red, and the change is one Undo step.
**Clearance** and **Height clear.**, in **Fit**, set the fit: the pocket is cut that much
wider than the connector on every side, and that much deeper than the
connector layer is tall.  The clearance is also the gap kept between
neighbouring pockets, so widening it can turn red a connector that now
crowds one.

*Connectors can be edited by hand.*  **Edit Connectors** turns the map
into a tool: click a connector to select it, drag one along the corridor
to move it, click beside the corridor to add one on that side; a drag that
starts on empty map still pans it.  A connector is
deleted only once it is selected -- the **Delete** button or the Del key -- so a
stray click cannot lose one.  A placed lobe has
the generated profile and is held to the same rules -- it must reach a province
to print, and only one -- and its far end must stay a clearance clear of every
other lobe's, or two pockets run into one.  A connector put, moved, turned or
sized by hand into a place that breaks a rule is kept all the same and drawn
red until an edit makes it valid -- a drag shows it red before you let go, and
the status line says why.  Define drops the ones it would place invalid, and
nothing is built from a red one: the border bar and a pocketed solid wait
until every connector they would use is valid.

*A connector can be turned and sized on its own.*  Click (or right-click) one
to select it.  **Angle** turns it about where it meets the corridor, up to 45° either
way; **Depth** sets how far it reaches, its neck and mouth growing with it so
it keeps its shape.  ] and [ turn it 5°, } and { 1°, + and - change the depth
0.25 mm (a held key is one Undo step), and dragging the dot at its far end
swings it round.  A turned connector must keep half its root in
the corridor and a neck of at least two nozzle widths.  Its turn and size are
read off its own outline, so they survive a move, a reshape from the Shape
group, Undo, and Save Borders (which writes them as ``angle_deg`` and
``scale``).  Every edit is one Undo (Ctrl+Z; Ctrl+Shift+Z or Ctrl+Y redoes)
step and stales the border bar and a pocketed solid.  **Define** (in the
Borders group) places them afresh and discards the edits.  **Save …** writes
them, with the settings they were shaped by (``borders_settings.json``), to
``connectors.geojson``, which ``build_border_from_dir`` uses in place of
generating its own.  **Load …** reads such a folder back -- the corridor, the
trimmed provinces and the connectors as they were left, with the settings --
so a session of hand edits can be picked up again; the provinces must be
imported first.

*The bar stands as tall as the terrain.*  With a DEM imported, **Build Border
STL** warps it to ``crs.working`` over the corridor at the crop's **Res** and
**Resample**, and lifts the bar's top onto it through the solid's own
elevation -> mm rule (**Exag**, **Base**, **Floor**) -- so where the bar meets
a solid, both are the height of the ground there.  It never drops below
``print.border_thickness_mm``, which the connector layer needs; with no DEM the
top is flat at that thickness.  Changing any of those settings stales a draped
bar.

*The bar is cut where you plan it.*  **Auto Split** (Shift+X) adds the fewest
splits that bring every piece down to the bed (``LIB_auto_split``), and one more
where that saves a whole plate, as one Undo step, keeping those already there.  **Edit Splits** (X) on
the Borders tab puts a split straight across the corridor where you click;
click one to select it, and **Remove** (Backspace) takes it away.  Each is one
Undo step, saved and loaded with the borders (``splits.geojson``), and Define
starts with none.  A split is refused through a connector (FR-3.11), and a
connector moved onto one turns red.  **Build Border STL** extrudes each piece
between the splits on its own, all in one frame so they meet where they
were cut; a piece too big for the bed -- tried at every turn, diagonally
included, as a slicer would place it -- is filled red on the map and
counted, and still built -- the map draws the bar slate, and a piece too big
red, and so does the 3D view.  Splits may sit close together (one on each arm of
a junction), but not so close the piece between is too small to build.

*Small provinces print together.*  **Group …** (G) under Print groups makes
provinces one multi-colour model (``LIB_border_plan.PrintGroup``): every
piece of the bar that runs only along its members -- and regions not
printed -- is fused in with them, drawn teal over the pale teal members, with
no connectors and no pockets for them; Process All writes the group as
``group_<name>.3mf``, each member on its own filament and the fused bar on
the next (``LIB_print_group``). Where the group meets a province outside it
the bar stays loose, with dovetails, so split it there: a loose piece that
still holds a seam between two members is edged orange until a split parts
the two. **Ungroup** (U) dissolves the group selected. Both are Undo steps,
saved with the borders (``print_groups.json``).

*An island is bridged by hand.*  **Draw Bridge** (W) under Bridges lays a
strip of bar across the water: click points from one coast to the other and
double-click the last one (or click it again, or press Enter) to finish; Esc
lets it go.  The strip is the
corridor's width, cut back to the coasts (``LIB_border_plan.bridge_shape``),
and joins the bar as any other stretch of it: it can be split, and in a print
group it is fused in (how PEI prints with New Brunswick and Nova Scotia).
Outside a group nothing holds it -- a connector's pocket at an end that
narrow runs past the coast -- so it is drawn pale and not built.  Click a bridge to select it, and **Remove** (Shift+W) takes it
away.  Each is one Undo step, saved with the borders (``bridges.geojson``),
and kept when the borders are defined again.

*A picture can lie behind the map.*  **Import …** (I) under Background puts a
picture under the Borders map and draws the land see-through over it
(**Land %**), so a plan of the splits can be followed.  A world file beside
the picture places it (``LIB_background``); any other is fitted round the
provinces and moved with **Size**, **Right** and **Up**.  It changes nothing
that is built.  In a project it is kept in ``background.json``.

*Pockets need the print CRS.*  Lobes are generated in EPSG:3347 and the solid's
``origin_m`` is in whatever CRS the raster stage produced, so pocketing a solid
built in any other CRS is refused rather than carved in the wrong place.
"""

import logging
import shutil
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
import vispy
from matplotlib import colormaps
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.backends.backend_qtagg import     NavigationToolbar2QT as NavigationToolbar
from matplotlib.figure import Figure
from matplotlib.collections import PolyCollection
from matplotlib.patches import PathPatch
from matplotlib.path import Path as MplPath
from matplotlib.transforms import Bbox
from rasterio.crs import CRS
from rasterio.enums import Resampling
from shapely.geometry import LineString, Point
from shapely.geometry.polygon import orient
from shapely.ops import unary_union
from vispy import scene

from PySide6.QtCore import QEvent, QObject, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog,
                               QDialogButtonBox, QDoubleSpinBox, QFileDialog,
                               QFrame, QGroupBox, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem,
                               QMainWindow, QMessageBox, QProgressBar,
                               QPushButton, QSizePolicy, QSpinBox, QTabWidget,
                               QVBoxLayout, QWidget)

# The Borders stage, the connector rules, the bar and the raster planning are
# libraries; this file is the window over them.
from lib.LIB_app_icon import set_app_icon
from lib.LIB_app_log import start_logging
from lib.LIB_auto_split import auto_split
from lib.LIB_background import (DEFAULT_LAND, Background, BackgroundError,
                                load_background, place_picture, read_picture,
                                save_background)
from lib.LIB_border_bar import (BarResult, bar_vertex_colours, build_bar,
                                build_draped_bar, split_at)
from lib.LIB_border_carry import redefine_borders
from lib.LIB_border_connectors import _polys, lobe_at
from lib.LIB_border_plan import (EPSG_WORKING, SHAPE_FIELDS, Bridge,
                                 BorderDefinition, BorderSettings, PrintGroup,
                                 _vertex_count, bridge_shape, check_groups,
                                 define_borders,
                                 load_border_settings, load_region,
                                 read_borders, write_borders)
from lib.LIB_connector_rules import (FAULT_COUNTS, STANDING_FAULTS,
                                     angle_toward, connector_pose, handle_at,
                                     place_connector, reshape_connectors)
from lib.LIB_print_plates import reserved_area
from lib.LIB_print_all import (PREVIOUS_DIR, build_terrain, outputs, prepare_dem,
                               print_all)
from lib.LIB_raster_plan import (finest_res, needs_resample, needs_warp,
                                 output_grid, plan_run, reduction)
from lib.LIB_raster_reproject import ReprojectParams
from lib.LIB_terrain_stl import TerrainParams, load_terrain_params
from lib.LIB_threemf import read_project_settings
from lib.LIB_project_config import get as _cfg
from lib.LIB_project_config import load_files, settings_files, update_local
from lib.LIB_project_config import shipped as _shipped

GEOJSON_FILTER = "GeoJSON (*.geojson *.json);;All files (*)"
GEOTIFF_FILTER = "GeoTIFF (*.tif *.tiff);;All files (*)"
PICTURE_FILTER = ("Pictures (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff);;"
                  "All files (*)")
STL_FILTER = "STL (*.stl);;All files (*)"

EDGE_COLOUR = "#1B4F72"     # dark blue outline
MARK_COLOUR = "#E6787A"     # red — the boundary about to be cut
DEM_CMAP = "terrain"

#: Target CRS choices. EPSG:3347 (Statistics Canada Lambert) is the print CRS
#: the borders and dovetails are built in; EPSG:3979 is the DEM's own, offered
#: so the difference can be seen rather than argued about.
CRS_CHOICES = ["EPSG:3347", "EPSG:3979"]
#: Warp resampling offered, best-for-terrain first.  ``average`` is the neutral
#: downsample; ``max`` recovers summits a heavy downsample would otherwise lose
#: (1578 m vs 1165 m on Labrador) at the cost of biasing the surface upward.
RESAMPLING_CHOICES = ["average", "max", "nearest", "bilinear", "cubic"]
#: Pixels in the whole-raster overview drawn on the map.
OVERVIEW_PX = 1100
#: Above this, the crop is strided down for display only.
MAX_DISPLAY_PX = 2_000_000
BG_COLOUR = "#FDFEFE"       # near-white 3D scene background
#: Where every save dialog starts: the project's STL folder, next to this
#: script (``paths.stl``).
DEFAULT_SAVE_DIR = Path(__file__).resolve().parent / _cfg("paths.stl")
#: GDAL's block cache for a run, in MB.  6 GB: the run is faster the more of
#: a striped DEM's scanlines stay in memory, and the cache never changes the
#: pixels that come out -- only how often they are read again.
DEFAULT_CACHE_MB = 6144
#: Sampling pitch on paper; the Res control is seeded from it via the scale.
DEFAULT_SPACING_MM = _shipped("terrain.spacing_mm")
DEFAULT_RESAMPLING = _shipped("terrain.resampling")

KEEP_COLOUR = "#AED6F1"       # blue  — a trimmed target, what gets printed
RESULT_COLOUR = "#ABEBC6"     # green — the dovetail lobes
SELECT_COLOUR = "#F5B041"     # orange — shared (internal) arcs
SURROUND_COLOUR = "#B3B6B7"   # grey  — surrounding regions, never printed
#: The carved corridor -- the border bar -- on the map.  Slate rather than
#: the red it once was: red on this map means "this will not do" (a
#: connector that breaks a rule, a piece too big for the bed), and a bar red
#: all over said that of every piece.
CORRIDOR_COLOUR = "#5D6D7E"   # slate — the border bar, a piece that fits
TOO_BIG_COLOUR = "#C0392B"    # red   — a piece of bar too big for the bed
REMOVED_COLOUR = "#EAEDED"    # pale  — a piece of bar taken out, not built
BAR_COLOUR = (0.55, 0.57, 0.58, 1.0)   # the border bar in the 3D panel
#: ...and a piece of it too big for the bed, there too.
TOO_BIG_BAR_COLOUR = (0.75, 0.22, 0.17, 1.0)
ROLES = ("target", "surrounding")
#: What the 3D panel shows on the STL stage.
SHOW_CHOICES = ["Terrain", "Border bar", "Assembly"]
DRAG_COLOUR = "#1E8449"       # dark green — where a dragged connector lands
REFUSED_COLOUR = "#C0392B"    # red — where it cannot
INVALID_COLOUR = REFUSED_COLOUR   # a connector that breaks a rule, until fixed
PICKED_COLOUR = "#7D3C98"     # purple — the selected connector and its handle
SPLIT_COLOUR = "#17202A"      # near-black — a planned split across the bar
#: A print group on the map: its members, and the bar pieces fused into it.
GROUP_LAND_COLOUR = "#A3E4D7"  # pale teal — a province in a print group
GROUP_COLOUR = "#117A65"       # dark teal — a piece of bar fused into one
STRADDLE_COLOUR = "#D35400"    # burnt orange — a members' seam left loose
GROUP_BAR_COLOUR = (0.07, 0.48, 0.40, 1.0)   # fused pieces, in the 3D panel
BAMBU_FILTER = "Bambu Studio project (*.3mf);;All files (*)"
#: How near, in screen pixels, a click must be to a connector to pick it.
PICK_PX = 8
#: "Leave the selection as it is", where None would mean "select nothing".
_KEEP = object()

#: How far a selected connector turns either way from square to its edge.
ANGLE_LIMIT_DEG = 45.0
#: What one press of ] / [ turns it, and of } / { (Shift) for fine work.
ANGLE_STEP_DEG = 5.0
FINE_ANGLE_STEP_DEG = 1.0
#: What one press of + / - adds to or takes from its depth.
DEPTH_STEP_MM = 0.25
#: Presses closer together than this are one Undo step: a held key is one
#: gesture, not a dozen.
KEY_GESTURE_S = 0.5
#: A press that travels further than this is a drag, not a click.
CLICK_SLOP_PX = 4

# -- the window's chrome (docs/UI_GUIDE.md) ---------------------------------
#: How many points larger than the interface default the status line runs.
STATUS_POINT_BUMP = 2
#: How far one arrow-key press pans, as a fraction of the visible span; Shift
#: crosses the view in two presses, Ctrl nudges.
PAN_STEP = 0.10
PAN_STEP_COARSE = 0.50
PAN_STEP_FINE = 0.02

#: The navigation tools worth keeping, the tooltips worth rewording, and the
#: keys they answer to -- the same as the island editor's.  Module level
#: because a class-body comprehension cannot see its own class attributes.
_NAV_KEEP = ("Home", "Back", "Forward", "Pan", "Zoom")
_NAV_TIPS = {"Back": "Back to the previous view (this is not Undo)",
             "Forward": "Forward to the next view (this is not Redo)"}
_NAV_KEYS = {"Home": "Home", "Back": "Alt+Left", "Forward": "Alt+Right",
             "Pan": "P", "Zoom": "Z"}


class MapToolbar(NavigationToolbar):
    """
    Matplotlib's navigation toolbar, minus the tools that fight this window.

    ``Subplots`` and ``Customize`` edit the axes the window lays out, and
    ``Save`` writes a PNG beside three buttons that save real outputs.
    """

    toolitems = [(text, _NAV_TIPS.get(text, tip), image, callback)
                 for text, tip, image, callback in NavigationToolbar.toolitems
                 if text in _NAV_KEEP]


# The map keeps ``aspect="equal", adjustable="datalim"`` so it always fills the
# canvas; matplotlib logs a warning each time it widens the view to do that,
# which here is the intended behaviour on every zoom and resize.
log = logging.getLogger(__name__)

logging.getLogger("matplotlib.axes._base").addFilter(
    lambda record: "to fulfill fixed data aspect" not in record.getMessage())


def _height_colors(mesh):
    """Per-vertex RGBA (float32) from a terrain ramp over the mesh's z."""
    z = np.asarray(mesh.vertices, dtype=float)[:, 2]
    lo, hi = float(z.min()), float(z.max())
    t = (z - lo) / (hi - lo) if hi > lo else np.zeros_like(z)
    return colormaps[DEM_CMAP](t).astype(np.float32)












#: The Borders stage's controls, each written back to its config key as it is
#: turned, so the next launch starts where this one left off.  Written to
#: ``project_config.local.json`` -- what this desk works at -- leaving the
#: tracked file the project's shipped numbers, as UI_island_editor does.
#:
#: Three keys are read by more than this window: ``seam.min_segment_mm`` and
#: ``seam.min_angle_deg`` by LIB_shared_border's seam clean-up, and
#: ``print.dovetail_mm`` -- the connector Height -- as the pocket depth the
#: terrain Base must clear.
SAVED_BORDER_SETTINGS = (
    ("borders.coast_tol_mm", "coast_spin"),
    ("borders.internal_tol_mm", "internal_spin"),
    ("seam.min_segment_mm", "min_seg_spin"),
    ("seam.min_angle_deg", "min_angle_spin"),
    ("borders.width_mm", "width_spin"),
    ("borders.enclave_mm2", "enclave_spin"),
    ("borders.bridge_gap_ratio", "bridge_spin"),
    ("borders.gap_fill_mm", "gap_fill_spin"),
    ("borders.connectors", "chk_connectors"),
    ("borders.lobe_spacing_mm", "spacing_spin"),
    ("print.dovetail_mm", "lobe_height_spin"),
    ("borders.lobe_depth_mm", "lobe_depth_spin"),
    ("borders.lobe_width_mm", "lobe_width_spin"),
    ("borders.lobe_ratio", "lobe_ratio_spin"),
    ("borders.clearance_mm", "lobe_clear_spin"),
    ("borders.height_clearance_mm", "lobe_height_clear_spin"),
)

#: The Import tab's Printer group, kept the same way: the field of
#: ``BorderSettings`` each control sets, its config key, and the control.
SAVED_PRINTER_SETTINGS = (
    ("bed_mm", "print.bed_mm", "bed_spin"),
    ("bed_margin_mm", "print.bed_margin_mm", "bed_margin_spin"),
    ("nozzle_mm", "seam.nozzle_mm", "nozzle_spin"),
)

#: What those controls can hold (mm).  The widest margin still leaves some of
#: the narrowest bed to print on.
BED_RANGE_MM = (100.0, 2000.0)
BED_MARGIN_RANGE_MM = (0.0, 45.0)
NOZZLE_RANGE_MM = (0.1, 2.0)

#: The STL tab's controls kept the same way.  Of the Solid group only the limits:
#: what this machine and its slicer can take is a preference of the desk,
#: where the exaggeration, base and floor are the map's and stay shared.
SAVED_TERRAIN_SETTINGS = (
    ("terrain.max_triangles", "tri_spin"),
    ("terrain.simplify_mm", "simplify_spin"),
    ("print.single_3mf", "chk_single"),
)

#: The triangle limit's range and step: a few thousand is a test fixture,
#: fifty million a ~2.5 GB STL no slicer will open.
MAX_TRIANGLES_RANGE = (10_000, 50_000_000)
MAX_TRIANGLES_STEP = 250_000

#: How long after the last turn of a box the settings are written, in ms: one
#: write for a held arrow key rather than one per step.
SETTINGS_WRITE_MS = 500
#: The same, before ``output_changed`` is told.
OUTPUT_CHECK_MS = 200
#: What the readout of the STLs already built is sized for.
OUTPUT_WIDEST = "⚠ Out of date — built 28 Sep 2026 13:07 and some more"





























































def _config(work_crs) -> dict:
    """This desk's settings, with the projection the map is worked in."""
    config = load_files(*settings_files())
    return {**config, "crs": {**config["crs"], "working": str(work_crs)}}


class RunWorker(QObject):
    """Runs the warp and the clip off the UI thread (seconds, on a real DEM)."""
    done = Signal(object)   # ClipResult
    failed = Signal(str)

    def __init__(self, raster, geom, dst_crs, warp_params, clip_params,
                 warp_path, out_path):
        super().__init__()
        self._raster = raster
        self._geom = geom
        self._dst_crs = dst_crs
        self._warp = warp_params
        self._clip = clip_params
        self._warp_path = warp_path
        self._out_path = out_path

    def run(self) -> None:
        try:
            # The boundary arrives as a geometry already in the destination CRS,
            # so neither lib re-reads or re-projects the GeoJSON.
            result = prepare_dem(self._raster, self._dst_crs, self._geom,
                                 self._warp, self._clip, self._warp_path,
                                 self._out_path, keep_array=True)
        except Exception as exc:      # any raster/geometry failure reaches the UI
            log.exception("%s failed", type(self).__name__)
            self.failed.emit(str(exc))
            return
        self.done.emit(result)


class MeshWorker(QObject):
    """Runs ``terrain_to_stl`` off the UI thread (the boolean cut is slow),
    then carves the pockets when it is handed lobes."""
    done = Signal(object)   # TerrainResult
    failed = Signal(str)

    def __init__(self, raster, boundary, out_path, params, lobes=None,
                 connector=None, work_crs=EPSG_WORKING):
        super().__init__()
        self._raster = raster
        self._boundary = boundary
        self._out_path = out_path
        self._params = params
        self._lobes = lobes
        self._connector = connector
        self._work_crs = work_crs

    def run(self) -> None:
        try:
            result = build_terrain(self._raster, self._boundary,
                                   self._out_path, self._params, self._lobes,
                                   self._connector, _config(self._work_crs),
                                   self._work_crs)
        except Exception as exc:      # any raster/geometry/mesh failure
            log.exception("%s failed", type(self).__name__)
            self.failed.emit(str(exc))
            return
        self.done.emit(result)


class PrintAllWorker(QObject):
    """Runs ``LIB_print_all.print_all`` off the UI thread -- every province
    and the bar, which on a whole map is minutes -- telling the window how
    far it has got, and stopping between pieces when asked."""
    done = Signal(object)            # PrintAllReport
    failed = Signal(str)
    progress = Signal(int, int, str)

    def __init__(self, request: dict):
        super().__init__()
        self._request = request
        self._stop = False

    def stop(self) -> None:
        self._stop = True

    def run(self) -> None:
        try:
            report = print_all(**self._request,
                               progress=self.progress.emit,
                               cancelled=lambda: self._stop)
        except Exception as exc:      # what no single province could report
            log.exception("%s failed", type(self).__name__)
            self.failed.emit(str(exc))
            return
        self.done.emit(report)


class CallWorker(QObject):
    """Runs one pure function off the UI thread -- the Borders stage's
    topology + carve, and the border bar's extrude + split."""
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, *args):
        super().__init__()
        self._fn = fn
        self._args = args

    def run(self) -> None:
        try:
            result = self._fn(*self._args)
        except Exception as exc:      # any geometry/mesh failure reaches the UI
            log.exception("%s failed", type(self).__name__)
            self.failed.emit(str(exc))
            return
        self.done.emit(result)


class GroupDialog(QDialog):
    """Name a print group and tick the provinces in it."""

    def __init__(self, parent, provinces, name: str):
        super().__init__(parent)
        self.setWindowTitle("Group for Printing")
        self.name_edit = QLineEdit(name)
        self.name_edit.setToolTip(
            "What the group is called: Process All writes it as "
            "group_<name>.3mf.")
        self.province_list = QListWidget()
        self.province_list.setToolTip(
            "Tick the provinces printed together. Each is a part on its own "
            "filament, in this order; the bar fused in with them is on the "
            "next.")
        for province in provinces:
            item = QListWidgetItem(province)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.province_list.addItem(item)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Name"))
        layout.addWidget(self.name_edit)
        layout.addWidget(QLabel("Provinces, two or more"))
        layout.addWidget(self.province_list)
        layout.addWidget(buttons)

    def name(self) -> str:
        return self.name_edit.text().strip()

    def members(self) -> list:
        items = (self.province_list.item(i)
                 for i in range(self.province_list.count()))
        return [item.text() for item in items
                if item.checkState() == Qt.CheckState.Checked]

    def tick(self, *names) -> None:
        """Tick ``names`` -- what a click on each would do."""
        for i in range(self.province_list.count()):
            item = self.province_list.item(i)
            if item.text() in names:
                item.setCheckState(Qt.CheckState.Checked)


class TerrainEditorTester(QMainWindow):

    #: Process All has finished; a ``PrintAllReport``, for a host to note.
    printed = Signal(object)
    #: What a build would read, or the folder it writes to, may have changed.
    #: Held back a moment, so a burst of changes is told once.
    output_changed = Signal()
    #: The borders, or whether a worker is running, may have changed.
    state_changed = Signal()

    def __init__(self, work_crs=EPSG_WORKING):
        """``work_crs`` is the metre CRS the map is worked and printed in."""
        super().__init__()
        self.resize(1250, 720)

        # -- state ----------------------------------------------------------
        self.work_crs = work_crs
        self.raster_path: Path | None = None
        self.raster_crs = None
        self.raster_bounds = None            #: (l, b, r, t) in the raster CRS
        self.raster_shape = (0, 0)           #: (width, height) in pixels
        self.raster_res = (0.0, 0.0)         #: native metres per pixel
        self.overview = None                 #: masked array for the map
        self.overview_extent = None
        self.boundary: gpd.GeoDataFrame | None = None
        self.boundary_path: Path | None = None
        self.result = None                   #: last ClipResult (raster stage)
        self.stl_result = None               #: last TerrainResult (mesh stage)
        self._tempdir = Path(tempfile.mkdtemp(prefix="ui_terrain_editor_"))
        self._thread: QThread | None = None
        self._worker = None                  #: RunWorker, MeshWorker, CallWorker
        self._pockets = 0                    #: pockets carved into the solid
        self._colorbar = None
        #: The CRS of what the map last drew, while it drew something.  A
        #: redraw keeps the view only in the same frame: limits carried from
        #: EPSG:3979 into EPSG:3347 would point at another part of the globe.
        self._view_crs = None
        self._grab = None                    #: an in-progress drag-pan
        #: The definition the Borders map was last drawn from, and the
        #: artists of its connector layer (see ``_draw_lobes``).
        self._drawn_borders = None
        self._lobe_artists: list = []
        self._solid_meshes = []      #: vispy visuals, detached on each rebuild
        # Stage 1/2 state.  Regions are held in work_crs; their files and
        # source CRSs are kept so saving writes back what came in.
        self.targets: dict = {}              #: name -> geometry, printed
        self.surrounding: dict = {}          #: name -> geometry, context only
        self.region_paths: dict = {}         #: name -> Path it was read from
        self.region_crs: dict = {}           #: name -> CRS it arrived in
        self.borders: BorderDefinition | None = None
        self.bar: BarResult | None = None    #: the border bar, split
        self._outline_cache: dict = {}       #: (name, crs) -> reprojected geom
        #: Borders settings turned but not yet written, and the timer that
        #: writes them.  See SAVED_BORDER_SETTINGS.
        self._pending_settings: dict = {}
        self._settings_timer = QTimer(self)
        self._settings_timer.setSingleShot(True)
        self._settings_timer.setInterval(SETTINGS_WRITE_MS)
        self._settings_timer.timeout.connect(self._write_settings)
        self._output_timer = QTimer(self)
        self._output_timer.setSingleShot(True)
        self._output_timer.setInterval(OUTPUT_CHECK_MS)
        self._output_timer.timeout.connect(self.output_changed)
        self._boundary_is_region = False     #: boundary came from the combo?
        self._output_dir: Path | None = None    #: set by ``pin_project``
        self.map_title = "Map"          #: what the single 3MF is called
        self._printed_dir: Path | None = None   #: where Process All last wrote
        self._saved_borders_dir: Path | None = None
        self.background: Background | None = None   #: the picture and its place
        self._background_pixels = None       #: None too if it cannot be read
        self._background_file: Path | None = None   #: where a host keeps it
        # Connector editing: undo/redo hold whole lobe lists, the press is in
        # screen pixels, the drag is the index of the lobe being moved.
        self._selected_split: int | None = None   #: the split clicked
        self._selected_bridge: int | None = None  #: the bridge clicked
        #: The bridge being drawn: the points clicked so far.
        self._bridge_points: list = []
        #: Bridges kept for the next Define while the borders are stale.
        self._kept_bridges: list = []
        #: Borders whose hand work the next Define puts back (redefine_from).
        self.carried = None
        self._lobe_undo: list = []
        self._lobe_redo: list = []
        self._press = None
        self._drag: int | None = None
        self._drag_artist = None
        self._selected: int | None = None    #: the connector right-clicked
        self._turning = False                #: dragging its handle
        self._last_key_edit = 0.0            #: when a key last turned/sized it

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(8, 6, 8, 4)   # give the canvas the spare pixels
        root.setSpacing(4)

        # The canvas is built ahead of the controls, as in the island editor:
        # every button hands the keyboard back to it (see ``_button``).
        # One map, showing the latest state of the stage on screen (see
        # ``_draw_map``) rather than a before | after pair.
        self.figure = Figure(figsize=(11, 6))
        # Room for the title above, and nothing else: the map takes the rest.
        self.figure.subplots_adjust(left=0.005, right=0.995, bottom=0.005,
                                    top=0.95)
        self.canvas = FigureCanvasQTAgg(self.figure)
        # Embedded, the canvas keeps Qt's NoFocus: the map keys and the arrow
        # pan would never reach it.
        self.canvas.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.ax = self.figure.add_subplot(1, 1, 1)
        self._clear_ax(self.ax, "Import a GeoTIFF to begin")
        self.mpl_toolbar = MapToolbar(self.canvas, self)
        self.canvas.mpl_connect("scroll_event", self._on_scroll)
        self.canvas.mpl_connect("button_press_event", self._on_press)
        self.canvas.mpl_connect("motion_notify_event", self._on_motion)
        self.canvas.mpl_connect("button_release_event", self._on_release)
        self.canvas.mpl_connect("key_press_event", self._on_key)

        # -- stage 1: import -------------------------------------------------
        self.btn_raster = self._button("Import GeoTIFF …", self.import_geotiff)
        self.btn_raster.setToolTip(
            "Open the DEM. Only its metadata and a small overview are read, "
            "so even the 7.3 GB Canada120m.tif opens in under a second.")
        self.btn_add_targets = self._button(
            "Add Provinces …", lambda: self.add_regions_dialog("target"))
        self.btn_add_targets.setToolTip(
            "Provinces to print. Several at once; each file is one region.")
        self.btn_add_surrounding = self._button(
            "Add Surrounding …", lambda: self.add_regions_dialog("surrounding"))
        self.btn_add_surrounding.setToolTip(
            "Context regions (US states, unprinted provinces). They shape the "
            "borders -- the corridor is carved from their side -- but are "
            "never printed and get no connectors.")
        self.btn_remove = self._button("Remove", self.remove_selected_region)
        self.btn_remove.setToolTip("Drop the region selected in the list.")
        printer = load_border_settings(*settings_files())
        self.bed_spin = self._spin(
            *BED_RANGE_MM, printer.bed_mm, 0,
            "The width of your printer's bed. The bed is taken as square: "
            "for one that is not, enter its shorter side. A piece of the "
            "border bar that will not fit is drawn red on the Borders tab.")
        self.bed_margin_spin = self._spin(
            *BED_MARGIN_RANGE_MM, printer.bed_margin_mm, 1,
            "Kept clear along each edge of the bed, for a brim or clips. A "
            "piece has to fit inside what is left.")
        self.nozzle_spin = self._mm_spin(
            printer.nozzle_mm, *NOZZLE_RANGE_MM,
            "The width of your printer's nozzle. A connector's neck must be "
            "at least two nozzles wide, or as wide as Width asks for if that "
            "is less. It does not change Res or the seam clean-up.")
        for spin in self._printer_spins():
            # Typing 220 is one change, not a check of beds 2, 22 and 220.
            spin.setKeyboardTracking(False)
            spin.valueChanged.connect(self._on_printer)
        self.region_list = QListWidget()
        self.region_list.setMaximumHeight(90)

        self.grp_dem = self._group("DEM", self.btn_raster)
        self.grp_regions = self._group(
            "Regions", self.btn_add_targets, self.btn_add_surrounding,
            self.btn_remove)
        self.grp_printer = self._group(
            "Printer", "Bed width (mm)", self.bed_spin,
            "Margin (mm)", self.bed_margin_spin,
            "Nozzle (mm)", self.nozzle_spin)
        import_page = QWidget()
        import_layout = QVBoxLayout(import_page)
        import_layout.setContentsMargins(4, 4, 4, 4)   # docs/UI_GUIDE.md §1
        import_layout.setSpacing(4)
        import_layout.addLayout(self._row(self.grp_dem, self.grp_regions,
                                          self.grp_printer))
        import_layout.addWidget(self.region_list)
        import_layout.addStretch(1)      # the Borders tab sets the height

        # -- stage 2: borders ------------------------------------------------
        defaults = load_border_settings(*settings_files())
        self.coast_spin = self._mm_spin(
            defaults.coast_tol_mm, 0.0, 20.0,
            "Simplification tolerance for arcs one region holds alone -- "
            "coasts and frontiers with nothing printed beyond, in printed "
            "millimetres (borders.coast_tol_mm).")
        self.internal_spin = self._mm_spin(
            defaults.internal_tol_mm, 0.0, 20.0,
            "Simplification tolerance for arcs two regions share, in printed "
            "millimetres. Both sides use the one arc, so a seam cannot open a "
            "gap (borders.internal_tol_mm).")
        self.min_seg_spin = self._mm_spin(
            defaults.min_segment_mm, 0.0, 5.0,
            "Collapse shared-arc runs shorter than this. Douglas-Peucker keeps "
            "a tight zigzag inside its corridor; this removes it. 0 skips the "
            "pass (seam.min_segment_mm).")
        self.min_angle_spin = self._spin(
            0.0, 90.0, defaults.min_angle_deg, 0,
            "Drop shared-arc corners sharper than this. A needle prints as a "
            "spur on one side and a slot on the other. 0 skips the pass "
            "(seam.min_angle_deg).")
        self.width_spin = self._mm_spin(
            defaults.width_mm, 0.1, 20.0,
            "Corridor width carved between regions -- the border bar's width. "
            "Target/target seams split it evenly; target/surrounding takes it "
            "all from the surrounding side (borders.width_mm).")
        self.enclave_spin = self._spin(
            0.0, 100.0, defaults.enclave_mm2, 1,
            "A piece of a province the corridor cuts off from the rest of its "
            "land -- between two arms of a zig-zag border, or between the bar "
            "and the sea -- is added to the border bar below this printed "
            "area, rather than printed as a loose crumb. Islands that were "
            "islands before are never touched. 0 keeps every piece "
            "(borders.enclave_mm2).")
        self.enclave_spin.setSingleStep(0.5)
        self.bridge_spin = self._spin(
            0.0, 2.0, defaults.bridge_gap_ratio, 2,
            "Where a printed province and a surrounding region come from "
            "different datasets they never quite meet -- Quebec and the US "
            "states share no line at all, with slivers of a kilometre and "
            "rivers between. Gaps up to this share of the corridor width are "
            "bridged, so the bar starts at the province's edge and the "
            "connectors have land to key into; wider ones, like open sea, are "
            "not. 0.5 is half the width; 0 bridges nothing "
            "(borders.bridge_gap_ratio).")
        self.bridge_spin.setSingleStep(0.1)
        self.gap_fill_spin = self._mm_spin(
            defaults.gap_fill_mm, 0.0, 10.0,
            "Where a border meets a broken coast, every inlet is a hole or a "
            "notch in the bar, and what is left can be too thin to print. "
            "Water in the bar or along its edge narrower than this is filled. "
            "No land is taken from a province. 0 fills nothing "
            "(borders.gap_fill_mm).")
        self.chk_connectors = QCheckBox("Place")
        self.chk_connectors.setChecked(defaults.connectors)
        self.chk_connectors.setToolTip(
            "Place dovetail connectors on the corridor and pockets in the "
            "provinces when the borders are defined.")
        self.spacing_spin = self._mm_spin(
            defaults.lobe_spacing_mm, 2.0, 100.0,
            "Gap between connectors along the corridor.")
        for widget in (self.coast_spin, self.internal_spin, self.min_seg_spin,
                       self.min_angle_spin, self.width_spin,
                       self.enclave_spin, self.bridge_spin,
                       self.gap_fill_spin, self.spacing_spin):
            widget.valueChanged.connect(self._invalidate_borders)
        self.chk_connectors.toggled.connect(self._invalidate_borders)
        # The connector's shape.  Unlike the settings above these do not stale
        # the definition: the lobes are reshaped where they stand, so the ones
        # put by hand survive.  Keyboard tracking is off so typing "2.5" is
        # one reshape, not three.
        thickness = _cfg("print.border_thickness_mm")
        self.lobe_height_spin = self._mm_spin(
            defaults.lobe_height_mm, 0.2, max(0.3, thickness - 0.2),
            "Height of the connector layer under the border bar -- and so the "
            "depth of the pocket it drops into in the province's back. Under "
            f"the {thickness:.1f} mm bar (print.border_thickness_mm); keep it "
            "under the terrain Base, or the pocket cuts through.")
        self.lobe_depth_spin = self._mm_spin(
            defaults.lobe_depth_mm, 0.5, 20.0,
            "How far each connector reaches into its province from the "
            "corridor edge.")
        self.lobe_width_spin = self._mm_spin(
            defaults.lobe_width_mm, 0.4, 20.0,
            "Width of the connector's neck, at the corridor edge -- its "
            "narrowest, and so the part that must survive printing.")
        self.lobe_ratio_spin = self._spin(
            1.05, 5.0, defaults.lobe_ratio, 2,
            "Width at the far end over the width at the neck. Above 1 the "
            "wide end is captured behind the neck, which is what locks the "
            "pieces together; 2 is a 1.6 mm neck opening to 3.2 mm.")
        self.lobe_ratio_spin.setSingleStep(0.1)
        self.lobe_clear_spin = self._mm_spin(
            defaults.clearance_mm, 0.0, 2.0,
            "How much wider than the connector its pocket is cut, on every "
            "side, so a printed connector drops in. Also the gap kept between "
            "neighbouring pockets (borders.clearance_mm).")
        self.lobe_height_clear_spin = self._mm_spin(
            defaults.height_clearance_mm, 0.0, 2.0,
            "How much deeper than the connector layer is tall its pocket is "
            "cut, so the bar sits flat on the bed rather than on the "
            "connectors. Height plus this must stay under the terrain Base "
            "(borders.height_clearance_mm).")
        for widget in self._shape_spins():
            widget.setKeyboardTracking(False)
            widget.valueChanged.connect(self._on_connector_shape)
        self.btn_define = self._button("Define", self.define,
                                       enabled=False)
        self.btn_define.setToolTip(
            "Simplify every outline in one topology, carve the corridor and "
            "place the connectors. Places them afresh, discarding any edited "
            "by hand.")
        self.btn_save_borders = self._button("Save …",
                                             self.save_borders, enabled=False)
        self.btn_load_borders = self._button("Load …", self.load_borders,
                                             enabled=False)
        self.btn_load_borders.setToolTip(
            "Reload a folder Save wrote -- the corridor, the trimmed provinces "
            "and the connectors as they were left, hand edits and all -- with "
            "the Borders settings they were made with. The provinces must be "
            "imported first.")
        self.btn_save_borders.setToolTip(
            "Write borders.geojson and name_<province>.geojson, the layout the "
            "dovetail tools read (build_border_from_dir).")
        self.btn_edit_lobes = self._button("Edit Connectors", None,
                                           enabled=False)
        self.btn_edit_lobes.setCheckable(True)
        self.btn_edit_lobes.setToolTip(
            "Edit the connectors by hand on the map:\n"
            "  click a connector to select it: turn it, set its depth or\n"
            "    delete it under Selected connector, or turn and size it with\n"
            "    ] [ } { + - or by dragging the dot at its far end;\n"
            "    Del deletes it, Esc lets it go\n"
            "  drag a connector to move it along the corridor\n"
            "  click beside the corridor to add one on that side\n\n"
            "Define Borders places them afresh, discarding what was edited.")
        self.btn_edit_lobes.toggled.connect(self._on_edit_toggled)
        self.btn_lobe_undo = self._button("Undo", self.undo_connectors)
        self.btn_lobe_undo.setToolTip("Step back through the connector edits.")
        self.btn_lobe_redo = self._button("Redo", self.redo_connectors)
        self.btn_lobe_redo.setToolTip(
            "Step forward again through the connector edits.")
        self.btn_edit_splits = self._button("Edit Splits", None,
                                            enabled=False)
        self.btn_edit_splits.setCheckable(True)
        self.btn_edit_splits.setToolTip(
            "Plan by hand where the border bar is cut into printable pieces. "
            "With this on, click the corridor to put a "
            "split straight across it there, click a split to select it, and "
            "Remove takes the selected one away; drag to pan. A split is "
            "refused through a connector. The bar is slate where a piece fits "
            "the bed and red where it is too big, here and in the 3D view.")
        self.btn_edit_splits.toggled.connect(self._on_splits_toggled)
        self.btn_auto_split = self._button("Auto Split", self.auto_split,
                                           enabled=False)
        self.btn_auto_split.setToolTip(
            "Add the fewest splits that make every border piece fit the bed, "
            "and one more where that saves a whole plate, "
            "clear of the connectors and junctions. Each piece keeps at least "
            "one connector. Splits already there stay, and one Undo takes "
            "these away again. Can take half a minute on a large map.")
        self.btn_remove_split = self._button("Remove", self.remove_split,
                                             enabled=False)
        self.btn_remove_split.setToolTip("Remove the selected split.")
        self.btn_draw_bridge = self._button("Draw Bridge", None,
                                            enabled=False)
        self.btn_draw_bridge.setCheckable(True)
        self.btn_draw_bridge.setToolTip(
            "Draw a strip of bar across water, to hold an island to the rest "
            "-- PEI to New Brunswick or Nova Scotia. With this on, click "
            "points from one coast to the other and double-click the last "
            "one (or press Enter) to finish; Esc lets it go. It is the corridor's width and "
            "stops at the coasts, and joins the bar like any other stretch. "
            "Put the provinces it joins in a print group, or nothing holds "
            "it and it is not built. Click a bridge to select it.")
        self.btn_draw_bridge.toggled.connect(self._on_bridges_toggled)
        self.btn_remove_bridge = self._button("Remove", self.remove_bridge,
                                              enabled=False)
        self.btn_remove_bridge.setToolTip("Remove the selected bridge.")
        self.btn_pick_pieces = self._button("Pieces", None, enabled=False)
        self.btn_pick_pieces.setCheckable(True)
        self.btn_pick_pieces.setToolTip(
            "Take pieces out of the border bar, or put them back. With this "
            "on, click a piece of bar to remove it -- drawn pale, not built, "
            "never counted too big, and its connectors left out of the bar "
            "and their pockets out of the provinces -- and click it again to "
            "restore it. Split the bar first to remove only part of it. Each "
            "click is one Undo step, saved with the borders; drag to pan.")
        self.btn_pick_pieces.toggled.connect(self._on_pieces_toggled)
        self.lbl_pieces = QLabel()
        self.lbl_pieces.setToolTip(
            "How many pieces the bar prints in, and how many of them will not "
            "fit the bed (Printer, on the Import tab, less its margin) "
            "at any turn -- diagonally included, as a slicer would place it. "
            "A piece that carries no connector is unconnected: nothing would "
            "hold it to a province, so it is drawn pale and not built.")
        self.lbl_pieces.setFixedWidth(
            self.lbl_pieces.fontMetrics().horizontalAdvance(
                "88 pieces (8 removed, 88 unconnected), 88 too big") + 6)
        self.border_report = QLabel("Add provinces on the Import tab.")
        self.border_report.setWordWrap(True)

        # The one connector selected: its own turn and depth.
        self.sel_label = QLabel("none")
        # Its text changes on every pick, so it holds the width of the widest
        # thing it can say rather than sliding the spins along.
        self.sel_label.setFixedWidth(max(
            self.sel_label.fontMetrics().horizontalAdvance(text)
            for text in ("none", "connector 8888")) + 4)
        self.sel_angle_spin = self._spin(
            -ANGLE_LIMIT_DEG, ANGLE_LIMIT_DEG, 0.0, 1,
            "Turn the selected connector about where it meets the corridor "
            "(0 is square to the edge). ] / [ turn it "
            f"{ANGLE_STEP_DEG:g}°, }} / {{ {FINE_ANGLE_STEP_DEG:g}°; "
            "or drag the dot at its far end.")
        self.sel_angle_spin.setSingleStep(ANGLE_STEP_DEG)
        self.sel_depth_spin = self._mm_spin(
            defaults.lobe_depth_mm, 0.5, 20.0,
            "How far the selected connector reaches into its province. Its "
            "neck and mouth grow with it, so it keeps its shape. + / - change "
            f"it by {DEPTH_STEP_MM:g} mm.")
        self.sel_depth_spin.setSingleStep(DEPTH_STEP_MM)
        for spin in (self.sel_angle_spin, self.sel_depth_spin):
            spin.setKeyboardTracking(False)
            spin.valueChanged.connect(self._on_selected_spins)
        self.btn_sel_reset = self._button("Reset", self.reset_selected,
                                          enabled=False)
        self.btn_sel_reset.setToolTip(
            "Square to the edge and the size the Shape group sets.")
        self.btn_sel_delete = self._button("Delete", self.delete_selected,
                                           enabled=False)
        self.btn_sel_delete.setToolTip("Delete the selected connector.")
        for widget in (self.sel_angle_spin, self.sel_depth_spin):
            widget.setEnabled(False)          # until one is selected

        self.btn_group = self._button("Group …", self.new_group,
                                      enabled=False)
        self.btn_group.setToolTip(
            "Print touching provinces together, as one multi-colour model: "
            "tick them, and every piece of the bar that runs only along them "
            "(or along regions not printed) is fused in with them -- no "
            "connectors, printed in place, drawn teal. Process All writes the "
            "group as group_<name>.3mf, each province on its own filament and "
            "the fused bar on the next. Split the bar where the group meets a "
            "province outside it: a piece that runs along one too stays "
            "loose, with dovetails.")
        self.group_combo = QComboBox()
        self.group_combo.setMinimumContentsLength(10)
        self.group_combo.setToolTip(
            "The print groups, each with its provinces in filament order. "
            "Ungroup dissolves the one shown. The report below the rows says "
            "how many pieces of bar are fused into them, and how many seams "
            "between two members are still in a loose piece -- edged orange "
            "on the map: split them off where the group meets a province "
            "outside it, and they fuse.")
        self.btn_ungroup = self._button("Ungroup", self.ungroup,
                                        enabled=False)
        self.btn_ungroup.setToolTip(
            "Dissolve the print group shown: its provinces print on their "
            "own again, and the bar between them with dovetails.")

        self.btn_bambu = self._button("Bambu Settings …",
                                      self.choose_bambu_project)
        self.btn_bambu.setToolTip(
            "Pick a project saved in Bambu Studio -- one with as many "
            "filaments as your biggest print group has provinces, plus one "
            "for its bar. A group's 3MF borrows its printer, process and "
            "filaments, with the group's colours set on them: Bambu Studio "
            "keeps each part on its own filament only in a file with a whole "
            "set of its settings. Without one, a group loads all on one "
            "filament (print.bambu_project, kept for next time).")

        self.grp_simplify = self._group(
            "Simplify", "Coast (mm)", self.coast_spin,
            "Shared (mm)", self.internal_spin,
            "Fill gaps (mm)", self.gap_fill_spin)
        self.grp_seams = self._group(
            "Seam clean-up", "Min seg (mm)", self.min_seg_spin,
            "Min angle (°)", self.min_angle_spin)
        self.grp_corridor = self._group(
            "Corridor", "Width (mm)", self.width_spin,
            "Enclaves (mm²)", self.enclave_spin,
            "Bridge (× width)", self.bridge_spin)
        self.grp_borders = self._group(
            "Borders", self.btn_define, self.btn_save_borders,
            self.btn_load_borders)
        self.grp_connectors = self._group(
            "Connectors", self.chk_connectors, "Spacing (mm)",
            self.spacing_spin)
        self.grp_shape = self._group(
            "Shape", "Height (mm)", self.lobe_height_spin,
            "Depth (mm)", self.lobe_depth_spin,
            "Width (mm)", self.lobe_width_spin,
            "Ratio", self.lobe_ratio_spin)
        self.grp_fit = self._group(
            "Fit", "Clearance (mm)", self.lobe_clear_spin,
            "Height clear. (mm)", self.lobe_height_clear_spin)
        self.grp_by_hand = self._group(
            "By hand", self.btn_edit_lobes, self.btn_lobe_undo,
            self.btn_lobe_redo)
        self.grp_splits = self._group(
            "Splits", self.btn_auto_split, self.btn_edit_splits, self.btn_remove_split,
            self.btn_pick_pieces, self.lbl_pieces)
        self.grp_bridges = self._group(
            "Bridges", self.btn_draw_bridge, self.btn_remove_bridge)
        self.grp_selected = self._group(
            "Selected connector", self.sel_label,
            "Angle (°)", self.sel_angle_spin,
            "Depth (mm)", self.sel_depth_spin,
            self.btn_sel_reset, self.btn_sel_delete)
        self.grp_print_groups = self._group(
            "Print groups", self.btn_group, self.group_combo,
            self.btn_ungroup, self.btn_bambu)

        # -- the picture behind the map --------------------------------------
        self.btn_background = self._button("Import …",
                                           self.choose_background)
        self.btn_background.setToolTip(
            "Lay a picture behind this map, to work from: a sketch, or a plan "
            "of the splits. Only looked at; nothing is built from it. A world "
            "file beside it (plan.pgw for plan.png, in EPSG:3347) places it "
            "exactly; any other picture is fitted round the provinces.")
        self.btn_background_show = self._button("Show", None)
        self.btn_background_show.setCheckable(True)
        self.btn_background_show.setToolTip("Show or hide the picture.")
        self.btn_background_clear = self._button("Remove",
                                                 self.remove_background)
        self.btn_background_clear.setToolTip(
            "Take the picture off the map. Its file is left alone.")
        self.land_spin = self._spin(
            0, 100, DEFAULT_LAND, 0,
            "How solid the land is drawn over the picture: 100 hides it but "
            "for the sea, 0 leaves only the outlines and the bar.")
        self.land_spin.setSingleStep(10)
        self.background_size_spin = self._spin(
            1, 1000, 100, 1, "The picture's size, against where it was put.")
        self.background_right_spin = self._spin(
            -20_000, 20_000, 0, 0,
            "Move the picture right, in km on the ground. At 1:10,000,000, "
            "10 km is 1 mm of print.")
        self.background_up_spin = self._spin(
            -20_000, 20_000, 0, 0, "Move the picture up, in km on the ground.")
        for spin in (self.background_right_spin, self.background_up_spin):
            spin.setSingleStep(10)
        self.grp_background = self._group(
            "Background", self.btn_background, self.btn_background_show,
            self.btn_background_clear, "Land (%)", self.land_spin,
            "Size (%)", self.background_size_spin,
            "Right (km)", self.background_right_spin,
            "Up (km)", self.background_up_spin)
        self.btn_background_show.toggled.connect(self._on_background_controls)
        for spin in self._background_spins():
            spin.valueChanged.connect(self._on_background_controls)
        self._sync_background()

        # One job a row: row 1 defines the borders (and saves and loads
        # them, and draws the bridges Define cannot make); row 2 is the bar -- how wide, what it takes in, where it is
        # cut; row 3 is the connectors on it, where they go and what shape
        # they are; row 4 is editing them by hand, and the one selected;
        # row 5 is the picture behind the map.
        borders_page = QWidget()
        borders_layout = QVBoxLayout(borders_page)
        borders_layout.setContentsMargins(4, 4, 4, 4)   # docs/UI_GUIDE.md §1
        borders_layout.setSpacing(4)
        borders_layout.addLayout(self._row(
            self.grp_simplify, self.grp_seams, self.grp_borders,
            self.grp_bridges))
        borders_layout.addLayout(self._row(self.grp_corridor,
                                           self.grp_splits))
        borders_layout.addLayout(self._row(
            self.grp_connectors, self.grp_shape, self.grp_fit))
        borders_layout.addLayout(self._row(self.grp_by_hand,
                                           self.grp_selected,
                                           self.grp_print_groups))
        borders_layout.addLayout(self._row(self.grp_background))
        borders_layout.addWidget(self.border_report)

        # -- stage 3: STL -- the original harness ----------------------------
        self.province_combo = QComboBox()
        self.province_combo.setMinimumContentsLength(14)
        self.province_combo.setToolTip(
            "The province the crop and the solid are built for. Once borders "
            "are defined it is cut to the province with the corridor removed.")
        self.province_combo.currentTextChanged.connect(self._select_province)

        self.crs_combo = QComboBox()
        self.crs_combo.setEditable(True)
        self.crs_combo.addItems(CRS_CHOICES if work_crs in CRS_CHOICES
                                else [work_crs])
        self.crs_combo.setToolTip(
            f"CRS the output is built in. {work_crs} is this project's print "
            "CRS — the one the borders and dovetails are built in. A province "
            "built in another, such as the DEM's own, is misplaced by "
            "millimetres.")
        self.crs_combo.currentTextChanged.connect(self._invalidate_raster)

        # 0 m means "native resolution" — the libs' own convention.
        # Seeded from terrain.spacing_mm through the scale: 0.4 mm at 1:8M is
        # 3200 m, so the default Res is the configured print pitch, not a magic
        # number that could drift from the meshing stage's idea of spacing.
        # It keeps its suffix: "native" and "3200 m/px" must read alike.
        self.res_spin = self._spin(
            0.0, 100_000.0,
            _cfg("terrain.spacing_mm") * _cfg("print.scale") / 1000.0, 0,
            "Ground metres per output pixel; 0 is the DEM's native "
            "resolution. 1:8,000,000 with a 0.4 mm nozzle wants ~3200 m.")
        self.res_spin.setSingleStep(100.0)
        self.res_spin.setSpecialValueText("native")
        self.res_spin.setSuffix(" m/px")
        self.res_spin.valueChanged.connect(self._on_res_typed)
        self.chk_res_auto = QCheckBox("Auto")
        self.chk_res_auto.setChecked(True)
        self.chk_res_auto.setToolTip(
            "Use the finest resolution this province can be built at: the "
            "finest whose STL still fits the triangle limit "
            "(terrain.max_triangles), and never finer than the DEM itself. A "
            "small province comes out at the DEM's own pitch, a large one "
            "coarser. Choosing a Res by hand turns this off.")
        self.chk_res_auto.toggled.connect(self._invalidate_raster)

        self.buf_spin = self._spin(
            0.0, 100_000.0, 0.0, 0,
            "Grow the boundary outward before cutting, to keep a coastal lip. "
            "Locked at 0 once borders are defined: outward is the corridor.")
        self.buf_spin.setSingleStep(100.0)
        self.buf_spin.valueChanged.connect(self._invalidate_raster)

        self.resample_combo = QComboBox()
        self.resample_combo.addItems(RESAMPLING_CHOICES)
        self.resample_combo.setCurrentText(_cfg("terrain.resampling"))
        self.resample_combo.setToolTip(
            "How the warp resamples.\n"
            "Warping straight to print resolution is a big downsample, so the "
            "choice matters:\n"
            "  max       keeps summits (1578 m on Labrador)\n"
            "  average   the neutral downsample (1265 m)\n"
            "  bilinear  loses the most (1165 m; true peak is 1652 m)\n"
            "Applies whenever the output is coarser than the DEM, whether or "
            "not the CRS changes.")
        self.resample_combo.currentTextChanged.connect(self._invalidate_raster)

        self.chk_touched = QCheckBox("All-touched")
        self.chk_touched.setToolTip(
            "Keep pixels the boundary merely touches, not only those it covers.")
        self.chk_touched.toggled.connect(self._invalidate_raster)
        self.chk_crop = QCheckBox("Crop")
        self.chk_crop.setChecked(True)
        self.chk_crop.setToolTip(
            "Crop to the boundary's bounding box. Untick to keep the DEM's "
            "full extent, which shows where the province sits in it.")
        self.chk_crop.toggled.connect(self._invalidate_raster)

        # Keeps its suffix, like Res: "default" and "256 MB" must read alike.
        self.cache_spin = self._spin(
            0.0, 8192.0, DEFAULT_CACHE_MB, 0,
            "GDAL's block cache for the run. More is faster -- a striped DEM "
            "re-reads whole scanlines when they fall out of it -- and it never "
            "changes the pixels that come out, nor the finest resolution you "
            "can build: that is set by the STL's triangle limit (see Auto). "
            "6 GB by default; 0 leaves GDAL's own (5% of RAM).")
        self.cache_spin.setSingleStep(64.0)
        self.cache_spin.setSpecialValueText("default")
        self.cache_spin.setSuffix(" MB")

        self.btn_run = self._button("Reproject + Crop", self.run,
                                    enabled=False)
        self.btn_run.setToolTip(
            "Warp the DEM to the CRS and Res, and cut it to the province, off "
            "the UI thread. Changing any setting in this group stales the "
            "result and the solid built from it.")
        self.btn_save = self._button("Save GeoTIFF …", self.save_geotiff,
                                     enabled=False)
        self.btn_save.setToolTip(
            "Keep the cropped raster: a copy of exactly the file inspected.")

        # A row of its own for the mesh stage: these controls act on a
        # different stage with a different invalidation rule, and putting them
        # beside the raster controls would imply they re-warp the DEM.
        saved = load_terrain_params(*settings_files())
        self.exag_spin = self._spin(
            1.0, 200.0, saved.z_exaggeration, 1,
            "Vertical exaggeration (terrain.exaggeration). At 1:8,000,000 "
            "true scale (x1) is 0.20 mm of relief on Newfoundland — "
            "invisible. Share one value across a whole map.")
        self.exag_spin.setSingleStep(5.0)
        self.exag_spin.valueChanged.connect(self._invalidate_mesh)

        self.base_spin = self._spin(
            0.1, 50.0, saved.base_height_mm, 2,
            "Solid base under the terrain (terrain.base_mm). Must exceed the "
            "dovetail pocket depth, or the pocket cuts through the bottom of "
            "the piece.")
        self.base_spin.setSingleStep(0.5)
        self.base_spin.valueChanged.connect(self._invalidate_mesh)

        self.floor_spin = self._spin(
            -1000.0, 9000.0, saved.floor_m, 0,
            "Elevation the base measures from (terrain.floor_m). Share one "
            "value across a map, or neighbouring pieces step at the seam.")
        self.floor_spin.setSingleStep(50.0)
        self.floor_spin.valueChanged.connect(self._invalidate_mesh)

        self.tri_spin = QSpinBox()
        self.tri_spin.setRange(*MAX_TRIANGLES_RANGE)
        self.tri_spin.setSingleStep(MAX_TRIANGLES_STEP)
        self.tri_spin.setGroupSeparatorShown(True)
        self.tri_spin.setValue(saved.max_triangles)
        self.tri_spin.setKeyboardTracking(False)
        self.tri_spin.setToolTip(
            "The most triangles a solid's grid may have -- counted over the "
            "province's whole bounding box, so a solid cut to its coast comes "
            "out well under it. Build STL refuses beyond it, and Auto Res "
            "picks the finest resolution under it.\n\n"
            "Doubling it makes a province about 1.4x finer, and doubles the "
            "STL (about 48 MB a million triangles), the build time, the memory "
            "and the 3D preview's work; the slicer slows with it. Measured: "
            "Quebec at 3M is 1995 m, 73 MB and 3.9 s to build, against "
            "2820 m, 38 MB and 2.0 s at 1.5M.\n\n"
            "At 1:8,000,000 a 0.4 mm nozzle resolves about 3200 m: finer than "
            "that the extra detail is mostly smaller than the printer can lay "
            "down (terrain.max_triangles, kept for next time).")
        self.tri_spin.valueChanged.connect(self._on_max_triangles)

        self.simplify_spin = self._spin(
            0.0, 0.5, saved.simplify_mm, 3,
            "After meshing, merge triangles wherever the surface moves by "
            "less than this (print-mm) -- flat ground, lakes, the base and "
            "the walls lose most of theirs, relief keeps what it needs. The "
            "walls and pocket corners stay where they were cut, and the "
            "solid stays watertight. Also applied to the draped border "
            "pieces. 0 is off.\n\n"
            "Far under a 0.1-0.2 mm layer: on Alberta 0.01 mm keeps 35% of "
            "the triangles (87 MB to 30 MB), 0.02 mm 24%, 0.05 mm 12% "
            "(terrain.simplify_mm, kept for next time).")
        self.simplify_spin.setSingleStep(0.005)
        self.simplify_spin.setSpecialValueText("off")
        self.simplify_spin.valueChanged.connect(self._invalidate_mesh)

        self.chk_cut = QCheckBox("Cut coastline")
        self.chk_cut.setChecked(True)
        self.chk_cut.setToolTip(
            "Cut the solid to the boundary. Untick for the rectangular slab "
            "DEMto3D produces, to compare old and new pieces.")
        self.chk_cut.toggled.connect(self._invalidate_mesh)

        self.chk_pockets = QCheckBox("Pockets")
        self.chk_pockets.setChecked(True)
        self.chk_pockets.setToolTip(
            "Carve the dovetail pockets this province's connectors key into. "
            "Needs borders defined with connectors, and the crop in "
            f"{work_crs}.")
        self.chk_pockets.toggled.connect(self._invalidate_mesh)

        self.btn_build = self._button("Build STL", self.build_stl,
                                      enabled=False)
        self.btn_build.setToolTip(
            "Mesh the cropped raster into a watertight solid.")
        self.btn_save_stl = self._button("Save STL …", self.save_stl,
                                         enabled=False)
        self.btn_save_stl.setToolTip("Keep the solid as an STL.")

        # Built once for the whole map, not per province, so it has its own
        # group and its own result.  Draped, it stands on the terrain heights
        # the groups above set, so those stale it too.
        self.btn_build_bar = self._button("Build Border STL",
                                          self.build_border_bar, enabled=False)
        self.btn_build_bar.setToolTip(
            "Extrude the corridor (and its connector layer), then split it to "
            "the bed set under Printer on the Import tab.\n\n"
            "With a DEM imported the top is draped over the terrain, read at "
            "the bar's own Res and the Resample / Exag / Base / Floor the "
            "solids use, so it "
            "stands as tall as the solids either side. Without one it is flat "
            "at print.border_thickness_mm.")
        self.bar_res_spin = self._spin(
            0.0, 100_000.0, _cfg("print.border_res_m"), 0,
            "Ground metres per pixel the bar's draped top is read at -- its "
            "own, whatever Res each province is cropped at (Process All "
            "uses it too); 0 is the DEM's native resolution. Starts at "
            "print.border_res_m.")
        self.bar_res_spin.setSingleStep(100.0)
        self.bar_res_spin.setSpecialValueText("native")
        self.bar_res_spin.setSuffix(" m/px")
        self.bar_res_spin.valueChanged.connect(self._invalidate_bar)
        self.btn_save_bar = self._button("Save Border Pieces …",
                                         self.save_border_pieces, enabled=False)
        self.btn_save_bar.setToolTip(
            "Write each piece of the border bar as its own STL, named for "
            "the province with the largest share of its edge: "
            "border_<province>_01.stl, _02 ... Pieces with no connector are "
            "not built.")

        self.btn_print_all = self._button("Process All …", self.process_all,
                                          enabled=False)
        self.btn_print_all.setToolTip(
            "Every province's solid and the border bar's pieces, in one run, "
            "into one folder (Data/STL to start): <province>.stl with its "
            "frame for each, pocketed for its connectors, and "
            "border_<province>_01.stl onward for the bar, draped over the DEM. Each province is "
            "cropped at its own finest resolution with Auto on, or at Res, "
            "with the CRS, Resample, Cut and Solid settings here. A province "
            "that fails is reported and the rest go on. Asks before writing "
            "over files already there.")
        self.btn_open_output = self._button(
            "Open Output Folder", self.open_output_folder, enabled=False)
        self.btn_open_output.setToolTip(
            "Show the folder Process All writes to. Needs an STL or a group "
            "model there, from this run or an earlier one.")
        self.chk_single = QCheckBox("Also one 3MF")
        self.chk_single.setChecked(bool(_cfg("print.single_3mf")))
        self.chk_single.setToolTip(
            "Process All also writes everything.3mf: the whole map as one "
            "Bambu Studio project. Each province is on its own plate, a print "
            "group is one plate, and the border pieces share the last ones. "
            "A province too big for the bed is parted between its islands "
            "onto several.\n\n"
            "The provinces are coloured so that no two neighbours match, and "
            "the border bar has the darkest filament. The file has five "
            "filaments, all Generic PLA: up to four colours for the map and "
            "one for the bar. The printer comes from the Bambu Settings … "
            "project: pick it on the Borders tab.")
        # One above the other: side by side they make this the widest row,
        # and the window too wide for a 1080p desktop.
        everything = QWidget()
        stack = QVBoxLayout(everything)
        stack.setContentsMargins(0, 0, 0, 0)
        stack.setSpacing(4)
        stack.addWidget(self.btn_print_all)
        stack.addWidget(self.chk_single)
        stack.addWidget(self.btn_open_output)
        self.grp_everything = self._group("Everything", everything)
        self.grp_province = self._group("Province", self.province_combo)
        # The raster stage in two groups: the frame and pitch it is warped
        # to, then how it is cut -- and the run, which ends with the cut.
        self.grp_warp = self._group(
            "Warp", "CRS", self.crs_combo, "Res", self.res_spin,
            self.chk_res_auto,
            "Resample", self.resample_combo, "Cache", self.cache_spin)
        self.grp_cut = self._group(
            "Cut", "Buffer (m)", self.buf_spin, self.chk_touched,
            self.chk_crop, self.btn_run, self.btn_save)
        self.grp_solid = self._group(
            "Solid", "Exag", self.exag_spin, "Base (mm)", self.base_spin,
            "Floor (m)", self.floor_spin, "Max triangles", self.tri_spin,
            "Simplify (mm)", self.simplify_spin,
            self.chk_cut, self.chk_pockets,
            self.btn_build, self.btn_save_stl)
        self.grp_bar = self._group(
            "Border bar", "Res", self.bar_res_spin, self.btn_build_bar,
            self.btn_save_bar)

        stl_page = QWidget()
        stl_layout = QVBoxLayout(stl_page)
        stl_layout.setContentsMargins(4, 4, 4, 4)   # docs/UI_GUIDE.md §1
        stl_layout.setSpacing(4)
        self.lbl_output = QLabel()
        self.lbl_output.setWordWrap(True)
        self.lbl_output.setFixedWidth(
            self.fontMetrics().horizontalAdvance(OUTPUT_WIDEST))
        self.grp_output = self._group("STLs in the project", self.lbl_output)
        self.grp_output.hide()               # for a host to fill
        stl_layout.addLayout(self._row(self.grp_province, self.grp_warp,
                                       self.grp_output))
        # The bar beside the cut rather than the solid: it is built once for
        # the whole map, and the solid's row is full with its own controls.
        stl_layout.addLayout(self._row(self.grp_cut, self.grp_bar,
                                       self.grp_everything))
        stl_layout.addLayout(self._row(self.grp_solid))

        self.tabs = QTabWidget()
        self.tabs.addTab(import_page, "1 · Import")
        self.tabs.addTab(borders_page, "2 · Borders")
        self.tabs.addTab(stl_page, "3 · STL")
        self.tabs.setTabEnabled(1, False)
        self.tabs.setSizePolicy(QSizePolicy.Policy.Preferred,
                                QSizePolicy.Policy.Maximum)
        self.tabs.currentChanged.connect(self._on_tab)
        root.addWidget(self.tabs)

        # -- the maps: before | after, and the 3D panel ----------------------
        # DEM + cropped raster on the left, the finished solid on the right.
        # The 3-D panel is vispy, not mplot3d: a province is ~200k triangles and
        # matplotlib re-sorts every one of them on each rotate.
        panels = QHBoxLayout()
        panels.setContentsMargins(0, 0, 0, 0)
        panels.setSpacing(8)
        panels.addWidget(self.canvas, stretch=2)

        self.solid_canvas, self.solid_view = self._make_scene()
        self.solid_title = QLabel("3D preview")
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(4)
        right.addWidget(self.solid_title)
        right.addWidget(self.solid_canvas.native, stretch=1)
        panels.addLayout(right, stretch=1)
        root.addLayout(panels, stretch=1)

        # -- under the maps: what they say, and how they are looked at -------
        # The view tools belong to the maps, not to any stage, so they sit
        # against them, on the status line's row rather than one of their own:
        # height taken here comes straight off the maps.
        self.show_combo = QComboBox()
        self.show_combo.addItems(SHOW_CHOICES)
        self.show_combo.setToolTip(
            "What the 3D panel shows. Assembly lays the solid beside the bar "
            "in one frame, where a pocket that missed its lobe is visible.")
        self.show_combo.currentTextChanged.connect(self._refresh_3d)

        self.status = QLabel("No DEM loaded.")
        self._emphasise(self.status)
        # May shrink below its text, or a long report would set the window's
        # minimum width from the bottom row.
        self.status.setMinimumWidth(0)
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored,
                                  QSizePolicy.Policy.Preferred)
        foot = QHBoxLayout()
        foot.setContentsMargins(0, 0, 0, 0)
        foot.setSpacing(4)
        foot.addWidget(self.status, stretch=1)
        for widget in (self.mpl_toolbar, self._separator(), QLabel("3D view"),
                       self.show_combo):
            foot.addWidget(widget)
        root.addLayout(foot)

        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setVisible(False)
        root.addWidget(self.progress)

        self.setCentralWidget(central)

        # Arrow keys pan the maps, bound to the canvas so that Up/Down still
        # step a focused spin box (see ``_bind_pan``).
        for key, (dx, dy) in ((Qt.Key.Key_Left, (-1, 0)),
                              (Qt.Key.Key_Right, (1, 0)),
                              (Qt.Key.Key_Down, (0, -1)),
                              (Qt.Key.Key_Up, (0, 1))):
            for modifier, step in ((0, PAN_STEP),
                                   (Qt.Modifier.SHIFT.value, PAN_STEP_COARSE),
                                   (Qt.Modifier.CTRL.value, PAN_STEP_FINE)):
                self._bind_pan(modifier | key.value, dx * step, dy * step)

        # Every sequence the platform lists for undo/redo, not just the first:
        # on Windows StandardKey.Redo is Ctrl+Y alone.
        self._bind(QKeySequence.StandardKey.Undo, self.undo_connectors,
                   "Ctrl+Z")
        self._bind(QKeySequence.StandardKey.Redo, self.redo_connectors,
                   "Ctrl+Shift+Z", "Ctrl+Y")
        # …and keep the text entries from swallowing them (see eventFilter).
        for entry in (self.coast_spin, self.internal_spin, self.min_seg_spin,
                      self.min_angle_spin, self.width_spin,
                      self.enclave_spin, self.bridge_spin,
                      self.gap_fill_spin, self.spacing_spin,
                      *self._shape_spins(), self.sel_angle_spin,
                      self.sel_depth_spin, self.res_spin, self.buf_spin,
                      self.cache_spin, self.exag_spin, self.base_spin,
                      self.floor_spin, self.tri_spin, self.simplify_spin,
                      *self._background_spins(), *self._printer_spins(),
                      self.crs_combo.lineEdit()):
            entry.installEventFilter(self)

        # Wired last, so that building the window is not mistaken for
        # somebody choosing the values the controls were built on.
        self._wire_saved_settings()
        self._wire_shortcuts()
        self._update_border_controls()
        self._update_title()

    @staticmethod
    def _make_scene():
        canvas = scene.SceneCanvas(keys="interactive", bgcolor=BG_COLOUR,
                                   show=False)
        view = canvas.central_widget.add_view()
        view.camera = scene.TurntableCamera(fov=0, elevation=28, azimuth=-55)
        # vispy's orthographic depth range defaults to +/-1e6: too coarse to
        # resolve a 1 mm dovetail pocket against the bar laid into it, so the
        # Assembly view drew pieces over lobes that were really in place.
        view.camera.depth_value = 1000.0
        return canvas, view

    @staticmethod
    def _spin(lo, hi, value, decimals, tip) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setDecimals(decimals)
        spin.setRange(lo, hi)
        spin.setValue(value)
        spin.setToolTip(tip)
        return spin

    @classmethod
    def _mm_spin(cls, value, lo, hi, tip) -> QDoubleSpinBox:
        """A print-mm length, to the 0.05 mm a 0.4 mm nozzle can mean.

        No suffix: the unit is in the label beside it (docs/UI_GUIDE.md §3).
        """
        spin = cls._spin(lo, hi, value, 2, tip)
        spin.setSingleStep(0.05)
        return spin

    def _button(self, text, slot, enabled=True) -> QPushButton:
        b = QPushButton(text)
        if slot is not None:
            b.clicked.connect(slot)
        # Hand the keyboard back to the map once the button has done its work,
        # so the arrow keys pan rather than walk the focus along the row.
        b.clicked.connect(lambda *_: self.canvas.setFocus())
        b.setEnabled(enabled)
        return b

    @staticmethod
    def _group(title: str, *contents) -> QGroupBox:
        """A titled box of controls, the title naming what they act on.

        Bare strings become labels, so a group reads in source the way it
        reads on screen. The box is also the enable handle for everything
        inside it (see ``_set_busy``).
        """
        box = QGroupBox(title)
        row = QHBoxLayout(box)
        row.setContentsMargins(8, 2, 8, 4)
        row.setSpacing(4)
        for item in contents:
            row.addWidget(QLabel(item) if isinstance(item, str) else item)
        return box

    @staticmethod
    def _row(*groups) -> QHBoxLayout:
        """One row of groups, packed to the left."""
        row = QHBoxLayout()
        row.setSpacing(4)
        for group in groups:
            row.addWidget(group)
        row.addStretch(1)
        return row

    def _groups(self) -> tuple:
        """Every group of controls, on every tab."""
        return (self.grp_dem, self.grp_regions, self.grp_printer,
                self.grp_simplify, self.grp_seams, self.grp_corridor,
                self.grp_borders,
                self.grp_connectors, self.grp_shape, self.grp_fit,
                self.grp_by_hand, self.grp_selected, self.grp_splits,
                self.grp_bridges, self.grp_print_groups,
                self.grp_background, self.grp_province,
                self.grp_warp, self.grp_cut, self.grp_solid,
                self.grp_everything, self.grp_bar)

    @staticmethod
    def _separator() -> QFrame:
        """A vertical rule, so a row's parts are divided, not just spaced."""
        line = QFrame()
        line.setFrameShape(QFrame.Shape.VLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        return line

    @staticmethod
    def _emphasise(label: QLabel) -> None:
        """Make a label carry: larger than the chrome, at full palette contrast.

        No colour is set: a hardcoded grey is legible on one theme only.
        """
        font = label.font()
        size = font.pointSizeF()
        if size > 0:
            font.setPointSizeF(size + STATUS_POINT_BUMP)
        else:                            # a font defined in pixels, not points
            font.setPixelSize(font.pixelSize() + STATUS_POINT_BUMP * 2)
        label.setFont(font)

    # -- keyboard -----------------------------------------------------------
    def eventFilter(self, obj, event):
        """Stop a focused entry from claiming undo/redo for its own text.

        A ``QLineEdit`` (and every spin box edits through one) accepts the
        ``ShortcutOverride`` for Ctrl+Z, so with one focused the key would
        roll back a typed digit instead of the last connector edit.
        """
        if event.type() == QEvent.Type.ShortcutOverride and (
                event.matches(QKeySequence.StandardKey.Undo)
                or event.matches(QKeySequence.StandardKey.Redo)):
            return True
        return super().eventFilter(obj, event)

    def _bind(self, standard_key, slot, *extra) -> None:
        """Wire ``slot`` to the platform bindings for ``standard_key`` plus
        ``extra`` literal sequences, skipping duplicates."""
        seqs = list(QKeySequence.keyBindings(standard_key))
        seqs += [QKeySequence(s) for s in extra]
        seen = set()
        for seq in seqs:
            text = seq.toString()
            if text in seen:
                continue
            seen.add(text)
            QShortcut(seq, self, activated=slot)

    def _wire_shortcuts(self) -> None:
        """Give every button a key, and say so in its tooltip.

        One table, so what else has claimed a key is answerable at a glance.
        The keys hang on the buttons, so a disabled button is a dead key and
        a button on a tab not showing cannot be fired.  File actions take
        modified keys; the work of each stage takes the initial that tells it
        apart.  Undo and Redo are annotated but not rebound (see ``_bind``).
        """
        for widget, sequence in (
                (self.btn_raster, "Ctrl+O"),
                (self.btn_add_targets, "Ctrl+P"),
                (self.btn_add_surrounding, "Ctrl+Shift+P"),
                (self.btn_remove, "Shift+Del"),
                (self.btn_define, "D"),
                (self.btn_save_borders, "Ctrl+B"),
                (self.btn_load_borders, "Ctrl+L"),
                (self.btn_edit_lobes, "E"),
                (self.btn_edit_splits, "X"),
                (self.btn_auto_split, "Shift+X"),
                (self.btn_remove_split, "Backspace"),
                (self.btn_pick_pieces, "K"),
                (self.btn_draw_bridge, "W"),
                (self.btn_remove_bridge, "Shift+W"),
                (self.btn_sel_reset, "R"),
                (self.btn_sel_delete, QKeySequence.StandardKey.Delete),
                (self.btn_run, "C"),
                (self.btn_save, "Ctrl+Shift+S"),
                (self.btn_build, "S"),
                (self.btn_save_stl, "Ctrl+S"),
                (self.btn_build_bar, "B"),
                (self.btn_save_bar, "Ctrl+Shift+B"),
                (self.btn_print_all, "Ctrl+E"),
                (self.btn_open_output, "Ctrl+Shift+O"),
                (self.btn_bambu, "Ctrl+Shift+E"),
                (self.btn_group, "G"),
                (self.btn_ungroup, "U"),
                (self.btn_background, "I"),
                (self.btn_background_show, "H"),
                (self.btn_background_clear, "Shift+I"),
        ):
            widget.setShortcut(QKeySequence(sequence))
            self._hint(widget, widget.shortcut())
        self._hint(self.btn_lobe_undo, QKeySequence.StandardKey.Undo)
        self._hint(self.btn_lobe_redo, "Ctrl+Shift+Z")
        for action in self.mpl_toolbar.actions():
            sequence = _NAV_KEYS.get(action.text())
            if sequence is not None:
                action.setShortcut(QKeySequence(sequence))
                self._hint(action, action.shortcut())

    @staticmethod
    def _hint(widget, sequence) -> None:
        """Append ``sequence`` to ``widget``'s tooltip, as the desktop spells it."""
        keys = QKeySequence(sequence).toString(
            QKeySequence.SequenceFormat.NativeText)
        tip = widget.toolTip()
        tail = "Shortcut: " + keys
        widget.setToolTip(f"{tip}\n\n{tail}" if tip else tail)

    def _bind_pan(self, sequence, fx: float, fy: float) -> None:
        """Pan by ``(fx, fy)`` of the view on a key, while the canvas has focus."""
        shortcut = QShortcut(QKeySequence(sequence), self.canvas,
                             activated=lambda: self._pan_by(fx, fy))
        shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)

    def _pan_by(self, fx: float, fy: float) -> None:
        """Pan the map by a fraction of its visible span."""
        (x0, x1), (y0, y1) = self.ax.get_xlim(), self.ax.get_ylim()
        dx, dy = (x1 - x0) * fx, (y1 - y0) * fy
        self.ax.set_xlim(x0 + dx, x1 + dx)
        self.ax.set_ylim(y0 + dy, y1 + dy)
        self.canvas.draw_idle()

    @property
    def busy(self) -> bool:
        """Whether a worker is running, which must not be destroyed."""
        return self._thread is not None

    def pin_project(self, output_dir, borders_dir,
                    background_file=None) -> None:
        """
        Hand the inputs and the output folders to a host window.

        The host adds the regions and the DEM, so the buttons that would add
        others are hidden, keys and all. Process All writes to ``output_dir``
        with no dialog, and the other saves start there.  The picture behind
        the map is read from ``background_file``, and kept there.
        """
        self._output_dir = Path(output_dir)
        self._saved_borders_dir = Path(borders_dir)
        self._update_output_button()
        self.grp_dem.hide()
        self.grp_regions.hide()
        if background_file is not None:
            self._background_file = Path(background_file)
            self._reopen_background()

    def _update_title(self) -> None:
        name = self.raster_path.name if self.raster_path else "(no file)"
        self.setWindowTitle(f"Terrain Editor — {name}")

    # -- stage 1: regions ---------------------------------------------------
    def add_regions_dialog(self, role: str) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, f"Add {role} regions", self._regions_dir(), GEOJSON_FILTER)
        if paths:
            self.add_regions([Path(p) for p in paths], role)

    @staticmethod
    def _regions_dir() -> str:
        """Where cleaned provinces land -- the right input (FR-4.3)."""
        out = Path(__file__).resolve().parent / _cfg("paths.provinces_out")
        return str(out if out.is_dir() else Path.cwd())

    def add_regions(self, paths, role: str) -> list:
        """
        Read each file as one ``role`` region; returns the names added.

        Re-adding a name replaces it, in whichever role it now arrives, so a
        region cannot be both printed and context (FR-1.8).  A file that will
        not read is reported and skipped rather than failing the batch.
        """
        assert role in ROLES
        added, failures = [], []
        for path in paths:
            path = Path(path)
            try:
                geom, source_crs = load_region(path, self.work_crs)
            except Exception as exc:
                log.exception("%s not read", path)
                failures.append(f"{path.name}: {exc}")
                continue
            name = path.stem
            self.targets.pop(name, None)
            self.surrounding.pop(name, None)
            (self.targets if role == "target" else self.surrounding)[name] = geom
            self.region_paths[name] = path
            self.region_crs[name] = source_crs
            added.append(name)
        if failures:
            QMessageBox.warning(self, "Some regions were not added",
                                "\n".join(failures))
        if added:
            self._regions_changed()
        return added

    def remove_selected_region(self) -> None:
        item = self.region_list.currentItem()
        if item is not None:
            self.remove_region(item.data(Qt.UserRole))

    def remove_region(self, name: str) -> None:
        if self.targets.pop(name, None) is None \
                and self.surrounding.pop(name, None) is None:
            return
        self.region_paths.pop(name, None)
        self.region_crs.pop(name, None)
        self._regions_changed()

    def _regions_changed(self) -> None:
        """Any region added or removed: stage 2 and all of stage 3 go stale."""
        self._outline_cache.clear()
        self.borders = None
        self._invalidate_bar()
        self._refresh_region_list()
        self._refresh_provinces()
        self._update_border_controls()
        self.border_report.setText(self._regions_text())
        self._draw_map()

    def _refresh_region_list(self) -> None:
        self.region_list.clear()
        for role, regions in zip(ROLES, (self.targets, self.surrounding)):
            for name, geom in regions.items():
                self.region_list.addItem(
                    f"{name} — {role}, {_vertex_count(geom):,} vertices")
                self.region_list.item(self.region_list.count() - 1) \
                    .setData(Qt.UserRole, name)

    def _regions_text(self) -> str:
        if not self.targets:
            return "Add provinces on the Import tab."
        names = list(self.targets)
        geoms = list(self.targets.values())
        pairs, lonely = 0, []
        for i, name in enumerate(names):
            touches = False
            for j, other in enumerate(geoms):
                if i != j and geoms[i].intersects(other):
                    touches = True
                    pairs += j > i
            if not touches and not any(geoms[i].intersects(g)
                                       for g in self.surrounding.values()):
                lonely.append(name)
        text = (f"{len(names)} province(s) to print, {len(self.surrounding)} "
                f"surrounding; {pairs} printed pair(s) share a border.")
        if lonely:
            # Legitimate (an island), but it gets no seam, so say so.
            text += f" Touching nothing, so no corridor: {', '.join(lonely)}."
        return text + " Set the tolerances and click ‘Define Borders’."

    # -- stage 1: the printer -------------------------------------------------
    def _printer_spins(self) -> tuple:
        return tuple(getattr(self, control)
                     for _, _, control in SAVED_PRINTER_SETTINGS)

    def _printer_values(self) -> dict:
        return {field: getattr(self, control).value()
                for field, _, control in SAVED_PRINTER_SETTINGS}

    def _on_printer(self, *_) -> None:
        """The printer changed: hold the defined borders against the new one.
        Nothing moves, so there is nothing to define again or to undo."""
        if self.borders is None:
            return
        old = self.borders.settings
        new = replace(old, **self._printer_values())
        if new == old:
            return
        self.borders.settings = new
        if (new.bed_mm, new.bed_margin_mm) != (old.bed_mm, old.bed_margin_mm):
            self._invalidate_bar()        # which of its pieces are red
        self._update_border_controls()
        self.border_report.setText(self._borders_text())
        self.status.setText(f"Border bar on this printer: "
                            f"{self._pieces_text()}.{self._faults_text()}")
        if self._showing_borders():
            self._draw_borders()

    # -- stage 2: the picture behind the map ----------------------------------
    def _background_spins(self) -> tuple:
        return (self.land_spin, self.background_size_spin,
                self.background_right_spin, self.background_up_spin)

    def choose_background(self) -> None:
        start = (self.background.path.parent if self.background is not None
                 else self._background_file.parent
                 if self._background_file is not None else Path.cwd())
        path, _ = QFileDialog.getOpenFileName(
            self, "Import a background picture", str(start), PICTURE_FILTER)
        if path:
            self.import_background(path)

    def import_background(self, path) -> bool:
        """Lay the picture at ``path`` behind the map; False if it cannot be."""
        shapes = [*self.targets.values()] or [*self.surrounding.values()]
        if not shapes:
            self.status.setText("Add provinces first: a background is placed "
                                "against them.")
            return False
        try:
            pixels, size = read_picture(path)
        except BackgroundError as exc:
            log.exception("Background not read")
            QMessageBox.warning(self, "Background not imported", str(exc))
            return False
        boxes = np.array([geom.bounds for geom in shapes])
        self._background_pixels = pixels
        self.background, placed = place_picture(
            path, size, (*boxes[:, :2].min(axis=0), *boxes[:, 2:].max(axis=0)))
        self._sync_background()
        kept = self._keep_background()
        if self._showing_borders():
            self._draw_borders()
        if kept:
            self.status.setText(f"{Path(path).name} is behind the map, " + (
                "placed by its world file." if placed else
                "fitted round the provinces. Move it with Size, Right and Up."))
        return True

    def _reopen_background(self) -> None:
        """Pick up the picture the project keeps, if it is still there."""
        self.background = load_background(self._background_file)
        self._background_pixels = None
        if self.background is not None:
            try:
                self._background_pixels, _ = read_picture(self.background.path)
            except BackgroundError as exc:      # its place is kept for later
                log.warning("Background not shown: %s", exc)
                self.btn_background_show.setToolTip(
                    f"Not shown. {exc}\n\nShortcut: H")
        self._sync_background()

    def remove_background(self) -> None:
        self.background = self._background_pixels = None
        self._sync_background()
        if self._keep_background():
            self.status.setText("Took the picture off the map.")
        if self._showing_borders():
            self._draw_borders()

    def _keep_background(self) -> bool:
        """Write the picture's place to the project; False if that failed."""
        if self._background_file is not None:
            try:
                save_background(self._background_file, self.background)
            except OSError as exc:
                log.exception("Background not kept")
                self.status.setText("The background was not saved in the "
                                    f"project: {exc}")
                return False
        return True

    def _sync_background(self) -> None:
        """Set the controls to the picture there is, without them answering."""
        there = self.background
        shown = there or Background(Path(), (0, 0, 1, 1), show=False)
        self.btn_background_clear.setEnabled(there is not None)
        controls = (self.btn_background_show, *self._background_spins())
        for control, value in zip(controls, (
                shown.show, shown.land, shown.size, shown.right_km,
                shown.up_km)):
            control.blockSignals(True)
            (control.setChecked if control is self.btn_background_show
             else control.setValue)(value)
            control.blockSignals(False)
            control.setEnabled(self._background_pixels is not None)

    def _on_background_controls(self, *_) -> None:
        if self.background is None:
            return
        self.background = replace(
            self.background, show=self.btn_background_show.isChecked(),
            land=self.land_spin.value(), size=self.background_size_spin.value(),
            right_km=self.background_right_spin.value(),
            up_km=self.background_up_spin.value())
        self._keep_background()
        if self._showing_borders():
            self._draw_borders()

    def _draw_background(self) -> float:
        """Lay the picture under the map; returns the land's opacity over it."""
        if (self.background is None or self._background_pixels is None
                or not self.background.show):
            return 1.0
        ax = self.ax
        image = ax.imshow(self._background_pixels, zorder=0, origin="upper",
                          extent=self.background.extent)
        # Not counted into the map's extent, so a big picture cannot shrink
        # the map: the provinces alone say what the full view is.
        image.sticky_edges.x.clear()
        image.sticky_edges.y.clear()
        ax.dataLim.set_points(Bbox.null().get_points())
        ax.ignore_existing_data_limits = True
        return self.background.land / 100

    # -- stage 2: borders ---------------------------------------------------
    def border_settings(self) -> BorderSettings:
        return load_border_settings(
            *settings_files(),
            coast_tol_mm=self.coast_spin.value(),
            internal_tol_mm=self.internal_spin.value(),
            min_segment_mm=self.min_seg_spin.value(),
            min_angle_deg=self.min_angle_spin.value(),
            width_mm=self.width_spin.value(),
            enclave_mm2=self.enclave_spin.value(),
            bridge_gap_ratio=self.bridge_spin.value(),
            gap_fill_mm=self.gap_fill_spin.value(),
            connectors=self.chk_connectors.isChecked(),
            lobe_spacing_mm=self.spacing_spin.value(),
            **self._shape_values(), **self._printer_values())

    def define(self) -> None:
        """Run the Borders stage off the UI thread."""
        if self._thread is not None or not self.targets:
            return
        self._set_busy(True)
        self.border_report.setText("Simplifying, carving the corridor, "
                                   "placing connectors …")
        if self.carried is not None:
            self._launch(CallWorker(redefine_borders, dict(self.targets),
                                    dict(self.surrounding),
                                    self.border_settings(), self.carried,
                                    self.work_crs),
                         self._on_carried)
            return
        self._launch(CallWorker(define_borders, dict(self.targets),
                                dict(self.surrounding),
                                self.border_settings(), self.work_crs),
                     self._on_borders)

    def redefine_from(self, old: BorderDefinition) -> None:
        """Define the borders on the provinces as they are now, with the
        settings of ``old`` and the work done on it by hand put back.  Should
        that fail, ``old`` waits for the next Define."""
        self._show_settings(old.settings)
        self.carried = old
        self.tabs.setCurrentIndex(1)
        self.define()

    def _on_carried(self, result) -> None:
        self._teardown_thread()
        self._set_busy(False)
        definition, report = result
        self.apply_borders(definition)
        self.status.setText(report.text())

    def _on_borders(self, definition) -> None:
        self._teardown_thread()
        self._set_busy(False)
        # The bridges were drawn by hand: they outlast Define, as long as
        # each still joins something.
        old = self.borders.bridges if self.borders is not None \
            else self._kept_bridges
        definition.bridges = [b for b in old if bridge_shape(
            definition, b.line, b.width_mm)[0] is not None]
        lost = len(old) - len(definition.bridges)
        self.apply_borders(definition)
        if lost:
            self.status.setText(
                f"{self.status.text()} {lost} bridge(s) dropped: they no "
                "longer join two provinces.".strip())

    def apply_borders(self, definition: BorderDefinition) -> None:
        """Adopt a border definition: report it, draw it, hand it to stage 3."""
        self.borders = definition
        self._selected = None
        self._selected_split = None
        self._selected_bridge = None
        self._bridge_points = []
        self._kept_bridges = []
        self.carried = None
        self._lobe_undo.clear()
        self._lobe_redo.clear()
        self._invalidate_bar()
        self._update_border_controls()
        self.border_report.setText(self._borders_text())
        # The selected province is now the trimmed one, so the crop and the
        # solid describe land that is no longer the province.
        self._select_province(self.province_combo.currentText())
        if self._showing_borders():
            self._draw_borders()

    def _borders_text(self) -> str:
        d = self.borders
        if d.loaded_from:
            # What Define measured on the way is not saved, so there is no
            # vertex count or seam report to give -- only where they came from.
            text = (f"Loaded from {d.loaded_from}: {len(d.targets)} "
                    "province(s).")
        else:
            text = self._define_text()
        return self._corridor_text(text)

    def _define_text(self) -> str:
        """What Define measured: simplification, seams, overlaps."""
        d = self.borders
        text = (f"{len(d.simplified)} regions: {d.vertices_before:,} → "
                f"{d.vertices_after:,} vertices. Seams: {d.short_segments} "
                f"run(s) under {d.nozzle_mm:.2f} mm, {d.spikes} "
                f"spike(s) under {_cfg('seam.spike_angle_deg'):.0f}°. "
                + (f"{d.overlap_mm2:.2f} mm² claimed by two provinces, handed "
                   "back to the one that held it." if d.overlap_mm2 > 1e-4
                   else "No overlap."))
        return text

    def _corridor_text(self, text: str) -> str:
        """The corridor and its connectors, after ``text``."""
        d = self.borders
        s = d.settings
        if d.border is None:
            text += " No corridor: the provinces touch nothing."
        else:
            text += (f" Bar in {self._pieces_text()} "
                     f"({len(d.splits)} split(s)"
                     f"{self._bridges_text()}).")
            text += f" Corridor {s.width_mm:.2f} mm"
            if d.enclaves:
                text += (f", {d.enclaves} enclave(s) "
                         f"({d.enclaves_mm2:.2f} mm²) added to it")
            if d.filled_mm2:
                text += f", {d.filled_mm2:.2f} mm² of narrow water filled"
            if s.connectors:
                text += f", {len(d.lobes)} connector(s)"
                bad = sum(1 for code in d.faults() if code)
                if bad:
                    text += f", {bad} invalid (red)"
                if d.lobes_edited:
                    text += " (edited by hand)"
                elif d.lobes_dropped:
                    why = ", ".join(f"{n} {FAULT_COUNTS[code]}" for code, n
                                    in d.drop_reasons.items())
                    text += f" ({d.lobes_dropped} dropped: {why})"
            text += "."
        if d.groups:
            text += f" {self._groups_text().capitalize()}."
        return text + " Save them, or build the STLs on tab 3."

    def _invalidate_borders(self) -> None:
        """A stage-2 setting changed: the definition and everything built from
        it describe borders that are no longer asked for."""
        if self.borders is None and self.bar is None:
            return
        if self.borders is not None:
            self._kept_bridges = list(self.borders.bridges)
        self.borders = None
        self._bridge_points = []
        self._lobe_undo.clear()
        self._lobe_redo.clear()
        self._invalidate_bar()
        self._update_border_controls()
        self.border_report.setText(self._regions_text())
        self._select_province(self.province_combo.currentText())
        if self._showing_borders():
            self._draw_borders()

    def _update_border_controls(self) -> None:
        busy = self._thread is not None
        self.tabs.setTabEnabled(1, bool(self.targets))
        self.btn_define.setEnabled(bool(self.targets) and not busy)
        self.btn_save_borders.setEnabled(self.borders is not None and not busy)
        self.btn_load_borders.setEnabled(bool(self.targets) and not busy)
        self.btn_build_bar.setEnabled(
            self.borders is not None and self.borders.border is not None
            and not busy)
        self.btn_save_bar.setEnabled(self.bar is not None and not busy)
        self.btn_print_all.setEnabled(self.raster_path is not None
                                      and bool(self.targets) and not busy)
        self._update_output_button()
        editable = self.connectors_editable() and not busy
        self.btn_edit_lobes.setEnabled(editable)
        if not self.connectors_editable() and self.btn_edit_lobes.isChecked():
            self.btn_edit_lobes.setChecked(False)
        splittable = self.splits_editable() and not busy
        self.btn_edit_splits.setEnabled(splittable)
        self.btn_auto_split.setEnabled(splittable)
        if not self.splits_editable() and self.btn_edit_splits.isChecked():
            self.btn_edit_splits.setChecked(False)
        if self._selected_split is not None and (
                self.borders is None
                or self._selected_split >= len(self.borders.splits)):
            self._selected_split = None
        self.btn_remove_split.setEnabled(
            splittable and self._selected_split is not None)
        self.btn_pick_pieces.setEnabled(splittable)
        if not self.splits_editable() and self.btn_pick_pieces.isChecked():
            self.btn_pick_pieces.setChecked(False)
        bridgeable = self.borders is not None and not busy
        self.btn_draw_bridge.setEnabled(bridgeable)
        if self.borders is None and self.btn_draw_bridge.isChecked():
            self.btn_draw_bridge.setChecked(False)
        if self._selected_bridge is not None and (
                self.borders is None
                or self._selected_bridge >= len(self.borders.bridges)):
            self._selected_bridge = None
        self.btn_remove_bridge.setEnabled(
            bridgeable and self._selected_bridge is not None)
        self.lbl_pieces.setText(self._pieces_text())
        self._refresh_group_combo()
        groupable = self.borders is not None and not busy
        self.btn_group.setEnabled(groupable and len(self._ungrouped()) >= 2)
        self.btn_ungroup.setEnabled(groupable
                                    and self.group_combo.count() > 0)
        editable = editable or splittable or bridgeable
        self.btn_lobe_undo.setEnabled(editable and bool(self._lobe_undo))
        if hasattr(self, "sel_angle_spin"):
            self._sync_selected()
        self.btn_lobe_redo.setEnabled(editable and bool(self._lobe_redo))
        # Buffer grows the cut outward, and outward is the corridor.
        if self.borders is not None:
            self.buf_spin.blockSignals(True)
            self.buf_spin.setValue(0.0)
            self.buf_spin.blockSignals(False)
        self.buf_spin.setEnabled(self.borders is None and not busy)
        self.state_changed.emit()

    def save_borders(self) -> None:
        if self.borders is None:
            return
        folder = QFileDialog.getExistingDirectory(
            self, "Save borders into folder", self._borders_dir())
        if not folder:
            return
        try:
            written = self.write_borders(Path(folder))
        except Exception as exc:
            log.exception("Save failed")
            QMessageBox.critical(self, "Save failed", str(exc))
            return
        self.status.setText(f"Saved {len(written)} file(s) to {folder}.")

    def write_borders(self, folder: Path) -> list:
        """Save Borders' files: see :func:`LIB_border_plan.write_borders`."""
        return write_borders(self.borders, folder)

    def load_borders(self) -> None:
        """Reload a folder Save Borders wrote, hand edits and all."""
        if self._thread is not None:
            return
        folder = QFileDialog.getExistingDirectory(
            self, "Load borders from folder", self._borders_dir())
        if not folder:
            return
        try:
            definition = read_borders(Path(folder), self.border_settings(),
                                      self.work_crs)
        except Exception as exc:
            log.exception("Load failed")
            QMessageBox.critical(self, "Load failed", str(exc))
            return
        if not self.adopt_borders(definition):
            return
        self.status.setText(
            f"Loaded {len(definition.targets)} province(s) and "
            f"{len(definition.lobes)} connector(s) from {Path(folder).name}."
            f"{self._faults_text()}")

    def adopt_borders(self, definition) -> bool:
        """Make a loaded definition the one on screen, settings and all.

        Its provinces must be the ones imported: a border carved for other
        provinces would key into land that is not on the table.
        """
        missing = sorted(set(definition.targets) - set(self.targets))
        if missing:
            self.status.setText(
                "Borders not loaded: add these provinces on the Import tab "
                f"first -- {', '.join(missing)}.")
            return False
        self._show_settings(definition.settings)
        # Everything outside the definition comes from the window: the
        # surrounding regions are drawn as context, as Define draws them.
        for name, geom in self.surrounding.items():
            definition.simplified.setdefault(name, geom)
        self.apply_borders(definition)
        return True

    def _show_settings(self, s: BorderSettings) -> None:
        """Set the Borders controls to ``s`` without reading it as a change:
        a change would discard the definition ``s`` belongs to."""
        for widget, value in ((self.coast_spin, s.coast_tol_mm),
                              (self.internal_spin, s.internal_tol_mm),
                              (self.min_seg_spin, s.min_segment_mm),
                              (self.min_angle_spin, s.min_angle_deg),
                              (self.width_spin, s.width_mm),
                              (self.enclave_spin, s.enclave_mm2),
                              (self.bridge_spin, s.bridge_gap_ratio),
                              (self.gap_fill_spin, s.gap_fill_mm),
                              (self.spacing_spin, s.lobe_spacing_mm),
                              *zip(self._shape_spins(),
                                   (getattr(s, f) for f in SHAPE_FIELDS))):
            widget.blockSignals(True)
            widget.setValue(value)
            widget.blockSignals(False)
        self.chk_connectors.blockSignals(True)
        self.chk_connectors.setChecked(s.connectors)
        self.chk_connectors.blockSignals(False)

    # -- stage 3: which province --------------------------------------------
    def _refresh_provinces(self) -> None:
        """Rebuild the Province combo, keeping the selection where it can."""
        current = self.province_combo.currentText()
        self.province_combo.blockSignals(True)
        self.province_combo.clear()
        self.province_combo.addItems(list(self.targets))
        if current in self.targets:
            self.province_combo.setCurrentText(current)
        self.province_combo.blockSignals(False)
        self._select_province(self.province_combo.currentText())

    def province_geom(self, name: str):
        """What stage 3 cuts to: the trimmed province once borders exist."""
        if self.borders is not None and name in self.borders.targets:
            return self.borders.targets[name]
        return self.targets.get(name)

    def _select_province(self, name: str) -> None:
        """Make ``name`` the boundary the crop and the solid are cut to."""
        geom = self.province_geom(name) if name else None
        if geom is not None:
            self.boundary = gpd.GeoDataFrame(geometry=[geom],
                                             crs=self.work_crs)
            self.boundary_path = self.region_paths.get(name)
            self._boundary_is_region = True
        elif self._boundary_is_region:
            # The province it came from is gone. A boundary set some other way
            # is left alone -- nothing on this tab put it there.
            self.boundary = None
            self.boundary_path = None
            self._boundary_is_region = False
        self._update_border_controls()
        self._invalidate_raster()

    def province_lobes(self) -> list:
        """The lobes the selected province's pockets key into, if asked for."""
        if self.borders is None or not self.chk_pockets.isChecked():
            return []
        return self.borders.province_lobes(self.province_combo.currentText())

    # -- stage 3: the border bar --------------------------------------------
    def border_problems(self) -> list:
        """What has to be put right in the borders before they can be built
        and printed, a sentence each."""
        d = self.borders
        if d is None:
            return ["Press Define."]
        found = []
        bad = self._invalid_lobes(d.kept_lobes())
        if bad:
            found.append(f"{bad} connector(s) are invalid (red): move, turn, "
                         "resize or delete them.")
        big = len(d.too_big())
        if big:
            found.append(f"{big} border piece(s) are too big for the bed "
                         "(red): press Auto Split, or add splits by hand.")
        big = [d.groups[i].name for i in d.group_too_big()]
        if big:
            found.append(f"Too big for the bed: {', '.join(big)}. Take a "
                         "province out of the group.")
        return found

    def _invalid_lobes(self, lobes) -> int:
        """How many of ``lobes`` are red."""
        faults = dict(zip(map(id, self.borders.lobes), self.borders.faults()))
        return sum(1 for lobe in lobes if faults.get(id(lobe)))

    def build_border_bar(self) -> None:
        if self._thread is not None or self.borders is None:
            return
        bad = self._invalid_lobes(self.borders.kept_lobes())
        if bad:
            self.status.setText(
                f"Border bar not built: {bad} connector(s) are invalid (red). "
                "Move, turn, resize or delete them on the Borders tab first.")
            return
        self._set_busy(True)
        if self.raster_path is None:
            self.status.setText("Extruding the border and splitting it to the "
                                "bed …")
            self._launch(CallWorker(build_bar, self.borders), self._on_bar)
            return
        self.status.setText("Draping the border over the DEM, extruding it "
                            "and splitting it to the bed …")
        self._launch(CallWorker(build_draped_bar, self.borders,
                                str(self.raster_path), self._bar_warp(),
                                self._terrain_params(),
                                str(self._tempdir / "border_surface.tif")),
                     self._on_bar)

    def show_output_state(self, text: str, tip: str) -> None:
        """Say on the STL tab how the pieces already built stand."""
        self.lbl_output.setText(text)
        self.lbl_output.setToolTip(tip)
        self.grp_output.show()

    def build_settings(self) -> dict:
        """The settings of a Process All that shape what comes out."""
        return dict(
            dst_crs=self.target_crs() or self.work_crs,
            res_m=None if self.chk_res_auto.isChecked()
            else self.res_spin.value(),
            crop=self.chk_crop.isChecked(),
            all_touched=self.chk_touched.isChecked(),
            resampling=self.resample_combo.currentText(),
            terrain=self._terrain_params(), cut=self.chk_cut.isChecked(),
            pockets=self.chk_pockets.isChecked(),
            bar_res_m=self.bar_res_spin.value())

    def print_all_request(self, folder) -> dict:
        """What Process All runs: every province, cut to its trimmed shape
        once borders exist, with this tab's settings -- the arguments to
        ``LIB_print_all.print_all``."""
        names = list(self.borders.targets) if self.borders is not None \
            else list(self.targets)
        return dict(
            raster_path=str(self.raster_path), out_dir=Path(folder),
            provinces={name: self.province_geom(name) for name in names},
            work_dir=self._tempdir / "print_all", definition=self.borders,
            work_crs=self.work_crs, cache_mb=int(self.cache_spin.value()),
            bar=self.borders is not None, **self.build_settings(),
            bambu_settings=self._bambu_settings(),
            single_3mf=self.chk_single.isChecked(), title=self.map_title,
            config=_config(self.work_crs))

    def process_all(self) -> None:
        """Ask where, then build every province and the bar there."""
        if self._thread is not None:
            return
        if self.raster_path is None or not self.targets:
            self.status.setText("Process All needs a DEM and the provinces: "
                                "import them on the Import tab.")
            return
        if self.borders is not None:
            bad = self._invalid_lobes(self.borders.kept_lobes())
            if bad:
                self.status.setText(
                    f"Nothing processed: {bad} connector(s) are invalid "
                    "(red). Fix them on the Borders tab first.")
                return
        if self.chk_single.isChecked() and self._bambu_settings() is None:
            self.status.setText(
                "Nothing processed: Also one 3MF needs a project saved in "
                "Bambu Studio, for its printer and filaments. Pick one with "
                "Bambu Settings … on the Borders tab, or untick it.")
            return
        folder = self._output_dir or QFileDialog.getExistingDirectory(
            self, "Process all into folder", self._save_dir())
        if not folder:
            return
        request = self.print_all_request(folder)
        there = outputs(folder, request["provinces"])
        if there and QMessageBox.question(
                self, "Replace files?",
                f"{len(there)} file(s) in {Path(folder).name} will be "
                "replaced -- province STLs and frames, and the border "
                "pieces, group models and single 3MF there. Go on?") \
                != QMessageBox.StandardButton.Yes:
            return
        self.start_print_all(request)

    def output_folder(self) -> Path:
        """Where the pieces are: the project's folder, or else the one
        Process All last wrote to, or would start in."""
        return self._output_dir or self._printed_dir or DEFAULT_SAVE_DIR

    def _update_output_button(self) -> None:
        """Open Output Folder is live once there is a piece to find there."""
        self._output_timer.start()
        folder = self.output_folder()
        self.btn_open_output.setEnabled(any(
            next(folder.glob(kind), None) for kind in ("*.stl", "*.3mf")))

    def open_output_folder(self) -> None:
        """Show the output folder in the desktop's file browser."""
        folder = self.output_folder()
        if not folder.is_dir():              # deleted since the button lit
            self._update_output_button()
            self.status.setText(f"{folder} is no longer there.")
        elif not QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
            self.status.setText(f"Could not open {folder}.")

    def start_print_all(self, request: dict) -> None:
        """Run ``request`` off the UI thread, the progress bar counting."""
        self._printed_dir = Path(request["out_dir"])
        self._set_busy(True)
        self.progress.setRange(0, max(1, len(request["provinces"])
                                      + (1 if request["bar"] else 0)
                                      + bool(request.get("single_3mf"))))
        self.status.setText(f"Processing {len(request['provinces'])} "
                            "province(s) …")
        worker = PrintAllWorker(request)
        worker.progress.connect(self._on_print_progress)
        self._launch(worker, self._on_printed_all)

    def _on_print_progress(self, step: int, total: int, text: str) -> None:
        self.progress.setRange(0, max(total, 1))
        self.progress.setValue(step)
        if step < total:
            self.status.setText(f"Processing {step + 1} of {total}: {text} …")

    def _on_printed_all(self, report) -> None:
        self._teardown_thread()
        self._set_busy(False)
        self.printed.emit(report)
        text = self._print_all_text(report)
        loose = sum(self.borders.straddle_flags()) if self.borders else 0
        if loose:
            text += (f" {loose} seam(s) between members of a group printed "
                     "loose: split them off on the Borders tab to fuse them.")
        self.status.setText(text)

    @staticmethod
    def _print_all_text(report) -> str:
        made = [p for p in report.provinces if p.path is not None]
        models = [g for g in report.groups if g.path is not None]
        text = (f"Processed in {report.seconds:.0f} s: {len(made)} "
                f"province STL(s)")
        if report.bar_paths:
            text += f", {len(report.bar_paths)} border piece(s)"
        if models:
            text += f", {len(models)} group model(s)"
        text += "."
        big = [p.name for p in made if not p.bed_fits]
        if big:
            text += f" Too big for the bed as one STL: {', '.join(big)}."
        if report.bar_too_big:
            text += (f" {report.bar_too_big} border piece(s) too big for "
                     "the bed -- press Auto Split on the Borders tab.")
        everything = report.everything
        if everything is not None and everything.error:
            text += f" The single 3MF FAILED: {everything.error}."
        elif everything is not None:
            text += (f" {everything.path.name}: {everything.plates} plates, "
                     f"the provinces in {everything.colours} colours"
                     + (", one of them the border bar's too." if
                        everything.bar_shares else "."))
            if not everything.generic:
                text += (" Its filaments are your Bambu Studio project's: no "
                         "Generic PLA for its printer was found here.")
            for name, count in everything.parted.items():
                text += (f" {name} is on {count} plates there, parted "
                         "between its islands.")
            if everything.too_big:
                text += (" Still sticking out over a plate there: "
                         f"{', '.join(everything.too_big)}.")
        for p in report.failed:
            text += f" {p.name} FAILED: {p.error}"
        if report.bar_error:
            text += f" Border bar FAILED: {report.bar_error}"
        for group in report.groups:
            if group.error:
                text += f" Group {group.name} FAILED: {group.error}"
            elif not group.bed_fits:
                text += f" Group {group.name} is too big for the bed."
        if models and not all(g.filaments for g in models):
            text += (" The group models load on one filament: pick a Bambu "
                     "Studio project with Bambu Settings … to keep a "
                     "filament per province.")
        if report.cancelled:
            text += " Stopped before the end."
        if report.set_aside:
            text += (f" {len(report.set_aside)} file(s) from earlier runs "
                     f"were not replaced: they are in {PREVIOUS_DIR}, and may "
                     "not fit these pieces.")
        return text

    def _bambu_settings(self):
        """The Bambu Studio settings a print group borrows
        (``print.bambu_project``), or None -- none set, none readable, or
        neither a group nor the single 3MF to write."""
        if not self.chk_single.isChecked() and (
                self.borders is None or not self.borders.groups):
            return None
        path = _cfg("print.bambu_project")
        if not path:
            return None
        try:
            return read_project_settings(path)
        except (OSError, ValueError) as exc:
            log.warning(
                "print.bambu_project not read: %s", exc)
            return None

    def choose_bambu_project(self) -> None:
        """Ask for the Bambu Studio project print groups borrow from."""
        start = _cfg("print.bambu_project") or self._save_dir()
        path, _ = QFileDialog.getOpenFileName(
            self, "A project saved in Bambu Studio", start, BAMBU_FILTER)
        if path:
            self.set_bambu_project(path)

    def set_bambu_project(self, path) -> bool:
        """Make ``path`` the project print groups borrow their settings
        from, kept in this desk's settings; False if it holds none."""
        try:
            settings = read_project_settings(path)
        except (OSError, ValueError) as exc:
            self.status.setText(f"Bambu Settings not changed: {exc}")
            return False
        update_local("print.bambu_project", str(path))
        printer = settings.get("printer_settings_id") or "its printer"
        self.status.setText(
            f"Print groups borrow {Path(path).name}'s settings: {printer}, "
            f"{len(settings['filament_colour'])} filament(s).")
        return True

    def _bar_warp(self) -> ReprojectParams:
        """The warp the bar's surface is read through: the bar's own
        resolution, and the crop's resampling."""
        return ReprojectParams(
            dst_res_m=self.bar_res_spin.value(),
            resampling=Resampling[self.resample_combo.currentText()],
            gdal_cache_mb=int(self.cache_spin.value()))

    def _on_bar(self, bar) -> None:
        self._teardown_thread()
        self._set_busy(False)
        self.apply_bar(bar)

    def apply_bar(self, bar: BarResult) -> None:
        self.bar = bar
        self._update_border_controls()
        w, h, d = bar.mesh.extents
        top = (f"top draped over the terrain, up to {d:.1f} mm"
               if bar.draped else
               f"flat {d:.1f} mm top -- import a DEM to drape it")
        text = (f"Border bar {w:.0f} x {h:.0f} mm, {top}, {bar.lobes} "
                f"connector(s), in {len(bar.pieces)} piece(s) as planned")
        if bar.groups:
            text += (f", and the pieces fused into {len(bar.groups)} print "
                     "group(s) (teal)")
        text += "."
        if bar.too_big:
            text += (f" {bar.too_big} piece(s) will not fit the bed: add "
                     "splits on the Borders tab (Edit Splits).")
        if bar.lobes_cut:
            # Splits refuse connectors, and a connector on one is red and
            # stops the build -- but never let it pass quietly.
            text += f" WARNING: {bar.lobes_cut} connector(s) cut by a split."
        self.status.setText(text)
        if self.show_combo.currentText() == SHOW_CHOICES[0]:
            self.show_combo.setCurrentText(SHOW_CHOICES[1])
        else:
            self._refresh_3d()

    def _invalidate_bar(self) -> None:
        self.bar = None
        if hasattr(self, "btn_save_bar"):
            self._update_border_controls()
            self._refresh_3d()

    def save_border_pieces(self) -> None:
        if self.bar is None:
            return
        folder = QFileDialog.getExistingDirectory(
            self, "Save border pieces into folder", self._save_dir())
        if not folder:
            return
        try:
            for piece, name in zip(self.bar.pieces, self.bar.file_names()):
                piece.export(str(Path(folder) / name))
        except Exception as exc:
            log.exception("Save failed")
            QMessageBox.critical(self, "Save failed", str(exc))
            return
        self.status.setText(f"Saved {len(self.bar.pieces)} border piece(s) "
                            f"to {folder}.")
        self._update_output_button()

    # -- stage 2: editing connectors by hand ---------------------------------
    def connectors_editable(self) -> bool:
        d = self.borders
        return (d is not None and d.border is not None
                and d.settings.connectors)

    def _editing(self) -> bool:
        return (self.btn_edit_lobes.isChecked() and self._showing_borders()
                and self._thread is None and self.connectors_editable())

    def splits_editable(self) -> bool:
        return self.borders is not None and self.borders.border is not None

    def _editing_splits(self) -> bool:
        return (self.btn_edit_splits.isChecked() and self._showing_borders()
                and self._thread is None and self.splits_editable())

    def _editing_pieces(self) -> bool:
        return (self.btn_pick_pieces.isChecked() and self._showing_borders()
                and self._thread is None and self.splits_editable())

    def _on_pieces_toggled(self, on: bool) -> None:
        if not on:
            return
        # One tool on the map at a time.
        self.btn_edit_lobes.setChecked(False)
        self.btn_edit_splits.setChecked(False)
        self.btn_draw_bridge.setChecked(False)
        mode = str(self.mpl_toolbar.mode)
        if "pan" in mode:
            self.mpl_toolbar.pan()
        elif "zoom" in mode:
            self.mpl_toolbar.zoom()
        self.status.setText(
            "Picking pieces: click a piece of bar to take it out, click it "
            f"again to put it back. {self._pieces_text()}.")

    def piece_at(self, x: float, y: float) -> int | None:
        """The index of the piece of bar under (x, y), or None."""
        if self.borders is None:
            return None
        point = Point(x, y)
        reach = self._pick_distance()
        best = min(((piece.distance(point), i)
                    for i, piece in enumerate(self.borders.pieces())),
                   default=None)
        return best[1] if best is not None and best[0] <= reach else None

    def toggle_piece(self, x: float, y: float) -> bool:
        """Take the piece under (x, y) out of the bar, or put it back, as one
        undoable step."""
        index = self.piece_at(x, y)
        if index is None:
            self.status.setText("Click a piece of the bar to take it out or "
                                "put it back.")
            return False
        piece = self.borders.pieces()[index]
        removed = list(self.borders.removed)
        if self.borders.removed_flags()[index]:
            removed = [p for p in removed if not piece.covers(p)]
            message = "Put a piece back in the bar."
        else:
            removed.append(piece.representative_point())
            message = "Took a piece out of the bar."
        self._lobe_undo.append(self._snapshot())
        self._lobe_redo.clear()
        self.borders.removed = removed
        self.borders.lobes_edited = True
        self._set_lobes(self.borders.lobes, message)
        return True

    def _on_splits_toggled(self, on: bool) -> None:
        if on:
            # One tool on the map at a time: a click is a split or a
            # connector, never both.
            self.btn_edit_lobes.setChecked(False)
            self.btn_pick_pieces.setChecked(False)
            self.btn_draw_bridge.setChecked(False)
            mode = str(self.mpl_toolbar.mode)
            if "pan" in mode:
                self.mpl_toolbar.pan()
            elif "zoom" in mode:
                self.mpl_toolbar.zoom()
            self.status.setText(
                "Editing splits: click the corridor to cut the bar there, "
                f"click a split to select it, then Remove. "
                f"{self._pieces_text()}.")
        elif self._selected_split is not None:
            self.select_split(None)

    def split_near(self, x: float, y: float) -> int | None:
        """The index of the split under (x, y), nearest first."""
        if self.borders is None or not self.borders.splits:
            return None
        point = Point(x, y)
        dist, index = min((cut.distance(point), i)
                          for i, cut in enumerate(self.borders.splits))
        return index if dist <= self._pick_distance() else None

    def click_splits(self, x: float, y: float) -> None:
        """A click with Edit Splits on: select the split under it, or put a
        new one across the corridor there."""
        index = self.split_near(x, y)
        if index is not None:
            self.select_split(index)
            return
        if self.borders.corridor().distance(Point(x, y)) \
                > self._pick_distance():
            self.status.setText("Click on the corridor to split the bar "
                                "there.")
            return
        self.add_split(x, y)

    def add_split(self, x: float, y: float) -> bool:
        cut, why = split_at(self.borders, x, y)
        if cut is None:
            self.status.setText(f"No split added: {why}")
            return False
        before = len(self.borders.pieces())
        self._commit_splits(self.borders.splits + [cut], "Added a split.",
                            selected=len(self.borders.splits))
        if len(self.borders.pieces()) == before:
            # A ring of bar -- round a province with corridor on every side
            # -- is cut but still one piece: say so, or it looks refused.
            self.status.setText(
                "Added a split. The bar runs in a ring here, right round a "
                "province: it comes apart at a second split on the ring. "
                f"{self._pieces_text()}.")
        return True

    def auto_split(self) -> None:
        """Add the splits that make every piece fit the bed, and any that
        save a plate."""
        if self._thread is not None or not self.splits_editable():
            return
        self._set_busy(True)
        self.status.setText("Finding where to split the bar …")
        self._launch(CallWorker(auto_split, self.borders,
                                self._reserved_area()), self._on_auto_split)

    def _reserved_area(self):
        """The part of the bed the printer keeps for itself, or None where no
        Bambu Studio project says."""
        settings = self._bambu_settings()
        if settings is None:
            return None
        bed = self.border_settings().bed_mm
        return reserved_area(settings, (bed, bed))

    def _on_auto_split(self, result) -> None:
        self._teardown_thread()
        self._set_busy(False)
        left = (f" {result.left} piece(s) are still too big for the bed: there "
                "is no clear place to split them. Move a connector out of the "
                "way, or split them by hand." if result.left else "")
        if not result.splits:
            self.status.setText(
                f"No splits added.{left}" if left else
                "Every border piece fits the bed already, and one more split "
                "would not save a plate: no splits added.")
            return
        saving = (f" {result.saving} of them only to save "
                  f"{'a plate' if result.saving == 1 else 'plates'}."
                  if result.saving else "")
        self._commit_splits(self.borders.splits + result.splits,
                            f"Added {len(result.splits)} split(s).{saving}"
                            f"{left}", selected=None)

    def remove_split(self) -> None:
        index = self._selected_split
        if index is None or not self.splits_editable():
            return
        splits = list(self.borders.splits)
        del splits[index]
        self._commit_splits(splits, "Removed a split.", selected=None)

    def select_split(self, index: int | None) -> None:
        if self.borders is None or index is None \
                or not 0 <= index < len(self.borders.splits):
            index = None
        self._selected_split = index
        self._update_border_controls()
        if self._showing_borders():
            self._draw_lobes()

    def _commit_splits(self, splits: list, message: str,
                       selected=_KEEP) -> None:
        """Make ``splits`` the bar's splits, as one undoable step."""
        self._lobe_undo.append(self._snapshot())
        self._lobe_redo.clear()
        self.borders.splits = list(splits)
        if selected is not _KEEP:
            self._selected_split = selected
        self.borders.lobes_edited = True
        # The connectors stay; set again so the bar, report and map follow.
        self._set_lobes(self.borders.lobes, message)

    # -- stage 2: bridges drawn by hand ---------------------------------------
    def _drawing_bridges(self) -> bool:
        return (self.btn_draw_bridge.isChecked() and self._showing_borders()
                and self._thread is None and self.borders is not None)

    def _on_bridges_toggled(self, on: bool) -> None:
        self._bridge_points = []
        if on:
            # One tool on the map at a time.
            self.btn_edit_lobes.setChecked(False)
            self.btn_edit_splits.setChecked(False)
            self.btn_pick_pieces.setChecked(False)
            mode = str(self.mpl_toolbar.mode)
            if "pan" in mode:
                self.mpl_toolbar.pan()
            elif "zoom" in mode:
                self.mpl_toolbar.zoom()
            self.status.setText(
                "Drawing a bridge: click points from one coast across the "
                "water to the other, then double-click the last point (or "
                "press Enter). Click a bridge to select it, then Remove.")
        else:
            self._selected_bridge = None
            self._update_border_controls()
        if self._showing_borders() and self.borders is not None:
            self._draw_lobes()

    def bridge_near(self, x: float, y: float) -> int | None:
        """The index of the bridge under (x, y), nearest first."""
        if self.borders is None or not self.borders.bridges:
            return None
        point = Point(x, y)
        dist, index = min(
            ((shape if shape is not None else bridge.line).distance(point), i)
            for i, (bridge, shape) in enumerate(zip(
                self.borders.bridges, self.borders.bridge_shapes())))
        return index if dist <= self._pick_distance() else None

    def click_bridges(self, x: float, y: float, finish: bool = False) -> None:
        """A click with Draw Bridge on: the first selects the bridge under
        it, if there is one; otherwise each click adds a point to the bridge
        being drawn.  A click back on the last point lays it down, and so
        does ``finish`` (a double-click) anywhere.

        So double-clicking the last point finishes the bridge whether or not
        Qt counts the two clicks as a double-click: the first click already
        lands on it.  The double-click's second half then finds no bridge
        being drawn and does nothing, rather than starting a new one."""
        if not self._bridge_points:
            if finish:
                return              # the tail of a double-click that finished
            index = self.bridge_near(x, y)
            if index is not None:
                self.select_bridge(index)
                return
        last = self._bridge_points[-1] if self._bridge_points else None
        on_last = last is not None and Point(last).distance(
            Point(x, y)) <= self._pick_distance()
        if on_last and len(self._bridge_points) >= 2:
            finish = True
        elif not on_last:
            self._bridge_points.append((x, y))
        if self._selected_bridge is not None:
            self._selected_bridge = None
            self._update_border_controls()
        if finish:
            self.finish_bridge()
            return
        self.status.setText(
            f"Bridge: {len(self._bridge_points)} point(s). Double-click the "
            "last point (or press Enter) to finish it on the far coast; Esc "
            "lets it go.")
        self._draw_lobes()

    def finish_bridge(self) -> bool:
        """Lay down the bridge drawn so far."""
        points, self._bridge_points = self._bridge_points, []
        if len(points) < 2:
            self.status.setText("A bridge needs two points or more: one on "
                                "each coast.")
            self._draw_lobes()
            return False
        return self.add_bridge(points)

    def cancel_bridge(self) -> None:
        self._bridge_points = []
        self.status.setText("Bridge let go.")
        self._draw_lobes()

    def add_bridge(self, points) -> bool:
        """Lay a bridge along ``points`` (a list of (x, y)), the corridor's
        width, as one undoable step -- or say why it cannot go there."""
        line = LineString(points)
        width = self.borders.settings.width_mm
        shape, why = bridge_shape(self.borders, line, width)
        if shape is None:
            self.status.setText(f"No bridge added: {why}")
            if self._showing_borders():
                self._draw_lobes()
            return False
        self._commit_bridges(self.borders.bridges + [Bridge(line, width)],
                             "Added a bridge.",
                             selected=len(self.borders.bridges))
        d = self.borders
        if any(bare and piece.intersection(shape).area > 0.5 * shape.area
               for piece, bare in zip(d.pieces(), d.bare_flags())):
            self.status.setText(
                "Added a bridge. Nothing holds it yet, so it is not built: "
                "put the provinces it joins in a print group (Group …).")
        return True

    def remove_bridge(self) -> None:
        index = self._selected_bridge
        if index is None or self.borders is None:
            return
        bridges = list(self.borders.bridges)
        del bridges[index]
        self._commit_bridges(bridges, "Removed a bridge.", selected=None)

    def select_bridge(self, index: int | None) -> None:
        if self.borders is None or index is None \
                or not 0 <= index < len(self.borders.bridges):
            index = None
        self._selected_bridge = index
        self._update_border_controls()
        if self._showing_borders():
            self._draw_lobes()

    def _commit_bridges(self, bridges: list, message: str,
                        selected=_KEEP) -> None:
        """Make ``bridges`` the bar's bridges, as one undoable step."""
        self._lobe_undo.append(self._snapshot())
        self._lobe_redo.clear()
        self.borders.bridges = list(bridges)
        if selected is not _KEEP:
            self._selected_bridge = selected
        self.borders.lobes_edited = True
        self._set_lobes(self.borders.lobes, message)

    def _bridges_text(self) -> str:
        """``, N bridge(s)``, and how many no longer join anything."""
        d = self.borders
        if not d.bridges:
            return ""
        dead = sum(shape is None for shape in d.bridge_shapes())
        return (f", {len(d.bridges)} bridge(s)"
                + (f", {dead} joining nothing" if dead else ""))

    def _pieces_text(self) -> str:
        """How many pieces the bar prints in, and how many will not fit."""
        d = self.borders
        if d is None or d.border is None:
            return "no bar yet"
        n, big = len(d.pieces()), len(d.too_big())
        out, bare = sum(d.removed_flags()), sum(d.bare_flags())
        text = f"{n} piece{'s' if n != 1 else ''}"
        skipped = ([f"{out} removed"] if out else [])             + ([f"{bare} unconnected"] if bare else [])
        if skipped:
            text += f" ({', '.join(skipped)})"
        return text + (f", {big} too big" if big else ", all fit")

    # -- stage 2: print groups -------------------------------------------------
    def _ungrouped(self) -> list:
        """The provinces in no print group yet."""
        if self.borders is None:
            return []
        taken = {m for g in self.borders.groups for m in g.members}
        return [name for name in self.borders.targets if name not in taken]

    def new_group(self) -> None:
        """Ask for a print group's name and provinces, then make it."""
        if self.borders is None or self._thread is not None:
            return
        dialog = GroupDialog(self, self._ungrouped(),
                             f"Group {len(self.borders.groups) + 1}")
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            name, members = dialog.name(), dialog.members()
        finally:
            dialog.deleteLater()
        self.add_group(name, members)

    def add_group(self, name: str, members) -> bool:
        """Print ``members`` together as group ``name``, as one Undo step;
        False, and why on the status line, if that cannot be."""
        if self.borders is None:
            return False
        try:
            groups = check_groups(
                list(self.borders.groups) + [PrintGroup(name, tuple(members))],
                self.borders.targets)
        except ValueError as exc:
            self.status.setText(f"No print group made: {exc}")
            return False
        made = groups[-1]
        self._commit_groups(groups, f"Grouped {', '.join(made.members)} for "
                                    f"printing as {made.name}.")
        self.group_combo.setCurrentIndex(len(groups) - 1)
        return True

    def ungroup(self) -> None:
        """Dissolve the print group shown, as one Undo step."""
        index = self.group_combo.currentIndex()
        if self.borders is None or not 0 <= index < len(self.borders.groups):
            return
        groups = list(self.borders.groups)
        gone = groups.pop(index)
        self._commit_groups(groups, f"Ungrouped {gone.name}.")

    def _commit_groups(self, groups: list, message: str) -> None:
        """Make ``groups`` the print groups, as one undoable step: the bar
        and a member's pockets change with them."""
        self._lobe_undo.append(self._snapshot())
        self._lobe_redo.clear()
        self.borders.groups = list(groups)
        self.borders.lobes_edited = True
        self._set_lobes(self.borders.lobes,
                        f"{message} {self._groups_text().capitalize()}.")

    def _refresh_group_combo(self) -> None:
        """The combo lists the groups as they stand, keeping its place."""
        groups = self.borders.groups if self.borders is not None else []
        items = [f"{g.name}: {', '.join(g.members)}" for g in groups]
        if items == [self.group_combo.itemText(i)
                     for i in range(self.group_combo.count())]:
            return
        index = self.group_combo.currentIndex()
        self.group_combo.blockSignals(True)
        self.group_combo.clear()
        self.group_combo.addItems(items)
        if items:
            self.group_combo.setCurrentIndex(min(max(index, 0),
                                                 len(items) - 1))
        self.group_combo.blockSignals(False)

    def _groups_text(self) -> str:
        """How the print groups stand: what is fused, what is left loose."""
        d = self.borders
        if d is None or not d.groups:
            return "no groups"
        n = len(d.groups)
        fused = sum(len(d.group_pieces(i)) for i in range(n))
        text = (f"{n} print group{'s' if n != 1 else ''}, {fused} "
                f"piece{'s' if fused != 1 else ''} of bar fused in")
        loose = sum(d.straddle_flags())
        if loose:
            text += (f", {loose} seam{'s' if loose != 1 else ''} between "
                     "members still loose (orange): split them off")
        big = [d.groups[i].name for i in d.group_too_big()]
        if big:
            text += f", too big for the bed: {', '.join(big)}"
        return text

    def _on_edit_toggled(self, on: bool) -> None:
        if on:
            self.btn_edit_splits.setChecked(False)
            self.btn_pick_pieces.setChecked(False)
            self.btn_draw_bridge.setChecked(False)
        if not on:
            if self._selected is not None:
                self.select_connector(None)
            return
        # Pan or zoom would take the clicks; the edit tool asked for them.
        mode = str(self.mpl_toolbar.mode)
        if "pan" in mode:
            self.mpl_toolbar.pan()
        elif "zoom" in mode:
            self.mpl_toolbar.zoom()
        self.status.setText(
            "Editing connectors: click one to select it (then Delete, or turn "
            "or resize it), drag one to move it, click beside the corridor to "
            "add one.")

    def connector_at(self, x: float, y: float) -> int | None:
        """The index of the connector under (x, y), nearest first."""
        if self.borders is None or not self.borders.lobes:
            return None
        point = Point(x, y)
        dist, index = min((lobe.distance(point), i)
                          for i, lobe in enumerate(self.borders.lobes))
        return index if dist <= self._pick_distance() else None

    def _pick_distance(self) -> float:
        width_px = max(self.ax.get_window_extent().width, 1.0)
        x0, x1 = self.ax.get_xlim()
        return abs(x1 - x0) / width_px * PICK_PX

    def click_connectors(self, x: float, y: float) -> None:
        """A click with the tool on: select the connector under it, or add one
        on the corridor edge beside it.  Never a delete: that is the Delete
        button's alone, on a connector already selected."""
        index = self.connector_at(x, y)
        if index is not None:
            self.select_connector(index)
            return
        p = self.borders.settings.connector_params()
        reach = p.reach_mm * p.mpm + self._pick_distance()
        if self.borders.corridor().distance(Point(x, y)) > reach:
            self.status.setText("Click beside the corridor to add a "
                                "connector there.")
            return
        self.add_connector(x, y)

    def add_connector(self, x: float, y: float) -> bool:
        """Add a connector at the edge beside (x, y).  One that breaks a rule
        is added all the same, and drawn red until it is fixed."""
        lobe, why = place_connector(self.borders, x, y, allow_faults=True)
        if lobe is None:
            self.status.setText(f"No connector added: {why}")
            return False
        self._commit_lobes(self.borders.lobes + [lobe], "Added a connector.",
                           selected=len(self.borders.lobes))
        return True

    def delete_connector(self, index: int) -> None:
        lobes = list(self.borders.lobes)
        del lobes[index]
        selected = self._selected
        if selected == index:
            selected = None
        elif selected is not None and selected > index:
            selected -= 1
        self._commit_lobes(lobes, "Deleted a connector.", selected=selected)

    def move_connector(self, index: int, x: float, y: float) -> bool:
        """Slide connector ``index`` to the edge beside (x, y), turned and
        sized as it was."""
        _, _, angle, scale = self.connector_pose(index)
        lobe, why = place_connector(self.borders, x, y, ignore=index,
                                    angle_deg=angle, scale=scale,
                                    allow_faults=True)
        if lobe is None:
            self.status.setText(f"Connector not moved: {why}")
            return False
        lobes = list(self.borders.lobes)
        lobes[index] = lobe
        self._commit_lobes(lobes, "Moved a connector.", selected=index)
        return True

    # -- the selected connector ----------------------------------------------
    def connector_pose(self, index: int) -> tuple:
        """``(x, y, angle_deg, scale)`` of connector ``index``."""
        return connector_pose(self.borders, index)

    def _faults_text(self) -> str:
        """What the status line adds about red connectors: why the selected
        one is, and how many there are."""
        if self.borders is None:
            return ""
        faults = self.borders.faults()
        bad = sum(1 for code in faults if code)
        if not bad:
            return ""
        text = f" {bad} invalid (red)"
        index = self._selected
        if index is not None and index < len(faults) and faults[index]:
            text += (f"; this one because "
                     f"{STANDING_FAULTS[faults[index]]}")
        return text + "."

    def select_connector(self, index: int | None) -> None:
        """Select connector ``index`` (None for none) for turning and sizing."""
        if self.borders is None or index is None \
                or not 0 <= index < len(self.borders.lobes):
            index = None
        self._selected = index
        if index is not None and self.borders.faults()[index]:
            self.status.setText(
                f"Connector {index + 1} is invalid (red): "
                f"{STANDING_FAULTS[self.borders.faults()[index]]}.")
        self._sync_selected()
        if self._showing_borders():
            self._draw_lobes()

    def _sync_selected(self) -> None:
        """Selected connector shows the selected connector, or is greyed."""
        d = self.borders
        if self._selected is not None and (
                d is None or self._selected >= len(d.lobes)):
            self._selected = None
        on = self._selected is not None and self._thread is None
        for widget in (self.sel_angle_spin, self.sel_depth_spin,
                       self.btn_sel_reset, self.btn_sel_delete):
            widget.setEnabled(on)
        if self._selected is None:
            self.sel_label.setText("Selected: none")
            return
        _, _, angle, scale = self.connector_pose(self._selected)
        reach = d.settings.connector_params().reach_mm
        self.sel_label.setText(f"Selected: connector {self._selected + 1}")
        for spin, value in ((self.sel_angle_spin, angle),
                            (self.sel_depth_spin, reach * scale)):
            spin.blockSignals(True)
            spin.setValue(value)
            spin.blockSignals(False)

    def pose_selected(self, angle_deg: float, scale: float,
                      message: str, gesture: bool = False) -> bool:
        """
        Turn and size the selected connector where it stands, as one Undo
        step -- or, for a key held down (``gesture``), as part of the step
        the last press began.  One that breaks a rule is kept, red.
        """
        index = self._selected
        if index is None or not self.connectors_editable():
            return False
        angle_deg = max(-ANGLE_LIMIT_DEG, min(ANGLE_LIMIT_DEG, angle_deg))
        x, y, _, _ = self.connector_pose(index)
        lobe, why = place_connector(self.borders, x, y, ignore=index,
                                    angle_deg=angle_deg, scale=scale,
                                    allow_faults=True)
        if lobe is None:
            self.status.setText(f"Connector not changed: {why}")
            self._sync_selected()
            return False
        lobes = list(self.borders.lobes)
        lobes[index] = lobe
        now = time.monotonic()
        if gesture and now - self._last_key_edit < KEY_GESTURE_S:
            self._set_lobes(lobes, message)       # the same Undo step
        else:
            self._commit_lobes(lobes, message)
        self._last_key_edit = now if gesture else 0.0
        return True

    def _on_selected_spins(self) -> None:
        if self._selected is None:
            return
        reach = self.borders.settings.connector_params().reach_mm
        self.pose_selected(self.sel_angle_spin.value(),
                           self.sel_depth_spin.value() / reach,
                           "Changed a connector.")

    def turn_selected(self, step_deg: float, gesture: bool = False) -> bool:
        if self._selected is None:
            return False
        _, _, angle, scale = self.connector_pose(self._selected)
        return self.pose_selected(angle + step_deg, scale,
                                  "Turned a connector.", gesture)

    def deepen_selected(self, step_mm: float, gesture: bool = False) -> bool:
        """Grow (or shrink) the selected connector by ``step_mm`` of depth;
        its neck and mouth follow, so it keeps its shape."""
        if self._selected is None:
            return False
        _, _, angle, scale = self.connector_pose(self._selected)
        reach = self.borders.settings.connector_params().reach_mm
        depth = max(0.5, reach * scale + step_mm)
        return self.pose_selected(angle, depth / reach,
                                  "Resized a connector.", gesture)

    def reset_selected(self) -> bool:
        return self.pose_selected(0.0, 1.0, "Reset a connector.")

    def delete_selected(self) -> None:
        if self._selected is not None and self.connectors_editable():
            self.delete_connector(self._selected)

    def _handle_at(self, index: int) -> tuple:
        """Where the turning handle of connector ``index`` is drawn."""
        return handle_at(self.borders, index)

    def _angle_toward(self, index: int, x: float, y: float) -> float:
        """The angle that points connector ``index`` at (x, y)."""
        return angle_toward(self.borders, index, x, y)

    def _on_key(self, event) -> None:
        """Keys on the map act on the selected connector -- or, editing
        splits, Esc lets the selected split go."""
        if self._editing_splits() and event.key == "escape":
            self.select_split(None)
            return
        if self._drawing_bridges() and event.key in ("escape", "enter"):
            if event.key == "enter":
                self.finish_bridge()
            elif self._bridge_points:
                self.cancel_bridge()
            else:
                self.select_bridge(None)
            return
        if not self._editing() or self._selected is None:
            return
        key = event.key
        if key == "escape":
            self.select_connector(None)
        elif key == "delete":
            self.delete_selected()
        elif key in ("]", "["):
            self.turn_selected(ANGLE_STEP_DEG if key == "]"
                               else -ANGLE_STEP_DEG, gesture=True)
        elif key in ("}", "{"):
            self.turn_selected(FINE_ANGLE_STEP_DEG if key == "}"
                               else -FINE_ANGLE_STEP_DEG, gesture=True)
        elif key in ("+", "="):
            self.deepen_selected(DEPTH_STEP_MM, gesture=True)
        elif key in ("-", "_"):
            self.deepen_selected(-DEPTH_STEP_MM, gesture=True)

    def _shape_spins(self) -> tuple:
        return (self.lobe_height_spin, self.lobe_depth_spin,
                self.lobe_width_spin, self.lobe_ratio_spin,
                self.lobe_clear_spin, self.lobe_height_clear_spin)

    def _shape_values(self) -> dict:
        return dict(zip(SHAPE_FIELDS,
                        (spin.value() for spin in self._shape_spins())))

    def _on_connector_shape(self) -> None:
        """A shape spin turned: reshape the connectors where they stand, as
        one undoable step.  With no borders defined yet the next Define
        picks the value up from the spins, and there is nothing to do."""
        if not self.connectors_editable() or self._thread is not None:
            return
        settings = replace(self.borders.settings, **self._shape_values())
        if settings == self.borders.settings:
            return
        lobes, dropped = reshape_connectors(self.borders, settings)
        message = "Connectors reshaped."
        if dropped:
            message += f" {dropped} dropped: no connector fits there."
        self._lobe_undo.append(self._snapshot())
        self._lobe_redo.clear()
        self.borders.settings = settings
        self._set_lobes(lobes, message, edited=self.borders.lobes_edited)

    def _snapshot(self):
        return (self.borders.lobes, self.borders.settings,
                list(self.borders.splits), list(self.borders.removed),
                list(self.borders.groups), list(self.borders.bridges))

    def _restore(self, snapshot, message: str) -> None:
        lobes, settings, splits, removed, groups, bridges = snapshot
        edited = self.borders.lobes_edited
        # The printer is not part of the borders' history.
        self.borders.settings = replace(settings,
                                        **self._printer_values())
        self.borders.splits = list(splits)
        self.borders.removed = list(removed)
        self.borders.groups = list(groups)
        self.borders.bridges = list(bridges)
        if self._selected_split is not None \
                and self._selected_split >= len(splits):
            self._selected_split = None
        if self._selected_bridge is not None \
                and self._selected_bridge >= len(bridges):
            self._selected_bridge = None
        for spin, value in zip(self._shape_spins(),
                               (getattr(settings, f) for f in SHAPE_FIELDS)):
            spin.blockSignals(True)
            spin.setValue(value)
            spin.blockSignals(False)
        self._set_lobes(lobes, message, edited=edited)

    def _commit_lobes(self, lobes: list, message: str,
                      selected=_KEEP) -> None:
        """Make ``lobes`` the connectors, as one undoable step."""
        self._lobe_undo.append(self._snapshot())
        self._lobe_redo.clear()
        self._set_lobes(lobes, message, selected=selected)

    def undo_connectors(self) -> None:
        if self._lobe_undo and self._thread is None and self.borders:
            self._lobe_redo.append(self._snapshot())
            self._restore(self._lobe_undo.pop(), "Undone.")

    def redo_connectors(self) -> None:
        if self._lobe_redo and self._thread is None and self.borders:
            self._lobe_undo.append(self._snapshot())
            self._restore(self._lobe_redo.pop(), "Redone.")

    def _set_lobes(self, lobes: list, message: str,
                   edited: bool = True, selected=_KEEP) -> None:
        """Adopt a lobe list: the bar and any pocketed solid were built from
        the old one, so both go stale."""
        count = len(self.borders.lobes)
        self.borders.lobes = list(lobes)
        self.borders.lobes_edited = edited
        if self._selected is not None and (selected is _KEEP and
                                           len(lobes) != count):
            selected = None      # an index into a list that is not the same
        if selected is not _KEEP:
            self._selected = selected
        self._invalidate_bar()
        if self.stl_result is not None and self._pockets:
            self._invalidate_mesh()
        self._update_border_controls()
        self.border_report.setText(self._borders_text())
        self.status.setText(f"{message} {len(self.borders.lobes)} "
                            f"connector(s).{self._faults_text()}")
        self._sync_selected()
        if self._showing_borders():
            self._draw_lobes()

    # -- map events ---------------------------------------------------------
    def _on_press(self, event) -> None:
        """Left-drag pans the map; with Edit Connectors on, a press on a
        connector (or the selected one's handle) drags that instead."""
        self._turning = False
        self._grab = None
        self._press = None
        if (event.inaxes is not self.ax or event.xdata is None
                or self.mpl_toolbar.mode):
            return
        if event.button == 3:            # right-click: select, or deselect
            if self._editing():
                self.select_connector(
                    self.connector_at(event.xdata, event.ydata))
            return
        if event.button != 1:
            return
        self.canvas.setFocus()
        self._press = (event.x, event.y)
        self._double = bool(getattr(event, "dblclick", False))
        if self._editing():
            if self._selected is not None and Point(
                    self._handle_at(self._selected)).distance(
                        Point(event.xdata, event.ydata)) \
                    <= self._pick_distance():
                self._drag, self._turning = self._selected, True
                return
            self._drag = self.connector_at(event.xdata, event.ydata)
        if self._drag is None:
            # Ground units per screen pixel, read once: the limits move
            # under the pointer as it pans.  Equal aspect, so one serves both.
            self._grab = (event.x, event.y, self.ax.get_xlim(),
                          self.ax.get_ylim(), self._per_px())

    def _per_px(self) -> float:
        """Ground units under one screen pixel, across the map."""
        width_px = max(self.ax.get_window_extent().width, 1.0)
        x0, x1 = self.ax.get_xlim()
        return abs(x1 - x0) / width_px

    def _pan_to(self, event) -> None:
        """Move the view with a drag that started on empty map."""
        x, y, (x0, x1), (y0, y1), per_px = self._grab
        dx, dy = (event.x - x) * per_px, (event.y - y) * per_px
        self.ax.set_xlim(x0 - dx, x1 - dx)
        self.ax.set_ylim(y0 - dy, y1 - dy)
        self.canvas.draw_idle()

    def _moved(self, event) -> bool:
        return self._press is not None and \
            abs(event.x - self._press[0]) + abs(event.y - self._press[1]) \
            > CLICK_SLOP_PX

    def _on_motion(self, event) -> None:
        """Pan with a drag on empty map; outline where a dragged connector
        would land, red if it cannot."""
        if self._grab is not None:
            if self._moved(event):
                self._pan_to(event)
            return
        if (self._drag is None or event.inaxes is not self.ax
                or event.xdata is None or not self._moved(event)):
            return
        x, y, angle, scale = self.connector_pose(self._drag)
        if self._turning:
            angle = max(-ANGLE_LIMIT_DEG, min(ANGLE_LIMIT_DEG,
                        self._angle_toward(self._drag, event.xdata,
                                           event.ydata)))
        else:
            x, y = event.xdata, event.ydata
        lobe, _ = place_connector(self.borders, x, y, ignore=self._drag,
                                  angle_deg=angle, scale=scale)
        shape = lobe or lobe_at(self.borders.corridor(), x, y,
                                self.borders.settings.connector_params(),
                                angle, scale)
        if self._drag_artist is not None:
            self._drag_artist.remove()
            self._drag_artist = None
        if shape is not None:
            xs, ys = shape.exterior.xy
            (self._drag_artist,) = self.ax.plot(
                xs, ys, linewidth=1.6, zorder=10,
                color=DRAG_COLOUR if lobe is not None else REFUSED_COLOUR)
        self.canvas.draw_idle()

    def _on_release(self, event) -> None:
        moved = self._moved(event)
        press, drag, turning = self._press, self._drag, self._turning
        self._press = self._drag = self._grab = None
        self._turning = False
        if self._drag_artist is not None:
            self._drag_artist.remove()
            self._drag_artist = None
            self.canvas.draw_idle()
        if (press is not None and not moved and event.button == 1
                and event.xdata is not None and event.inaxes is self.ax
                and self._editing_splits()):
            self.click_splits(event.xdata, event.ydata)
            return
        if (press is not None and not moved and event.button == 1
                and event.xdata is not None and event.inaxes is self.ax
                and self._drawing_bridges()):
            self.click_bridges(event.xdata, event.ydata,
                               finish=getattr(self, "_double", False))
            return
        if (press is not None and not moved and event.button == 1
                and event.xdata is not None and event.inaxes is self.ax
                and self._editing_pieces()):
            self.toggle_piece(event.xdata, event.ydata)
            return
        if (press is None or event.button != 1 or event.xdata is None
                or event.inaxes is not self.ax or not self._editing()):
            return
        if not moved:
            self.click_connectors(event.xdata, event.ydata)
        elif turning:
            _, _, _, scale = self.connector_pose(drag)
            self.pose_selected(
                self._angle_toward(drag, event.xdata, event.ydata), scale,
                "Turned a connector.")
        elif drag is not None:
            self.move_connector(drag, event.xdata, event.ydata)

    # -- tabs ---------------------------------------------------------------
    def _showing_borders(self) -> bool:
        return hasattr(self, "tabs") and self.tabs.currentIndex() == 1

    def _on_tab(self, index: int) -> None:
        """Tab 2 shows the borders; tabs 1 and 3 the raster."""
        self._update_output_button()     # files come and go outside the app
        self._draw_map()

    # -- CRS ----------------------------------------------------------------
    def target_crs(self):
        """The chosen destination CRS, or None if it is not parseable yet."""
        text = self.crs_combo.currentText().strip()
        if not text:
            return None
        try:
            return CRS.from_user_input(text)
        except Exception:
            return None          # half-typed EPSG code; the preview just waits

    def needs_warp(self) -> bool:
        """Whether the output lands in a different CRS than the DEM."""
        return needs_warp(self.raster_crs, self.target_crs())

    def reduction(self) -> float:
        """Requested output resolution as a multiple of the DEM's native one."""
        return reduction(self.raster_res[0], self.res_spin.value())

    def needs_resample(self) -> bool:
        """Whether the run goes through the warper rather than plain
        decimation: see :func:`LIB_raster_plan.needs_resample`."""
        return needs_resample(self.raster_crs, self.target_crs(),
                              self.raster_res[0], self.res_spin.value())

    # -- axes helpers -------------------------------------------------------

    @staticmethod
    def _clear_ax(ax, title: str) -> None:
        ax.clear()
        ax.set_title(title, fontsize=11)
        # ``datalim`` keeps the scale equal by widening the view rather than
        # shrinking the axes, so the map fills the canvas edge to edge.
        ax.set_aspect("equal", adjustable="datalim")
        ax.set_xticks([])
        ax.set_yticks([])

    def _on_scroll(self, event) -> None:
        """Zoom toward the pointer (wheel up = in)."""
        ax = event.inaxes
        if ax is not self.ax or event.xdata is None or event.ydata is None:
            return
        scale = 1 / 1.2 if event.button == "up" else 1.2
        (x0, x1), (y0, y1) = ax.get_xlim(), ax.get_ylim()
        xd, yd = event.xdata, event.ydata
        ax.set_xlim(xd - (xd - x0) * scale, xd + (x1 - xd) * scale)
        ax.set_ylim(yd - (yd - y0) * scale, yd + (y1 - yd) * scale)
        self.canvas.draw_idle()

    # -- imports ------------------------------------------------------------
    def import_geotiff(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Import DEM GeoTIFF", str(Path.cwd()), GEOTIFF_FILTER)
        if path:
            self.open_raster(path)

    def open_raster(self, path, overview=None) -> bool:
        """
        Make the DEM at ``path`` the one in use, and say whether it opened.

        ``overview``, a ``(crs, values, extent)`` a host already holds, saves
        reading one: a tiled file with no overviews takes about a minute.
        """
        try:
            self._load_raster(Path(path), overview)
        except Exception as exc:
            log.exception("Could not open the GeoTIFF")
            QMessageBox.critical(self, "Could not open the GeoTIFF", str(exc))
            return False

        self._invalidate()
        self._draw_map(preserve_view=False)
        self.status.setText(
            f"{self.raster_path.name}: {self.raster_shape[0]}x"
            f"{self.raster_shape[1]} @ {self.raster_res[0]:.0f} m, "
            f"{self.raster_crs}. Add a province to crop against.")
        return True

    def _load_raster(self, path: Path, overview=None) -> None:
        """
        Read the DEM's metadata and one decimated overview — never the file.

        A whole-raster overview is cheap even at 7.3 GB: the source is striped,
        so GDAL seeks straight past the scanlines the decimation skips.
        """
        with rasterio.open(str(path)) as ds:
            self.raster_crs = ds.crs
            self.raster_bounds = tuple(ds.bounds)
            self.raster_shape = (ds.width, ds.height)
            self.raster_res = ds.res
            left, bottom, right, top = self.raster_bounds
            extent = (left, right, bottom, top)
            if overview is not None and CRS.from_user_input(overview[0]) == ds.crs:
                _, values, extent = overview
                data = np.ma.masked_invalid(values)
            else:
                factor = max(ds.width / OVERVIEW_PX, ds.height / OVERVIEW_PX, 1.0)
                shape = (max(1, int(ds.height / factor)),
                         max(1, int(ds.width / factor)))
                data = ds.read(1, out_shape=shape, resampling=Resampling.nearest,
                               masked=True)
        self.raster_path = path
        self._update_title()
        self.overview = data
        self.overview_extent = extent

    def _boundary_geom(self, crs=None):
        """The boundary dissolved to one geometry in ``crs``, buffered."""
        crs = crs if crs is not None else self.raster_crs
        if self.boundary is None or crs is None:
            return None
        frame = self.boundary
        # The province GeoJSON is WGS84 while the DEM is EPSG:3979 and the print
        # CRS is EPSG:3347; without this the read window comes out empty.
        if frame.crs is not None and frame.crs != crs:
            frame = frame.to_crs(crs)
        geom = unary_union(frame.geometry.values)
        buffer_m = self.buf_spin.value()
        return geom.buffer(buffer_m) if buffer_m else geom

    def _output_geom(self):
        """The boundary in whichever CRS the output will be built in."""
        return self._boundary_geom(self.target_crs() if self.needs_warp()
                                   else self.raster_crs)

    # -- the plan both the preview and the run follow -----------------------
    def _plan(self):
        """The (warp_params | None, clip_params) the current settings imply --
        shared by the preview and the run, so they cannot disagree (see
        :func:`LIB_raster_plan.plan_run`)."""
        return plan_run(
            self.raster_crs, self.raster_res[0], self.target_crs(),
            self.res_spin.value(), self._boundary_geom,
            crop=self.chk_crop.isChecked(),
            all_touched=self.chk_touched.isChecked(),
            resampling=self.resample_combo.currentText(),
            cache_mb=int(self.cache_spin.value()))

    def _cost_text(self) -> str:
        """
        What the current settings would cost, asked of the libs' own grid math.

        Re-deriving the grids here would let the preview drift from the run it
        is previewing, so this opens the dataset (metadata only, ~20 ms) and
        calls the same helpers the libs use.
        """
        if self.raster_path is None or self.boundary is None:
            return "Set the parameters, then click ‘Reproject + Crop’."
        dst = self.target_crs()
        if dst is None:
            return "Target CRS not recognised yet."
        warp, clip = self._plan()
        try:
            with rasterio.open(str(self.raster_path)) as ds:
                grid = output_grid(ds, dst, warp, clip, self._boundary_geom())
        except ValueError as exc:          # disjoint boundary, usually a CRS slip
            return f"Cannot run: {exc}"
        except Exception:
            return "Set the parameters, then click ‘Reproject + Crop’."
        mb = grid.width * grid.height * 4 / 2 ** 20
        factor = self.reduction()
        if warp is None:
            step = f"crop in {self.raster_crs} at native resolution"
        elif self.needs_warp():
            step = f"warp {self.raster_crs} → {dst}, then crop"
            if factor > 1.001:
                step += (f" (also {factor:.0f}x coarser, "
                         f"{self.resample_combo.currentText()})")
        else:
            step = (f"downsample {self.raster_res[0]:.0f} m → "
                    f"{self.res_spin.value():.0f} m ({factor:.0f}x, "
                    f"{self.resample_combo.currentText()}), then crop")
        return (f"Would produce {grid.width} x {grid.height} px "
                f"@ {abs(grid.transform.a):.0f} m ({mb:.1f} MB) — {step}. "
                "Click ‘Reproject + Crop’.")

    def _invalidate_mesh(self) -> None:
        """A mesh-parameter change stales the solid but keeps the raster.

        Re-warping 7 GB because someone nudged the exaggeration would be absurd,
        and the cropped raster is unaffected by anything on the mesh row.
        """
        self._output_timer.start()
        self.stl_result = None
        self.btn_save_stl.setEnabled(False)
        self.btn_build.setEnabled(self.result is not None)
        if self.bar is not None and self.bar.draped:
            self._invalidate_bar()    # it stands on the same terrain heights
        self._refresh_3d()
        if self.raster_path is not None:
            self.status.setText(self._cost_text())

    def _on_max_triangles(self, _value) -> None:
        """A new limit moves Auto's resolution, and so the crop; with Auto
        off it only stales the solid built under the old one."""
        if self.chk_res_auto.isChecked():
            self._invalidate_raster()
        else:
            self._invalidate_mesh()

    def _on_res_typed(self, _value) -> None:
        """A Res chosen by hand: Auto stands down, then the crop is stale."""
        if self.chk_res_auto.isChecked():
            self.chk_res_auto.blockSignals(True)
            self.chk_res_auto.setChecked(False)
            self.chk_res_auto.blockSignals(False)
        self._invalidate_raster()

    def finest_res(self) -> float | None:
        """The finest resolution (m/px) the selected province can be built
        at under the triangle limit, or None when there is no DEM or boundary
        to size it against (see :func:`LIB_raster_plan.finest_res`)."""
        if self.raster_path is None or self.boundary is None \
                or self.target_crs() is None:
            return None
        try:
            return finest_res(self.raster_path, self.raster_crs,
                              self.raster_res[0], self.target_crs(),
                              self._boundary_geom,
                              self.chk_crop.isChecked(),
                              self._terrain_params().max_triangles)
        except Exception:
            return None                       # the preview says what is wrong

    def _update_auto_res(self) -> None:
        """With Auto on, put the finest buildable resolution in Res."""
        if not self.chk_res_auto.isChecked():
            return
        res = self.finest_res()
        if res is None:
            return
        self.res_spin.blockSignals(True)
        self.res_spin.setValue(res)
        self.res_spin.blockSignals(False)

    def _invalidate_raster(self) -> None:
        """A raster-parameter change stales both stages.

        The solid is meshed *from* the cropped raster, so a new crop makes the
        old solid describe ground that is no longer on the table.  With Auto
        on, the resolution is worked out again first: what the province can
        be built at depends on the province, the CRS and the crop.
        """
        self._update_auto_res()
        self.result = None
        self.btn_save.setEnabled(False)
        self.btn_run.setEnabled(
            self.raster_path is not None and self.boundary is not None)
        if not self._showing_borders():     # back to the DEM it came from
            self._draw_map()
        self._invalidate_mesh()

    #: Kept as the name the imports call, which stale both stages.
    _invalidate = _invalidate_raster

    # -- run ----------------------------------------------------------------
    def run(self) -> None:
        # Guard against launching a second run while one is in flight.
        if self._thread is not None:
            return
        geom = self._output_geom()
        if geom is None:
            return
        warp, clip = self._plan()
        stem = self._stem()

        self._set_busy(True)
        self.status.setText("Reprojecting and cropping …" if warp is not None
                            else "Cropping …")

        self._launch(RunWorker(
            str(self.raster_path), geom, self.target_crs(), warp, clip,
            str(self._tempdir / f"{stem}_warp.tif"),
            str(self._tempdir / f"{stem}_crop.tif")), self._on_done)

    def _launch(self, worker, on_done) -> None:
        """Run ``worker`` on a fresh thread; failures all land in _on_failed."""
        self._thread = QThread(self)
        self._worker = worker
        worker.moveToThread(self._thread)
        self._thread.started.connect(worker.run)
        worker.done.connect(on_done)
        worker.failed.connect(self._on_failed)
        self._thread.start()

    def _on_done(self, result) -> None:
        self.result = result
        self._teardown_thread()
        self._set_busy(False)
        # The map moves on to the crop, keeping the view where the frame did
        # not change.
        self._draw_map()
        self.btn_save.setEnabled(True)
        z = ("no valid pixels" if result.zmin is None
             else f"{result.zmin:.0f}..{result.zmax:.0f} m")
        crs_note = (f" in {self.target_crs()}" if self.needs_warp()
                    else f" in {self.raster_crs}")
        self.btn_build.setEnabled(True)
        self.status.setText(
            f"Cropped: {result.width} x {result.height} px @ "
            f"{result.res[0]:.0f} m{crs_note}, {result.coverage * 100:.1f}% "
            f"covered, elevation {z}. Save it, or click 'Build STL'.")

    # -- mesh stage ---------------------------------------------------------
    def _terrain_params(self) -> TerrainParams:
        return load_terrain_params(
            *settings_files(),
            z_exaggeration=self.exag_spin.value(),
            base_height_mm=self.base_spin.value(),
            floor_m=self.floor_spin.value(),
            max_triangles=self.tri_spin.value(),
            simplify_mm=self.simplify_spin.value(),
            bed_mm=self.bed_spin.value(),
            bed_margin_mm=self.bed_margin_spin.value(),
            buffer_mm=self.buf_spin.value(),
            # The cropped raster is in whatever CRS the raster stage produced,
            # which may deliberately be the DEM's own; the guard belongs to the
            # stage that chose it, so it is waived rather than duplicated here.
            expect_crs=None)

    def cut_geom(self):
        """The boundary the build will cut with, honouring the tick.

        A named method rather than an expression inside :meth:`build_stl`, so a
        test can ask the window what it would cut with instead of restating the
        rule — a restated rule is one the tests stop actually checking.
        """
        return self._output_geom() if self.chk_cut.isChecked() else None

    def build_stl(self) -> None:
        """Mesh the cropped raster — the second half of the pipeline."""
        if self._thread is not None or self.result is None:
            return
        out_path = self._tempdir / f"{self._stem()}.stl"
        boundary = self.cut_geom()
        lobes = self.province_lobes()
        bad = self._invalid_lobes(lobes) if lobes else 0
        if bad:
            self.status.setText(
                f"STL not built: {bad} of this province's connectors are "
                "invalid (red), and a pocket is cut for each. Fix them on the "
                "Borders tab, or untick Pockets.")
            return

        self._set_busy(True)
        self.status.setText("Meshing and carving pockets …" if lobes
                            else "Meshing …")
        self._pockets = len(lobes)
        self._launch(MeshWorker(self.result.path, boundary, str(out_path),
                                self._terrain_params(), lobes,
                                self.borders.settings.connector_params()
                                if lobes else None, self.work_crs),
                     self._on_meshed)

    def _on_meshed(self, result) -> None:
        self.stl_result = result
        self._teardown_thread()
        self._set_busy(False)
        w, h, z = result.extent_mm
        self._refresh_3d()
        self.btn_save_stl.setEnabled(True)
        relief = z - result.base_height_mm
        pockets = (f", {self._pockets} dovetail pocket(s)" if self._pockets
                   else "")
        simplified = (f" (simplified from {result.meshed_triangles:,})"
                      if result.meshed_triangles > result.triangles else "")
        self.status.setText(
            f"Built {result.triangles:,} triangles{simplified}, "
            f"{w:.0f} x {h:.0f} x "
            f"{z:.1f} mm ({relief:.1f} mm of relief on a "
            f"{result.base_height_mm:.1f} mm base){pockets}, "
            f"{self._fit_text(result)}, "
            f"watertight={result.watertight}. Inspect in 3D, then save.")

    @staticmethod
    def _fit_text(result) -> str:
        """Whether a solid fits the bed, and turned how far."""
        if not result.bed_fits:
            return "DOES NOT FIT the bed at any turn"
        angle = getattr(result, "bed_angle_deg", 0.0) or 0.0
        return ("fits the bed" if angle < 0.05
                else f"fits the bed turned {angle:.0f}°")

    def _refresh_3d(self) -> None:
        """Draw what the 3D selector asks for, from whatever has been built."""
        if not hasattr(self, "show_combo"):
            return                                   # still constructing
        show = self.show_combo.currentText()
        solid = self.stl_result.mesh if self.stl_result is not None else None
        bar = self.bar.mesh if self.bar is not None else None
        if show == "Border bar":
            title = ("Not yet built" if bar is None else
                     f"Border bar — {len(self.bar.pieces)} bed piece(s)")
            if bar is not None and self.bar.too_big:
                title += f", {self.bar.too_big} too big for the bed (red)"
            self._show_meshes(title, [(bar, self._bar_colours())])
        elif show == "Assembly":
            self._show_meshes(*self._assembly())
        elif solid is None:
            self._show_solid("Not yet built", None)
        else:
            w, h, z = self.stl_result.extent_mm
            self._show_solid(f"{self.stl_result.triangles:,} triangles — "
                             f"{w:.0f} x {h:.0f} x {z:.1f} mm", solid)

    def _assembly(self):
        """The solid and the bar in one print-mm frame -- the bar's.

        Each was built at its own local origin; the metres origins say where
        those sit, so the offset between them is all it takes to lay them
        side by side as they will be assembled.
        """
        if self.bar is None or self.stl_result is None:
            return ("Assembly needs both the border bar and a solid", [])
        solid = self.stl_result.mesh.copy()
        dx = (self.stl_result.origin_m[0] - self.bar.origin_m[0]) / self.bar.mpm
        dy = (self.stl_result.origin_m[1] - self.bar.origin_m[1]) / self.bar.mpm
        solid.apply_translation([dx, dy, 0.0])
        return ("Assembly — solid laid into the border bar",
                [(self.bar.mesh, self._bar_colours()),
                 (solid, _height_colors(solid))])

    def _bar_colours(self):
        """Per-vertex colours for the bar: grey, and red on each piece too
        big for the bed -- or None (all grey) when every piece fits."""
        return bar_vertex_colours(self.bar, BAR_COLOUR, TOO_BIG_BAR_COLOUR,
                                  GROUP_BAR_COLOUR)

    def _show_meshes(self, title: str, meshes) -> None:
        """Draw several meshes; ``None`` colours means the flat bar grey."""
        self.solid_title.setText(title)
        for visual in self._solid_meshes:
            visual.parent = None
        self._solid_meshes.clear()
        for mesh, colours in meshes:
            if mesh is None or mesh.is_empty:
                continue
            kwargs = ({"vertex_colors": colours} if colours is not None
                      else {"color": BAR_COLOUR})
            self._solid_meshes.append(scene.visuals.Mesh(
                vertices=np.asarray(mesh.vertices, dtype=np.float32),
                faces=np.asarray(mesh.faces), shading="flat",
                parent=self.solid_view.scene, **kwargs))
        if self._solid_meshes:
            self.solid_view.camera.set_range()
        self.solid_canvas.update()

    def _show_solid(self, title: str, mesh) -> None:
        self.solid_title.setText(title)
        for visual in self._solid_meshes:
            visual.parent = None
        self._solid_meshes.clear()
        if mesh is not None and not mesh.is_empty:
            visual = scene.visuals.Mesh(
                vertices=np.asarray(mesh.vertices, dtype=np.float32),
                faces=np.asarray(mesh.faces),
                vertex_colors=_height_colors(mesh), shading="flat",
                parent=self.solid_view.scene)
            self._solid_meshes.append(visual)
            self.solid_view.camera.set_range()
        self.solid_canvas.update()

    def save_stl(self) -> None:
        if self.stl_result is None or self.stl_result.path is None:
            return
        default = str(Path(self._save_dir()) / f"{self._stem()}.stl")
        path, _ = QFileDialog.getSaveFileName(self, "Save STL", default,
                                              STL_FILTER)
        if not path:
            return
        target = Path(path)
        try:
            # The lib wrote both files; copying keeps what you inspected
            # byte-for-byte, frame sidecar included.
            shutil.copyfile(self.stl_result.path, target)
            shutil.copyfile(self.stl_result.frame_path,
                            target.with_suffix(".frame.json"))
        except Exception as exc:
            log.exception("Save failed")
            QMessageBox.critical(self, "Save failed", str(exc))
            return
        self.status.setText(
            f"Saved {self.stl_result.triangles:,} triangles to {target.name}, "
            f"with its frame in {target.with_suffix('.frame.json').name}.")
        self._update_output_button()

    def _on_failed(self, message: str) -> None:
        self._teardown_thread()
        self._set_busy(False)
        if self.borders is None:            # or it goes on saying "Simplifying"
            self.border_report.setText(self._regions_text())
        QMessageBox.critical(self, "Run failed", message)
        self.status.setText(f"Run failed: {message}")

    def _teardown_thread(self) -> None:
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait()
        self._worker = None
        self._thread = None

    def _set_busy(self, busy: bool) -> None:
        """Toggle the indeterminate progress bar and lock the controls."""
        self.progress.setVisible(busy)
        self.progress.setRange(0, 0) if busy else self.progress.setRange(0, 1)
        self.progress.setValue(0 if busy else 1)
        # The groups are the enable handles: each control keeps its own flag
        # underneath, so unlocking a group gives back what it had.
        for group in self._groups():
            group.setEnabled(not busy)
        if busy:
            self.state_changed.emit()
        else:             # re-apply the preconditions the blanket enable ignored
            self.btn_run.setEnabled(
                self.raster_path is not None and self.boundary is not None)
            self.btn_save.setEnabled(self.result is not None)
            self.btn_build.setEnabled(self.result is not None)
            self.btn_save_stl.setEnabled(self.stl_result is not None)
            self._update_border_controls()

    # -- drawing ------------------------------------------------------------
    def _colour_limits(self):
        """
        The elevation ramp for the map.

        A crop is coloured over its own range.  The overview is coloured over
        its 2nd to 98th percentiles, so a few summits do not flatten the rest:
        the whole-Canada overview runs to Mount Logan's 5500 m while a
        province rarely clears 1500 m.
        """
        if self.result is not None and self.result.zmin is not None:
            return self.result.zmin, self.result.zmax
        if self.overview is None:
            return None, None
        valid = self.overview.compressed()
        if valid.size == 0:
            return None, None
        return float(np.percentile(valid, 2)), float(np.percentile(valid, 98))

    def _draw_map(self, preserve_view: bool = True) -> None:
        """Draw the latest state of the stage on screen.

        The Borders tab shows the borders as defined, or the regions as
        imported until they are; the other tabs show the crop once it has
        run, or the DEM it is cut from until then.  ``preserve_view`` keeps
        the view where it is, but only when the new drawing is in the frame
        of the last one.
        """
        if self._showing_borders():
            self._draw_borders(preserve_view)
        else:
            self._draw_raster(preserve_view)

    def _keep_view(self, frame, preserve_view: bool):
        """The limits to restore after a redraw in ``frame``, or None."""
        if (preserve_view and self._view_crs is not None and frame is not None
                and CRS.from_user_input(frame) == self._view_crs):
            return self.ax.get_xlim(), self.ax.get_ylim()
        return None

    def _settle_view(self, frame, view, drew: bool) -> None:
        """Restore ``view`` if there is one, and note what frame is shown."""
        if view is not None:
            self.ax.set_xlim(view[0])
            self.ax.set_ylim(view[1])
        self._view_crs = (CRS.from_user_input(frame)
                          if drew and frame is not None else None)
        self.canvas.draw_idle()

    def _draw_raster(self, preserve_view: bool = True) -> None:
        """The crop if it has run, else the DEM overview; outlines on top."""
        self._drawn_borders = None       # the borders are no longer on screen
        self._lobe_artists = []
        cropped = self.result is not None and self.result.data is not None
        if cropped:
            frame = self.target_crs() if self.needs_warp() else self.raster_crs
        else:
            frame = self.raster_crs or CRS.from_user_input(self.work_crs)
        view = self._keep_view(frame, preserve_view)
        self._drop_colorbar()
        vmin, vmax = self._colour_limits()
        image = None
        if cropped:
            data, step = self._for_display(self.result.data)
            title = (f"Cropped — {self.result.width}x{self.result.height} @ "
                     f"{self.result.res[0]:.0f} m — {frame}")
            if step > 1:
                # Never let the map imply the saved file is this coarse.
                title += f"  (shown 1:{step} — saved file is full resolution)"
            self._clear_ax(self.ax, title)
            left, bottom, right, top = self.result.bounds_m
            image = self.ax.imshow(
                np.ma.masked_equal(data, self.result.nodata), cmap=DEM_CMAP,
                extent=(left, right, bottom, top), origin="upper",
                vmin=vmin, vmax=vmax)
        elif self.overview is not None:
            self._clear_ax(self.ax, (
                f"DEM overview ({self.overview.shape[1]}x"
                f"{self.overview.shape[0]} of {self.raster_shape[0]}x"
                f"{self.raster_shape[1]}) — {self.raster_crs}"))
            image = self.ax.imshow(self.overview, cmap=DEM_CMAP,
                                   extent=self.overview_extent,
                                   origin="upper", vmin=vmin, vmax=vmax)
        else:
            self._clear_ax(self.ax, f"Regions — {frame}")
        if image is not None:
            self._colorbar = self.figure.colorbar(
                image, ax=self.ax, fraction=0.046, label="elevation (m)")
        # Context first and thinner, so the province being cut draws on top.
        # Once cropped only the province is outlined: the crop is the context.
        selected = (self.province_combo.currentText()
                    if self._boundary_is_region else None)
        if not cropped:
            for name, geom in self.surrounding.items():
                self._plot_outline(self.ax, self._outline_in(name, geom, frame),
                                   colour=SURROUND_COLOUR, width=0.8)
            for name, geom in self.targets.items():
                if name != selected:
                    self._plot_outline(self.ax,
                                       self._outline_in(name, geom, frame),
                                       colour=MARK_COLOUR, width=0.5)
        geom = self._boundary_geom(frame)
        if geom is not None:
            self._plot_outline(self.ax, geom)
        self._settle_view(frame, view, cropped or self.overview is not None
                          or bool(self.targets or self.surrounding))

    def _outline_in(self, name, geom, crs):
        """A region reprojected for display, cached -- a province is ~100k
        vertices and the panel redraws on every crop."""
        key = (name, str(crs))
        if key not in self._outline_cache:
            self._outline_cache[key] = (
                geom if CRS.from_user_input(crs) == CRS.from_user_input(
                    self.work_crs)
                else gpd.GeoSeries([geom],
                                   crs=self.work_crs).to_crs(crs).iloc[0])
        return self._outline_cache[key]

    def _draw_borders(self, preserve_view: bool = True) -> None:
        """Tab 2: the borders as defined, or the regions as imported until
        they are -- both in work_crs.

        ``preserve_view`` keeps the map where it is -- a connector edit is
        made zoomed in, and must not throw the map back to full extent.
        """
        frame = self.work_crs
        view = self._keep_view(frame, preserve_view)
        self._drop_colorbar()
        ax = self.ax
        self._drag_artist = None         # cleared with the axes below
        self._lobe_artists = []          # likewise
        d = self.borders
        self._drawn_borders = d
        if d is None:
            self._clear_ax(ax, f"As imported — {len(self.targets)} to print, "
                               f"{len(self.surrounding)} surrounding")
            land = self._draw_background()
            for geom in self.surrounding.values():
                self._fill(ax, geom, SURROUND_COLOUR, alpha=land)
            for geom in self.targets.values():
                self._fill(ax, geom, KEEP_COLOUR, alpha=land)
        else:
            self._clear_ax(ax, self._borders_title())
            land = self._draw_background()
            for name, geom in d.simplified.items():
                if name not in d.targets:
                    self._fill(ax, geom, SURROUND_COLOUR, alpha=land)
            for geom in d.targets.values():
                self._fill(ax, geom, KEEP_COLOUR, alpha=land)
            if d.border is not None:
                self._fill(ax, d.border, CORRIDOR_COLOUR, alpha=0.85)
            self._lobe_artists = self._lobe_layer()
            for colour, segs in ((EDGE_COLOUR, d.coastal_segs),
                                 (SELECT_COLOUR, d.internal_segs)):
                for seg in segs:
                    if len(seg) >= 2:
                        ax.plot(seg[:, 0], seg[:, 1], color=colour,
                                linewidth=0.6)
        ax.autoscale_view()
        self._settle_view(frame, view, bool(d is not None or self.targets
                                            or self.surrounding))

    def _borders_title(self) -> str:
        d = self.borders
        title = f"Defined — {d.settings.width_mm:.2f} mm corridor"
        if d.settings.connectors:
            title += f", {len(d.lobes)} connector(s)"
        return title

    def _lobe_layer(self) -> list:
        """Draw the connectors and the selection; returns what was drawn.

        Not counted into the map's extent: they sit on the corridor, which
        is, and a redraw of this layer alone must not move the view.
        """
        d, ax = self.borders, self.ax
        drawn = []
        # The bridges, slate like the corridor they join; one that no longer
        # joins anything dashed red along the line drawn.
        for i, (bridge, shape) in enumerate(zip(d.bridges,
                                                d.bridge_shapes())):
            picked = i == self._selected_bridge
            if shape is None:
                xs, ys = bridge.line.xy
                drawn += ax.plot(xs, ys, linewidth=1.6, linestyle="--",
                                 zorder=9, color=PICKED_COLOUR if picked
                                 else REFUSED_COLOUR,
                                 scalex=False, scaley=False)
                continue
            for patch in self._fill(ax, shape, CORRIDOR_COLOUR, alpha=0.85,
                                    edge=PICKED_COLOUR if picked else None,
                                    extent=False):
                patch.set_zorder(1.1)
                if picked:
                    patch.set_linewidth(2.0)
                drawn.append(patch)
        if self._bridge_points:
            xs, ys = zip(*self._bridge_points)
            drawn += ax.plot(xs, ys, "o-", linewidth=1.6, markersize=4,
                             zorder=10, color=DRAG_COLOUR,
                             scalex=False, scaley=False)
        if d.lobes:
            # One artist for the lot: a connector is a plain quadrilateral,
            # and 240 patches added one by one were most of an edit's cost.
            # Red until valid: a connector placed by hand may break a rule;
            # pale on a piece taken out of the bar, which it leaves with.
            kept = set(map(id, d.kept_lobes()))
            lobes = PolyCollection(
                [np.asarray(lobe.exterior.coords)[:, :2] for lobe in d.lobes],
                facecolors=[REMOVED_COLOUR if id(lobe) not in kept
                            else INVALID_COLOUR if code else RESULT_COLOUR
                            for lobe, code in zip(d.lobes, d.faults())],
                edgecolors=EDGE_COLOUR, linewidths=0.4, zorder=1.5)
            ax.add_collection(lobes, autolim=False)
            drawn.append(lobes)
        # A piece too big for the bed, filled red over the slate bar -- the
        # reason to add a split -- and under the connectors it carries.
        pieces = d.pieces()
        # Pale and dashed where it is not built: taken out, or carrying no
        # connector to hold it.
        for piece, built in zip(pieces, d.built_flags()):
            if not built:
                for patch in self._fill(ax, piece, REMOVED_COLOUR,
                                        edge=CORRIDOR_COLOUR, extent=False):
                    patch.set_zorder(1.2)
                    patch.set_linestyle("--")
                    drawn.append(patch)
        if d.groups:
            # A group's members pale teal, its fused pieces dark teal, and a
            # members' seam still in a loose piece edged orange: split it.
            for member in (m for g in d.groups for m in g.members):
                for patch in self._fill(ax, d.targets.get(member),
                                        GROUP_LAND_COLOUR, extent=False):
                    patch.set_zorder(1.05)
                    drawn.append(patch)
            for piece, group, gone in zip(pieces, d.group_flags(),
                                          d.removed_flags()):
                if group is not None and not gone:
                    for patch in self._fill(ax, piece, GROUP_COLOUR,
                                            alpha=0.9, extent=False):
                        patch.set_zorder(1.2)
                        drawn.append(patch)
            for piece, loose in zip(pieces, d.straddle_flags()):
                if loose:
                    for patch in self._fill(ax, piece, "none",
                                            edge=STRADDLE_COLOUR,
                                            extent=False):
                        patch.set_zorder(1.3)
                        patch.set_linewidth(2.0)
                        drawn.append(patch)
        for i in d.too_big():
            for patch in self._fill(ax, pieces[i], TOO_BIG_COLOUR,
                                    alpha=0.9, extent=False):
                patch.set_zorder(1.2)
                drawn.append(patch)
        for i, cut in enumerate(d.splits):
            xs, ys = cut.xy
            drawn += ax.plot(xs, ys, linewidth=2.6, zorder=9,
                             color=PICKED_COLOUR if i == self._selected_split
                             else SPLIT_COLOUR,
                             scalex=False, scaley=False)
        if self._selected is not None and self._selected < len(d.lobes):
            xs, ys = d.lobes[self._selected].exterior.xy
            drawn += ax.plot(xs, ys, color=PICKED_COLOUR, linewidth=2.0,
                             zorder=9, scalex=False, scaley=False)
            hx, hy = self._handle_at(self._selected)
            drawn += ax.plot([hx], [hy], "o", color=PICKED_COLOUR,
                             markersize=6, zorder=9, scalex=False,
                             scaley=False)
        return drawn

    def _draw_lobes(self) -> None:
        """Redraw the connectors alone, over the map already drawn.

        An edit changes the connectors and nothing under them, so the
        provinces and the corridor stay as they are: on all of Canada a full
        redraw is ~250 shapes and this is the few that moved.  Falls back to
        the full redraw when the map on screen is not this definition's.
        """
        if self.borders is None or self._drawn_borders is not self.borders:
            self._draw_borders(preserve_view=True)
            return
        for artist in self._lobe_artists:
            artist.remove()
        self._lobe_artists = self._lobe_layer()
        self.ax.set_title(self._borders_title(), fontsize=11)
        self.canvas.draw_idle()

    @staticmethod
    def _fill(ax, geom, face, edge=None, alpha=1.0, extent=True) -> list:
        """Fill a (Multi)Polygon, holes and all, without geopandas plotting;
        returns the patches.

        Added with ``add_artist`` rather than ``add_patch``: the latter works
        out the map's extent by walking every segment of the outline in
        Python, which on all of Canada was 0.8 s of a 0.9 s redraw.  The
        extent is taken from the geometry's bounds instead, when ``extent``.
        """
        patches = []
        for poly in _polys(geom):
            poly = orient(poly, 1.0)      # CCW shell, CW holes: nonzero fill
            path = MplPath.make_compound_path(*(
                MplPath(np.asarray(ring.coords)[:, :2], closed=True)
                for ring in (poly.exterior, *poly.interiors)))
            patch = PathPatch(path, facecolor=face, alpha=alpha,
                              edgecolor=edge or "none", linewidth=0.4)
            ax.add_artist(patch)
            patches.append(patch)
            if extent:
                x0, y0, x1, y1 = poly.bounds
                ax.update_datalim([(x0, y0), (x1, y1)])
        return patches


    def _drop_colorbar(self) -> None:
        """Remove the elevation colorbar *before* its panel is cleared.

        ``ax.clear()`` on the map orphans the colorbar, and a later
        ``remove()`` then dies inside matplotlib -- which made a second crop
        crash whenever any raster setting had changed in between.
        """
        if self._colorbar is not None:
            self._colorbar.remove()
            self._colorbar = None

    @staticmethod
    def _plot_outline(ax, geom, colour=MARK_COLOUR, width=1.2) -> None:
        """
        Draw a boundary as rings only, so the DEM stays visible through it.

        Drawn with bare ``ax.plot`` rather than geopandas: ``.plot()`` reaches
        for ``pyplot``, which this harness never uses (it drives a bare
        ``Figure``), and warns about GUI threads for its trouble.
        """
        polygons = (geom.geoms if geom.geom_type.startswith("Multi")
                    else [geom])
        for poly in polygons:
            for ring in (poly.exterior, *poly.interiors):
                xs, ys = ring.xy
                ax.plot(xs, ys, color=colour, linewidth=width)

    @staticmethod
    def _for_display(data):
        """Stride a large result down for matplotlib; returns (array, step)."""
        pixels = data.size
        if pixels <= MAX_DISPLAY_PX:
            return data, 1
        step = int(np.ceil(np.sqrt(pixels / MAX_DISPLAY_PX)))
        return data[::step, ::step], step

    # -- save ---------------------------------------------------------------
    def _save_dir(self=None) -> str:
        """Where every save dialog starts: a host's folder, or else
        ``paths.stl`` (Data/STL), made if it is not there yet."""
        folder = self._output_dir if self is not None else None
        try:
            folder = folder or DEFAULT_SAVE_DIR
            folder.mkdir(parents=True, exist_ok=True)
            return str(folder)
        except OSError:
            return str(Path.cwd())

    def _borders_dir(self) -> str:
        """Where Save Borders and Load Borders start."""
        return str(self._saved_borders_dir or self._save_dir())

    def _stem(self) -> str:
        return self.boundary_path.stem if self.boundary_path else "terrain"

    def save_geotiff(self) -> None:
        if self.result is None or self.result.path is None:
            return
        default = str(Path(self._save_dir()) / f"{self._stem()}_crop.tif")
        path, _ = QFileDialog.getSaveFileName(
            self, "Save GeoTIFF", default, GEOTIFF_FILTER)
        if not path:
            return
        try:
            # The libs already wrote the real file; copying it means the saved
            # raster is exactly the one just inspected.
            shutil.copyfile(self.result.path, path)
        except Exception as exc:
            log.exception("Save failed")
            QMessageBox.critical(self, "Save failed", str(exc))
            return
        self.status.setText(
            f"Saved {self.result.width} x {self.result.height} px to "
            f"{Path(path).name}.")

    def _wire_saved_settings(self) -> None:
        """Write each kept control back to its key as it is turned.

        Wired after the controls took their saved values, so building the
        window is not mistaken for somebody choosing them.
        """
        printer = tuple(row[1:] for row in SAVED_PRINTER_SETTINGS)
        for key, control in (SAVED_BORDER_SETTINGS + SAVED_TERRAIN_SETTINGS
                             + printer):
            widget = getattr(self, control)
            signal = (widget.toggled if isinstance(widget, QCheckBox)
                      else widget.valueChanged)
            signal.connect(lambda value, key=key: self._remember(key, value))

    def _remember(self, key: str, value) -> None:
        """Note a setting to be written, and restart the clock on writing."""
        self._pending_settings[key] = (value if isinstance(value, (bool, int))
                                       else float(value))
        self._settings_timer.start()

    def _write_settings(self) -> None:
        """Write what has been turned since the last write, and forget it.

        ``update_local`` merges one key at a time, so this cannot clobber what
        another window saved; it swallows its own write errors.
        """
        pending, self._pending_settings = self._pending_settings, {}
        for key, value in pending.items():
            update_local(key, value)

    def closeEvent(self, event) -> None:
        # A box turned in the last half second has not been written yet.
        self._settings_timer.stop()
        self._output_timer.stop()
        self._write_settings()
        self._teardown_thread()
        shutil.rmtree(self._tempdir, ignore_errors=True)
        super().closeEvent(event)


def main() -> int:
    start_logging("terrain_editor")
    app = QApplication(sys.argv)
    set_app_icon(app)
    vispy.use(app="pyside6")          # before the window builds its scene
    window = TerrainEditorTester()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
