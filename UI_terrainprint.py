"""
UI_terrainprint.py

One window for the whole pipeline: the island editor and the terrain editor, and
the project that gives them somewhere to work.

Workflow
--------
1. **The start page** — lists the projects in ``Projects`` and any opened from
   elsewhere, with how far each has got. Double-click one to open it where it
   was left, or use **New Project …** or **Open Folder …**. Everything a map
   produces is saved in its project folder (see ``LIB_project_state``).
2. **Provinces … / Surrounding … / GeoTIFF …** — name the inputs. Each replaces
   what it held. They stay where they are and are drawn together on the map.
   **Print scale** sets the reduction the project prints at, kept in its
   ``project.json`` and handed to both editors; **Real Size** zooms the map to
   that printed size, opening ``ScreenRuler.py`` first on a monitor never
   measured.
3. **Clean Up** — take the selected province into the island editor. The editor
   is the real one, whole, on the second page of this window. It opens the
   cleaned file if there is one and saves back to it with no dialog, and its
   scores are still measured against the raw source.
4. **Save & Return** or **Discard & Return** — go back with or without the unsaved
   edits. The map then shows what the cleaning did: land removed, land added, and the figures beside
   it. **Show Difference** brings that back for any cleaned province.
5. **Build STLs** — take the project into the terrain editor, also the real one,
   whole, on its own page. It reads each province's cleaned file, or its source
   if it has none, with the surrounding regions and the GeoTIFF. **Process All**
   writes to ``stl``.
6. **Back to Project** — saves the borders in ``borders``, with the SHA-256 of each
   file they came from. They are loaded on the way back in. If a province has
   changed since, they stay in use and the page says so until **Reload Provinces**
   is pressed. That defines them again on the new shapes and puts the work done
   by hand back; a connector that no longer fits is kept, in red.
7. **Close Project** — back to the start page.

**Back** and **Next**, above both pages, go through the same work in four phases:
Inputs, Clean Up, Borders, STLs. Next waits until the phase is free of errors, and
says beside it what is wrong. **Build STLs** and the STL tab wait for the same.
"""

import logging
import shutil
import sys
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import geopandas as gpd
import numpy as np
import vispy
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from matplotlib.patches import Patch
from shapely.geometry import Point

from PySide6.QtCore import QObject, QThread, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QGroupBox,
                               QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMainWindow, QMessageBox,
                               QProgressBar, QPushButton, QSizePolicy, QSpinBox,
                               QStackedWidget, QVBoxLayout, QWidget)

from lib.LIB_app_icon import set_app_icon
from lib.LIB_app_log import start_logging
from lib.LIB_border_plan import BORDER_SETTINGS_NAME, read_borders
from lib.LIB_island_merging import _polygons
from lib.LIB_map_scale import grouped, km_per_mm, to_km
from lib.LIB_project_config import get as cfg, load_files, settings_files
from lib.LIB_project_config import update_local
from lib.LIB_project_state import (CLEANED, MISSING, PROJECTIONS, RAW,
                                   ProjectError,
                                   changed_files, create_project, find_projects,
                                   hash_files, open_project, read_project,
                                   read_sources, write_sources)
from lib.LIB_stl_state import (CURRENT, INCOMPLETE, NOT_BUILT, STALE, UNKNOWN,
                               StlState, describe_borders, describe_build,
                               describe_settings, read_shapes, record_build,
                               stl_state, write_shapes)
from lib.LIB_terrain_stl import load_terrain_params
from lib.LIB_province_diff import diff_files, read_province
from lib.LIB_raster_preview import PreviewCancelled, raster_preview
from lib.LIB_screen_calibration import (MM_PER_INCH, load_config, load_saved_ppi,
                                        monitor_at, px_per_mm)
from UI_island_editor import (DEFAULT_LOAD_DIR, EDGE_COLOUR,
                              GEOJSON_FILTER, ISLAND_COLOUR, PAN_SLOP_PX,
                              PAN_STEP, PAN_STEP_COARSE, PAN_STEP_FINE,
                              PRINT_SCALE_MAX, PRINT_SCALE_MIN, PRINT_SCALE_STEP,
                              REMOVE_COLOUR, SELECT_COLOUR, STATUS_POINT_BUMP,
                              IslandEditor, MapToolbar, _dir_or_cwd)
from UI_terrain_editor import TerrainEditorTester

log = logging.getLogger(__name__)

_ROOT = Path(__file__).resolve().parent
#: Where new projects go.
PROJECTS_DIR = _ROOT / "Projects"

GEOTIFF_FILTER = "GeoTIFF (*.tif *.tiff);;All files (*)"

SURROUND_COLOUR = "#D5D8DC"   # regions drawn for context, never printed
ADDED_COLOUR = "#27AE60"      # land the cleaning added
GO_COLOUR = "#1E8449"         # a button that moves the work on
DISCARD_COLOUR = "#C0392B"    # a button that throws work away
RASTER_CMAP = "terrain"       # the GeoTIFF behind the map
RASTER_RANGE_M = (-200.0, 3000.0)

#: The alpha of land drawn over the GeoTIFF, which should still show through.
OVER_RASTER_ALPHA = 0.45
#: How much of a province's width is left round it when it is framed.
FRAME_MARGIN = 0.04
#: Outlines are thrown away below this on the overview map (ground metres).
MAP_TOLERANCE_M = 1000.0
#: The most lines the Difference readout needs.
READOUT_LINES = 7

#: How a status reads in the province list: never by colour alone.
STATUS_MARKS = {RAW: "○", CLEANED: "●", MISSING: "⚠"}
#: The same for the STLs, and how the start page puts it.
STL_MARKS = {NOT_BUILT: "○", CURRENT: "●", STALE: "⚠", INCOMPLETE: "⚠",
             UNKNOWN: "?"}
STL_NOTES = {NOT_BUILT: "no STLs", CURRENT: "● STLs up to date",
             STALE: "⚠ STLs out of date", INCOMPLETE: "⚠ STLs incomplete",
             UNKNOWN: "STLs built, not known if up to date"}
#: The most lines the STLs readout needs before it is cut short.
STL_LINES = 4
#: The phases of the work, in order.
INPUTS, CLEAN_UP, BORDERS, STLS = PHASES = range(1, 5)
PHASE_NAMES = {INPUTS: "Inputs", CLEAN_UP: "Clean Up", BORDERS: "Borders",
               STLS: "STLs"}
PHASE_TIPS = {
    INPUTS: "Choose the provinces, the regions around them and the GeoTIFF.",
    CLEAN_UP: "Clean up each province's coastline and islands.",
    BORDERS: "Define the borders, and place connectors and splits.",
    STLS: "Build the pieces to print."}
#: The terrain editor's own tabs.
BORDERS_TAB, STL_TAB = 1, 2
#: The most names a problem lists before it counts the rest.
MAX_NAMED = 3
NO_PROJECTS = "No projects yet. Press New Project to make one."
SOME_PROJECTS = "Double-click a project to open it."
#: How much darker a coloured button gets under the mouse, and pressed (percent).
HOVER_DARKER = 115
PRESSED_DARKER = 130
#: How much larger than the body text the start page's heading is.
HEADING_POINT_BUMP = 10
#: Longest text a side panel row is sized for.
PANEL_WIDEST = "● Newfoundland and Labrador — Cleaned …"
FOLDER_WIDEST = "C:/Users/someone/Documents/A Project Folder"
GEOTIFF_WIDEST = "Canada120m_3347.tif"


@dataclass
class MapLayers:
    """What the overview draws, simplified. Provinces are keyed by file stem."""
    provinces: dict = field(default_factory=dict)
    surrounding: list = field(default_factory=list)
    problems: list = field(default_factory=list)


def load_map(provinces, surrounding, crs, cancelled=lambda: False) -> MapLayers:
    """Read the input files; one that cannot be read is noted and left off."""
    layers = MapLayers()
    for paths, keep in ((provinces, lambda p, g: layers.provinces.update({p.stem: g})),
                        (surrounding, lambda p, g: layers.surrounding.append(g))):
        for path in paths:
            if cancelled():
                return layers
            try:
                keep(path, read_province(path, crs).simplify(MAP_TOLERANCE_M))
            except Exception as exc:
                log.exception("%s not read", path)
                layers.problems.append(f"{Path(path).name}: {exc}")
    return layers


def project_stl_state(project, terrain=None, sources=None) -> StlState:
    """How ``project``'s STLs stand against what Process All would build now.

    ``terrain`` is the terrain page open on it.  Without one, the borders are
    those saved and the settings those the page would start with; ``sources``
    are the hashes of its region files, if they have been read already.
    """
    targets, surrounding = project.build_files()
    files = [*targets, *surrounding]

    def now():
        if terrain is not None:
            raster = terrain.raster_path
            borders = describe_borders(terrain.borders)
            settings = terrain.build_settings()
        else:
            raster = project.geotiff
            borders = _saved_shapes(project.borders_dir)
            config = settings_files()
            scale = {} if project.scale is None else {"scale": project.scale}
            settings = dict(
                terrain=load_terrain_params(*config, **scale),
                dst_crs=project.work_crs,
                resampling=cfg("terrain.resampling", config=load_files(*config)),
                bar_res_m=cfg("print.border_res_m", config=load_files(*config)))
        return describe_build(
            raster, borders, describe_settings(**settings),
            hash_files(files) if sources is None else sources)

    return stl_state(project.stl_dir, files, now)


def _saved_shapes(folder):
    """What of the borders saved in ``folder`` reaches the pieces, or None."""
    if not (folder / "borders.geojson").is_file():
        return None
    return (read_shapes(folder, BORDER_SETTINGS_NAME)
            or describe_borders(read_borders(folder)))


def _stl_note(folder) -> str:
    """The start page's word on a project's STLs."""
    try:
        return STL_NOTES[project_stl_state(read_project(folder)).state]
    except Exception:                  # a list of projects must always open
        log.exception("STLs of %s not checked", folder)
        return "STLs not checked"


def project_stats(summary) -> str:
    """One project's line on the start page."""
    if summary.problem:
        return f"⚠ {summary.problem}"
    count = summary.provinces
    parts = [f"{count} province{'' if count == 1 else 's'}",
             f"{summary.cleaned} cleaned"]
    if summary.missing:
        parts.append(f"⚠ {summary.missing} missing")
    parts.append(summary.geotiff or "no GeoTIFF")
    parts.append(_stl_note(summary.folder))
    changed = datetime.fromtimestamp(summary.changed)
    parts.append(f"changed {changed.day} {changed:%b %Y}")
    return " · ".join(parts)


def load_diff(original, cleaned, crs, cancelled=lambda: False):
    """:func:`diff_files` in the shape every job here takes."""
    return diff_files(original, cleaned, crs)


def _named(names) -> str:
    """``names`` in a sentence, cut short after :data:`MAX_NAMED`."""
    names = list(names)
    more = len(names) - MAX_NAMED
    return ", ".join(names[:MAX_NAMED]) + (f" and {more} more" if more > 0 else "")


class Job(QObject):
    """Runs one function off the UI thread; given paths, never the window."""

    done = Signal(object, object)          # the job, its result
    failed = Signal(object, str)           # the job, the message

    def __init__(self, kind, fn, args):
        super().__init__()
        self.kind = kind
        self.fn = fn
        self.args = args
        self.cancel = threading.Event()
        self.thread_ = None

    def run(self) -> None:
        try:
            result = self.fn(*self.args, cancelled=self.cancel.is_set)
        except PreviewCancelled:
            self.done.emit(self, None)     # nobody is waiting for this answer
        except Exception as exc:
            log.exception("%s job failed", self.kind)
            self.failed.emit(self, str(exc))
        else:
            self.done.emit(self, result)


class TerrainPrint(QMainWindow):

    def __init__(self):
        super().__init__()
        self.resize(1280, 800)

        # -- state ----------------------------------------------------------
        self.project = None
        self.terrain = None                # built on first use, one per project
        self._terrain_sources: dict = {}   # what the terrain page's shapes came from
        self._terrain_scale = None         # the print scale it was built at
        self._terrain_geotiff = None       # …and the GeoTIFF it was given
        self._terrain_changed: list = []   # inputs changed since its borders
        self._unread: dict = {}            # files it could not read -> their time
        self._project_phase = INPUTS       # which of its two the project page is on
        self._stl_state = None
        self._phase_timer = QTimer(self)   # many changes, one check
        self._phase_timer.setSingleShot(True)
        self._phase_timer.setInterval(0)
        self._phase_timer.timeout.connect(self._sync_phases)
        self.layers = MapLayers()
        self.raster = None                 # the GeoTIFF's preview, once read
        self._raster_checked = True        # whether it has been held to the map
        self.diff = None                   # the difference on the map, if any
        self.diff_stem = None              # …and whose it is
        self._diffs: dict = {}             # stem -> (file times, ProvinceDiff)
        self._jobs: list = []              # every job not yet finished
        self._latest: dict = {}            # kind -> the job whose answer counts
        self._selection_artist = None
        self._framed = None                # what the view was last framed on
        self._grab = None                  # anchor of an in-progress left-drag
        self._dragged = False              # whether that drag passed PAN_SLOP_PX

        # -- the project page -----------------------------------------------
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(8, 6, 8, 4)
        root.setSpacing(4)

        self.figure = Figure(layout="none")
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.canvas.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.ax = self.figure.add_axes([0, 0, 1, 1])
        self._style_axis()

        self.btn_close = self._button("Close Project", self.close_project)
        self.btn_close.setToolTip(
            "Go back to the list of projects. This project stays as it is.")
        self.lbl_folder = self._path_label(FOLDER_WIDEST)
        self.btn_provinces = self._button("Provinces …", self.choose_provinces)
        self.btn_provinces.setToolTip(
            "Choose the GeoJSON files of the provinces to print, one file per "
            "province. This replaces the list, and any cleaned work is kept: "
            "a province added back finds its cleaned file again.")
        self.lbl_provinces = self._path_label("999 files")
        self.btn_surrounding = self._button("Surrounding …", self.choose_surrounding)
        self.btn_surrounding.setToolTip(
            "Choose the GeoJSON files of the regions around the provinces, "
            "such as the US states. They are shown for context and are not "
            "printed. This replaces the list.")
        self.lbl_surrounding = self._path_label("999 files")
        self.btn_geotiff = self._button("GeoTIFF …", self.choose_geotiff)
        self.btn_geotiff.setToolTip(
            "Choose the elevation raster to draw behind the map.\n\n"
            "A large file with no overviews takes about a minute to preview "
            "the first time. The map stays usable meanwhile, and the preview "
            "is kept in the project folder.")
        self.lbl_geotiff = self._path_label(GEOTIFF_WIDEST)

        self.crs_combo = QComboBox()
        for code, country in PROJECTIONS.items():
            self.crs_combo.addItem(country, code)
        self.crs_combo.setEnabled(False)
        self.crs_combo.setToolTip(
            "The map projection this project is worked and printed in. Pick "
            "the country's own: in another's the map comes out turned, and "
            "off its scale. It is kept with the project.\n\n"
            + "\n".join(f"{country}: {code}"
                        for code, country in PROJECTIONS.items()))
        self.crs_combo.activated.connect(self._on_crs_chosen)

        self.scale_spin = QSpinBox()
        self.scale_spin.setRange(PRINT_SCALE_MIN, PRINT_SCALE_MAX)
        self.scale_spin.setSingleStep(PRINT_SCALE_STEP)
        self.scale_spin.setValue(int(cfg("print.scale")))
        self.scale_spin.setGroupSeparatorShown(True)
        self.scale_spin.setPrefix("1 : ")
        self.scale_spin.setEnabled(False)
        self.scale_spin.setToolTip(
            "The reduction this project prints at, as 1:N. It is kept with the "
            "project, and the island editor and the terrain editor both work "
            "at it. Borders made at another scale have to be defined again.")
        self.scale_spin.valueChanged.connect(self._on_scale_changed)
        self.perkm_box = QLineEdit()
        self.perkm_box.setReadOnly(True)
        self.perkm_box.setToolTip(
            "Ground kilometres under one printed millimetre, at the scale on "
            "the left. Read-only — set the scale to change it.")
        self.perkm_box.setFixedWidth(
            self.perkm_box.fontMetrics().horizontalAdvance("000.00 km/mm") + 16)
        self.btn_real = self._button("Real Size", self.zoom_to_real_size,
                                     enabled=False)
        self.btn_real.setToolTip(
            "Zoom so the map is its printed size: a millimetre on screen "
            "becomes a millimetre on paper, at the scale on the left. Needs "
            "this monitor measured first — on one never measured it opens "
            "ScreenRuler.py, and zooms once that has measured it.")

        self.grp_project = self._group("Project", self.btn_close, self.lbl_folder)
        self.grp_inputs = self._group(
            "Inputs", self.btn_provinces, self.lbl_provinces, self.btn_surrounding,
            self.lbl_surrounding, self.btn_geotiff, self.lbl_geotiff)
        self.grp_print = self._group("Print", "Projection", self.crs_combo,
                                     "Scale", self.scale_spin,
                                     self.perkm_box, self.btn_real)
        row = QHBoxLayout()
        row.addWidget(self.grp_project)
        row.addWidget(self.grp_inputs)
        row.addWidget(self.grp_print)
        row.addStretch(1)
        root.addLayout(row)

        self.province_list = QListWidget()
        self.province_list.setToolTip(
            "The provinces in this project, and how far each has got. Select "
            "one here or on the map; double-click it to clean it up.")
        self.province_list.currentRowChanged.connect(self._on_province_changed)
        self.province_list.itemActivated.connect(lambda *_: self.clean_up())
        self.btn_clean = self._button("Clean Up", self.clean_up, enabled=False)
        self.btn_clean.setToolTip(
            "Open the selected province in the island editor, from its cleaned "
            "file if it has one. Saving writes to the project folder.")
        self._colour_button(self.btn_clean, GO_COLOUR)
        self.btn_build = self._button("Build STLs", self.build, enabled=False)
        self.btn_build.setToolTip(
            "Open the whole project in the terrain editor: cleaned provinces "
            "where there are any, the surrounding regions and the GeoTIFF. "
            "Its borders and STLs are saved in the project folder. This waits "
            "for the files to be read, and until nothing is wrong with them: "
            "see beside Next.")
        self._colour_button(self.btn_build, GO_COLOUR)
        self.btn_diff = QPushButton("Show Difference")
        self.btn_diff.setCheckable(True)
        self.btn_diff.setEnabled(False)
        self.btn_diff.setToolTip(
            "Compare the selected province's cleaned file with its original: "
            "land removed, land added, and the figures under this button.")
        self.btn_diff.toggled.connect(self._refresh_view)
        self.btn_diff.clicked.connect(lambda *_: self.canvas.setFocus())

        self.readout = QLabel()
        self.readout.setWordWrap(True)
        self.readout.setAlignment(Qt.AlignmentFlag.AlignLeft
                                  | Qt.AlignmentFlag.AlignTop)
        self.readout.setMinimumHeight(
            self.readout.fontMetrics().lineSpacing() * READOUT_LINES)

        self.grp_provinces = QGroupBox("Provinces")
        column = QVBoxLayout(self.grp_provinces)
        column.setContentsMargins(8, 2, 8, 4)
        column.setSpacing(4)
        for widget in (self.province_list, self.btn_clean, self.btn_diff,
                       self.btn_build):
            column.addWidget(widget)
        self.grp_difference = QGroupBox("Difference")
        column = QVBoxLayout(self.grp_difference)
        column.setContentsMargins(8, 2, 8, 4)
        column.addWidget(self.readout)

        self.lbl_stls = QLabel()
        self.lbl_stls.setWordWrap(True)
        self.lbl_stls.setAlignment(self.readout.alignment())
        self.lbl_stls.setFixedHeight(
            self.lbl_stls.fontMetrics().lineSpacing() * STL_LINES + 4)
        self.grp_stls = QGroupBox("STLs")
        column = QVBoxLayout(self.grp_stls)
        column.setContentsMargins(8, 2, 8, 4)
        column.addWidget(self.lbl_stls)

        self.side = QWidget()
        column = QVBoxLayout(self.side)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        column.addWidget(self.grp_provinces, 1)
        column.addWidget(self.grp_stls)
        column.addWidget(self.grp_difference)
        self.side.setFixedWidth(
            self.fontMetrics().horizontalAdvance(PANEL_WIDEST) + 40)

        middle = QHBoxLayout()
        middle.setSpacing(6)
        middle.addWidget(self.canvas, 1)
        middle.addWidget(self.side)
        root.addLayout(middle, 1)

        self.status = QLabel()
        self.status.setMinimumWidth(0)
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored,
                                  QSizePolicy.Policy.Preferred)
        font = self.status.font()
        if font.pointSizeF() > 0:
            font.setPointSizeF(font.pointSizeF() + STATUS_POINT_BUMP)
        self.status.setFont(font)
        self.nav = MapToolbar(self.canvas, self)
        bottom = QHBoxLayout()
        bottom.addWidget(self.status, 1)
        bottom.addWidget(self.nav)
        root.addLayout(bottom)

        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(10)
        root.addWidget(self.progress)

        # -- the editor page ------------------------------------------------
        self.editor = IslandEditor()
        self.editor.windowTitleChanged.connect(self._update_title)
        # Turned in the editor, the scale is the project's too.
        self.editor.scale_spin.valueChanged.connect(self.scale_spin.setValue)
        self.btn_save_return = QPushButton("Save && Return")
        self.btn_save_return.clicked.connect(self.save_and_return)
        self.btn_save_return.setToolTip(
            "Save this province to the project folder, return to the project "
            "and see what changed.")
        self._colour_button(self.btn_save_return, GO_COLOUR)
        self.btn_discard_return = QPushButton("Discard && Return")
        self.btn_discard_return.clicked.connect(self.discard_and_return)
        self.btn_discard_return.setToolTip(
            "Throw away the edits made since the last save and return to the "
            "project. You are asked first if there are any.")
        self._colour_button(self.btn_discard_return, DISCARD_COLOUR)
        self.lbl_editing = QLabel()
        self.lbl_editing.setSizePolicy(QSizePolicy.Policy.Ignored,   # a long path
                                       QSizePolicy.Policy.Preferred) # is cut off
        bar = QHBoxLayout()
        bar.setContentsMargins(8, 6, 8, 0)
        bar.setSpacing(6)
        bar.addWidget(self.btn_save_return)
        bar.addWidget(self.btn_discard_return)
        bar.addWidget(self.lbl_editing, 1)
        editor_page = QWidget()
        column = QVBoxLayout(editor_page)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addLayout(bar)
        column.addWidget(self.editor, 1)

        # -- the terrain page -----------------------------------------------
        self.btn_terrain_back = QPushButton("Back to Project")
        self.btn_terrain_back.clicked.connect(self.leave_terrain)
        self.btn_terrain_back.setToolTip(
            "Save the borders in the project folder and return to the project.")
        self.btn_reload = QPushButton("Reload Provinces")
        self.btn_reload.clicked.connect(self.reload_provinces)
        self.btn_reload.setToolTip(
            "Read the provinces again, after one has changed, and define the "
            "borders on the new shapes. Your connectors, splits, bridges and "
            "groups are put back; a connector placed by hand that no longer "
            "fits is kept, in red.")
        self.lbl_terrain = QLabel()
        self.lbl_terrain.setSizePolicy(QSizePolicy.Policy.Ignored,
                                       QSizePolicy.Policy.Preferred)
        bar = QHBoxLayout()
        bar.setContentsMargins(8, 6, 8, 0)
        bar.setSpacing(6)
        bar.addWidget(self.btn_terrain_back)
        bar.addWidget(self.btn_reload)
        bar.addWidget(self.lbl_terrain, 1)
        self.terrain_page = QWidget()
        self.terrain_column = QVBoxLayout(self.terrain_page)
        self.terrain_column.setContentsMargins(0, 0, 0, 0)
        self.terrain_column.setSpacing(0)
        self.terrain_column.addLayout(bar)

        self.start_page = self._build_start_page()
        self.stack = QStackedWidget()
        self.stack.addWidget(self.start_page)
        self.stack.addWidget(page)
        self.stack.addWidget(editor_page)
        self.stack.addWidget(self.terrain_page)
        self.phase_bar = self._build_phase_bar()
        whole = QWidget()
        column = QVBoxLayout(whole)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self.phase_bar)
        column.addWidget(self.stack, 1)
        self.setCentralWidget(whole)
        self.stack.currentChanged.connect(lambda *_: self._phase_timer.start())
        self.editor_page = editor_page
        self.project_page = page

        # -- the map --------------------------------------------------------
        self.canvas.mpl_connect("button_press_event", self._on_press)
        self.canvas.mpl_connect("motion_notify_event", self._on_motion)
        self.canvas.mpl_connect("button_release_event", self._on_release)
        self.canvas.mpl_connect("scroll_event", self._on_scroll)
        for key, (dx, dy) in ((Qt.Key.Key_Left, (-1, 0)),
                              (Qt.Key.Key_Right, (1, 0)),
                              (Qt.Key.Key_Down, (0, -1)),
                              (Qt.Key.Key_Up, (0, 1))):
            for modifier, step in ((0, PAN_STEP),
                                   (Qt.Modifier.SHIFT.value, PAN_STEP_COARSE),
                                   (Qt.Modifier.CTRL.value, PAN_STEP_FINE)):
                self._bind_pan(modifier | key.value, dx * step, dy * step)

        self._wire_shortcuts()
        self._sync_buttons()
        self._update_title()
        self._fill_projects()

    def _build_phase_bar(self) -> QWidget:
        """Back, the phases, what stands in the way, and Next."""
        bar = QWidget()
        row = QHBoxLayout(bar)
        row.setContentsMargins(8, 6, 8, 0)
        row.setSpacing(4)
        self.btn_phase_back = QPushButton("‹ Back")
        self.btn_phase_back.clicked.connect(
            lambda *_: self.go_to_phase(self.phase() - 1))
        self.btn_phase_back.setShortcut(QKeySequence("Ctrl+PgUp"))
        row.addWidget(self.btn_phase_back)
        self.phase_buttons = {}
        for phase, name in PHASE_NAMES.items():
            button = self.phase_buttons[phase] = QPushButton(f"{phase} · {name}")
            button.setCheckable(True)
            button.clicked.connect(
                lambda *_, phase=phase: self.go_to_phase(phase))
            button.setShortcut(QKeySequence(f"Ctrl+{phase}"))
            row.addWidget(button)
        self.btn_phase_next = QPushButton("Next ›")
        self.btn_phase_next.clicked.connect(
            lambda *_: self.go_to_phase(self.phase() + 1))
        self.btn_phase_next.setShortcut(QKeySequence("Ctrl+PgDown"))
        self._colour_button(self.btn_phase_next, GO_COLOUR)
        row.addWidget(self.btn_phase_next)
        self.lbl_phase = QLabel()
        self.lbl_phase.setSizePolicy(QSizePolicy.Policy.Ignored,
                                     QSizePolicy.Policy.Preferred)
        row.addWidget(self.lbl_phase, 1)
        return bar

    def _build_start_page(self) -> QWidget:
        """The projects, and the ways to start another."""
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(8, 6, 8, 4)
        root.setSpacing(4)

        heading = QLabel("TerrainPrint")
        font = heading.font()
        if font.pointSizeF() > 0:
            font.setPointSizeF(font.pointSizeF() + HEADING_POINT_BUMP)
        heading.setFont(font)
        root.addWidget(heading)

        self.btn_new = self._button("New Project …", self.new_project)
        self.btn_new.setToolTip(
            "Name a new project. It gets its own folder in Projects, and "
            "everything the map produces is saved there.")
        self.btn_open = self._button("Open Folder …", self.choose_folder)
        self.btn_open.setToolTip(
            "Choose a project folder anywhere on this computer. It stays in "
            "this list afterwards. A folder that is not a project becomes one.")
        self.grp_start = QGroupBox("Start")
        column = QVBoxLayout(self.grp_start)
        column.setContentsMargins(8, 2, 8, 4)
        column.setSpacing(4)
        column.addWidget(self.btn_new)
        column.addWidget(self.btn_open)
        column.addStretch(1)

        self.project_list = QListWidget()
        self.project_list.setSpacing(2)
        self.project_list.setToolTip(
            "Every project in Projects and any opened from elsewhere, latest "
            "first. Double-click one to open it where it was left.")
        self.project_list.itemActivated.connect(self._on_project_activated)
        self.grp_projects = QGroupBox("Projects")
        column = QVBoxLayout(self.grp_projects)
        column.setContentsMargins(8, 2, 8, 4)
        column.addWidget(self.project_list)

        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(self.grp_start)
        row.addWidget(self.grp_projects, 1)
        root.addLayout(row, 1)

        self.start_status = QLabel()
        root.addWidget(self.start_status)
        return page

    # -- construction helpers ----------------------------------------------
    @staticmethod
    def _group(title: str, *contents) -> QGroupBox:
        """A titled box of controls; bare strings become labels."""
        box = QGroupBox(title)
        row = QHBoxLayout(box)
        row.setContentsMargins(8, 2, 8, 4)
        row.setSpacing(4)
        for item in contents:
            row.addWidget(QLabel(item) if isinstance(item, str) else item)
        return box

    def _button(self, text, slot, enabled=True) -> QPushButton:
        button = QPushButton(text)
        button.clicked.connect(lambda *_: slot())
        button.clicked.connect(lambda *_: self.canvas.setFocus())
        button.setEnabled(enabled)
        return button

    @staticmethod
    def _colour_button(button, colour: str) -> None:
        """Fill ``button`` with ``colour``, greyed by the palette when disabled.

        The text is set here, against the rule, because the fill is too: white
        on this fill reads the same on any theme, and a theme's own may not.
        """
        hover = QColor(colour).darker(HOVER_DARKER).name()
        pressed = QColor(colour).darker(PRESSED_DARKER).name()
        button.setStyleSheet(
            f"QPushButton {{ background-color: {colour}; color: white;"
            f" border: 1px solid {pressed}; border-radius: 3px; padding: 3px 10px; }}"
            f" QPushButton:hover {{ background-color: {hover}; }}"
            f" QPushButton:pressed {{ background-color: {pressed}; }}"
            " QPushButton:disabled { background-color: palette(button);"
            " color: palette(mid); border-color: palette(mid); }")

    def _path_label(self, widest: str) -> QLabel:
        """A label for a chosen file, one width whatever it comes to hold."""
        label = QLabel()
        label.setFixedWidth(self.fontMetrics().horizontalAdvance(widest))
        return label

    def _wire_shortcuts(self) -> None:
        """Every button's key, in one table so a clash shows at a glance."""
        for widget, sequence in ((self.btn_new, "Ctrl+N"),
                                 (self.btn_open, "Ctrl+O"),
                                 (self.btn_close, "Ctrl+W"),
                                 (self.btn_provinces, "Ctrl+P"),
                                 (self.btn_surrounding, "Ctrl+Shift+P"),
                                 (self.btn_geotiff, "Ctrl+G"),
                                 (self.btn_real, "Ctrl+R"),
                                 (self.btn_clean, "C"),
                                 (self.btn_diff, "D"),
                                 (self.btn_build, "B"),
                                 # On the editor's page, whose keys are its own:
                                 # these have to clear all of those.
                                 (self.btn_save_return, "Ctrl+B"),
                                 (self.btn_discard_return, "Ctrl+Shift+B"),
                                 # And on the terrain page, likewise.
                                 (self.btn_terrain_back, "Ctrl+W"),
                                 (self.btn_reload, "Ctrl+R")):
            widget.setShortcut(QKeySequence(sequence))
            IslandEditor._hint(widget, widget.shortcut())

    def _bind_pan(self, sequence, fx: float, fy: float) -> None:
        """Pan by ``(fx, fy)`` of the view on a key, while the canvas has focus."""
        shortcut = QShortcut(QKeySequence(sequence), self.canvas,
                             activated=lambda: self._pan_by(fx, fy))
        shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)

    def _style_axis(self) -> None:
        self.ax.clear()
        self.ax.set_aspect("equal", adjustable="datalim")
        self.ax.set_xticks([])
        self.ax.set_yticks([])

    # -- the start page -----------------------------------------------------
    @staticmethod
    def _elsewhere() -> list:
        """The project folders opened from outside ``PROJECTS_DIR``."""
        return cfg("project.elsewhere", [], config=load_files(*settings_files()))

    def _fill_projects(self) -> None:
        """Rewrite the list of projects from what is on disk."""
        self.project_list.clear()
        for summary in find_projects(PROJECTS_DIR, self._elsewhere()):
            item = QListWidgetItem(f"{summary.folder.name}\n{project_stats(summary)}")
            item.setData(Qt.ItemDataRole.UserRole, str(summary.folder))
            item.setToolTip(str(summary.folder))
            self.project_list.addItem(item)
        self.start_status.setText(SOME_PROJECTS if self.project_list.count()
                                  else NO_PROJECTS)

    def _on_project_activated(self, item) -> None:
        self.open_folder(item.data(Qt.ItemDataRole.UserRole))

    def new_project(self) -> None:
        name, accepted = QInputDialog.getText(self, "New project", "Project name")
        if not accepted:
            return
        try:
            project = create_project(PROJECTS_DIR, name)
        except ProjectError as exc:
            QMessageBox.critical(self, "Project failed", str(exc))
            return
        self.open_folder(project.folder)

    def choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, "Project folder", _dir_or_cwd(PROJECTS_DIR))
        if folder:
            self.open_folder(folder)

    # -- the STLs -----------------------------------------------------------
    def _show_stls(self) -> None:
        """Say on both pages whether there are STLs, and if they still hold."""
        if self.project is None:
            self.lbl_stls.clear()
            return
        terrain = self.terrain
        if terrain is not None and terrain.busy:
            return                     # half written; asked again at the end
        try:
            state = project_stl_state(self.project, terrain)
        except Exception as exc:
            log.exception("STLs not checked")
            state = StlState(UNKNOWN, [f"The check failed: {exc}"])
        self._stl_state = state
        self._phase_timer.start()
        head = f"{STL_MARKS[state.state]} {state.headline()}"
        reasons = "\n".join(state.reasons)
        # The label holds the first reason or two; the tooltip has them all.
        text = head if not state.reasons else f"{head}\n{state.reasons[0]}"
        if len(state.reasons) > 1:
            text += f" (+{len(state.reasons) - 1} more)"
        tip = f"{head}\n{reasons}".strip() + (
            "\n\nCompared with what Process All would build now.")
        self.lbl_stls.setText(text)
        self.lbl_stls.setToolTip(tip)
        if terrain is not None:
            terrain.show_output_state(text, tip)

    def _on_printed(self, report) -> None:
        """Leave beside the pieces what they were built from."""
        terrain = self.terrain
        try:
            record_build(self.project.stl_dir, describe_build(
                terrain.raster_path, describe_borders(terrain.borders),
                describe_settings(**terrain.build_settings()),
                self._terrain_sources), report)
        except Exception:              # the pieces are good all the same
            log.exception("The build was not noted")

    # -- the phases ---------------------------------------------------------
    def phase(self) -> int:
        """The phase on screen."""
        if self.terrain is not None \
                and self.stack.currentWidget() is self.terrain_page:
            return STLS if self.terrain.tabs.currentIndex() == STL_TAB else BORDERS
        return self._project_phase

    def phase_problems(self, phase: int) -> list:
        """What has to be put right before leaving ``phase``."""
        return {INPUTS: self._input_problems, CLEAN_UP: self._cleaned_problems,
                BORDERS: self._border_problems, STLS: list}[phase]()

    def _input_problems(self) -> list:
        project = self.project
        if not project.provinces:
            return ["Choose the province files."]
        gone = [p for p in [*project.provinces, *project.surrounding]
                if not p.is_file()]
        found = []
        if gone:
            found.append(f"Files not found: {_named(p.name for p in gone)}.")
        # Each begins with the file's name; one gone is named already.
        found += [f"Could not be read: {text}" for text in self.layers.problems
                  if text.split(":")[0] not in {p.name for p in gone}]
        if project.geotiff is None:
            return found + ["Choose the GeoTIFF."]
        if not project.geotiff.is_file():
            return found + [f"GeoTIFF not found: {project.geotiff.name}."]
        if self.raster is None:
            if "raster" not in self._latest:
                found.append(f"{project.geotiff.name} could not be read.")
        elif outside := self._off_raster():
            found.append(f"The GeoTIFF does not cover {_named(outside)}.")
        return found

    def _cleaned_problems(self) -> list:
        self._unread = {path: stamp for path, stamp in self._unread.items()
                        if path.is_file() and path.stat().st_mtime_ns == stamp}
        return [f"Could not be read: {path.name}. Clean it up again."
                for path in self._unread]

    def _border_problems(self) -> list:
        terrain = self.terrain
        if terrain is None:
            return ["Open the borders first."]
        found = []
        if self._terrain_changed:
            found.append("Changed since these borders were made: "
                         f"{_named(self._terrain_changed)}. "
                         "Press Reload Provinces.")
        made_at = self._borders_scale()
        if made_at not in (None, self.scale_spin.value()):
            found.append(f"The borders were made at 1:{grouped(int(made_at))}, "
                         f"not 1:{grouped(self.scale_spin.value())}. "
                         "Press Define.")
        if terrain.raster_path is None:
            found.append("Open the GeoTIFF on the Import tab.")
        return found + terrain.border_problems()

    def _waiting(self) -> str:
        """What is still running that a phase cannot be left in the middle of."""
        if self.terrain is not None and self.terrain.busy:
            return "Wait for this run to finish."
        if self._latest.keys() & {"map", "raster"}:
            return "Reading the files …"
        return ""

    def _stopped_at(self, target: int) -> int | None:
        """The first phase before ``target`` with something wrong, or None."""
        return next((p for p in PHASES[:target - 1] if self.phase_problems(p)),
                    None)

    def go_to_phase(self, target: int) -> None:
        """Show ``target``: always, going back; going on, only if every phase
        before it is free of errors."""
        if self.project is None or target not in PHASES:
            return
        if not self._waiting() and (target <= self.phase()
                                    or self._stopped_at(min(target, BORDERS)) is None):
            self._show_phase(target)
        self._sync_phases()

    def _show_phase(self, target: int) -> None:
        on_terrain = self.stack.currentWidget() is self.terrain_page
        if target < BORDERS:
            if on_terrain:
                self.leave_terrain()
                if self.stack.currentWidget() is self.terrain_page:
                    return                           # the borders did not save
            self._project_phase = target
            if target == CLEAN_UP:
                self._select_uncleaned()
            return
        if not on_terrain:
            self.build()
            if self.stack.currentWidget() is not self.terrain_page:
                return                               # a file would not read
        # Going in may have shown that the provinces changed.
        ready = target == STLS and not self.terrain.busy \
            and not self._border_problems()
        self.terrain.tabs.setTabEnabled(STL_TAB, ready)
        self.terrain.tabs.setCurrentIndex(STL_TAB if ready else BORDERS_TAB)

    def _select_uncleaned(self) -> None:
        """Put the selection on a province still to clean, if it is not."""
        raw = [i for i, source in enumerate(self.project.provinces)
               if self.project.status(source) == RAW]
        if raw and self.province_list.currentRow() not in raw:
            self.province_list.setCurrentRow(raw[0])
        self.province_list.setFocus()

    def _phase_note(self, phase: int) -> str:
        """What there is to do in a phase with nothing wrong in it."""
        if phase == CLEAN_UP:
            raw = sum(self.project.status(s) == RAW for s in self.project.provinces)
            if raw:
                return (f"{raw} of {len(self.project.provinces)} province(s) not "
                        "cleaned. Clean them up, or go on with them as they are.")
        if phase == STLS:
            state = self._stl_state
            if state is None or state.state == NOT_BUILT:
                return "Press Process All to build the pieces."
            if state.state != CURRENT:
                return f"STLs: {state.headline()}. Press Process All."
            return f"● STLs: {state.headline()}. All done."
        return "● Ready for the next phase."

    def _sync_phases(self) -> None:
        """The phase bar, and every other way on, as the work stands."""
        page = self.stack.currentWidget()
        self.phase_bar.setVisible(self.project is not None and page in (
            self.project_page, self.terrain_page))
        if self.project is None:
            self.btn_build.setEnabled(False)
            return
        phase, waiting = self.phase(), self._waiting()
        found = {p: self.phase_problems(p) for p in PHASES}
        stopped = next((p for p in PHASES if found[p]), STLS)
        terrain = self.terrain
        if terrain is not None and not terrain.busy:
            if found[BORDERS] and terrain.tabs.currentIndex() == STL_TAB:
                terrain.tabs.setCurrentIndex(BORDERS_TAB)
                phase = self.phase()
            terrain.tabs.setTabEnabled(STL_TAB, not found[BORDERS])
        self.btn_build.setEnabled(not waiting and stopped >= BORDERS)

        # An earlier phase can go wrong behind one: a file deleted, say.
        at = min(stopped, phase)
        problems = found[at]
        if waiting:
            text = tip = waiting
        elif problems:
            where = "" if at == phase else f"{PHASE_NAMES[at]}: "
            text = f"⚠ {where}{problems[0]}"
            if len(problems) > 1:
                text += f" (+{len(problems) - 1} more)"
            tip = "\n".join([f"To put right in {PHASE_NAMES[at]}:", *problems])
        else:
            text = tip = self._phase_note(phase)
        self.lbl_phase.setText(text)
        self.lbl_phase.setToolTip(tip)

        def tell(button, tip):
            button.setToolTip(tip)
            IslandEditor._hint(button, button.shortcut())

        for p, button in self.phase_buttons.items():
            button.setChecked(p == phase)
            button.setEnabled(p == phase or not waiting
                              and (p < phase or p <= stopped))
            tell(button, PHASE_TIPS[p])
        self.btn_phase_back.setEnabled(not waiting and phase > INPUTS)
        tell(self.btn_phase_back, "Go back a phase. Your work is kept.")
        self.btn_phase_next.setEnabled(not waiting and phase < STLS
                                       and stopped > phase)
        tell(self.btn_phase_next,
             "This is the last phase." if phase == STLS
             else tip if waiting or problems
             else f"Go on to {PHASE_NAMES[phase + 1]}.")

    # -- project and inputs -------------------------------------------------
    def _forget_project(self) -> None:
        """Drop what the window holds of a project; its work stops counting."""
        for job in self._jobs:
            job.cancel.set()
        self._latest.clear()
        self._diffs.clear()
        self.diff = self.diff_stem = None
        self.raster = None
        self.layers = MapLayers()
        self._framed = None
        self._unread = {}
        self._stl_state = None
        self._project_phase = INPUTS

    def open_folder(self, folder) -> bool:
        """Open the project in ``folder``, making it one if need be."""
        try:
            project = open_project(folder)
        except ProjectError as exc:
            QMessageBox.critical(self, "Project failed", str(exc))
            return False
        self._forget_project()
        self.project = project
        self._remember(project.folder)
        self._fill_list()
        self._show_crs()
        self._read_map()
        self._read_raster()
        self._show_inputs()
        self._show_scale()
        self._show_stls()
        self._sync_buttons()
        self.stack.setCurrentWidget(self.project_page)
        self._update_title()
        self.status.setText(f"Opened the project in {project.folder.name}."
                            if project.provinces else
                            "Project ready. Choose the province files next.")
        return True

    def _remember(self, folder: Path) -> None:
        """Keep a project from outside ``PROJECTS_DIR`` in the list."""
        known = self._elsewhere()
        if folder.resolve().parent != PROJECTS_DIR.resolve() and str(folder) not in known:
            update_local("project.elsewhere", [*known, str(folder)])

    def close_project(self) -> None:
        """Go back to the start page."""
        self._close_terrain()
        self._forget_project()
        self.project = None
        self._fill_list()
        self._sync_buttons()
        self._refresh_view()
        self._fill_projects()
        self.stack.setCurrentWidget(self.start_page)
        self._update_title()
        self.project_list.setFocus()

    def _input_dir(self, paths, fallback: Path) -> str:
        return str(paths[0].parent) if paths else _dir_or_cwd(fallback)

    def choose_provinces(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Province GeoJSONs",
            self._input_dir(self.project.provinces, DEFAULT_LOAD_DIR), GEOJSON_FILTER)
        if paths:
            self.set_inputs(provinces=paths)

    def choose_surrounding(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Surrounding GeoJSONs",
            self._input_dir(self.project.surrounding, DEFAULT_LOAD_DIR), GEOJSON_FILTER)
        if paths:
            self.set_inputs(surrounding=paths)

    def choose_geotiff(self) -> None:
        start = self.project.geotiff.parent if self.project.geotiff else _ROOT / "Data"
        path, _ = QFileDialog.getOpenFileName(
            self, "GeoTIFF", _dir_or_cwd(start), GEOTIFF_FILTER)
        if path:
            self.set_inputs(geotiff=path)

    def set_inputs(self, provinces=None, surrounding=None, geotiff=None) -> None:
        """Record new inputs in the project, and put them on the map."""
        try:
            if provinces is not None:
                self.project.set_provinces(provinces)
            if surrounding is not None:
                self.project.set_surrounding(surrounding)
            if geotiff is not None:
                self.project.set_geotiff(geotiff)
        except ProjectError as exc:
            QMessageBox.critical(self, "Project failed", str(exc))
            return
        if provinces is not None:
            self._fill_list()
            self._framed = None
        if provinces is not None or surrounding is not None:
            self._read_map()
        if geotiff is not None:
            self._read_raster()
        self._show_inputs()
        self._show_stls()
        self._sync_buttons()

    def _show_inputs(self) -> None:
        """Say what the project holds, in the Inputs row."""
        def elided(label, text):
            label.setText(self.fontMetrics().elidedText(
                text, Qt.TextElideMode.ElideMiddle, label.width()))
            label.setToolTip(text)

        project = self.project
        elided(self.lbl_folder, str(project.folder))
        self.lbl_provinces.setText(f"{len(project.provinces)} files")
        self.lbl_surrounding.setText(f"{len(project.surrounding)} files")
        elided(self.lbl_geotiff, project.geotiff.name if project.geotiff else "none")

    # -- projection ---------------------------------------------------------
    def _show_crs(self) -> None:
        """Put the project's projection in the box, and hand it to the editor.

        One written in ``project.json`` that is not on the list joins it for
        as long as the project is open.
        """
        crs = self.project.work_crs
        while self.crs_combo.count() > len(PROJECTIONS):
            self.crs_combo.removeItem(self.crs_combo.count() - 1)
        if self.crs_combo.findData(crs) < 0:
            self.crs_combo.addItem(crs, crs)
        self.crs_combo.setCurrentIndex(self.crs_combo.findData(crs))
        self.editor.work_crs = crs

    def _on_crs_chosen(self, _index: int) -> None:
        """Work the project in the projection picked, asking first if there
        is work in the old one."""
        crs = self.crs_combo.currentData()
        if self.project is None or crs == self.project.work_crs:
            return
        carried = []
        if (self.project.borders_dir / "borders.geojson").is_file():
            carried.append("The saved borders are carried over, but their "
                           "widths will be slightly off until you define them "
                           "again on the Borders tab.")
        if self.project.background_file.is_file():
            carried.append("The picture behind the Borders map has to be "
                           "placed again.")
        if carried and QMessageBox.question(
                self, "Change projection",
                f"Change the projection to {self.crs_combo.currentText()}?\n\n"
                + "\n\n".join(carried),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel) != QMessageBox.StandardButton.Yes:
            self._show_crs()
            return
        try:
            self.project.set_crs(crs)
        except ProjectError as exc:
            QMessageBox.critical(self, "Project failed", str(exc))
        self._show_crs()
        # Everything drawn or built so far is in the old one. The borders were
        # saved on the way out of the terrain page.
        self._close_terrain()
        self._forget_project()
        self._refresh_view()
        self._read_map()
        self._read_raster()
        self._show_stls()
        self._sync_buttons()

    # -- print scale --------------------------------------------------------
    def _scale(self) -> int:
        """The project's print scale denominator, else the config's."""
        if self.project is not None and self.project.scale is not None:
            return self.project.scale
        return int(cfg("print.scale", config=load_files(*settings_files())))

    def _show_scale(self) -> None:
        """Put the project's scale in the box, and hand it to the editors."""
        scale = self._scale()
        self.scale_spin.blockSignals(True)
        self.scale_spin.setValue(scale)
        self.scale_spin.blockSignals(False)
        self._apply_scale(scale)

    def _apply_scale(self, scale: int) -> None:
        """Make ``scale`` the one both editors work at.

        The terrain editor reads it from the settings files when it is built,
        so it goes there as well, and a terrain page built at another scale is
        let go. Its borders were saved on the way out, and come back on the
        next build with the scale they were made at.
        """
        self.perkm_box.setText(f"{km_per_mm(scale):g} km/mm")
        if self.editor.scale_spin.value() != scale:
            self.editor.scale_spin.setValue(scale)
        if cfg("print.scale", config=load_files(*settings_files())) != scale:
            update_local("print.scale", scale)
        if self.terrain is not None and self._terrain_scale != scale:
            self._close_terrain()

    def _on_scale_changed(self, scale: int) -> None:
        if self.project is None:
            return
        if self.project.scale != scale:
            try:
                self.project.set_scale(scale)
            except ProjectError as exc:
                QMessageBox.critical(self, "Project failed", str(exc))
                return
        self._apply_scale(scale)
        self._show_stls()
        self.status.setText(f"The project prints at 1:{grouped(scale)}, "
                            f"{km_per_mm(scale):g} km of ground to the mm.")

    def _screen_calibration(self):
        """``(pixels per screen mm, monitor)`` here, or ``(None, monitor)``."""
        centre = self.frameGeometry().center()
        screen = self.screen() or QApplication.primaryScreen()
        size = ((screen.geometry().width(), screen.geometry().height())
                if screen is not None else None)
        monitor = monitor_at(centre.x(), centre.y(), size)
        ppi = load_saved_ppi(monitor, load_config())
        return (px_per_mm(ppi) if ppi else None), monitor

    def zoom_to_real_size(self) -> None:
        """Zoom the map so a millimetre on screen is a millimetre on paper.

        The view is scaled about its middle, as the island editor does it, so
        the limits stay the ones matplotlib has already fitted to the aspect.
        """
        screen_px_per_mm, monitor = self._screen_calibration()
        if screen_px_per_mm is None:
            self.measure_screen(monitor)
            return
        scale = self.scale_spin.value()
        wanted = screen_px_per_mm / (to_km(1.0, scale) * 1000.0)   # px per metre
        origin = self.ax.transData.transform((0.0, 0.0))
        current = abs(self.ax.transData.transform((1.0, 0.0))[0] - origin[0])
        if current <= 0 or wanted <= 0:
            return
        factor = current / wanted
        for get, put in ((self.ax.get_xlim, self.ax.set_xlim),
                         (self.ax.get_ylim, self.ax.set_ylim)):
            low, high = get()
            middle, half = (low + high) / 2, (high - low) * factor / 2
            put(middle - half, middle + half)
        self.canvas.draw_idle()
        self.status.setText(
            f"Real size at 1:{grouped(scale)}: 1 mm on screen is 1 mm on paper "
            f"({km_per_mm(scale):g} km of ground), measured at "
            f"{screen_px_per_mm * MM_PER_INCH:.1f} px/in on {monitor.label}.")

    def measure_screen(self, monitor) -> None:
        """Open ScreenRuler.py for ``monitor``; Real Size follows if it measures.

        The editor's launcher, so the two pages never open two rulers.
        """
        if not self.editor.ruler.open(self._on_ruler_closed, self._on_ruler_failed):
            self.status.setText("ScreenRuler is already open. Measure the "
                                "screen there and close it.")
            return
        self.status.setText(
            f"No screen measurement for {monitor.label}, so ScreenRuler is "
            "open. Measure the screen and close it, and Real Size follows.")

    def _on_ruler_closed(self) -> None:
        screen_px_per_mm, monitor = self._screen_calibration()
        if screen_px_per_mm is None:
            self.status.setText(f"Still no screen measurement for {monitor.label}. "
                                "Measure it with ScreenRuler on this monitor.")
            return
        if self.stack.currentWidget() is self.project_page:
            self.zoom_to_real_size()

    def _on_ruler_failed(self, message: str) -> None:
        self.status.setText(f"ScreenRuler would not start: {message}")

    def _fill_list(self) -> None:
        """Rewrite the province list, keeping the selection where it can."""
        current = self._source()
        self.province_list.blockSignals(True)
        self.province_list.clear()
        provinces = self.project.provinces if self.project else []
        row = 0 if provinces else -1
        for index, source in enumerate(provinces):
            status = self.project.status(source)
            self.province_list.addItem(
                f"{STATUS_MARKS[status]} {source.stem} — {status}")
            if source == current:
                row = index
        self.province_list.setCurrentRow(row)
        self.province_list.blockSignals(False)

    def _source(self):
        """The selected province's source file, or None."""
        row = self.province_list.currentRow()
        if self.project is None or not 0 <= row < len(self.project.provinces):
            return None
        return self.project.provinces[row]

    # -- work off the UI thread ---------------------------------------------
    def _start(self, kind, fn, *args) -> None:
        """Run ``fn``. A newer job of the same kind replaces this one's answer."""
        previous = self._latest.get(kind)
        if previous is not None:
            previous.cancel.set()
        job = Job(kind, fn, args)
        job.thread_ = QThread(self)
        job.moveToThread(job.thread_)
        job.thread_.started.connect(job.run)
        job.done.connect(self._on_job_done)
        job.failed.connect(self._on_job_failed)
        self._jobs.append(job)
        self._latest[kind] = job
        self.progress.setRange(0, 0)
        self.progress.setVisible(True)
        job.thread_.start()

    def _finish(self, job) -> bool:
        """Retire ``job``, and say whether its answer is still wanted."""
        if job not in self._jobs:           # queued before the window closed
            return False
        job.thread_.quit()
        job.thread_.wait()
        self._jobs.remove(job)
        self.progress.setVisible(bool(self._jobs))
        wanted = self._latest.get(job.kind) is job
        if wanted:
            del self._latest[job.kind]
        return wanted

    def _on_job_done(self, job, result) -> None:
        if self._finish(job):
            {"map": self._on_map_read, "raster": self._on_raster_read,
             "diff": self._on_diff_read}[job.kind](result)
        self._sync_buttons()

    def _on_job_failed(self, job, message: str) -> None:
        if not self._finish(job):
            return
        self._sync_buttons()
        if job.kind == "diff":
            self.btn_diff.setChecked(False)
        QMessageBox.critical(self, f"{job.kind.capitalize()} failed", message)
        self.status.setText(f"That failed: {message}")

    def _read_map(self) -> None:
        self._start("map", load_map, list(self.project.provinces),
                    list(self.project.surrounding), self.project.work_crs)
        self.status.setText("Reading the province files …")

    def _on_map_read(self, layers) -> None:
        self.layers = layers
        self._refresh_view()
        if layers.problems:
            QMessageBox.warning(self, "Files left off the map",
                                "\n".join(layers.problems))
        self.status.setText(
            f"{len(layers.provinces)} province(s) and "
            f"{len(layers.surrounding)} surrounding region(s) on the map.")
        self._check_raster()

    def _read_raster(self) -> None:
        """Start reading the GeoTIFF, if the project names one that exists."""
        self.raster = None
        geotiff = self.project.geotiff
        if geotiff is None:
            return
        if not geotiff.is_file():
            QMessageBox.warning(self, "GeoTIFF not found", str(geotiff))
            return
        self._start("raster", raster_preview, geotiff, self.project.work_crs,
                    self.project.preview_dir)
        self.status.setText("Reading the GeoTIFF, which can take a minute "
                            "the first time. Carry on meanwhile.")

    def _on_raster_read(self, preview) -> None:
        self.raster = preview
        self._raster_checked = False
        self._framed = None if not self.layers.provinces else self._framed
        self._refresh_view()
        self.status.setText(f"{self.project.geotiff.name} is on the map.")
        self._check_raster()

    def _check_raster(self) -> None:
        """Warn once if the GeoTIFF does not lie under the provinces."""
        if self._raster_checked or self.raster is None or not self.layers.provinces:
            return
        self._raster_checked = True
        if len(self._off_raster()) == len(self.layers.provinces):
            QMessageBox.warning(
                self, "GeoTIFF is elsewhere",
                f"{self.project.geotiff.name} does not overlap any province. "
                "Its coordinate system may be labelled wrongly.")

    def _off_raster(self) -> list:
        """The provinces that lie wholly off the GeoTIFF."""
        left, right, bottom, top = self.raster.extent
        return [name for name, g in self.layers.provinces.items()
                if not (g.bounds[0] < right and g.bounds[2] > left
                        and g.bounds[1] < top and g.bounds[3] > bottom)]

    # -- the map ------------------------------------------------------------
    def _on_province_changed(self, _row: int) -> None:
        self._sync_buttons()
        self._refresh_view()

    def _refresh_view(self, *_) -> None:
        """Show the difference if it is asked for and known, else the overview."""
        source = self._source()
        if self.btn_diff.isChecked() and source is not None:
            self._ask_diff(source)
        else:
            self.diff = self.diff_stem = None
            self._draw_overview()
            self._write_readout()

    def _ask_diff(self, source) -> None:
        """Draw ``source``'s difference, measuring it first if the files moved."""
        cleaned = self.project.cleaned_path(source)
        stamp = (source.stat().st_mtime_ns, cleaned.stat().st_mtime_ns)
        known = self._diffs.get(source.stem)
        if known is not None and known[0] == stamp:
            self._show_diff(source.stem, known[1])
            return
        self.readout.setText("Comparing …")
        self.status.setText(f"Comparing {source.stem} with its original …")
        self._diff_request = (source.stem, stamp)
        self._start("diff", load_diff, source, cleaned,
                    self.project.work_crs)

    def _on_diff_read(self, diff) -> None:
        stem, stamp = self._diff_request
        self._diffs[stem] = (stamp, diff)
        source = self._source()
        if self.btn_diff.isChecked() and source is not None and source.stem == stem:
            self._show_diff(stem, diff)

    def _show_diff(self, stem: str, diff) -> None:
        self.diff, self.diff_stem = diff, stem
        self._draw_diff()
        self._write_readout()
        self.status.setText(f"{stem}: no difference from the original."
                            if diff.identical else
                            f"{stem} against its original, red removed and "
                            "green added.")

    def _plot(self, geom, **style) -> None:
        """Draw a polygonal geometry on the map, if there is anything to draw."""
        parts = _polygons(geom)
        if parts:
            gpd.GeoSeries(parts).plot(ax=self.ax, aspect=None, **style)

    def _frame(self, bounds) -> None:
        minx, miny, maxx, maxy = bounds
        pad = max(maxx - minx, maxy - miny, 1.0) * FRAME_MARGIN
        self.ax.set_xlim(minx - pad, maxx + pad)
        self.ax.set_ylim(miny - pad, maxy + pad)
        # Home goes back to this view, not to the one before the redraw.
        self.nav.update()
        self.nav.push_current()

    def _map_bounds(self):
        """The bounds of everything on the overview, or None if it is empty."""
        boxes = [g.bounds for g in (*self.layers.provinces.values(),
                                    *self.layers.surrounding)]
        if not boxes:
            return None
        return (min(b[0] for b in boxes), min(b[1] for b in boxes),
                max(b[2] for b in boxes), max(b[3] for b in boxes))

    def _draw_overview(self) -> None:
        keep = self._framed == "overview"
        xlim, ylim = self.ax.get_xlim(), self.ax.get_ylim()
        self._style_axis()
        self._selection_artist = None
        alpha = 1.0
        handles = []
        if self.raster is not None:
            alpha = OVER_RASTER_ALPHA
            low, high = RASTER_RANGE_M
            self.ax.imshow(np.ma.masked_invalid(self.raster.values),
                           extent=self.raster.extent, cmap=RASTER_CMAP, vmin=low,
                           vmax=high, interpolation="nearest", zorder=0)
            self.ax.set_aspect("equal", adjustable="datalim")
        for geom in self.layers.surrounding:
            self._plot(geom, facecolor=SURROUND_COLOUR, edgecolor=EDGE_COLOUR,
                       linewidth=0.3, alpha=alpha, zorder=1)
        if self.layers.surrounding:
            handles.append(Patch(facecolor=SURROUND_COLOUR, edgecolor=EDGE_COLOUR,
                                 label="Surrounding"))
        for geom in self.layers.provinces.values():
            self._plot(geom, facecolor=ISLAND_COLOUR, edgecolor=EDGE_COLOUR,
                       linewidth=0.5, alpha=alpha, zorder=2)
        if self.layers.provinces:
            handles.append(Patch(facecolor=ISLAND_COLOUR, edgecolor=EDGE_COLOUR,
                                 label="Province"))
            handles.append(Patch(facecolor=SELECT_COLOUR, edgecolor=EDGE_COLOUR,
                                 label="Selected"))
            self.ax.legend(handles=handles, loc="lower left", framealpha=0.9)
        self._draw_selection()
        bounds = self._map_bounds()
        if keep:
            self.ax.set_xlim(xlim)
            self.ax.set_ylim(ylim)
        elif bounds is not None:
            self._frame(bounds)
            self._framed = "overview"
        self.canvas.draw_idle()

    def _draw_selection(self) -> None:
        """Mark the selected province; one artist, so selecting stays quick."""
        if self._selection_artist is not None:
            self._selection_artist.remove()
            self._selection_artist = None
        source = self._source()
        geom = self.layers.provinces.get(source.stem) if source else None
        if geom is not None:
            count = len(self.ax.collections)
            self._plot(geom, facecolor=SELECT_COLOUR, edgecolor=EDGE_COLOUR,
                       linewidth=0.8, zorder=3)
            self._selection_artist = self.ax.collections[count]

    def _draw_diff(self) -> None:
        """The province as cleaned, with what changed picked out."""
        diff = self.diff
        self._style_axis()
        self._selection_artist = None
        self._plot(diff.kept, facecolor=ISLAND_COLOUR, edgecolor=EDGE_COLOUR,
                   linewidth=0.3, zorder=1)
        # Edged in their own colour, wider than the fill needs: a removed islet
        # is under a pixel across at province extent, and a hairline stays seen.
        self._plot(diff.removed, facecolor=REMOVE_COLOUR, edgecolor=REMOVE_COLOUR,
                   linewidth=1.2, zorder=2)
        self._plot(diff.added, facecolor=ADDED_COLOUR, edgecolor=ADDED_COLOUR,
                   linewidth=1.2, zorder=3)
        self.ax.legend(handles=[
            Patch(facecolor=ISLAND_COLOUR, edgecolor=EDGE_COLOUR, label="Unchanged"),
            Patch(facecolor=REMOVE_COLOUR, label="Removed"),
            Patch(facecolor=ADDED_COLOUR, label="Added")],
            loc="lower left", framealpha=0.9)
        pieces = [g for g in (diff.kept, diff.removed, diff.added) if g is not None]
        boxes = [g.bounds for g in pieces if not g.is_empty]
        self._frame((min(b[0] for b in boxes), min(b[1] for b in boxes),
                     max(b[2] for b in boxes), max(b[3] for b in boxes)))
        self._framed = self.diff_stem
        self.canvas.draw_idle()

    def _write_readout(self) -> None:
        d = self.diff
        if d is None:
            source = self._source()
            status = self.project.status(source) if source else None
            self.readout.setText({
                RAW: "Not cleaned yet.",
                CLEANED: "Cleaned. ‘Show Difference’ compares it with the original.",
                MISSING: "The source file has gone.",
            }.get(status, ""))
            return
        change = d.land_after_km2 - d.land_before_km2
        share = change / d.land_before_km2 * 100 if d.land_before_km2 else 0.0
        self.readout.setText(
            f"Land {d.land_before_km2:,.0f} → {d.land_after_km2:,.0f} km²\n"
            f"Net {change:+,.1f} km² ({share:+.2f}%)\n"
            f"Removed {d.removed_km2:,.1f} km²\n"
            f"Added {d.added_km2:,.1f} km²\n"
            f"Islands {d.islands_before} → {d.islands_after}\n"
            f"Lakes {d.lakes_before} → {d.lakes_after}\n"
            f"Coast {d.coast_before_km:,.0f} → {d.coast_after_km:,.0f} km")

    # -- pan / selection ----------------------------------------------------
    def _pan_by(self, fx: float, fy: float) -> None:
        (x0, x1), (y0, y1) = self.ax.get_xlim(), self.ax.get_ylim()
        self._shift_view((x1 - x0) * fx, (y1 - y0) * fy)

    def _shift_view(self, dx: float, dy: float) -> None:
        (x0, x1), (y0, y1) = self.ax.get_xlim(), self.ax.get_ylim()
        self.ax.set_xlim(x0 + dx, x1 + dx)
        self.ax.set_ylim(y0 + dy, y1 + dy)
        self.canvas.draw_idle()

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

    def _on_press(self, event) -> None:
        if self.nav.mode or event.button != 1 or event.inaxes is not self.ax:
            return
        if event.xdata is None or event.ydata is None:
            return
        self._grab = (event.xdata, event.ydata, event.x, event.y)
        self._dragged = False

    def _on_motion(self, event) -> None:
        if self._grab is None or event.xdata is None or event.ydata is None:
            return
        gx, gy, px, py = self._grab
        if not self._dragged:
            if abs(event.x - px) < PAN_SLOP_PX and abs(event.y - py) < PAN_SLOP_PX:
                return
            self._dragged = True
        self._shift_view(gx - event.xdata, gy - event.ydata)

    def _on_release(self, event) -> None:
        if self._grab is None:
            return
        dragged, self._grab, self._dragged = self._dragged, None, False
        if dragged or event.inaxes is not self.ax or event.xdata is None:
            return
        if self.diff is None:
            self._select_at(event.xdata, event.ydata)

    def _select_at(self, x: float, y: float) -> None:
        """Select the province under a click on the overview."""
        point = Point(x, y)
        for stem, geom in self.layers.provinces.items():
            if geom.contains(point):
                stems = [p.stem for p in self.project.provinces]
                self.province_list.setCurrentRow(stems.index(stem))
                return

    # -- into the editor and back -------------------------------------------
    def clean_up(self) -> None:
        """Take the selected province into the island editor."""
        source = self._source()
        if source is None or self.project.status(source) == MISSING:
            return
        cleaned = self.project.cleaned_path(source)
        self.editor.pin_save_path(cleaned)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            opened = (self.editor.open_path(cleaned, baseline=source)
                      if cleaned.is_file() else self.editor.open_path(source))
        finally:
            QApplication.restoreOverrideCursor()
        if not opened:
            return
        self.lbl_editing.setText(f"Cleaning {source.stem}. "
                                 f"Saves go to {cleaned}.")
        self.stack.setCurrentWidget(self.editor_page)
        self.editor.canvas.setFocus()
        self._update_title()

    def _settle_edits(self) -> bool:
        """Deal with unsaved edits; False if they should stay where they are."""
        if not self.editor.dirty:
            return True
        answer = QMessageBox.question(
            self, "Unsaved edits",
            f"Save your edits to {self.editor.save_path.stem}?",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel)
        if answer == QMessageBox.StandardButton.Save:
            return self.editor.save_to(self.editor.save_path)
        if answer == QMessageBox.StandardButton.Discard:
            self.editor.undo_stack.clear()
            return True
        return False

    def _can_leave_editor(self) -> bool:
        """False while a bridge plan could still land on the document."""
        if self.editor.planning:
            self.editor.status.setText("Wait for the bridge plan to finish first.")
            return False
        return True

    def save_and_return(self) -> None:
        """Save the province, if the file lacks anything, and go back."""
        if not self._can_leave_editor():
            return
        path = self.editor.save_path
        if (self.editor.dirty or not path.is_file()) and not self.editor.save_to(path):
            return
        self._return_to_project()

    def discard_and_return(self) -> None:
        """Go back without the unsaved edits, once sure that is meant."""
        if not self._can_leave_editor():
            return
        if self.editor.dirty:
            answer = QMessageBox.question(
                self, "Discard edits",
                f"Discard your unsaved edits to {self.editor.save_path.stem}?",
                QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel)
            if answer != QMessageBox.StandardButton.Discard:
                return
            self.editor.undo_stack.clear()
        self._return_to_project()

    def _return_to_project(self) -> None:
        """Show the project page, and what the cleaning did."""
        self.stack.setCurrentWidget(self.project_page)
        if self._stopped_at(CLEAN_UP) is None:
            self._project_phase = CLEAN_UP
        self._fill_list()
        self._show_stls()
        self._sync_buttons()
        self._update_title()
        source = self._source()
        wants_diff = source is not None and self.project.status(source) == CLEANED
        if self.btn_diff.isChecked() != wants_diff:
            self.btn_diff.setChecked(wants_diff)
        else:
            self._refresh_view()
        self.canvas.setFocus()

    # -- into the terrain editor and back ------------------------------------
    def build(self) -> None:
        """Take the project into the terrain editor."""
        if self.terrain is None:
            self._open_terrain()
        elif self._changed_sources() and self.terrain.borders is None:
            self._read_provinces_again()       # no borders to ask about
        elif self.project.geotiff != self._terrain_geotiff:
            self._give_raster()                # chosen since the page opened
        if self._unread:
            self._close_terrain()              # it would build without them
            self._project_phase = CLEAN_UP
            self._sync_buttons()
            return
        self.stack.setCurrentWidget(self.terrain_page)
        self._sync_terrain_bar()
        self._update_title()
        self.terrain.canvas.setFocus()

    def _current_sources(self) -> dict:
        targets, surrounding = self.project.build_files()
        return hash_files([*targets, *surrounding])

    def _changed_sources(self) -> list:
        """What has changed since the terrain page read its shapes."""
        return changed_files(self._terrain_sources, self._current_sources())

    def _open_terrain(self, saved_borders: bool = True) -> None:
        """Build the terrain page from the project; a page, not a window."""
        vispy.use(app="pyside6")           # before the window builds its scene
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            terrain = self.terrain = TerrainEditorTester(self.project.work_crs)
            self._terrain_scale = self.scale_spin.value()
            terrain.pin_project(self.project.stl_dir, self.project.borders_dir,
                                self.project.background_file)
            terrain.map_title = self.project.folder.name
            terrain.printed.connect(self._on_printed)
            terrain.output_changed.connect(self._show_stls)
            terrain.state_changed.connect(self._phase_timer.start)
            terrain.tabs.currentChanged.connect(
                lambda *_: self._phase_timer.start())
            self.terrain_column.addWidget(terrain, 1)
            targets, surrounding = self.project.build_files()
            terrain.add_regions(targets, "target")
            terrain.add_regions(surrounding, "surrounding")
            self._unread = {
                path: path.stat().st_mtime_ns for path in [*targets, *surrounding]
                if path.stem not in terrain.region_paths}
            self._give_raster()
            self._terrain_sources = hash_files([*targets, *surrounding])
            terrain.status.setText(
                f"{len(targets)} province(s) and {len(surrounding)} surrounding "
                "region(s) read. Define the borders on the Borders tab.")
            if saved_borders:
                self._load_saved_borders()
        finally:
            QApplication.restoreOverrideCursor()

    def _give_raster(self) -> None:
        """Open the project's GeoTIFF on the terrain page, if there is one."""
        geotiff = self._terrain_geotiff = self.project.geotiff
        if geotiff is not None and geotiff.is_file():
            preview = self.raster
            self.terrain.open_raster(geotiff, None if preview is None else
                                     (self.project.work_crs, preview.values,
                                      preview.extent))

    def _borders_scale(self):
        """The print scale the terrain page's borders were made at, or None."""
        borders = self.terrain.borders if self.terrain is not None else None
        return getattr(getattr(borders, "settings", None), "scale", None)

    def _load_saved_borders(self) -> None:
        """Pick up the borders saved in the project, if there are any."""
        folder = self.project.borders_dir
        if not (folder / "borders.geojson").is_file():
            return
        try:
            definition = read_borders(folder, self.terrain.border_settings(),
                                      self.project.work_crs)
        except Exception as exc:
            log.exception("Saved borders not loaded")
            QMessageBox.warning(self, "Saved borders not loaded", str(exc))
            return
        if self.terrain.adopt_borders(definition):
            noted = read_sources(folder)
            if noted is not None:
                self._terrain_sources = noted

    def _save_borders(self) -> bool:
        """Keep the borders in the project; False if that failed.

        Written beside the old folder and swapped in, so a failure leaves the
        old borders whole and a province taken out leaves no file behind.
        """
        if self.terrain is None or self.terrain.borders is None:
            return True
        folder = self.project.borders_dir
        temporary = folder.with_name(f"{folder.name}.new")
        try:
            shutil.rmtree(temporary, ignore_errors=True)
            self.terrain.write_borders(temporary)
            write_sources(temporary, self._terrain_sources)
            write_shapes(temporary, self.terrain.borders)
            shutil.rmtree(folder, ignore_errors=True)
            temporary.replace(folder)
        except Exception as exc:
            log.exception("Save failed")
            QMessageBox.critical(self, "Save failed", str(exc))
            return False
        return True

    def _close_terrain(self) -> None:
        terrain, self.terrain = self.terrain, None
        if terrain is None:
            return
        self.terrain_column.removeWidget(terrain)
        terrain.close()
        terrain.solid_canvas.close()
        terrain.setParent(None)
        terrain.deleteLater()

    def _sync_terrain_bar(self) -> None:
        """Say what the terrain page is built from, and if that has moved on."""
        changed = self._terrain_changed = self._changed_sources()
        self._phase_timer.start()
        self.btn_reload.setEnabled(bool(changed))
        if changed:
            self.lbl_terrain.setText(
                f"Changed since these borders were made: {', '.join(changed)}. "
                "They still build from the old shapes until Reload Provinces.")
            return
        count = sum(self.project.status(s) == RAW for s in self.project.provinces)
        notes = ["The STLs go in the project folder."]
        if count:
            notes.insert(0, f"{count} province(s) are not cleaned yet, so they "
                            "are built from the source file.")
        if self.project.geotiff is None or not self.project.geotiff.is_file():
            notes.insert(0, "No GeoTIFF: choose one on the project page.")
        # Saved borders carry the scale they were made at, which wins over the
        # project's until they are defined again.
        made_at = self._borders_scale()
        if made_at is not None and made_at != self.scale_spin.value():
            notes.insert(0, f"These borders were made at 1:{grouped(int(made_at))} "
                            "and the project prints at "
                            f"1:{grouped(self.scale_spin.value())}: define them "
                            "again on the Borders tab.")
        self.lbl_terrain.setText(" ".join(notes))

    def reload_provinces(self) -> None:
        """Read the provinces afresh and define the borders again on them,
        with the work done by hand put back."""
        if self.terrain.busy:
            self.terrain.status.setText("Wait for this run to finish first.")
            return
        if self.terrain.borders is not None and QMessageBox.question(
                self, "Reload provinces",
                "The borders will be defined again from the new shapes. Your "
                "connectors, splits, bridges and groups are put back where "
                "they still fit. A connector you placed that no longer fits "
                "is kept in red, for you to fix or delete. Reload?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel) != QMessageBox.StandardButton.Yes:
            return
        # What is on the page is saved first, so whatever becomes of the new
        # borders, closing the project returns to these.
        if not self._save_borders():
            return
        self._read_provinces_again()
        self._sync_terrain_bar()
        self.terrain.canvas.setFocus()

    def _read_provinces_again(self) -> None:
        """A new terrain page on the provinces as they are now, taking over
        the borders on the old one, or those still waiting for a Define."""
        old = self.terrain.borders or self.terrain.carried
        self._close_terrain()
        self._open_terrain(saved_borders=False)
        if old is not None:
            self.terrain.redefine_from(old)

    def leave_terrain(self) -> None:
        """Return to the project page, with the borders saved."""
        if self.terrain.busy:
            self.terrain.status.setText("Wait for this run to finish first.")
            return
        if not self._save_borders():
            return
        self._show_stls()
        self.stack.setCurrentWidget(self.project_page)
        self._update_title()
        self.canvas.setFocus()

    # -- window -------------------------------------------------------------
    def _sync_buttons(self) -> None:
        """Every enabled state, derived from the window's state."""
        source = self._source()
        status = self.project.status(source) if source else None
        self.btn_clean.setEnabled(status in (RAW, CLEANED))
        self.crs_combo.setEnabled(self.project is not None)
        self.scale_spin.setEnabled(self.project is not None)
        self.btn_real.setEnabled(self.project is not None
                                 and self._map_bounds() is not None)
        if status != CLEANED and self.btn_diff.isChecked():
            self.btn_diff.setChecked(False)
        self.btn_diff.setEnabled(status == CLEANED)
        self._sync_phases()                  # Build STLs among them

    def _update_title(self, *_) -> None:
        if self.project is None:
            self.setWindowTitle("TerrainPrint")
            return
        if self.stack.currentWidget() is self.editor_page:
            name = f"{self.editor.source_path.stem}{' *' if self.editor.dirty else ''}"
        else:
            name = self.project.folder.name
            if self.stack.currentWidget() is self.terrain_page:
                name += " — Build"
        self.setWindowTitle(f"TerrainPrint — {name}")

    def closeEvent(self, event) -> None:
        """Keep the work on the pages, then let every worker finish.

        The editor is a child here, so it hears of the close only by being
        told, and destroying a running thread is a crash, not a cancellation.
        A GeoTIFF read stops at the end of its current strip.
        """
        if self.terrain is not None and self.terrain.busy:
            self.terrain.status.setText("Wait for this run to finish first.")
            event.ignore()
            return
        if self.stack.currentWidget() is self.editor_page and not self._settle_edits():
            event.ignore()
            return
        if not self._save_borders():
            event.ignore()
            return
        self.editor.close()
        self._close_terrain()
        for job in self._jobs:
            job.cancel.set()
        for job in list(self._jobs):
            job.thread_.quit()
            job.thread_.wait()
        self._jobs.clear()
        super().closeEvent(event)


def main() -> int:
    start_logging("terrainprint")
    app = QApplication(sys.argv)
    set_app_icon(app)
    window = TerrainPrint()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
