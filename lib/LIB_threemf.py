"""
LIB_threemf.py

Multi-part objects as a Bambu Studio 3MF: every part keeps its own filament,
so a model built of separate solids prints in several colours. One object on
one plate (:func:`write_bambu_3mf`), or as many as there are plates
(:func:`write_bambu_plates`).

The package copies the layout Bambu Studio itself saves, because that is what
it reads its per-part settings back from:

    [Content_Types].xml
    _rels/.rels                       -> 3D/3dmodel.model
    3D/3dmodel.model                  the objects: one component per part
    3D/_rels/3dmodel.model.rels       -> 3D/Objects/object_1.model, _2 ...
    3D/Objects/object_1.model         one object's parts' meshes
    Metadata/model_settings.config    each part's name and filament; the plates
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
import math
import os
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
OBJECTS_PATH = "3D/Objects/object_{}.model"
#: The gap Bambu Studio leaves between plates, as a share of a plate.
PLATE_GAP = 1 / 5
IDENTITY_3MF = "1 0 0 0 1 0 0 0 1 0 0 0"
IDENTITY_4X4 = "1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"

_CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
 <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
 <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
 <Default Extension="png" ContentType="image/png"/>
</Types>
"""


def _rels(targets) -> str:
    links = "".join(
        f' <Relationship Target="/{target}" Id="rel-{n}" Type="{MODEL_REL}"/>\n'
        for n, target in enumerate(targets, start=1))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/'
            '2006/relationships">\n'
            f'{links}</Relationships>\n')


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


@dataclass
class PlateObject:
    """One object, and how it lies on its plate: turned by ``-angle_deg``
    about z, then moved by ``shift`` (mm from the plate's near left corner)."""
    name: str
    parts: list                   #: ``Part`` each, in one frame
    angle_deg: float = 0.0
    shift: tuple = (0.0, 0.0, 0.0)


@dataclass
class Plate:
    """One print."""
    name: str
    objects: list                 #: ``PlateObject`` each


def plate_corners(count: int, bed) -> list:
    """Where Bambu Studio draws each of ``count`` plates: in rows, in as near
    a square as they make, a fifth of a plate apart, each row below the last."""
    root = math.sqrt(count)
    columns = round(root) + (1 if root > round(root) else 0)
    return [((i % columns) * bed[0] * (1 + PLATE_GAP),
             -(i // columns) * bed[1] * (1 + PLATE_GAP)) for i in range(count)]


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
    placed = PlateObject(object_name, parts, shift=_placement(parts, bed_mm))
    return write_bambu_plates(path, [Plate("", [placed])], object_name,
                              (bed_mm, bed_mm), project_settings)


def write_bambu_plates(path, plates, title: str, bed=(256.0, 256.0),
                       project_settings: dict | None = None):
    """
    Write ``plates`` as one file, each part on its own filament, and return
    the path written. Bambu Studio finds an object's plate by where it lies,
    so ``bed`` has to be the bed of the printer in ``project_settings``.
    """
    parts = [part for plate in plates for thing in plate.objects
             for part in thing.parts]
    if not parts or not all(o.parts for plate in plates for o in plate.objects):
        raise ValueError("Nothing to write: an object has no parts.")
    for part in parts:
        if part.filament < 1:
            raise ValueError(f"{part.name}: filament slots count from 1.")
    # Before anything is written: it may refuse.
    project = (None if project_settings is None
               else _with_colours(project_settings, parts))
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    seed = f"{title}:{len(parts)}"
    materials_id = len(parts) + sum(len(p.objects) for p in plates) + 1

    objects, items, about, plated, assembled, rels = [], [], [], [], [], []
    next_id = 1
    temporary = path.with_name(path.name + ".tmp")
    try:
        with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as package:
            package.writestr("[Content_Types].xml", _CONTENT_TYPES)
            package.writestr("_rels/.rels", _rels(["3D/3dmodel.model"]))
            corners = plate_corners(len(plates), bed)
            for number, (plate, corner) in enumerate(zip(plates, corners), 1):
                instances = []
                for thing in plate.objects:
                    ids = range(next_id, next_id + len(thing.parts))
                    object_id = next_id + len(thing.parts)
                    next_id = object_id + 1
                    rels.append(OBJECTS_PATH.format(len(rels) + 1))
                    package.writestr(rels[-1], _meshes_xml(thing, ids, seed))
                    transform = _transform(thing, corner)
                    objects.append(_object_xml(object_id, ids, rels[-1], seed))
                    items.append(
                        f'  <item objectid="{object_id}" '
                        f'p:UUID="{_uuid(f"{seed}:item:{object_id}")}" '
                        f'transform="{transform}" printable="1"/>')
                    about += _about_xml(thing, object_id, ids)
                    instances += [
                        "    <model_instance>",
                        f'      <metadata key="object_id" value="{object_id}"/>',
                        '      <metadata key="instance_id" value="0"/>',
                        f'      <metadata key="identify_id" value="{len(rels)}"/>',
                        "    </model_instance>"]
                    assembled.append(
                        f'   <assemble_item object_id="{object_id}" '
                        f'instance_id="0" transform="{transform}" '
                        'offset="0 0 0" />')
                plated += [
                    "  <plate>",
                    f'    <metadata key="plater_id" value="{number}"/>',
                    f'    <metadata key="plater_name" value={quoteattr(plate.name)}/>',
                    '    <metadata key="locked" value="false"/>',
                    *instances, "  </plate>"]
            package.writestr("3D/_rels/3dmodel.model.rels", _rels(rels))
            package.writestr("3D/3dmodel.model", _model_xml(
                title, parts, materials_id, objects, items, seed,
                bambu=project is not None))
            package.writestr("Metadata/model_settings.config", "\n".join([
                '<?xml version="1.0" encoding="UTF-8"?>', "<config>", *about,
                *plated, "  <assemble>", *assembled, "  </assemble>",
                "</config>", ""]))
            if project is not None:
                package.writestr("Metadata/project_settings.config",
                                 json.dumps(project, indent=4))
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def _transform(thing: PlateObject, corner) -> str:
    """The object's 3MF transform: row vectors, so the turn is transposed."""
    if thing.angle_deg:
        turn = math.radians(thing.angle_deg)
        cos, sin = f"{math.cos(turn):.9f}", f"{math.sin(turn):.9f}"
        minus = f"{-math.sin(turn):.9f}"
    else:
        cos, sin, minus = "1", "0", "0"
    x, y, z = thing.shift
    return (f"{cos} {minus} 0 {sin} {cos} 0 0 0 1 "
            f"{x + corner[0]:.6f} {y + corner[1]:.6f} {z:.6f}")


def _model_head() -> str:
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<model unit="millimeter" xml:lang="en-US" xmlns="{CORE}" '
            f'xmlns:BambuStudio="{BAMBU}" xmlns:p="{PRODUCTION}" '
            'requiredextensions="p">\n')


def _meshes_xml(thing: PlateObject, ids, seed: str) -> str:
    """The file of one object's meshes, each an object of its own."""
    lines = [_model_head()
             + ' <metadata name="BambuStudio:3mfVersion">1</metadata>\n'
             ' <resources>']
    for index, part in zip(ids, thing.parts):
        lines.append(f'  <object id="{index}" '
                     f'p:UUID="{_uuid(f"{seed}:mesh:{index}")}" type="model">')
        lines.append(_mesh_xml(part.mesh))
        lines.append("  </object>")
    lines.append(" </resources>\n <build/>\n</model>\n")
    return "\n".join(lines)


def _object_xml(object_id: int, ids, meshes: str, seed: str) -> str:
    """The object that gathers the parts ``ids`` out of the file ``meshes``."""
    components = "\n".join(
        f'    <component p:path="/{meshes}" objectid="{i}" '
        f'p:UUID="{_uuid(f"{seed}:component:{i}")}" transform="{IDENTITY_3MF}"/>'
        for i in ids)
    return (f'  <object id="{object_id}" '
            f'p:UUID="{_uuid(f"{seed}:object:{object_id}")}" type="model">\n'
            f'   <components>\n{components}\n   </components>\n'
            '  </object>')


def _model_xml(title, parts, materials_id, objects, items, seed,
               bambu: bool) -> str:
    colours = "\n".join(
        f'   <base name={quoteattr(p.name)} displaycolor="{p.colour}"/>'
        for p in parts)
    gathered, placed = "\n".join(objects), "\n".join(items)
    return (_model_head()
            + (f' <metadata name="Application">{APPLICATION}</metadata>\n'
               if bambu else "")
            + ' <metadata name="BambuStudio:3mfVersion">1</metadata>\n'
            f' <metadata name="Title">{escape(title)}</metadata>\n'
            ' <resources>\n'
            f'  <basematerials id="{materials_id}">\n{colours}\n'
            f'  </basematerials>\n{gathered}\n'
            ' </resources>\n'
            f' <build p:UUID="{_uuid(f"{seed}:build")}">\n{placed}\n'
            ' </build>\n</model>\n')


def _about_xml(thing: PlateObject, object_id: int, ids) -> list:
    """What Bambu Studio keeps about an object: each part's name, filament."""
    lines = [f'  <object id="{object_id}">',
             f'    <metadata key="name" value={quoteattr(thing.name)}/>',
             f'    <metadata key="extruder" value="{thing.parts[0].filament}"/>']
    for index, part in zip(ids, thing.parts):
        lines += [
            f'    <part id="{index}" subtype="normal_part">',
            f'      <metadata key="name" value={quoteattr(part.name)}/>',
            f'      <metadata key="matrix" value="{IDENTITY_4X4}"/>',
            f'      <metadata key="extruder" value="{part.filament}"/>',
            f'      <mesh_stat face_count="{len(part.mesh.faces)}" edges_fixed="0" '
            'degenerate_facets="0" facets_removed="0" facets_reversed="0" '
            'backwards_edges="0"/>',
            "    </part>"]
    return lines + ["  </object>"]


__all__ = ["Part", "Plate", "PlateObject", "plate_corners",
           "read_project_settings", "write_bambu_3mf", "write_bambu_plates"]
