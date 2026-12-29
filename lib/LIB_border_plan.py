#!/usr/bin/env python3
"""
LIB_border_plan.py

The Borders stage as data: what is asked for (``BorderSettings``), what
Define makes of it (``BorderDefinition``), and the folder it is saved to and
loaded from.

``define_borders`` simplifies every region in one topology, carves the
corridor between them (``LIB_border_regions``), adds the enclaves the
carving cut off to it, fills its pinholes and the narrow water a broken coast
leaves in it, and places the dovetail
connectors (``LIB_border_connectors``), held to the rules of
``LIB_connector_rules``.  A ``BorderDefinition`` then answers the questions
the editor asks of it while it is worked on -- each connector's fault, the
pieces the splits cut the bar into, which of them are too big for the bed,
which are fused into a print group (``PrintGroup``) -- and keeps the answers
until what they depend on changes.  Bridges (``Bridge``), drawn by hand across
water, join the corridor there: an island is held to the bar by one.

``write_borders`` / ``read_borders`` are Save Borders and Load Borders: the
corridor, each trimmed province, the connectors as they were left, the
splits, the bridges, the print groups, and the settings they were shaped by.

Pure geometry and files, no Qt: split out of ``UI_terrain_editor.py``.
"""

import json
import re
from dataclasses import asdict, dataclass, field, replace
from dataclasses import fields as dataclasses_fields
from pathlib import Path

import geopandas as gpd
from shapely import STRtree
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import polygonize
from shapely.ops import unary_union

from lib.LIB_border_connectors import (CONNECTORS_NAME, ConnectorParams,
                                       _polys, _repair, _safe_union,
                                       generate_lobes, lobe_pose)
from lib.LIB_border_regions import build_border_regions, shared_borderlines
from lib.LIB_border_simplification import (topo_simplify_two_tolerances,
                                            weld_edges)
from lib.LIB_border_split import bed_turn
from lib.LIB_connector_rules import (_crowds, _near, _own_fault,
                                     fitted_lobes)
from lib.LIB_project_config import build_params
from lib.LIB_project_config import shipped as _shipped
from lib.LIB_shared_border import _count_short, _count_spikes

#: The working CRS regions are held in unless a project names its own
#: (``crs.working``, EPSG:3347).
EPSG_WORKING = _shipped("crs.working")

#: The Borders settings, written beside a saved Borders folder so loading it
#: rebuilds the connectors in the shape they were saved in.
BORDER_SETTINGS_NAME = "borders_settings.json"


#: Where splits are saved beside a Borders folder.
SPLITS_NAME = "splits.geojson"
#: Where the pieces taken out of the bar are saved, as a point in each.
REMOVED_NAME = "removed_pieces.geojson"
#: Where Define put its connectors is saved, before any was changed by hand.
DEFAULTS_NAME = "connector_defaults.geojson"
#: Where the print groups are saved beside a Borders folder.
GROUPS_NAME = "print_groups.json"
#: Where the bridges are saved beside a Borders folder: each the line drawn,
#: with its width.
BRIDGES_NAME = "bridges.geojson"


@dataclass(frozen=True)
class Bridge:
    """
    A strip of bar drawn by hand across water, from one printed province to
    another (or to the corridor): what holds an island to the rest.

    The line is as drawn, ends on land; the strip is the line widened to
    ``width_mm`` and cut back to the coasts (:func:`bridge_shape`), so it
    never takes land from a province.  It joins the corridor as any other
    stretch of bar: it can be split, and in a print group it is fused in.
    Outside one it is bare -- a connector's pocket at an end that narrow
    runs past the coast -- and not built.
    """
    line: LineString
    width_mm: float


def bridge_shape(definition, line, width_mm: float):
    """
    The strip of bar ``line`` lays down across the water, and why not when
    it cannot: ``(polygon, "")`` or ``(None, reason)``.

    The line is widened to ``width_mm`` (flat at the ends, round at the
    bends) and everything on land taken away -- every region, printed or
    not, and the corridor, which is bar already -- so it ends exactly at the coasts.  What is left must be one
    stretch of water joining two printed provinces, or a printed province
    and the corridor; scraps that touch fewer (where the stroke clips a bay
    beside the crossing, or runs on past the far coast) are let go.  Refused where it joins nothing, where
    it crosses land on the way -- two stretches of water, draw one bridge
    for each -- and where it lands only on regions not printed.
    """
    d = definition
    mpm = d.settings.mpm
    if width_mm <= 0:
        return None, "A bridge needs a width."
    if line is None or line.length < width_mm * mpm:
        return None, "Draw the bridge from one coast to another."
    strip = line.buffer(width_mm * mpm / 2, cap_style="flat",
                        join_style="round")
    land = [geom for geom in d.simplified.values() if geom is not None]
    land += [geom for geom in d.targets.values() if geom is not None]
    if d.border is not None:
        land.append(d.border)        # already bar: a folder read back has
                                     # no outline under the corridor
    water = _repair(strip.difference(_safe_union(land))) if land else strip
    if water is None or water.is_empty:
        return None, "The bridge lies all on land: draw it across the water."
    touch = 0.01 * mpm
    anchors = [(name, geom) for name, geom in d.targets.items()
               if geom is not None]
    if d.border is not None:
        anchors.append(("the corridor", d.border))
    spans = [part for part in _polys(water)
             if len({name for name, geom in anchors
                     if part.distance(geom) <= touch}) >= 2]
    if not spans:
        return None, ("A bridge must reach from one printed province to "
                      "another across the water: start and end it on land.")
    if len(spans) > 1:
        return None, ("It crosses land on the way: draw a bridge for each "
                      "stretch of water.")
    return spans[0], ""


@dataclass(frozen=True)
class PrintGroup:
    """
    Provinces printed together as one multi-colour model.

    Each member is a part of its own, on its own filament, where it lies on
    the map; every piece of the bar that runs only along members (and
    regions not printed) is fused in with them as one more part, with no
    connectors -- the parts touch, so they print as one. A piece that runs
    along a member and a province outside the group stays a loose piece
    with dovetails, as every piece is without groups.
    """
    name: str
    members: tuple                 #: target names, in filament order


def check_groups(groups, targets) -> list:
    """``groups`` as :class:`PrintGroup`\\ s, or ValueError saying what is
    wrong: each needs a name no other has (as a file name), two members or
    more, every one a province printed, and none in two groups."""
    out, names, taken = [], set(), {}
    for group in groups:
        group = PrintGroup(str(group.name).strip(), tuple(group.members))
        if not group.name:
            raise ValueError("A print group needs a name.")
        key = _safe_name(group.name).lower()
        if key in names:
            raise ValueError(f"There is already a print group called "
                             f"{group.name}.")
        if len(set(group.members)) < 2:
            raise ValueError(f"{group.name}: a print group needs two "
                             "provinces or more.")
        unknown = [m for m in group.members if m not in targets]
        if unknown:
            raise ValueError(f"{group.name}: not a province printed -- "
                             f"{', '.join(unknown)}.")
        for member in group.members:
            if member in taken:
                raise ValueError(f"{member} is already in {taken[member]}.")
            taken[member] = group.name
        names.add(key)
        out.append(PrintGroup(group.name, tuple(dict.fromkeys(group.members))))
    return out


def _vertex_count(geom) -> int:
    """Ring vertices in a (Multi)Polygon -- the number simplification moves."""
    return sum(len(poly.exterior.coords)
               + sum(len(ring.coords) for ring in poly.interiors)
               for poly in _polys(geom))


def _safe_name(name: str) -> str:
    return re.sub(r"[^\w.-]+", "_", name).strip("_") or "region"


def load_region(path, crs=EPSG_WORKING):
    """
    One region file as ``(geometry in crs, the CRS it arrived in)``.

    Dissolved to one geometry and repaired on the way in (FR-1.6): province
    exports carry rings GEOS calls invalid, and an invalid input is a
    TopologyException three stages later instead of a message now.
    """
    frame = gpd.read_file(str(path))
    if frame.empty:
        raise ValueError(f"{Path(path).name} has no features.")
    if frame.crs is None:                       # bare GeoJSON is WGS 84 by spec
        frame = frame.set_crs(_shipped("crs.source"))
    source_crs = frame.crs
    geom = _repair(_safe_union(list(frame.to_crs(crs).geometry.values)))
    if geom is None:
        raise ValueError(f"{Path(path).name} has no polygon to work with.")
    return geom, source_crs


@dataclass
class BorderSettings:
    """What the Borders stage is asked for.  Lengths are **print-mm**."""
    coast_tol_mm: float = _shipped("borders.coast_tol_mm")
    internal_tol_mm: float = _shipped("borders.internal_tol_mm")
    min_segment_mm: float = _shipped("seam.min_segment_mm")
    min_angle_deg: float = _shipped("seam.min_angle_deg")
    width_mm: float = _shipped("borders.width_mm")
    #: Below this printed area (mm²) a piece the corridor cuts off from the
    #: rest of its province is added to the border bar (see
    #: :func:`_absorb_enclaves`); 0 keeps every piece.
    enclave_mm2: float = _shipped("borders.enclave_mm2")
    #: Gaps between a printed province and a surrounding region up to this
    #: share of ``width_mm`` are bridged by the corridor (see
    #: ``LIB_border_regions.bridge_gaps``); 0 bridges none.
    bridge_gap_ratio: float = _shipped("borders.bridge_gap_ratio")
    #: Water in the bar or along its edge narrower than this is filled (see
    #: :func:`_fill_gaps`); 0 fills none.
    gap_fill_mm: float = _shipped("borders.gap_fill_mm")
    connectors: bool = _shipped("borders.connectors")
    lobe_spacing_mm: float = _shipped("borders.lobe_spacing_mm")
    #: The connector's shape.  Height is the lobe layer, and so the depth of
    #: the pocket it drops into; depth is how far it reaches into the
    #: province; width is the neck at the corridor, and the mouth at the far
    #: end is ``ratio`` times that -- above 1, the wide end is captured.
    lobe_height_mm: float = _shipped("print.dovetail_mm")
    lobe_depth_mm: float = _shipped("borders.lobe_depth_mm")
    lobe_width_mm: float = _shipped("borders.lobe_width_mm")
    lobe_ratio: float = _shipped("borders.lobe_ratio")
    #: The fit in the pocket: how much wider than the connector it is cut on
    #: every side, and how much deeper than the connector layer is tall.
    clearance_mm: float = _shipped("borders.clearance_mm")
    height_clearance_mm: float = _shipped("borders.height_clearance_mm")
    scale: float = _shipped("print.scale")
    #: The printer, which the borders are drawn for but do not choose: the
    #: bar's height, the shortest run and sharpest corner it prints (the
    #: seam report's yardsticks, and a connector's thinnest neck), and the
    #: bed a piece must fit.  See :data:`PRINTER_FIELDS`.
    thickness_mm: float = _shipped("print.border_thickness_mm")
    nozzle_mm: float = _shipped("seam.nozzle_mm")
    spike_angle_deg: float = _shipped("seam.spike_angle_deg")
    bed_mm: float = _shipped("print.bed_mm")
    bed_margin_mm: float = _shipped("print.bed_margin_mm")

    @property
    def mpm(self) -> float:
        """Metres per print-mm."""
        return self.scale / 1000.0

    def connector_params(self) -> ConnectorParams:
        return ConnectorParams(
            scale=self.scale, thickness_mm=self.thickness_mm,
            spacing_mm=self.lobe_spacing_mm, dovetail_mm=self.lobe_height_mm,
            reach_mm=self.lobe_depth_mm, neck_mm=self.lobe_width_mm,
            mouth_mm=self.lobe_width_mm * self.lobe_ratio,
            clearance_mm=self.clearance_mm,
            height_clearance_mm=self.height_clearance_mm)


#: The config key behind each field of :class:`BorderSettings`.
_BORDER_SETTINGS_KEYS = {
    "coast_tol_mm": "borders.coast_tol_mm",
    "internal_tol_mm": "borders.internal_tol_mm",
    "min_segment_mm": "seam.min_segment_mm",
    "min_angle_deg": "seam.min_angle_deg",
    "width_mm": "borders.width_mm",
    "enclave_mm2": "borders.enclave_mm2",
    "bridge_gap_ratio": "borders.bridge_gap_ratio",
    "gap_fill_mm": "borders.gap_fill_mm",
    "connectors": "borders.connectors",
    "lobe_spacing_mm": "borders.lobe_spacing_mm",
    "lobe_height_mm": "print.dovetail_mm",
    "lobe_depth_mm": "borders.lobe_depth_mm",
    "lobe_width_mm": "borders.lobe_width_mm",
    "lobe_ratio": "borders.lobe_ratio",
    "clearance_mm": "borders.clearance_mm",
    "height_clearance_mm": "borders.height_clearance_mm",
    "scale": "print.scale",
    "thickness_mm": "print.border_thickness_mm",
    "nozzle_mm": "seam.nozzle_mm",
    "spike_angle_deg": "seam.spike_angle_deg",
    "bed_mm": "print.bed_mm",
    "bed_margin_mm": "print.bed_margin_mm",
}

#: The fields of :class:`BorderSettings` that describe the printer rather
#: than the borders.  A saved folder records them but never restores them:
#: borders read back are printed on the printer this desk has now.
PRINTER_FIELDS = ("thickness_mm", "nozzle_mm", "spike_angle_deg", "bed_mm",
                  "bed_margin_mm")


#: The fields of :class:`BorderSettings` that shape a connector -- and its
#: fit, since the clearance is also the gap kept between neighbouring pockets
#: -- which the window changes on a defined map without defining it again.
SHAPE_FIELDS = ("lobe_height_mm", "lobe_depth_mm", "lobe_width_mm",
                "lobe_ratio", "clearance_mm", "height_clearance_mm")


def load_border_settings(*config_files, **overrides):
    """
    A :class:`BorderSettings` filled from config files, later files winning,
    as the libraries' ``load_*_params`` do.  ``BorderSettings()`` itself is
    the shipped settings and reads no file.
    """
    return build_params(BorderSettings, _BORDER_SETTINGS_KEYS, *config_files,
                        **overrides)


@dataclass
class BorderDefinition:
    """Result of :func:`define_borders`.  Geometry is in ``crs``."""
    settings: BorderSettings
    crs: str = EPSG_WORKING                         #: metres, the map's own
    simplified: dict = field(default_factory=dict)  #: every region, simplified
    targets: dict = field(default_factory=dict)     #: trimmed targets
    border: object = None                           #: the corridor
    lobes: list = field(default_factory=list)       #: one owner each
    coastal_segs: list = field(default_factory=list)
    internal_segs: list = field(default_factory=list)
    vertices_before: int = 0
    vertices_after: int = 0
    #: Shared arcs measured against the printer, not against the filters --
    #: the same rule LIB_shared_border reports by.
    short_segments: int = 0
    #: The nozzle those runs were counted against; the printer may change after.
    nozzle_mm: float = _shipped("seam.nozzle_mm")
    spikes: int = 0
    #: Area two simplified targets both claimed, before it was handed back.
    #: A shared arc is one line for both sides, but straightened at the
    #: internal tolerance it can cut across a *different* arc -- an island's
    #: coast beside the seam (3.4 mm² of NWT/Nunavut at 0.5 mm).
    overlap_mm2: float = 0.0
    lobes_dropped: int = 0         #: generated lobes there was no room for
    #: Why: fault code (see ``FAULTS``) -> how many.
    drop_reasons: dict = field(default_factory=dict)
    lobes_edited: bool = False     #: moved, added or deleted by hand since
    #: How Define's own connectors stand -- where they meet the corridor edge,
    #: their turn and their size, ``(x, y, angle_deg, scale)`` as
    #: ``lobe_pose`` has it: how :meth:`by_hand` tells them from the user's.
    placed: list = field(default_factory=list)
    #: The same, for every one Define placed, whatever became of it: what
    #: ``LIB_connector_overrides`` reads the user's changes against.  None
    #: for a folder saved before these were recorded.
    proposed: list = None
    #: The folder it was read back from (:func:`read_borders`), or "" when
    #: Define made it.
    loaded_from: str = ""
    #: Where the bar is cut into printable pieces: straight lines across the
    #: corridor (:func:`split_at`), planned by hand or by
    #: ``LIB_auto_split``.  Define makes none.
    splits: list = field(default_factory=list)
    #: Pieces of the bar the user has taken out, each as a point inside it:
    #: a point rather than the piece, so a removal survives the splits
    #: changing -- the piece the point falls in is the one left out.
    removed: list = field(default_factory=list)
    #: Provinces printed together, each group one multi-colour model
    #: (:class:`PrintGroup`): the bar pieces only they lie along are fused
    #: in with them rather than printed loose.
    groups: list = field(default_factory=list)
    #: Strips of bar drawn across water (:class:`Bridge`): part of the bar
    #: wherever it is asked for (:meth:`corridor`).
    bridges: list = field(default_factory=list)
    #: corridor(), with what it was worked out for.
    _bar: tuple = field(default=None, repr=False, compare=False, init=False)
    _pieces: list = field(default=None, repr=False, compare=False,
                          init=False)
    #: piece_provinces() and straddle_flags(), with what they were worked
    #: out for.
    _along: tuple = field(default=None, repr=False, compare=False,
                          init=False)
    _straddle: tuple = field(default=None, repr=False, compare=False,
                             init=False)
    _pieces_key: tuple = field(default=None, repr=False, compare=False,
                               init=False)
    #: piece_lobes() and too_big(), with what they were worked out for:
    #: asked several times a click, and on all of Canada each is a fifth of
    #: a second.
    _held: tuple = field(default=None, repr=False, compare=False, init=False)
    _big: tuple = field(default=None, repr=False, compare=False, init=False)
    #: Pieces the corridor cut off from their province, added to the bar
    #: (see :func:`_absorb_enclaves`), and their printed area.
    enclaves: int = 0
    enclaves_mm2: float = 0.0
    #: Printed area of narrow water filled in the bar (:func:`_fill_gaps`).
    filled_mm2: float = 0.0
    #: The targets merged into one, and which target geometries it was merged
    #: from (see :meth:`land`).
    _land: object = field(default=None, repr=False, compare=False,
                          init=False)
    _land_key: tuple = field(default=(), repr=False, compare=False,
                             init=False)
    #: Per connector, what it breaks on its own and its reach out of the
    #: corridor, keyed by the connector itself (see :meth:`faults`).
    _fault_cache: dict = field(default_factory=dict, repr=False,
                               compare=False, init=False)
    _fault_key: tuple = field(default=(), repr=False, compare=False,
                              init=False)
    _fault_answer: tuple = field(default=None, repr=False, compare=False,
                                 init=False)
    _line: object = field(default=None, repr=False, compare=False,
                          init=False)
    _line_key: tuple = field(default=None, repr=False, compare=False,
                             init=False)

    def land(self):
        """Every target as one geometry, for the connector rules.

        Merged once and kept: on all of Canada the merge is 78 ms, and the
        rules ask for it on every placement -- every mouse move of a drag.
        Keyed on the target geometries themselves, so a definition whose
        targets are replaced merges again rather than serving the old land.
        """
        key = tuple(id(geom) for geom in self.targets.values())
        if self._land is None or self._land_key != key:
            self._land = _safe_union(list(self.targets.values()))
            self._land_key = key
        return self._land

    def faults(self) -> list:
        """Each connector's fault code (a key of ``FAULTS``), or "" for one
        that may stand -- in the order of :attr:`lobes`.

        Every rule, held against every *other* connector, so two that crowd
        each other are both at fault.  Kept, because the window asks after
        every edit and on all of Canada measuring 240 connectors afresh is a
        second: what each breaks on its own is measured once per connector,
        the neighbours come from a spatial index, and the whole answer stands
        until the connectors change.
        """
        if self.corridor() is None:
            return ["" for _ in self.lobes]
        self._check_fault_key()
        ids = (tuple(map(id, self.lobes)), tuple(map(id, self.splits)))
        if self._fault_answer is not None and self._fault_answer[0] == ids:
            return list(self._fault_answer[1])
        p = self.settings.connector_params()
        land = self.land()
        own = []
        for lobe in self.lobes:
            hit = self._fault_cache.get(id(lobe))
            if hit is None or hit[0] is not lobe:
                hit = (lobe, _own_fault(lobe, self, p, land), None)
                self._fault_cache[id(lobe)] = hit
            own.append(hit[1])
        live = set(ids[0])
        for gone in [k for k in self._fault_cache if k not in live]:
            del self._fault_cache[gone]

        codes = list(own)
        gap = p.clearance_mm * p.mpm
        if len(self.lobes) > 1:
            tree = STRtree(self.lobes)
            near = [lobe.buffer(gap, quad_segs=1) for lobe in self.lobes]
            left, right = tree.query(near)
            for i, j in zip(left.tolist(), right.tolist()):
                if j <= i:
                    continue
                a, b = self.lobes[i], self.lobes[j]
                if _crowds(a, self._reach(a), b, self._reach(b), gap):
                    codes[i] = codes[i] or "crowded"
                    codes[j] = codes[j] or "crowded"
        for cut in self.splits:
            for i, lobe in enumerate(self.lobes):
                if not codes[i] and _near(lobe, cut, gap) \
                        and lobe.distance(cut) < gap:
                    codes[i] = "on_split"
        self._fault_answer = (ids, codes)
        return list(codes)

    def by_hand(self) -> list:
        """For each connector, whether the user placed, turned or resized
        it.  One of Define's own still stands square and full size where
        Define put it (:attr:`placed`), whatever has been done around it."""
        if self.border is None or not self.placed:
            return [True for _ in self.lobes]
        p = self.settings.connector_params()
        near = 1e-3 * p.mpm
        spots = STRtree([Point(pose[:2]) for pose in self.placed])
        out = []
        for lobe in self.lobes:
            x, y, angle, scale = lobe_pose(lobe, self.border, p)
            own = any(abs(angle - self.placed[i][2]) < 0.05
                      and abs(scale - self.placed[i][3]) < 1e-3
                      for i in spots.query(Point(x, y), "dwithin", near))
            out.append(not own)
        return out

    def placed_now(self) -> list:
        """Where Define's own connectors stand, those by hand left out."""
        p = self.settings.connector_params()
        return [lobe_pose(lobe, self.border, p)[:2]
                for lobe, hand in zip(self.lobes, self.by_hand()) if not hand]

    def _check_fault_key(self) -> None:
        """Forget every measurement made under other settings, another
        corridor or other provinces."""
        key = (self.settings, id(self.corridor()),
               tuple(id(g) for g in self.targets.values()))
        if self._fault_key != key:
            self._fault_cache.clear()
            self._fault_answer = None
            self._fault_key = key

    def _passed(self, lobes) -> None:
        """Note ``lobes`` as breaking no rule of their own: Define has just
        held each to every rule, so measuring them again would be waste."""
        self._check_fault_key()
        for lobe in lobes:
            self._fault_cache[id(lobe)] = (lobe, "", None)

    def bridge_shapes(self) -> list:
        """Each bridge's strip of bar (:func:`bridge_shape`), or None for
        one that no longer joins anything -- the provinces were defined
        again under it."""
        return list(self._corridor_state()[1])

    def corridor(self):
        """The whole bar: the corridor Define carved and every bridge
        drawn across the water, as one geometry, or None.  Kept until the
        corridor, the bridges or the provinces change."""
        return self._corridor_state()[0]

    def share_corridor(self, other) -> None:
        """Take the bar ``other`` has worked out, for a copy of it that
        differs only in its splits: each bridge takes a second or so.  Used
        only while it is still this one's bar."""
        self._bar = other._bar

    def _corridor_state(self) -> tuple:
        key = (id(self.border), tuple(self.bridges), self.settings.mpm,
               tuple(id(g) for g in self.targets.values()))
        if self._bar is None or self._bar[0] != key:
            shapes = [bridge_shape(self, b.line, b.width_mm)[0]
                      for b in self.bridges]
            drawn = [shape for shape in shapes if shape is not None]
            if not drawn:
                whole = self.border
            else:
                whole = _repair(_safe_union(
                    ([self.border] if self.border is not None else [])
                    + drawn))
            self._bar = (key, whole, shapes)
        return self._bar[1], self._bar[2]

    def pieces(self) -> list:
        """The bar -- corridor and bridges -- cut at every split: one
        polygon per printed piece.  Kept until the bar or the splits
        change."""
        bar = self.corridor()
        if bar is None:
            return []
        key = (id(bar), tuple(map(id, self.splits)))
        if self._pieces_key != key:
            # Each part by every cut across it at once: a ring of bar (round a
            # province with corridor on every side) does not come apart at
            # one cut, and split one at a time each would be thrown away.
            # The part's outline and its cuts are noded together and every
            # face inside the part is a piece -- holes and all.
            geoms = []
            for geom in _polys(bar):
                cuts = [cut for cut in self.splits if geom.intersects(cut)]
                if not cuts:
                    geoms.append(geom)
                    continue
                faces = polygonize(unary_union([geom.boundary, *cuts]))
                geoms += [face for face in faces
                          if geom.contains(face.representative_point())]
            self._pieces, self._pieces_key = geoms, key
        return list(self._pieces)

    def piece_lobes(self) -> list:
        """For each piece, the connectors it carries: each goes with the
        piece holding most of its root."""
        pieces = self.pieces()
        key = (self._pieces_key, tuple(map(id, self.lobes)))
        if self._held is not None and self._held[0] == key:
            return [list(lobes) for lobes in self._held[1]]
        out = [[] for _ in pieces]
        for lobe in self.lobes:
            best, share = None, 0.0
            for i, piece in enumerate(pieces):
                if _near(lobe, piece, 0.0):
                    area = lobe.intersection(piece).area
                    if area > share:
                        best, share = i, area
            if best is not None:
                out[best].append(lobe)
        self._held = (key, out)
        return [list(lobes) for lobes in out]

    def removed_flags(self) -> list:
        """For each piece, whether the user has taken it out of the bar."""
        pieces = self.pieces()
        flags = [False for _ in pieces]
        for point in self.removed:
            # One piece a point: a split added later can run right through
            # it, and it would then lie on the edge of both halves.
            for i, piece in enumerate(pieces):
                if piece.covers(point):
                    flags[i] = True
                    break
        return flags

    def piece_provinces(self) -> list:
        """For each piece, the printed provinces it runs along, as a
        frozenset of names.

        A province counts where its outline runs within half a millimetre
        of the piece, except within a corridor's width of a split across
        it: a split at a tripoint leaves the piece's end kissing the third
        province, and a kiss holds nothing. Kept until the pieces or the
        provinces change.
        """
        pieces = self.pieces()
        key = (self._pieces_key, tuple(id(g) for g in self.targets.values()))
        if self._along is not None and self._along[0] == key:
            return list(self._along[1])
        mpm = self.settings.mpm
        width = self.settings.width_mm * mpm
        out = []
        for piece in pieces:
            zone = piece.buffer(0.5 * mpm)
            ends = [cut.buffer(width) for cut in self.splits
                    if cut.distance(piece) < width]
            if ends:
                zone = zone.difference(unary_union(ends))
            out.append(frozenset(
                name for name, geom in self.targets.items()
                if geom is not None and zone.intersects(geom)
                and geom.boundary.intersection(zone).length > 0.25 * mpm))
        self._along = (key, out)
        return list(out)

    def group_flags(self) -> list:
        """For each piece, the index in :attr:`groups` of the group it is
        fused into -- every printed province it runs along is a member of
        that group -- or None for a loose piece."""
        if not self.groups:
            return [None for _ in self.pieces()]
        members = [set(g.members) for g in self.groups]
        out = []
        for names in self.piece_provinces():
            out.append(next((i for i, m in enumerate(members)
                             if names and names <= m), None))
        return out

    def group_seam(self, index: int):
        """The border line between the members of group ``index`` -- where
        two of them meet -- or None where none do."""
        group = self.groups[index]
        outlines = [self.simplified[m] for m in group.members
                    if self.simplified.get(m) is not None]
        return shared_borderlines(outlines) if len(outlines) > 1 else None

    def straddle_flags(self) -> list:
        """For each piece, whether it is loose yet holds a stretch of seam
        between two members of a group: that stretch keeps its dovetails,
        not fused in, until a split parts it from the piece's stretch along
        a province outside the group. A stub shorter than two corridor
        widths -- what a split at the junction leaves -- does not count.
        Removed pieces never straddle."""
        flags = [False for _ in self.pieces()]
        if not self.groups:
            return flags
        key = (self._pieces_key, tuple(self.groups), tuple(self.removed),
               tuple(id(g) for g in self.simplified.values()))
        if self._straddle is not None and self._straddle[0] == key:
            return list(self._straddle[1])
        stub = 2 * self.settings.width_mm * self.settings.mpm
        seams = [self.group_seam(i) for i in range(len(self.groups))]
        for i, (piece, group, gone) in enumerate(zip(
                self.pieces(), self.group_flags(), self.removed_flags())):
            if group is not None or gone:
                continue
            flags[i] = any(seam is not None and not seam.is_empty
                           and piece.intersection(seam).length > stub
                           for seam in seams)
        self._straddle = (key, flags)
        return list(flags)

    def group_pieces(self, index: int) -> list:
        """Indices of the pieces fused into group ``index``, removed ones
        left out."""
        return [i for i, (g, gone) in enumerate(zip(self.group_flags(),
                                                    self.removed_flags()))
                if g == index and not gone]

    def group_too_big(self, bed_mm=None, margin_mm=None) -> list:
        """Indices of the groups that will not fit the bed at any turn:
        the members and the pieces fused into them, all as one."""
        bed = self.settings.bed_mm if bed_mm is None else bed_mm
        margin = self.settings.bed_margin_mm if margin_mm is None \
            else margin_mm
        usable = (bed - 2 * margin) * self.settings.mpm
        pieces = self.pieces()
        big = []
        for i, group in enumerate(self.groups):
            shapes = [self.targets[m] for m in group.members
                      if self.targets.get(m) is not None]
            shapes += [pieces[j] for j in self.group_pieces(i)]
            if shapes and bed_turn(_safe_union(shapes), usable) is None:
                big.append(i)
        return big

    def group_of(self, name) -> int | None:
        """The index of the group province ``name`` is in, or None."""
        return next((i for i, g in enumerate(self.groups)
                     if name in g.members), None)

    def bare_flags(self) -> list:
        """For each piece, whether it is still in the bar yet carries no
        connector: nothing would hold it to a province, so it is not built.
        With connectors turned off no piece is bare -- none has any -- and
        a piece fused into a print group never is: it is held by fusing."""
        out = self.removed_flags()
        if not self.settings.connectors:
            return [False for _ in out]
        return [not lobes and not gone and group is None
                for lobes, gone, group in zip(self.piece_lobes(), out,
                                              self.group_flags())]

    def built_flags(self) -> list:
        """For each piece, whether it is built: neither taken out by the
        user nor bare of connectors."""
        return [not (gone or bare) for gone, bare
                in zip(self.removed_flags(), self.bare_flags())]

    def kept_lobes(self) -> list:
        """The connectors on loose pieces still in the bar: a removed piece
        takes its connectors with it -- from the bar, and from the pockets
        cut for them -- so no province is left with a pocket nothing fills.
        So does a piece fused into a print group, which needs none."""
        if not self.removed and not self.groups:
            return list(self.lobes)
        gone = {id(lobe)
                for lobes, out, group in zip(self.piece_lobes(),
                                             self.removed_flags(),
                                             self.group_flags())
                if out or group is not None for lobe in lobes}
        return [lobe for lobe in self.lobes if id(lobe) not in gone]

    def too_big(self, bed_mm=None, margin_mm=None) -> list:
        """Indices of the pieces that will not fit the bed at any turn -- a
        slicer turns a part to fit, diagonally if it must, so each piece is
        tried at every angle (:func:`bed_turn`), connectors included.  A
        piece taken out of the bar, or bare of connectors, is never too big:
        it is not printed. Nor is one fused into a print group, which is
        printed with its group (:meth:`group_too_big`)."""
        bed = self.settings.bed_mm if bed_mm is None else bed_mm
        margin = self.settings.bed_margin_mm if margin_mm is None \
            else margin_mm
        usable = (bed - 2 * margin) * self.settings.mpm
        pieces, held = self.pieces(), self.piece_lobes()
        key = (self._pieces_key, tuple(map(id, self.lobes)), usable)
        built = [b and g is None
                 for b, g in zip(self.built_flags(), self.group_flags())]
        if self._big is not None and self._big[0] == key:
            return [i for i in self._big[1] if built[i]]
        big = []
        for i, (piece, lobes) in enumerate(zip(pieces, held)):
            shape = unary_union([piece, *lobes]) if lobes else piece
            if bed_turn(shape, usable) is None:
                big.append(i)
        self._big = (key, big)
        return [i for i in big if built[i]]

    def border_line(self):
        """The border line between the printed provinces -- the shared
        edges of their simplified outlines, which the corridor between two
        of them is carved along -- or None where none touch.  Merged once,
        like :meth:`land`.  A frontier with a surrounding region is not part
        of it: that corridor lies wholly on the surrounding side, and every
        connector's root crosses its line by design."""
        key = tuple(id(self.simplified.get(n)) for n in self.targets)
        if self._line_key != key:
            self._line = shared_borderlines(
                [self.simplified[n] for n in self.targets
                 if self.simplified.get(n) is not None])
            self._line_key = key
        return self._line

    def _reach(self, lobe):
        """``lobe`` outside the corridor, measured once."""
        hit = self._fault_cache[id(lobe)]
        if hit[2] is None:
            hit = (hit[0], hit[1], lobe.difference(self.corridor()))
            self._fault_cache[id(lobe)] = hit
        return hit[2]

    def province_lobes(self, name) -> list:
        """The lobes that key into target ``name`` -- its pockets."""
        geom = self.targets.get(name)
        if geom is None:
            return []
        return [lobe for lobe in self.kept_lobes() if lobe.intersects(geom)]


def define_borders(targets: dict, surrounding: dict,
                   settings: BorderSettings | None = None,
                   crs=EPSG_WORKING) -> BorderDefinition:
    """
    Simplify every region in one topology, carve the corridor, place the lobes.

    ``targets`` / ``surrounding`` map name -> geometry in ``crs``, metres.  Pure
    geometry (no Qt), so it runs on a worker thread and tests call it directly.
    """
    s = settings or BorderSettings()
    if not targets:
        raise ValueError("Add at least one province to print.")
    mpm = s.mpm
    names = list(targets) + list(surrounding)
    roles = dict.fromkeys(targets, "target") | dict.fromkeys(surrounding,
                                                             "surrounding")
    frame = gpd.GeoDataFrame(
        {"name": names},
        geometry=weld_edges([targets.get(n, surrounding.get(n))
                             for n in names]),
        crs=crs)

    simp, coastal, internal = topo_simplify_two_tolerances(
        frame, s.coast_tol_mm * mpm, s.internal_tol_mm * mpm,
        min_segment_m=s.min_segment_mm * mpm, min_angle_deg=s.min_angle_deg)

    result = BorderDefinition(settings=s, crs=crs, coastal_segs=coastal,
                              internal_segs=internal)
    for name, geom in zip(simp["name"], simp.geometry):
        # Coastal DP runs with preserve_topology=False and can leave a ring
        # crossing itself (British Columbia does at 0.3 mm); carving needs
        # valid input, so repair here rather than fail inside the union.
        fixed = _repair(geom) if geom is not None else None
        if fixed is None:
            raise ValueError(f"{name}: simplification left no land. Lower "
                             "the coastal tolerance.")
        result.simplified[name] = fixed
    result.vertices_before = sum(_vertex_count(g) for g in frame.geometry)
    result.vertices_after = sum(_vertex_count(g)
                                for g in result.simplified.values())
    nozzle = s.nozzle_mm * mpm
    result.nozzle_mm = s.nozzle_mm
    spike = s.spike_angle_deg
    result.short_segments = sum(_count_short(seg.tolist(), nozzle)
                                for seg in internal)
    result.spikes = sum(_count_spikes(seg.tolist(), spike) for seg in internal)

    target_names = [n for n in result.simplified if roles[n] == "target"]
    surround_names = [n for n in result.simplified
                      if roles[n] == "surrounding"]
    result.overlap_mm2 = _resolve_overlaps(result.simplified, target_names,
                                           targets) / mpm ** 2
    simplified_targets = [result.simplified[n] for n in target_names]

    regions = build_border_regions(
        simplified_targets, [result.simplified[n] for n in surround_names],
        border_width_km=s.width_mm * s.scale / 1e6,
        bridge_gap_km=s.bridge_gap_ratio * s.width_mm * s.scale / 1e6)
    for name, trimmed, before in zip(target_names, regions.core,
                                     simplified_targets):
        result.targets[name] = _repair(trimmed) if trimmed is not None \
            else before
    result.border = _repair(regions.border) if regions.border is not None \
        else None
    if result.border is not None and s.enclave_mm2 > 0:
        result.enclaves, area = _absorb_enclaves(
            result, s.enclave_mm2 * mpm ** 2)
        result.enclaves_mm2 = area / mpm ** 2
    if result.border is not None:
        if s.gap_fill_mm > 0:
            result.border, area = _fill_gaps(
                result.border,
                [*result.targets.values(),
                 *(result.simplified[n] for n in surround_names)],
                s.gap_fill_mm * mpm, PINHOLE_MM2 * mpm ** 2)
            result.filled_mm2 = area / mpm ** 2
        result.border = _fill_pinholes(result.border, result.targets.values(),
                                       PINHOLE_MM2 * mpm ** 2)

    if s.connectors and result.border is not None:
        lobes = generate_lobes(result.border,
                               result.land(),
                               s.connector_params())
        result.lobes, result.drop_reasons = fitted_lobes(
            lobes, result, s.connector_params())
        result._passed(result.lobes)
        result.placed = [lobe_pose(lobe, result.border,
                                   s.connector_params())
                         for lobe in result.lobes]
        result.proposed = list(result.placed)
        result.lobes_dropped = sum(result.drop_reasons.values())
    return result


def _absorb_enclaves(result, max_m2: float) -> tuple:
    """
    Add the small pieces the corridor cut off from their province to the
    border bar: ``(how many, their area in m²)``.

    Carving the corridor can split a province's land.  Where a border
    zig-zags, two arms of the corridor all but meet and leave crumbs of
    province in holes in the bar; where a border meets the coast, the bar
    cuts slivers off between itself and the sea (both on the Quebec /
    Labrador border).  A piece like that has no land of its own to hang on
    to -- printed, it is a loose crumb -- so below ``max_m2`` it becomes
    part of the bar.

    A piece counts only if the carving made it: of each simplified part of
    a province, the largest piece left is the province and the rest are cut
    off.  An island that was an island before carving is never touched,
    however small.
    """
    count, area = 0, 0.0
    taken = []
    for name in list(result.targets):
        trimmed = result.targets[name]
        if trimmed is None:
            continue
        pieces = _polys(trimmed)
        parents = _polys(result.simplified[name])
        keep = []
        by_parent = {}
        for piece in pieces:
            probe = piece.representative_point()
            parent = next((i for i, part in enumerate(parents)
                           if part.covers(probe)), None)
            by_parent.setdefault(parent, []).append(piece)
        for parent, group in by_parent.items():
            group.sort(key=lambda g: g.area, reverse=True)
            main, rest = (group[0], group[1:]) if parent is not None \
                else (None, group)
            if main is not None:
                keep.append(main)
            for piece in rest:
                if parent is not None and piece.area < max_m2 \
                        and piece.distance(result.border) < 1.0:
                    taken.append(piece)
                    count += 1
                    area += piece.area
                else:
                    keep.append(piece)
        if len(keep) != len(pieces):
            result.targets[name] = _repair(unary_union(keep))
    if taken:
        result.border = _repair(unary_union([result.border, *taken]))
    return count, area


#: Holes in the corridor below this printed area (mm²) with no province in
#: them are filled.  Carving and merging leave specks where two outlines meet
#: by rounding -- six along the Quebec/Labrador border, each under 0.001 mm²
#: -- and a speck of nothing in a printed bar is a flaw, not a feature.
PINHOLE_MM2 = 0.01


def _fill_pinholes(border, targets, max_m2: float):
    """``border`` with its specks of hole filled: rings under ``max_m2``
    that hold no land of ``targets``."""
    land = [geom for geom in targets if geom is not None]
    out, changed = [], False
    for poly in _polys(border):
        keep = []
        for ring in poly.interiors:
            hole = Polygon(ring)
            if hole.area < max_m2 and not any(hole.intersection(geom).area
                                              > 0.5 * hole.area
                                              for geom in land):
                changed = True
            else:
                keep.append(ring)
        out.append(Polygon(poly.exterior, keep))
    return _repair(unary_union(out)) if changed else border


def saved_crs(folder: Path) -> str:
    """The CRS the borders in ``folder`` were saved in."""
    found = gpd.read_file(Path(folder) / "borders.geojson").crs
    return EPSG_WORKING if found is None else found.to_string()


def read_borders(folder: Path, settings: "BorderSettings | None" = None,
                 crs=EPSG_WORKING):
    """
    A :class:`BorderDefinition` read back from a folder Save Borders wrote:
    the corridor (``borders.geojson``), each trimmed province
    (``name_<province>.geojson``) and the connectors as they were left
    (``connectors.geojson``), hand edits and all.

    The settings are ``settings`` (the window's own) with the folder's
    ``borders_settings.json`` over them where there is one -- a connector's
    turn and size are read off its outline against them -- except the
    :data:`PRINTER_FIELDS`, which always stay the window's.
    Shapes saved in another CRS than ``crs`` are reprojected to it.
    What Define measured on the way (vertex counts, seam reports, what it
    dropped) is not saved, so it is not there to report.

    Every shape is repaired before it is merged.  Folders saved before
    2026-10 hold each province in the CRS it arrived in (EPSG:4326, for the
    cleaned provinces), and the trip from the working CRS and back moves
    each point by rounding error: where carving left an outline within that
    of itself -- seven places on all of Canada -- it crosses, and merging
    the crossed shape threw.  Repairing touches only those specks.
    """
    folder = Path(folder)
    border_path = folder / "borders.geojson"
    names = sorted(folder.glob("name_*.geojson"))
    if not border_path.exists() or not names:
        raise ValueError(f"{folder} holds no saved borders: it needs "
                         "borders.geojson and a name_<province>.geojson.")
    settings = settings or BorderSettings()
    saved = folder / BORDER_SETTINGS_NAME
    if saved.exists():
        values = json.loads(saved.read_text(encoding="utf-8"))
        known = ({f.name for f in dataclasses_fields(BorderSettings)}
                 - set(PRINTER_FIELDS))
        settings = replace(settings, **{k: v for k, v in values.items()
                                        if k in known})

    def read(path):
        frame = gpd.read_file(path)
        if frame.crs is not None:
            frame = frame.to_crs(crs)
        return frame

    border = _repair(_safe_union(list(read(border_path).geometry)))
    result = BorderDefinition(settings=settings, crs=crs, border=border,
                              loaded_from=folder.name)
    for path in names:
        frame = read(path)
        name = (str(frame["name"].iloc[0]) if "name" in frame.columns
                else path.stem[len("name_"):])
        geom = _repair(_safe_union(list(frame.geometry)))
        result.targets[name] = geom
        result.simplified[name] = geom
    connectors = folder / CONNECTORS_NAME
    if connectors.exists():
        # As written, corner order and all: a connector's turn and size are
        # read off its corners (lobe_pose), so the ring is never re-oriented.
        frame = read(connectors)
        result.lobes = [Polygon(geom.exterior.coords)
                        for geom in frame.geometry]
        result.lobes_edited = True
        # A folder saved before 2026-12-27 does not say which are Define's
        # own; they all count as the user's then, so none is let go.
        if "by_hand" in frame.columns:
            p = settings.connector_params()
            result.placed = [
                lobe_pose(lobe, border, p) for lobe, hand
                in zip(result.lobes, frame["by_hand"]) if not hand]
    defaults = folder / DEFAULTS_NAME
    if defaults.exists():
        frame = read(defaults)
        # A folder saved before 2026-12-29 has them all square and full size.
        turns, sizes = (
            frame[name] if name in frame.columns else [value] * len(frame)
            for name, value in (("angle_deg", 0.0), ("scale", 1.0)))
        result.proposed = [(point.x, point.y, float(turn), float(size))
                           for point, turn, size
                           in zip(frame.geometry, turns, sizes)]
    splits = folder / SPLITS_NAME
    if splits.exists():
        result.splits = [LineString(geom.coords)
                         for geom in read(splits).geometry]
    removed = folder / REMOVED_NAME
    if removed.exists():
        result.removed = list(read(removed).geometry)
    result.groups = _read_groups(folder / GROUPS_NAME, result.targets)
    bridges = folder / BRIDGES_NAME
    if bridges.exists():
        frame = read(bridges)
        widths = (frame["width_mm"] if "width_mm" in frame.columns
                  else [settings.width_mm] * len(frame))
        result.bridges = [Bridge(LineString(geom.coords), float(width))
                          for geom, width in zip(frame.geometry, widths)]
    return result


def _read_groups(path: Path, targets: dict) -> list:
    """The print groups saved at ``path``, keeping only the members still
    printed and the groups left with two or more."""
    if not path.exists():
        return []
    kept = []
    for entry in json.loads(path.read_text(encoding="utf-8")):
        members = tuple(m for m in entry.get("members", []) if m in targets)
        if len(members) >= 2:
            kept.append(PrintGroup(str(entry.get("name", "")), members))
    return check_groups(kept, targets)


def _resolve_overlaps(simplified: dict, names: list, originals: dict) -> float:
    """
    Make the simplified targets a partition again; returns the area (m²) fixed.

    Each overlap goes back to whichever province held more of it before
    simplification, so the seam ends up on the side of the land it was
    taken from.  Carving needs disjoint input: an overlap would be read as a
    second, phantom seam.
    """
    total = 0.0
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            ga, gb = simplified[a], simplified[b]
            ax0, ay0, ax1, ay1 = ga.bounds
            bx0, by0, bx1, by1 = gb.bounds
            if ax1 < bx0 or bx1 < ax0 or ay1 < by0 or by1 < ay0:
                continue
            both = ga.intersection(gb)
            if both.area <= 0:
                continue
            total += both.area
            # Measured on land alone: a cleaned province and a raw neighbour
            # also meet along lines, and an overlay on that mix throws a
            # TopologyException though both shapes are valid.  The difference
            # below keeps the lines, whose nodes the carving goes on to use.
            land = _repair(both)
            held_a = originals[a].intersection(land).area
            held_b = originals[b].intersection(land).area
            loser = b if held_a >= held_b else a
            trimmed = _repair(simplified[loser].difference(both))
            if trimmed is not None:
                simplified[loser] = trimmed
    return total


def _fill_gaps(border, land, width_m: float, min_m2: float) -> tuple:
    """
    ``border`` with the water in it and along its edge narrower than
    ``width_m`` filled: ``(border, area filled in m²)``.

    The corridor is carved out of land, so where a border meets a broken
    coast every inlet is a hole or a notch in the bar.  On Victoria Island
    the Nunavut bar came out as lace, its tip held by strands under 0.8 mm.
    Nothing is taken from ``land`` -- the provinces as trimmed, and the
    surrounding regions -- and fills under ``min_m2``, which only round a
    corner, are left out.
    """
    reach = width_m / 2
    closed = border.buffer(reach, quad_segs=4).buffer(-reach, quad_segs=4)
    water = closed.difference(_safe_union(
        [border, *(geom for geom in land if geom is not None)]))
    fills = [part for part in _polys(water) if part.area >= min_m2]
    if not fills:
        return border, 0.0
    return (_repair(_safe_union([border, *fills])),
            sum(part.area for part in fills))


def write_borders(definition: BorderDefinition, folder: Path) -> list:
    """
    Save Borders: ``borders.geojson`` + ``name_<province>.geojson`` per
    trimmed target -- the folder layout ``build_border_from_dir`` reads --
    with the connectors as they stand (``connectors.geojson``), the splits
    (``splits.geojson``), the bridges (``bridges.geojson``), the print groups
    (``print_groups.json``) and the settings (``borders_settings.json``).
    ``borders.geojson`` is the corridor Define carved, without the bridges:
    they are saved apart, so each can be taken away again.

    Every file is written in the definition's own CRS, the frame
    the borders are built in, so a folder reloads exactly as it was saved.
    Writing each province back in the CRS it arrived in -- as this did
    before 2026-10 -- sent every point through a reprojection and back,
    and the rounding crossed outlines that carving had left touching
    themselves.  Every reader of the folder reprojects to the working CRS
    anyway.  Returns the paths written.
    """
    d = definition
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    default_crs = d.crs
    written = []

    def write(name, geom, crs, path):
        frame = gpd.GeoDataFrame({"name": [name]}, geometry=[geom],
                                 crs=d.crs).to_crs(crs)
        frame.to_file(path, driver="GeoJSON")
        written.append(path)

    if d.border is not None:
        write("border", d.border, default_crs, folder / "borders.geojson")
    # The lobes as they stand, so a hand edit survives the folder being
    # read back (build_border_from_dir uses these rather than its own).
    connectors = folder / CONNECTORS_NAME
    if d.lobes:
        p = d.settings.connector_params()
        poses = [lobe_pose(lobe, d.corridor(), p) for lobe in d.lobes]
        frame = gpd.GeoDataFrame(
            {"name": [f"connector_{i}" for i in range(1, len(d.lobes) + 1)],
             "angle_deg": [round(pose[2], 3) for pose in poses],
             "scale": [round(pose[3], 4) for pose in poses],
             "by_hand": d.by_hand()},
            geometry=list(d.lobes), crs=d.crs)
        frame.to_crs(default_crs).to_file(connectors, driver="GeoJSON")
        written.append(connectors)
    elif connectors.exists():
        connectors.unlink()      # a stale set would key into nothing
    # Written even with none in it: that Define placed none is known too.
    defaults = folder / DEFAULTS_NAME
    if d.proposed is not None:
        gpd.GeoDataFrame(
            {"name": [f"default_{i}" for i in range(1, len(d.proposed) + 1)],
             "angle_deg": [round(pose[2], 3) for pose in d.proposed],
             "scale": [round(pose[3], 4) for pose in d.proposed]},
            geometry=[Point(pose[:2]) for pose in d.proposed], crs=d.crs,
        ).to_crs(default_crs).to_file(defaults, driver="GeoJSON")
        written.append(defaults)
    elif defaults.exists():
        defaults.unlink()
    for name, geom in d.targets.items():
        write(name, geom, default_crs,
              folder / f"name_{_safe_name(name)}.geojson")
    removed = folder / REMOVED_NAME
    if d.removed:
        gpd.GeoDataFrame(
            {"name": [f"removed_{i}" for i in range(1, len(d.removed) + 1)]},
            geometry=list(d.removed), crs=d.crs,
        ).to_crs(default_crs).to_file(removed, driver="GeoJSON")
        written.append(removed)
    elif removed.exists():
        removed.unlink()
    splits = folder / SPLITS_NAME
    if d.splits:
        gpd.GeoDataFrame(
            {"name": [f"split_{i}" for i in range(1, len(d.splits) + 1)]},
            geometry=list(d.splits), crs=d.crs,
        ).to_crs(default_crs).to_file(splits, driver="GeoJSON")
        written.append(splits)
    elif splits.exists():
        splits.unlink()          # stale splits would cut the wrong bar
    groups = folder / GROUPS_NAME
    if d.groups:
        groups.write_text(json.dumps(
            [{"name": g.name, "members": list(g.members)} for g in d.groups],
            indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        written.append(groups)
    elif groups.exists():
        groups.unlink()
    bridges = folder / BRIDGES_NAME
    if d.bridges:
        gpd.GeoDataFrame(
            {"name": [f"bridge_{i}" for i in range(1, len(d.bridges) + 1)],
             "width_mm": [b.width_mm for b in d.bridges]},
            geometry=[b.line for b in d.bridges], crs=d.crs,
        ).to_crs(default_crs).to_file(bridges, driver="GeoJSON")
        written.append(bridges)
    elif bridges.exists():
        bridges.unlink()
    # The settings the connectors were shaped by, so Load Borders can
    # rebuild them as they were -- a connector's turn and size are read off
    # its outline against these.
    settings = folder / BORDER_SETTINGS_NAME
    settings.write_text(json.dumps(asdict(d.settings), indent=2) + "\n",
                        encoding="utf-8")
    written.append(settings)
    return written
