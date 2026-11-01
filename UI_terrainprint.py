"""
UI_terrainprint.py

The front of the pipeline: one window around the island editor, and the project
that gives it somewhere to work.

Workflow
--------
1. **Project Folder …** — choose a folder. Everything the map produces is saved
   there (see ``LIB_project_state``); an empty folder becomes a new project and
   a project folder opens where it was left.
2. **Provinces … / Surrounding … / GeoTIFF …** — name the inputs. Each replaces
   what it held. They stay where they are and are drawn together on the map.
3. **Clean Up** — take the selected province into the island editor. The editor
   is the real one, whole, on the second page of this window. It opens the
   cleaned file if there is one and saves back to it with no dialog, and its
   scores are still measured against the raw source.
4. **Back to Project** — return, saving or discarding unsaved edits, and the map
   shows what the cleaning did: land removed, land added, and the figures beside
   it. **Show Difference** brings that back for any cleaned province.
"""

import logging
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path

import geopandas as gpd
import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from matplotlib.patches import Patch
from shapely.geometry import Point

from PySide6.QtCore import QObject, QThread, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QFileDialog, QGroupBox, QHBoxLayout,
                               QLabel, QListWidget, QMainWindow, QMessageBox,
                               QProgressBar, QPushButton, QSizePolicy,
                               QStackedWidget, QVBoxLayout, QWidget)

from lib.LIB_island_merging import _polygons
from lib.LIB_project_config import get as cfg, load_files, settings_files
from lib.LIB_project_config import update_local
from lib.LIB_project_state import (CLEANED, MISSING, RAW, ProjectError,
                                   open_project)
from lib.LIB_province_diff import diff_files, read_province
from lib.LIB_raster_preview import PreviewCancelled, raster_preview
from UI_island_editor import (DEFAULT_LOAD_DIR, EDGE_COLOUR, EPSG_METRIC,
                              GEOJSON_FILTER, ISLAND_COLOUR, PAN_SLOP_PX,
                              PAN_STEP, PAN_STEP_COARSE, PAN_STEP_FINE,
                              REMOVE_COLOUR, SELECT_COLOUR, STATUS_POINT_BUMP,
                              IslandEditor, MapToolbar, _dir_or_cwd)

log = logging.getLogger(__name__)

_ROOT = Path(__file__).resolve().parent

GEOTIFF_FILTER = "GeoTIFF (*.tif *.tiff);;All files (*)"

SURROUND_COLOUR = "#D5D8DC"   # regions drawn for context, never printed
ADDED_COLOUR = "#27AE60"      # land the cleaning added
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
NOTHING_LOADED = "Choose a project folder to begin."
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
                layers.problems.append(f"{Path(path).name}: {exc}")
    return layers


def load_diff(original, cleaned, crs, cancelled=lambda: False):
    """:func:`diff_files` in the shape every job here takes."""
    return diff_files(original, cleaned, crs)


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
            log.warning("%s job failed: %s", self.kind, exc)
            self.failed.emit(self, str(exc))
        else:
            self.done.emit(self, result)


class TerrainPrint(QMainWindow):

    def __init__(self):
        super().__init__()
        self.resize(1280, 800)

        # -- state ----------------------------------------------------------
        self.project = None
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

        self.btn_folder = self._button("Project Folder …", self.choose_folder)
        self.btn_folder.setToolTip(
            "Choose where this map's work is kept. An empty folder becomes a "
            "new project, and a project folder opens where it was left.\n\n"
            "Cleaned provinces are saved in it. The input files are not moved.")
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

        self.grp_project = self._group("Project", self.btn_folder, self.lbl_folder)
        self.grp_inputs = self._group(
            "Inputs", self.btn_provinces, self.lbl_provinces, self.btn_surrounding,
            self.lbl_surrounding, self.btn_geotiff, self.lbl_geotiff)
        row = QHBoxLayout()
        row.addWidget(self.grp_project)
        row.addWidget(self.grp_inputs)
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
        for widget in (self.province_list, self.btn_clean, self.btn_diff):
            column.addWidget(widget)
        self.grp_difference = QGroupBox("Difference")
        column = QVBoxLayout(self.grp_difference)
        column.setContentsMargins(8, 2, 8, 4)
        column.addWidget(self.readout)

        self.side = QWidget()
        column = QVBoxLayout(self.side)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        column.addWidget(self.grp_provinces, 1)
        column.addWidget(self.grp_difference)
        self.side.setFixedWidth(
            self.fontMetrics().horizontalAdvance(PANEL_WIDEST) + 40)

        middle = QHBoxLayout()
        middle.setSpacing(6)
        middle.addWidget(self.canvas, 1)
        middle.addWidget(self.side)
        root.addLayout(middle, 1)

        self.status = QLabel(NOTHING_LOADED)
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
        self.btn_back = QPushButton("Back to Project")
        self.btn_back.clicked.connect(self.back_to_project)
        self.btn_back.setToolTip(
            "Return to the project and see what changed. Unsaved edits are "
            "asked about first.")
        self.lbl_editing = QLabel()
        bar = QHBoxLayout()
        bar.setContentsMargins(8, 6, 8, 0)
        bar.addWidget(self.btn_back)
        bar.addWidget(self.lbl_editing, 1)
        editor_page = QWidget()
        column = QVBoxLayout(editor_page)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addLayout(bar)
        column.addWidget(self.editor, 1)

        self.stack = QStackedWidget()
        self.stack.addWidget(page)
        self.stack.addWidget(editor_page)
        self.setCentralWidget(self.stack)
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

    def _path_label(self, widest: str) -> QLabel:
        """A label for a chosen file, one width whatever it comes to hold."""
        label = QLabel()
        label.setFixedWidth(self.fontMetrics().horizontalAdvance(widest))
        return label

    def _wire_shortcuts(self) -> None:
        """Every button's key, in one table so a clash shows at a glance."""
        for widget, sequence in ((self.btn_folder, "Ctrl+O"),
                                 (self.btn_provinces, "Ctrl+P"),
                                 (self.btn_surrounding, "Ctrl+Shift+P"),
                                 (self.btn_geotiff, "Ctrl+G"),
                                 (self.btn_clean, "C"),
                                 (self.btn_diff, "D"),
                                 # On the editor's page, whose keys are its own:
                                 # this one has to clear all of those.
                                 (self.btn_back, "Ctrl+B")):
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

    # -- project and inputs -------------------------------------------------
    def choose_folder(self) -> None:
        start = str(self.project.folder.parent) if self.project else str(Path.cwd())
        folder = QFileDialog.getExistingDirectory(self, "Project folder", start)
        if folder:
            self.open_folder(folder)

    def open_folder(self, folder) -> bool:
        """Open the project in ``folder``, making it one if need be."""
        try:
            project = open_project(folder)
        except ProjectError as exc:
            QMessageBox.critical(self, "Project failed", str(exc))
            return False
        for job in self._jobs:             # work for the last project stops counting
            job.cancel.set()
        self._latest.clear()
        self.project = project
        self._diffs.clear()
        self.diff = self.diff_stem = None
        self.raster = None
        self.layers = MapLayers()
        self._framed = None
        update_local("project.last", str(project.folder))
        self._fill_list()
        self._read_map()
        self._read_raster()
        self._show_inputs()
        self._sync_buttons()
        self._update_title()
        self.status.setText(f"Opened the project in {project.folder.name}."
                            if project.provinces else
                            "Project ready. Choose the province files next.")
        return True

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

    def _fill_list(self) -> None:
        """Rewrite the province list, keeping the selection where it can."""
        current = self._source()
        self.province_list.blockSignals(True)
        self.province_list.clear()
        row = 0 if self.project.provinces else -1
        for index, source in enumerate(self.project.provinces):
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

    def _on_job_failed(self, job, message: str) -> None:
        if not self._finish(job):
            return
        if job.kind == "diff":
            self.btn_diff.setChecked(False)
        QMessageBox.critical(self, f"{job.kind.capitalize()} failed", message)
        self.status.setText(f"That failed: {message}")

    def _read_map(self) -> None:
        self._start("map", load_map, list(self.project.provinces),
                    list(self.project.surrounding), EPSG_METRIC)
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
        self._start("raster", raster_preview, geotiff, EPSG_METRIC,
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
        left, right, bottom, top = self.raster.extent
        if not any(g.bounds[0] < right and g.bounds[2] > left
                   and g.bounds[1] < top and g.bounds[3] > bottom
                   for g in self.layers.provinces.values()):
            QMessageBox.warning(
                self, "GeoTIFF is elsewhere",
                f"{self.project.geotiff.name} does not overlap any province. "
                "Its coordinate system may be labelled wrongly.")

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
        self._start("diff", load_diff, source, cleaned, EPSG_METRIC)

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

    def back_to_project(self) -> None:
        """Return to the project page and show what the cleaning did."""
        if self.editor.planning:
            self.editor.status.setText("Wait for the bridge plan to finish first.")
            return
        if not self._settle_edits():
            return
        self.stack.setCurrentWidget(self.project_page)
        self._fill_list()
        self._sync_buttons()
        self._update_title()
        source = self._source()
        wants_diff = source is not None and self.project.status(source) == CLEANED
        if self.btn_diff.isChecked() != wants_diff:
            self.btn_diff.setChecked(wants_diff)
        else:
            self._refresh_view()
        self.canvas.setFocus()

    # -- window -------------------------------------------------------------
    def _sync_buttons(self) -> None:
        """Every enabled state, derived from the window's state."""
        self.grp_inputs.setEnabled(self.project is not None)
        source = self._source()
        status = self.project.status(source) if source else None
        self.btn_clean.setEnabled(status in (RAW, CLEANED))
        if status != CLEANED and self.btn_diff.isChecked():
            self.btn_diff.setChecked(False)
        self.btn_diff.setEnabled(status == CLEANED)

    def _update_title(self, *_) -> None:
        if self.stack.currentWidget() is self.editor_page:
            name = f"{self.editor.source_path.stem}{' *' if self.editor.dirty else ''}"
        else:
            name = self.project.folder.name if self.project else "(no project)"
        self.setWindowTitle(f"TerrainPrint — {name}")

    def closeEvent(self, event) -> None:
        """Ask about unsaved edits, then let every worker finish.

        The editor is a child here, so it hears of the close only by being
        told, and destroying a running thread is a crash, not a cancellation.
        A GeoTIFF read stops at the end of its current strip.
        """
        if self.stack.currentWidget() is self.editor_page and not self._settle_edits():
            event.ignore()
            return
        self.editor.close()
        for job in self._jobs:
            job.cancel.set()
        for job in list(self._jobs):
            job.thread_.quit()
            job.thread_.wait()
        self._jobs.clear()
        super().closeEvent(event)


def main() -> int:
    app = QApplication(sys.argv)
    window = TerrainPrint()
    window.show()
    last = cfg("project.last", config=load_files(*settings_files()))
    if last and Path(last).is_dir():
        window.open_folder(last)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
