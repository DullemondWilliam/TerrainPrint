"""
test_bambu_filament.py

``lib.LIB_bambu_filament`` -- Generic PLA in the filament slots of the settings
``everything.3mf`` borrows.
"""

import json

import pytest

from lib import LIB_bambu_filament as BF
from lib import LIB_print_all as PA
from lib.LIB_print_plates import EverythingPrint

P1S = "Bambu Lab P1S 0.4 nozzle"
SPARE = ["#C0392B", "#2E86C1", "#F1C40F"]
#: Two filaments, the first with settings for two kinds of nozzle.
SETTINGS = {
    "printer_settings_id": P1S,
    "filament_colour": ["#057748", "#FFF144"],
    "filament_multi_colour": ["#057748", "#FFF144"],
    "filament_settings_id": ["eSUN PLA+", "Matte"],
    "filament_ids": ["GFL03", "GFA01"],
    "filament_self_index": ["1", "1", "2"],
    "filament_extruder_variant": ["Standard", "High Flow", "Standard"],
    "filament_z_hop": ["nil", "nil", "nil"],
    "filament_is_mixed": ["0", "0"],
    "filament_drying": ["1", "2", "1"],
    "filament_dev_value_count": ["filament_drying:2,1", "filament_other:1,1"],
    "nozzle_temperature": ["230", "235", "215"],
    "pressure_advance": ["0.05", "0.03"],
    "flush_volumes_matrix": ["0", "100", "300", "0"],
    "flush_volumes_vector": ["140"] * 4,
    "different_settings_to_system": ["speed", "a", "b", "printer"],
    "machine_max_speed_x": ["500", "500"],
    "layer_height": "0.2",
}


@pytest.fixture
def folder(tmp_path):
    def preset(name, **values):
        (tmp_path / f"{name}.json").write_text(
            json.dumps({"name": name, **values}), encoding="utf-8")

    preset("base", nozzle_temperature=["200"], filament_vendor=["Generic"],
           filament_extruder_variant=["Standard"], filament_drying=["1", "2"],
           filament_id="GFL99")
    preset("Generic PLA", inherits="base", nozzle_temperature=["220"],
           compatible_printers=["Bambu Lab X1 0.4 nozzle", P1S])
    preset("Generic PLA @BBL A1", inherits="base",
           compatible_printers=["Bambu Lab A1 0.4 nozzle"])
    preset("Generic PLA Silk", inherits="base", compatible_printers=[P1S, "Silk"])
    preset("Generic PLA @broken", inherits="nowhere",
           compatible_printers=["Broken"])
    return tmp_path


class TestFindPreset:
    def test_the_one_for_the_printer_with_all_it_inherits(self, folder):
        found = BF.find_preset(P1S, [folder])
        assert found["name"] == "Generic PLA"
        assert found["nozzle_temperature"] == ["220"]
        assert found["filament_vendor"] == ["Generic"]
        assert BF.find_preset("Bambu Lab A1 0.4 nozzle", [folder])["name"] \
            == "Generic PLA @BBL A1"

    @pytest.mark.parametrize("printer", ["Silk", "Broken", "Another", None])
    def test_none_for_it(self, folder, printer):
        assert BF.find_preset(printer, [folder]) is None

    def test_no_bambu_studio(self):
        assert BF.find_preset(P1S, []) is None


class TestGenericPla:
    @pytest.fixture
    def made(self, folder):
        return BF.generic_pla(SETTINGS, BF.find_preset(P1S, [folder]), SPARE)

    def test_five_of_it(self, made):
        assert made["filament_settings_id"] == ["Generic PLA"] * 5
        assert made["filament_ids"] == ["GFL99"] * 5
        assert made["nozzle_temperature"] == ["220"] * 5
        assert made["filament_self_index"] == list("12345")

    def test_nothing_of_the_old_ones_is_left(self, made):
        assert made["pressure_advance"] == ["0.02"] * 5
        assert made["filament_is_mixed"] == ["0"] * 5
        assert made["filament_z_hop"] == ["nil"] * 5
        assert made["different_settings_to_system"] \
            == ["speed", "", "", "", "", "", "printer"]

    def test_lists_of_a_length_of_their_own(self, made):
        assert made["filament_drying"] == ["1", "2"] * 5
        assert made["filament_dev_value_count"] \
            == ["filament_drying:2,2,2,2,2", "filament_other:1,1,1,1,1"]

    def test_the_colours_are_kept_and_made_up(self, made):
        colours = made["filament_colour"]
        assert colours[:2] == SETTINGS["filament_colour"]
        assert sorted(colours[2:]) == sorted(SPARE)
        assert made["filament_multi_colour"] == colours
        # The yellow, near one there is, comes last.
        assert colours[-1] == "#F1C40F"

    def test_purging(self, made):
        matrix = made["flush_volumes_matrix"]
        assert len(matrix) == 25 and matrix[::6] == ["0"] * 5
        assert matrix[1] == "100" and matrix[5] == "300" and matrix[2] == "300"
        assert made["flush_volumes_vector"] == ["140"] * 10

    def test_the_printer_and_process_are_left(self, made):
        assert made["machine_max_speed_x"] == ["500", "500"]
        assert made["layer_height"] == "0.2"
        assert made.keys() == SETTINGS.keys()
        assert SETTINGS["filament_ids"] == ["GFL03", "GFA01"]


@pytest.mark.parametrize("there", [True, False])
def test_process_all_uses_it_where_there_is_one(folder, monkeypatch, there):
    given = {}

    def write(path, *_, project_settings, **__):
        given.update(project_settings)
        return EverythingPrint(path)

    monkeypatch.setattr(PA, "write_everything", write)
    monkeypatch.setattr(PA, "find_preset", lambda printer: BF.find_preset(
        printer, [folder] if there else []))
    terrain = type("T", (), {"mpm": 1.0, "bed_margin_mm": 10.0})
    done = PA._write_everything(folder, "Map", {}, {}, [], None, None, terrain,
                                SETTINGS, "")
    assert done.generic is there and not done.error
    assert len(given["filament_colour"]) == (5 if there else 2)
