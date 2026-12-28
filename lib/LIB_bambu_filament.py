"""
LIB_bambu_filament.py

Generic PLA in every filament slot of a Bambu Studio project's settings.

``everything.3mf`` borrows its printer and process from a project of the
user's, and would borrow that project's filaments too: whichever brands were
loaded when it was saved.  :func:`generic_pla` puts Bambu Studio's own Generic
PLA in their place, five of it: four colours are enough for any map, and the
border bar has the fifth.

The preset is read from the Bambu Studio on this computer, the one for the
project's printer, and written out whole, as Bambu Studio writes it: a preset's
name alone would leave the other filament's temperatures under it.

Pure (no Qt).
"""

import json
import os
from pathlib import Path

#: Four for the map and one for the bar.
SLOTS = 5
PRESET = "Generic PLA"
#: What a filament setting no preset names is, for a filament left alone.
DEFAULTS = {
    "close_optional_fan_first_x_layers": "1",
    "default_filament_colour": "",
    "enable_overhang_bridge_fan": "1",
    "enable_pressure_advance": "0",
    "filament_colour_type": "0",
    "filament_nozzle_map": "0",
    "first_x_layer_optional_fan_speed": "0",
    "first_x_layer_part_fan_speed": "0",
    "ironing_fan_speed": "-1",
    "min_temperature_when_ec": "-1",
    "optional_cooling_fan_speed": "70",
    "optional_fan_full_speed_layer": "0",
    "overhang_threshold_participating_cooling": "95%",
    "pre_start_fan_time": "0",
    "pressure_advance": "0.02",
}


def preset_folders() -> list:
    """Where Bambu Studio keeps its filament presets, the newest first: what
    it has downloaded, then what it was installed with."""
    roots = [Path(os.environ[name]) / rest for name, rest in (
        ("APPDATA", "BambuStudio/system"),
        ("ProgramFiles", "Bambu Studio/resources/profiles"))
        if os.environ.get(name)]
    home = Path.home()
    roots += [home / "Library/Application Support/BambuStudio/system",
              Path("/Applications/BambuStudio.app/Contents/Resources/profiles"),
              home / ".config/BambuStudio/system"]
    return [folder for root in roots
            if (folder := root / "BBL" / "filament").is_dir()]


def _resolved(folder: Path, name: str) -> dict:
    """A preset with all it inherits under it."""
    chain = []
    while name:
        if len(chain) > 20:
            raise ValueError(f"{name} inherits itself.")
        chain.append(json.loads(
            (folder / f"{name}.json").read_text(encoding="utf-8")))
        name = chain[-1].get("inherits")
    whole = {}
    for preset in reversed(chain):
        whole |= preset
    return whole


def find_preset(printer: str, folders=None) -> dict | None:
    """Generic PLA for ``printer`` (its ``printer_settings_id``), or None."""
    for folder in preset_folders() if folders is None else folders:
        for path in sorted(Path(folder).glob(f"{PRESET}*.json")):
            # Not Generic PLA Silk, nor Generic PLA-CF.
            if path.stem != PRESET and not path.stem.startswith(f"{PRESET} @"):
                continue
            try:
                preset = _resolved(Path(folder), path.stem)
            except (OSError, ValueError):
                continue
            if printer in preset.get("compatible_printers", ()):
                return preset
    return None


def _apart(a: str, b: str) -> int:
    return sum((int(a[i:i + 2], 16) - int(b[i:i + 2], 16)) ** 2
               for i in (1, 3, 5))


def _colours(held, spare, count: int) -> list:
    """The colours ``held``, made up to ``count`` with those of ``spare`` least
    like the ones there are."""
    colours = [c[:7] for c in held[:count]]
    spare = list(spare)
    while len(colours) < count:
        pick = max(spare, key=lambda s: min(
            (_apart(s, c) for c in colours), default=0))
        spare.remove(pick)
        colours.append(pick)
    return colours


def _flushing(matrix, had: int, count: int) -> list:
    """The purge volumes between ``had`` filaments, for ``count``: a pair with
    a new one in it is purged as much as the worst pair there was."""
    tables = len(matrix) // had ** 2
    out = []
    for t in range(tables):
        table = matrix[t * had ** 2:(t + 1) * had ** 2]
        most = max(table, key=float)
        if float(most) <= 0:
            most = "280"
        out += ["0" if a == b else table[a * had + b]
                if a < had and b < had else most
                for a in range(count) for b in range(count)]
    return out


def generic_pla(settings: dict, preset: dict, spare, count: int = SLOTS) -> dict:
    """``settings`` with ``count`` slots of ``preset`` for its filaments, the
    colours kept and made up to ``count`` from ``spare``."""
    had = len(settings["filament_colour"])
    colours = _colours(settings["filament_colour"], spare, count)
    variants = max(1, len(preset.get("filament_extruder_variant", [None])))
    out = dict(settings)
    for key, value in settings.items():
        if not isinstance(value, list) or not value:
            continue
        if isinstance(preset.get(key), list):
            out[key] = preset[key] * count
        elif key in DEFAULTS:
            out[key] = [DEFAULTS[key]] * count
        elif key.startswith("filament_"):
            # One to a filament, or one to each kind of nozzle it knows.
            each = 1 if len(value) == had else variants
            out[key] = value[:1] * count * each
    out |= {
        "filament_colour": colours,
        "filament_settings_id": [preset["name"]] * count,
        "filament_ids": [preset["filament_id"]] * count,
    }
    ends = {"different_settings_to_system", "inherits_group"}
    for key, value in (
            ("filament_multi_colour", colours),
            ("filament_self_index", [str(i + 1) for i in range(count)
                                     for _ in range(variants)]),
            ("filament_dev_value_count", [
                f"{name}:" + ",".join([str(len(preset.get(name, [0])))] * count)
                for name in (line.partition(":")[0] for line in
                             settings.get("filament_dev_value_count", ()))]),
            ("flush_volumes_matrix", _flushing(
                settings.get("flush_volumes_matrix", ()), had, count)),
            ("flush_volumes_vector",
             settings.get("flush_volumes_vector", ["140"])[:1] * 2 * count)):
        if key in settings:
            out[key] = value
    for key in ends & settings.keys():
        # The process's, each filament's, the printer's.
        if len(settings[key]) == had + 2:
            out[key] = [settings[key][0], *[""] * count, settings[key][-1]]
    return out


__all__ = ["SLOTS", "find_preset", "generic_pla", "preset_folders"]
