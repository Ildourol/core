"""Unit tests for migration_index.schema (DDL parsing, catalog, key refinement)."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import time
import unittest

from migration_index.config import Config
from migration_index.schema import (
    SchemaState,
    build_schema_catalog,
    load_schema_catalog,
)


def _col(name: str, type_: str = "int", nullable: bool = False) -> dict:
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": None,
        "auto_increment": False,
    }


def _table(name: str, columns: list[dict], pk: list[str], *, unique: list | None = None,
           keys: list | None = None, fks: list | None = None, source: str = "baseline") -> dict:
    return {
        "name": name,
        "columns": columns,
        "primary_key": pk,
        "unique_keys": unique or [],
        "keys": keys or [],
        "foreign_keys": fks or [],
        "source": source,
    }


def _sample_catalog() -> dict:
    return {
        "world": {
            "t": _table(
                "t",
                [_col("id"), _col("k", "varchar(10)"), _col("v", "int", True)],
                ["id"],
                unique=[{"name": "uk_k", "columns": ["k"]}],
            ),
            "comp": _table(
                "comp",
                [_col("a"), _col("b"), _col("v", "int", True)],
                ["a", "b"],
            ),
            "nk": _table("nk", [_col("entry")], []),
            "CaseTable": _table("CaseTable", [_col("ID"), _col("Value", "int", True)], ["ID"]),
            "nopk_unique": _table(
                "nopk_unique",
                [_col("u"), _col("payload")],
                [],
                unique=[{"name": "uk_u", "columns": ["u"]}],
            ),
        },
        "characters": {
            "t": _table("t", [_col("guid")], ["guid"]),
        },
    }


def _num(n: int | str) -> dict:
    return {
        "kind": "literal",
        "value_type": "number",
        "value": str(n),
        "raw": str(n),
        "ref": None,
    }


def _str(s: str) -> dict:
    return {
        "kind": "literal",
        "value_type": "string",
        "value": s,
        "raw": "'" + s + "'",
        "ref": None,
    }


def _null() -> dict:
    return {"kind": "null", "value_type": "null", "value": None, "raw": "NULL", "ref": None}


def _expr(raw: str = "NOW()") -> dict:
    return {
        "kind": "expression",
        "value_type": None,
        "value": None,
        "raw": raw,
        "ref": raw.split("(", 1)[0],
    }


def _eq(col: str, value: dict) -> dict:
    return {"type": "comparison", "column": col, "operator": "=", "value": value}


def _cmp(col: str, op: str, value: dict) -> dict:
    return {"type": "comparison", "column": col, "operator": op, "value": value}


def _and(*items: dict) -> dict:
    return {"type": "and", "items": list(items)}


def _or(*items: dict) -> dict:
    return {"type": "or", "items": list(items)}


def _in(col, values: list) -> dict:
    return {"type": "in", "column": col, "values": values}


def _update_op(table: str, where=None, *, database: str = "world", raw: str | None = None,
               target_database: str | None = None, selector_type: str = "predicate",
               flags: list | None = None, selector_extra: dict | None = None) -> dict:
    selector = {"type": selector_type, "table": table, "where": where, "raw": raw}
    if selector_extra:
        selector.update(selector_extra)
    op = {
        "id": "op_test",
        "kind": "update",
        "database": database,
        "stream": database,
        "table": table,
        "selector": selector,
        "insert": None,
        "flags": flags or [],
        "diagnostics": [],
    }
    if target_database is not None:
        op["target_database"] = target_database
    return op


class DDLParserBaselineTests(unittest.TestCase):
    def test_create_table_parser_handles_comments_backticks_and_constraints(self) -> None:
        sql = """
        -- leading comment
        CREATE TABLE IF NOT EXISTS `weird` (
          `id` int(11) unsigned NOT NULL AUTO_INCREMENT COMMENT 'semi;colon, quote ''x''',
          `name` varchar(12) NOT NULL DEFAULT 'a,b' COLLATE utf8mb4_bin,
          `kind` enum('a','b') DEFAULT NULL,
          `score` decimal(10,2) DEFAULT -1.5,
          `created` timestamp DEFAULT current_timestamp() ON UPDATE current_timestamp(),
          PRIMARY KEY (`id`, `name`),
          UNIQUE KEY `uk_kind` (`kind`),
          KEY `idx_score` (`score`, `name`),
          CONSTRAINT `fk_other` FOREIGN KEY (`id`) REFERENCES `other` (`id`) ON DELETE CASCADE,
          CHECK (`score` > 0)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='table; comment';
        INSERT INTO `weird` VALUES (1, 'x');
        """
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".migration-index-fixture").write_text("", encoding="utf-8")
            (root / "sql").mkdir()
            (root / "sql" / "world.sql").write_text(sql, encoding="utf-8")
            cfg = Config(
                repo_root=root,
                fixture_mode=True,
                world_schema_archive_glob="",
                baseline_schema_files={"world": "sql/world.sql"},
                schema_catalog_rel="gen/schema_catalog.json",
            )
            cat = build_schema_catalog(cfg)
        self.assertEqual(len(cat["world"]), 1)
        table = cat["world"]["weird"]
        self.assertEqual(table["name"], "weird")
        self.assertEqual([c["name"] for c in table["columns"]], ["id", "name", "kind", "score", "created"])
        by_name = {c["name"]: c for c in table["columns"]}
        self.assertEqual(by_name["id"]["type"], "int(11) unsigned")
        self.assertFalse(by_name["id"]["nullable"])
        self.assertTrue(by_name["id"]["auto_increment"])
        self.assertEqual(by_name["id"]["default"], None)
        self.assertEqual(by_name["name"]["default"], "'a,b'")
        self.assertEqual(by_name["name"]["type"], "varchar(12)")
        self.assertTrue(by_name["kind"]["nullable"])
        self.assertEqual(by_name["kind"]["default"], "NULL")
        self.assertEqual(by_name["kind"]["type"], "enum('a','b')")
        self.assertEqual(by_name["score"]["default"], "-1.5")
        self.assertEqual(by_name["created"]["default"], "current_timestamp()")
        self.assertEqual(table["primary_key"], ["id", "name"])
        self.assertEqual(table["unique_keys"], [{"name": "uk_kind", "columns": ["kind"]}])
        self.assertEqual(table["keys"], [{"name": "idx_score", "columns": ["score", "name"]}])
        self.assertEqual(
            table["foreign_keys"],
            [{"name": "fk_other", "columns": ["id"], "ref_table": "other", "ref_columns": ["id"]}],
        )
        self.assertEqual(table["source"], "baseline")

    def test_inline_column_keys_and_quoted_identifier_escapes(self) -> None:
        sql = """
        CREATE TABLE `inline``tbl` (
          `code` varchar(8) NOT NULL PRIMARY KEY,
          val int DEFAULT 0 UNIQUE KEY,
          parent int REFERENCES parent(id)
        ) ENGINE=MyISAM;
        """
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".migration-index-fixture").write_text("", encoding="utf-8")
            (root / "sql").mkdir()
            (root / "sql" / "logs.sql").write_text(sql, encoding="utf-8")
            cfg = Config(
                repo_root=root,
                fixture_mode=True,
                world_schema_archive_glob="",
                baseline_schema_files={"logs": "sql/logs.sql"},
                schema_catalog_rel="gen/schema_catalog.json",
            )
            cat = build_schema_catalog(cfg)
        table = cat["logs"]["inline`tbl"]
        self.assertEqual(table["primary_key"], ["code"])
        self.assertEqual(table["unique_keys"], [{"name": "val", "columns": ["val"]}])
        self.assertEqual(
            table["foreign_keys"],
            [{"name": None, "columns": ["parent"], "ref_table": "parent", "ref_columns": ["id"]}],
        )

    def test_fixture_baseline_files_and_missing_baselines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".migration-index-fixture").write_text("", encoding="utf-8")
            (root / "sql").mkdir()
            (root / "sql" / "characters.sql").write_text(
                "CREATE TABLE `chars` (`guid` int NOT NULL, PRIMARY KEY (`guid`));\n"
                "INSERT INTO `chars` VALUES (1);\n",
                encoding="utf-8",
            )
            cfg = Config(
                repo_root=root,
                fixture_mode=True,
                world_schema_archive_glob="",
                baseline_schema_files={
                    "characters": "sql/characters.sql",
                    "logon": "sql/missing_logon.sql",
                    "logs": "sql/missing_logs.sql",
                },
                schema_catalog_rel="gen/schema_catalog.json",
            )
            cat = build_schema_catalog(cfg)
            self.assertEqual(list(cat["characters"]), ["chars"])
            self.assertEqual(cat["logon"], {})
            self.assertEqual(cat["logs"], {})
            missing = [w for w in cfg.warnings if "baseline_schema_missing" in w]
            self.assertEqual(len(missing), 2)
            # load/rebuild writes atomically under the configured temp path.
            loaded = load_schema_catalog(cfg, rebuild=True)
            catalog_path = cfg.schema_catalog_path
            self.assertTrue(catalog_path.is_file())
            self.assertEqual(loaded, cat)
            disk = json.loads(catalog_path.read_text(encoding="utf-8"))
            self.assertEqual(disk, cat)
            self.assertNotIn("\r", catalog_path.read_text(encoding="utf-8"))

    def test_real_baseline_extraction_is_fast_and_read_only(self) -> None:
        repo_root = Path(__file__).resolve().parents[4]
        archive_exists = bool(list((repo_root / "sql/turtle").glob("world_full_*.7z")))
        cfg = Config(repo_root=repo_root)
        started = time.perf_counter()
        cat = build_schema_catalog(cfg)
        elapsed = time.perf_counter() - started
        self.assertGreaterEqual(len(cat["characters"]), 50)
        self.assertGreaterEqual(len(cat["logon"]), 10)
        self.assertGreaterEqual(len(cat["logs"]), 14)
        self.assertIn("characters", cat["characters"])
        self.assertEqual(cat["characters"]["characters"]["primary_key"], ["guid"])
        if archive_exists:
            self.assertGreaterEqual(len(cat["world"]), 220)
            self.assertIn("ai_boss_stand", cat["world"])
            self.assertEqual(
                cat["world"]["ai_boss_stand"]["primary_key"],
                ["map", "boss_entry", "anchor", "role", "window_spell", "side", "seq"],
            )
            # Real extraction should not take anywhere near a minute.
            self.assertLess(elapsed, 30.0)


class ResolveKeyAndRefineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.state = SchemaState.from_catalog(_sample_catalog())

    def refine(self, op: dict, *, state: SchemaState | None = None) -> dict:
        (state or self.state).refine_operation(op)
        return op["selector"]

    def test_resolve_key_primary_unique_case_and_ambiguity(self) -> None:
        key = self.state.resolve_key("world", "t")
        self.assertEqual(key["table"], "t")
        self.assertEqual(key["key_kind"], "primary")
        self.assertEqual(key["key_columns"], ["id"])
        # exact spelling then unambiguous case-insensitive
        self.assertEqual(self.state.resolve_key("world", "T")["table"], "t")
        self.assertEqual(self.state.resolve_key("world", "casetable")["columns"], ["ID"])
        unique = self.state.resolve_key("world", "nopk_unique")
        self.assertEqual(unique["key_kind"], "unique")
        self.assertEqual(unique["columns"], ["u"])
        self.assertIsNone(self.state.resolve_key("world", "nk"))
        self.assertIsNone(self.state.resolve_key("world", "missing"))

        # Ambiguous case-insensitive table names are not guessed.
        amb = SchemaState.from_catalog(
            {
                "world": {
                    "Foo": _table("Foo", [_col("id")], ["id"]),
                    "foo": _table("foo", [_col("id")], ["id"]),
                }
            }
        )
        self.assertIsNotNone(amb.resolve_key("world", "Foo"))
        self.assertIsNotNone(amb.resolve_key("world", "foo"))
        self.assertIsNone(amb.resolve_key("world", "FOO"))

    def test_exact_single_and_composite_and_extra_nonkey(self) -> None:
        sel = self.refine(
            _update_op("t", _eq("id", _num(5)), raw="id = 5")
        )
        self.assertEqual(sel["type"], "exact_single_key")
        self.assertEqual(sel["key_columns"], ["id"])
        self.assertEqual(sel["key_values"][0]["value"], "5")
        self.assertEqual(sel["evidence"], "schema")
        self.assertEqual(sel["key_kind"], "primary")

        # Extra non-key equality still identifies one primary-key row.
        sel = self.refine(
            _update_op("t", _and(_eq("id", _num(5)), _eq("v", _num(9))), raw="id=5 AND v=9")
        )
        self.assertEqual(sel["type"], "exact_single_key")
        self.assertEqual(sel["key_values"][0]["value"], "5")

        # Unique key equality is schema-backed too.
        sel = self.refine(
            _update_op("t", _eq("k", _str("abc")), raw="k='abc'")
        )
        self.assertEqual(sel["type"], "exact_single_key")
        self.assertEqual(sel["key_kind"], "unique")
        self.assertEqual(sel["key_values"][0]["value"], "abc")

        # Composite keys follow schema order, not WHERE order.
        sel = self.refine(
            _update_op("comp", _and(_eq("b", _num(2)), _eq("a", _num(1))), raw="b=2 AND a=1")
        )
        self.assertEqual(sel["type"], "exact_composite_key")
        self.assertEqual(sel["key_columns"], ["a", "b"])
        self.assertEqual([v["value"] for v in sel["key_values"]], ["1", "2"])

        # Partial composite key is NOT exact.
        sel = self.refine(_update_op("comp", _eq("a", _num(1)), raw="a=1"))
        self.assertEqual(sel["type"], "predicate")
        self.assertEqual(sel["evidence"], "where")
        self.assertEqual(sel["equality_columns"], ["a"])

        # Case-insensitive column resolution keeps schema key spelling.
        op = _update_op("T", _eq("ID", _num(7)), raw="ID=7")
        sel = self.refine(op)
        self.assertEqual(sel["type"], "exact_single_key")
        self.assertEqual(sel["key_columns"], ["id"])
        self.assertEqual(op["schema_key_evidence"]["raw_key_columns"], ["ID"])

    def test_null_is_not_exact_literal_key(self) -> None:
        op = _update_op(
            "t",
            {"type": "is_null", "column": "id"},
            raw="id IS NULL",
        )
        sel = self.refine(op)
        self.assertEqual(sel["type"], "predicate")
        self.assertEqual(op["schema_key_evidence"]["reason"], "null_predicate_not_exact")
        # NULL literal equality also must not become exact.
        sel2 = self.refine(_update_op("t", _eq("id", _null()), raw="id = NULL"))
        self.assertEqual(sel2["type"], "predicate")

    def test_finite_in_key_set_bounded_and_truncated(self) -> None:
        sel = self.refine(_update_op("t", _in("id", [_num(1), _num(2), _num(3)]), raw="id IN (1,2,3)"))
        self.assertEqual(sel["type"], "finite_key_set")
        self.assertEqual(sel["key_columns"], ["id"])
        self.assertEqual([[v["value"] for v in vs] for vs in sel["value_sets"]], [["1"], ["2"], ["3"]])
        self.assertFalse(sel["truncated"])
        self.assertEqual(sel["original_count"], 3)

        # Bound and truncation via configured limit.
        bounded_state = SchemaState.from_catalog(_sample_catalog(), max_in_values=2)
        op = _update_op("t", _in("id", [_num(1), _num(2), _num(3)]), raw="id IN (1,2,3)")
        bounded_state.refine_operation(op)
        sel = op["selector"]
        self.assertEqual(sel["type"], "finite_key_set")
        self.assertEqual(len(sel["value_sets"]), 2)
        self.assertTrue(sel["truncated"])
        self.assertEqual(sel["original_count"], 3)

        # Parser-truncated IN retains bounded finite set with truncated flag.
        op_trunc = _update_op(
            "t",
            {
                "type": "in",
                "column": "id",
                "values": [_num(1)],
                "truncated": True,
                "original_count": 500,
            },
            raw="id IN (...)",
        )
        bounded_state.refine_operation(op_trunc)
        sel_t = op_trunc["selector"]
        self.assertEqual(sel_t["type"], "finite_key_set")
        self.assertTrue(sel_t["truncated"])
        self.assertEqual(sel_t["original_count"], 500)

        # Composite cartesian IN and tuple IN.
        sel = self.refine(
            _update_op(
                "comp",
                _and(_in("a", [_num(1), _num(2)]), _in("b", [_num(3), _num(4)])),
                raw="a IN (1,2) AND b IN (3,4)",
            )
        )
        self.assertEqual(sel["type"], "finite_key_set")
        self.assertEqual(sel["key_columns"], ["a", "b"])
        self.assertEqual(
            [[v["value"] for v in vs] for vs in sel["value_sets"]],
            [["1", "3"], ["1", "4"], ["2", "3"], ["2", "4"]],
        )
        tuple_where = {
            "type": "in",
            "column": ["b", "a"],
            "tuple_values": [[_num(4), _num(2)], [_num(3), _num(1)]],
        }
        sel = self.refine(_update_op("comp", tuple_where, raw="(b,a) IN ((4,2),(3,1))"))
        self.assertEqual(sel["type"], "finite_key_set")
        self.assertEqual(
            [[v["value"] for v in vs] for vs in sel["value_sets"]],
            [["2", "4"], ["1", "3"]],
        )

        # Non-literal or NULL IN values do not prove a finite literal key set.
        sel = self.refine(_update_op("t", _in("id", [_num(1), _null()]), raw="id IN (1,NULL)"))
        self.assertEqual(sel["type"], "predicate")
        sel = self.refine(_update_op("t", _in("id", [_num(1), _expr()]), raw="id IN (1,NOW())"))
        self.assertEqual(sel["type"], "predicate")

    def test_range_predicate_all_rows_derived_and_fallbacks(self) -> None:
        sel = self.refine(_update_op("t", _cmp("id", ">", _num(10)), raw="id > 10"))
        self.assertEqual(sel["type"], "range")
        self.assertEqual(sel["key_columns"], ["id"])
        self.assertEqual(sel["predicate_raw"], "id > 10")
        sel = self.refine(
            _update_op("t", {"type": "between", "column": "id", "low": _num(1), "high": _num(9)}, raw="id BETWEEN 1 AND 9")
        )
        self.assertEqual(sel["type"], "range")

        # Range on a non-key column is only a predicate.
        sel = self.refine(_update_op("t", _cmp("v", ">", _num(10)), raw="v > 10"))
        self.assertEqual(sel["type"], "predicate")

        # No WHERE clause => all_rows.
        sel = self.refine(_update_op("t", None, selector_type="all_rows"))
        self.assertEqual(sel["type"], "all_rows")

        # OR is not an AND equality.
        sel = self.refine(
            _update_op("t", _or(_eq("id", _num(1)), _eq("id", _num(2))), raw="id=1 OR id=2")
        )
        self.assertEqual(sel["type"], "predicate")

        # Join/multi-table and subquery selectors stay derived.
        sel = self.refine(
            _update_op("t", _eq("id", _num(1)), flags=["multi_table"], raw="join")
        )
        self.assertEqual(sel["type"], "join_derived")
        sel = self.refine(
            _update_op(
                "t",
                {
                    "type": "in",
                    "column": "id",
                    "values": {"subquery": True, "raw": "SELECT id FROM other"},
                },
                raw="id IN (SELECT id FROM other)",
            )
        )
        self.assertEqual(sel["type"], "subquery_derived")

        # Defensive raw WHERE SQL parser fallback.
        sel = self.refine(
            _update_op(
                "t",
                None,
                raw="WHERE id = 7 AND v = 3",
                selector_extra={"where": None},
            )
        )
        self.assertEqual(sel["type"], "exact_single_key")
        self.assertEqual(sel["key_values"][0]["value"], "7")

        # Structured parser equality_columns/in_values fallback without AST.
        pod = _update_op("t", None, raw="id IN (1,2)")
        pod["selector"] = {
            "type": "predicate",
            "table": "t",
            "where": None,
            "raw": "id IN (1,2)",
            "equality_columns": [],
            "in_values": {"id": [_num(1), _num(2)]},
            "columns": ["id"],
        }
        sel = self.refine(pod)
        self.assertEqual(sel["type"], "finite_key_set")
        self.assertEqual([v["value"] for v in sel["value_sets"][0]], ["1"])

        eq_only = _update_op("t", None, raw="id=4")
        eq_only["selector"] = {
            "type": "predicate",
            "table": "t",
            "where": None,
            "raw": "id=4",
            "equality_columns": {"id": _num(4)},
            "in_values": {},
            "columns": ["id"],
        }
        sel = self.refine(eq_only)
        self.assertEqual(sel["type"], "exact_single_key")
        self.assertEqual(sel["key_values"][0]["value"], "4")

    def test_never_infers_key_from_column_name_without_schema(self) -> None:
        # Table has column named entry/id but no schema key and not in schema.
        op = _update_op("nk", _eq("entry", _num(1)), raw="entry=1")
        sel = self.refine(op)
        self.assertEqual(sel["type"], "predicate")
        self.assertIsNone(op["schema_key_evidence"]["key_columns"] or None)

        missing = _update_op("no_such_table", _eq("id", _num(1)), raw="id=1")
        sel = self.refine(missing)
        self.assertEqual(sel["type"], "predicate")
        self.assertEqual(sel["evidence"], "where")
        self.assertTrue(any(d["code"] == "schema_table_missing" for d in missing["diagnostics"]))
        self.assertEqual(missing["schema_key_evidence"]["resolved"], False)

    def test_cross_database_isolation_and_target_database(self) -> None:
        # Same table name "t" has different keys in world and characters.
        op_world = _update_op("t", _eq("id", _num(1)), raw="id=1")
        sel = self.refine(op_world)
        self.assertEqual(sel["type"], "exact_single_key")
        self.assertEqual(sel["key_columns"], ["id"])

        op_char = {
            "kind": "update",
            "database": "world",
            "stream": "world",
            "target_database": "characters",
            "table": "t",
            "selector": {"type": "predicate", "where": _eq("guid", _num(2)), "raw": "guid=2"},
            "diagnostics": [],
        }
        sel = self.refine(op_char)
        self.assertEqual(sel["type"], "exact_single_key")
        self.assertEqual(sel["key_columns"], ["guid"])
        # Target database wins; world key id must not be conflated.
        op_char_wrong = {
            "kind": "update",
            "database": "world",
            "stream": "world",
            "target_database": "characters",
            "table": "t",
            "selector": {"type": "predicate", "where": _eq("id", _num(2)), "raw": "id=2"},
            "diagnostics": [],
        }
        sel = self.refine(op_char_wrong)
        self.assertEqual(sel["type"], "predicate")
        self.assertEqual(op_char_wrong["schema_key_evidence"]["database"], "characters")

    def test_selector_evidence_idempotence(self) -> None:
        op = _update_op("t", _eq("id", _num(1)), raw="id=1")
        self.refine(op)
        first = json.dumps(op["selector"], sort_keys=True)
        evidence_first = json.dumps(op["schema_key_evidence"], sort_keys=True)
        self.refine(op)
        self.assertEqual(json.dumps(op["selector"], sort_keys=True), first)
        self.assertEqual(json.dumps(op["schema_key_evidence"], sort_keys=True), evidence_first)


class InsertRefinementTests(unittest.TestCase):
    def setUp(self) -> None:
        self.state = SchemaState.from_catalog(_sample_catalog())

    def _insert(self, table: str, columns, rows, **insert_extra) -> dict:
        insert = {
            "columns": columns,
            "rows": rows,
            "row_count": len(rows),
            "rows_truncated": False,
            "mode": "values",
            "ignore": False,
            "replace": False,
            "on_duplicate_key_update": None,
            "select_raw": None,
        }
        insert.update(insert_extra)
        return {
            "kind": "insert",
            "database": "world",
            "stream": "world",
            "table": table,
            "selector": {"type": "unknown"},
            "insert": insert,
            "diagnostics": [],
        }

    def test_insert_single_multi_and_composite_row_keys(self) -> None:
        op = self._insert("t", ["id", "k", "v"], [[_num(1), _str("a"), _num(9)]])
        self.state.refine_operation(op)
        self.assertEqual(op["selector"]["type"], "exact_single_key")
        self.assertEqual(op["selector"]["key_columns"], ["id"])
        self.assertEqual(op["selector"]["key_values"][0]["value"], "1")
        self.assertEqual(op["insert"]["key_columns"], ["id"])
        self.assertEqual([[v["value"] for v in r] for r in op["row_keys"]], [["1"]])
        self.assertEqual(op["schema_key_evidence"]["evidence"], "schema")

        op = self._insert("t", ["id", "k"], [[_num(1), _str("a")], [_num(2), _str("b")]])
        self.state.refine_operation(op)
        self.assertEqual(op["selector"]["type"], "finite_key_set")
        self.assertEqual(
            [[v["value"] for v in r] for r in op["selector"]["value_sets"]],
            [["1"], ["2"]],
        )
        self.assertEqual(op["selector"]["original_count"], 2)
        self.assertFalse(op["selector"]["truncated"])
        self.assertEqual(op["schema_key_evidence"]["status"], "finite_key_set")

        # Composite key ordering follows schema (columns listed reversed).
        op = self._insert(
            "comp",
            ["b", "a"],
            [[_num(2), _num(1)], [_num(4), _num(3)]],
        )
        self.state.refine_operation(op)
        self.assertEqual(op["selector"]["type"], "finite_key_set")
        self.assertEqual(op["selector"]["key_columns"], ["a", "b"])
        self.assertEqual(
            [[v["value"] for v in r] for r in op["selector"]["value_sets"]],
            [["1", "2"], ["3", "4"]],
        )
        self.assertEqual(op["insert"]["key_columns"], ["a", "b"])

        # Case-insensitive insert column resolution.
        op = self._insert("t", ["ID", "K"], [[_num(9), _str("z")]])
        self.state.refine_operation(op)
        self.assertEqual(op["selector"]["type"], "exact_single_key")
        self.assertEqual(op["selector"]["key_columns"], ["id"])

    def test_insert_missing_key_cols_truncated_and_insert_select(self) -> None:
        op = self._insert("t", ["k"], [[_str("a")]])
        self.state.refine_operation(op)
        self.assertEqual(op["selector"]["type"], "unknown")
        self.assertEqual(op["selector"]["reason"], "insert_key_columns_missing")
        self.assertTrue(any(d["code"] == "insert_key_columns_missing" for d in op["diagnostics"]))
        self.assertEqual(op["row_keys"], [])

        op = self._insert(
            "t",
            ["id", "k"],
            [[_num(1), _str("a")]],
            row_count=5,
            rows_truncated=True,
        )
        self.state.refine_operation(op)
        self.assertEqual(op["selector"]["type"], "unknown")
        self.assertEqual(op["selector"]["reason"], "insert_rows_truncated")
        self.assertTrue(any(d["code"] == "insert_rows_truncated" for d in op["diagnostics"]))

        op = self._insert("t", ["id", "k"], [[_num(1), _str("a")]], row_count=3)
        self.state.refine_operation(op)
        self.assertEqual(op["selector"]["type"], "unknown")
        self.assertEqual(op["selector"]["reason"], "insert_rows_truncated")

        op = self._insert("t", ["id", "k"], [[_expr(), _str("a")]])
        self.state.refine_operation(op)
        self.assertEqual(op["selector"]["type"], "unknown")
        self.assertEqual(op["selector"]["reason"], "insert_key_value_not_literal")

        op = self._insert("t", [], [])
        self.state.refine_operation(op)
        self.assertEqual(op["selector"]["type"], "unknown")
        self.assertEqual(op["selector"]["reason"], "insert_columns_missing")

        op = {
            "kind": "insert_select",
            "database": "world",
            "stream": "world",
            "table": "t",
            "selector": {"type": "unknown"},
            "insert": {
                "columns": ["id", "k"],
                "rows": [],
                "row_count": 0,
                "rows_truncated": False,
                "mode": "select",
                "select_raw": "SELECT guid, guid FROM characters",
            },
            "reads": [{"table": "characters", "columns": ["guid"], "source": "select"}],
            "diagnostics": [],
        }
        self.state.refine_operation(op)
        self.assertEqual(op["selector"]["type"], "subquery_derived")
        self.assertEqual(op["selector"]["source_tables"], ["characters"])
        self.assertEqual(op["row_keys"], [])

        # Unknown table insert.
        op = self._insert("missing_table", ["id"], [[_num(1)]])
        self.state.refine_operation(op)
        self.assertEqual(op["selector"]["type"], "unknown")
        self.assertEqual(op["selector"]["reason"], "schema_table_missing")
        self.assertTrue(any(d["code"] == "schema_table_missing" for d in op["diagnostics"]))


class SchemaEvolutionTests(unittest.TestCase):
    def _ddl_op(self, kind: str, ddl: dict, *, database: str = "world", table: str | None = None) -> dict:
        return {
            "id": "op_ddl",
            "kind": kind,
            "database": database,
            "stream": database,
            "table": table if table is not None else ddl.get("table"),
            "ddl": ddl,
            "flags": [],
            "diagnostics": [],
        }

    def test_ddl_then_dml_and_key_changes_across_migrations(self) -> None:
        state = SchemaState.from_catalog(_sample_catalog())
        create_ddl = {
            "action": "create_table",
            "table": "new_tbl",
            "temporary": False,
            "if_exists": False,
            "if_not_exists": False,
            "create_table": {
                "columns": [
                    {"name": "a", "type": "int(11)", "nullable": False, "default": None, "auto_increment": True},
                    {"name": "b", "type": "int(11)", "nullable": True, "default": "0", "auto_increment": False},
                    {"name": "c", "type": "varchar(8)", "nullable": True, "default": None, "auto_increment": False},
                ],
                "primary_key": ["a"],
                "unique_keys": [{"name": "uk_b", "columns": ["b"]}],
                "keys": [{"name": "idx_c", "columns": ["c"]}],
                "foreign_keys": [],
            },
            "alter_specs": [],
        }
        op = self._ddl_op("create_table", create_ddl)
        state.apply_operation(op)
        self.assertTrue(op["schema"]["changed"])
        self.assertEqual(op["schema"]["version"], 1)
        self.assertEqual(op["schema"]["schema_version"], 1)
        self.assertRegex(op["schema"]["digest"], r"^[0-9a-f]{64}$")
        self.assertIn("schema_key_evidence", op)
        self.assertEqual(state.resolve_key("world", "new_tbl")["key_kind"], "primary")

        # DML immediately after DDL sees the new table and key.
        upd = _update_op("new_tbl", _eq("a", _num(11)), raw="a=11")
        state.refine_operation(upd)
        self.assertEqual(upd["selector"]["type"], "exact_single_key")
        state.apply_operation(upd)
        self.assertEqual(upd["schema"]["version"], 1)  # DML does not bump schema version
        self.assertFalse(upd["schema"]["changed"])

        # CREATE TABLE IF NOT EXISTS on existing table is a no-op.
        dup_ddl = dict(create_ddl)
        dup_ddl["if_not_exists"] = True
        dup = self._ddl_op("create_table", dup_ddl)
        state.apply_operation(dup)
        self.assertFalse(dup["schema"]["changed"])
        self.assertEqual(dup["schema"]["version"], 1)
        self.assertEqual([c["name"] for c in state._databases["world"]["new_tbl"]["columns"]], ["a", "b", "c"])

        # CREATE TABLE existing without IF NOT EXISTS records diagnostic.
        dup2 = self._ddl_op("create_table", create_ddl)
        state.apply_operation(dup2)
        self.assertTrue(any(d["code"] == "create_table_exists" for d in dup2["diagnostics"]))

        # Change key across migrations: drop PK, add composite PK, then refine.
        def alter(specs: list[dict]) -> dict:
            o = self._ddl_op(
                "alter_table",
                {"action": "alter_table", "table": "new_tbl", "alter_specs": specs},
            )
            state.apply_operation(o)
            return o

        o = alter([{"action": "drop_primary_key"}, {"action": "add_primary_key", "columns": ["b", "c"]}])
        self.assertTrue(o["schema"]["changed"])
        self.assertEqual(state.resolve_key("world", "new_tbl")["columns"], ["b", "c"])
        old_key = _update_op("new_tbl", _eq("a", _num(11)), raw="a=11")
        state.refine_operation(old_key)
        self.assertEqual(old_key["selector"]["type"], "predicate")  # old key no longer primary
        new_key = _update_op("new_tbl", _and(_eq("c", _str("x")), _eq("b", _num(2))), raw="c='x' AND b=2")
        state.refine_operation(new_key)
        self.assertEqual(new_key["selector"]["type"], "exact_composite_key")
        self.assertEqual(new_key["selector"]["key_columns"], ["b", "c"])

    def test_alter_table_columns_keys_foreign_keys_and_unsupported(self) -> None:
        state = SchemaState.from_catalog(_sample_catalog())
        state.apply_operation(
            self._ddl_op(
                "create_table",
                {
                    "action": "create_table",
                    "table": "tbl",
                    "if_not_exists": False,
                    "create_table": {
                        "columns": [
                            {"name": "id", "type": "int", "nullable": False, "default": None, "auto_increment": False},
                            {"name": "old", "type": "varchar(10)", "nullable": True, "default": None, "auto_increment": False},
                        ],
                        "primary_key": ["id"],
                        "unique_keys": [],
                        "keys": [],
                        "foreign_keys": [],
                    },
                },
                table="tbl",
            )
        )

        def alter(*specs: dict) -> dict:
            o = self._ddl_op(
                "alter_table",
                {"action": "alter_table", "table": "tbl", "alter_specs": list(specs)},
            )
            state.apply_operation(o)
            return o

        o = alter({"action": "add_column", "column": {"name": "added", "type": "bigint", "nullable": False, "default": "0"}})
        self.assertTrue(o["schema"]["changed"])
        table = state._databases["world"]["tbl"]
        self.assertEqual([c["name"] for c in table["columns"]], ["id", "old", "added"])
        # Duplicate add column (without IF NOT EXISTS) is diagnosed.
        o = alter({"action": "add_column", "column": {"name": "added", "type": "bigint"}})
        self.assertFalse(o["schema"]["changed"])
        self.assertTrue(any(d["code"] == "alter_column_exists" for d in o["diagnostics"]))

        # MODIFY and CHANGE column.
        o = alter({"action": "modify_column", "column": {"name": "added", "type": "bigint unsigned", "nullable": True, "default": None}})
        self.assertTrue(o["schema"]["changed"])
        col_added = next(c for c in table["columns"] if c["name"] == "added")
        self.assertEqual(col_added["type"], "bigint unsigned")
        self.assertTrue(col_added["nullable"])
        o = alter({"action": "change_column", "old_name": "old", "column": {"name": "renamed", "type": "varchar(20)", "nullable": False, "default": ""}})
        self.assertTrue(o["schema"]["changed"])
        self.assertEqual([c["name"] for c in table["columns"]], ["id", "renamed", "added"])

        # RENAME column with indexes/FKs updated.
        o = alter({"action": "add_unique_key", "name": "uk_renamed", "columns": ["renamed"]})
        o = alter({"action": "add_key", "name": "idx_added", "columns": ["added"]})
        o = alter(
            {
                "action": "add_foreign_key",
                "name": "fk_tbl",
                "columns": ["id"],
                "ref_table": "t",
                "ref_columns": ["id"],
            }
        )
        self.assertTrue(o["schema"]["changed"])
        o = alter({"action": "rename_column", "old_name": "renamed", "new_name": "final_name"})
        self.assertTrue(o["schema"]["changed"])
        self.assertEqual([c["name"] for c in table["columns"]], ["id", "final_name", "added"])
        self.assertEqual(table["unique_keys"][0]["columns"], ["final_name"])
        self.assertEqual(table["primary_key"], ["id"])
        self.assertEqual(table["foreign_keys"][0]["name"], "fk_tbl")

        # DROP INDEX / DROP FOREIGN KEY / ADD/DROP UNIQUE.
        o = alter({"action": "drop_index", "name": "idx_added"})
        self.assertTrue(o["schema"]["changed"])
        self.assertEqual(table["keys"], [])
        o = alter({"action": "drop_foreign_key", "name": "fk_tbl"})
        self.assertTrue(o["schema"]["changed"])
        self.assertEqual(table["foreign_keys"], [])
        o = alter({"action": "add_unique_key", "name": "uk_added", "columns": ["added"]})
        self.assertTrue(o["schema"]["changed"])
        o = alter({"action": "drop_index", "name": "uk_added"})
        self.assertTrue(o["schema"]["changed"])
        self.assertEqual(table["unique_keys"], [{"name": "uk_renamed", "columns": ["final_name"]}])

        # Unsupported spec is diagnosed and does not mutate schema.
        before = json.dumps(table, sort_keys=True)
        o = alter({"action": "do_something_unknown", "columns": ["id"]})
        self.assertFalse(o["schema"]["changed"])
        self.assertTrue(any(d["code"] == "unsupported_alter_spec" for d in o["diagnostics"]))
        self.assertEqual(json.dumps(table, sort_keys=True), before)

        # Dropping a column removes it from keys.
        o = alter({"action": "drop_column", "name": "added"})
        self.assertTrue(o["schema"]["changed"])
        self.assertEqual([c["name"] for c in table["columns"]], ["id", "final_name"])
        o = alter({"action": "drop_column", "name": "final_name"})
        self.assertTrue(o["schema"]["changed"])
        # primary key id remains; unique key became empty and was removed
        self.assertEqual(table["unique_keys"], [])
        self.assertEqual(state.resolve_key("world", "tbl")["columns"], ["id"])

        # ALTER on missing table diagnosed.
        missing = self._ddl_op(
            "alter_table",
            {"action": "alter_table", "table": "absent", "alter_specs": [{"action": "add_column", "name": "x", "type": "int"}]},
            table="absent",
        )
        state.apply_operation(missing)
        self.assertFalse(missing["schema"]["changed"])
        self.assertTrue(any(d["code"] == "alter_table_missing" for d in missing["diagnostics"]))

    def test_rename_table_drop_table_truncate_and_indexes(self) -> None:
        state = SchemaState.from_catalog(_sample_catalog())
        # Referencing FK in another table is updated on rename.
        state.apply_operation(
            self._ddl_op(
                "create_table",
                {
                    "action": "create_table",
                    "table": "child",
                    "if_not_exists": False,
                    "create_table": {
                        "columns": [{"name": "pid", "type": "int", "nullable": False, "default": None, "auto_increment": False}],
                        "primary_key": ["pid"],
                        "unique_keys": [],
                        "keys": [],
                        "foreign_keys": [{"name": "fk_pid", "columns": ["pid"], "ref_table": "t", "ref_columns": ["id"]}],
                    },
                },
                table="child",
            )
        )
        o = self._ddl_op(
            "alter_table",
            {"action": "alter_table", "table": "t", "alter_specs": [{"action": "rename_table", "new_name": "t_new"}]},
        )
        state.apply_operation(o)
        self.assertTrue(o["schema"]["changed"])
        self.assertIsNone(state.resolve_key("world", "t"))
        self.assertIsNotNone(state.resolve_key("world", "t_new"))
        self.assertEqual(state._databases["world"]["child"]["foreign_keys"][0]["ref_table"], "t_new")

        # CREATE INDEX / DROP INDEX (unique flag).
        o = self._ddl_op(
            "create_index",
            {"action": "create_index", "table": "t_new", "name": "idx_v", "columns": ["v"], "unique": False},
        )
        state.apply_operation(o)
        self.assertTrue(o["schema"]["changed"])
        self.assertIn({"name": "idx_v", "columns": ["v"]}, state._databases["world"]["t_new"]["keys"])
        o = self._ddl_op(
            "create_index",
            {"action": "create_index", "table": "t_new", "index": {"name": "uk_v", "columns": ["v"], "unique": True}},
        )
        state.apply_operation(o)
        self.assertIn({"name": "uk_v", "columns": ["v"]}, state._databases["world"]["t_new"]["unique_keys"])
        o = self._ddl_op(
            "drop_index",
            {"action": "drop_index", "table": "t_new", "name": "idx_v"},
        )
        state.apply_operation(o)
        self.assertTrue(o["schema"]["changed"])
        self.assertEqual(state._databases["world"]["t_new"]["keys"], [])

        # TRUNCATE does not change keys or version/digest.
        before_digest = state.snapshot_digest()
        before_version = state._versions["world"]
        o = self._ddl_op("truncate", {"action": "truncate", "table": "t_new"})
        state.apply_operation(o)
        self.assertFalse(o["schema"]["changed"])
        self.assertEqual(state.snapshot_digest(), before_digest)
        self.assertEqual(state._versions["world"], before_version)

        # DROP TABLE.
        o = self._ddl_op("drop_table", {"action": "drop_table", "table": "t_new", "if_exists": False})
        state.apply_operation(o)
        self.assertTrue(o["schema"]["changed"])
        self.assertIsNone(state.resolve_key("world", "t_new"))
        # Dropping missing table without IF EXISTS is diagnosed.
        o = self._ddl_op("drop_table", {"action": "drop_table", "table": "t_new", "if_exists": False})
        state.apply_operation(o)
        self.assertFalse(o["schema"]["changed"])
        self.assertTrue(any(d["code"] == "drop_table_missing" for d in o["diagnostics"]))
        # Dropping missing with IF EXISTS is silent no-op.
        o = self._ddl_op("drop_table", {"action": "drop_table", "table": "t_new", "if_exists": True})
        state.apply_operation(o)
        self.assertFalse(o["schema"]["changed"])
        self.assertEqual(o["diagnostics"], [])

    def test_snapshot_digest_and_for_database_view(self) -> None:
        state1 = SchemaState.from_catalog(_sample_catalog())
        state2 = SchemaState.from_catalog(_sample_catalog())
        self.assertEqual(state1.snapshot_digest(), state2.snapshot_digest())

        world_view = state1.for_database("world")
        before_world = world_view.snapshot_digest()
        before_chars = state1.for_database("characters").snapshot_digest()
        self.assertNotEqual(before_world, before_chars)
        op = self._ddl_op(
            "create_table",
            {
                "action": "create_table",
                "table": "extra",
                "if_not_exists": False,
                "create_table": {
                    "columns": [{"name": "x", "type": "int", "nullable": False, "default": None, "auto_increment": False}],
                    "primary_key": ["x"],
                },
            },
        )
        world_view.apply_operation(op)
        # View shares state with parent.
        self.assertIsNotNone(state1.resolve_key("world", "extra"))
        self.assertNotEqual(world_view.snapshot_digest(), before_world)
        self.assertEqual(state1.for_database("characters").snapshot_digest(), before_chars)

        # Cross-database DDL target_database updates the right database only.
        op_char = self._ddl_op(
            "create_table",
            {
                "action": "create_table",
                "table": "only_chars",
                "if_not_exists": False,
                "create_table": {
                    "columns": [{"name": "id", "type": "int", "nullable": False, "default": None, "auto_increment": False}],
                    "primary_key": ["id"],
                },
            },
            database="world",
        )
        op_char["target_database"] = "characters"
        op_char["stream"] = "world"
        state1.apply_operation(op_char)
        self.assertIsNotNone(state1.resolve_key("characters", "only_chars"))
        self.assertIsNone(state1.resolve_key("world", "only_chars"))
        self.assertTrue(op_char["schema"]["changed"])


if __name__ == "__main__":
    unittest.main()
