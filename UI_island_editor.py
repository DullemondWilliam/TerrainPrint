"""
UI_island_editor.py

A combined visual editor for province island cleanup, folding the three
single-purpose harnesses (``UI_island_merge``, ``UI_island_removal``,
``UI_lake_removal``) into one tool with **undo/redo**.

Workflow
--------
1. **Import GeoJSON …** — load one province file; every polygon part becomes a
   selectable island (worked in EPSG:3347 metres so km / km² are ground units).
2. **Edit** — on a single live canvas (left-drag pans, the arrow keys pan in
   steps — Shift for a long stride, Ctrl for a nudge — and the wheel zooms at
   all times; a left click with no drag toggles an island's selection, and a
   Shift+drag draws a box that adds every island it touches — Ctrl+drag the
   same box takes them away):
   - **Merge** (the *Expansion Merge* group) — bridge two or more clicked
     islands with necks of land;
     **From Gap** first sets the buffer to the least that bridges them.
   - **Bridge** (*Bridge Merge*) — span the clicked islands with straight
     bridges of a fixed printed width instead: the cheapest set that joins them
     all, one per join.
     Where *Merge* thickens whatever coastline its closing distance touches and
     lets the gap decide how wide the neck comes out, a bridge is a rectangle
     you specify — so this is the one to reach for when the printed width is
     the thing that matters.
   - **Draw Bridge** — paint a land bridge by hand at a chosen brush width, for
     the gaps no workable buffer closes (left-drag draws while the mode is on;
     Esc cancels a stroke, or leaves the mode).  Water a stroke seals off stays
     water, as it does under the eraser.
   - **Erase** — the same brush in reverse: rub land out to trim a coastline or
     cut a landmass in two, where removal by island or by area cannot reach.
   - **Remove** — drop the clicked islands; it sits with the selection
     controls, being the end of the same gesture.
   - **Remove Small** — drop every island below the *Min area* threshold.
   - **Amputate** — drop every piece of land narrower than *Min width*, whole
     islets and thin necks alike: what is left is what a disc that wide can
     reach, which is what the printer can actually lay down. On British
     Columbia this is the best repair there is by a wide margin — it leaves no
     island below the width for 0.6% of the land, where *widening* the same
     faults costs three times as much coastline.
   - **Remove Lakes** — strip interior rings (lakes) from the whole province.
3. **Undo / Redo** (Ctrl+Z / Ctrl+Shift+Z) — every edit is one step on a stack.
4. **The side panel** (down the right of the map) — the three standing
   measurements of the document, read against the map rather than done to it:
   what the editing has **cost**, and the two judgements the printer will
   make of the result.  They sit beside the map so they can be watched while
   the coast is cut about, and so that they cost its height nothing.

   **Scores**, first — what the session has cost, against the province
   as it was imported: how much **coast** is left, how much **land**, and how
   much of the print would still **agree** with the original.  The first two
   are arithmetic and follow every edit; the third rasterises both versions at
   a quarter of the nozzle width and sits behind **Recalculate**, because
   running it on every brush stroke would make the editor feel slow.
   **Original**, under it — lay the province as it was imported over the one
   being edited, in purple, at an opacity you set.  Tinted land was there
   before, land with no tint you have added, tint with no land under it you
   have taken away: the Scores figures as a picture.  It draws the *imported*
   file, which undo walks back to and saving does not move.

   **Printability**, under that — mark, in red, every piece of
   land narrower than *Min width*, which is exactly what **Amputate** would
   remove: the layer is the preview of that cut, measured by asking whether a
   disc that wide fits inside the land, so it catches necks, spits and whole
   islets alike.  One width drives both, so the preview and the edit cannot
   disagree.  **Worst patch** frames the largest of them, a one-millimetre
   fault being a few pixels on a map of a whole province.  About half a second
   on the worst province, and asked again whenever the width, the print scale
   or the land changes.
   **Stress**, last — the other judgement: will
   what is left survive being printed and handled?  **Show** marks every neck
   that is *holding land up*, coloured on the **severity** ramp, where **1.0
   means the neck is exactly as wide as its load wants** — so the colour says
   sound, marginal or at risk rather than merely more or less.  This is not
   *Min width* in another colour: width is a property of a place, stress is a
   property of a place and everything it holds up, and Nova Scotia has 338
   patches under a millimetre of which exactly one is load-bearing.
   **Min severity** filters what is drawn without re-measuring anything (zero
   by default, so a sound neck is never mistaken for one the measurement
   missed), and **Worst neck** frames the one most likely to break — a 0.2 mm
   throat being a third of a pixel at province extent.

   **The layer stays live.**  After every edit, undo and redo, the necks the
   change could reach are measured again off the UI thread — the raster is kept,
   so only the tiles the edit touched are redone, which on Nunavut is one tile
   of 675.  At 1:8 000 000 a full run is about a second on Nova Scotia and
   fifteen on Nunavut, and a re-check a fifth of that, with the map panning and
   zooming throughout.  That is what makes this the window where the loop
   closes: here you widen a neck with *Bridge* or the brush and watch the severity come down.
   The marks are cleared the moment the document changes rather than left to go
   stale, because a mark over a coastline that has moved reads as a verdict on
   the one now underneath it.

   What counts as a neck comes from the shared config, so this window and
   ``harnesses/UI_stress_points.py`` cannot drift into
   disagreeing about the same coast.
5. **Save GeoJSON …** — write the province back out, CRS preserved.
6. **Keyboard** — every button carries a shortcut, named at the foot of its
   tooltip. Ctrl+O / Ctrl+S open and save; Ctrl+A, Ctrl+Shift+A and Ctrl+I work
   the selection; the three measurements down the right take F5, F6 and F7 —
   the scores, the thin land and the stress — with W and Shift+W for the worst
   patch and the worst neck; Home, Alt+Left / Alt+Right and
   P / Z move the *view*; and each edit takes the initial of the word that
   tells it apart — G, M, B, S, A, L, D, E, and O for the imported shape —
   with Delete for *Remove*.
   The keys hang on the buttons, so a key is live exactly when its button is:
   no merging with nothing selected. The bare letters give way to a focused
   spin box, which takes the keystrokes it would accept as input before any
   shortcut sees them, so typing a value cannot set off an edit.

**The settings are kept.** Every box in the window -- the buffer, the brush,
the two area and width thresholds, the bridge width and span, the severity
floor, the ghost's opacity and the print scale -- is written back to
``project_config.local.json``
as it is turned, so the next launch starts where the last one left off.  The
gitignored half of the config, because these are what this desk works at; the
tracked file keeps the project's shipped numbers.  Three of the keys are read
by other tools as well, which ``SAVED_SETTINGS`` sets out.

Everything is sized **as it will print**. An editable **Print scale**
(1:8 000 000 to start) sits under the map, bottom right, with a read-only
**km/mm** readout beside it, and the three editing parameters — *Buffer*, *Min area*, *Brush* —
are printed millimetres, converted to ground units through that scale at the
moment they are used. The constraint they express belongs to the paper (the
finest neck a cutter will hold, the smallest island worth printing), so changing
the scale leaves the numbers alone and changes what they are worth. The map
carries two scale bars to match, bottom left: one in km of ground, one in mm of
paper.

**Real Size** takes that literally and zooms the map to its printed size on the
glass, so a province held against the monitor is the province that comes off the
printer. It needs the screen measured first, which ``ScreenRuler.py`` does and
``lib.LIB_screen_calibration`` stores — per monitor, since a calibration is a
statement about one panel. On a monitor never measured, Real Size opens
``ScreenRuler.py``, and zooms once it closes with a measurement taken.

The document is a single geometry; each operation is a ``geometry -> geometry``
transform recorded as a snapshot command, and the selection is remapped onto the
result so a merge leaves the merged landmass selected.

Run with:  python UI_island_editor.py

Reuses ``lib.LIB_shape_scores``, ``lib.LIB_thin_features``,
``lib.LIB_stress_points``,
``lib.LIB_island_merging``,
``lib.LIB_island_bridges``,
``lib.LIB_island_bridging``, ``lib.LIB_island_erasing``,
``lib.LIB_island_removal`` and ``lib.LIB_lake_removal``.  See
``docs/USAGE_GUIDE.md`` for the workflow it is part of.
"""

import logging
import math
import sys
import time
from pathlib import Path

import geopandas as gpd
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.backends.backend_qtagg import \
    NavigationToolbar2QT as NavigationToolbar
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle
from shapely.geometry import MultiPolygon, Point, box
from shapely.ops import unary_union

from PySide6.QtCore import QEvent, QObject, QProcess, QThread, QTimer, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut, QUndoCommand, QUndoStack
from PySide6.QtWidgets import (QApplication, QDoubleSpinBox, QFileDialog,
                               QFrame, QGridLayout, QGroupBox, QHBoxLayout,
                               QLabel, QLineEdit, QMainWindow, QMessageBox,
                               QProgressBar, QPushButton, QSizePolicy,
                               QSlider, QSpinBox, QVBoxLayout, QWidget)

from lib.LIB_app_icon import set_app_icon
from lib.LIB_app_log import start_logging
from lib.LIB_island_bridges import (BridgeParams, apply_bridges,
                                    load_bridge_params,
                                    plan_bridges)
from lib.LIB_island_bridging import draw_bridge
from lib.LIB_island_erasing import erase_stroke
from lib.LIB_island_merging import merge_islands, _polygons
from lib.LIB_island_metrics import (bridging_buffer_km, closest_pair,
                                    gap_range_km, landmass_count)
from lib.LIB_island_removal import is_below_area, remove_small_islands
from lib.LIB_lake_removal import remove_lakes
from lib.LIB_map_scale import (grouped as _grouped, km_per_mm as _km_per_mm_at,
                               scale_bars, to_km2 as _to_km2_at,
                               to_km as _to_km_at, to_mm as _to_mm_at)
from lib.LIB_project_config import get as cfg, load_files, settings_files
from lib.LIB_project_config import shipped, update_local
from lib.LIB_shape_scores import (ScoreParams, land_mm2, load_score_params,
                                  outline_mm,
                                  score_shapes)
from lib.LIB_stress_points import (StressParams, load_stress_params,
                                   restress, stress_points)
from lib.LIB_thin_features import (ThinParams, ThinReport, load_thin_params,
                                   printable,
                                   thin_features)
from lib.LIB_screen_calibration import (MM_PER_INCH, load_config,
                                        load_saved_ppi, monitor_at,
                                        px_per_mm)

GEOJSON_FILTER = "GeoJSON (*.geojson *.json);;All files (*)"
#: The print CRS unless a host sets ``work_crs`` (Statistics Canada Lambert,
#: metres). Islands are worked in
#: metres so the km buffer / km² threshold are real ground units, then
#: reprojected back to the source CRS on save.
EPSG_METRIC = cfg("crs.working")

#: Where the file dialogs start, resolved next to this script (raw provinces
#: in, island-edited outputs out).
_ROOT = Path(__file__).resolve().parent
DEFAULT_LOAD_DIR = _ROOT / cfg("paths.provinces_in")
DEFAULT_SAVE_DIR = _ROOT / cfg("paths.provinces_out")
#: The tool that measures a monitor, which Real Size opens when it must.
SCREEN_RULER = _ROOT / "ScreenRuler.py"

ISLAND_COLOUR = "#AED6F1"     # ordinary islands
SELECT_COLOUR = "#F5B041"     # clicked / selected islands
REMOVE_COLOUR = "#E6787A"     # land on its way out: below the area threshold,
                              # or under the eraser's stroke
BRIDGE_COLOUR = "#7D6608"     # a brush stroke being drawn
EDGE_COLOUR = "#1B4F72"
SELECT_EDGE = "#B9770E"
REMOVE_EDGE = "#943126"
SCALE_COLOUR = "#2C3E50"      # the map's scale bars, darker than any island

#: The map carries two scale bars: what a distance measures on the ground, and
#: what it comes out as on paper once the province is printed at the reduction
#: below. 1:8 000 000 fits a whole province on a desk-sized sheet, which is the
#: project's working figure; the toolbar's spin box moves it.
DEFAULT_PRINT_SCALE = shipped("print.scale")
PRINT_SCALE_MIN, PRINT_SCALE_MAX = 1_000, 500_000_000
PRINT_SCALE_STEP = 500_000

#: The editing parameters, as ``(lo, hi, default, decimals, step)`` for ``_spin``.
#:
#: They are stated as **printed** sizes and converted to ground units through the
#: print scale at the moment of use, because that is what the constraint actually
#: is: the finest neck a cutter will hold, the smallest island worth a piece of
#: paper.  A constraint of that kind does not move when the scale does — the
#: ground distance standing behind it is what moves — so the scale never rewrites
#: these boxes, it only changes what they are worth.
#:
#: The defaults are what the tool shipped with in km, converted at 1:8 000 000:
#: a 0.25 mm buffer is 2 km there and a 0.125 mm brush is 1 km.  Three decimals
#: resolve 0.001 mm, which at that scale is 8 m — finer than the 10 m the old km
#: boxes could state; area gets a fourth because a squared unit needs it.
BUFFER_MM = (0.0, 50.0, shipped("island_editor.buffer_mm"), 3, 0.05)
BRUSH_MM = (0.001, 25.0, shipped("island_editor.brush_mm"), 3, 0.05)
AREA_MM2 = (0.0, 10_000.0, shipped("island_editor.min_area_mm2"), 4, 0.01)

#: The bridge parameters, same shape and same reasoning: printed sizes, worth
#: whatever the print scale makes them worth. Only the two that decide the
#: outcome are on the toolbar -- the width the bridge comes out at, and how far
#: it may reach. The rest of ``BridgeParams`` (sampling pitch, the scoring
#: penalties, the anchorage floor, the slenderness limit, the branch mass one
#: bridge is reckoned to hold) keep their
#: ``bridges.*`` defaults, and ``harnesses/UI_island_bridges.py`` is where they
#: are turned. The width also settles the shape of the ends: each is a
#: semicircle of half that radius, centred on the landing.
BRIDGE_WIDTH_MM = (0.0, 50.0, shipped("bridges.width_mm"), 3, 0.05)
BRIDGE_SPAN_MM = (0.0, 200.0, shipped("bridges.max_span_mm"), 2, 0.5)

#: The narrowest land worth printing, for **Amputate**. Its own knob rather
#: than the bridge width, because the two are different kinds of number: the
#: bridge width is a size you build to, this is a limit you measure against.
MIN_WIDTH_MM = (0.0, 50.0, shipped("thin.width_mm"), 3, 0.05)

#: What the side panel is made wide enough for, measured in the scoreboard's
#: own monospace font rather than guessed at in pixels.
#:
#: It is the **aligned table** at its widest -- a seven-figure area either side
#: of the arrow, which is a whole province at a very fine print scale -- and
#: deliberately not the widest line the panel can produce. That is the
#: agreement row, which carries a computed pixel size (``0.288352 mm/px
#: coarsened`` on a real run) and so has no bounded width at all; sizing to it
#: would have cost the map 300 px to spare one row a fold. The table keeps its
#: columns, the agreement row wraps when it must, and the map keeps the rest.
SCORES_WIDEST = "Land  1,234,567.8 → 1,234,567.8 mm²   -12.3%"

#: Room for the group box's frame and margins either side of that line.
SIDE_PADDING_PX = 28

#: The province as it was imported, drawn over the edits as a ghost. A hue of
#: its own: every other colour on this map means something about the land as it
#: is now -- selected, below the area, too thin, a neck at risk -- and this one
#: is the only mark about land that may no longer be there.
ORIGINAL_COLOUR = "#7D3C98"
ORIGINAL_EDGE = "#4A235A"

#: How strongly it is drawn, as ``(lo, hi, default)`` in percent. Kept in the
#: config like the rest of the window's settings, because how hard you want to
#: be looking at it is a preference and not a property of the file.
ORIGINAL_OPACITY = (0, 100, shipped("island_editor.original_opacity"))

#: Land too thin to print. A saturated red rather than the palette's softer
#: ``REMOVE_COLOUR``, because a patch can be a printed millimetre across: what
#: marks it has to win against the island fill under it at a zoom where it is
#: only a few pixels wide.
THIN_COLOUR = "#C0392B"

#: Stroke on a thin patch, in points. The fill alone is sub-pixel at province
#: zoom -- a patch a printed millimetre across is drawn as a line rather than
#: as nothing. The mark sits exactly where the fault is; only its rendered
#: width is generous.
THIN_LINEWIDTH = 0.9

#: What share of the view the worst patch takes up once framed. Small enough to
#: keep its surroundings on screen -- a fault means nothing without the land
#: around it.
THIN_ZOOM_SHARE = 0.15

#: The severity ramp for the stress layer, and the marks drawn on it. Severity
#: is a **state** -- sound, marginal, at risk -- rather than a plain magnitude,
#: so it takes the reserved good-to-critical scale, and the two middle stops sit
#: either side of the midpoint so that, with the ramp running to twice the
#: anchor, **severity 1.0 lands on the hue change**: anything warm is a neck
#: thinner than its load wants.
#:
#: Spelled out here because none of these windows should import another for a
#: colour -- ``harnesses/UI_stress_points.py`` holds the other copy, and
#: ``tests/test_island_editor_stress.py`` holds the two in step.
SEVERITY_STOPS = ((0.00, "#0ca30c"),      # good
                  (0.42, "#fab219"),      # warning
                  (0.58, "#ec835a"),      # serious
                  (1.00, "#d03b3b"))      # critical
SEVERITY_CMAP = LinearSegmentedColormap.from_list(
    "severity", [(at, hex_) for at, hex_ in SEVERITY_STOPS])

#: Where the ramp tops out, as a multiple of the anchor. Clipped on purpose:
#: Nunavut's worst neck is severity 4.3, and letting one province set the top of
#: the scale would flatten every other one to the same green.
STRESS_VMAX = 2.0

#: Ink under every stress mark, so a severity colour stays legible wherever it
#: lands -- including over an island's own selection orange.
STRESS_CASING = "#17202A"

#: The ring on a neck that is at risk, in points, and the stroke on a throat
#: bar. Screen units, because a neck is a *place*: at the zoom a province is
#: read at, the honest extent of the worst of them is a fraction of a pixel.
STRESS_MARKER_PT = 9.0
STRESS_LINEWIDTH = 1.6

#: The smallest severity worth drawing, as ``(lo, hi, default, decimals, step)``.
#: From the shared config, like the rest of the stress settings, so the floor is
#: set once for this window and the harness.
#:
#: **Zero by default: draw every neck the measurement found.** A floor that
#: quietly removes the evidence is worse than a busier map -- a sound neck
#: filtered out is indistinguishable from one the measurement never found, and
#: in a tool where the next thing you do is cut the coast about, that is the
#: wrong doubt to leave standing.
STRESS_SEVERITY = (0.0, 20.0, shipped("stress.report_above"), 2, 0.25)

#: How much of the map to show when framing a neck, in printed millimetres. A
#: floor rather than a share of the neck: a throat is a fraction of a millimetre
#: and framing it tightly would show nothing but the throat, where what makes it
#: a neck is the land either side.
STRESS_ZOOM_MM = 16.0

#: Which entry keeps its value, and under which configuration key.
#:
#: Every one of these is a **setting** rather than a property of the file open
#: at the time: what the printer can hold, how wide a causeway you build, what
#: reduction you work at.  They were read from the config at launch and thrown
#: away on exit, so a brush width dialled in on Monday was gone by Tuesday.
#: Now the window writes each one back as it is turned.
#:
#: Written to ``project_config.local.json``, the gitignored half, because this
#: is what *this desk* works at -- the tracked file stays the project's shipped
#: numbers and a reviewable diff.  ``harnesses/UI_stress_points.py`` saves its
#: own settings the same way and to the same place.
#:
#: One of these keys is read by more than this window, which is worth knowing
#: before turning it: ``bridges.width_mm`` is also the width
#: ``LIB_stress_points`` calibrates severity against -- "what one bridge of
#: this width is reckoned to hold" -- so building wider bridges does move every
#: severity figure, by the same model that put the number there.
SAVED_SETTINGS = (
    ("island_editor.buffer_mm", "buffer_spin"),
    ("island_editor.brush_mm", "brush_spin"),
    ("island_editor.min_area_mm2", "area_spin"),
    ("thin.width_mm", "width_spin"),
    ("bridges.width_mm", "bridge_width_spin"),
    ("bridges.max_span_mm", "bridge_span_spin"),
    ("stress.report_above", "stress_spin"),
    ("print.scale", "scale_spin"),
    ("island_editor.original_opacity", "opacity_slider"),
)

#: How long after the last turn of a box the settings are written, in ms.
#: A spin box emits a value per step, so holding an arrow key down walks
#: through a dozen of them; coalescing means one file write for the gesture
#: rather than one per value, and the pause is short enough that the window
#: has always saved by the time a hand reaches the next control.
SETTINGS_WRITE_MS = 500

#: Scale-bar geometry, in fractions of the axes. The bars sit in the bottom-left
#: corner — the km bar above the mm one — and each aims to span ``SCALE_SPAN`` of
#: the view before being rounded down to a whole number of its own unit, which
#: leaves it somewhere between half that and all of it.
SCALE_X = 0.02
SCALE_Y = (0.105, 0.045)
SCALE_SPAN = 0.22
SCALE_CAP = 0.012             # half-height of a bar's end ticks
SCALE_GAP = 0.008             # bar to label
SCALE_FONT_PT = 8

#: The two freehand brush modes, and the value meaning neither. A stroke is
#: always either laying land down or lifting it off, so the buttons are a radio
#: pair in all but name: entering one mode leaves the other.
DRAW, ERASE = "draw", "erase"

#: How far the mouse may travel between press and release and still count as a
#: click rather than a pan — a few pixels of hand tremor must not eat a
#: selection, and no real drag is this short.
PAN_SLOP_PX = 4

#: The two things a selection box can do to the islands it touches, chosen by
#: the modifier held as the drag starts: Shift adds them, Ctrl takes them away.
#: Plain drag stays a pan, so the box costs the map none of its navigation.
BOX_ADD, BOX_REMOVE = "add", "remove"

#: How many points larger than the interface default the status line runs. It
#: carries the landmass counts and the result of every operation, and is read
#: mid-edit from across the desk, so it is the one label worth setting above the
#: size of the surrounding chrome.
STATUS_POINT_BUMP = 2

#: How far one arrow-key press pans, as a fraction of the visible span. A
#: fraction rather than a ground distance keeps the step honest at every zoom —
#: it moves the same amount of *screen* whether the view holds a whole province
#: or a single strait. Shift crosses the view in two presses; Ctrl nudges.
PAN_STEP = 0.10
PAN_STEP_COARSE = 0.50
PAN_STEP_FINE = 0.02

#: Above this many selected landmasses the gap is left unmeasured. Comparing
#: every pair is quadratic — 50 selected is ~1 200 pairs and about 55 ms, but
#: the 223 landmasses of Nunavut are ~25 000 pairs and over two seconds, and
#: stalling the status line on ‘Select All’ would be worse than staying quiet.
GAP_MAX_SELECTION = 50

# The canvas keeps ``aspect="equal", adjustable="datalim"`` so the map always
# fills the widget: matplotlib widens the view rather than shrinking the axes
# box. It logs a warning each time it does that, which here is the intended
# behaviour on every zoom / resize, so drop just that message.
log = logging.getLogger(__name__)

logging.getLogger("matplotlib.axes._base").addFilter(
    lambda record: "to fulfill fixed data aspect" not in record.getMessage())


def _dir_or_cwd(path: Path) -> str:
    """Directory as a string if it exists, else fall back to the cwd."""
    return str(path if path.is_dir() else Path.cwd())


def _as_multi(geom):
    """Normalise any polygonal geometry to a MultiPolygon (None if empty)."""
    parts = _polygons(geom)
    return MultiPolygon(parts) if parts else None


def _differs(a, b) -> bool:
    """Whether two geometries differ by value (cheap identity check first)."""
    if a is b:
        return False
    try:
        return a.wkb != b.wkb
    except Exception:
        return True


#: The navigation tools worth keeping, and the tooltips worth rewording. Module
#: level because a class-body comprehension cannot see its own class attributes.
_NAV_KEEP = ("Home", "Back", "Forward", "Pan", "Zoom")
_NAV_TIPS = {"Back": "Back to the previous view (this is not Undo)",
             "Forward": "Forward to the next view (this is not Redo)"}
#: …and the keys they answer to. Back and Forward take the browser sequences
#: every desktop already spells the same way; Home takes the key of its name.
#: They step the *view* history, so they are deliberately nowhere near Ctrl+Z.
#: Pan and Zoom are modes like the brushes and take a bare initial as those do —
#: and P earns its keeping: with a brush on, the toolbar's pan tool is the only
#: way left to drag the map.
_NAV_KEYS = {"Home": "Home", "Back": "Alt+Left", "Forward": "Alt+Right",
             "Pan": "P", "Zoom": "Z"}


class ScreenRulerLauncher(QObject):
    """
    ``ScreenRuler.py`` in a process of its own, one at a time.

    It is a Tk program, and Tk cannot share Qt's event loop, so it runs beside
    the window rather than in it. Whoever opened it is called back when it
    closes, to look for the measurement it may have saved.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._process = None
        self._on_closed = None
        self._on_failed = None

    @property
    def running(self) -> bool:
        return self._process is not None

    def open(self, on_closed, on_failed) -> bool:
        """Start the ruler; False if it is already open."""
        if self._process is not None:
            return False
        self._on_closed, self._on_failed = on_closed, on_failed
        process = self._process = QProcess(self)
        process.setWorkingDirectory(str(_ROOT))
        process.finished.connect(lambda *_: self._finish(self._on_closed))
        process.errorOccurred.connect(self._on_error)
        self._launch(process)
        return True

    def _launch(self, process) -> None:
        process.start(sys.executable, [str(SCREEN_RULER)])

    def _on_error(self, error) -> None:
        # Only a failure to start ends it here; ``finished`` reports the rest.
        if error == QProcess.ProcessError.FailedToStart:
            message = self._process.errorString() if self._process else ""
            self._finish(lambda: self._on_failed(message))

    def _finish(self, callback) -> None:
        if self._process is None:
            return
        self._process.deleteLater()
        self._process = None
        if callback is not None:
            callback()


class MapToolbar(NavigationToolbar):
    """
    Matplotlib's navigation toolbar, minus the tools that fight this window.

    ``Subplots`` and ``Customize`` edit the axes margins and aspect that the
    editor sets deliberately — they can undo the edge-to-edge map that
    ``subplots_adjust`` and ``_style_axis`` exist to produce.  ``Save`` writes a
    PNG of the figure, which sits one button away from **Save GeoJSON …** and
    does something entirely different with the same word.

    ``Back``/``Forward`` step the *view* history, not the edit history; their
    tooltips say so, because two arrows next to Undo/Redo invite the reading.
    """

    toolitems = [(text, _NAV_TIPS.get(text, tip), image, callback)
                 for text, tip, image, callback in NavigationToolbar.toolitems
                 if text in _NAV_KEEP]


class BridgeWorker(QObject):
    """Plans and applies the bridges off the UI thread.

    The only long operation in the editor: every candidate landing on every
    coastline in range is scored, which is 8 s on a whole-province selection in
    British Columbia and 102 s in Nunavut.  A wait cursor over that reads as a
    hang, and the editor is the tool people sit in.

    It is handed geometry, never the document: shapely geometries are immutable
    and the editor's controls are locked while this runs, so the worker cannot
    be looking at something the window has since changed.
    """

    done = Signal(object, object)          # BridgePlan, bridged geometry
    failed = Signal(str)

    def __init__(self, chosen, everything, obstacles, params):
        super().__init__()
        self._chosen = chosen
        self._everything = everything
        self._obstacles = obstacles
        self._params = params

    def run(self) -> None:
        try:
            plan = plan_bridges(self._chosen, self._params,
                                obstacles=self._obstacles)
            # Unioned onto the whole document, not onto the selection: a strait
            # a bridge encloses is then judged against the real coastline, and
            # the islands nobody selected come through untouched.
            geom = apply_bridges(self._everything, plan.bridges)
        except Exception as exc:
            log.exception("%s failed", type(self).__name__)
            self.failed.emit(str(exc))
            return
        self.done.emit(plan, geom)


class StressWorker(QObject):
    """Measures the load-bearing necks off the UI thread.

    Two jobs, not one, because they are different questions: measure this
    province from scratch, or measure it **again** after an edit, reusing the
    raster the last answer was worked on.  The second is why the lib hands its
    grid back, and it is what makes a live layer affordable here.  Measured in
    this window at 1:8,000,000: a full run is 0.7 s on Nova Scotia and 15 s on
    Nunavut, where the edit after it re-checks **one tile of 675** and costs
    3 s -- and the window pans and zooms throughout either.

    ``restress`` is handed the *geometry* rather than a painted raster, so it
    burns the document onto the cached transform and works out what changed by
    XOR -- a conservative superset by construction, which is the one thing that
    must not be got wrong here, since too small an answer is silently wrong.  It
    falls back to a full run on its own when the grid cannot serve: a different
    print scale, or land drawn outside the grid's margin.

    **It mutates the grid it is given**, so only one of these may be in flight
    at a time, and a failed run's grid is thrown away rather than reused.
    """

    done = Signal(object, float)           # StressReport, seconds
    failed = Signal(str)

    def __init__(self, geom, params, grid=None):
        super().__init__()
        self._geom = geom
        self._params = params
        self._grid = grid

    def run(self) -> None:
        try:
            started = time.perf_counter()
            if self._grid is not None:
                report = restress(self._grid, geom=self._geom,
                                  params=self._params)
            else:
                report = stress_points(self._geom, self._params)
        except Exception as exc:
            log.exception("%s failed", type(self).__name__)
            self.failed.emit(str(exc))
            return
        self.done.emit(report, time.perf_counter() - started)


class EditCommand(QUndoCommand):
    """
    One undoable edit: swap the editor's document (and selection) between the
    geometry snapshots captured before and after the operation.

    Snapshot-based like ``app.commands`` — the lib operations always return new
    geometry, so holding references is cheap and exact and undo never recomputes.
    """

    def __init__(self, editor, text, before_doc, after_doc, before_sel, after_sel):
        super().__init__(text)
        self._e = editor
        self._before_doc = before_doc
        self._after_doc = after_doc
        self._before_sel = list(before_sel)
        self._after_sel = list(after_sel)

    # QUndoStack.push() calls redo() immediately, which applies the result.
    def redo(self) -> None:
        self._e._set_state(self._after_doc, self._after_sel)

    def undo(self) -> None:
        self._e._set_state(self._before_doc, self._before_sel)


class IslandEditor(QMainWindow):

    def __init__(self):
        super().__init__()
        self.resize(1180, 720)

        # -- state ----------------------------------------------------------
        self.doc = None                    # the province, one MultiPolygon (EPSG:3347)
        #: The province as it was imported. The Scores panel measures against
        #: this and nothing else -- saving does not move the baseline, because
        #: the question the panel answers is "what have I given up?", and that
        #: is asked of the source file however many times it has been written.
        self.original_doc = None
        self._scores = None                # last rasterised comparison
        self._scores_doc = None            # document it was measured on
        self._scores_scale = None          # print scale it was measured at
        self.parts: list = []              # the document's polygon parts (islands)
        self.selected: list[int] = []      # indices into ``parts``
        self.source_path: Path | None = None
        self.save_path: Path | None = None # where Save writes, set by a host window
        self.source_crs = None             # CRS to save back into
        self.work_crs = EPSG_METRIC        # metres; a host window may change it
        self.source_attrs: dict = {}       # non-geometry fields of the source feature
        self.undo_stack = QUndoStack(self)
        self._grab = None                  # anchor of an in-progress left-drag
        self._dragged = False              # whether that drag has passed PAN_SLOP_PX
        self._box = None                   # [op, x0, y0, x1, y1] of an in-progress selection box
        self._box_patch = None             # the rectangle previewing that box
        self._brush_mode = None            # DRAW, ERASE, or None (neither)
        self._stroke = None                # points of an in-progress brush stroke
        self._preview = None               # the artist previewing that stroke
        self._gap_doc = None               # document the cached gap was measured on
        self._gap_sel: tuple = ()          # selection it was measured for
        self._gap_text = ""                # its status-line fragment
        self._scale_artists: list = []     # (bar, label) pairs, one per scale
        self._scale_key = None             # what those were last laid out for
        self._bridge_thread: QThread | None = None
        self._bridge_worker = None         # the plan in flight, if any
        self._stress_thread: QThread | None = None
        self._stress_worker = None         # the measurement in flight, if any
        #: The last report, or None when the necks would be of a document that
        #: has since been edited. Cleared rather than kept: a mark left over an
        #: old coastline is the one failure a layer like this must not have,
        #: because it reads as a verdict on the coast now underneath it.
        self._stress = None
        #: The raster to hand back to ``restress``, kept across edits and
        #: dropped when the layer goes off -- 51 MB on Nunavut, worth paying
        #: while the necks are on screen and not a moment longer.
        self._stress_grid = None
        self._stress_again = False         # the document moved mid-measurement
        self._stress_opened = None         # which opened file that run belongs to
        #: The thin land, and what it was measured on: the document by
        #: reference and the ground radius, which is what the measurement
        #: actually used -- turning the print scale changes the answer exactly
        #: as turning Min width does, and a cache keyed on the printed width
        #: alone would keep serving the old marks.
        self._thin = None
        self._thin_doc = None
        self._thin_key = None
        #: Settings turned but not yet written, and the timer that writes
        #: them. See SAVED_SETTINGS.
        self._pending_settings: dict = {}
        self._settings_timer = QTimer(self)
        self._settings_timer.setSingleShot(True)
        self._settings_timer.setInterval(SETTINGS_WRITE_MS)
        self._settings_timer.timeout.connect(self._write_settings)

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(8, 6, 8, 4)   # give the canvas the spare pixels
        root.setSpacing(4)

        # The print scale is laid out under the map with the other view
        # controls, but it is built here, ahead of the canvas: the map's scale
        # bars read it on every draw, and the first draw is scheduled from
        # ``_style_axis`` below.
        self.scale_spin = QSpinBox()
        self.scale_spin.setRange(PRINT_SCALE_MIN, PRINT_SCALE_MAX)
        self.scale_spin.setSingleStep(PRINT_SCALE_STEP)
        self.scale_spin.setValue(DEFAULT_PRINT_SCALE)
        self.scale_spin.setGroupSeparatorShown(True)
        self.scale_spin.setPrefix("1 : ")
        self.scale_spin.setToolTip(
            "Reduction the province is printed at, as 1:N. It sets the map's "
            "millimetre scale bar — what a ground distance measures on paper — "
            "and changes nothing about the geometry.")
        # The ratio says everything but says it in the units of neither end of
        # the work — this is the same figure in the ones actually reached for
        # while editing, where the brush and the gaps are already in km.
        self.perkm_box = QLineEdit(self._perkm_text())
        self.perkm_box.setReadOnly(True)
        self.perkm_box.setToolTip(
            "Ground kilometres under one printed millimetre, at the scale on "
            "the left. Read-only — set the scale to change it.")
        # Sized from the font rather than a pixel count, so it still fits the
        # widest reading this box can hold on whatever theme is in force.
        self.perkm_box.setFixedWidth(
            self.perkm_box.fontMetrics().horizontalAdvance("000.00 km/mm") + 16)
        self.scale_spin.valueChanged.connect(self._on_print_scale)

        # The one control that takes the print scale literally, by putting the
        # map on the glass at the size it will come off the printer.
        self.btn_real = self._button("Real Size", self.zoom_to_real_size,
                                     enabled=False)
        self.btn_real.setToolTip(
            "Zoom so the map is its printed size: a millimetre on screen "
            "becomes a millimetre on paper, at the scale on the left. Needs "
            "this monitor measured first — on one never measured it opens "
            "ScreenRuler.py, and zooms once that has measured it.")
        self.ruler = ScreenRulerLauncher(self)

        # -- single live canvas ---------------------------------------------
        # Built before the toolbars because the view tools belong to the canvas
        # and are laid out under it, in the same row as the status line.
        # The caption lives in a label rather than an axes title so the axes can
        # take the whole figure; the map then fills the window edge to edge.
        self.caption = QLabel()
        self.caption.setStyleSheet("color:#555;")
        self.figure = Figure(figsize=(10, 6))
        self.figure.subplots_adjust(left=0, right=1, bottom=0, top=1)
        self.canvas = FigureCanvasQTAgg(self.figure)
        # Matplotlib only gives the canvas a focus policy in its own managed
        # (pyplot) window; embedded like this it keeps Qt's default NoFocus, so
        # clicking the map would move no keyboard focus at all and leave it
        # parked wherever it last was — a spin box, typically, which then eats
        # the undo/redo shortcuts wired below.
        self.canvas.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.ax = self.figure.add_subplot(1, 1, 1)
        self._style_axis("Import a province GeoJSON to begin")
        self.nav = MapToolbar(self.canvas, self)
        self.canvas.mpl_connect("scroll_event", self._on_scroll)
        self.canvas.mpl_connect("button_press_event", self._on_press)
        self.canvas.mpl_connect("motion_notify_event", self._on_motion)
        self.canvas.mpl_connect("button_release_event", self._on_release)
        self.canvas.mpl_connect("draw_event", self._on_draw)

        # -- row 1: the document ---------------------------------------------
        # The file and the history, and nothing else: what is open, and where in
        # the editing of it you are. The controls that move or measure the *map*
        # are not document controls at all and live under it (see ``foot``).
        top = QHBoxLayout()
        self.btn_import = self._button("Import GeoJSON …", self.import_geojson)
        self.btn_save = self._button("Save GeoJSON …", self.save_geojson, enabled=False)
        self.btn_undo = self._button("Undo", self.undo_stack.undo, enabled=False)
        self.btn_undo.setToolTip("Step back through the edit history.")
        self.btn_redo = self._button("Redo", self.undo_stack.redo, enabled=False)
        self.btn_redo.setToolTip("Step forward again through the edit history.")
        for widget in (self.btn_import, self.btn_save, self._separator(),
                       self.btn_undo, self.btn_redo):
            top.addWidget(widget)
        top.addStretch(1)

        # -- rows 2 and 3: the editing controls -------------------------------
        # Built here, laid out below. Every group title names something about
        # the edit — what it is pointed at, or how it works — which lets the
        # buttons drop the qualifier from their own labels ("Merge", not "Merge
        # Selected"; "Remove", not "Remove Selected").
        self.btn_select_all = self._button("All", self.select_all, enabled=False)
        self.btn_select_all.setToolTip("Select every island.")
        self.btn_clear = self._button("None", self.clear_selection, enabled=False)
        self.btn_clear.setToolTip("Clear the selection.")
        # Picking out the few islands to keep is often far quicker than clicking
        # the many to drop, and this turns the one into the other.
        self.btn_invert = self._button("Invert", self.invert_selection, enabled=False)
        self.btn_invert.setToolTip(
            "Swap selected for unselected: click the islands to keep, then "
            "invert to have every other one selected instead.")
        # Left unstyled deliberately: it inherits the palette, so it stays
        # legible on a dark theme. The group title carries the hierarchy.
        self.lbl_count = QLabel()
        # …and given a fixed width, because its text changes on every click.
        # "none selected" is 20 px wider than "3 selected", so the group box
        # breathed in and out and slid ‘Whole province’ sideways each time the
        # selection went empty or stopped being empty. Reserving the room up
        # front costs those pixels once. Measured from the font rather than
        # guessed, as the km/mm box is, so it survives a theme with a wider
        # one; four digits is more islands than any province has (Nunavut, the
        # worst of them, is 223 parts).
        self.lbl_count.setFixedWidth(max(
            self.lbl_count.fontMetrics().horizontalAdvance(text)
            for text in ("none selected", "8888 selected")) + 4)

        self.buffer_spin = self._spin(*BUFFER_MM,
            "Merge closing distance, as it will print (mm). Islands closer than "
            "twice this bridge. The km/mm box under the map, beside the print "
            "scale, says "
            "what one millimetre is worth on the ground.")
        self.btn_gap = self._button("From Gap", self.buffer_from_gap, enabled=False)
        self.btn_gap.setToolTip(
            "Set the buffer to the least that actually bridges the closest pair "
            "of selected islands, measured against their coastlines.")
        self.btn_merge = self._button("Merge", self.merge_selected, enabled=False)
        self.btn_merge.setToolTip("Bridge the selected islands with necks of land.")
        self.btn_remove_sel = self._button("Remove", self.remove_selected, enabled=False)
        self.btn_remove_sel.setToolTip("Drop the selected islands.")

        # Bridging is the deliberate counterpart to merging, and wants its own
        # group rather than two more boxes in a crowded one: a merge is told a
        # closing distance and hands back whatever necks that produces, while a
        # bridge is told the width it must come out at. They are different
        # questions about the same selection.
        self.bridge_width_spin = self._spin(*BRIDGE_WIDTH_MM,
            "Width every bridge comes out at, as it will print (mm) — a "
            "specification, not a consequence of the gap the way the merge "
            "buffer is. The km/mm box under the map, beside the print scale, says "
            "what one "
            "millimetre is worth on the ground.")
        self.bridge_span_spin = self._spin(*BRIDGE_SPAN_MM,
            "The longest crossing a bridge may span, printed (mm). It also "
            "decides what is left alone: selected islands further apart than "
            "this stay separate rather than being joined by something too thin "
            "to print.")
        self.btn_bridge = self._button("Bridge", self.bridge_selected,
                                       enabled=False)
        self.btn_bridge.setToolTip(
            "Span the selected islands with straight bridges of the width on "
            "the left: the cheapest set that joins them all, one bridge per "
            "join, each placed where it lands squarely on both shores. A pair "
            "presenting each other a long coastline gets a second bridge, "
            "because one alone would let them pivot; the water caught between "
            "the two is kept (use ‘Remove Lakes’ if you did not want it). "
            "Islands you did not select are never bridged *across*. Planning "
            "reads every candidate landing, so a large selection takes a few "
            "seconds.")

        self.area_spin = self._spin(*AREA_MM2,
            "Islands whose printed area falls below this (mm² at the print "
            "scale) are marked and removed by ‘Remove Small’.")
        self.area_spin.valueChanged.connect(self._on_threshold)
        self.btn_remove_small = self._button("Remove Small", self.remove_small, enabled=False)
        # Amputate sits with Remove Small rather than in a group of its own:
        # both drop unprintable land wholesale, and they are the two halves of
        # the same question -- one goes by area, the other by width, and the
        # width one also reaches the necks inside a landmass that no
        # island-at-a-time removal can touch.
        self.width_spin = self._spin(*MIN_WIDTH_MM,
            "Land narrower than this, as it will print (mm), is what "
            "‘Amputate’ removes — and what Printability, down the right, marks "
            "in red. One width: see it, then take it. The km/mm box under the "
            "map, beside the print scale, says "
            "what one millimetre is worth on the ground.")
        self.width_spin.valueChanged.connect(self._on_min_width)
        self.btn_amputate = self._button("Amputate", self.amputate,
                                         enabled=False)
        self.btn_amputate.setToolTip(
            "Drop every piece of land narrower than the width on the left — "
            "thin necks, spits and whole islets alike. What is left is what a "
            "disc that wide can reach, which is what the printer can lay "
            "down.\n\n"
            "Counter-intuitive but measured: removing the thin land keeps more "
            "coastline than widening it would, because these faults are "
            "slivers and inflating a sliver eats the coast around it.\n\n"
            "Press ‘Show’ under Printability, down the right, to see exactly "
            "what this will take before you take it: the layer marks the same "
            "width this removes.")
        self.btn_lakes = self._button("Remove Lakes", self.remove_lakes_action, enabled=False)

        # The brush is the manual counterpart to the two heuristics either side
        # of it. Merge only ever adds necks spanning two islands, so it cannot
        # reach a gap no workable buffer closes, nor pick which pair to bridge
        # when several are in range; the removals only drop islands *whole*, by
        # click or by area, so neither can trim a spit or cut a landmass in two.
        # Both are *modes*, so they sit in their own group rather than among the
        # verbs, and they share one brush width — it is one brush, used to add
        # land or to take it away.
        self.btn_draw = self._button("Draw Bridge", self._toggle_draw, enabled=False)
        self.btn_draw.setCheckable(True)
        self.btn_draw.setToolTip(
            "Drag on the map to paint a land bridge at the brush width. "
            "While this is on, left-drag draws instead of panning — pan with "
            "the toolbar's pan tool, and zoom with the wheel as usual. "
            "Water the stroke closes off is kept as a lake, and so are the "
            "lakes already there (use ‘Remove Lakes’ for one you did not "
            "want). Esc cancels a stroke, or leaves the mode.")
        self.btn_erase = self._button("Erase", self._toggle_erase, enabled=False)
        self.btn_erase.setCheckable(True)
        self.btn_erase.setToolTip(
            "Drag on the map to rub land out at the brush width — for trimming "
            "a coastline or cutting a landmass in two, which removing whole "
            "islands cannot do. Holes the stroke opens are kept (use ‘Remove "
            "Lakes’ for one you did not want). Esc cancels a stroke, or leaves "
            "the mode.")
        self.brush_spin = self._spin(*BRUSH_MM,
            "Width of the freehand stroke as it will print (mm), for both "
            "brushes, measured across the stroke — not a radius.")

        # Removing what you clicked belongs with the clicking: it is the end of
        # the same gesture, and it is the one edit that needs no parameter at
        # all, so it would sit in a box of spin boxes owning none of them.
        self.grp_selection = self._group(
            "Selection", self.btn_select_all, self.btn_clear, self.btn_invert,
            self.btn_remove_sel, self.lbl_count)
        self.grp_province = self._group(
            "Whole province", "Min area (mm²)", self.area_spin,
            self.btn_remove_small, "Min width (mm)", self.width_spin,
            self.btn_amputate, self.btn_lakes)

        # The three ways to join or reshape land, named for *how* each one
        # does it rather than for what it is pointed at. Expansion and bridging
        # both close a gap and are told different things about it -- a closing
        # distance, and a width to build to -- so the titles put them side by
        # side as the alternatives they are, with the brush as the third: what
        # to reach for when neither rule can be made to produce the shape.
        self.grp_expansion = self._group(
            "Expansion Merge", "Buffer (mm)", self.buffer_spin, self.btn_gap,
            self.btn_merge)
        self.grp_bridges = self._group(
            "Bridge Merge", "Width (mm)", self.bridge_width_spin,
            "Max span (mm)", self.bridge_span_spin, self.btn_bridge)
        self.grp_freehand = self._group(
            "Freehand", self.btn_draw, self.btn_erase, "Brush (mm)",
            self.brush_spin)

        # -- row 2: what the edit is pointed at ------------------------------
        # The recurring question in this tool is whether an action hits the
        # islands you clicked or the whole province, and this row is that
        # question: the two scopes, one beside the other.
        scope = QHBoxLayout()
        for group in (self.grp_selection, self.grp_province):
            scope.addWidget(group)
        scope.addStretch(1)

        # -- row 3: how the land is reshaped ---------------------------------
        shaping = QHBoxLayout()
        for group in (self.grp_expansion, self.grp_bridges, self.grp_freehand):
            shaping.addWidget(group)
        shaping.addStretch(1)

        # -- the scoreboard, first down the side panel ------------------------
        # The status line at the foot of the window says what just happened;
        # this says where the province has got to overall, which is a standing
        # figure rather than a running commentary -- so it sits up with the
        # document-level controls instead of down with the last thing said.
        # It is laid out vertically because its cell is as tall as the controls
        # beside it: three lines of figures with the button under them, rather
        # than beside them eating a hundred pixels of a row that has none.
        self.lbl_scores = QLabel()
        self.lbl_scores.setToolTip(
            "Against the province as imported.\n\n"
            "Coast is the whole boundary — the outer coastline, any land "
            "border it shares with a neighbour, and every lake shore. For a "
            "province with a straight border that is not all coastline (23% "
            "of British Columbia's is the Alberta and Yukon line), but the "
            "part that cannot change cancels out of a before-and-after.\n\n"
            "Agreement rasterises both versions at a quarter of the nozzle "
            "width and compares them cell by cell, over the land they cover "
            "between them. 99% is an edit the printer could not show you; "
            "92% has visibly moved the coast.")
        font = self.lbl_scores.font()
        font.setStyleHint(font.StyleHint.Monospace)
        font.setFamily("Consolas")
        self.lbl_scores.setFont(font)       # so the columns line up
        # The agreement row can outrun the panel -- its pixel size is computed,
        # so it has no bounded width -- and folding it is the cheaper answer
        # than widening the panel for the longest thing it can ever say.
        # A wrapping label is only given the height for its fold if its policy
        # says the height depends on the width; without that it keeps the one
        # line's worth it was first laid out with and the fold is cut off.
        self.lbl_scores.setWordWrap(True)
        scores_policy = self.lbl_scores.sizePolicy()
        scores_policy.setHeightForWidth(True)
        self.lbl_scores.setSizePolicy(scores_policy)
        self.btn_recalc = self._button("Recalculate", self.recalculate_scores,
                                       enabled=False)
        self.btn_recalc.setToolTip(
            "Rasterise both versions and compare them. Coast and land above "
            "are arithmetic and always current; this one reads every cell of "
            "the province at a quarter of the nozzle width — a fifth of a "
            "second on Nunavut, and more at a finer print scale — so it is "
            "asked for rather than run after every stroke.")
        self.grp_scores = QGroupBox("Scores")
        scores_column = QVBoxLayout(self.grp_scores)
        scores_column.setContentsMargins(8, 2, 8, 4)
        scores_column.setSpacing(4)
        scores_column.addWidget(self.lbl_scores)
        scores_column.addWidget(self.btn_recalc,
                                alignment=Qt.AlignmentFlag.AlignRight)

        # -- the province as imported, under the scoreboard -------------------
        # The picture of what the Scores box above says in numbers: both are
        # measured against ``original_doc`` and nothing else, so they belong
        # together and in that order -- the figure, then the shape it is the
        # figure for.
        #
        # Drawn *over* the edited province rather than under it, which is what
        # makes the slider worth having: under it, an opacity would only shade
        # the land that has been removed, where over it the ghost tints
        # everything that was there before, and land you have *added* is the
        # part with no tint on it. Both halves of the edit, in one picture.
        self.btn_original = self._button("Show", self._toggle_original,
                                         enabled=False)
        self.btn_original.setCheckable(True)
        self.btn_original.setToolTip(
            "Lay the province as it was imported over the one you are "
            "editing, in purple.\n\n"
            "Tinted land was there before; land with no tint you have added; "
            "tint with no land under it you have taken away. That is the "
            "Scores box above as a picture rather than as three "
            "numbers.\n\n"
            "It is the *imported* file, not the last saved one — undo walks "
            "back to it and saving does not move it.")
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(ORIGINAL_OPACITY[0], ORIGINAL_OPACITY[1])
        self.opacity_slider.setValue(int(ORIGINAL_OPACITY[2]))
        self.opacity_slider.setToolTip(
            "How strongly the imported shape is drawn over the edited one. "
            "Low to glance at what has moved, high to line a coast up against "
            "where it was. Kept for next time, like the boxes above.")
        self.opacity_slider.valueChanged.connect(self._on_opacity)
        self.lbl_opacity = QLabel()
        # Sized for the widest reading it can hold, so the slider does not
        # shorten by a few pixels as the number goes from 9% to 100%.
        self.lbl_opacity.setFixedWidth(
            self.lbl_opacity.fontMetrics().horizontalAdvance("100%") + 6)
        self.grp_original = QGroupBox("Original")
        original_row = QHBoxLayout(self.grp_original)
        original_row.setContentsMargins(8, 2, 8, 4)
        original_row.setSpacing(4)
        original_row.addWidget(self.btn_original)
        original_row.addWidget(self.opacity_slider, stretch=1)
        original_row.addWidget(self.lbl_opacity)

        # -- the thin layer, second down the side panel -----------------------
        # *Min width* over in Whole province is this layer's knob as well as
        # Amputate's: one width, marked and then removed. The layer answers
        # "show me what Amputate is about to take".
        self.btn_thin = self._button("Show", self._toggle_thin, enabled=False)
        self.btn_thin.setCheckable(True)
        self.btn_thin.setToolTip(
            "Mark every piece of land narrower than *Min width*, over in "
            "Whole province — which is exactly what ‘Amputate’ would remove, "
            "so this is the preview of that cut.\n\n"
            "Measured by asking whether a disc that wide fits inside the land, "
            "so it catches necks, spits and whole islets alike. Below about a "
            "millimetre a neck snaps when the piece is lifted and a spit "
            "breaks off in the post.\n\n"
            "Everything marked is land ‘Amputate’ takes: none of it survives "
            "the cut. The cut is not quite the province minus the red, though "
            "— re-growing the land squares off sharp corners, which on Nova "
            "Scotia at 1 mm gives back 4.3 mm² where it takes 29.6.\n\n"
            "About half a second on the worst province, and measured again "
            "whenever the width, the print scale or the land changes.")
        self.btn_worst_patch = self._button("Worst patch",
                                            self.zoom_to_worst_patch,
                                            enabled=False)
        self.btn_worst_patch.setToolTip(
            "Go to the largest patch of land under the width. A "
            "one-millimetre fault is a few pixels on a map of a whole "
            "province, so it has to be gone to rather than looked for.")
        self.lbl_thin = self._readout()
        self.lbl_thin.setToolTip(
            "How much of the province will not print at *Min width*: the area "
            "under it, how many separate patches that is, and what share of "
            "the land. ‘Amputate’ takes exactly this away.")
        self.grp_thin = QGroupBox("Printability")
        thin_column = QVBoxLayout(self.grp_thin)
        thin_column.setContentsMargins(8, 2, 8, 4)
        thin_column.setSpacing(4)
        thin_column.addWidget(self.lbl_thin)
        thin_column.addWidget(self.btn_thin)
        thin_column.addWidget(self.btn_worst_patch,
                              alignment=Qt.AlignmentFlag.AlignRight)

        # -- the stress layer, last down the side panel -----------------------
        # The other standing measurement of the document, so it sits in the same
        # column: Scores says what the editing has cost against the province as
        # imported, this says whether what is left will survive being printed
        # and handled. Neither is a running commentary and neither is an edit,
        # which is why they are up here together rather than down with the
        # status line or in among the verbs.
        #
        # This is also the window where the loop closes: here you widen a neck with Bridge or the
        # brush and watch the severity come down -- which is why the layer
        # re-measures itself after every edit rather than going quietly stale.
        self.stress_spin = self._spin(*STRESS_SEVERITY,
            "Draw only necks at or above this severity. Severity is the width "
            "the neck wants over the width it has, so 1.0 is marginal, above "
            "it the neck is thinner than its load wants, and below it the neck "
            "is sound.\n\n"
            "It filters an answer already in hand — nothing is measured again, "
            "and the status line's count follows it. Zero draws every neck "
            "found: a floor that hides a sound neck makes it look like the "
            "measurement missed it.\n\n"
            "Shared with the Stress Points harness.")
        self.stress_spin.setPrefix("≥ ")
        self.stress_spin.valueChanged.connect(self._on_stress_severity)
        self.btn_stress = self._button("Show", self._toggle_stress,
                                       enabled=False)
        self.btn_stress.setCheckable(True)
        self.btn_stress.setToolTip(
            "Mark every neck that is holding land up, in the colour of how "
            "badly. Finds each neck with its own throat width, weighs what "
            "falls off if it goes, and scores that against what a neck of that "
            "width can hold — so 1.0 means exactly as wide as its load "
            "wants.\n\n"
            "This is not ‘Min width’ in another colour: width is a property of "
            "a place, stress is a property of a place and everything it holds "
            "up. Nova Scotia has 338 patches under a millimetre and exactly "
            "one of them is load-bearing.\n\n"
            "It stays live while you edit: after each change only the "
            "necks the edit could reach are measured again. Measured at "
            "1:8,000,000, a full run is about a second on Nova Scotia and "
            "fifteen on Nunavut, and the re-check after an edit a fifth of "
            "that — both off the UI thread, so the map still pans and "
            "zooms while it thinks.\n\n"
            "What counts as a neck — the pixel, the ceiling, the band, the "
            "tile, the smallest area worth holding up — comes from the shared "
            "config, so it is whatever was last saved from the Stress Points "
            "harness.")
        self.btn_worst_neck = self._button("Worst neck", self.zoom_to_worst_neck,
                                           enabled=False)
        self.btn_worst_neck.setToolTip(
            "Go to the neck most likely to break. A 0.2 mm throat is a third "
            "of a pixel at province extent, so this is the only way to see "
            "one — and it is where to point a bridge or the brush.")
        self.lbl_stress = self._readout()
        self.lbl_stress.setToolTip(
            "How many load-bearing necks the measurement found, how many of "
            "them are at risk, and the worst of them — the one a lift would "
            "break first.")
        self.grp_stress = QGroupBox("Stress")
        stress_column = QVBoxLayout(self.grp_stress)
        stress_column.setContentsMargins(8, 2, 8, 4)
        stress_column.setSpacing(4)
        stress_column.addWidget(self.lbl_stress)
        stress_row = QHBoxLayout()
        stress_row.setContentsMargins(0, 0, 0, 0)
        stress_row.setSpacing(4)
        # Two short rows rather than one long one: the panel is as wide as the
        # scoreboard's longest line and no wider, and three controls abreast
        # would not fit inside that without widening the panel at the map's
        # expense.
        for widget in (self.btn_stress, self.stress_spin):
            stress_row.addWidget(widget)
        stress_column.addLayout(stress_row)
        stress_column.addWidget(self.btn_worst_neck,
                                alignment=Qt.AlignmentFlag.AlignRight)

        # -- the three rows of edit controls ----------------------------------
        # A grid rather than a stack of box layouts, because the row a control
        # is in is the thing being said: row 1 is the document, row 2 what the
        # edit is pointed at, row 3 how the land is reshaped. The measurements
        # used to span a second column here and now sit beside the map (see
        # ``side``), which gives these rows the whole width and the map back
        # the height the column was costing it.
        head = QGridLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setHorizontalSpacing(8)
        head.setVerticalSpacing(4)
        head.addLayout(top, 0, 0)
        head.addLayout(scope, 1, 0)
        head.addLayout(shaping, 2, 0)
        head.setColumnStretch(0, 1)
        root.addLayout(head)

        # -- the map, and the measurements down its right ---------------------
        # The three are standing statements about the document rather than
        # things you do to it, and they are read *against the map*: a neck the
        # Stress group counts is a neck you are looking at. So they sit beside
        # it, full height, where they can be watched while the coast is cut
        # about -- and where they cost the map no height at all, which is what
        # they did while they were stacked above it.
        #
        # Scores first, then Printability, then Stress: what the editing has
        # cost, then the two judgements, in that order -- this finds narrow
        # land, that finds the narrow land which is
        # holding something up.
        self.side = QWidget()
        side = QVBoxLayout(self.side)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(4)
        for group in (self.grp_scores, self.grp_original, self.grp_thin,
                      self.grp_stress):
            side.addWidget(group)
        side.addStretch(1)
        # One width, held. The scoreboard's lines are the widest thing in the
        # panel and they change on every edit -- "press Recalculate" is 25
        # characters where a measured agreement is 68 -- so left to itself the
        # panel would breathe in and out and carry the map's right edge with
        # it. Measured from the font rather than guessed, as the km/mm box and
        # the selection count are, so it survives a theme with a wider one.
        self.side.setFixedWidth(
            self.lbl_scores.fontMetrics().horizontalAdvance(SCORES_WIDEST)
            + SIDE_PADDING_PX)

        self.caption.setMinimumWidth(0)
        self.caption.setSizePolicy(QSizePolicy.Policy.Ignored,
                                   QSizePolicy.Policy.Preferred)
        map_column = QVBoxLayout()
        map_column.setContentsMargins(0, 0, 0, 0)
        map_column.setSpacing(4)
        map_column.addWidget(self.caption)
        map_column.addWidget(self.canvas, stretch=1)

        middle = QHBoxLayout()
        middle.setContentsMargins(0, 0, 0, 0)
        middle.setSpacing(8)
        middle.addLayout(map_column, stretch=1)
        middle.addWidget(self.side)
        root.addLayout(middle, stretch=1)

        # -- under the map: what it says, and how it is looked at -------------
        # The navigation tools and the print scale belong to the *map*, not to
        # the province, so they sit against it rather than up among the edits --
        # and on the same line as the status rather than a line of their own,
        # because height taken here comes straight off the map.
        #
        # The status keeps the left, where reading starts and where the eye
        # goes after an edit; the view controls take the right. It is told it
        # may shrink below its text: a long line ("Bridged 7 island(s) ...")
        # would otherwise set the window's minimum width from the bottom row,
        # and a clipped tail on a very narrow window is a better trade than a
        # window that cannot be made narrow.
        self.status = QLabel("No file loaded.")
        self._emphasise(self.status)
        self.status.setMinimumWidth(0)
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored,
                                  QSizePolicy.Policy.Preferred)
        foot = QHBoxLayout()
        foot.setContentsMargins(0, 0, 0, 0)
        foot.setSpacing(4)
        foot.addWidget(self.status, stretch=1)
        for widget in (self.nav, self._separator(), QLabel("Print scale"),
                       self.scale_spin, self.perkm_box, self.btn_real):
            foot.addWidget(widget)
        root.addLayout(foot)

        # Only the bridge planner is slow enough to need this; it is hidden
        # whenever nothing is running, so the window looks as it always did.
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setVisible(False)
        root.addWidget(self.progress)

        self.setCentralWidget(central)

        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, activated=self._escape)

        # Arrow keys pan the map. They are bound to the *canvas*, not the window,
        # so they are live only while the canvas holds the keyboard focus: a
        # window-level shortcut would fire over the spin boxes too and swallow
        # the Up/Down that steps their value. Buttons hand the focus back to the
        # canvas when clicked (see ``_button``), so this is the resting state.
        for key, (dx, dy) in ((Qt.Key.Key_Left, (-1, 0)),
                              (Qt.Key.Key_Right, (1, 0)),
                              (Qt.Key.Key_Down, (0, -1)),
                              (Qt.Key.Key_Up, (0, 1))):
            for modifier, step in ((0, PAN_STEP),
                                   (Qt.Modifier.SHIFT.value, PAN_STEP_COARSE),
                                   (Qt.Modifier.CTRL.value, PAN_STEP_FINE)):
                self._bind_pan(modifier | key.value, dx * step, dy * step)

        # -- undo/redo wiring ----------------------------------------------
        self.undo_stack.canUndoChanged.connect(self.btn_undo.setEnabled)
        self.undo_stack.canRedoChanged.connect(self.btn_redo.setEnabled)
        # A bound method, not a lambda: a lambda has no receiver, so Qt keeps
        # the connection alive after the window is destroyed and fires it into
        # a half-freed editor. Connecting a method of ``self`` gives Qt a
        # receiver to watch, and the connection dies with the window.
        self.undo_stack.cleanChanged.connect(self._on_clean_changed)
        # Bind every sequence the platform lists for undo/redo, not just the
        # first one: on Windows StandardKey.Redo resolves to Ctrl+Y alone, so
        # Ctrl+Shift+Z would otherwise do nothing.
        self._bind(QKeySequence.StandardKey.Undo, self.undo_stack.undo, "Ctrl+Z")
        self._bind(QKeySequence.StandardKey.Redo, self.undo_stack.redo,
                   "Ctrl+Shift+Z", "Ctrl+Y")
        # …and keep the text entries from swallowing them (see ``eventFilter``).
        for entry in (self.buffer_spin, self.area_spin, self.width_spin,
                      self.bridge_width_spin, self.bridge_span_spin,
                      self.brush_spin, self.scale_spin, self.perkm_box):
            entry.installEventFilter(self)

        # -- …and the settings that outlive the window ------------------------
        # The controls were built on the shipped values; now the saved ones.
        self._apply_saved_settings()
        # Wired last, so that nothing set while the window was being built --
        # a spin box taking its default, a control wired to another, or the
        # saved values just applied -- is mistaken for a value somebody chose.
        for key, control in SAVED_SETTINGS:
            getattr(self, control).valueChanged.connect(
                lambda value, key=key: self._remember(key, value))

        # -- and a key for every other button --------------------------------
        self._wire_shortcuts()
        self._update_scores()     # …and the scoreboard saying there is nothing yet
        self._update_panel()      # …and both layers saying they have not run
        self._on_opacity(self.opacity_slider.value())   # …and the ghost's %
        self._sync_buttons()      # start with the groups greyed and the count set
        self._update_title()

    def _on_clean_changed(self, *_) -> None:
        """The title carries the unsaved-changes mark, so it follows the stack."""
        self._update_title()

    def eventFilter(self, obj, event):
        """
        Stop a focused text entry from claiming undo/redo for its own content.

        Every entry in the window is or contains a ``QLineEdit`` (a
        ``QDoubleSpinBox`` edits through one), which owns a private text-undo
        history and claims Ctrl+Z for it by accepting the ``ShortcutOverride``
        Qt sends before dispatching a shortcut.  That beats the window shortcuts
        whatever context they are given, so with one focused Ctrl+Z would
        silently roll back a typed digit instead of the last edit.  Dropping the
        override here leaves the event unaccepted and normal shortcut dispatch
        continues to the undo stack; every other key (typing, arrow stepping,
        select-all, copy) is untouched.
        """
        if event.type() == QEvent.Type.ShortcutOverride and (
                event.matches(QKeySequence.StandardKey.Undo)
                or event.matches(QKeySequence.StandardKey.Redo)):
            return True
        return super().eventFilter(obj, event)

    # -- construction helpers ----------------------------------------------
    def _bind(self, standard_key, slot, *extra):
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
        """
        Give every button a key, and say so in its tooltip.

        One table rather than a line per button, because the only hard question
        about a shortcut is what else has claimed the key, and that is
        answerable at a glance only if they all sit together.

        The keys hang on the *buttons* (``QPushButton.setShortcut``) rather than
        on free-standing ``QShortcut``s, which buys two things: a disabled
        button disables its key, so the keyboard can no more merge with nothing
        selected than the mouse can, and the button flashes as it fires, so a
        press made over the map is visibly *this* control acting.

        Plain letters are safe next to the spin boxes. A focused entry accepts
        the keys it would take as input before shortcut dispatch ever sees them,
        so typing into a box cannot set off an edit — which is also why the
        modified keys below are the ones that must work from anywhere, and the
        bare letters are the ones reached for with the map in hand.

        Undo and redo are annotated but not rebound: they already answer to
        every sequence the platform lists plus two more (see ``_bind``), and a
        button holds only one. Binding a second here would make both ambiguous,
        and Qt answers an ambiguous shortcut by firing neither.
        """
        for widget, sequence in (
                # The document and the view. All modified: these have to work
                # with the keyboard parked in a spin box.
                (self.btn_import, "Ctrl+O"),
                (self.btn_save, "Ctrl+S"),
                (self.btn_real, "Ctrl+R"),
                (self.btn_recalc, "F5"),
                # The selection, likewise — and Ctrl+A only reaches the islands
                # from outside a spin box, where it still selects the text.
                (self.btn_select_all, "Ctrl+A"),
                (self.btn_clear, "Ctrl+Shift+A"),
                (self.btn_invert, "Ctrl+I"),
                # The edits, on the initial of the word that tells them apart.
                (self.btn_gap, "G"),
                (self.btn_merge, "M"),
                (self.btn_bridge, "B"),
                (self.btn_remove_sel, QKeySequence.StandardKey.Delete),
                (self.btn_remove_small, "S"),
                (self.btn_amputate, "A"),
                (self.btn_lakes, "L"),
                (self.btn_draw, "D"),
                (self.btn_erase, "E"),
                # The measurements take function keys, in the order they
                # sit in down the right: F5 the scores, F6 the thin land, F7
                # the stress. They are what the window *reads* rather than
                # changes, and their initials are spoken for anyway (S is
                # Remove Small). Their two "take me to the fault" buttons take
                # W and Shift+W, in that same order -- the narrow land first,
                # then the narrow land that is holding something up.
                # The ghost is a *view* of the map rather than a
                # measurement of it, so it takes a bare initial as the brush
                # modes do, and leaves the function keys to the three boxes
                # that measure.
                (self.btn_original, "O"),
                (self.btn_thin, "F6"),
                (self.btn_worst_patch, "W"),
                (self.btn_stress, "F7"),
                (self.btn_worst_neck, "Shift+W"),
        ):
            widget.setShortcut(QKeySequence(sequence))
            self._hint(widget, widget.shortcut())
        self._hint(self.btn_undo, QKeySequence.StandardKey.Undo)
        self._hint(self.btn_redo, "Ctrl+Shift+Z")

        # And the view tools, which live on the nav toolbar's actions rather
        # than on buttons -- but an action takes a shortcut and a tooltip the
        # same way, so the same two lines serve.
        for action in self.nav.actions():
            sequence = _NAV_KEYS.get(action.text())
            if sequence is not None:
                action.setShortcut(QKeySequence(sequence))
                self._hint(action, action.shortcut())

    @staticmethod
    def _hint(widget, sequence) -> None:
        """Append ``sequence`` to ``widget``'s tooltip, as the desktop spells it.

        The label cannot carry it: an ampersand mnemonic would underline a
        letter of the text and claim Alt, which is a different mechanism, and
        "Merge (M)" on the face of a button spends width the row has not got.
        """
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

    @staticmethod
    def _emphasise(label: QLabel) -> None:
        """
        Make a label carry: larger than the chrome, at full palette contrast.

        No colour is set at all, deliberately.  A hardcoded grey can only ever
        be right for one theme — ``#555`` is legible on a light desktop and
        nearly invisible on a dark one — whereas leaving the colour alone takes
        whatever the palette uses for ordinary text, which is by construction
        the highest-contrast pairing the theme offers against its own
        background.
        """
        font = label.font()
        size = font.pointSizeF()
        if size > 0:
            font.setPointSizeF(size + STATUS_POINT_BUMP)
        else:                            # a font defined in pixels, not points
            font.setPixelSize(font.pixelSize() + STATUS_POINT_BUMP * 2)
        label.setFont(font)

    @staticmethod
    def _separator() -> QFrame:
        """A vertical rule, so a row's groups are divided, not just spaced."""
        line = QFrame()
        line.setFrameShape(QFrame.Shape.VLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        return line

    @staticmethod
    def _group(title: str, *contents) -> QGroupBox:
        """
        A titled box of controls, the title naming what they act on.

        Bare strings become labels, so a group reads in source the way it reads
        on screen. The box is also the enable handle for everything inside it.
        """
        box = QGroupBox(title)
        row = QHBoxLayout(box)
        row.setContentsMargins(8, 2, 8, 4)
        row.setSpacing(4)
        for item in contents:
            row.addWidget(QLabel(item) if isinstance(item, str) else item)
        return box

    def _readout(self) -> QLabel:
        """A panel group's standing figure: what the layer currently says.

        Three lines of room held open whether or not they are used, so that
        toggling a layer or an edit turning up an islet does not slide the
        buttons under the pointer -- the panel has the height to spare, which
        is half the reason these live beside the map rather than above it.
        """
        label = QLabel()
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignmentFlag.AlignLeft
                           | Qt.AlignmentFlag.AlignTop)
        label.setMinimumHeight(label.fontMetrics().lineSpacing() * 3)
        return label

    def _button(self, text, slot, enabled=True):
        b = QPushButton(text)
        b.clicked.connect(slot)
        # Hand the keyboard back to the map once the button has done its work.
        # Qt walks the focus along the toolbar on an arrow press, so without
        # this the arrow keys would step between buttons instead of panning.
        b.clicked.connect(lambda *_: self.canvas.setFocus())
        b.setEnabled(enabled)
        return b

    @staticmethod
    def _spin(lo, hi, val, decimals, step, tip):
        s = QDoubleSpinBox()
        s.setDecimals(decimals)
        s.setRange(lo, hi)
        s.setSingleStep(step)
        s.setValue(val)
        s.setToolTip(tip)
        return s

    # -- canvas -------------------------------------------------------------
    def _px_per_metre(self) -> float:
        """
        Screen pixels per ground metre, from the live data transform.

        The one place the map's scale is read: the brush preview needs it to
        draw a stroke at its true width, and the scale bars to size themselves.
        The axes keep ``aspect="equal"``, so one factor serves both directions.
        """
        origin = self.ax.transData.transform((0.0, 0.0))
        unit = self.ax.transData.transform((1.0, 0.0))
        return abs(unit[0] - origin[0])

    def _style_axis(self, title: str) -> None:
        self.ax.clear()
        self.caption.setText(title)
        # Equal scaling is non-negotiable for a map, but ``datalim`` pays for it
        # by widening the view instead of shrinking the axes box, so zooming in
        # reveals more ground rather than leaving empty sides on the canvas.
        self.ax.set_aspect("equal", adjustable="datalim")
        self.ax.set_xticks([])
        self.ax.set_yticks([])
        self.ax.set_frame_on(False)
        self.ax.margins(0.01)          # hug the province instead of matplotlib's 5%
        self._make_scale_bars()        # ``clear`` above took the old ones with it
        self.canvas.draw_idle()

    # -- scale bars ---------------------------------------------------------
    # Two bars, both measuring the same map: one in km of ground, one in mm of
    # paper at the print scale. They are furniture rather than features, so they
    # live in *axes* coordinates, pinned to the corner — a pan must not carry
    # them off the canvas — while their lengths are recomputed from the ground
    # each draw.
    def _make_scale_bars(self) -> None:
        """Build the empty bar/label artists, one pair per scale."""
        self._scale_artists = []
        self._scale_key = None
        for _ in SCALE_Y:
            line, = self.ax.plot([], [], transform=self.ax.transAxes,
                                 color=SCALE_COLOUR, linewidth=1.3,
                                 solid_capstyle="butt", zorder=5, visible=False)
            label = self.ax.text(0, 0, "", transform=self.ax.transAxes,
                                 color=SCALE_COLOUR, fontsize=SCALE_FONT_PT,
                                 va="center", ha="left", zorder=5, visible=False)
            self._scale_artists.append((line, label))

    # -- printed sizes to ground units --------------------------------------
    # The three editing parameters are printed millimetres; the libs underneath
    # take kilometres. These are the only crossing points, and every one of them
    # reads the scale live, so nothing caches a conversion that the print scale
    # could go on to invalidate.
    def _km_per_mm(self) -> float:
        """Ground kilometres under one printed millimetre, at the current scale."""
        return _km_per_mm_at(self.scale_spin.value())

    def _to_km(self, mm: float) -> float:
        """A printed length (mm) as the ground distance it stands for (km)."""
        return _to_km_at(mm, self.scale_spin.value())

    def _to_km2(self, mm2: float) -> float:
        """A printed area (mm²) as the ground area it stands for (km²)."""
        return _to_km2_at(mm2, self.scale_spin.value())

    def _to_mm(self, km: float) -> float:
        """A ground distance (km) as the length it prints at (mm)."""
        return _to_mm_at(km, self.scale_spin.value())

    def _perkm_text(self) -> str:
        """The km/mm readout for the current print scale."""
        return f"{self._km_per_mm():g} km/mm"

    def _on_print_scale(self, _denom: int) -> None:
        """Carry a new print scale to everything that reads it."""
        self.perkm_box.setText(self._perkm_text())
        # Every figure in the Scores panel is a printed one, so a new reduction
        # restates the cheap rows and retires the rasterised one.
        self._update_scores()
        self._sync_buttons()
        # Every editing parameter is now worth a different ground amount, which
        # moves the *Min area* mask — so the map needs replotting, not just the
        # scale bars repositioning. ``_redraw`` asks for the draw either way.
        if self.parts:
            self._redraw(preserve_view=True)
            self._update_status("Print scale changed — ")
        else:
            self.canvas.draw_idle()
        # The thin layer is measured in printed millimetres as well, but its
        # cache is keyed on the ground radius, so the ``_redraw`` above has
        # already asked the question again at the new reduction.
        #
        # And every number in a stress report is a printed one too: the throat,
        # the load and the width the load wants all move with the reduction, so
        # the necks are no longer the necks of this scale. The raster goes with
        # them -- the pixel is printed millimetres as well -- which ``restress``
        # works out for itself and answers with a full run.
        if self.btn_stress.isChecked():
            self._stress = None
            self._stress_grid = None
            self._measure_stress()

    # -- real size ----------------------------------------------------------
    def _screen_calibration(self):
        """
        ``(pixels per screen millimetre, monitor)`` for the monitor this window
        is on, or ``(None, monitor)`` if nobody has measured it.

        The measurement has to come from a person holding something of known
        size against the glass -- the physical dimensions a monitor reports
        through EDID are missing or wrong often enough to be useless, which is
        the whole reason ``ScreenRuler.py`` exists.  This reads what it stored.
        """
        centre = self.frameGeometry().center()
        screen = self.screen() or QApplication.primaryScreen()
        size = ((screen.geometry().width(), screen.geometry().height())
                if screen is not None else None)
        monitor = monitor_at(centre.x(), centre.y(), size)
        ppi = load_saved_ppi(monitor, load_config())
        return (px_per_mm(ppi) if ppi else None), monitor

    def zoom_to_real_size(self) -> None:
        """
        Put the map on the glass at the size it will print.

        One millimetre of screen is made to carry exactly the ground that one
        millimetre of paper will, so a province held up against the monitor is
        the province that comes off the printer.  The zoom is done by *scaling
        the current view* rather than by computing limits from the axes box:
        the limits matplotlib is holding have already been through
        ``apply_aspect`` (the axes keep ``adjustable="datalim"``, so it widens
        them to fill the box), and multiplying both spans by one factor keeps
        that agreement intact where fresh limits could fight it.
        """
        screen_px_per_mm, monitor = self._screen_calibration()
        if screen_px_per_mm is None:
            self.measure_screen(monitor)
            return

        # A screen millimetre must hold a printed millimetre's worth of ground.
        wanted = screen_px_per_mm / self._to_km(1.0) / 1000.0
        current = self._px_per_metre()
        if current <= 0 or wanted <= 0:
            return
        factor = current / wanted
        for get, set_ in ((self.ax.get_xlim, self.ax.set_xlim),
                          (self.ax.get_ylim, self.ax.set_ylim)):
            low, high = get()
            middle, half = (low + high) / 2, (high - low) * factor / 2
            set_(middle - half, middle + half)
        self.canvas.draw_idle()
        self._update_status(
            f"Real size at 1:{_grouped(self.scale_spin.value())} — 1 mm on "
            f"screen is 1 mm on paper ({self._km_per_mm():g} km of ground), "
            f"measured at {screen_px_per_mm * MM_PER_INCH:.1f} px/in on "
            f"{monitor.label} — ")

    def measure_screen(self, monitor) -> None:
        """Open ScreenRuler.py for ``monitor``; Real Size follows if it measures."""
        if not self.ruler.open(self._on_ruler_closed, self._on_ruler_failed):
            self._update_status("ScreenRuler is already open. Measure the "
                                "screen there and close it — ")
            return
        self._update_status(
            f"No screen measurement for {monitor.label}, so ScreenRuler is "
            "open. Measure the screen and close it, and Real Size follows — ")

    def _on_ruler_closed(self) -> None:
        screen_px_per_mm, monitor = self._screen_calibration()
        if screen_px_per_mm is None:
            self._update_status(
                f"Still no screen measurement for {monitor.label}. Measure it "
                "with ScreenRuler on this monitor — ")
            return
        self.zoom_to_real_size()

    def _on_ruler_failed(self, message: str) -> None:
        self._update_status(f"ScreenRuler would not start: {message} — ")

    def _on_draw(self, _event) -> None:
        """
        Re-lay the scale bars once a draw has settled the view, if it moved them.

        Doing it here rather than at each call site is what keeps the bars
        honest on *every* route that moves the view — the wheel and drag-pan
        below, the arrow keys, the toolbar's own pan/zoom and Home/Back/Forward,
        and a window resize — without each having to remember to ask.  It is
        also the only moment the numbers are exact: the axes keep
        ``adjustable="datalim"``, so matplotlib widens the limits *during* the
        draw to satisfy the equal aspect, and any span read before that is a
        frame stale.

        A draw that does move them asks for one more, and that one finds nothing
        left to change, so it stops there.  A pan changes neither bar (the span
        is the same ground either side of it), so the common case costs nothing.
        """
        if self._update_scales():
            self.canvas.draw_idle()

    def _update_scales(self) -> bool:
        """Lay out both bars for the current view; True if anything moved."""
        if not self._scale_artists:
            return False
        px_per_metre = self._px_per_metre()
        span = (self.ax.get_window_extent().width / px_per_metre
                if px_per_metre > 0 else 0.0)
        # With no province loaded the view is matplotlib's own unit square, and
        # a ground scale over it would be a fiction.
        live = bool(self.parts) and span > 0
        denom = self.scale_spin.value()

        key = (live, span, denom)
        if key == self._scale_key:
            return False
        self._scale_key = key

        if not live:
            for artist in (a for pair in self._scale_artists for a in pair):
                artist.set_visible(False)
            return True

        bars = scale_bars(span, denom, SCALE_SPAN)

        for (line, label), y, (ground, text) in zip(self._scale_artists,
                                                    SCALE_Y, bars):
            right = SCALE_X + ground / span
            # One path for the whole bar: left tick, the run, right tick.
            line.set_data([SCALE_X, SCALE_X, SCALE_X, right, right, right],
                          [y - SCALE_CAP, y + SCALE_CAP, y,
                           y, y - SCALE_CAP, y + SCALE_CAP])
            label.set_position((right + SCALE_GAP, y))
            label.set_text(text)
            line.set_visible(True)
            label.set_visible(True)
        return True

    def _on_scroll(self, event) -> None:
        """Zoom toward the pointer (wheel up = in)."""
        if event.inaxes is not self.ax or event.xdata is None or event.ydata is None:
            return
        scale = 1 / 1.2 if event.button == "up" else 1.2
        (x0, x1), (y0, y1) = self.ax.get_xlim(), self.ax.get_ylim()
        xd, yd = event.xdata, event.ydata
        self.ax.set_xlim(xd - (xd - x0) * scale, xd + (x1 - xd) * scale)
        self.ax.set_ylim(yd - (yd - y0) * scale, yd + (y1 - yd) * scale)
        self.canvas.draw_idle()

    def _redraw(self, preserve_view: bool = False) -> None:
        if preserve_view:
            xlim, ylim = self.ax.get_xlim(), self.ax.get_ylim()
        self._style_axis("Province islands  (click to select, Shift+drag to box-"
                         "select, drag to pan, wheel to zoom; red = below the "
                         "minimum area)")
        if self.parts:
            gs = gpd.GeoSeries(self.parts)
            thr = self._to_km2(self.area_spin.value())
            sel = set(self.selected)
            below = [is_below_area(p, thr) for p in self.parts]
            base = [i for i in range(len(self.parts)) if i not in sel and not below[i]]
            mark = [i for i in range(len(self.parts)) if i not in sel and below[i]]
            if base:
                gs.iloc[base].plot(ax=self.ax, facecolor=ISLAND_COLOUR,
                                   edgecolor=EDGE_COLOUR, linewidth=0.6)
            if mark:
                gs.iloc[mark].plot(ax=self.ax, facecolor=REMOVE_COLOUR,
                                   edgecolor=REMOVE_EDGE, linewidth=0.9)
            if sel:
                gs.iloc[sorted(sel)].plot(ax=self.ax, facecolor=SELECT_COLOUR,
                                          edgecolor=SELECT_EDGE, linewidth=1.0)
        self._draw_original()
        self._draw_thin()
        self._draw_stress()
        if preserve_view:
            self.ax.set_xlim(xlim)
            self.ax.set_ylim(ylim)
        self.canvas.draw_idle()

    # -- pan / selection ----------------------------------------------------
    # Left-drag pans and a left click selects, so panning needs no toolbar mode
    # and never costs a selection: which one happened is only decided on
    # release, by whether the mouse travelled further than PAN_SLOP_PX.
    def _shift_view(self, dx: float, dy: float) -> None:
        """Slide the view by a ground distance — the one place panning happens."""
        (x0, x1), (y0, y1) = self.ax.get_xlim(), self.ax.get_ylim()
        self.ax.set_xlim(x0 + dx, x1 + dx)
        self.ax.set_ylim(y0 + dy, y1 + dy)
        # draw_idle coalesces to the event loop, so a held arrow key cannot
        # queue up more redraws than the canvas can serve.
        self.canvas.draw_idle()

    def _pan_by(self, fx: float, fy: float) -> None:
        """Pan by a fraction of the visible span (the arrow keys' step)."""
        (x0, x1), (y0, y1) = self.ax.get_xlim(), self.ax.get_ylim()
        self._shift_view((x1 - x0) * fx, (y1 - y0) * fy)

    def _on_press(self, event) -> None:
        if self.nav.mode:               # a toolbar pan/zoom tool owns the mouse
            return
        if event.button != 1 or event.inaxes is not self.ax:
            return
        if event.xdata is None or event.ydata is None:
            return
        if self._brush_mode is not None:
            self._start_stroke(event)
            return
        op = self._box_op()
        if op is not None and self.parts:
            self._start_box(op, event)
            return
        # Anchor in data coordinates: the pan keeps this point under the cursor.
        self._grab = (event.xdata, event.ydata, event.x, event.y)
        self._dragged = False

    def _on_motion(self, event) -> None:
        if self._stroke is not None:
            self._extend_stroke(event)
            return
        if self._box is not None:
            self._extend_box(event)
            return
        if self._grab is None or event.xdata is None or event.ydata is None:
            return
        gx, gy, px, py = self._grab
        if not self._dragged:
            if abs(event.x - px) < PAN_SLOP_PX and abs(event.y - py) < PAN_SLOP_PX:
                return                  # still within click slop
            self._dragged = True
            self.canvas.setCursor(Qt.CursorShape.ClosedHandCursor)
        # Shifting the limits by the anchor's drift re-pins it under the cursor,
        # so the pan cannot accumulate error however far it is dragged.
        self._shift_view(gx - event.xdata, gy - event.ydata)

    def _on_release(self, event) -> None:
        if self._stroke is not None:
            self._finish_stroke()
            return
        if self._box is not None:
            self._finish_box(event)
            return
        if self._grab is None:
            return
        dragged, self._grab, self._dragged = self._dragged, None, False
        if dragged:
            self.canvas.unsetCursor()
            return                      # that was a pan, not a selection
        if event.inaxes is not self.ax or not self.parts:
            return
        if event.xdata is None or event.ydata is None:
            return
        idx = self._island_at(event.xdata, event.ydata)
        if idx is None:
            return
        if idx in self.selected:
            self.selected.remove(idx)
        else:
            self.selected.append(idx)
        self._redraw(preserve_view=True)
        self._sync_buttons()
        self._update_status()

    # -- selection box -------------------------------------------------------
    # Selecting by box rather than click is for the archipelagos: forty islets
    # off a coast are forty clicks, most of them on a speck a pixel wide.  A box
    # takes every island it *touches*, not only the ones it swallows whole, so
    # a corner dragged across a mainland's coast picks the mainland up too.
    @staticmethod
    def _box_op():
        """What a drag starting now would do with a box: BOX_ADD, BOX_REMOVE or None."""
        mods = QApplication.keyboardModifiers()
        if mods & Qt.KeyboardModifier.ControlModifier:
            return BOX_REMOVE
        if mods & Qt.KeyboardModifier.ShiftModifier:
            return BOX_ADD
        return None

    def _start_box(self, op, event) -> None:
        self._box = [op, event.xdata, event.ydata, event.xdata, event.ydata]
        # Dashed orange to add, the doomed-island red to take away: the box says
        # which it will do before the button comes up.
        colour = SELECT_EDGE if op == BOX_ADD else REMOVE_EDGE
        self._box_patch = Rectangle(
            (event.xdata, event.ydata), 0, 0, fill=True, facecolor=colour,
            alpha=0.15, edgecolor=colour, linestyle="--", linewidth=1.2)
        self.ax.add_patch(self._box_patch)
        self.canvas.setCursor(Qt.CursorShape.CrossCursor)
        self.canvas.draw_idle()

    def _extend_box(self, event) -> None:
        if event.xdata is None or event.ydata is None:
            return          # pointer left the axes; the box keeps its last corner
        _op, x0, y0 = self._box[:3]
        self._box[3:] = event.xdata, event.ydata
        self._box_patch.set_bounds(min(x0, event.xdata), min(y0, event.ydata),
                                   abs(event.xdata - x0), abs(event.ydata - y0))
        self.canvas.draw_idle()

    def _cancel_box(self) -> None:
        self._box = None
        if self._box_patch is not None:
            self._box_patch.remove()
            self._box_patch = None
            self.canvas.unsetCursor()
            self.canvas.draw_idle()

    def _finish_box(self, event) -> None:
        """Add (or remove) every island the box touches."""
        # A release outside the axes keeps the corner the box was last drawn to.
        if event.xdata is not None and event.ydata is not None:
            self._box[3:] = event.xdata, event.ydata
        op, x0, y0, x1, y1 = self._box
        self._cancel_box()
        hits = self._islands_in_box(x0, y0, x1, y1)
        sel = set(self.selected)
        if op == BOX_ADD:
            new = [i for i in hits if i not in sel]
            self.selected.extend(new)
            note = f"Box added {len(new)} island(s) — "
        else:
            gone = sel.intersection(hits)
            self.selected = [i for i in self.selected if i not in gone]
            note = f"Box removed {len(gone)} island(s) — "
        self._redraw(preserve_view=True)
        self._sync_buttons()
        self._update_status(note)

    def _islands_in_box(self, x0: float, y0: float, x1: float, y1: float) -> list:
        """Indices of the islands the box from (x0, y0) to (x1, y1) touches."""
        region = box(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        return [i for i, part in enumerate(self.parts) if part.intersects(region)]

    def _island_at(self, x: float, y: float):
        point = Point(x, y)
        for i, part in enumerate(self.parts):
            if part.contains(point):
                return i
        return None

    # -- brush --------------------------------------------------------------
    # A stroke is previewed as a fat round-capped line rather than as the real
    # buffered polygon, because that *is* the region a circular brush sweeps —
    # so the preview is exact, and costs one artist update per mouse event
    # instead of re-plotting 223 islands. The true geometry is built once, on
    # release, where paying for a buffer and a union is affordable.
    def _toggle_draw(self, checked: bool) -> None:
        self._set_brush_mode(DRAW if checked else None)

    def _toggle_erase(self, checked: bool) -> None:
        self._set_brush_mode(ERASE if checked else None)

    def _set_brush_mode(self, mode) -> None:
        """Switch the brush to ``mode`` (or None), dropping any half-drawn stroke."""
        self._cancel_stroke()
        self._brush_mode = mode
        # ``setChecked`` emits no ``clicked``, so setting both buttons from the
        # one mode is what makes the pair exclusive: turning one on releases the
        # other without re-entering here.
        self.btn_draw.setChecked(mode == DRAW)
        self.btn_erase.setChecked(mode == ERASE)
        if mode is None:
            self.canvas.unsetCursor()
            self._update_status()
            return
        self.canvas.setCursor(Qt.CursorShape.CrossCursor)
        self._update_status("Draw mode — drag to paint a bridge; " if mode == DRAW
                            else "Erase mode — drag to rub land out; ")

    def _escape(self) -> None:
        """Esc backs out one step: first the stroke or box, then the mode itself."""
        if self._box is not None:
            self._cancel_box()
            self._update_status("Box cancelled — ")
        elif self._stroke is not None:
            self._cancel_stroke()
            self._update_status("Stroke cancelled — ")
        elif self._brush_mode is not None:
            self._set_brush_mode(None)

    def _cancel_stroke(self) -> None:
        self._stroke = None
        if self._preview is not None:
            self._preview.remove()
            self._preview = None
            self.canvas.draw_idle()

    def _brush_points(self) -> float:
        """
        The brush width in typographic points, for the preview line.

        Matplotlib linewidths are points (1/72 inch), so the ground width has to
        be carried through the data transform and the figure's dpi.
        """
        width_m = self._to_km(self.brush_spin.value()) * 1000.0
        # Never thinner than a hairline, or a fine brush zoomed out would draw
        # land the stroke did not appear to cover.
        return max(width_m * self._px_per_metre() * 72.0 / self.figure.dpi, 1.0)

    def _start_stroke(self, event) -> None:
        self._stroke = [(event.xdata, event.ydata)]
        # The preview takes the colour of what the stroke will do: land being
        # laid down, or — in the same red the area threshold marks doomed
        # islands with — land about to go.
        colour = BRIDGE_COLOUR if self._brush_mode == DRAW else REMOVE_COLOUR
        self._preview, = self.ax.plot(
            [event.xdata], [event.ydata], color=colour, alpha=0.7,
            solid_capstyle="round", solid_joinstyle="round",
            linewidth=self._brush_points())
        self.canvas.draw_idle()

    def _extend_stroke(self, event) -> None:
        if event.xdata is None or event.ydata is None:
            return          # pointer left the axes; skip the sample, keep the stroke
        self._stroke.append((event.xdata, event.ydata))
        xs, ys = zip(*self._stroke)
        self._preview.set_data(xs, ys)
        self.canvas.draw_idle()

    @staticmethod
    def _draw_note(before: int, after: int) -> str:
        """What a committed draw stroke did, read off the landmass count."""
        if after < before:
            return f"{before - after + 1} landmasses joined into one"
        if after > before:
            return "it touched no land, so that is a new island"
        return "one landmass extended"

    @staticmethod
    def _erase_note(before: int, after: int) -> str:
        """What a committed erase stroke did, read off the landmass count."""
        if after > before:
            return f"cut apart — {after} landmasses where there were {before}"
        if after < before:
            return f"{before - after} landmass(es) erased entirely"
        return "coastline trimmed"

    def _finish_stroke(self) -> None:
        """Commit the stroke as one undoable edit, drawn or erased."""
        points, erasing = self._stroke, self._brush_mode == ERASE
        # Drop the preview artist here, not on the way out: every path below
        # ends the stroke, and some (a refused empty result) do not redraw.
        self._cancel_stroke()
        width = self.brush_spin.value()
        width_km = self._to_km(width)
        try:
            result = (erase_stroke(self.doc, points, width_km) if erasing
                      else draw_bridge(self.doc, points, width_km))
        except Exception as exc:
            log.exception("Erase failed" if erasing else "Draw failed")
            QMessageBox.critical(self, "Erase failed" if erasing else "Draw failed",
                                 str(exc))
            self._redraw(preserve_view=True)
            return

        # Both libs answer a stroke that changes nothing by identity, which is
        # the only honest no-op test here: the overlay rebuilds the rings, so
        # the result compares unequal by value while being the same land.
        if result is self.doc:
            self._redraw(preserve_view=True)
            self._update_status("Nothing there to erase — " if erasing
                                else "Already land there — ")
            return

        before, after = landmass_count(self.doc), landmass_count(result)
        note = (self._erase_note(before, after) if erasing
                else self._draw_note(before, after))
        verb = "Erased" if erasing else "Bridge drawn"
        self._apply(f"{'Erase' if erasing else 'Draw bridge'} at {width:g} mm",
                    _as_multi(result), f"{verb} at {width:g} mm — {note}.")

    def select_all(self) -> None:
        self.selected = list(range(len(self.parts)))
        self._redraw(preserve_view=True)
        self._sync_buttons()
        self._update_status()

    def clear_selection(self) -> None:
        self.selected = []
        self._redraw(preserve_view=True)
        self._sync_buttons()
        self._update_status()

    def invert_selection(self) -> None:
        """Select exactly the islands that were not, and vice versa."""
        sel = set(self.selected)
        self.selected = [i for i in range(len(self.parts)) if i not in sel]
        self._redraw(preserve_view=True)
        self._sync_buttons()
        self._update_status()

    def _sync_buttons(self) -> None:
        if self._bridge_thread is not None:
            return          # _set_planning owns the controls until it is done
        has = bool(self.parts)
        picked = len(self.selected)
        # A group is only offered when there is a document to act on; within it
        # the members keep their own rules, so "needs a selection" still shows
        # per button rather than greying out the parameters beside them.
        for group in (self.grp_selection, self.grp_expansion, self.grp_bridges,
                      self.grp_province, self.grp_freehand):
            group.setEnabled(has)
        self.btn_draw.setEnabled(has)
        self.btn_erase.setEnabled(has)
        if not has and self._brush_mode is not None:
            self._set_brush_mode(None)     # nothing to draw on, or rub out
        self.btn_merge.setEnabled(picked >= 2)
        self.btn_bridge.setEnabled(picked >= 2)
        # Same ceiling as the status line's gap: past it, measuring would stall.
        self.btn_gap.setEnabled(2 <= picked <= GAP_MAX_SELECTION)
        self.btn_remove_sel.setEnabled(picked >= 1)
        self.btn_remove_small.setEnabled(has)
        self.btn_amputate.setEnabled(has)
        self.btn_lakes.setEnabled(has)
        self.btn_real.setEnabled(has)     # nothing to size against an empty map
        self.btn_select_all.setEnabled(has)
        self.btn_clear.setEnabled(bool(self.selected))
        # Unlike All/None this stays live at both extremes: inverting nothing
        # selects everything, and inverting everything clears it.
        self.btn_invert.setEnabled(has)
        self.btn_save.setEnabled(has)
        self.grp_scores.setEnabled(has)
        # Nothing to lay over the map until a file has been opened -- and
        # note this group is *not* locked while a bridge plan runs, unlike the
        # two below it: the shape it draws is the imported one, which is the
        # one thing on screen a plan cannot invalidate.
        self.grp_original.setEnabled(has and self.original_doc is not None)
        self.btn_original.setEnabled(has and self.original_doc is not None)
        self.grp_thin.setEnabled(has)
        self.btn_thin.setEnabled(has)
        # Reads the cache rather than measuring: every path that gets here has
        # just redrawn, and the draw is what fills it.
        self.btn_worst_patch.setEnabled(
            bool(self._thin is not None and self._thin.worst
                 and self.btn_thin.isChecked()))
        self.grp_stress.setEnabled(has)
        # The toggle stays live through a measurement, unlike the harness's Run
        # button: this is a layer, and a layer switched off has to go off --
        # fifteen seconds is a long time to leave it stuck on. Pressing it
        # cannot start a second run (``_measure_stress`` guards that), and the
        # answer the one in flight brings back is then thrown away unseen.
        self.btn_stress.setEnabled(has)
        self.btn_worst_neck.setEnabled(bool(self._shown_necks()))
        # Live while there is something to measure and the last reading no
        # longer describes it, so the button itself says "this is stale".
        self.btn_recalc.setEnabled(has and not self._scores_fresh())
        self.lbl_count.setText(f"{picked} selected" if picked else "none selected")

    # -- operations ---------------------------------------------------------
    def buffer_from_gap(self) -> None:
        """
        Set the merge buffer to the least that bridges the closest pair.

        The value is *verified* against the real coastlines rather than derived
        from the gap, because no fixed multiple of the gap holds: half the gap
        only suffices for islands large relative to it, and the provinces here
        need anywhere from 0.59x to 1.74x.  Probing costs a couple of buffer
        passes over real geometry, hence the wait cursor.
        """
        chosen = [self.parts[i] for i in self.selected
                  if 0 <= i < len(self.parts)]
        pair = closest_pair(chosen)
        if pair is None:
            return
        a, b, gap = pair
        if gap == 0.0:
            self._update_status("Already touching, no buffer needed — ")
            return

        # Hand the spin box's own precision down, so what comes back is the
        # exact value that lands in the box — the merge is knife-edge near its
        # threshold, and rounding a verified figure afterwards can break it.
        # The box is in printed millimetres and the probe works in ground km, so
        # the ceiling and the quantum are converted rather than the answer: one
        # increment of the box becomes the step, which puts every value the probe
        # tries on the box's own grid, and the one it settles on converts back to
        # a millimetre the box can hold exactly.
        top = self.buffer_spin.maximum()
        step_mm = 10 ** -self.buffer_spin.decimals()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            needed = bridging_buffer_km(a, b, max_km=self._to_km(top),
                                        step=self._to_km(step_mm))
        finally:
            QApplication.restoreOverrideCursor()

        if needed is None:
            self._update_status(
                f"No buffer up to {top:g} mm bridges the {self._mm(gap)} mm "
                "gap — the islands are too small for it — ")
            return
        needed_mm = self._to_mm(needed)
        self.buffer_spin.setValue(needed_mm)
        self._update_status(
            f"Buffer {self.buffer_spin.value():g} mm bridges the closest "
            f"{self._mm(gap)} mm gap — ")

    def merge_selected(self) -> None:
        if len(self.selected) < 2:
            return
        sel = set(self.selected)
        chosen = [self.parts[i] for i in self.selected]
        others = [p for i, p in enumerate(self.parts) if i not in sel]
        buffer_mm = self.buffer_spin.value()
        try:
            merged = merge_islands(chosen, self._to_km(buffer_mm))
        except Exception as exc:
            log.exception("Merge failed")
            QMessageBox.critical(self, "Merge failed", str(exc))
            return
        new_doc = _as_multi(unary_union([merged, *others]) if others else merged)
        groups = len(_polygons(merged))
        msg = (f"Merged {len(chosen)} islands at {buffer_mm:g} mm — "
               + ("all bridged into one landmass." if groups == 1 else
                  f"{groups} group(s) remain; raise the buffer to bridge them."))
        self._apply(f"Merge {len(chosen)} islands at {buffer_mm:g} mm", new_doc, msg)

    def _bridge_params(self) -> BridgeParams:
        """The bridge parameters as the controls read them, at the print scale.

        Only the two on the toolbar are read here; everything else in
        ``BridgeParams`` keeps its ``bridges.*`` default, so the editor and the
        harness plan the same bridges from the same numbers.
        """
        return load_bridge_params(*settings_files(),
                                  scale=self.scale_spin.value(),
                                  width_mm=self.bridge_width_spin.value(),
                                  max_span_mm=self.bridge_span_spin.value())

    def bridge_selected(self) -> None:
        """
        Span the selected islands with straight bridges of the chosen width.

        The islands that were *not* selected are handed over as obstacles: they
        are still on the map, so a bridge may not be run across one, but they
        are not what the user asked to join either.  Without that the plan would
        be answering a question about a different province from the one on
        screen -- it would happily weld a third island into the middle of a
        crossing, and its own count of what it had joined would be wrong.

        The slabs are then unioned onto the whole document rather than onto the
        selection, so a strait a bridge encloses is judged against the real
        coastline and the unselected islands come through untouched.
        """
        if len(self.selected) < 2 or self._bridge_thread is not None:
            return
        sel = set(self.selected)
        chosen = [self.parts[i] for i in self.selected]
        others = [p for i, p in enumerate(self.parts) if i not in sel]

        self._planned_count = len(chosen)
        self._planned_params = self._bridge_params()
        self._set_planning(True)
        self.status.setText(
            f"Planning bridges for {len(chosen)} islands — the map still pans "
            "and zooms while this runs …")
        self._bridge_thread = QThread(self)
        self._bridge_worker = BridgeWorker(chosen, list(self.parts), others,
                                           self._planned_params)
        self._bridge_worker.moveToThread(self._bridge_thread)
        self._bridge_thread.started.connect(self._bridge_worker.run)
        self._bridge_worker.done.connect(self._on_bridge_done)
        self._bridge_worker.failed.connect(self._on_bridge_failed)
        self._bridge_thread.start()

    def _on_bridge_done(self, plan, bridged) -> None:
        self._end_planning()
        if not plan.bridges:
            self._update_status(self._no_bridge_note(plan) + " — ")
            return
        self._apply(
            f"Bridge {self._planned_count} islands at "
            f"{self._planned_params.width_mm:g} mm",
            _as_multi(bridged), self._bridge_note(plan))

    def _on_bridge_failed(self, message: str) -> None:
        self._end_planning()
        QMessageBox.critical(self, "Bridge failed", message)
        self._update_status("Bridging failed — ")

    def _end_planning(self) -> None:
        if self._bridge_thread is not None:
            self._bridge_thread.quit()
            self._bridge_thread.wait()
        self._bridge_worker = self._bridge_thread = None
        self._set_planning(False)

    def _set_planning(self, busy: bool) -> None:
        """Lock the editing controls while a plan is in flight.

        Everything that could change the document goes grey -- including Undo,
        Import and the freehand modes -- because the worker is planning against
        the islands as they were when it started.  The view controls are left
        alone on purpose: panning and zooming the map while it thinks is the
        whole reason for not doing this on the UI thread.
        """
        self.progress.setVisible(busy)
        self.progress.setRange(0, 0) if busy else self.progress.setRange(0, 1)
        for widget in (self.grp_selection, self.grp_expansion, self.grp_bridges,
                       self.grp_province, self.grp_freehand, self.btn_import,
                       self.btn_save, self.btn_undo, self.btn_redo,
                       # Neither edits anything, but the plan is about to
                       # replace the document both of them are about -- and one
                       # heavy thread at a time is kinder to the machine.
                       self.grp_thin, self.grp_stress):
            widget.setEnabled(not busy)
        if busy:
            if self._brush_mode is not None:
                self._set_brush_mode(None)     # no drawing onto a stale map
        else:
            self._sync_buttons()               # back to the ordinary rules

    @staticmethod
    def _no_bridge_note(plan) -> str:
        """Why nothing was placed, named as the control that would change it.

        The three reasons want opposite fixes, and "no bridges" on its own
        invites turning the wrong knob.
        """
        if plan.pairs_in_reach == 0:
            return "Nothing selected is within Max span"
        if plan.pairs_blocked:
            return ("Another island lies across every crossing — select it too, "
                    "or bridge a nearer pair first")
        return "No landing would hold a bridge this wide — try a narrower one"

    def _bridge_note(self, plan) -> str:
        """What was placed, and what is still separate."""
        bits = [f"Placed {len(plan.bridges)} bridge(s) at "
                f"{plan.params.width_mm:g} mm"]
        if plan.braces:
            bits.append(f"{len(plan.braces)} bracing a pair that would hinge")
        if plan.slender:
            worst = max(b.aspect for b in plan.slender)
            bits.append(f"{len(plan.slender)} slender (worst {worst:.0f}x the "
                        "width — widen them)")
        bits.append(f"{plan.components_before} → {plan.components_after} "
                    "landmass(es) among the selected")
        if plan.unreachable:
            bits.append(f"{len(plan.unreachable)} still out of reach")
        return "; ".join(bits) + "."

    def remove_selected(self) -> None:
        if not self.selected:
            return
        sel = set(self.selected)
        keep = [p for i, p in enumerate(self.parts) if i not in sel]
        new_doc = _as_multi(unary_union(keep)) if keep else None
        self._apply(f"Remove {len(sel)} island(s)", new_doc,
                    f"Removed {len(sel)} selected island(s).")

    def remove_small(self) -> None:
        thr = self.area_spin.value()
        keep = remove_small_islands(self.parts, self._to_km2(thr))
        removed = len(self.parts) - len(keep)
        if removed == 0:
            self._update_status(f"Nothing below {thr:g} mm² — ")
            return
        new_doc = _as_multi(unary_union(keep)) if keep else None
        self._apply(f"Remove {removed} small island(s) < {thr:g} mm²", new_doc,
                    f"Removed {removed} island(s) below {thr:g} mm²; {len(keep)} kept.")

    def amputate(self) -> None:
        """
        Drop every piece of land narrower than *Min width*.

        The report is the point as much as the edit is.  What this costs is
        never obvious in advance -- on a fjord coast it can take a fifth of the
        coastline for half a percent of the land -- so it says what went, and
        the Scores panel down the right holds the same arithmetic against the
        file as imported.
        """
        if self.doc is None:
            return
        width_mm = self.width_spin.value()
        params = load_thin_params(*settings_files(),
                                  scale=self.scale_spin.value(),
                                  width_mm=width_mm)
        # A second or less on the worst province, so no thread and no progress
        # bar -- but long enough on Nunavut to be worth saying the cursor.
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            kept = printable(self.doc, params)
        except Exception as exc:
            log.exception("Amputate failed")
            QMessageBox.critical(self, "Amputate failed", str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()

        new_doc = _as_multi(kept)
        # An opening returns the same polygon with its vertices in a different
        # order when there was nothing to remove, so the WKB check in _apply
        # would take that for an edit and put a no-op on the undo stack
        # (FR-2.13 says it must not). Ask geometrically instead -- and only
        # when the areas already match, which is the only case it can be true
        # and keeps the common path to one subtraction.
        if (new_doc is not None and not new_doc.is_empty
                and math.isclose(new_doc.area, self.doc.area, rel_tol=1e-9)
                and new_doc.equals(self.doc)):
            self._update_status(f"Nothing under {width_mm:g} mm — ")
            return
        if new_doc is None or new_doc.is_empty:
            # _apply refuses this too, but with the generic message; this one
            # names the knob that caused it.
            QMessageBox.warning(
                self, "Nothing would be left",
                f"No part of this province is {width_mm:g} mm across, so "
                "amputating at that width would remove all of it. Nothing was "
                "changed.")
            return
        self._apply(f"Amputate below {width_mm:g} mm", new_doc,
                    self._amputate_note(new_doc, width_mm, params))

    def _amputate_note(self, new_doc, width_mm: float,
                       params: ThinParams) -> str:
        """What the cut cost, in the terms the decision was made in."""
        scores = self._score_params()
        coast_before = outline_mm(self.doc, scores)
        coast_after = outline_mm(new_doc, scores)
        land_before = land_mm2(self.doc, scores)
        land_after = land_mm2(new_doc, scores)
        before, after = landmass_count(self.doc), landmass_count(new_doc)
        bits = [f"Amputated below {width_mm:g} mm",
                f"{before} → {after} landmass(es)"]
        if land_before > 0:
            bits.append(f"{(1 - land_after / land_before) * 100:.2f}% of the "
                        "land gone")
        if coast_before > 0:
            bits.append(f"{(1 - coast_after / coast_before) * 100:.1f}% of the "
                        "outline")
        left = thin_features(new_doc, params)
        if left.clean:
            bits.append("nothing left under the width")
        elif not left.measured:
            bits.append("what is left could not be re-measured")
        else:
            # Sharp corners survive the mitre bevel, so a trace usually
            # remains; saying so beats implying a perfect result.
            bits.append(f"{left.patches} sliver(s) left at sharp corners "
                        f"({left.thin_area_mm2:.2f} mm²)")
        return "; ".join(bits) + "."

    def remove_lakes_action(self) -> None:
        try:
            stripped = remove_lakes(self.doc)
        except Exception as exc:
            log.exception("Remove lakes failed")
            QMessageBox.critical(self, "Remove lakes failed", str(exc))
            return
        self._apply("Remove lakes", _as_multi(stripped),
                    "Removed lakes (interior rings).")

    # -- scores -------------------------------------------------------------
    def _score_params(self) -> ScoreParams:
        """How the comparison is measured, at the print scale on the toolbar."""
        return load_score_params(*settings_files(),
                                 scale=self.scale_spin.value())

    def _scores_fresh(self) -> bool:
        """Whether the held comparison still describes what is on screen.

        The document is held by reference rather than by id, as the gap cache
        is: a freed snapshot could otherwise alias a new one into a stale hit.
        The scale joins the key because every figure in the panel is a printed
        one -- the same province at a different reduction is a different answer.
        """
        if self.doc is None:
            return False
        if self.doc is self.original_doc:
            return True         # nothing to compare; the panel says so
        return (self._scores is not None
                and self._scores_doc is self.doc
                and self._scores_scale == self.scale_spin.value())

    def recalculate_scores(self) -> None:
        """Rasterise both versions and compare them."""
        if self.doc is None or self.original_doc is None:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self._scores = score_shapes(self.original_doc, self.doc,
                                        self._score_params())
        except Exception as exc:
            log.exception("Scores failed")
            QMessageBox.critical(self, "Scores failed", str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()
        self._scores_doc = self.doc
        self._scores_scale = self.scale_spin.value()
        self._update_scores()
        self._sync_buttons()

    def _update_scores(self) -> None:
        """Redraw the panel: the cheap rows always, the rasterised one if held."""
        if self.doc is None or self.original_doc is None:
            self.lbl_scores.setText("Nothing imported.")
            return
        params = self._score_params()
        coast_before = outline_mm(self.original_doc, params)
        coast_after = outline_mm(self.doc, params)
        land_before = land_mm2(self.original_doc, params)
        land_after = land_mm2(self.doc, params)
        # One decimal throughout: a quarter-millimetre islet is a real edit
        # and rounding to whole millimetres would report it as no change at all.
        lines = [
            f"Coast {coast_before:10,.1f} → {coast_after:10,.1f} mm  "
            f"{self._share(coast_after, coast_before)}",
            f"Land  {land_before:10,.1f} → {land_after:10,.1f} mm² "
            f"{self._share(land_after, land_before)}",
            self._agreement_line(),
        ]
        self.lbl_scores.setText("\n".join(lines))

    @staticmethod
    def _share(after: float, before: float) -> str:
        """``after`` against ``before`` as a signed percentage."""
        if before <= 0:
            return "     —"
        return f"{(after / before - 1.0) * 100:+6.1f}%"

    def _agreement_line(self) -> str:
        """The rasterised row, or why there is not one yet."""
        if self.doc is self.original_doc:
            # True on import and true again after undoing back to it, so it
            # says what it means rather than "nothing edited yet".
            return "Agree      identical to the original"
        if not self._scores_fresh():
            return "Agree      — press Recalculate"
        scores = self._scores
        if not scores.measured:
            # Never shown as agreement: not measured is not unchanged.
            return "Agree      could not be measured"
        pixel = (f"{scores.pixel_mm:g} mm/px"
                 + (" coarsened" if scores.coarsened else ""))
        return (f"Agree {scores.agreement * 100:8.2f}%  @ {pixel}   "
                f"+{scores.added_mm2:,.1f} / −{scores.lost_mm2:,.1f} mm²")

    # -- the province as imported -------------------------------------------
    def _toggle_original(self, _checked: bool) -> None:
        """Lay the imported shape over the edited one, or take it away."""
        self._redraw(preserve_view=True)
        self._sync_buttons()

    def _on_opacity(self, value: int) -> None:
        """A new strength is the same shape drawn again; nothing is measured."""
        self.lbl_opacity.setText(f"{value}%")
        if self.btn_original.isChecked():
            self._redraw(preserve_view=True)

    def _draw_original(self) -> None:
        """Draw the imported province over the edited one, at the set opacity.

        One artist for the whole of it, as the thin layer is drawn: a province
        is up to 223 parts and this is a backdrop, not something to pick out of.

        Above the islands so that the tint reads over the land you have kept,
        and below the thin and stress marks, which are claims about the land as
        it is **now** and must not be dimmed by a picture of how it was.
        """
        if not self.btn_original.isChecked() or self.original_doc is None:
            return
        parts = _polygons(self.original_doc)
        if not parts:
            return
        gpd.GeoSeries(parts).plot(
            ax=self.ax, facecolor=ORIGINAL_COLOUR, edgecolor=ORIGINAL_EDGE,
            linewidth=0.8, alpha=self.opacity_slider.value() / 100.0,
            zorder=3)

    # -- printability ------------------------------------------------------
    def _thin_params(self) -> ThinParams:
        """What counts as too thin, as the controls now read it.

        The same ``Min width`` ``amputate`` reads, deliberately: the layer is
        the preview of that cut, and two knobs would let the preview and the
        edit disagree.
        """
        return load_thin_params(*settings_files(),
                                scale=self.scale_spin.value(),
                                width_mm=self.width_spin.value())

    def _thin_report(self):
        """The thin land, measured once and kept, or None when not showing.

        Keyed on the ground radius rather than on the printed width, because
        that is what the measurement used: turning the print scale changes the
        answer exactly as turning Min width does.  The document is held by
        reference, as the gap and the scores are, so a freed snapshot cannot
        alias a new one into a stale hit.

        Measured here rather than up front because ``_redraw`` runs on every
        click and every threshold tweak, and half a second of Nunavut thirty
        times over is a window that has stopped responding.
        """
        if not self.btn_thin.isChecked() or self.doc is None:
            return None
        params = self._thin_params()
        key = round(params.radius_m, 6)
        if self._thin_doc is self.doc and self._thin_key == key:
            return self._thin
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self._thin = thin_features(self.doc, params)
        except Exception:
            # Measured inside a draw, so a dialog is the wrong answer -- it
            # would come back on every redraw. A report that says it could not
            # tell is the right one, and the status line reads it out: the lib
            # answers that way itself for a geometry it cannot repair, and
            # "I could not tell" is not "there is nothing wrong".
            self._thin = ThinReport(measured=False)
        finally:
            QApplication.restoreOverrideCursor()
        self._thin_doc, self._thin_key = self.doc, key
        return self._thin

    def _toggle_thin(self, checked: bool) -> None:
        """Mark the land too thin to print, or take the marks away."""
        self._redraw(preserve_view=True)
        self._sync_buttons()
        self._update_status("" if checked else "Printability off — ")
        self.canvas.setFocus()

    def _on_min_width(self, _value: float) -> None:
        """A new width is a new question; the old marks are not its answer.

        Nothing is thrown away -- the cache is keyed on the width, so it
        re-measures itself -- but the map has to be asked again, and Amputate's
        own figure in the status line moves with it.
        """
        if not self.btn_thin.isChecked():
            return
        self._redraw(preserve_view=True)
        self._sync_buttons()
        self._update_status("Min width changed — ")

    def _draw_thin(self) -> None:
        """Paint the land under *Min width*, over the islands it is in.

        One artist for the whole province's thin land, not one per patch:
        Nunavut has 7 250 of them and geopandas would make 7 250 artists.

        Under the stress layer rather than over it (zorder 4 against 5 and up),
        because the two are different claims about the same coast and the
        narrower one is the one you act on: a neck at risk has to stay findable
        on a shore painted red end to end.
        """
        report = self._thin_report()
        if report is None or report.thin is None or report.thin.is_empty:
            return
        gpd.GeoSeries([report.thin]).plot(
            ax=self.ax, facecolor=THIN_COLOUR, edgecolor=THIN_COLOUR,
            linewidth=THIN_LINEWIDTH, zorder=4)

    def zoom_to_worst_patch(self) -> None:
        """Take the view to the largest patch of land under the width."""
        report = self._thin_report()
        worst = report.worst[0] if report is not None and report.worst else None
        if worst is None:
            self._update_status("Nothing too thin to go to — ")
            return
        minx, miny, maxx, maxy = worst.bounds
        centre_x, centre_y = (minx + maxx) / 2.0, (miny + maxy) / 2.0
        (x0, x1), (y0, y1) = self.ax.get_xlim(), self.ax.get_ylim()
        wanted = max(maxx - minx, maxy - miny, 1.0) / THIN_ZOOM_SHARE
        # One factor on both spans, as Real Size and Worst neck do it: the
        # limits matplotlib holds have already been through apply_aspect, and
        # scaling them together keeps that agreement where fresh limits fight it.
        factor = wanted / max(x1 - x0, 1e-9)
        half_x, half_y = (x1 - x0) * factor / 2.0, (y1 - y0) * factor / 2.0
        self.ax.set_xlim(centre_x - half_x, centre_x + half_x)
        self.ax.set_ylim(centre_y - half_y, centre_y + half_y)
        self.canvas.draw_idle()
        params = self._thin_params()
        self._update_status(
            f"At the worst patch: {worst.area / params.mpm ** 2:.2f} mm² of "
            f"land under {params.width_mm:g} mm — ")

    def _thin_readout(self) -> str:
        """The Printability panel's figure: how much of this will not print.

        In the panel rather than along the status line, as the Scores figures
        are and for their reason: this is where the province has got to, not a
        note on what just happened, and it is read beside the map it is about.
        """
        if self.doc is None:
            return "Nothing imported."
        if not self.btn_thin.isChecked():
            return "Not measured — press Show."
        report = self._thin_report()
        width = self.width_spin.value()
        if report is None or not report.measured:
            # Never folded into "nothing found": not measured is not clean.
            return "Could not be measured."
        if report.clean:
            return f"Nothing under {width:g} mm."
        share = report.fraction * 100
        lines = [f"{self._area(report.thin_area_mm2)} mm² under {width:g} mm",
                 f"{report.patches} patch(es), "
                 + ("<0.1" if 0 < share < 0.1 else f"{share:.1f}")
                 + "% of the land"]
        if report.whole_parts:
            # A different problem with a different fix, so it is said
            # separately: these want removing, not widening.
            lines.append(f"{report.whole_parts} island(s) too thin end to end")
        return "\n".join(lines)

    # -- stress ------------------------------------------------------------
    def _stress_params(self) -> StressParams:
        """What the necks are measured against, as the controls now read it.

        ``report_above`` is held at zero whatever the spin box says, so that the
        measurement is of the province and not of the filter: Min severity then
        decides what is *drawn* from an answer already in hand, and turning it
        costs nothing.  Everything else -- the pixel, the ceiling, the band, the
        tile, the smallest lobe worth holding up -- comes from the shared
        config, so this window and the harness cannot drift
        into disagreeing about what a neck is.
        """
        return load_stress_params(*settings_files(),
                                  scale=self.scale_spin.value(),
                                  report_above=0.0)

    def _toggle_stress(self, checked: bool) -> None:
        """Measure the document and mark its necks, or take the marks away."""
        if checked:
            self._measure_stress()
            return
        self._stress = None
        self._stress_again = False
        if self._stress_thread is None:
            self._stress_grid = None       # 51 MB on Nunavut; see __init__
        self._redraw(preserve_view=True)
        self._sync_buttons()
        self._update_status("Stress layer off — ")

    def _measure_stress(self) -> None:
        """Ask for the necks of the document as it now stands.

        Called from every state change, and a no-op unless the layer is on --
        so an edit, an undo and a redo all keep the marks true rather than
        leaving them describing a coastline that has moved.

        One measurement at a time, because the worker **mutates** the raster it
        is handed.  An edit landing mid-run is remembered rather than raced: the
        run in flight is measuring a document that no longer exists, so its
        answer is dropped and the question asked again with the new one.
        """
        if not self.btn_stress.isChecked() or self.doc is None:
            return
        if self._stress_thread is not None:
            self._stress_again = True
            return
        reused = self._stress_grid is not None
        self._stress_opened = self.original_doc
        self._stress_thread = QThread(self)
        self._stress_worker = StressWorker(self.doc, self._stress_params(),
                                           grid=self._stress_grid)
        self._stress_worker.moveToThread(self._stress_thread)
        self._stress_thread.started.connect(self._stress_worker.run)
        self._stress_worker.done.connect(self._on_stress_done)
        self._stress_worker.failed.connect(self._on_stress_failed)
        self._set_measuring(True)
        self._update_panel()           # …so the panel says it is working
        self.status.setText(
            "Re-checking the necks the edit could reach …" if reused else
            "Measuring the width field and flooding the land …")
        self._stress_thread.start()

    def _set_measuring(self, busy: bool) -> None:
        """Show the bar and hold the stress controls while a run is in flight.

        Only those controls: the measurement does not own the document, so
        editing stays live and an edit made over a running measurement simply
        asks the question again.  That is the whole reason it is on a thread.

        The bar is shared with the bridge planner, so it is only taken away
        when nothing else is using it.
        """
        if busy or self._bridge_thread is None:
            self.progress.setVisible(busy)
            self.progress.setRange(0, 0 if busy else 1)
        self._sync_buttons()

    def _end_stress(self) -> None:
        if self._stress_thread is not None:
            self._stress_thread.quit()
            self._stress_thread.wait()
        self._stress_worker = self._stress_thread = None
        self._set_measuring(False)

    def _on_stress_done(self, report, seconds: float) -> None:
        self._end_stress()
        # A run that outlived its province left a raster of the wrong land.
        same_file = self._stress_opened is self.original_doc
        self._stress_grid = report.grid if same_file else None
        if not self.btn_stress.isChecked():
            # Switched off while it ran: drop the answer, and the raster with it.
            self._stress = self._stress_grid = None
            self._stress_again = False
            self._sync_buttons()
            return
        if self._stress_again:
            # Measured against a document that has since been edited. The grid
            # is still worth keeping -- it is now the raster of *that* document,
            # so the next run splices only what has moved since.
            self._stress_again = False
            self._measure_stress()
            return
        self._stress = report
        self._redraw(preserve_view=True)
        self._sync_buttons()
        self._update_panel()
        self.status.setText(self._stress_report_line(report, seconds))

    def _on_stress_failed(self, message: str) -> None:
        """Drop the layer and the raster, and say so.

        A run that threw may have left the raster half spliced, and a
        half-updated cache is the one thing never to reuse: a stale tile comes
        back as a confident wrong answer rather than as a failure.  The layer
        goes off with it, because otherwise the next edit would ask again and
        raise the same dialog.
        """
        self._end_stress()
        self._stress = self._stress_grid = None
        self._stress_again = False
        self.btn_stress.setChecked(False)
        self._redraw(preserve_view=True)
        self._sync_buttons()
        QMessageBox.critical(self, "Stress failed", message)
        self._update_status("Stress could not be measured — ")

    def _on_stress_severity(self, _value: float) -> None:
        """A new floor is a new picture of the same measurement: just redraw."""
        if not self.btn_stress.isChecked():
            return
        self._redraw(preserve_view=True)
        self._sync_buttons()
        self._update_status()

    def _shown_necks(self) -> list:
        """The necks the Min severity floor lets through, worst first."""
        if self._stress is None:
            return []
        floor = self.stress_spin.value()
        return [neck for neck in self._stress.necks if neck.severity >= floor]

    def _draw_stress(self) -> None:
        """Mark each load-bearing neck, in the colour of how badly it is loaded.

        Three marks, not one, because of the zoom this map is read at.  The
        shaded blob is the neck's honest extent, and the honest extent of the
        worst necks is sub-pixel -- Nova Scotia's 0.20 mm throat is a fiftieth
        of a cell -- so on its own it would say nothing is wrong precisely where
        something is.  The bar across the throat and the ring on a neck at risk
        are drawn in screen units, so they survive any zoom, and both carry an
        ink casing to stay legible over whatever is under them -- an island's
        selection orange, or the thin layer's red, which is a different claim
        about the same place and may well be switched on beside it.

        Colour never carries the meaning alone: the ring says *at risk* by being
        there at all, and the status line counts them.

        The same three marks, the same ramp and the same anchor as the province
        viewer, so a neck looks the same in the window that finds it and in the
        window that fixes it.
        """
        if not self.btn_stress.isChecked() or self._stress is None:
            return
        for neck in self._shown_necks():
            colour = SEVERITY_CMAP(min(neck.severity / STRESS_VMAX, 1.0))
            if neck.region is not None and not neck.region.is_empty:
                # Outlined, never filled: a filled blob over the island would
                # read as one more piece of land, which is the one reading this
                # layer must not have.
                gpd.GeoSeries([neck.region]).plot(
                    ax=self.ax, facecolor="none", edgecolor=colour,
                    linewidth=STRESS_LINEWIDTH, zorder=5)
            if neck.throat is not None and not neck.throat.is_empty:
                xs, ys = zip(*neck.throat.coords)
                self.ax.plot(xs, ys, color=STRESS_CASING,
                             linewidth=STRESS_LINEWIDTH + 1.4,
                             solid_capstyle="round", zorder=6)
                self.ax.plot(xs, ys, color=colour,
                             linewidth=STRESS_LINEWIDTH,
                             solid_capstyle="round", zorder=7)
            if neck.at_risk:
                self.ax.plot([neck.point.x], [neck.point.y], marker="o",
                             markersize=STRESS_MARKER_PT,
                             markerfacecolor="none",
                             markeredgecolor=STRESS_CASING,
                             markeredgewidth=3.0, zorder=8)
                self.ax.plot([neck.point.x], [neck.point.y], marker="o",
                             markersize=STRESS_MARKER_PT,
                             markerfacecolor="none", markeredgecolor=colour,
                             markeredgewidth=1.8, zorder=9)

    def zoom_to_worst_neck(self) -> None:
        """Take the view to the neck most likely to break."""
        shown = self._shown_necks()
        if not shown:
            self._update_status("No neck above that severity to go to — ")
            return
        neck = max(shown, key=lambda n: n.severity)
        wanted = STRESS_ZOOM_MM * self._stress_params().mpm
        (x0, x1), (y0, y1) = self.ax.get_xlim(), self.ax.get_ylim()
        # One factor on both spans, as Real Size does it: the limits matplotlib
        # holds have already been through apply_aspect, and scaling them
        # together keeps that agreement where fresh limits fight it.
        factor = wanted / max(x1 - x0, 1e-9)
        half_x, half_y = (x1 - x0) * factor / 2.0, (y1 - y0) * factor / 2.0
        self.ax.set_xlim(neck.point.x - half_x, neck.point.x + half_x)
        self.ax.set_ylim(neck.point.y - half_y, neck.point.y + half_y)
        self.canvas.draw_idle()
        self._update_status(f"At the worst neck: {neck} — ")

    def _stress_report_line(self, report, seconds: float) -> str:
        """The verdict, and what it cost. Never a bare count.

        The cost is on screen because the incremental path is invisible when it
        works, and that is exactly when a stale overlay would go unnoticed.  The
        same line the Stress Points harness prints, for the same reason.
        """
        how = ("measured from scratch" if report.rebuilt else
               f"re-checked {report.tiles_recomputed} of "
               f"{report.tiles_total} tiles")
        extra = []
        if report.repaired:
            extra.append("geometry repaired first")
        if report.coarsened:
            extra.append(f"pixel coarsened to {report.pixel_mm:.3f} mm")
        hidden = len(report.necks) - len(self._shown_necks())
        if hidden:
            extra.append(f"{hidden} below Min severity, not drawn")
        unsevered = sum(1 for neck in report.necks if not neck.severed)
        if unsevered:
            extra.append(f"{unsevered} load(s) are undercounts — the cut did "
                         "not part the sides")
        lakeside = sum(1 for neck in report.necks if neck.lake)
        if lakeside:
            extra.append(f"{lakeside} beside a lake — widening means filling "
                         "or shrinking it")
        tail = f" ({'; '.join(extra)})" if extra else ""
        return f"{report.verdict()} — {how} in {seconds:.2f} s{tail}"

    def _stress_readout(self) -> str:
        """The Stress panel's figure: how many necks, and how bad the worst is.

        The count is of what was **found**, not of what the severity floor
        lets through, because that is the question the panel is answering --
        how many places hold this province together. What is drawn is said
        under it when the two differ, so a filtered map can never read as a
        measurement that found nothing.
        """
        if self.doc is None:
            return "Nothing imported."
        if self._stress_thread is not None:
            return "Measuring …"
        if not self.btn_stress.isChecked():
            return "Not measured — press Show."
        report = self._stress
        if report is None:
            return "Not measured — press Show."
        if not report.measured:
            # Never folded into "nothing found": not measured is not sound.
            return "Could not be measured."
        if not report.necks:
            return "No load-bearing neck."
        risky = [neck for neck in report.necks if neck.at_risk]
        lines = [f"{len(report.necks)} neck(s) found"
                 + (f", {len(risky)} at risk" if risky else ", none at risk")]
        hidden = len(report.necks) - len(self._shown_necks())
        if hidden:
            lines.append(f"{hidden} not drawn, under severity "
                         f"{self.stress_spin.value():g}")
        worst = report.necks[0]        # the report is sorted worst first
        lines.append(f"worst {worst.throat_mm:.2f} mm holding "
                     f"{self._area(worst.load_mm2)} mm²")
        return "\n".join(lines)

    def _update_panel(self) -> None:
        """Restate both layers' figures. Cheap: it reads answers in hand."""
        self.lbl_thin.setText(self._thin_readout())
        self.lbl_stress.setText(self._stress_readout())

    def _apply(self, text: str, new_doc, ok_msg: str) -> None:
        """Validate an operation's result and push it as one undoable command."""
        if new_doc is None or new_doc.is_empty:
            QMessageBox.warning(
                self, "Empty result",
                "That would remove the whole province; nothing was changed.")
            return
        if not _differs(new_doc, self.doc):
            self._update_status("No change — ")
            return
        new_sel = self._remap(new_doc)
        self.undo_stack.push(
            EditCommand(self, text, self.doc, new_doc, self.selected, new_sel))
        self.status.setText(ok_msg)

    def _remap(self, new_doc) -> list:
        """Carry the selection onto the result by representative-point cover."""
        new_parts = _polygons(new_doc)
        out, seen = [], set()
        for i in self.selected:
            if not 0 <= i < len(self.parts):
                continue
            probe = self.parts[i].representative_point()
            for j, part in enumerate(new_parts):
                if part.covers(probe):
                    if j not in seen:
                        seen.add(j)
                        out.append(j)
                    break
        return out

    # -- state application (redo/undo land here) ---------------------------
    def _set_state(self, doc, selected, preserve_view: bool = True) -> None:
        self.doc = doc
        self.parts = _polygons(doc)
        self.selected = [i for i in selected if 0 <= i < len(self.parts)]
        # The necks were measured on the document this one replaces, so they go
        # before anything is drawn: a mark left over a coastline that has moved
        # would read as a verdict on the new one. ``_measure_stress`` below asks
        # again, off the UI thread, and only if the layer is on.
        self._stress = None
        self._redraw(preserve_view=preserve_view)
        # Before _sync_buttons, which reads the panel's freshness to decide
        # whether Recalculate has anything to offer.
        self._update_scores()
        self._sync_buttons()
        self._update_status()
        self._measure_stress()

    # -- load / save --------------------------------------------------------
    @property
    def dirty(self) -> bool:
        """Whether the document holds edits no file has."""
        return not self.undo_stack.isClean()

    @property
    def planning(self) -> bool:
        """Whether a bridge plan is in flight, which would land on the document."""
        return self._bridge_thread is not None

    def pin_save_path(self, path) -> None:
        """
        Hand the choice of file to a host window: Save writes ``path``, no dialog.

        Import goes with it. A file opened by hand would then be saved over
        the province the host named, so the button, and its key, are hidden.
        """
        self.save_path = Path(path)
        self.btn_import.hide()
        self.btn_save.setText("Save")
        self.btn_save.setToolTip("Write this province to the project folder.")
        self._hint(self.btn_save, self.btn_save.shortcut())

    def import_geojson(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Import province GeoJSON", _dir_or_cwd(DEFAULT_LOAD_DIR),
            GEOJSON_FILTER)
        if path and self.settle_edits():
            self.open_path(path)

    def settle_edits(self) -> bool:
        """Ask about unsaved edits; False if they should stay on screen.

        Discarding leaves the document alone: opening the next file replaces
        it, and a file that will not open then costs nothing.
        """
        if not self.dirty:
            return True
        answer = self._ask_unsaved()
        if answer == QMessageBox.StandardButton.Save:
            return self.save_geojson()
        return answer == QMessageBox.StandardButton.Discard

    def _ask_unsaved(self):
        name = self.source_path.stem if self.source_path else "this province"
        return QMessageBox.question(
            self, "Unsaved edits", f"Save your edits to {name}?",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel)

    def open_path(self, path, baseline=None) -> bool:
        """
        Load the province at ``path``, and say whether it loaded.

        ``baseline`` is the file the scores and the ghost measure against, when
        that is not the one being opened: a cleaned province reopened in a
        project is still judged against its raw source, not against itself.
        """
        try:
            gdf = gpd.read_file(path)
        except Exception as exc:
            log.exception("Import failed")
            QMessageBox.critical(self, "Import failed", str(exc))
            return False
        if gdf.empty:
            QMessageBox.warning(self, "Nothing to show",
                                "No features in that file.")
            return False

        self.source_crs = gdf.crs
        geom_col = gdf.geometry.name
        self.source_attrs = (gdf.drop(columns=[geom_col]).iloc[0].to_dict()
                             if len(gdf) else {})

        work = gdf.to_crs(self.work_crs) if gdf.crs is not None else gdf
        if gdf.crs is None:
            QMessageBox.warning(
                self, "No CRS on input",
                "The file has no coordinate system, so there is no ground "
                "distance to convert: the buffer / brush / area act in the raw "
                "data units, and the print scale does not apply to them.")
        doc = _as_multi(unary_union(list(work.geometry)))
        if doc is None:
            QMessageBox.warning(self, "Nothing to show",
                                "No polygon geometry in that file.")
            return False

        self.source_path = Path(path)
        self.undo_stack.clear()
        # A raster of the province just closed cannot serve the one being
        # opened, whatever extent the two happen to share.
        self._stress_grid = None
        # The baseline every score is measured against, and the only place it
        # is ever set: undo walks the document back through this value, and
        # saving does not move it, so "what have I given up?" stays a question
        # about the file that was opened (or the one named as its baseline).
        self.original_doc = self._read_baseline(baseline, doc)
        self._scores = self._scores_doc = self._scores_scale = None
        # Frame the whole province on load (subsequent redraws preserve the view).
        self._set_state(doc, [], preserve_view=False)
        self.undo_stack.setClean()
        self._update_title()
        self.status.setText(
            f"Loaded {self.source_path.name}: "
            f"{landmass_count(self.doc)} landmass(es). "
            "Click islands to select; edit; undo/redo as needed.")
        return True

    def _read_baseline(self, path, doc):
        """The shape at ``path`` in working metres, or ``doc`` if there is none."""
        if path is None:
            return doc
        try:
            gdf = gpd.read_file(path)
            work = gdf.to_crs(self.work_crs) if gdf.crs is not None else gdf
            baseline = _as_multi(unary_union(list(work.geometry)))
        except Exception as exc:
            log.exception("No baseline")
            QMessageBox.warning(self, "No baseline",
                                f"{exc}\n\nMeasuring against the opened file.")
            return doc
        return doc if baseline is None else baseline

    def save_geojson(self) -> bool:
        """Save, asking where if no host has said, and say whether it was."""
        if self.doc is None:
            return False
        if self.save_path is not None:
            return self.save_to(self.save_path)
        DEFAULT_SAVE_DIR.mkdir(parents=True, exist_ok=True)
        stem = self.source_path.stem if self.source_path else "province"
        default = str(DEFAULT_SAVE_DIR / f"{stem}.geojson")
        path, _ = QFileDialog.getSaveFileName(
            self, "Save province GeoJSON", default, GEOJSON_FILTER)
        return bool(path) and self.save_to(path)

    def save_to(self, path) -> bool:
        """Write the province to ``path``, and say whether it was written."""
        row = dict(self.source_attrs)
        row["geometry"] = self.doc
        out = gpd.GeoDataFrame(
            [row], geometry="geometry",
            crs=(self.work_crs if self.source_crs is not None else None))
        if self.source_crs is not None:
            out = out.to_crs(self.source_crs)
        try:
            out.to_file(path, driver="GeoJSON")
        except Exception as exc:
            log.exception("Save failed")
            QMessageBox.critical(self, "Save failed", str(exc))
            return False
        self.undo_stack.setClean()
        self.status.setText(f"Saved {len(self.parts)} island(s) to {Path(path).name}.")
        return True

    # -- status / title -----------------------------------------------------
    def _on_threshold(self, *_) -> None:
        if self.parts:
            self._redraw(preserve_view=True)
            self._update_status("Threshold changed — ")

    @staticmethod
    def _area(mm2: float) -> str:
        """A printed area at a readable precision (bare number).

        The same reasoning as ``_mm`` below: at a fine width the thin land
        comes to a few hundredths of a millimetre square, and one decimal
        renders that as ``0.0`` -- "no area at all" sitting beside a count of
        the patches it is the area of.
        """
        if mm2 < 0.1:
            return f"{mm2:.3f}"
        if mm2 < 10:
            return f"{mm2:.2f}"
        return f"{mm2:,.1f}"

    def _mm(self, distance_km: float) -> str:
        """
        A ground distance as a printed one, at a readable precision (bare number).

        The gaps are reported in the unit that closes them: the buffer beside
        them is printed millimetres, and ‘From Gap’ answers one with the other,
        so a status line quoting kilometres would leave the two incomparable.
        """
        mm = self._to_mm(distance_km)
        if mm < 1:
            return f"{mm:.3f}"
        return f"{mm:.2f}" if mm < 10 else f"{mm:.1f}"

    def _gap_fragment(self) -> str:
        """
        The status line's gap segment for the current selection, cached.

        ``_update_status`` runs on every click, threshold tweak and undo, but the
        gap only moves when the selection or the document does — so measuring is
        keyed on both, and a threshold change costs nothing.  The document is
        held by reference (not by id) so a freed snapshot can never alias a new
        one into a stale hit.

        The print scale joins the key because the *reported* gap is in printed
        millimetres: the ground measurement would be unchanged, but the sentence
        it is rendered into is not.
        """
        sel = (tuple(sorted(self.selected)), self.scale_spin.value())
        if self._gap_doc is self.doc and self._gap_sel == sel:
            return self._gap_text
        self._gap_doc, self._gap_sel = self.doc, sel
        self._gap_text = self._measure_gap()
        return self._gap_text

    def _measure_gap(self) -> str:
        if len(self.selected) < 2:
            return ""                   # nothing to measure against
        if len(self.selected) > GAP_MAX_SELECTION:
            return f"gaps not measured (>{GAP_MAX_SELECTION} selected)"
        chosen = [self.parts[i] for i in self.selected
                  if 0 <= i < len(self.parts)]
        span = gap_range_km(chosen)
        if span is None:
            return ""
        closest, widest = span
        if len(chosen) == 2:
            return "touching" if closest == 0 else f"gap {self._mm(closest)} mm"
        return f"gaps {self._mm(closest)}–{self._mm(widest)} mm"

    def _update_status(self, prefix: str = "") -> None:
        # The panel carries both layers' standing figures, so the status line
        # no longer repeats them: it is the running commentary, and a line
        # reading "1 landmass(es), 0 selected, 0 below 0.02 mm2, 327 thin
        # patch(es), 29.6 mm2 under 1 mm, 2 neck(s), 1 at risk, worst 0.20 mm
        # holding 54 mm2" was answering a question nobody had just asked.
        self._update_panel()
        if not self.parts:
            self.status.setText("No file loaded.")
            return
        thr = self.area_spin.value()
        thr_km2 = self._to_km2(thr)
        below = sum(is_below_area(p, thr_km2) for p in self.parts)
        bits = [f"{landmass_count(self.doc)} landmass(es)",
                f"{len(self.selected)} selected"]
        gap = self._gap_fragment()
        if gap:
            bits.append(gap)
        bits.append(f"{below} below {thr:g} mm²")
        self.status.setText(f"{prefix}{', '.join(bits)}.")

    # -- settings ----------------------------------------------------------
    def _apply_saved_settings(self) -> None:
        """
        Set every saved control to what the settings files say.

        Read when the window is built, through ``settings_files()``, rather
        than when the module is imported: the module's constants are the
        shipped values, so the window opens on whatever the files hold at the
        time -- the files a test points it at included.
        """
        config = load_files(*settings_files())
        for key, control in SAVED_SETTINGS:
            value = cfg(key, config=config)
            if value is not None:
                getattr(self, control).setValue(value)

    def _remember(self, key: str, value) -> None:
        """Note a setting to be written, and restart the clock on writing it.

        Noted rather than written: see ``SETTINGS_WRITE_MS``.
        """
        # Kept in the type the control counts in, which is also the type the
        # control will take back: a print scale is 1:N and a percentage is a
        # percentage, and JSON would hand either back as 8000000.0 or 40.0 --
        # the second of which a QSlider refuses outright.
        self._pending_settings[key] = (value if isinstance(value, int)
                                       else float(value))
        self._settings_timer.start()

    def _write_settings(self) -> None:
        """Write what has been turned since the last write, and forget it.

        ``update_local`` merges one key at a time into the local file, so this
        cannot clobber a setting another window saved, nor the screen
        calibration that lives in the same file.  It swallows its own write
        errors: a read-only config costs the preference, never the session.
        """
        pending, self._pending_settings = self._pending_settings, {}
        for key, value in pending.items():
            update_local(key, value)

    def closeEvent(self, event) -> None:
        """Let a measurement finish, and the settings land, before the window goes.

        Both workers are parented to this window, so closing it while one runs
        destroys the thread under the code in it -- a crash on the way out
        rather than a cancellation.  Waiting costs at worst the rest of a run,
        and a stress run is now in flight after every edit.

        Unsaved edits are asked about first, unless a host window named the
        file: it asks for itself before it closes this one.
        """
        if self.save_path is None and not self.settle_edits():
            event.ignore()
            return
        self._end_stress()
        self._end_planning()
        # A box turned in the last half second has not been written yet, and
        # the window is going: the timer will never fire.
        self._settings_timer.stop()
        self._write_settings()
        super().closeEvent(event)

    def _update_title(self) -> None:
        name = self.source_path.name if self.source_path else "(no file)"
        dirty = "" if self.undo_stack.isClean() else " *"
        self.setWindowTitle(f"Island Editor — {name}{dirty}")


def main() -> int:
    start_logging("island_editor")
    app = QApplication(sys.argv)
    set_app_icon(app)
    window = IslandEditor()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
