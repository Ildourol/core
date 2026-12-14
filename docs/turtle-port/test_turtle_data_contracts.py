"""Protect selected numeric contracts between Turtle data and this core."""

import ast
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]


def read_enum(path, name):
    source = (ROOT / path).read_text(encoding="utf-8-sig")
    source = re.sub(r"/\*.*?\*/|//[^\n]*", "", source, flags=re.DOTALL)
    enum = re.search(rf"\benum\s+{name}\s*\{{([^}}]*)\}}", source)
    if enum is None:
        raise ValueError(f"Could not find enum {name} in {path}.")
    values = {}
    value = -1
    for member in enum[1].split(","):
        if not member.strip():
            continue
        symbol, separator, literal = member.partition("=")
        value = int(literal.strip(), 0) if separator else value + 1
        values[symbol.strip()] = value
    return values


def read_converter_mappings():
    source = (ROOT / "sql/turtle/tools/convert.py").read_text(encoding="utf-8-sig")
    mappings = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name) and target.id in {"TURTLE_COMMANDS", "TURTLE_CONDITIONS"}:
                mappings[target.id] = ast.literal_eval(node.value)
    return mappings


class TurtleDataContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mappings = read_converter_mappings()

    def assert_mapping(self, mapping, values, donor_id, symbol, world_id):
        self.assertEqual(self.mappings[mapping].get(donor_id), world_id, symbol)
        self.assertEqual(values[symbol], world_id, symbol)
        self.assertEqual([name for name, value in values.items() if value == world_id], [symbol])

    def test_take_money_keeps_clear_of_follow_escort(self):
        values = read_enum("src/game/Maps/ScriptCommands.h", "eScriptCommand")
        self.assertEqual(values["SCRIPT_COMMAND_FOLLOW_ESCORT"], 93)
        self.assert_mapping("TURTLE_COMMANDS", values, 93, "SCRIPT_COMMAND_TAKE_MONEY", 120)

    def test_turtle_conditions_keep_clear_of_area_explored(self):
        values = read_enum("src/game/Conditions.h", "ConditionType")
        self.assertEqual(values["CONDITION_AREA_EXPLORED"], 59)
        for donor_id, symbol, world_id in (
            (59, "CONDITION_BG_EVENT_ACTIVE", 120),
            (60, "CONDITION_STAND_STATE", 121),
            (61, "CONDITION_LUNATIC", 122),
        ):
            with self.subTest(condition=symbol):
                self.assert_mapping("TURTLE_CONDITIONS", values, donor_id, symbol, world_id)

    def test_turtle_race_ids_match_the_client(self):
        path = "src/game/SharedDefines.h"
        values = read_enum(path, "Races")
        self.assertEqual([name for name, value in values.items() if value == 9], ["RACE_GOBLIN"])
        self.assertEqual([name for name, value in values.items() if value == 10], ["RACE_HIGH_ELF"])
        source = (ROOT / path).read_text(encoding="utf-8-sig")
        self.assertRegex(source, r"(?m)^\s*#define\s+MAX_RACES\s+11\b")


if __name__ == "__main__":
    unittest.main()
