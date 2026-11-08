"""
LIB_threemf.py

One multi-part object as a Bambu Studio 3MF: every part keeps its own
filament, so a model built of separate solids prints in several colours.

The package copies the layout Bambu Studio itself saves, because that is what
it reads its per-part settings back from:

    [Content_Types].xml
    _rels/.rels                       -> 3D/3dmodel.model
    3D/3dmodel.model                  the object: one component per part
    3D/_rels/3dmodel.model.rels       -> 3D/Objects/object_1.model
    3D/Objects/object_1.model         the parts' meshes
    Metadata/model_settings.config    each part's name and filament
    Metadata/project_settings.config  the printer, process and filaments

Bambu Studio honours the per-part filaments only in a package that says
Bambu Studio wrote it, and it will not open such a package without a whole
``project_settings.config`` -- tried against 02.0x, a file without one, or
with only a few keys, crashes it on load. Nobody but Bambu Studio can write
a whole one, so it is borrowed: :func:`read_project_settings` takes it from a
project you saved there, and the parts' colours are set on its filaments.

Without settings the file is plain 3MF: Bambu Studio and other slicers load
the parts, in place, all on the first filament. The colours are written as 3MF
base materials either way, which some slicers read.

Coordinates are print-mm. The parts keep their positions relative to one
another; the object is placed with its footprint centred on the bed and its
bottom on the plate.

Pure (no Qt).
"""

import json
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

import numpy as np

#: The version written as the producing application: Bambu Studio reads the
#: per-part settings only from a package it takes to be its own.
APPLICATION = "BambuStudio-02.01.01.52"
CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
PRODUCTION = "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
BAMBU = "http://schemas.bambulab.com/package/2021"
MODEL_REL = "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"
OBJECTS_PATH = "3D/Objects/object_1.model"
IDENTITY_3MF = "1 0 0 0 1 0 0 0 1 0 0 0"
IDENTITY_4X4 = "1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"

_CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
 <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
 <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
 <Default Extension="png" ContentType="image/png"/>
</Types>
"""


def _rels(target: str) -> str:
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/'
            '2006/relationships">\n'
            f' <Relationship Target="/{target}" Id="rel-1" Type="{MODEL_REL}"/>\n'
            '</Relationships>\n')


@dataclass
class Part:
    """One solid of the object, and the filament slot it prints in."""
    name: str
    mesh: object                  #: a watertight trimesh, in print-mm
    filament: int = 1             #: the slot, counted from 1
    colour: str = "#FFFFFF"       #: for slicers that read base materials


def read_project_settings(source) -> dict:
    """The ``project_settings.config`` in a Bambu Studio 3MF (or the file
    itself, if ``source`` is one already)."""
    source = Path(source)
    if zipfile.is_zipfile(source):
        with zipfile.ZipFile(source) as package:
            try:
                raw = package.read("Metadata/project_settings.config")
            except KeyError:
                raise ValueError(f"{source.name} has no project settings: "
                                 "save it from Bambu Studio first.") from None
    else:
        raw = source.read_bytes()
    settings = json.loads(raw)
    if not isinstance(settings, dict) or not settings.get("filament_colour"):
        raise ValueError(f"{source.name} has no filaments in its settings.")
    return settings


def _with_colours(settings: dict, parts) -> dict:
    """``settings`` with each part's colour on the filament it prints in."""
    slots = len(settings["filament_colour"])
    wanted = max(p.filament for p in parts)
    if wanted > slots:
        raise ValueError(f"The parts use {wanted} filaments and the borrowed "
                         f"settings have {slots}: borrow them from a project "
                         f"with at least {wanted}.")
    settings = dict(settings)
    colours = list(settings["filament_colour"])
    for part in parts:
        colours[part.filament - 1] = part.colour
    settings["filament_colour"] = colours
    return settings


def _uuid(seed: str) -> str:
    """A stable UUID, so the same model writes the same file."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, seed))


def _mesh_xml(mesh) -> str:
    vertices = np.asarray(mesh.vertices, dtype=float)
    faces = np.asarray(mesh.faces, dtype=np.int64)
    lines = ["   <mesh>", "    <vertices>"]
    lines += [f'     <vertex x="{x:.6g}" y="{y:.6g}" z="{z:.6g}"/>'
              for x, y, z in vertices]
    lines += ["    </vertices>", "    <triangles>"]
    lines += [f'     <triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in faces]
    lines += ["    </triangles>", "   </mesh>"]
    return "\n".join(lines)


def _placement(parts, bed_mm: float):
    """The translation putting the parts' footprint mid-bed, bottom on z 0."""
    low = np.min([np.asarray(p.mesh.bounds[0]) for p in parts], axis=0)
    high = np.max([np.asarray(p.mesh.bounds[1]) for p in parts], axis=0)
    middle = (low + high) / 2
    return bed_mm / 2 - middle[0], bed_mm / 2 - middle[1], -low[2]


def write_bambu_3mf(path, parts, object_name: str, bed_mm: float = 256.0,
                    project_settings: dict | None = None):
    """
    Write ``parts`` as one object, each part on its own filament, and return
    the path written. ``project_settings`` -- from :func:`read_project_settings`
    -- makes it a Bambu Studio project, which is what keeps the filaments.
    """
    parts = list(parts)
    if not parts:
        raise ValueError("Nothing to write: the object has no parts.")
    for part in parts:
        if part.filament < 1:
            raise ValueError(f"{part.name}: filament slots count from 1.")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    seed = f"{object_name}:{len(parts)}"
    object_id = len(parts) + 1
    dx, dy, dz = _placement(parts, bed_mm)

    # -- the meshes, one object each --------------------------------------
    meshes = [f'<?xml version="1.0" encoding="UTF-8"?>\n'
              f'<model unit="millimeter" xml:lang="en-US" xmlns="{CORE}" '
              f'xmlns:BambuStudio="{BAMBU}" xmlns:p="{PRODUCTION}" '
              'requiredextensions="p">\n'
              ' <metadata name="BambuStudio:3mfVersion">1</metadata>\n'
              ' <resources>']
    for index, part in enumerate(parts, start=1):
        meshes.append(f'  <object id="{index}" '
                      f'p:UUID="{_uuid(f"{seed}:mesh:{index}")}" type="model">')
        meshes.append(_mesh_xml(part.mesh))
        meshes.append("  </object>")
    meshes.append(" </resources>\n <build/>\n</model>\n")

    # -- the object that gathers them ------------------------------------
    colours = "\n".join(
        f'   <base name={quoteattr(p.name)} displaycolor="{p.colour}"/>'
        for p in parts)
    components = "\n".join(
        f'    <component p:path="/{OBJECTS_PATH}" objectid="{i}" '
        f'p:UUID="{_uuid(f"{seed}:component:{i}")}" transform="{IDENTITY_3MF}"/>'
        for i in range(1, len(parts) + 1))
    model = (f'<?xml version="1.0" encoding="UTF-8"?>\n'
             f'<model unit="millimeter" xml:lang="en-US" xmlns="{CORE}" '
             f'xmlns:BambuStudio="{BAMBU}" xmlns:p="{PRODUCTION}" '
             'requiredextensions="p">\n'
             + (f' <metadata name="Application">{APPLICATION}</metadata>\n'
                if project_settings is not None else "")
             + ' <metadata name="BambuStudio:3mfVersion">1</metadata>\n'
             f' <metadata name="Title">{escape(object_name)}</metadata>\n'
             ' <resources>\n'
             f'  <basematerials id="{object_id + 1}">\n{colours}\n  </basematerials>\n'
             f'  <object id="{object_id}" p:UUID="{_uuid(f"{seed}:object")}" '
             'type="model">\n'
             f'   <components>\n{components}\n   </components>\n'
             '  </object>\n'
             ' </resources>\n'
             f' <build p:UUID="{_uuid(f"{seed}:build")}">\n'
             f'  <item objectid="{object_id}" p:UUID="{_uuid(f"{seed}:item")}" '
             f'transform="1 0 0 0 1 0 0 0 1 {dx:.6f} {dy:.6f} {dz:.6f}" '
             'printable="1"/>\n'
             ' </build>\n</model>\n')

    # -- what Bambu Studio keeps about each part -------------------------
    settings = ['<?xml version="1.0" encoding="UTF-8"?>', "<config>",
                f'  <object id="{object_id}">',
                f'    <metadata key="name" value={quoteattr(object_name)}/>',
                '    <metadata key="extruder" value="1"/>']
    for index, part in enumerate(parts, start=1):
        settings += [
            f'    <part id="{index}" subtype="normal_part">',
            f'      <metadata key="name" value={quoteattr(part.name)}/>',
            f'      <metadata key="matrix" value="{IDENTITY_4X4}"/>',
            f'      <metadata key="extruder" value="{part.filament}"/>',
            f'      <mesh_stat face_count="{len(part.mesh.faces)}" edges_fixed="0" '
            'degenerate_facets="0" facets_removed="0" facets_reversed="0" '
            'backwards_edges="0"/>',
            "    </part>"]
    settings += [
        "  </object>", "  <plate>",
        '    <metadata key="plater_id" value="1"/>',
        '    <metadata key="plater_name" value=""/>',
        '    <metadata key="locked" value="false"/>',
        "    <model_instance>",
        f'      <metadata key="object_id" value="{object_id}"/>',
        '      <metadata key="instance_id" value="0"/>',
        '      <metadata key="identify_id" value="1"/>',
        "    </model_instance>", "  </plate>", "  <assemble>",
        f'   <assemble_item object_id="{object_id}" instance_id="0" '
        f'transform="1 0 0 0 1 0 0 0 1 {dx:.6f} {dy:.6f} {dz:.6f}" offset="0 0 0" />',
        "  </assemble>", "</config>", ""]

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr("[Content_Types].xml", _CONTENT_TYPES)
        package.writestr("_rels/.rels", _rels("3D/3dmodel.model"))
        package.writestr("3D/3dmodel.model", model)
        package.writestr("3D/_rels/3dmodel.model.rels", _rels(OBJECTS_PATH))
        package.writestr(OBJECTS_PATH, "\n".join(meshes))
        package.writestr("Metadata/model_settings.config", "\n".join(settings))
        if project_settings is not None:
            package.writestr("Metadata/project_settings.config", json.dumps(
                _with_colours(project_settings, parts), indent=4))
    return path


__all__ = ["Part", "read_project_settings", "write_bambu_3mf"]
