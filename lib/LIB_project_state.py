"""
LIB_project_state.py

A project: one folder holding everything a map produces, and a note of the
inputs it was made from.  New projects go in the repository's ``Projects``
folder, though a project can live anywhere.

    <project>/
        project.json        the inputs, by path, the scale and projection
        cleaned/            provinces saved by the island editor
        preview/            caches, safe to delete
        borders/            the saved borders, connectors and splits
        stl/                the pieces to print
        background.json     the picture behind the Borders map, if there is one

The inputs stay where they are, because a GeoTIFF runs to gigabytes and the
source GeoJSONs are never edited: ``project.json`` records their paths.

A province is known by its file stem, which both editors already use.  So its
cleaned file is ``cleaned/<stem>.geojson``, and a province dropped from the
inputs and added back finds its cleaned file again.
"""

import hashlib
import json
import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from pyproj import CRS

from lib.LIB_background import BACKGROUND_NAME
from lib.LIB_project_config import shipped as _shipped

log = logging.getLogger(__name__)

MANIFEST_NAME = "project.json"
CLEANED_DIR = "cleaned"
PREVIEW_DIR = "preview"
BORDERS_DIR = "borders"
STL_DIR = "stl"
#: Beside saved borders: the SHA-256 of each file they were built from.
SOURCES_NAME = "sources.json"
MANIFEST_VERSION = 1

#: The projections offered for a map, by the country each is drawn for: the
#: national mapping CRS, so north is up and the scale holds.  Any other metre
#: CRS works too, written as ``crs`` in ``project.json``.
PROJECTIONS = {
    "EPSG:3347": "Canada",       # Statistics Canada Lambert
    "EPSG:25833": "Norway",      # ETRS89 / UTM 33N, Kartverket's nationwide
}

#: What a province's status can be.
RAW = "Raw"                 # no cleaned file yet
CLEANED = "Cleaned"         # a cleaned file exists
MISSING = "Missing"         # the source file has gone

#: What Windows will not take in a folder name.
_BAD_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL",
                   *(f"{port}{n}" for port in ("COM", "LPT") for n in range(1, 10))}


class ProjectError(Exception):
    """The folder cannot be used as a project; the message says why."""


def _metre_crs(crs) -> str:
    """``crs`` as text, or a :class:`ProjectError` if maps cannot be worked in it."""
    try:
        axes = CRS.from_user_input(crs)
        usable = axes.is_projected and all(
            axis.unit_conversion_factor == 1.0 for axis in axes.axis_info[:2])
    except Exception as exc:
        raise ProjectError(f"{crs} is not a projection: {exc}") from exc
    if not usable:
        raise ProjectError(f"{crs} is not a projection in metres.")
    return str(crs)


def _unique_by_stem(paths) -> list:
    """``paths`` as Paths, the last of any that share a stem winning."""
    return list({Path(p).stem: Path(p) for p in paths}.values())


@dataclass
class Project:
    """An open project.  Change it through the setters, which also save it."""
    folder: Path
    provinces: list = field(default_factory=list)
    surrounding: list = field(default_factory=list)
    geotiff: Path | None = None
    #: The map scale denominator (1 : scale), or None for the config's.
    scale: int | None = None
    #: The projection the map is worked and printed in, or None for the
    #: shipped one (``crs.working``).
    crs: str | None = None

    @property
    def work_crs(self) -> str:
        """The projection every region is worked in."""
        return self.crs or _shipped("crs.working")

    @property
    def cleaned_dir(self) -> Path:
        return self.folder / CLEANED_DIR

    @property
    def preview_dir(self) -> Path:
        return self.folder / PREVIEW_DIR

    @property
    def borders_dir(self) -> Path:
        return self.folder / BORDERS_DIR

    @property
    def stl_dir(self) -> Path:
        return self.folder / STL_DIR

    @property
    def background_file(self) -> Path:
        return self.folder / BACKGROUND_NAME

    def cleaned_path(self, source) -> Path:
        """Where the cleaned version of the province at ``source`` is kept."""
        return self.cleaned_dir / f"{Path(source).stem}.geojson"

    def status(self, source) -> str:
        """``RAW``, ``CLEANED`` or ``MISSING`` for the province at ``source``."""
        if not Path(source).is_file():
            return MISSING
        return CLEANED if self.cleaned_path(source).is_file() else RAW

    def build_files(self) -> tuple:
        """The files a build reads: ``(targets, surrounding)``.

        A province's cleaned file if it has one, else its source.  Inputs that
        have gone are left out.
        """
        targets = [self.cleaned_path(source) if self.status(source) == CLEANED
                   else source for source in self.provinces
                   if self.status(source) != MISSING]
        return targets, [path for path in self.surrounding if path.is_file()]

    def set_provinces(self, paths) -> None:
        """Replace the provinces; a file cannot be surrounding as well."""
        self.provinces = _unique_by_stem(paths)
        stems = {p.stem for p in self.provinces}
        self.surrounding = [p for p in self.surrounding if p.stem not in stems]
        self.save()

    def set_surrounding(self, paths) -> None:
        """Replace the surrounding regions, skipping any that are provinces."""
        stems = {p.stem for p in self.provinces}
        self.surrounding = [p for p in _unique_by_stem(paths)
                            if p.stem not in stems]
        self.save()

    def set_geotiff(self, path) -> None:
        self.geotiff = Path(path) if path else None
        self.save()

    def set_scale(self, scale) -> None:
        """Print the project at 1 : ``scale``; None goes back to the config's."""
        if scale is not None and (int(scale) != scale or scale <= 0):
            raise ProjectError(f"A print scale is a whole 1:N, not 1:{scale}.")
        self.scale = None if scale is None else int(scale)
        self.save()

    def set_crs(self, crs) -> None:
        """Work the project in ``crs``; None goes back to the shipped one."""
        self.crs = None if crs is None else _metre_crs(crs)
        self.save()

    def save(self) -> None:
        """Write ``project.json``, whole or not at all."""
        data = {
            "version": MANIFEST_VERSION,
            "provinces": [str(p) for p in self.provinces],
            "surrounding": [str(p) for p in self.surrounding],
            "geotiff": str(self.geotiff) if self.geotiff else None,
        }
        if self.scale is not None:
            data["scale"] = self.scale
        if self.crs is not None:
            data["crs"] = self.crs
        path = self.folder / MANIFEST_NAME
        temporary = path.with_suffix(".json.tmp")
        try:
            temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False),
                                 encoding="utf-8")
            os.replace(temporary, path)
        except OSError as exc:
            raise ProjectError(f"Cannot write {path}: {exc}") from exc


@dataclass(frozen=True)
class ProjectSummary:
    """A project as the start page lists it."""
    folder: Path
    provinces: int = 0
    cleaned: int = 0
    missing: int = 0
    geotiff: str | None = None          # the file's name
    changed: float = 0.0                # when it was last saved, as a timestamp
    problem: str | None = None          # why it cannot be opened


def hash_files(paths) -> dict:
    """Stem -> SHA-256, which a copy or a checkout leaves alone, as a time would not."""
    return {Path(path).stem: hashlib.sha256(Path(path).read_bytes()).hexdigest()
            for path in paths}


def changed_files(before: dict, after: dict) -> list:
    """The stems on which two :func:`hash_files` results differ."""
    return sorted(stem for stem in before.keys() | after.keys()
                  if before.get(stem) != after.get(stem))


def write_sources(folder, hashes: dict) -> None:
    """Note beside saved borders what they were built from."""
    (Path(folder) / SOURCES_NAME).write_text(json.dumps(hashes, indent=2),
                                             encoding="utf-8")


def read_sources(folder) -> dict | None:
    """What saved borders were built from, or None if that was not noted."""
    try:
        data = json.loads((Path(folder) / SOURCES_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def read_project(folder: Path) -> Project:
    """The project recorded in ``folder``; this writes nothing."""
    manifest = folder / MANIFEST_NAME
    project = Project(folder=folder)
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        project.provinces = [Path(p) for p in data["provinces"]]
        project.surrounding = [Path(p) for p in data["surrounding"]]
        project.geotiff = Path(data["geotiff"]) if data["geotiff"] else None
        scale = data.get("scale")     # absent from projects made before it
        project.scale = None if scale is None else int(scale)
        crs = data.get("crs")         # likewise
        project.crs = None if crs is None else _metre_crs(crs)
    except (OSError, ValueError, KeyError, TypeError, ProjectError) as exc:
        raise ProjectError(f"Cannot read {manifest}: {exc}") from exc
    return project


def _last_change(folder: Path) -> float:
    """When the manifest or a cleaned province was last written."""
    times = [0.0]
    for path in (folder / MANIFEST_NAME, *(folder / CLEANED_DIR).glob("*.geojson")):
        try:
            times.append(path.stat().st_mtime)
        except OSError:
            pass
    return max(times)


def summarize_project(folder) -> ProjectSummary:
    """What ``folder`` holds.  Unlike opening it, this writes nothing."""
    folder = Path(folder)
    changed = _last_change(folder)
    try:
        project = read_project(folder)
    except ProjectError:
        return ProjectSummary(folder, changed=changed,
                              problem=f"{MANIFEST_NAME} cannot be read")
    states = [project.status(source) for source in project.provinces]
    return ProjectSummary(folder, len(states), states.count(CLEANED),
                          states.count(MISSING),
                          project.geotiff.name if project.geotiff else None, changed)


def find_projects(root, elsewhere=()) -> list:
    """
    A summary of each project in ``root`` and ``elsewhere``, newest first.

    ``root`` is searched one level down; ``elsewhere`` names project folders.
    A folder that has gone is left out, so it is back if its drive comes back.
    """
    try:
        folders = sorted(Path(root).iterdir())
    except OSError:
        folders = []
    unique = {os.path.normcase(os.path.realpath(folder)): folder
              for folder in (*folders, *map(Path, elsewhere))
              if (folder / MANIFEST_NAME).is_file()}
    return sorted(map(summarize_project, unique.values()),
                  key=lambda summary: summary.changed, reverse=True)


def create_project(root, name) -> Project:
    """A new project in the folder ``root/name``, which must not exist yet."""
    name = name.strip()
    if not name:
        raise ProjectError("Give the project a name.")
    if (_BAD_NAME.search(name) or name.endswith(".")
            or name.split(".")[0].upper() in _RESERVED_NAMES):
        raise ProjectError(f"\"{name}\" cannot be used as a folder name.")
    folder = Path(root) / name
    if folder.exists():
        raise ProjectError(f"{name} already exists in {root}.")
    return open_project(folder)


def open_project(folder) -> Project:
    """
    The project in ``folder``, which is made one if it is not one yet.

    Nothing already in the folder is touched.  A ``project.json`` that cannot
    be read raises :class:`ProjectError` rather than starting afresh, because
    starting afresh would overwrite it.
    """
    folder = Path(folder)
    project = Project(folder=folder)
    try:
        project.cleaned_dir.mkdir(parents=True, exist_ok=True)
        project.preview_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ProjectError(f"Cannot use {folder}: {exc}") from exc

    if not (folder / MANIFEST_NAME).exists():
        project.save()
        return project
    return read_project(folder)
