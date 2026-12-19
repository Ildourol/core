"""Unit tests for migration_index.parser (owner A06).

All fixture SQL is written only under temporary directories.  Real-corpus
smoke tests read existing active migration files read-only and never write SQL.
"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from migration_index.config import Config
from migration_index.discovery import DiscoveredMigration
from migration_index.parser import parse_migration, tokenize_sql
from migration_index.util import ScopeError, sha256_bytes, sha256_text


def _make_cfg(root: Path, **overrides) -> Config:
    (root / ".migration-index-fixture").write_text("", encoding="utf-8")
    return Config(repo_root=root, fixture_mode=True, **overrides)


def _migration_for(root: Path, filename: str, data: bytes) -> DiscoveredMigration:
    migrations_dir = root / "sql" / "migrations"
    migrations_dir.mkdir(parents=True, exist_ok=True)
    path = migrations_dir / filename
    path.write_bytes(data)
    native_id, rest = filename.split("_", 1)
    database = rest[: -len(".sql")]
    relpath = f"sql/migrations/{filename}"
    return DiscoveredMigration(
        migration_id=f"{native_id}_{database}",
        native_id=native_id,
        database=database,
        stream=database,
        filename=filename,
        relpath=relpath,
        path=str(path),
        order_index=1,
        sha256=sha256_bytes(data),
        bytes=len(data),
        strict_filename=True,
    )


def _parse_sql(
    text: str,
    *,
    filename: str = "20260101000000_world.sql",
    raw_bytes: bytes | None = None,
    **cfg_overrides,
) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        cfg = _make_cfg(root, **cfg_overrides)
        data = raw_bytes if raw_bytes is not None else text.encode("utf-8")
        migration = _migration_for(root, filename, data)
        return parse_migration(migration, cfg)


def _wrap(
    body: str,
    *,
    native_id: str = "20260101000000",
    guard: str = "count",
    preamble: str = "",
    markers: str = "",
) -> str:
    if guard == "count":
        guard_sql = (
            "DECLARE v INT DEFAULT 1;\n"
            f"SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='{native_id}');\n"
            "IF v=0 THEN\n"
            f"INSERT INTO `migrations` VALUES ('{native_id}');\n"
        )
    elif guard == "if_not_exists":
        guard_sql = (
            f"IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '{native_id}') THEN\n"
            f"INSERT INTO `migrations` (`id`) VALUES ('{native_id}');\n"
        )
    else:
        guard_sql = body
        body = ""
    return (
        f"{markers}"
        f"{preamble}"
        "DROP PROCEDURE IF EXISTS add_migration;\n"
        "DELIMITER ??\n"
        "CREATE PROCEDURE `add_migration`()\n"
        "BEGIN\n"
        f"{guard_sql}"
        f"{body}\n"
        "END IF;\n"
        "END??\n"
        "DELIMITER ;\n"
        "CALL add_migration();\n"
        "DROP PROCEDURE IF EXISTS add_migration;\n"
    )


def _ops_by_kind(result: dict, kind: str) -> list[dict]:
    return [op for op in result["operations"] if op["kind"] == kind]


def _effective(result: dict) -> list[dict]:
    return [op for op in result["operations"] if op["effective"]]


def _assert_shape(test: unittest.TestCase, result: dict) -> None:
    required = {
        "id",
        "migration_id",
        "path",
        "database",
        "stream",
        "statement_ordinal",
        "operation_ordinal",
        "role",
        "effective",
        "kind",
        "table",
        "target_database",
        "alias",
        "writes",
        "reads",
        "assignments",
        "insert",
        "selector",
        "condition",
        "parse_status",
        "confidence",
        "raw_excerpt",
        "source",
        "flags",
        "diagnostics",
        "ddl",
        "schema_key_evidence",
    }
    for op in result["operations"]:
        test.assertTrue(required.issubset(op.keys()), f"missing keys in {op.get('kind')}")
        test.assertLessEqual(len(op["raw_excerpt"]), 240)
        test.assertTrue(op["id"].startswith("op_"))
        src = op["source"]
        for key in ("start_line", "end_line", "start_offset", "end_offset", "statement_sha256"):
            test.assertIn(key, src)
        test.assertEqual(len(src["statement_sha256"]), 64)
        test.assertIsInstance(op["selector"], dict)
        test.assertIn("type", op["selector"])


class ParserGuardAndWrapperTests(unittest.TestCase):
    def test_count_guard_wrapper_operation_accounting_and_condition(self) -> None:
        native_id = "20260101000000"
        sql = _wrap(
            "UPDATE `t` SET `a` = 1 WHERE `id` = 2;",
            native_id=native_id,
            guard="count",
        )
        result = _parse_sql(sql)
        _assert_shape(self, result)
        mig = result["migration"]
        self.assertEqual(mig["guard_form"], "count_if_v0")
        self.assertEqual(mig["ledger_ids"], [native_id])
        self.assertEqual(mig["statement_count"], 4)
        self.assertEqual(mig["unresolved_count"], 0)
        self.assertEqual(mig["parse_status"], "parsed")
        self.assertEqual(mig["encoding"], "utf-8")
        self.assertEqual(mig["line_ending"], "lf")
        self.assertFalse(mig["has_bom"])
        self.assertEqual(mig["operation_count"], len(result["operations"]))
        self.assertEqual(mig["effective_operation_count"], 1)

        kinds = [op["kind"] for op in result["operations"]]
        self.assertEqual(kinds.count("drop_procedure"), 2)
        self.assertEqual(kinds.count("create_procedure"), 1)
        self.assertEqual(kinds.count("call"), 1)
        self.assertEqual(kinds.count("ledger_select"), 1)
        self.assertEqual(kinds.count("ledger_guard"), 1)
        self.assertEqual(kinds.count("ledger_insert"), 1)
        self.assertEqual(kinds.count("control"), 2)
        self.assertEqual(kinds.count("update"), 1)

        # Top-level wrapper/preamble/guard/ledger ops are non-effective.
        top = [op for op in result["operations"] if op["statement_ordinal"] != 2]
        self.assertTrue(all(not op["effective"] for op in top))
        self.assertTrue(all(op["role"] == "wrapper" for op in top))
        self.assertEqual([op["statement_ordinal"] for op in top], [1, 3, 4])
        for op in top:
            self.assertEqual(op["operation_ordinal"], 1)

        create_ops = [op for op in result["operations"] if op["statement_ordinal"] == 2]
        self.assertEqual(create_ops[0]["role"], "wrapper")
        self.assertEqual(create_ops[0]["operation_ordinal"], 1)
        self.assertEqual([op["operation_ordinal"] for op in create_ops], list(range(1, len(create_ops) + 1)))
        guard_ops = [op for op in create_ops if op["role"] == "guard"]
        self.assertTrue(guard_ops)
        self.assertTrue(all(not op["effective"] for op in guard_ops))

        update = _ops_by_kind(result, "update")[0]
        self.assertEqual(update["role"], "effective")
        self.assertTrue(update["effective"])
        self.assertEqual(
            update["condition"],
            {"type": "ledger_guard", "guard_form": "count_if_v0", "ledger_id": native_id},
        )
        self.assertEqual(update["confidence"], "static_conditional")
        self.assertEqual(update["database"], "world")
        self.assertEqual(update["stream"], "world")
        self.assertEqual(update["path"], "sql/migrations/20260101000000_world.sql")
        self.assertEqual(update["target_database"], "world")
        self.assertEqual(update["table"], "t")
        self.assertEqual(update["writes"], [{"table": "t", "columns": ["a"], "action": "update"}])
        ledger_select = _ops_by_kind(result, "ledger_select")[0]
        self.assertEqual(ledger_select["table"], "migrations")
        self.assertEqual(ledger_select["reads"], [{"table": "migrations", "columns": ["id"], "source": "ledger"}])
        ledger_insert = _ops_by_kind(result, "ledger_insert")[0]
        self.assertEqual(ledger_insert["writes"], [{"table": "migrations", "columns": ["id"], "action": "insert"}])

        # Source span/hash checks against original text.
        start = update["source"]["start_offset"]
        end = update["source"]["end_offset"]
        raw = sql[start:end]
        self.assertTrue(raw.startswith("UPDATE"))
        self.assertEqual(update["source"]["statement_sha256"], sha256_text(raw))
        self.assertEqual(update["source"]["start_line"], sql.count("\n", 0, start) + 1)
        self.assertEqual(update["source"]["end_line"], sql.count("\n", 0, end - 1) + 1)

    def test_if_not_exists_guard_with_unseparated_first_statement(self) -> None:
        native_id = "20261219010400"
        sql = _wrap(
            "INSERT INTO `t` (`id`, `v`)\nSELECT 1, 2 FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM `t` WHERE `id` = 1);",
            native_id=native_id,
            guard="if_not_exists",
            markers="-- turtle-dump: on top\n",
        )
        result = _parse_sql(sql)
        _assert_shape(self, result)
        mig = result["migration"]
        self.assertEqual(mig["guard_form"], "if_not_exists")
        self.assertEqual(mig["ledger_ids"], [native_id])
        self.assertEqual(mig["markers"], ["turtle-dump: on top"])
        self.assertEqual(mig["unresolved_count"], 0)
        self.assertEqual(mig["parse_status"], "parsed")
        self.assertEqual(mig["effective_operation_count"], 1)
        eff = _effective(result)
        self.assertEqual(len(eff), 1)
        op = eff[0]
        self.assertEqual(op["kind"], "insert_select")
        self.assertEqual(op["role"], "effective")
        self.assertEqual(
            op["condition"],
            {"type": "ledger_guard", "guard_form": "if_not_exists", "ledger_id": native_id},
        )
        guard = _ops_by_kind(result, "ledger_guard")[0]
        self.assertFalse(guard["effective"])
        self.assertEqual(guard["role"], "guard")
        self.assertIn("turtle-dump", sql)
        self.assertEqual(op["insert"]["mode"], "select")
        self.assertTrue(op["insert"]["select_raw"].startswith("SELECT 1, 2"))
        self.assertEqual(op["selector"]["type"], "unknown")
        self.assertEqual(op["selector"]["reason"], "insert_payload")
        self.assertIn("t", [r["table"] for r in op["reads"]])

    def test_preamble_set_names_and_markers(self) -> None:
        sql = _wrap(
            "SET NAMES utf8;\nUPDATE `t` SET `a` = 1 WHERE `id` = 3;",
            guard="if_not_exists",
            preamble="SET NAMES utf8;\n",
            markers="-- turtle-dump: converter\n-- Schematic: Delicate Arcanite Converter\n",
        )
        result = _parse_sql(sql)
        _assert_shape(self, result)
        mig = result["migration"]
        self.assertEqual(mig["markers"], ["turtle-dump: converter"])
        self.assertEqual(mig["guard_form"], "if_not_exists")
        self.assertEqual(mig["statement_count"], 5)

        preamble_ops = [op for op in result["operations"] if op["role"] == "preamble"]
        self.assertEqual(len(preamble_ops), 1)
        self.assertEqual(preamble_ops[0]["kind"], "session_setting")
        self.assertFalse(preamble_ops[0]["effective"])
        self.assertEqual(preamble_ops[0]["statement_ordinal"], 1)
        self.assertIsNone(preamble_ops[0]["condition"])

        body_settings = [
            op for op in result["operations"] if op["effective"] and op["kind"] == "session_setting"
        ]
        self.assertEqual(len(body_settings), 1)
        self.assertEqual(body_settings[0]["role"], "effective")
        self.assertEqual(body_settings[0]["condition"]["type"], "ledger_guard")

    def test_comment_only_inner_chunk_accounting(self) -> None:
        native_id = "20260101000000"
        body = (
            "UPDATE `t` SET `a` = 1;;\n"
            "-- only a comment\n"
            ";\n"
            "UPDATE `t` SET `a` = 2;"
        )
        sql = _wrap(body, native_id=native_id, guard="if_not_exists")
        result = _parse_sql(sql)
        _assert_shape(self, result)
        mig = result["migration"]
        # Chunks: IF+UPDATE1, comment-only chunk, UPDATE2, INSERT migrations, END IF.
        self.assertEqual(mig["inner_statement_count"], 5)
        self.assertEqual(mig["unresolved_count"], 0)
        self.assertEqual(mig["parse_status"], "parsed")
        updates = _ops_by_kind(result, "update")
        self.assertEqual(len(updates), 2)
        self.assertEqual(mig["effective_operation_count"], 2)
        # No op has the comment-only chunk text as its only content.
        for op in result["operations"]:
            self.assertNotEqual(op["raw_excerpt"].strip(), "-- only a comment")

    def test_multiline_and_leading_comment_line_span(self) -> None:
        sql = _wrap(
            "-- leading comment\n\nUPDATE `t`\nSET `a` = 5\nWHERE `id` = 9;",
            guard="if_not_exists",
        )
        result = _parse_sql(sql)
        update = _ops_by_kind(result, "update")[0]
        start = update["source"]["start_offset"]
        end = update["source"]["end_offset"]
        self.assertTrue(sql[start:end].startswith("UPDATE"))
        self.assertNotIn("leading comment", sql[start:end])
        self.assertEqual(update["source"]["start_line"], sql.count("\n", 0, start) + 1)
        self.assertEqual(update["source"]["end_line"], sql.count("\n", 0, end - 1) + 1)
        self.assertGreater(update["source"]["end_line"], update["source"]["start_line"])


class ParserTokenizerTests(unittest.TestCase):
    def test_quoted_semicolons_comments_backticks_and_escapes(self) -> None:
        body = (
            "-- comment; with ; semicolon\n"
            "UPDATE `weird;table`\n"
            "SET `note` = 'a;b\\'c',\n"
            "    `quote` = 'it''s',\n"
            "    `dbl` = \"x;\"\"y\"\n"
            "WHERE `id` = 5; # trailing ; comment\n"
            "/* block ; UPDATE nope SET x=1; */\n"
        )
        sql = _wrap(body, guard="if_not_exists")
        result = _parse_sql(sql)
        _assert_shape(self, result)
        mig = result["migration"]
        self.assertEqual(mig["unresolved_count"], 0)
        self.assertEqual(mig["statement_count"], 4)
        updates = _ops_by_kind(result, "update")
        self.assertEqual(len(updates), 1)
        self.assertEqual(len(_effective(result)), 1)
        op = updates[0]
        self.assertEqual(op["table"], "weird;table")
        self.assertEqual(op["writes"], [{"table": "weird;table", "columns": ["note", "quote", "dbl"], "action": "update"}])
        vals = [a["value"] for a in op["assignments"]]
        self.assertEqual(vals[0]["kind"], "literal")
        self.assertEqual(vals[0]["value_type"], "string")
        self.assertEqual(vals[0]["value"], "a;b'c")
        self.assertEqual(vals[0]["raw"], "'a;b\\'c'")
        self.assertEqual(vals[1]["value"], "it's")
        self.assertEqual(vals[2]["value"], 'x;"y')
        self.assertEqual(op["selector"]["type"], "predicate")
        self.assertEqual(op["selector"]["equality_columns"], ["id"])

    def test_executable_comments_are_tokenized_and_flagged(self) -> None:
        body = (
            "/*!50000UPDATE `t` SET `a` = 1 WHERE `id` = 2*/;\n"
            "UPDATE `t` SET `a` = 1 /*!50000 + 2 */ WHERE `id` = 3;\n"
            "/* ordinary ; UPDATE ignored SET x=1; */\n"
        )
        sql = _wrap(body, guard="if_not_exists")
        result = _parse_sql(sql)
        mig = result["migration"]
        self.assertEqual(mig["unresolved_count"], 0)
        updates = _ops_by_kind(result, "update")
        self.assertEqual(len(updates), 2)
        for op in updates:
            self.assertIn("executable_comment", op["flags"])
        first = updates[0]
        self.assertEqual(first["assignments"][0]["value"]["value"], "1")
        second = updates[1]
        self.assertEqual(second["assignments"][0]["value"]["kind"], "expression")
        self.assertIn("+ 2", second["assignments"][0]["value"]["raw"])

    def test_tokenizer_handles_comments_and_unterminated_strings(self) -> None:
        result = tokenize_sql("SELECT 1 -- ; comment\n# another;\n/* block; */ 'a''b', `c``d`")
        tokens = result.tokens
        self.assertEqual([t.kind for t in tokens], ["word", "number", "string", "punct", "identifier"])
        self.assertEqual(tokens[2].value, "a'b")
        self.assertEqual(tokens[4].value, "c`d")
        unterminated = tokenize_sql("UPDATE t SET a='oops")
        self.assertEqual(unterminated.tokens[0].kind, "word")
        self.assertTrue(any(d["code"] == "unterminated_string" for d in unterminated.diagnostics))
        bad_comment = tokenize_sql("SELECT 1 /* never ends")
        self.assertTrue(any(d["code"] == "unterminated_block_comment" for d in bad_comment.diagnostics))


class ParserInsertTests(unittest.TestCase):
    def test_multi_row_insert_cap_and_value_forms(self) -> None:
        body = (
            "INSERT INTO `t` (`a`, `b`, `c`, `d`, `e`, `f`) VALUES\n"
            "(1, 12345678901234567890.123456789, 'line\\n\\ttab', NULL, DEFAULT, 0x1F),\n"
            "(2, -0.5, 'it''s \\\\ ok', TRUE, FALSE, X'AB'),\n"
            "(3, 'three', '', 1, 2, 3),\n"
            "(4, 'four', '', 4, 5, 6);"
        )
        sql = _wrap(body, guard="if_not_exists")
        result = _parse_sql(sql, max_insert_rows=2)
        _assert_shape(self, result)
        inserts = _ops_by_kind(result, "insert")
        # The guard ledger insert has kind ledger_insert; only the data insert
        # has kind insert.
        self.assertEqual(len(inserts), 1)
        data = inserts[0]
        self.assertTrue(data["effective"])
        ins = data["insert"]
        self.assertEqual(ins["columns"], ["a", "b", "c", "d", "e", "f"])
        self.assertEqual(ins["mode"], "values")
        self.assertEqual(ins["row_count"], 4)
        self.assertEqual(len(ins["rows"]), 2)
        self.assertTrue(ins["rows_truncated"])
        self.assertIn("rows_truncated", data["flags"])
        self.assertFalse(ins["ignore"])
        self.assertFalse(ins["replace"])
        self.assertIsNone(ins["on_duplicate_key_update"])
        self.assertIsNone(ins["select_raw"])

        row1 = ins["rows"][0]
        self.assertEqual([v["kind"] for v in row1], ["literal", "literal", "literal", "null", "default", "literal"])
        self.assertEqual(row1[0]["value_type"], "number")
        self.assertEqual(row1[0]["value"], "1")
        self.assertEqual(row1[1]["value_type"], "number")
        self.assertEqual(row1[1]["value"], "12345678901234567890.123456789")
        self.assertEqual(row1[2]["value_type"], "string")
        self.assertEqual(row1[2]["value"], "line\n\ttab")
        self.assertEqual(row1[3]["value"], None)
        self.assertEqual(row1[4]["kind"], "default")
        self.assertEqual(row1[5]["value_type"], "hex")
        self.assertEqual(row1[5]["value"], "0x1F")

        row2 = ins["rows"][1]
        self.assertEqual(row2[0]["value"], "2")
        self.assertEqual(row2[1]["value"], "-0.5")
        self.assertEqual(row2[1]["value_type"], "number")
        self.assertEqual(row2[2]["value"], "it's \\ ok")
        self.assertEqual(row2[3]["value_type"], "boolean")
        self.assertEqual(row2[3]["value"], "1")
        self.assertEqual(row2[4]["value"], "0")
        self.assertEqual(row2[5]["value_type"], "hex")
        self.assertEqual(row2[5]["value"], "AB")

        self.assertEqual(data["writes"], [{"table": "t", "columns": ["a", "b", "c", "d", "e", "f"], "action": "insert"}])
        self.assertEqual(data["selector"]["type"], "unknown")
        self.assertEqual(data["selector"]["reason"], "insert_payload")

    def test_insert_select_ignore_replace_upsert_set(self) -> None:
        body = (
            "INSERT INTO `t` (`a`, `b`) SELECT s.`x`, s.`y` FROM `src` s WHERE s.`z` = 1;\n"
            "INSERT IGNORE INTO `t` (`a`) VALUES (1);\n"
            "REPLACE INTO `t` (`a`, `b`) VALUES (1, 'x'), (2, 'y');\n"
            "INSERT INTO `t` (`a`, `b`) VALUES (1, 2)\n"
            "  ON DUPLICATE KEY UPDATE `b` = VALUES(`b`), `a` = `a` + 1;\n"
            "INSERT INTO `t` SET `a` = 10, `b` = 'z';\n"
        )
        sql = _wrap(body, guard="if_not_exists")
        result = _parse_sql(sql)
        _assert_shape(self, result)
        mig = result["migration"]
        self.assertEqual(mig["unresolved_count"], 0)
        inserts = [op for op in result["operations"] if op["kind"] in ("insert", "insert_select", "replace") and op["effective"]]
        self.assertEqual([op["kind"] for op in inserts], ["insert_select", "insert", "replace", "insert", "insert"])

        ins_select, ins_ignore, repl, upsert, ins_set = inserts
        self.assertEqual(ins_select["insert"]["mode"], "select")
        self.assertEqual(ins_select["insert"]["rows"], [])
        self.assertEqual(ins_select["insert"]["row_count"], 0)
        self.assertFalse(ins_select["insert"]["rows_truncated"])
        self.assertTrue(ins_select["insert"]["select_raw"].startswith("SELECT s.`x`"))
        self.assertIn(
            {"table": "src", "columns": ["x", "y"], "source": "select"},
            [
                {"table": r.get("table"), "columns": r.get("columns"), "source": r.get("source")}
                for r in ins_select["reads"]
            ],
        )
        self.assertEqual(ins_select["selector"]["type"], "unknown")
        self.assertEqual(ins_select["selector"]["reason"], "insert_payload")
        self.assertTrue(ins_select["insert"]["select_raw"].endswith("= 1"))

        self.assertTrue(ins_ignore["insert"]["ignore"])
        self.assertIn("insert_ignore", ins_ignore["flags"])
        self.assertEqual(ins_ignore["writes"][0]["action"], "insert")

        self.assertEqual(repl["kind"], "replace")
        self.assertTrue(repl["insert"]["replace"])
        self.assertEqual(repl["insert"]["row_count"], 2)
        self.assertEqual(len(repl["insert"]["rows"]), 2)
        self.assertEqual(repl["writes"], [{"table": "t", "columns": ["a", "b"], "action": "replace"}])
        self.assertIn("replace", repl["flags"])

        ups = upsert["insert"]
        self.assertIsNotNone(ups["on_duplicate_key_update"])
        self.assertEqual(len(ups["on_duplicate_key_update"]), 2)
        self.assertEqual([a["column"] for a in ups["on_duplicate_key_update"]], ["b", "a"])
        self.assertIn("on_duplicate_key_update", upsert["flags"])
        self.assertEqual([a["column"] for a in upsert["assignments"]], ["b", "a"])
        self.assertEqual(upsert["assignments"][0]["value"]["kind"], "expression")
        self.assertIn("VALUES", upsert["assignments"][0]["value"]["raw"])
        self.assertIn("+ 1", upsert["assignments"][1]["value"]["raw"])
        self.assertEqual(upsert["assignments"][1]["value"]["kind"], "expression")

        self.assertEqual(ins_set["insert"]["mode"], "set")
        self.assertEqual(ins_set["insert"]["columns"], ["a", "b"])
        self.assertEqual(ins_set["insert"]["row_count"], 1)
        self.assertEqual([v["value"] for v in ins_set["insert"]["rows"][0]], ["10", "z"])
        self.assertEqual([a["column"] for a in ins_set["assignments"]], ["a", "b"])
        self.assertEqual(ins_set["writes"], [{"table": "t", "columns": ["a", "b"], "action": "insert"}])


class ParserUpdateDeleteSelectorTests(unittest.TestCase):
    def test_update_where_ast_in_cap_order_limit_and_repeats(self) -> None:
        body = (
            "UPDATE `t`\n"
            "SET `a` = 1, `b` = 2, `a` = 3\n"
            "WHERE `id` = 42 AND `kind` IN (1, 2, 3, 4, 5)\n"
            "  AND (`x` BETWEEN 1 AND 4 OR `name` LIKE 'a%')\n"
            "ORDER BY `id` DESC LIMIT 5;"
        )
        sql = _wrap(body, guard="if_not_exists")
        result = _parse_sql(sql, max_in_values=3)
        _assert_shape(self, result)
        op = _ops_by_kind(result, "update")[0]
        self.assertIn("in_list_truncated", op["flags"])
        self.assertIn("order_by", op["flags"])
        self.assertIn("limit", op["flags"])
        self.assertIn("repeated_assignment", op["flags"])
        self.assertEqual(op["parse_status"], "parsed")
        diag_codes = [d["code"] for d in op["diagnostics"]]
        self.assertIn("repeated_assignment", diag_codes)

        sel = op["selector"]
        self.assertEqual(sel["type"], "predicate")
        self.assertEqual(sel["table"], "t")
        self.assertEqual(sel["evidence"], "where")
        self.assertEqual(sel["equality_columns"], ["id"])
        self.assertIn("kind", sel["in_values"])
        self.assertEqual([v["value"] for v in sel["in_values"]["kind"]], ["1", "2", "3"])
        self.assertEqual(sel["raw"], "`id` = 42 AND `kind` IN (1, 2, 3, 4, 5)\n  AND (`x` BETWEEN 1 AND 4 OR `name` LIKE 'a%')")
        self.assertIn("id", sel["columns"])
        self.assertIn("kind", sel["columns"])
        self.assertIn("x", sel["columns"])
        self.assertIn("name", sel["columns"])
        ast = sel["where"]
        self.assertEqual(ast["type"], "logical")
        in_nodes = [n for n in _iter_nodes(ast) if n.get("type") == "in"]
        self.assertEqual(len(in_nodes), 1)
        self.assertTrue(in_nodes[0]["truncated"])
        self.assertEqual(in_nodes[0]["original_count"], 5)
        self.assertEqual(len(in_nodes[0]["values"]), 3)
        between_nodes = [n for n in _iter_nodes(ast) if n.get("type") == "between"]
        self.assertEqual(len(between_nodes), 1)

        self.assertEqual(op["writes"], [{"table": "t", "columns": ["a", "b"], "action": "update"}])
        self.assertEqual([a["column"] for a in op["assignments"]], ["a", "b", "a"])
        self.assertEqual([a["ordinal"] for a in op["assignments"]], [1, 2, 3])
        self.assertEqual([a["value"]["value"] for a in op["assignments"]], ["1", "2", "3"])
        # WHERE columns are also recorded as table reads.
        where_reads = [r for r in op["reads"] if r["source"] == "where"]
        self.assertTrue(any(r["table"] == "t" and "id" in r["columns"] for r in where_reads))

    def test_update_arithmetic_symbolic_and_set_variables(self) -> None:
        body = (
            "UPDATE `t` SET `a` = `a` + 1, `b` = ABS(`a` - 2), `c` = @var,\n"
            "  `d` = NULL, `e` = DEFAULT, `f` = -9733.9384765625 WHERE `id` = 1;\n"
            "SET @x = 1, @y = @x + 2;\n"
        )
        sql = _wrap(body, guard="if_not_exists")
        result = _parse_sql(sql)
        _assert_shape(self, result)
        update = _ops_by_kind(result, "update")[0]
        self.assertEqual(update["confidence"], "static_symbolic")
        assignments = update["assignments"]
        self.assertEqual([a["column"] for a in assignments], ["a", "b", "c", "d", "e", "f"])
        self.assertEqual(assignments[0]["value"]["kind"], "expression")
        self.assertEqual(assignments[0]["value"]["raw"], "`a` + 1")
        self.assertEqual(assignments[1]["value"]["kind"], "expression")
        self.assertIn("ABS(", assignments[1]["value"]["raw"])
        self.assertEqual(assignments[2]["value"]["kind"], "variable")
        self.assertEqual(assignments[2]["value"]["ref"], "@var")
        self.assertIsNone(assignments[2]["value"]["value"])
        self.assertEqual(assignments[3]["value"]["kind"], "null")
        self.assertEqual(assignments[4]["value"]["kind"], "default")
        self.assertEqual(assignments[5]["value"]["kind"], "literal")
        self.assertEqual(assignments[5]["value"]["value_type"], "number")
        self.assertEqual(assignments[5]["value"]["value"], "-9733.9384765625")
        self.assertEqual(assignments[5]["value"]["raw"], "-9733.9384765625")
        # Reads from RHS expression column reference.
        self.assertIn({"table": "t", "columns": ["a"], "source": "set"}, update["reads"])

        set_ops = _ops_by_kind(result, "set_variable")
        self.assertEqual(len(set_ops), 1)
        set_op = set_ops[0]
        self.assertTrue(set_op["effective"])
        self.assertEqual(set_op["condition"]["type"], "ledger_guard")
        self.assertEqual(set_op["assignments"][0]["column"], "@x")
        self.assertEqual(set_op["assignments"][0]["value"]["value"], "1")
        self.assertIsNone(set_op["assignments"][0]["target_table"])
        self.assertEqual(set_op["assignments"][1]["column"], "@y")
        self.assertEqual(set_op["assignments"][1]["value"]["kind"], "expression")
        self.assertEqual(set_op["confidence"], "static_symbolic")

    def test_multi_table_update_join_and_comma(self) -> None:
        body = (
            "UPDATE `ev` e JOIN `cond` c ON c.`id` = e.`cid`\n"
            "SET e.`v` = c.`v`, c.`n` = 1\n"
            "WHERE e.`id` = 2;\n"
            "UPDATE a, b SET a.`x` = 1, b.`y` = 2 WHERE a.`id` = b.`id`;\n"
        )
        sql = _wrap(body, guard="if_not_exists")
        result = _parse_sql(sql)
        _assert_shape(self, result)
        updates = _ops_by_kind(result, "update")
        self.assertEqual(len(updates), 2)
        join_op = updates[0]
        self.assertIn("multi_table", join_op["flags"])
        self.assertIn("join", join_op["flags"])
        self.assertEqual(join_op["table"], "ev")
        self.assertEqual(join_op["alias"], "e")
        self.assertEqual(join_op["selector"]["type"], "join_derived")
        self.assertEqual(join_op["selector"]["source_tables"], ["ev", "cond"])
        self.assertEqual(
            join_op["writes"],
            [
                {"table": "ev", "columns": ["v"], "action": "update"},
                {"table": "cond", "columns": ["n"], "action": "update"},
            ],
        )
        self.assertEqual([a["target_table"] for a in join_op["assignments"]], ["ev", "cond"])
        self.assertTrue(any(r["table"] == "cond" and r["source"] == "join" for r in join_op["reads"]))

        comma_op = updates[1]
        self.assertIn("multi_table", comma_op["flags"])
        self.assertNotIn("join", comma_op["flags"])
        self.assertEqual(comma_op["selector"]["type"], "join_derived")
        self.assertEqual(comma_op["selector"]["source_tables"], ["a", "b"])
        self.assertEqual(
            [w["table"] for w in comma_op["writes"]],
            ["a", "b"],
        )

    def test_where_ast_compatibility_fields(self) -> None:
        body = (
            "UPDATE `t` SET `a` = 1\n"
            "WHERE `id` = 7 AND `name` IS NOT NULL AND `score` BETWEEN 1 AND 5\n"
            "  AND `kind` NOT IN (1, 2);"
        )
        sql = _wrap(body, guard="if_not_exists")
        result = _parse_sql(sql)
        _assert_shape(self, result)
        op = _ops_by_kind(result, "update")[0]
        sel = op["selector"]
        self.assertEqual(sel["type"], "predicate")
        self.assertEqual(sel["equality_columns"], ["id"])
        self.assertIn("id", sel["equality_values"])
        self.assertEqual(sel["equality_values"]["id"]["value"], "7")
        self.assertNotIn("kind", sel["in_values"])  # NOT IN is not a finite set
        nodes = list(_iter_nodes(sel["where"]))
        by_type = {}
        for node in nodes:
            by_type.setdefault(node.get("type"), []).append(node)
        self.assertTrue(by_type.get("comparison"))
        cmp_node = by_type["comparison"][0]
        self.assertEqual(cmp_node["op"], "=")
        self.assertEqual(cmp_node["operator"], "=")
        self.assertEqual(cmp_node["column"], "id")
        self.assertEqual(cmp_node["value"]["kind"], "literal")
        self.assertEqual(cmp_node["value"]["value"], "7")
        self.assertTrue(by_type.get("in"))
        in_node = by_type["in"][0]
        self.assertEqual(in_node["column"], "kind")
        self.assertTrue(in_node["not"])
        self.assertTrue(in_node["negated"])
        self.assertEqual(in_node["operator"], "NOT IN")
        self.assertTrue(by_type.get("is_not_null"))
        self.assertEqual(by_type["is_not_null"][0]["column"], "name")
        self.assertTrue(by_type.get("between"))
        between = by_type["between"][0]
        self.assertEqual(between["column"], "score")
        self.assertEqual(between["low"]["kind"], "literal")
        self.assertEqual(between["low"]["value"], "1")
        self.assertEqual(between["high"]["value"], "5")
        # Columns list is populated left-to-right.
        self.assertEqual(sel["columns"], ["id", "name", "score", "kind"])

    def test_delete_forms_and_selectors(self) -> None:
        body = (
            "DELETE FROM `t` WHERE `id` = 5;\n"
            "DELETE FROM `t` WHERE `id` IN (SELECT `id` FROM `other` WHERE `flag` = 1);\n"
            "DELETE t1 FROM t1 JOIN t2 ON t2.`id` = t1.`id` WHERE t2.`x` = 1;\n"
            "DELETE FROM t1 USING t1 JOIN t2 ON t2.`id` = t1.`id` WHERE t2.`x` = 2;\n"
            "DELETE FROM `t` ORDER BY `id` LIMIT 3;\n"
            "DELETE FROM `t`;\n"
        )
        sql = _wrap(body, guard="if_not_exists")
        result = _parse_sql(sql)
        _assert_shape(self, result)
        deletes = _ops_by_kind(result, "delete")
        self.assertEqual(len(deletes), 6)
        self.assertTrue(all(op["effective"] for op in deletes))

        single = deletes[0]
        self.assertEqual(single["writes"], [{"table": "t", "columns": [], "action": "delete"}])
        self.assertEqual(single["selector"]["type"], "predicate")
        self.assertEqual(single["selector"]["equality_columns"], ["id"])
        self.assertEqual(single["reads"], [{"table": "t", "columns": ["id"], "source": "where"}])

        sub = deletes[1]
        self.assertEqual(sub["selector"]["type"], "subquery_derived")
        self.assertIn("subquery", sub["flags"])
        self.assertEqual(sub["selector"]["source_tables"], ["t", "other"])
        self.assertTrue(any(r["table"] == "other" and r["source"] == "subquery" for r in sub["reads"]))

        multi1 = deletes[2]
        self.assertIn("multi_table", multi1["flags"])
        self.assertIn("join", multi1["flags"])
        self.assertEqual(multi1["writes"], [{"table": "t1", "columns": [], "action": "delete"}])
        self.assertEqual(multi1["selector"]["type"], "join_derived")
        self.assertEqual(multi1["selector"]["source_tables"], ["t1", "t2"])

        multi2 = deletes[3]
        self.assertIn("multi_table", multi2["flags"])
        self.assertEqual(multi2["writes"], [{"table": "t1", "columns": [], "action": "delete"}])
        self.assertEqual(multi2["selector"]["type"], "join_derived")

        limited = deletes[4]
        self.assertEqual(limited["selector"]["type"], "all_rows")
        self.assertIn("order_by", limited["flags"])
        self.assertIn("limit", limited["flags"])

        all_rows = deletes[5]
        self.assertEqual(all_rows["selector"]["type"], "all_rows")
        self.assertEqual(all_rows["writes"], [{"table": "t", "columns": [], "action": "delete"}])


class ParserDDLAndStatementTests(unittest.TestCase):
    def test_create_alter_index_truncate_drop_ddl(self) -> None:
        body = (
            "DROP TABLE IF EXISTS `tmp_a`;\n"
            "CREATE TEMPORARY TABLE `tmp_a` (\n"
            "  `id` int(11) unsigned NOT NULL AUTO_INCREMENT,\n"
            "  `name` varchar(64) NOT NULL DEFAULT '' COMMENT 'x;y',\n"
            "  `score` decimal(10,2) DEFAULT '0.00',\n"
            "  `flag` tinyint(1) DEFAULT 0,\n"
            "  PRIMARY KEY (`id`),\n"
            "  UNIQUE KEY `uq_name` (`name`),\n"
            "  KEY `idx_score` (`score`, `flag`),\n"
            "  CONSTRAINT `fk_ref` FOREIGN KEY (`id`) REFERENCES `other` (`id`)\n"
            ") ENGINE=InnoDB;\n"
            "CREATE TABLE IF NOT EXISTS `tmp_b` (`k` varchar(10) PRIMARY KEY, `u` int UNIQUE);\n"
            "ALTER TABLE `tmp_a` ADD COLUMN `note` text NULL AFTER `name`, DROP COLUMN `flag`,\n"
            "  MODIFY COLUMN `score` decimal(12,2) NOT NULL DEFAULT '1.00',\n"
            "  CHANGE COLUMN `name` `title` varchar(80) NOT NULL,\n"
            "  ADD UNIQUE KEY `uq_title` (`title`), DROP PRIMARY KEY,\n"
            "  ADD PRIMARY KEY (`id`, `title`), ENGINE=InnoDB;\n"
            "CREATE UNIQUE INDEX `ix_tmp` ON `tmp_a` (`title`);\n"
            "DROP INDEX `ix_tmp` ON `tmp_a`;\n"
            "TRUNCATE TABLE `tmp_a`;\n"
            "DROP TEMPORARY TABLE `tmp_a`;\n"
        )
        sql = _wrap(body, guard="if_not_exists")
        result = _parse_sql(sql)
        _assert_shape(self, result)
        mig = result["migration"]
        self.assertEqual(mig["unresolved_count"], 0)
        self.assertEqual(mig["parse_status"], "parsed")

        create_ops = _ops_by_kind(result, "create_table")
        self.assertEqual(len(create_ops), 2)
        c1, c2 = create_ops
        self.assertEqual(c1["table"], "tmp_a")
        self.assertEqual(c1["writes"], [{"table": "tmp_a", "columns": ["id", "name", "score", "flag"], "action": "create"}])
        ddl = c1["ddl"]
        self.assertEqual(ddl["action"], "create_table")
        self.assertEqual(ddl["table"], "tmp_a")
        self.assertTrue(ddl["temporary"])
        self.assertFalse(ddl["if_not_exists"])
        ct = ddl["create_table"]
        self.assertEqual(ct["primary_key"], ["id"])
        self.assertEqual(ct["unique_keys"], [{"name": "uq_name", "columns": ["name"]}])
        self.assertEqual(ct["keys"], [{"name": "idx_score", "columns": ["score", "flag"]}])
        self.assertEqual(
            ct["foreign_keys"],
            [{"name": "fk_ref", "columns": ["id"], "ref_table": "other", "ref_columns": ["id"]}],
        )
        cols = {c["name"]: c for c in ct["columns"]}
        self.assertEqual(cols["id"]["type"], "int(11) unsigned")
        self.assertFalse(cols["id"]["nullable"])
        self.assertTrue(cols["id"]["auto_increment"])
        self.assertEqual(cols["name"]["type"], "varchar(64)")
        self.assertFalse(cols["name"]["nullable"])
        self.assertEqual(cols["name"]["default"]["value"], "")
        self.assertEqual(cols["score"]["type"], "decimal(10,2)")
        self.assertTrue(cols["flag"]["nullable"])
        self.assertIn("temporary", c1["flags"])
        self.assertEqual(c1["selector"]["type"], "all_rows")
        self.assertEqual(c1["selector"]["reason"], "ddl")

        self.assertEqual(c2["table"], "tmp_b")
        self.assertTrue(c2["ddl"]["if_not_exists"])
        ct2 = c2["ddl"]["create_table"]
        self.assertEqual(ct2["primary_key"], ["k"])
        self.assertEqual(ct2["unique_keys"], [{"name": None, "columns": ["u"]}])
        self.assertFalse({c["name"]: c for c in ct2["columns"]}["k"]["nullable"])

        alter_ops = _ops_by_kind(result, "alter_table")
        self.assertEqual(len(alter_ops), 1)
        alter = alter_ops[0]
        specs = alter["ddl"]["alter_specs"]
        actions = [s["action"] for s in specs]
        self.assertEqual(
            actions,
            [
                "add_column",
                "drop_column",
                "modify_column",
                "change_column",
                "add_unique_key",
                "drop_primary_key",
                "add_primary_key",
                "table_option",
            ],
        )
        self.assertEqual(specs[0]["column"], "note")
        self.assertEqual(specs[0]["position"], {"after": "name"})
        self.assertEqual(specs[1]["column"], "flag")
        self.assertEqual(specs[2]["column"], "score")
        self.assertEqual(specs[2]["definition"]["type"], "decimal(12,2)")
        self.assertEqual(specs[2]["definition"]["nullable"], False)
        self.assertEqual(specs[3]["old_name"], "name")
        self.assertEqual(specs[3]["column"], "title")
        self.assertEqual(specs[4]["columns"], ["title"])
        self.assertEqual(specs[6]["columns"], ["id", "title"])
        self.assertEqual(alter["writes"][0]["action"], "alter")

        create_idx = _ops_by_kind(result, "create_index")[0]
        self.assertEqual(create_idx["table"], "tmp_a")
        self.assertTrue(create_idx["ddl"]["unique"])
        self.assertEqual(create_idx["ddl"]["index_columns"], ["title"])
        self.assertEqual(create_idx["writes"], [{"table": "tmp_a", "columns": ["title"], "action": "create_index"}])

        drop_idx = _ops_by_kind(result, "drop_index")[0]
        self.assertEqual(drop_idx["ddl"]["index_name"], "ix_tmp")
        self.assertEqual(drop_idx["writes"], [{"table": "tmp_a", "columns": [], "action": "drop_index"}])

        trunc = _ops_by_kind(result, "truncate")[0]
        self.assertEqual(trunc["ddl"]["action"], "truncate")
        self.assertEqual(trunc["writes"], [{"table": "tmp_a", "columns": [], "action": "truncate"}])

        drops = _ops_by_kind(result, "drop_table")
        self.assertEqual(len(drops), 2)
        self.assertTrue(drops[0]["ddl"]["if_exists"])
        self.assertFalse(drops[0]["ddl"]["temporary"])
        self.assertTrue(drops[1]["ddl"]["temporary"])

    def test_prepare_execute_transaction_call_other_and_top_level_sql(self) -> None:
        body = (
            "PREPARE stmt FROM @sql;\n"
            "EXECUTE stmt;\n"
            "DEALLOCATE PREPARE stmt;\n"
            "START TRANSACTION;\n"
            "COMMIT;\n"
            "SET @v = 5;\n"
            "SET @s = IF(@v > 0, 'yes', 'no');\n"
            "CALL other_proc(1);\n"
            "DO 0;\n"
        )
        sql = _wrap(body, guard="if_not_exists")
        result = _parse_sql(sql)
        _assert_shape(self, result)
        self.assertEqual(result["migration"]["unresolved_count"], 0)
        self.assertEqual(len(_ops_by_kind(result, "prepare")), 1)
        self.assertEqual(len(_ops_by_kind(result, "execute")), 1)
        self.assertEqual(len(_ops_by_kind(result, "deallocate")), 1)
        self.assertEqual(len(_ops_by_kind(result, "transaction")), 2)
        self.assertEqual(len(_ops_by_kind(result, "call")), 2)  # wrapper CALL + body CALL
        self.assertEqual(len(_ops_by_kind(result, "other")), 1)
        for kind in ("prepare", "execute", "deallocate"):
            op = _ops_by_kind(result, kind)[0]
            self.assertTrue(op["effective"])
            self.assertIn("dynamic_sql", op["flags"])
            self.assertEqual(op["confidence"], "static_symbolic")
            self.assertEqual(op["condition"]["guard_form"], "if_not_exists")
        body_call = [op for op in _ops_by_kind(result, "call") if op["effective"]][0]
        self.assertIn("opaque_call", body_call["flags"])
        other = _ops_by_kind(result, "other")[0]
        self.assertIn("do_statement", other["flags"])
        sets = _ops_by_kind(result, "set_variable")
        self.assertEqual(len(sets), 2)
        self.assertEqual(sets[0]["assignments"][0]["column"], "@v")
        self.assertEqual(sets[0]["confidence"], "static_conditional")
        self.assertEqual(sets[1]["assignments"][0]["value"]["kind"], "expression")

        # Standalone SQL without a procedure wrapper executes unconditionally.
        plain = _parse_sql("UPDATE `t` SET `a` = 1 WHERE `id` = 2;")
        _assert_shape(self, plain)
        op = plain["operations"][0]
        self.assertTrue(op["effective"])
        self.assertEqual(op["role"], "effective")
        self.assertIsNone(op["condition"])
        self.assertEqual(op["confidence"], "static_exact")
        self.assertEqual(plain["migration"]["guard_form"], "none")
        self.assertEqual(plain["migration"]["parse_status"], "parsed")

    def test_unresolved_malformed_unknown_and_unterminated(self) -> None:
        sql = _wrap(
            "UPDATE `t` SET `a` = 1 WHERE `id` = 2;\nFROBNICATE TABLE `x`;\n",
            guard="if_not_exists",
        )
        result = _parse_sql(sql)
        _assert_shape(self, result)
        mig = result["migration"]
        self.assertEqual(mig["unresolved_count"], 1)
        self.assertEqual(mig["parse_status"], "partial")
        unresolved = [op for op in result["operations"] if op["parse_status"] == "unresolved"]
        self.assertEqual(len(unresolved), 1)
        bad = unresolved[0]
        self.assertEqual(bad["kind"], "unresolved")
        self.assertEqual(bad["confidence"], "unresolved")
        self.assertTrue(bad["effective"])
        self.assertIn("FROBNICATE", bad["raw_excerpt"])
        self.assertTrue(any(d["code"] == "unsupported_statement" for d in bad["diagnostics"]))
        self.assertTrue(any(d["code"] == "unsupported_statement" for d in mig["diagnostics"]))
        # Valid sibling statement still parsed.
        self.assertEqual(len(_ops_by_kind(result, "update")), 1)

        plain_bad = _parse_sql("UPDATE `t` SET;")
        _assert_shape(self, plain_bad)
        self.assertEqual(plain_bad["migration"]["parse_status"], "unresolved")
        self.assertEqual(plain_bad["migration"]["unresolved_count"], 1)
        bad_op = plain_bad["operations"][0]
        self.assertEqual(bad_op["kind"], "unresolved")
        self.assertEqual(bad_op["parse_status"], "unresolved")
        self.assertTrue(any(d["code"] == "malformed_update" for d in bad_op["diagnostics"]))

        proc_bad = _parse_sql(
            "DROP PROCEDURE IF EXISTS add_migration;\n"
            "DELIMITER ??\n"
            "CREATE PROCEDURE `add_migration`()\n"
            "BEGIN\n"
            "UPDATE t SET a = 1 WHERE id = 2;\n"
        )
        _assert_shape(self, proc_bad)
        create_ops = _ops_by_kind(proc_bad, "create_procedure")
        self.assertEqual(len(create_ops), 1)
        self.assertEqual(create_ops[0]["parse_status"], "unresolved")
        self.assertEqual(create_ops[0]["confidence"], "unresolved")
        self.assertTrue(any(d["code"] == "procedure_body_unparseable" for d in create_ops[0]["diagnostics"]))

        # Unterminated string: preserve the operation and a diagnostic.
        unterminated = _parse_sql("UPDATE `t` SET `a` = 'oops WHERE `id` = 2;")
        _assert_shape(self, unterminated)
        op = _ops_by_kind(unterminated, "update")[0]
        self.assertEqual(op["parse_status"], "partial")
        self.assertTrue(any(d["code"] == "unterminated_string" for d in op["diagnostics"]))
        self.assertGreaterEqual(unterminated["migration"]["unresolved_count"], 0)

    def test_unbalanced_where_parentheses_partial(self) -> None:
        sql = _wrap("UPDATE `t` SET `a` = 1 WHERE (`id` = 2;", guard="if_not_exists")
        result = _parse_sql(sql)
        _assert_shape(self, result)
        updates = _ops_by_kind(result, "update")
        self.assertEqual(len(updates), 1)
        op = updates[0]
        self.assertEqual(op["parse_status"], "partial")
        self.assertTrue(any(d["code"] == "where_expression_unparsed" for d in op["diagnostics"]))
        self.assertEqual(op["selector"]["type"], "predicate")
        self.assertEqual(op["selector"]["where"]["type"], "raw")


class ParserSafetyAndEncodingTests(unittest.TestCase):
    def test_bom_crlf_and_source_offsets(self) -> None:
        sql = _wrap("UPDATE `t` SET `a` = 1 WHERE `id` = 2;", guard="if_not_exists")
        sql_crlf = sql.replace("\n", "\r\n")
        raw = b"\xef\xbb\xbf" + sql_crlf.encode("utf-8")
        result = _parse_sql("", raw_bytes=raw)
        mig = result["migration"]
        self.assertTrue(mig["has_bom"])
        self.assertEqual(mig["encoding"], "utf-8")
        self.assertEqual(mig["line_ending"], "crlf")
        self.assertEqual(mig["unresolved_count"], 0)
        decoded = "\ufeff" + sql_crlf
        update = _ops_by_kind(result, "update")[0]
        start = update["source"]["start_offset"]
        end = update["source"]["end_offset"]
        self.assertLess(start, end)
        self.assertLessEqual(end, len(decoded))
        self.assertTrue(decoded[start:end].startswith("UPDATE"))
        self.assertEqual(update["source"]["statement_sha256"], sha256_text(decoded[start:end]))
        # Encoding LF file detection.
        lf = _parse_sql(sql)
        self.assertEqual(lf["migration"]["line_ending"], "lf")
        self.assertFalse(lf["migration"]["has_bom"])

    def test_scope_validation_rejects_unsafe_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = _make_cfg(root)
            migrations_dir = root / "sql" / "migrations"
            migrations_dir.mkdir(parents=True, exist_ok=True)
            inside = migrations_dir / "20260101000000_world.sql"
            inside.write_text("UPDATE t SET a=1;", encoding="utf-8")
            outside = root / "outside_world.sql"
            outside.write_text("UPDATE t SET a=1;", encoding="utf-8")

            bad_rel = DiscoveredMigration(
                migration_id="20260101000000_world",
                native_id="20260101000000",
                database="world",
                stream="world",
                filename="20260101000000_world.sql",
                relpath="sql/migrations/nested/20260101000000_world.sql",
                path=str(inside),
                order_index=1,
                sha256=sha256_bytes(inside.read_bytes()),
                bytes=inside.stat().st_size,
                strict_filename=True,
            )
            with self.assertRaises(ScopeError):
                parse_migration(bad_rel, cfg)

            bad_path = DiscoveredMigration(
                migration_id="20260101000000_world",
                native_id="20260101000000",
                database="world",
                stream="world",
                filename="20260101000000_world.sql",
                relpath="sql/migrations/20260101000000_world.sql",
                path=str(outside),
                order_index=1,
                sha256=sha256_bytes(outside.read_bytes()),
                bytes=outside.stat().st_size,
                strict_filename=True,
            )
            with self.assertRaises(ScopeError):
                parse_migration(bad_path, cfg)

            old_rel = DiscoveredMigration(
                migration_id="20260101000000_world",
                native_id="20260101000000",
                database="world",
                stream="world",
                filename="20260101000000_world.sql",
                relpath="sql/old_migrations/20260101000000_world.sql",
                path=str(inside),
                order_index=1,
                sha256=sha256_bytes(inside.read_bytes()),
                bytes=inside.stat().st_size,
                strict_filename=True,
            )
            with self.assertRaises(ScopeError):
                parse_migration(old_rel, cfg)


def _iter_nodes(node):
    stack = [node]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            yield cur
            for key in ("items", "args"):
                val = cur.get(key)
                if isinstance(val, list):
                    stack.extend(reversed([x for x in val if isinstance(x, dict)]))
            for key in ("item", "expr", "left", "right", "low", "high", "operand"):
                val = cur.get(key)
                if isinstance(val, dict):
                    stack.append(val)


class ParserRealFileSmokeTests(unittest.TestCase):
    """Read-only smoke checks against representative active migrations."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.repo_root = Path(__file__).resolve().parents[4]
        cls.migrations = cls.repo_root / "sql" / "migrations"

    def _parse_real(self, name: str) -> dict:
        path = self.migrations / name
        if not path.is_file():
            self.skipTest(f"real migration not present: {name}")
        cfg = Config(repo_root=self.repo_root)
        native_id, rest = name.split("_", 1)
        database = rest[: -len(".sql")]
        migration = DiscoveredMigration(
            migration_id=f"{native_id}_{database}",
            native_id=native_id,
            database=database,
            stream=database,
            filename=name,
            relpath=f"sql/migrations/{name}",
            path=str(path),
            order_index=1,
            sha256="",
            bytes=path.stat().st_size,
            strict_filename=True,
        )
        return parse_migration(migration, cfg)

    def test_count_guard_real_file(self) -> None:
        result = self._parse_real("20210515110157_world.sql")
        _assert_shape(self, result)
        mig = result["migration"]
        self.assertEqual(mig["guard_form"], "count_if_v0")
        self.assertEqual(mig["ledger_ids"], ["20210515110157"])
        self.assertEqual(mig["unresolved_count"], 0)
        self.assertEqual(mig["parse_status"], "parsed")
        self.assertTrue(_ops_by_kind(result, "update"))
        self.assertTrue(_ops_by_kind(result, "insert"))
        self.assertTrue(_ops_by_kind(result, "delete"))
        self.assertTrue(_ops_by_kind(result, "replace"))
        repeated = [op for op in _ops_by_kind(result, "update") if "repeated_assignment" in op["flags"]]
        self.assertTrue(repeated)
        self.assertTrue(all(op["condition"]["type"] == "ledger_guard" for op in _effective(result)))

    def test_if_not_exists_real_file(self) -> None:
        result = self._parse_real("20261219010400_world.sql")
        _assert_shape(self, result)
        mig = result["migration"]
        self.assertEqual(mig["guard_form"], "if_not_exists")
        self.assertEqual(mig["ledger_ids"], ["20261219010400"])
        self.assertIn("turtle-dump: on top", mig["markers"])
        self.assertEqual(mig["unresolved_count"], 0)
        eff = _effective(result)
        self.assertEqual(len(eff), 1)
        self.assertEqual(eff[0]["kind"], "insert_select")
        self.assertEqual(eff[0]["condition"]["ledger_id"], "20261219010400")

    def test_set_var_real_file(self) -> None:
        result = self._parse_real("20210703120537_world.sql")
        mig = result["migration"]
        self.assertEqual(mig["unresolved_count"], 0)
        self.assertEqual(mig["parse_status"], "parsed")
        set_ops = [op for op in _ops_by_kind(result, "set_variable") if op["effective"]]
        self.assertTrue(set_ops)
        self.assertTrue(all(op["assignments"] for op in set_ops))
        self.assertTrue(all(op["condition"]["type"] == "ledger_guard" for op in set_ops))

    def test_dynamic_sql_real_file(self) -> None:
        result = self._parse_real("20261218090000_characters.sql")
        mig = result["migration"]
        self.assertEqual(mig["unresolved_count"], 0)
        prepares = _ops_by_kind(result, "prepare")
        executes = _ops_by_kind(result, "execute")
        deallocates = _ops_by_kind(result, "deallocate")
        self.assertEqual(len(prepares), 46)
        self.assertEqual(len(executes), 46)
        self.assertEqual(len(deallocates), 46)
        for op in prepares + executes + deallocates:
            self.assertIn("dynamic_sql", op["flags"])
            self.assertTrue(op["effective"])
        self.assertEqual(_ops_by_kind(result, "set_variable")[0]["assignments"][0]["value"]["kind"], "expression")

    def test_transaction_real_file(self) -> None:
        result = self._parse_real("20261215114000_world.sql")
        mig = result["migration"]
        self.assertEqual(mig["guard_form"], "count_if_v0")
        self.assertEqual(mig["ledger_ids"], ["20261215114000"])
        self.assertEqual(mig["unresolved_count"], 0)
        tx = _ops_by_kind(result, "transaction")
        self.assertEqual(len(tx), 2)
        self.assertTrue(all(op["effective"] for op in tx))
        self.assertTrue(all(op["condition"]["ledger_id"] == "20261215114000" for op in tx))

    def test_ddl_real_file(self) -> None:
        result = self._parse_real("20210731083000_world.sql")
        mig = result["migration"]
        self.assertEqual(mig["unresolved_count"], 0)
        self.assertEqual(mig["parse_status"], "parsed")
        create = _ops_by_kind(result, "create_table")[0]
        self.assertEqual(create["table"], "warden_scans")
        self.assertEqual(create["ddl"]["create_table"]["primary_key"], [])
        self.assertEqual(
            create["ddl"]["create_table"]["unique_keys"],
            [{"name": "id", "columns": ["id"]}],
        )
        self.assertTrue(_ops_by_kind(result, "drop_table"))
        self.assertTrue(_ops_by_kind(result, "insert"))


if __name__ == "__main__":
    unittest.main()
