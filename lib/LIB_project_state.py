"""
LIB_project_state.py

A project: one folder holding everything a map produces, and a note of the
inputs it was made from.

    <project>/
        project.json        the inputs, by path
        cleaned/            provinces saved by the island editor
        preview/            caches, safe to delete

The inputs stay where they are, because a GeoTIFF runs to gigabytes and the
source GeoJSONs are never edited: ``project.json`` records their paths.

A province is known by its file stem, which both editors already use.  So its
cleaned file is ``cleaned/<stem>.geojson``, and a province dropped from the
inputs and added back finds its cleaned file again.
"""

import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

MANIFEST_NAME = "project.json"
CLEANED_DIR = "cleaned"
PREVIEW_DIR = "preview"
MANIFEST_VERSION = 1

#: What a province's status can be.
RAW = "Raw"                 # no cleaned file yet
CLEANED = "Cleaned"         # a cleaned file exists
MISSING = "Missing"         # the source file has gone


class ProjectError(Exception):
    """The folder cannot be used as a project; the message says why."""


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

    @property
    def cleaned_dir(self) -> Path:
        return self.folder / CLEANED_DIR

    @property
    def preview_dir(self) -> Path:
        return self.folder / PREVIEW_DIR

    def cleaned_path(self, source) -> Path:
        """Where the cleaned version of the province at ``source`` is kept."""
        return self.cleaned_dir / f"{Path(source).stem}.geojson"

    def status(self, source) -> str:
        """``RAW``, ``CLEANED`` or ``MISSING`` for the province at ``source``."""
        if not Path(source).is_file():
            return MISSING
        return CLEANED if self.cleaned_path(source).is_file() else RAW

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

    def save(self) -> None:
        """Write ``project.json``, whole or not at all."""
        data = {
            "version": MANIFEST_VERSION,
            "provinces": [str(p) for p in self.provinces],
            "surrounding": [str(p) for p in self.surrounding],
            "geotiff": str(self.geotiff) if self.geotiff else None,
        }
        path = self.folder / MANIFEST_NAME
        temporary = path.with_suffix(".json.tmp")
        try:
            temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False),
                                 encoding="utf-8")
            os.replace(temporary, path)
        except OSError as exc:
            raise ProjectError(f"Cannot write {path}: {exc}") from exc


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

    manifest = folder / MANIFEST_NAME
    if not manifest.exists():
        project.save()
        return project
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        project.provinces = [Path(p) for p in data["provinces"]]
        project.surrounding = [Path(p) for p in data["surrounding"]]
        project.geotiff = Path(data["geotiff"]) if data["geotiff"] else None
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ProjectError(f"Cannot read {manifest}: {exc}") from exc
    return project
