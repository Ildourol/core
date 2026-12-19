"""Unit tests for the migration index CLI and reporting helpers.

All mutating/query commands run against temporary fixture repositories only.
No test opens, scans, lists or executes any real migration or old_migrations
directory.
"""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

from migration_index import cli, reporting
from migration_index.model import (
    EXIT_BLOCKED,
    EXIT_CHECK_FAILED,
    EXIT_INVALID,
    EXIT_OK,
    EXIT_STALE,
    EXIT_UNAVAILABLE,
)
from migration_index.util import ConfigError, ScopeError, canonical_json, pretty_json


DIGEST_A = "a" * 64
DIGEST_B = "b" * 64


def fake_module(name: str, **attrs):
    mod = types.ModuleType(f"migration_index.{name}")
    for key, value in attrs.items():
        setattr(mod, key, value)
    return mod


def run_cli(argv):
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(pretty_json(obj), encoding="utf-8", newline="\n")


def write_jsonl(path: Path, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(canonical_json(row) + "\n")


def make_repo(test: unittest.TestCase) -> Path:
    tmp = tempfile.TemporaryDirectory(prefix="mi_cli_test_")
    test.addCleanup(tmp.cleanup)
    root = Path(tmp.name)
    (root / ".migration-index-fixture").write_text("fixture\n", encoding="utf-8", newline="\n")
    cfg_dir = root / "tools" / "migration_index"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "config.toml").write_text(
        "[safety]\nfixture_mode = true\n", encoding="utf-8", newline="\n"
    )
    return root


def generated_dir(root: Path) -> Path:
    return root / "tools" / "migration_index" / "generated"


def write_manifest(root: Path, artifact_names, *, counts=None) -> None:
    artifacts = {name: {"sha256": "0" * 64, "bytes": 0} for name in artifact_names}
    manifest = {
        "schema_version": 1,
        "tool_version": "0.1.0",
        "parser_version": "1.0",
        "ordering_policy": "native_cmake_glob_lexicographic_v1",
        "config_fingerprint": "f" * 64,
        "corpus_digest": "c" * 64,
        "input_fingerprint": "i" * 64,
        "counts": counts
        or {
            "files": 1,
            "bytes": 100,
            "statements": 3,
            "operations": 3,
            "effective_operations": 3,
            "unresolved_operations": 0,
            "dependencies": 1,
            "findings": 1,
        },
        "streams": {"world": {"files": 1, "operations": 3}},
        "scope": {"active_root": "sql/migrations"},
        "artifacts": artifacts,
    }
    write_json(generated_dir(root) / "manifest.json", manifest)


def base_schema():
    return {
        "world": {
            "tables": {
                "creature": {
                    "name": "creature",
                    "columns": [
                        {"name": "guid", "type": "int", "nullable": False, "default": None, "auto_increment": False},
                        {"name": "name", "type": "varchar", "nullable": True, "default": None, "auto_increment": False},
                        {"name": "level", "type": "int", "nullable": True, "default": None, "auto_increment": False},
                    ],
                    "primary_key": ["guid"],
                    "unique_keys": [],
                    "keys": [],
                    "foreign_keys": [],
                    "source": "baseline",
                }
            }
        }
    }


MIGRATION_PATH = "sql/migrations/20240101000000_world.sql"


def make_ops():
    source_a = {
        "path": MIGRATION_PATH,
        "start_line": 1,
        "end_line": 2,
        "start_offset": 0,
        "end_offset": 42,
        "statement_sha256": "1" * 64,
    }
    source_b = dict(source_a, start_line=3, end_line=4, start_offset=42, end_offset=84)
    source_c = dict(source_a, start_line=5, end_line=6, start_offset=84, end_offset=126)
    base = {
        "migration_id": "20240101000000_world",
        "path": MIGRATION_PATH,
        "database": "world",
        "stream": "world",
        "operation_ordinal": 1,
        "role": "effective",
        "effective": True,
        "assignments": [],
        "insert": None,
        "reads": [],
        "flags": [],
        "diagnostics": [],
        "ddl": None,
        "raw_excerpt": "UPDATE creature SET name='Old' WHERE guid=1",
    }
    op_a = dict(
        base,
        id="op_a",
        statement_ordinal=1,
        kind="update",
        table="creature",
        target_database="world",
        writes=[{"table": "creature", "columns": ["name"], "action": "update"}],
        selector={
            "type": "exact_single_key",
            "table": "creature",
            "key_columns": ["guid"],
            "key_values": [{"kind": "literal", "value_type": "number", "value": "1", "raw": "1"}],
            "evidence": "schema",
            "key_kind": "primary",
            "raw": "guid=1",
        },
        assignments=[
            {
                "column": "name",
                "value": {"kind": "literal", "value_type": "string", "value": "Old", "raw": "'Old'"},
                "target_table": "creature",
                "ordinal": 1,
            }
        ],
        condition=None,
        parse_status="parsed",
        confidence="static_conditional",
        source=source_a,
    )
    op_b = dict(
        base,
        id="op_b",
        statement_ordinal=2,
        kind="update",
        table="creature",
        target_database="world",
        writes=[{"table": "creature", "columns": ["name"], "action": "update"}],
        selector=op_a["selector"],
        assignments=[
            {
                "column": "name",
                "value": {"kind": "literal", "value_type": "string", "value": "New", "raw": "'New'"},
                "target_table": "creature",
                "ordinal": 1,
            }
        ],
        condition=None,
        parse_status="parsed",
        confidence="static_conditional",
        source=source_b,
    )
    op_c = dict(
        base,
        id="op_c",
        statement_ordinal=3,
        kind="update",
        table="creature",
        target_database="world",
        writes=[{"table": "creature", "columns": ["level"], "action": "update"}],
        selector={
            "type": "predicate",
            "table": "creature",
            "where": None,
            "columns": ["level"],
            "raw": "level > 10",
            "equality_columns": [],
            "in_values": [],
            "evidence": "where",
        },
        assignments=[
            {
                "column": "level",
                "value": {"kind": "literal", "value_type": "number", "value": "10", "raw": "10"},
                "target_table": "creature",
                "ordinal": 1,
            }
        ],
        condition=None,
        parse_status="parsed",
        confidence="static_conditional",
        source=source_c,
    )
    return [op_a, op_b, op_c]


def make_lineage_entries():
    key_columns = ["guid"]
    key_values = [{"kind": "literal", "value_type": "number", "value": "1", "raw": "1"}]
    common = {
        "database": "world",
        "table": "creature",
        "migration_id": "20240101000000_world",
        "key_columns": key_columns,
        "key_values": key_values,
        "key_signature": "guid=1",
        "column": "name",
        "condition": None,
        "source": {
            "path": MIGRATION_PATH,
            "start_line": 1,
            "end_line": 2,
            "start_offset": 0,
            "end_offset": 42,
            "statement_sha256": "1" * 64,
        },
        "evidence": "static_conditional",
        "confidence": "static_conditional",
        "path": MIGRATION_PATH,
        "statement_ordinal": 1,
        "operation_ordinal": 1,
    }
    e1 = dict(
        common,
        operation_id="op_a",
        sequence=1,
        event_type="update",
        action="set",
        scope="proven_record",
        value={"kind": "literal", "value_type": "string", "value": "Old", "raw": "'Old'"},
        notes=None,
    )
    e2 = dict(
        common,
        operation_id="op_b",
        statement_ordinal=2,
        source=dict(common["source"], start_line=3, end_line=4, start_offset=42, end_offset=84),
        sequence=2,
        event_type="update",
        action="set",
        scope="proven_record",
        value={"kind": "literal", "value_type": "string", "value": "New", "raw": "'New'"},
        notes=None,
    )
    broad = dict(
        common,
        operation_id="op_c",
        statement_ordinal=3,
        column=None,
        key_columns=[],
        key_values=[],
        key_signature=None,
        sequence=3,
        event_type="update",
        action="set",
        scope="broad",
        value={"kind": "literal", "value_type": "number", "value": "10", "raw": "10"},
        notes="broad predicate update",
    )
    return [e1, e2, broad]


def make_migrations():
    return [
        {
            "id": "20240101000000_world",
            "native_id": "20240101000000",
            "database": "world",
            "stream": "world",
            "path": MIGRATION_PATH,
            "sha256": DIGEST_A,
            "bytes": 200,
            "encoding": "utf-8",
            "has_bom": False,
            "guard_form": "procedure",
            "ledger_ids": ["20240101000000"],
            "markers": [],
            "statement_count": 3,
            "inner_statement_count": 3,
            "operation_count": 3,
            "effective_operation_count": 3,
            "unresolved_count": 0,
            "parse_status": "parsed",
            "diagnostics": [],
            "order_index": 1,
        }
    ]


def make_dependencies():
    return [
        {
            "id": "dep_1",
            "type": "write_after_write",
            "from_operation": "op_a",
            "to_operation": "op_b",
            "from_migration": "20240101000000_world",
            "to_migration": "20240101000000_world",
            "database": "world",
            "table": "creature",
            "columns": ["name"],
            "selector": {
                "type": "exact_single_key",
                "table": "creature",
                "key_columns": ["guid"],
                "key_values": [{"kind": "literal", "value_type": "number", "value": "1", "raw": "1"}],
            },
            "provenance": "proven",
            "confidence": "static_exact",
            "reason": "later update to same record/column",
        }
    ]


def make_findings():
    return [
        {
            "id": "find_override_1",
            "category": "sequential_override",
            "severity": "medium",
            "confidence": "static_conditional",
            "title": "Sequential override on creature.name",
            "explanation": "later update changes name",
            "involved_operations": ["op_a", "op_b"],
            "involved_migrations": ["20240101000000_world"],
            "source_locations": [
                {
                    "path": MIGRATION_PATH,
                    "start_line": 1,
                    "end_line": 2,
                    "operation_id": "op_a",
                    "migration_id": "20240101000000_world",
                }
            ],
            "suggested_review": "confirm intended final value",
            "suppressed": False,
            "suppression": None,
            "database": "world",
            "table": "creature",
            "columns": ["name"],
            "metadata": {},
        },
        {
            "id": "find_info_suppressed",
            "category": "same_value_rewrite",
            "severity": "low",
            "confidence": "static_exact",
            "title": "Suppressed low finding",
            "explanation": "kept visible",
            "involved_operations": [],
            "involved_migrations": [],
            "source_locations": [],
            "suggested_review": None,
            "suppressed": True,
            "suppression": {"rationale": "known", "owner": "owner", "expires": None},
            "database": "characters",
            "table": "characters",
            "columns": [],
            "metadata": {},
        },
    ]


def make_overrides():
    return [
        {
            "id": "ov_1",
            "kind": "sequential_override",
            "database": "world",
            "table": "creature",
            "key_columns": ["guid"],
            "key_values": [{"kind": "literal", "value_type": "number", "value": "1", "raw": "1"}],
            "column": "name",
            "operation_id": "op_b",
            "migration_id": "20240101000000_world",
            "evidence": "static_conditional",
            "source": make_ops()[1]["source"],
            "path": MIGRATION_PATH,
        }
    ]


def setup_fixture(
    root: Path,
    *,
    with_lineage: bool = True,
    with_schema: bool = True,
    operations=None,
    lineage_entries=None,
    extra_artifacts: bool = False,
) -> None:
    ops = make_ops() if operations is None else operations
    gdir = generated_dir(root)
    gdir.mkdir(parents=True, exist_ok=True)
    names = ["migrations.jsonl", "operations.jsonl", "dependencies.jsonl", "findings.jsonl"]
    write_jsonl(gdir / "migrations.jsonl", make_migrations())
    write_jsonl(gdir / "operations.jsonl", ops)
    write_jsonl(gdir / "dependencies.jsonl", make_dependencies())
    write_jsonl(gdir / "findings.jsonl", make_findings())
    if with_lineage:
        names.append("lineage.jsonl")
        write_jsonl(
            gdir / "lineage.jsonl",
            make_lineage_entries() if lineage_entries is None else lineage_entries,
        )
    if extra_artifacts:
        names.extend(["overrides.jsonl", "coverage.json", "consolidation_candidates.jsonl"])
        write_jsonl(gdir / "overrides.jsonl", make_overrides())
        write_json(gdir / "coverage.json", {"schema_version": 1})
        write_jsonl(gdir / "consolidation_candidates.jsonl", make_candidates())
    if with_schema:
        names.append("schema_catalog.json")
        write_json(gdir / "schema_catalog.json", base_schema())
    write_manifest(root, names)
    # SQL file for explain tests (fixture only).
    migrations_dir = root / "sql" / "migrations"
    migrations_dir.mkdir(parents=True, exist_ok=True)
    sql_text = (
        "UPDATE `creature` SET `name`='Old' WHERE `guid`=1;\n"
        "UPDATE `creature` SET `name`='New' WHERE `guid`=1;\n"
        "UPDATE `creature` SET `level`=10 WHERE `level` > 10;\n"
    )
    (migrations_dir / "20240101000000_world.sql").write_text(
        sql_text, encoding="utf-8", newline="\n"
    )


def make_candidates():
    return [
        {
            "id": "cand_1",
            "type": "exact_duplicate",
            "classification": "duplicate",
            "proof_status": "proven",
            "status": "eligible",
            "database": "world",
            "table": "creature",
            "key_columns": ["guid"],
            "key_values": [],
            "columns": ["name"],
            "files": [MIGRATION_PATH],
            "involved_operations": ["op_a"],
            "lineage": [],
            "original_sql": "UPDATE creature SET name='Old' WHERE guid=1;",
            "proposed_edit": [],
            "source_spans": [make_ops()[0]["source"]],
            "dependency_edges": [],
            "eligibility": {MIGRATION_PATH: {"eligible": True, "status": "unreleased-confirmed", "reasons": []}},
            "confidence": "static_exact",
            "risks": [],
            "estimated_reduction": {"files": 1, "statements": 1},
            "required_verification": ["mariadb-disposable"],
            "recommendation": "prune duplicate assignment",
            "blockers": [],
            "reason": "same value rewrite",
        }
    ]


def make_plan(plan_id="plan_test_1", *, plan_kind="consolidation", digest=DIGEST_A):
    return {
        "plan_id": plan_id,
        "plan_kind": plan_kind,
        "schema_version": 1,
        "tool_version": "0.1.0",
        "created_at": "2026-01-01T00:00:00Z",
        "target_head": "0" * 40,
        "active_corpus_digest": "c" * 64,
        "config_fingerprint": "f" * 64,
        "schema_fingerprint": {"schema_version": 1},
        "candidate_ids": ["cand_1"],
        "strategy": "prune",
        "target": None,
        "files": [
            {
                "path": MIGRATION_PATH,
                "action": "modify",
                "before_sha256": DIGEST_B,
                "after_sha256": "e" * 64,
                "patch": "--- a/sql/migrations/20240101000000_world.sql\n+++ b/sql/migrations/20240101000000_world.sql\n@@ -1 +1 @@\n-UPDATE x;\n+UPDATE y;\n",
                "edits": [],
            }
        ],
        "affected_paths": [MIGRATION_PATH],
        "before_hashes": {MIGRATION_PATH: DIGEST_B},
        "after_hashes": {MIGRATION_PATH: "e" * 64},
        "intended_effects": ["prune redundant assignment"],
        "expected_differences": [],
        "eligibility_evidence": {},
        "dependency_analysis": {},
        "verification_requirements": ["mariadb-disposable"],
        "verification_required": True,
        "rollback_feasibility": {"feasible": True},
        "owner_reason": "remove redundant assignment",
        "approval_scope": "single-plan-bound",
        "plan_digest": digest,
        "created_by": "owner",
    }


class FakeStorageMixin:
    def fake_storage(self, **attrs):
        defaults = {"load_index": lambda cfg: {"ok": True}}
        defaults.update(attrs)
        return fake_module("storage", **defaults)


# ---------------------------------------------------------------------------
# Help, usage, routing, envelope, exit codes
# ---------------------------------------------------------------------------


class CliParserAndRoutingTests(unittest.TestCase):
    COMMANDS = [
        ("build", ["build"]),
        ("check", ["check"]),
        ("stats", ["stats"]),
        ("list", ["list", "--database", "world"]),
        ("table", ["table", "--database", "world", "--table", "creature"]),
        ("record", ["record", "--database", "world", "--table", "creature", "--key", "guid=1"]),
        ("column", ["column", "--database", "world", "--table", "creature", "--column", "name"]),
        ("explain", ["explain", "--operation", "op_a"]),
        ("overrides", ["overrides", "--database", "world"]),
        ("conflicts", ["conflicts", "--severity", "high", "--database", "world"]),
        ("dependencies", ["dependencies", "--migration", "20240101000000_world"]),
        ("coverage", ["coverage"]),
        ("verify", ["verify", "--profile", "profile.toml", "--plan", "plan_test_1"]),
        ("consolidation audit", ["consolidation", "audit", "--database", "world"]),
        ("consolidation show", ["consolidation", "show", "cand_1"]),
        (
            "consolidation plan",
            ["consolidation", "plan", "--candidate", "cand_1", "--strategy", "prune"],
        ),
        (
            "edit plan",
            ["edit", "plan", "--file", MIGRATION_PATH, "--patch", "patch.diff", "--reason", "r"],
        ),
        ("plan show", ["plan", "show", "plan_test_1"]),
        ("plan verify", ["plan", "verify", "plan_test_1", "--profile", "profile.toml"]),
        (
            "plan apply",
            ["plan", "apply", "plan_test_1", "--approve-digest", DIGEST_A, "--actor", "owner"],
        ),
        ("history list", ["history", "list"]),
        ("history show", ["history", "show", "tx_1"]),
        ("history diff", ["history", "diff", "tx_1"]),
        ("history verify", ["history", "verify"]),
        ("rollback plan", ["rollback", "plan", "tx_1"]),
        ("rollback verify", ["rollback", "verify", "plan_rb_1", "--profile", "profile.toml"]),
        (
            "rollback apply",
            ["rollback", "apply", "plan_rb_1", "--approve-digest", DIGEST_B, "--actor", "owner"],
        ),
        ("recovery status", ["recovery", "status"]),
        ("recovery restore", ["recovery", "restore", "tx_1", "--actor", "owner"]),
    ]

    def test_help_and_version(self):
        code, out, err = run_cli(["--help"])
        self.assertEqual(code, 0)
        self.assertIn("migration-index", out)
        for token in ("build", "check", "record", "consolidation", "plan", "rollback", "recovery"):
            self.assertIn(token, out)
        self.assertIn("Exit codes", out)
        code, out, err = run_cli(["record", "--help"])
        self.assertEqual(code, 0)
        self.assertIn("--key", out)
        self.assertIn("--column", out)
        code, out, err = run_cli(["plan", "apply", "--help"])
        self.assertEqual(code, 0)
        self.assertIn("--approve-digest", out)
        self.assertIn("--actor", out)
        code, out, err = run_cli(["--version"])
        self.assertEqual(code, 0)
        self.assertIn("migration-index", out)

    def test_no_command_fallback(self):
        code, out, err = run_cli([])
        self.assertEqual(code, EXIT_INVALID)
        self.assertIn("usage:", err)
        self.assertIn("command is required", err)
        code, out, err = run_cli(["--json"])
        self.assertEqual(code, EXIT_INVALID)
        env = json.loads(err)
        self.assertEqual(env["schema_version"], 1)
        self.assertFalse(env["ok"])
        self.assertEqual(env["error"]["code"], "missing_command")
        self.assertIn("usage", env["error"].get("details", {}))

    def test_nested_without_action_errors(self):
        for argv in (["consolidation"], ["plan"], ["history"], ["rollback"], ["recovery"], ["edit"]):
            code, out, err = run_cli(argv)
            self.assertEqual(code, EXIT_INVALID, argv)
            self.assertIn("error", err.lower(), argv)

    def test_invalid_arguments_and_pagination_bounds(self):
        code, out, err = run_cli(["record", "--database", "world", "--table", "t", "--key", "a=1", "--limit", "0"])
        self.assertEqual(code, EXIT_INVALID)
        self.assertIn("--limit", err)
        code, out, err = run_cli(["record", "--database", "world", "--table", "t", "--key", "a=1", "--offset", "-1"])
        self.assertEqual(code, EXIT_INVALID)
        code, out, err = run_cli(["list", "--database", "world", "--limit", "abc"])
        self.assertEqual(code, EXIT_INVALID)
        code, out, err = run_cli(["list"])
        self.assertEqual(code, EXIT_INVALID)
        code, out, err = run_cli(["--json", "record", "--database", "world"])
        self.assertEqual(code, EXIT_INVALID)
        env = json.loads(err)
        self.assertEqual(env["error"]["code"], "usage_error")

    def test_global_options_before_and_after_subcommand(self):
        root = make_repo(self)
        calls = []

        def fake_handler(args, cfg):
            calls.append((args, cfg))
            return cli.CommandResult({"seen": True}, 0, "human ok")

        with mock.patch.dict(cli.HANDLERS, {"list": fake_handler}):
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(root),
                    "list",
                    "--database",
                    "world",
                    "--json",
                    "--limit",
                    "3",
                    "--offset",
                    "2",
                ]
            )
        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 1)
        args, cfg = calls[0]
        self.assertEqual(args.limit, 3)
        self.assertEqual(args.offset, 2)
        self.assertTrue(args.json)
        self.assertEqual(cfg.repo_root, root.resolve())
        env = json.loads(out)
        self.assertEqual(env["data"], {"seen": True})

        with mock.patch.dict(cli.HANDLERS, {"stats": fake_handler}):
            code, out, err = run_cli(
                [
                    "stats",
                    "--repo-root",
                    str(root),
                    "--config",
                    str(root / "tools" / "migration_index" / "config.toml"),
                    "--json",
                    "--limit",
                    "5",
                ]
            )
        self.assertEqual(code, 0)
        args, cfg = calls[-1]
        self.assertEqual(args.limit, 5)
        env = json.loads(out)
        self.assertEqual(env["command"], "stats")

    def test_argparse_routing_for_every_command(self):
        root = make_repo(self)
        for command, argv in self.COMMANDS:
            calls = []

            def fake_handler(args, cfg, _command=command, _calls=calls):
                _calls.append((getattr(args, "command", None), cfg.repo_root))
                return cli.CommandResult({"command": _command}, 0, "ok")

            with mock.patch.dict(cli.HANDLERS, {command: fake_handler}):
                code, out, err = run_cli(
                    ["--repo-root", str(root), "--json", "--limit", "2", "--offset", "0", *argv]
                )
            self.assertEqual(code, 0, f"{command}: {err}")
            self.assertEqual(err, "", command)
            self.assertEqual(len(calls), 1, command)
            self.assertEqual(calls[0][0], command)
            env = json.loads(out)
            self.assertEqual(env["schema_version"], 1)
            self.assertEqual(env["command"], command)
            self.assertTrue(env["ok"])
            self.assertEqual(env["data"], {"command": command})
            # Stable sorted keys in serialized JSON.
            self.assertEqual(list(env.keys()), sorted(env.keys()))

    def test_command_failure_exit_codes_and_json_errors(self):
        root = make_repo(self)

        def make_handler(exc):
            def handler(args, cfg):
                raise exc

            return handler

        cases = [
            (cli.CliError("check_failed", "failed", EXIT_CHECK_FAILED), EXIT_CHECK_FAILED, "check_failed"),
            (cli.CliError("invalid_argument", "bad", EXIT_INVALID), EXIT_INVALID, "invalid_argument"),
            (cli.CliError("stale_index", "stale", EXIT_STALE), EXIT_STALE, "stale_index"),
            (cli.CliError("blocked", "blocked", EXIT_BLOCKED), EXIT_BLOCKED, "blocked"),
            (cli.CliError("unavailable", "no mariadb", EXIT_UNAVAILABLE), EXIT_UNAVAILABLE, "unavailable"),
            (ConfigError("bad config"), EXIT_INVALID, "invalid_config"),
            (ScopeError("outside scope"), EXIT_BLOCKED, "scope_violation"),
            (FileNotFoundError("missing artifact"), EXIT_STALE, "missing_artifact"),
            (ValueError("bad value"), EXIT_INVALID, "invalid_argument"),
            (RuntimeError("boom"), EXIT_CHECK_FAILED, "internal_error"),
        ]

        class BlockedError(Exception):
            pass

        class StaleIndexError(Exception):
            pass

        class VerificationUnavailable(Exception):
            pass

        class CustomExit(Exception):
            exit_code = 5
            code = "custom_code"

        cases.extend(
            [
                (BlockedError("refused"), EXIT_BLOCKED, "blocked"),
                (StaleIndexError("old"), EXIT_STALE, "stale_index"),
                (VerificationUnavailable("down"), EXIT_UNAVAILABLE, "verification_unavailable"),
                (CustomExit("custom"), EXIT_UNAVAILABLE, "custom_code"),
            ]
        )
        for exc, expected_code, expected_error in cases:
            with mock.patch.dict(cli.HANDLERS, {"stats": make_handler(exc)}):
                code, out, err = run_cli(["--repo-root", str(root), "stats"])
                self.assertEqual(code, expected_code, repr(exc))
                self.assertIn("error [", err)
                env_code, env_out, env_err = run_cli(["--repo-root", str(root), "--json", "stats"])
                self.assertEqual(env_code, expected_code, repr(exc))
                self.assertEqual(env_out, "")
                env = json.loads(env_err)
                self.assertFalse(env["ok"])
                self.assertEqual(env["schema_version"], 1)
                self.assertEqual(env["command"], "stats")
                self.assertEqual(env["error"]["code"], expected_error)

    def test_invalid_config_path(self):
        code, out, err = run_cli(["--config", "definitely/missing/config.toml", "--json", "stats"])
        self.assertEqual(code, EXIT_INVALID)
        env = json.loads(err)
        self.assertEqual(env["error"]["code"], "invalid_config")

    def test_json_envelope_has_sorted_keys_and_exit_failure_envelope(self):
        root = make_repo(self)

        def handler(args, cfg):
            return cli.CommandResult({"z": 1, "a": 2, "ok": True}, EXIT_OK, "human")

        with mock.patch.dict(cli.HANDLERS, {"stats": handler}):
            code, out, err = run_cli(["--repo-root", str(root), "--json", "stats"])
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        env = json.loads(out)
        self.assertEqual(env["schema_version"], 1)
        self.assertEqual(env["command"], "stats")
        self.assertEqual(env["ok"], True)
        self.assertEqual(env["data"], {"a": 2, "ok": True, "z": 1})
        self.assertEqual(list(env.keys()), sorted(env.keys()))

        def failing_check(args, cfg):
            return cli.CommandResult({"ok": False, "errors": [{"code": "x", "message": "bad"}], "warnings": []}, EXIT_CHECK_FAILED, "failed")

        with mock.patch.dict(cli.HANDLERS, {"check": failing_check}):
            code, out, err = run_cli(["--repo-root", str(root), "--json", "check"])
        self.assertEqual(code, EXIT_CHECK_FAILED)
        env = json.loads(out)
        self.assertFalse(env["ok"])
        self.assertFalse(env["data"]["ok"])
        self.assertEqual(env["schema_version"], 1)


# ---------------------------------------------------------------------------
# Build / check / coverage / verify wiring
# ---------------------------------------------------------------------------


class BuildCheckVerifyTests(unittest.TestCase):
    def test_build_calls_storage_and_initial_snapshot_when_journal_absent(self):
        root = make_repo(self)
        calls = {}

        def build_index(cfg, *, write_sqlite=True, rebuild_schema=False):
            calls["build"] = (write_sqlite, rebuild_schema)
            return {"ok": True, "counts": {"files": 2, "operations": 7, "effective_operations": 6, "unresolved_operations": 1}}

        snapshot_calls = []

        class FakeHistory:
            def __init__(self, cfg):
                self.cfg = cfg

            @staticmethod
            def ensure_initial_snapshot(cfg, discovery, *, actor_label="system"):
                snapshot_calls.append((cfg.repo_root, discovery, actor_label))
                return {"ok": True, "seq": 1, "event_type": "initial_snapshot"}

        fake_disc = fake_module("discovery", discover=lambda cfg: {"migrations": []})
        storage_mod = fake_module("storage", build_index=build_index)
        history_mod = fake_module("history", History=FakeHistory)
        with mock.patch.dict(
            sys.modules,
            {
                "migration_index.storage": storage_mod,
                "migration_index.discovery": fake_disc,
                "migration_index.history": history_mod,
            },
        ):
            code, out, err = run_cli(
                ["--repo-root", str(root), "--json", "build", "--no-sqlite", "--rebuild-schema"]
            )
        self.assertEqual(code, 0, err)
        self.assertEqual(calls["build"], (False, True))
        self.assertEqual(len(snapshot_calls), 1)
        env = json.loads(out)
        self.assertEqual(env["command"], "build")
        self.assertEqual(env["data"]["counts"]["files"], 2)
        self.assertEqual(env["data"]["initial_snapshot"]["event_type"], "initial_snapshot")
        self.assertTrue(env["data"]["no_sqlite"])
        self.assertTrue(env["data"]["rebuild_schema"])

    def test_build_skips_snapshot_when_journal_present_and_does_not_require_history(self):
        root = make_repo(self)
        journal = root / "tools" / "migration_index" / "maintenance_history" / "history.jsonl"
        journal.parent.mkdir(parents=True, exist_ok=True)
        journal.write_text("", encoding="utf-8", newline="\n")
        calls = []

        def build_index(cfg, *, write_sqlite=True, rebuild_schema=False):
            calls.append((write_sqlite, rebuild_schema))
            return {"ok": True, "counts": {"files": 1}}

        class FakeHistory:
            def __init__(self, cfg):
                pass

            @staticmethod
            def ensure_initial_snapshot(cfg, discovery, *, actor_label="system"):
                raise AssertionError("initial snapshot must not be called when journal exists")

        storage_mod = fake_module("storage", build_index=build_index)
        history_mod = fake_module("history", History=FakeHistory)
        with mock.patch.dict(
            sys.modules,
            {"migration_index.storage": storage_mod, "migration_index.history": history_mod},
        ):
            code, out, err = run_cli(["--repo-root", str(root), "build"])
        self.assertEqual(code, 0, err)
        self.assertEqual(calls, [(True, False)])
        self.assertIn("Status: ok", out)
        self.assertIn("SQLite cache: written", out)

    def test_check_exit_codes_and_human_output(self):
        root = make_repo(self)
        ok_result = {"ok": True, "errors": [], "warnings": [{"code": "w", "message": "minor"}]}
        storage_mod = fake_module("storage", check_index=lambda cfg: ok_result)
        with mock.patch.dict(sys.modules, {"migration_index.storage": storage_mod}):
            code, out, err = run_cli(["--repo-root", str(root), "check"])
        self.assertEqual(code, 0)
        self.assertIn("Status: ok", out)
        self.assertIn("Errors: 0", out)
        self.assertIn("Warnings: 1", out)
        self.assertIn("minor", out)

        fail_result = {
            "ok": False,
            "errors": [{"code": "stale_file", "path": MIGRATION_PATH, "message": "hash mismatch"}],
            "warnings": [],
        }
        storage_mod = fake_module("storage", check_index=lambda cfg: fail_result)
        with mock.patch.dict(sys.modules, {"migration_index.storage": storage_mod}):
            code, out, err = run_cli(["--repo-root", str(root), "--json", "check"])
        self.assertEqual(code, EXIT_CHECK_FAILED)
        self.assertEqual(err, "")
        env = json.loads(out)
        self.assertFalse(env["ok"])
        self.assertEqual(env["data"]["errors"][0]["code"], "stale_file")

    def test_coverage_command_uses_storage_report(self):
        root = make_repo(self)
        report = {
            "schema_version": 1,
            "files": {"numerator": 10, "denominator": 10},
            "statements": {"total": 50},
            "operations": {"total": 80, "effective": 70},
            "unresolved": {"count": 2},
            "construct_counts": {"update": 20, "insert": 30},
            "limitations": [{"code": "dynamic_sql", "message": "prepared SQL not fully expanded"}],
        }
        storage_mod = fake_module("storage", coverage_report=lambda cfg: report)
        with mock.patch.dict(sys.modules, {"migration_index.storage": storage_mod}):
            code, out, err = run_cli(["--repo-root", str(root), "--json", "coverage"])
        self.assertEqual(code, 0, err)
        env = json.loads(out)
        self.assertEqual(env["data"]["files"]["numerator"], 10)
        self.assertIn("dynamic_sql", out)
        code, out, err = run_cli(["--repo-root", str(root), "coverage"])
        # Without the fake module the real storage module may be absent in isolation;
        # the previous call already validated JSON; human output is checked with the mock again.
        storage_mod = fake_module("storage", coverage_report=lambda cfg: report)
        with mock.patch.dict(sys.modules, {"migration_index.storage": storage_mod}):
            code, out, err = run_cli(["--repo-root", str(root), "coverage"])
        self.assertEqual(code, 0)
        self.assertIn("Files:", out)
        self.assertIn("Construct counts", out)
        self.assertIn("prepared SQL not fully expanded", out)

    def test_verify_exit_mapping_and_fixture_label(self):
        root = make_repo(self)
        profile_path = root / "profile.toml"
        profile_path.write_text("[profile]\n", encoding="utf-8", newline="\n")
        results = {
            "ok": {
                "verified": True,
                "verification_kind": "mariadb-disposable",
                "runtime_verified": True,
                "verification_digest": DIGEST_A,
                "mismatches": [],
            },
            "fixture": {
                "verified": True,
                "verification_kind": "fixture-synthetic",
                "runtime_verified": False,
                "verification_digest": DIGEST_B,
                "mismatches": [],
            },
            "failed": {"verified": False, "verification_kind": "mariadb-disposable", "runtime_verified": True, "mismatches": [{"table": "creature"}]},
            "blocked": {"verified": False, "blocked": True, "status": "blocked", "mismatches": []},
            "unavailable": {"verified": False, "unavailable": True, "mismatches": []},
        }
        holder = {"result": results["ok"]}
        verification_mod = fake_module(
            "verification",
            verify_active_corpus=lambda profile, cfg: holder["result"],
            verify_plan=lambda plan, profile, cfg: holder["result"],
        )
        with mock.patch.dict(sys.modules, {"migration_index.verification": verification_mod}):
            code, out, err = run_cli(["--repo-root", str(root), "verify", "--profile", str(profile_path)])
            self.assertEqual(code, 0, err)
            self.assertIn("Status: verified", out)
            self.assertIn("Runtime verified: yes", out)

            holder["result"] = results["fixture"]
            code, out, err = run_cli(["--repo-root", str(root), "--json", "verify", "--profile", str(profile_path)])
            self.assertEqual(code, 0)
            self.assertNotIn("runtime observed", out.lower())
            env = json.loads(out)
            self.assertEqual(env["data"]["verification"]["verification_kind"], "fixture-synthetic")
            holder["result"] = results["fixture"]
            code, out, err = run_cli(["--repo-root", str(root), "verify", "--profile", str(profile_path)])
            self.assertIn("NOT MariaDB runtime evidence", out)

            for key, expected in (("failed", EXIT_CHECK_FAILED), ("blocked", EXIT_BLOCKED), ("unavailable", EXIT_UNAVAILABLE)):
                holder["result"] = results[key]
                code, out, err = run_cli(["--repo-root", str(root), "verify", "--profile", str(profile_path)])
                self.assertEqual(code, expected, key)


# ---------------------------------------------------------------------------
# Query commands against fixture artifacts
# ---------------------------------------------------------------------------


class QueryCommandTests(unittest.TestCase):
    def setUp(self):
        self.root = make_repo(self)
        setup_fixture(self.root, extra_artifacts=True)
        self.storage_mod = fake_module("storage", load_index=lambda cfg: {"ok": True})
        self.mod_patch = mock.patch.dict(sys.modules, {"migration_index.storage": self.storage_mod})
        self.mod_patch.start()
        self.addCleanup(self.mod_patch.stop)

    def test_stats(self):
        code, out, err = run_cli(["--repo-root", str(self.root), "--json", "stats"])
        self.assertEqual(code, 0, err)
        env = json.loads(out)
        data = env["data"]
        self.assertEqual(data["counts"]["files"], 1)
        self.assertEqual(data["corpus_digest"], "c" * 64)
        self.assertIn("status", data)
        code, out, err = run_cli(["--repo-root", str(self.root), "stats"])
        self.assertEqual(code, 0)
        self.assertIn("Status: ok", out)
        self.assertIn("Corpus digest", out)

    def test_list_and_pagination(self):
        code, out, err = run_cli(
            ["--repo-root", str(self.root), "--json", "list", "--database", "world"]
        )
        self.assertEqual(code, 0, err)
        env = json.loads(out)
        self.assertEqual(env["command"], "list")
        self.assertEqual(len(env["data"]["migrations"]), 1)
        self.assertEqual(env["data"]["migrations"][0]["native_id"], "20240101000000")
        self.assertEqual(env["data"]["pagination"]["total"], 1)
        self.assertNotIn(str(self.root), out)

        code, out, err = run_cli(
            ["--repo-root", str(self.root), "--json", "list", "--database", "world", "--limit", "1", "--offset", "1"]
        )
        self.assertEqual(code, 0)
        env = json.loads(out)
        self.assertEqual(env["data"]["migrations"], [])
        self.assertEqual(env["data"]["pagination"]["returned"], 0)
        self.assertTrue(env["data"]["pagination"]["truncated"] is False)

        code, out, err = run_cli(["--repo-root", str(self.root), "list", "--database", "logon"])
        self.assertEqual(code, 0)
        self.assertIn("0 total", out)
        self.assertIn("No migrations indexed", out)

    def test_table(self):
        code, out, err = run_cli(
            ["--repo-root", str(self.root), "--json", "table", "--database", "world", "--table", "creature"]
        )
        self.assertEqual(code, 0, err)
        env = json.loads(out)
        data = env["data"]
        self.assertEqual(data["counts"]["operations"], 3)
        self.assertEqual(data["keys"]["primary_key"], ["guid"])
        self.assertIn("guid", data["columns"])
        self.assertEqual(data["coverage"]["complete"], True)
        self.assertEqual(len(data["operations"]), 3)
        self.assertTrue(all(op["source"]["path"] == MIGRATION_PATH for op in data["operations"]))
        self.assertNotIn(str(self.root), out)
        code, out, err = run_cli(
            ["--repo-root", str(self.root), "table", "--database", "world", "--table", "creature"]
        )
        self.assertEqual(code, 0)
        self.assertIn("Table: world.creature", out)
        self.assertIn(MIGRATION_PATH, out)
        self.assertIn("1.1", out)

    def test_table_unknown_returns_empty_with_coverage_gap(self):
        code, out, err = run_cli(
            ["--repo-root", str(self.root), "--json", "table", "--database", "world", "--table", "missing"]
        )
        self.assertEqual(code, 0, err)
        env = json.loads(out)
        self.assertEqual(env["data"]["counts"]["operations"], 0)
        self.assertFalse(env["data"]["coverage"]["complete"])
        gap_codes = {g["code"] for g in env["data"]["coverage_gaps"]}
        self.assertIn("schema_table_missing", gap_codes)

    def test_record_matched_exact_vs_broad_chronology_static_value(self):
        code, out, err = run_cli(
            [
                "--repo-root",
                str(self.root),
                "--json",
                "record",
                "--database",
                "world",
                "--table",
                "creature",
                "--key",
                "guid=1",
            ]
        )
        self.assertEqual(code, 0, err)
        env = json.loads(out)
        data = env["data"]
        self.assertEqual(data["result_status"], "matched")
        self.assertTrue(data["coverage"]["complete"])
        exact_items = data["exact_matches"]["items"]
        self.assertEqual(len(exact_items), 2)
        self.assertEqual([e["value"]["value"] for e in exact_items], ["Old", "New"])
        self.assertEqual(data["counts"]["possible_broad_matches"], 1)
        self.assertEqual(data["possible_broad_matches"]["items"][0]["scope"], "broad")
        self.assertTrue(all(e["scope"] == "proven_record" for e in exact_items))
        # Final static assignment is latest write, but not runtime observed.
        finals = data["final_static_assignments"]
        self.assertEqual(len(finals), 1)
        self.assertEqual(finals[0]["column"], "name")
        self.assertEqual(finals[0]["value"]["value"], "New")
        self.assertIn("static", finals[0]["evidence"])
        self.assertFalse(data["verified_effective_value"]["known"])
        self.assertEqual(data["verified_effective_value"]["evidence"], "unobserved")
        self.assertGreaterEqual(data["dependencies"]["total"], 1)
        self.assertEqual(data["dependencies"]["items"][0]["id"], "dep_1")
        self.assertEqual(data["exact_matches"]["items"][0]["source"]["path"], MIGRATION_PATH)
        self.assertNotIn(str(self.root), out)

        code, out, err = run_cli(
            [
                "--repo-root",
                str(self.root),
                "record",
                "--database",
                "world",
                "--table",
                "creature",
                "--key",
                "guid=1",
            ]
        )
        self.assertEqual(code, 0)
        self.assertIn("Status: matched", out)
        self.assertIn("Exact matches: 2", out)
        self.assertIn("Possible broad matches", out)
        self.assertIn("Final static assignment", out)
        self.assertIn("Verified effective value: not observed", out)
        self.assertIn(MIGRATION_PATH, out)
        self.assertIn("static_conditional", out)

    def test_record_pagination_and_column_filter(self):
        code, out, err = run_cli(
            [
                "--repo-root",
                str(self.root),
                "--json",
                "record",
                "--database",
                "world",
                "--table",
                "creature",
                "--key",
                "guid=1",
                "--limit",
                "1",
                "--offset",
                "1",
            ]
        )
        self.assertEqual(code, 0, err)
        data = json.loads(out)["data"]
        items = data["exact_matches"]["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["value"]["value"], "New")
        self.assertEqual(data["exact_matches"]["pagination"]["total"], 2)
        self.assertEqual(data["exact_matches"]["pagination"]["offset"], 1)
        self.assertEqual(data["exact_matches"]["pagination"]["limit"], 1)
        self.assertFalse(data["exact_matches"]["pagination"]["truncated"])
        # Final static value still computed from the full chronology.
        self.assertEqual(data["final_static_assignments"][0]["value"]["value"], "New")

        code, out, err = run_cli(
            [
                "--repo-root",
                str(self.root),
                "--json",
                "record",
                "--database",
                "world",
                "--table",
                "creature",
                "--key",
                "guid=1",
                "--limit",
                "1",
            ]
        )
        data = json.loads(out)["data"]
        self.assertTrue(data["exact_matches"]["pagination"]["truncated"])
        self.assertEqual(data["exact_matches"]["pagination"]["next_offset"], 1)

        code, out, err = run_cli(
            [
                "--repo-root",
                str(self.root),
                "--json",
                "record",
                "--database",
                "world",
                "--table",
                "creature",
                "--key",
                "guid=1",
                "--column",
                "name",
            ]
        )
        self.assertEqual(code, 0, err)
        data = json.loads(out)["data"]
        self.assertEqual(data["column"], "name")
        self.assertEqual(data["counts"]["exact_matches"], 2)
        self.assertEqual(len(data["final_static_assignments"]), 1)

    def test_record_empty_result_distinguishes_no_match_from_incomplete(self):
        # Complete coverage with no exact or broad match.
        clean_root = make_repo(self)
        setup_fixture(
            clean_root,
            operations=make_ops()[:2],
            lineage_entries=make_lineage_entries()[:2],
        )
        with mock.patch.dict(sys.modules, {"migration_index.storage": self.storage_mod}):
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(clean_root),
                    "--json",
                    "record",
                    "--database",
                    "world",
                    "--table",
                    "creature",
                    "--key",
                    "guid=999",
                ]
            )
        self.assertEqual(code, 0, err)
        data = json.loads(out)["data"]
        self.assertEqual(data["result_status"], "no_indexed_match")
        self.assertTrue(data["coverage"]["complete"])
        self.assertEqual(data["exact_matches"]["items"], [])
        self.assertIn("coverage complete", data["message"])
        self.assertEqual(data["verified_effective_value"]["known"], False)

        with mock.patch.dict(sys.modules, {"migration_index.storage": self.storage_mod}):
            code, out, err = run_cli(
                ["--repo-root", str(clean_root), "record", "--database", "world", "--table", "creature", "--key", "guid=999"]
            )
        self.assertEqual(code, 0)
        self.assertIn("Status: no_indexed_match", out)
        self.assertIn("Coverage: complete", out)

        # Broad possible matches without an exact match are incomplete, not "no match".
        code, out, err = run_cli(
            [
                "--repo-root",
                str(self.root),
                "--json",
                "record",
                "--database",
                "world",
                "--table",
                "creature",
                "--key",
                "guid=999",
            ]
        )
        self.assertEqual(code, 0, err)
        data = json.loads(out)["data"]
        self.assertEqual(data["result_status"], "incomplete_coverage")
        self.assertFalse(data["coverage"]["complete"])
        codes = {g["code"] for g in data["coverage"]["gaps"]}
        self.assertIn("possible_broad_matches", codes)

        # Incomplete coverage: key not declared in schema (guid2 not a key).
        code, out, err = run_cli(
            [
                "--repo-root",
                str(self.root),
                "--json",
                "record",
                "--database",
                "world",
                "--table",
                "creature",
                "--key",
                "name=Unknown",
            ]
        )
        self.assertEqual(code, 0)
        data = json.loads(out)["data"]
        self.assertEqual(data["result_status"], "incomplete_coverage")
        self.assertFalse(data["coverage"]["complete"])
        codes = {g["code"] for g in data["coverage"]["gaps"]}
        self.assertIn("key_not_declared", codes)
        self.assertEqual(data["exact_matches"]["items"], [])
        self.assertIn("absence cannot be proven", data["message"])

        # Unknown table -> incomplete (schema missing), suppressed empty result is not "no match".
        code, out, err = run_cli(
            [
                "--repo-root",
                str(self.root),
                "--json",
                "record",
                "--database",
                "world",
                "--table",
                "missing_table",
                "--key",
                "guid=1",
            ]
        )
        self.assertEqual(code, 0)
        data = json.loads(out)["data"]
        self.assertEqual(data["result_status"], "incomplete_coverage")
        codes = {g["code"] for g in data["coverage"]["gaps"]}
        self.assertIn("schema_table_missing", codes)

    def test_record_incomplete_from_unresolved_and_truncated_operations(self):
        ops = make_ops()
        ops.append(
            {
                "id": "op_unresolved",
                "migration_id": "20240101000000_world",
                "path": MIGRATION_PATH,
                "database": "world",
                "stream": "world",
                "statement_ordinal": 4,
                "operation_ordinal": 1,
                "role": "effective",
                "effective": True,
                "kind": "unresolved",
                "table": "creature",
                "target_database": "world",
                "writes": [],
                "reads": [],
                "selector": {"type": "unknown", "table": "creature", "reason": "unparsed"},
                "assignments": [],
                "insert": None,
                "condition": None,
                "parse_status": "unresolved",
                "confidence": "unresolved",
                "raw_excerpt": "CALL something mysterious();",
                "source": {
                    "path": MIGRATION_PATH,
                    "start_line": 7,
                    "end_line": 8,
                    "start_offset": 100,
                    "end_offset": 130,
                    "statement_sha256": "9" * 64,
                },
                "flags": ["dynamic_sql_unresolved"],
                "diagnostics": [],
                "ddl": None,
            }
        )
        ops.append(
            {
                "id": "op_trunc",
                "migration_id": "20240101000000_world",
                "path": MIGRATION_PATH,
                "database": "world",
                "stream": "world",
                "statement_ordinal": 5,
                "operation_ordinal": 1,
                "role": "effective",
                "effective": True,
                "kind": "insert",
                "table": "creature",
                "target_database": "world",
                "writes": [{"table": "creature", "columns": ["guid"], "action": "insert"}],
                "reads": [],
                "selector": {
                    "type": "finite_key_set",
                    "table": "creature",
                    "key_columns": ["guid"],
                    "value_sets": [],
                    "truncated": True,
                    "original_count": 1000,
                    "raw": "IN (...)",
                    "evidence": "schema",
                },
                "assignments": [],
                "insert": {
                    "columns": ["guid", "name"],
                    "rows": [],
                    "row_count": 1000,
                    "rows_truncated": True,
                    "mode": "insert",
                    "ignore": False,
                    "replace": False,
                    "on_duplicate_key_update": None,
                    "select_raw": None,
                },
                "condition": None,
                "parse_status": "parsed",
                "confidence": "static_conditional",
                "raw_excerpt": "INSERT INTO creature ...",
                "source": {
                    "path": MIGRATION_PATH,
                    "start_line": 9,
                    "end_line": 12,
                    "start_offset": 200,
                    "end_offset": 500,
                    "statement_sha256": "8" * 64,
                },
                "flags": [],
                "diagnostics": [],
                "ddl": None,
            }
        )
        root = make_repo(self)
        setup_fixture(root, operations=ops)
        with mock.patch.dict(sys.modules, {"migration_index.storage": self.storage_mod}):
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(root),
                    "--json",
                    "record",
                    "--database",
                    "world",
                    "--table",
                    "creature",
                    "--key",
                    "guid=999",
                ]
            )
        self.assertEqual(code, 0, err)
        data = json.loads(out)["data"]
        self.assertEqual(data["result_status"], "incomplete_coverage")
        codes = {g["code"] for g in data["coverage"]["gaps"]}
        self.assertIn("unresolved_operations", codes)
        self.assertIn("truncated_rows", codes)

    def test_record_missing_schema_and_missing_lineage_are_incomplete(self):
        root = make_repo(self)
        setup_fixture(root, with_schema=False, with_lineage=False)
        with mock.patch.dict(sys.modules, {"migration_index.storage": self.storage_mod}):
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(root),
                    "--json",
                    "record",
                    "--database",
                    "world",
                    "--table",
                    "creature",
                    "--key",
                    "guid=1",
                ]
            )
        self.assertEqual(code, 0, err)
        data = json.loads(out)["data"]
        self.assertFalse(data["coverage"]["complete"])
        codes = {g["code"] for g in data["coverage"]["gaps"]}
        self.assertIn("schema_catalog_missing", codes)
        self.assertIn("lineage_artifact_missing", codes)
        # Fallback derivation still finds the exact update operations.
        self.assertEqual(data["result_status"], "matched")
        self.assertGreaterEqual(data["counts"]["exact_matches"], 1)

    def test_record_invalid_key_syntax(self):
        for key in ("noequals", "=value", "bad col=value"):
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "--json",
                    "record",
                    "--database",
                    "world",
                    "--table",
                    "creature",
                    "--key",
                    key,
                ]
            )
            self.assertEqual(code, EXIT_INVALID, key)
            env = json.loads(err)
            self.assertEqual(env["error"]["code"], "invalid_key_syntax")
        code, out, err = run_cli(
            [
                "--repo-root",
                str(self.root),
                "record",
                "--database",
                "world",
                "--table",
                "creature",
                "--key",
                "guid=1",
                "--key",
                "guid=2",
            ]
        )
        self.assertEqual(code, EXIT_INVALID)
        self.assertIn("conflicting values", err)

    def test_record_composite_key_and_missing_key_column(self):
        # Composite key is declared in schema only if present; adding a table.
        root = make_repo(self)
        schema = base_schema()
        schema["world"]["tables"]["creature"]["primary_key"] = ["guid", "name"]
        setup_fixture(root, with_schema=False)
        write_json(generated_dir(root) / "schema_catalog.json", schema)
        # Re-declare artifact since setup_fixture omitted schema.
        manifest_path = generated_dir(root) / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["artifacts"]["schema_catalog.json"] = {"sha256": "0" * 64, "bytes": 0}
        write_json(manifest_path, manifest)
        with mock.patch.dict(sys.modules, {"migration_index.storage": self.storage_mod}):
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(root),
                    "--json",
                    "record",
                    "--database",
                    "world",
                    "--table",
                    "creature",
                    "--key",
                    "guid=1",
                ]
            )
        self.assertEqual(code, 0, err)
        data = json.loads(out)["data"]
        codes = {g["code"] for g in data["coverage"]["gaps"]}
        self.assertIn("key_not_declared", codes)

    def test_column(self):
        code, out, err = run_cli(
            [
                "--repo-root",
                str(self.root),
                "--json",
                "column",
                "--database",
                "world",
                "--table",
                "creature",
                "--column",
                "name",
            ]
        )
        self.assertEqual(code, 0, err)
        data = json.loads(out)["data"]
        self.assertEqual(data["result_status"], "matched")
        self.assertEqual(data["counts"]["exact_matches"], 2)
        self.assertEqual(len(data["final_static_assignments"]), 1)
        self.assertEqual(data["final_static_assignments"][0]["value"]["value"], "New")
        code, out, err = run_cli(
            [
                "--repo-root",
                str(self.root),
                "--json",
                "column",
                "--database",
                "world",
                "--table",
                "creature",
                "--column",
                "does_not_exist",
            ]
        )
        self.assertEqual(code, 0)
        data = json.loads(out)["data"]
        self.assertEqual(data["result_status"], "incomplete_coverage")
        codes = {g["code"] for g in data["coverage"]["gaps"]}
        self.assertIn("column_not_declared", codes)

    def test_explain_validates_path_and_reads_snippet(self):
        code, out, err = run_cli(
            ["--repo-root", str(self.root), "--json", "explain", "--operation", "op_a"]
        )
        self.assertEqual(code, 0, err)
        data = json.loads(out)["data"]
        self.assertEqual(data["path"], MIGRATION_PATH)
        self.assertIn("UPDATE `creature` SET `name`='Old'", data["sql_snippet"])
        self.assertEqual(data["span"]["start_line"], 1)
        self.assertEqual(data["evidence"], "static_conditional")
        self.assertNotIn(str(self.root), out)
        code, out, err = run_cli(["--repo-root", str(self.root), "explain", "--operation", "op_a"])
        self.assertEqual(code, 0)
        self.assertIn("SQL snippet:", out)
        self.assertIn("UPDATE `creature`", out)

        code, out, err = run_cli(
            ["--repo-root", str(self.root), "--json", "explain", "--operation", "no_such_op"]
        )
        self.assertEqual(code, EXIT_INVALID)
        self.assertEqual(json.loads(err)["error"]["code"], "unknown_operation")

    def test_explain_rejects_excluded_old_migrations_path_without_reading(self):
        ops = make_ops()
        ops[0]["path"] = "sql/old_migrations/20000101000000_world.sql"
        ops[0]["source"] = dict(ops[0]["source"], path=ops[0]["path"])
        root = make_repo(self)
        setup_fixture(root, operations=ops)
        with mock.patch.dict(sys.modules, {"migration_index.storage": self.storage_mod}):
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(root),
                    "--json",
                    "explain",
                    "--operation",
                    "op_a",
                ]
            )
        self.assertEqual(code, EXIT_BLOCKED)
        env = json.loads(err)
        self.assertEqual(env["error"]["code"], "scope_violation")
        self.assertIn("old_migrations", env["error"]["message"])

    def test_explain_rejects_nested_or_traversal_path(self):
        for bad_path in (
            "sql/migrations/nested/20240101000000_world.sql",
            "sql/migrations/../old_migrations/x.sql",
            "sql/migrations/20240101000000_world.sql.bak",
            "sql/migrations/20240101000000_world_db_updates.sql",
        ):
            ops = make_ops()
            ops[0]["path"] = bad_path
            root = make_repo(self)
            setup_fixture(root, operations=ops)
            with mock.patch.dict(sys.modules, {"migration_index.storage": self.storage_mod}):
                code, out, err = run_cli(
                    ["--repo-root", str(root), "--json", "explain", "--operation", "op_a"]
                )
            self.assertEqual(code, EXIT_BLOCKED, bad_path)
            self.assertEqual(json.loads(err)["error"]["code"], "scope_violation")

    def test_explain_uses_storage_query_explain_when_available(self):
        called = {}

        def query_explain(operation_id, cfg):
            called["args"] = (operation_id, cfg.repo_root)
            return {"sql_snippet": "FROM STORAGE", "extra": "ok", "abs_path": "/secret/abs"}

        storage_mod = fake_module(
            "storage", load_index=lambda cfg: {"ok": True}, query_explain=query_explain
        )
        with mock.patch.dict(sys.modules, {"migration_index.storage": storage_mod}):
            code, out, err = run_cli(
                ["--repo-root", str(self.root), "--json", "explain", "--operation", "op_a"]
            )
        self.assertEqual(code, 0, err)
        data = json.loads(out)["data"]
        self.assertEqual(called["args"][0], "op_a")
        self.assertEqual(called["args"][1], self.root.resolve())
        self.assertNotIn("abs_path", data)
        # Our validated snippet read remains authoritative for the SQL snippet.
        self.assertIn("UPDATE `creature`", data["sql_snippet"])

    def test_overrides_and_conflicts(self):
        code, out, err = run_cli(
            ["--repo-root", str(self.root), "--json", "overrides", "--database", "world"]
        )
        self.assertEqual(code, 0, err)
        data = json.loads(out)["data"]
        self.assertEqual(data["counts"]["total"], 1)
        self.assertEqual(data["overrides"][0]["kind"], "sequential_override")
        self.assertTrue(data["available"])

        code, out, err = run_cli(
            ["--repo-root", str(self.root), "--json", "conflicts"]
        )
        self.assertEqual(code, 0, err)
        data = json.loads(out)["data"]
        self.assertEqual(data["counts"]["total"], 2)
        self.assertEqual(data["counts"]["suppressed"], 1)
        # Suppressed findings remain present and visible.
        ids = [f["id"] for f in data["findings"]]
        self.assertIn("find_info_suppressed", ids)
        # High severity sorts before low.
        self.assertEqual(data["findings"][0]["severity"], "medium")

        code, out, err = run_cli(
            ["--repo-root", str(self.root), "--json", "conflicts", "--severity", "low"]
        )
        self.assertEqual(code, 0)
        data = json.loads(out)["data"]
        self.assertEqual([f["id"] for f in data["findings"]], ["find_info_suppressed"])
        self.assertTrue(data["findings"][0]["suppressed"])
        code, out, err = run_cli(
            ["--repo-root", str(self.root), "conflicts", "--severity", "low"]
        )
        self.assertIn("Suppressed: 1", out)

    def test_dependencies(self):
        code, out, err = run_cli(
            [
                "--repo-root",
                str(self.root),
                "--json",
                "dependencies",
                "--migration",
                "20240101000000_world",
            ]
        )
        self.assertEqual(code, 0, err)
        data = json.loads(out)["data"]
        self.assertEqual(data["migration_id"], "20240101000000_world")
        self.assertEqual(data["counts"]["total"], 1)
        dep = data["dependencies"][0]
        self.assertEqual(dep["type"], "write_after_write")
        self.assertEqual(dep["from_source"]["path"], MIGRATION_PATH)
        code, out, err = run_cli(
            ["--repo-root", str(self.root), "--json", "dependencies", "--migration", "missing_world"]
        )
        self.assertEqual(code, EXIT_INVALID)
        self.assertEqual(json.loads(err)["error"]["code"], "unknown_migration")
        code, out, err = run_cli(
            ["--repo-root", str(self.root), "dependencies", "--migration", "20240101000000"]
        )
        self.assertEqual(code, 0)
        self.assertIn("write_after_write", out)
        self.assertIn(MIGRATION_PATH, out)

    def test_missing_manifest_is_stale(self):
        root = make_repo(self)
        with mock.patch.dict(sys.modules, {"migration_index.storage": self.storage_mod}):
            code, out, err = run_cli(["--repo-root", str(root), "--json", "stats"])
        self.assertEqual(code, EXIT_STALE)
        self.assertEqual(json.loads(err)["error"]["code"], "missing_index")

    def test_storage_stale_exception_maps_to_exit_3(self):
        root = make_repo(self)
        def stale(cfg):
            raise ValueError("index schema mismatch")

        storage_mod = fake_module("storage", load_index=stale)
        with mock.patch.dict(sys.modules, {"migration_index.storage": storage_mod}):
            code, out, err = run_cli(["--repo-root", str(root), "--json", "stats"])
        self.assertEqual(code, EXIT_STALE)
        self.assertEqual(json.loads(err)["error"]["code"], "stale_index")

    def test_declared_but_missing_artifact_is_stale(self):
        path = generated_dir(self.root) / "operations.jsonl"
        path.unlink()
        code, out, err = run_cli(
            ["--repo-root", str(self.root), "--json", "table", "--database", "world", "--table", "creature"]
        )
        self.assertEqual(code, EXIT_STALE)
        self.assertEqual(json.loads(err)["error"]["code"], "missing_artifact")


# ---------------------------------------------------------------------------
# Consolidation / edit / plan / rollback / history / recovery
# ---------------------------------------------------------------------------


class ConsolidationAndPlanTests(unittest.TestCase):
    def setUp(self):
        self.root = make_repo(self)
        setup_fixture(self.root, extra_artifacts=True)
        self.storage_mod = fake_module("storage", load_index=lambda cfg: {"ok": True})
        self.mod_patch = mock.patch.dict(sys.modules, {"migration_index.storage": self.storage_mod})
        self.mod_patch.start()
        self.addCleanup(self.mod_patch.stop)

    def test_consolidation_show(self):
        code, out, err = run_cli(
            ["--repo-root", str(self.root), "--json", "consolidation", "show", "cand_1"]
        )
        self.assertEqual(code, 0, err)
        data = json.loads(out)["data"]
        self.assertEqual(data["id"], "cand_1")
        self.assertEqual(data["type"], "exact_duplicate")
        code, out, err = run_cli(
            ["--repo-root", str(self.root), "--json", "consolidation", "show", "cand_missing"]
        )
        self.assertEqual(code, EXIT_INVALID)
        self.assertEqual(json.loads(err)["error"]["code"], "unknown_candidate")
        code, out, err = run_cli(["--repo-root", str(self.root), "consolidation", "show", "cand_1"])
        self.assertEqual(code, 0)
        self.assertIn("Candidate: cand_1", out)
        self.assertIn("proof_status: proven", out)
        self.assertIn(MIGRATION_PATH, out)
        self.assertIn("eligible=yes", out)

    def test_consolidation_audit_filters_and_output(self):
        captured = {}

        def audit_candidates(ops, lineage, deps, findings, cfg, *, eligibility=None, filters=None):
            captured.update(
                ops=len(ops),
                entries=len(lineage["entries"]),
                final=len(lineage["final_assignments"]),
                deps=len(deps),
                findings=len(findings),
                filters=filters,
                eligibility=eligibility,
            )
            return {"schema_version": 1, "candidates": make_candidates(), "summary": {"total": 1}}

        consolidation_mod = fake_module("consolidation", audit_candidates=audit_candidates)
        eligibility_mod = fake_module("eligibility", load_eligibility=lambda cfg: {"schema_version": 1, "migrations": {}})
        out_path = self.root / "audit-out.json"
        with mock.patch.dict(
            sys.modules,
            {
                "migration_index.consolidation": consolidation_mod,
                "migration_index.eligibility": eligibility_mod,
            },
        ):
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "--json",
                    "consolidation",
                    "audit",
                    "--database",
                    "world",
                    "--table",
                    "creature",
                    "--key",
                    "guid=1",
                    "--file",
                    MIGRATION_PATH,
                    "--candidate-type",
                    "exact_duplicate",
                    "--output",
                    str(out_path),
                ]
            )
        self.assertEqual(code, 0, err)
        self.assertEqual(captured["ops"], 3)
        self.assertEqual(captured["entries"], 3)
        self.assertEqual(captured["deps"], 1)
        self.assertEqual(captured["findings"], 2)
        self.assertEqual(captured["eligibility"], {"schema_version": 1, "migrations": {}})
        self.assertEqual(
            captured["filters"],
            {
                "database": "world",
                "table": "creature",
                "key": {"guid": "1"},
                "file": MIGRATION_PATH,
                "candidate_type": "exact_duplicate",
            },
        )
        self.assertTrue(out_path.is_file())
        written = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertEqual(written["candidates"][0]["id"], "cand_1")
        env = json.loads(out)
        self.assertEqual(env["data"]["output"], str(out_path))

        # Refuses to write reports into the active migrations directory.
        with mock.patch.dict(
            sys.modules,
            {
                "migration_index.consolidation": consolidation_mod,
                "migration_index.eligibility": eligibility_mod,
            },
        ):
            bad_out = self.root / "sql" / "migrations" / "report.json"
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "--json",
                    "consolidation",
                    "audit",
                    "--output",
                    str(bad_out),
                ]
            )
        self.assertEqual(code, EXIT_BLOCKED)
        self.assertFalse(bad_out.exists())

        # Invalid key syntax rejected before calling consolidation.
        called = {"n": 0}

        def should_not_call(*args, **kwargs):
            called["n"] += 1
            return {"candidates": []}

        consolidation_mod = fake_module("consolidation", audit_candidates=should_not_call)
        with mock.patch.dict(sys.modules, {"migration_index.consolidation": consolidation_mod}):
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "--json",
                    "consolidation",
                    "audit",
                    "--key",
                    "badkey",
                ]
            )
        self.assertEqual(code, EXIT_INVALID)
        self.assertEqual(called["n"], 0)

    def test_consolidation_audit_human_output(self):
        consolidation_mod = fake_module(
            "consolidation",
            audit_candidates=lambda *a, **k: {"schema_version": 1, "candidates": make_candidates()},
        )
        with mock.patch.dict(sys.modules, {"migration_index.consolidation": consolidation_mod}):
            code, out, err = run_cli(["--repo-root", str(self.root), "consolidation", "audit"])
        self.assertEqual(code, 0, err)
        self.assertIn("Consolidation audit: 1 candidate", out)
        self.assertIn("cand_1", out)
        self.assertIn("exact_duplicate", out)

    def test_consolidation_plan_validation_and_success(self):
        captured = {}
        saved = []

        def build_plan_from_candidates(
            candidate_ids, strategy, cfg, *, target=None, new_id=None, reason=None, expected_differences=None
        ):
            captured.update(
                candidate_ids=list(candidate_ids),
                strategy=strategy,
                target=target,
                new_id=new_id,
                reason=reason,
                expected_differences=expected_differences,
            )
            plan = make_plan()
            plan["candidate_ids"] = list(candidate_ids)
            plan["strategy"] = strategy
            plan["target"] = target
            if reason is not None:
                plan["owner_reason"] = reason
            return plan

        def save_plan(plan, cfg):
            saved.append(plan["plan_id"])
            return Path(cfg.state_dir) / "plans" / f"{plan['plan_id']}.json"

        consolidation_mod = fake_module(
            "consolidation",
            build_plan_from_candidates=build_plan_from_candidates,
            save_plan=save_plan,
        )
        expected_path = self.root / "expected.json"
        write_json(expected_path, [{"kind": "none"}])
        with mock.patch.dict(sys.modules, {"migration_index.consolidation": consolidation_mod}):
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "--json",
                    "consolidation",
                    "plan",
                    "--candidate",
                    "cand_1",
                    "--batch",
                    "cand_2,cand_3",
                    "cand_2",
                    "--strategy",
                    "prune",
                    "--reason",
                    "cleanup",
                    "--expected-differences",
                    str(expected_path),
                ]
            )
        self.assertEqual(code, 0, err)
        self.assertEqual(captured["candidate_ids"], ["cand_1", "cand_2", "cand_3"])
        self.assertEqual(captured["strategy"], "prune")
        self.assertEqual(captured["reason"], "cleanup")
        self.assertEqual(captured["expected_differences"], [{"kind": "none"}])
        self.assertEqual(saved, ["plan_test_1"])
        env = json.loads(out)
        self.assertEqual(env["data"]["plan_id"], "plan_test_1")
        self.assertEqual(env["data"]["plan_digest"], DIGEST_A)
        self.assertEqual(env["data"]["affected_paths"], [MIGRATION_PATH])

        # Validation failures happen before calling the builder.
        with mock.patch.dict(sys.modules, {"migration_index.consolidation": consolidation_mod}):
            code, out, err = run_cli(
                ["--repo-root", str(self.root), "--json", "consolidation", "plan"]
            )
            self.assertEqual(code, EXIT_INVALID)
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "--json",
                    "consolidation",
                    "plan",
                    "--candidate",
                    "cand_1",
                    "--strategy",
                    "combine",
                ]
            )
            self.assertEqual(code, EXIT_INVALID)
            self.assertIn("--target", err)
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "--json",
                    "consolidation",
                    "plan",
                    "--candidate",
                    "cand_1",
                    "--strategy",
                    "split",
                ]
            )
            self.assertEqual(code, EXIT_INVALID)
            self.assertIn("--new-id", err)
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "--json",
                    "consolidation",
                    "plan",
                    "--candidate",
                    "cand_1",
                    "--expected-differences",
                    str(self.root / "missing_expected.json"),
                ]
            )
            self.assertEqual(code, EXIT_INVALID)
        # Human preview shows digest, paths, diff and reason.
        with mock.patch.dict(sys.modules, {"migration_index.consolidation": consolidation_mod}):
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "consolidation",
                    "plan",
                    "--candidate",
                    "cand_1",
                    "--strategy",
                    "prune",
                    "--reason",
                    "cleanup",
                ]
            )
        self.assertEqual(code, 0)
        self.assertIn("Plan: plan_test_1", out)
        self.assertIn(DIGEST_A, out)
        self.assertIn(MIGRATION_PATH, out)
        self.assertIn("Diff preview:", out)
        self.assertIn("-UPDATE x;", out)
        self.assertIn("+UPDATE y;", out)
        self.assertIn("Reason: cleanup", out)
        self.assertIn("Approval: no automatic approval", out)

    def test_edit_plan(self):
        captured = {}
        saved = []

        def build_edit_plan(relpath, patch_text_or_path, reason, cfg, *, expected_differences=None):
            captured.update(
                relpath=relpath,
                patch=patch_text_or_path,
                reason=reason,
                expected_differences=expected_differences,
            )
            plan = make_plan("plan_edit_1", plan_kind="manual-edit")
            plan["owner_reason"] = reason
            return plan

        editing_mod = fake_module("editing", build_edit_plan=build_edit_plan)
        consolidation_mod = fake_module(
            "consolidation",
            save_plan=lambda plan, cfg: saved.append(plan["plan_id"]) or Path("x"),
        )
        patch_path = self.root / "edit.patch"
        patch_path.write_text("--- a/x\n+++ b/x\n", encoding="utf-8", newline="\n")
        with mock.patch.dict(
            sys.modules,
            {"migration_index.editing": editing_mod, "migration_index.consolidation": consolidation_mod},
        ):
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "--json",
                    "edit",
                    "plan",
                    "--file",
                    MIGRATION_PATH,
                    "--patch",
                    str(patch_path),
                    "--reason",
                    "fix typo",
                ]
            )
        self.assertEqual(code, 0, err)
        self.assertEqual(captured["relpath"], MIGRATION_PATH)
        self.assertEqual(captured["reason"], "fix typo")
        self.assertEqual(captured["patch"], str(patch_path))
        self.assertEqual(saved, ["plan_edit_1"])
        data = json.loads(out)["data"]
        self.assertEqual(data["plan_id"], "plan_edit_1")

        with mock.patch.dict(
            sys.modules,
            {"migration_index.editing": editing_mod, "migration_index.consolidation": consolidation_mod},
        ):
            # Invalid active path rejected before calling editing.
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "--json",
                    "edit",
                    "plan",
                    "--file",
                    "sql/old_migrations/x.sql",
                    "--patch",
                    str(patch_path),
                    "--reason",
                    "r",
                ]
            )
            self.assertEqual(code, EXIT_BLOCKED)
            self.assertEqual(json.loads(err)["error"]["code"], "scope_violation")
            # Missing patch file is invalid argument.
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "--json",
                    "edit",
                    "plan",
                    "--file",
                    MIGRATION_PATH,
                    "--patch",
                    str(self.root / "nope.patch"),
                    "--reason",
                    "r",
                ]
            )
            self.assertEqual(code, EXIT_INVALID)

    def test_plan_show(self):
        plan = make_plan()
        consolidation_mod = fake_module("consolidation", load_plan=lambda plan_id, cfg: plan)
        with mock.patch.dict(sys.modules, {"migration_index.consolidation": consolidation_mod}):
            code, out, err = run_cli(
                ["--repo-root", str(self.root), "--json", "plan", "show", "plan_test_1"]
            )
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["data"]["plan_id"], "plan_test_1")
        with mock.patch.dict(sys.modules, {"migration_index.consolidation": consolidation_mod}):
            code, out, err = run_cli(["--repo-root", str(self.root), "plan", "show", "plan_test_1"])
        self.assertEqual(code, 0)
        for token in ("Plan: plan_test_1", DIGEST_A, MIGRATION_PATH, "Diff preview:", "Reason: remove redundant assignment"):
            self.assertIn(token, out)

    def test_plan_show_unknown(self):
        def missing(plan_id, cfg):
            raise FileNotFoundError(plan_id)

        consolidation_mod = fake_module("consolidation", load_plan=missing)
        with mock.patch.dict(sys.modules, {"migration_index.consolidation": consolidation_mod}):
            code, out, err = run_cli(
                ["--repo-root", str(self.root), "--json", "plan", "show", "plan_missing"]
            )
        self.assertEqual(code, EXIT_INVALID)
        self.assertEqual(json.loads(err)["error"]["code"], "unknown_plan")
        with mock.patch.dict(sys.modules, {"migration_index.consolidation": consolidation_mod}):
            code, out, err = run_cli(
                ["--repo-root", str(self.root), "--json", "plan", "show", "../escape"]
            )
        self.assertEqual(code, EXIT_INVALID)
        self.assertEqual(json.loads(err)["error"]["code"], "invalid_plan_id")

    def test_plan_apply_requires_digest_actor_and_exact_digest(self):
        plan = make_plan()
        calls = []

        def load_plan(plan_id, cfg):
            return plan

        def apply_plan(plan_id, approve_digest, cfg, *, actor_label="owner", reason=None):
            calls.append((plan_id, approve_digest, cfg.repo_root, actor_label, reason))
            return {"ok": True, "status": "committed", "transaction_id": "tx_1", "plan_digest": approve_digest}

        consolidation_mod = fake_module("consolidation", load_plan=load_plan)
        transaction_mod = fake_module("transaction", apply_plan=apply_plan)
        modules = {
            "migration_index.consolidation": consolidation_mod,
            "migration_index.transaction": transaction_mod,
        }
        with mock.patch.dict(sys.modules, modules):
            # Missing required flags (argparse) never call apply_plan.
            code, out, err = run_cli(
                ["--repo-root", str(self.root), "--json", "plan", "apply", "plan_test_1", "--actor", "owner"]
            )
            self.assertEqual(code, EXIT_INVALID)
            self.assertEqual(calls, [])
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "--json",
                    "plan",
                    "apply",
                    "plan_test_1",
                    "--approve-digest",
                    DIGEST_A,
                ]
            )
            self.assertEqual(code, EXIT_INVALID)
            self.assertEqual(calls, [])
            # Empty values rejected before loading/calling.
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "--json",
                    "plan",
                    "apply",
                    "plan_test_1",
                    "--approve-digest",
                    "   ",
                    "--actor",
                    "owner",
                ]
            )
            self.assertEqual(code, EXIT_INVALID)
            self.assertEqual(json.loads(err)["error"]["code"], "missing_approval")
            self.assertEqual(calls, [])
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "--json",
                    "plan",
                    "apply",
                    "plan_test_1",
                    "--approve-digest",
                    DIGEST_A,
                    "--actor",
                    "  ",
                ]
            )
            self.assertEqual(code, EXIT_INVALID)
            self.assertEqual(json.loads(err)["error"]["code"], "missing_actor")
            self.assertEqual(calls, [])
            # Wrong digest blocked without calling apply_plan.
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "--json",
                    "plan",
                    "apply",
                    "plan_test_1",
                    "--approve-digest",
                    DIGEST_B,
                    "--actor",
                    "owner",
                ]
            )
            self.assertEqual(code, EXIT_BLOCKED)
            env = json.loads(err)
            self.assertEqual(env["error"]["code"], "approval_digest_mismatch")
            self.assertEqual(calls, [])
            # Exact digest + non-empty actor succeeds and shows plan preview.
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "--json",
                    "plan",
                    "apply",
                    "plan_test_1",
                    "--approve-digest",
                    DIGEST_A,
                    "--actor",
                    "owner",
                    "--reason",
                    "approved by owner",
                ]
            )
            self.assertEqual(code, 0, err)
            self.assertEqual(
                calls,
                [("plan_test_1", DIGEST_A, self.root.resolve(), "owner", "approved by owner")],
            )
            data = json.loads(out)["data"]
            self.assertEqual(data["result"]["status"], "committed")
            self.assertEqual(data["actor"], "owner")

            # Human output displays plan ID/digest/paths/diff/reason before result.
            calls.clear()
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "plan",
                    "apply",
                    "plan_test_1",
                    "--approve-digest",
                    DIGEST_A,
                    "--actor",
                    "owner",
                ]
            )
            self.assertEqual(code, 0)
            for token in ("Plan: plan_test_1", DIGEST_A, MIGRATION_PATH, "Diff preview:", "Apply result"):
                self.assertIn(token, out)
            self.assertIn(DIGEST_A, out)

            # Apply result blocked maps to exit 4.
            calls.clear()

            def blocked_apply(*args, **kwargs):
                return {"ok": False, "blocked": True, "status": "blocked"}

            transaction_mod.apply_plan = blocked_apply
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "--json",
                    "plan",
                    "apply",
                    "plan_test_1",
                    "--approve-digest",
                    DIGEST_A,
                    "--actor",
                    "owner",
                ]
            )
            self.assertEqual(code, EXIT_BLOCKED)
            self.assertFalse(json.loads(out)["ok"])
            self.assertEqual(json.loads(out)["data"]["result"]["status"], "blocked")

    def test_plan_and_rollback_verify(self):
        plan = make_plan()
        holder = {"result": {"verified": True, "verification_kind": "mariadb-disposable", "runtime_verified": True, "mismatches": []}}
        calls = []

        def verify_plan(p, profile, cfg):
            calls.append((p["plan_id"], profile))
            return holder["result"]

        consolidation_mod = fake_module("consolidation", load_plan=lambda plan_id, cfg: plan)
        verification_mod = fake_module("verification", verify_plan=verify_plan)
        profile_path = self.root / "profile.toml"
        profile_path.write_text("[profile]\n", encoding="utf-8", newline="\n")
        with mock.patch.dict(
            sys.modules,
            {"migration_index.consolidation": consolidation_mod, "migration_index.verification": verification_mod},
        ):
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "--json",
                    "plan",
                    "verify",
                    "plan_test_1",
                    "--profile",
                    str(profile_path),
                ]
            )
            self.assertEqual(code, 0, err)
            self.assertEqual(calls[-1], ("plan_test_1", str(profile_path)))
            data = json.loads(out)["data"]
            self.assertEqual(data["plan_id"], "plan_test_1")
            self.assertTrue(data["verification"]["verified"])

            holder["result"] = {"verified": False, "mismatches": [{"x": 1}]}
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "--json",
                    "plan",
                    "verify",
                    "plan_test_1",
                    "--profile",
                    str(profile_path),
                ]
            )
            self.assertEqual(code, EXIT_CHECK_FAILED)
            holder["result"] = {"verified": False, "unavailable": True, "mismatches": []}
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "--json",
                    "rollback",
                    "verify",
                    "plan_test_1",
                    "--profile",
                    str(profile_path),
                ]
            )
            self.assertEqual(code, EXIT_UNAVAILABLE)

    def test_rollback_plan(self):
        plan = make_plan("plan_rb_1", plan_kind="rollback")
        saved = []
        history_calls = []

        class FakeHistory:
            def __init__(self, cfg):
                self.cfg = cfg

            def transaction(self, tx_id):
                history_calls.append(tx_id)
                return {"transaction_id": tx_id, "event_type": "committed"} if tx_id == "tx_1" else None

        consolidation_mod = fake_module(
            "consolidation",
            save_plan=lambda p, cfg: saved.append(p["plan_id"]) or Path("x"),
        )
        rollback_mod = fake_module("rollback", build_rollback_plan=lambda tx_id, cfg: plan)
        history_mod = fake_module("history", History=FakeHistory)
        with mock.patch.dict(
            sys.modules,
            {
                "migration_index.consolidation": consolidation_mod,
                "migration_index.rollback": rollback_mod,
                "migration_index.history": history_mod,
            },
        ):
            code, out, err = run_cli(
                ["--repo-root", str(self.root), "--json", "rollback", "plan", "tx_1"]
            )
            self.assertEqual(code, 0, err)
            self.assertEqual(history_calls, ["tx_1"])
            self.assertEqual(saved, ["plan_rb_1"])
            data = json.loads(out)["data"]
            self.assertEqual(data["transaction_id"], "tx_1")
            self.assertEqual(data["plan_id"], "plan_rb_1")
            self.assertEqual(data["plan"]["plan_kind"], "rollback")
            code, out, err = run_cli(
                ["--repo-root", str(self.root), "--json", "rollback", "plan", "tx_unknown"]
            )
            self.assertEqual(code, EXIT_INVALID)
            self.assertEqual(json.loads(err)["error"]["code"], "unknown_transaction")
            code, out, err = run_cli(["--repo-root", str(self.root), "rollback", "plan", "tx_1"])
            self.assertEqual(code, 0)
            self.assertIn("Plan: plan_rb_1", out)
            self.assertIn("Kind: rollback", out)

    def test_rollback_apply_approval_and_kind(self):
        rb_plan = make_plan("plan_rb_1", plan_kind="rollback", digest=DIGEST_B)
        non_rb_plan = make_plan("plan_test_1", plan_kind="consolidation", digest=DIGEST_A)
        calls = []

        def load_plan(plan_id, cfg):
            return non_rb_plan if plan_id == "plan_test_1" else rb_plan

        def apply_rollback(plan_id, approve_digest, cfg, *, actor_label="owner"):
            calls.append((plan_id, approve_digest, actor_label))
            return {"ok": True, "status": "rolled_back"}

        consolidation_mod = fake_module("consolidation", load_plan=load_plan)
        rollback_mod = fake_module("rollback", apply_rollback=apply_rollback)
        modules = {
            "migration_index.consolidation": consolidation_mod,
            "migration_index.rollback": rollback_mod,
        }
        with mock.patch.dict(sys.modules, modules):
            # Missing digest/actor.
            code, out, err = run_cli(
                ["--repo-root", str(self.root), "--json", "rollback", "apply", "plan_rb_1", "--actor", "owner"]
            )
            self.assertEqual(code, EXIT_INVALID)
            self.assertEqual(calls, [])
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "--json",
                    "rollback",
                    "apply",
                    "plan_rb_1",
                    "--approve-digest",
                    DIGEST_B,
                ]
            )
            self.assertEqual(code, EXIT_INVALID)
            self.assertEqual(calls, [])
            # Digest mismatch.
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "--json",
                    "rollback",
                    "apply",
                    "plan_rb_1",
                    "--approve-digest",
                    DIGEST_A,
                    "--actor",
                    "owner",
                ]
            )
            self.assertEqual(code, EXIT_BLOCKED)
            self.assertEqual(json.loads(err)["error"]["code"], "approval_digest_mismatch")
            self.assertEqual(calls, [])
            # Non-rollback plan refused.
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "--json",
                    "rollback",
                    "apply",
                    "plan_test_1",
                    "--approve-digest",
                    DIGEST_A,
                    "--actor",
                    "owner",
                ]
            )
            self.assertEqual(code, EXIT_BLOCKED)
            self.assertEqual(json.loads(err)["error"]["code"], "not_rollback_plan")
            self.assertEqual(calls, [])
            # Exact digest succeeds.
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "--json",
                    "rollback",
                    "apply",
                    "plan_rb_1",
                    "--approve-digest",
                    DIGEST_B,
                    "--actor",
                    "owner",
                ]
            )
            self.assertEqual(code, 0, err)
            self.assertEqual(calls, [("plan_rb_1", DIGEST_B, "owner")])
            self.assertEqual(json.loads(out)["data"]["result"]["status"], "rolled_back")
            calls.clear()
            code, out, err = run_cli(
                [
                    "--repo-root",
                    str(self.root),
                    "rollback",
                    "apply",
                    "plan_rb_1",
                    "--approve-digest",
                    DIGEST_B,
                    "--actor",
                    "owner",
                ]
            )
            self.assertEqual(code, 0)
            self.assertIn("Plan: plan_rb_1", out)
            self.assertIn("Rollback apply result", out)


class HistoryAndRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.root = make_repo(self)

    def _fake_history(self, events, verify_result, tx=None, blobs=None):
        class FakeHistory:
            def __init__(self, cfg):
                self.cfg = cfg

            def events(self):
                return events

            def verify(self):
                return verify_result

            def transaction(self, tx_id):
                return tx

            def get_blob(self, sha):
                if blobs and sha in blobs:
                    return blobs[sha]
                raise KeyError(sha)

        return fake_module("history", History=FakeHistory)

    def test_history_list_show_and_verify(self):
        events = [
            {
                "seq": 1,
                "event_id": "ev_1",
                "event_type": "initial_snapshot",
                "transaction_id": None,
                "actor_label": "system",
                "timestamp": "2026-01-01T00:00:00Z",
                "plan_digest": None,
                "affected_paths": [],
                "event_hash": "a" * 64,
            },
            {
                "seq": 2,
                "event_id": "ev_2",
                "event_type": "committed",
                "transaction_id": "tx_1",
                "actor_label": "owner",
                "timestamp": "2026-01-01T00:01:00Z",
                "plan_digest": DIGEST_A,
                "affected_paths": [MIGRATION_PATH],
                "event_hash": "b" * 64,
            },
        ]
        history_mod = self._fake_history(events, {"ok": True, "events": 2, "errors": []})
        with mock.patch.dict(sys.modules, {"migration_index.history": history_mod}):
            code, out, err = run_cli(["--repo-root", str(self.root), "--json", "history", "list"])
            self.assertEqual(code, 0, err)
            data = json.loads(out)["data"]
            self.assertEqual(data["counts"]["total"], 2)
            self.assertEqual(data["events"][0]["event_type"], "initial_snapshot")

            code, out, err = run_cli(
                ["--repo-root", str(self.root), "--json", "history", "list", "--limit", "1"]
            )
            data = json.loads(out)["data"]
            self.assertEqual(len(data["events"]), 1)
            self.assertTrue(data["pagination"]["truncated"])

            code, out, err = run_cli(
                ["--repo-root", str(self.root), "--json", "history", "show", "tx_1"]
            )
            self.assertEqual(code, 0, err)
            data = json.loads(out)["data"]
            self.assertEqual(len(data["events"]), 1)
            self.assertEqual(data["events"][0]["seq"], 2)
            code, out, err = run_cli(
                ["--repo-root", str(self.root), "--json", "history", "show", "tx_unknown"]
            )
            self.assertEqual(code, EXIT_INVALID)
            self.assertEqual(json.loads(err)["error"]["code"], "unknown_transaction")

            code, out, err = run_cli(["--repo-root", str(self.root), "--json", "history", "verify"])
            self.assertEqual(code, 0, err)
            self.assertTrue(json.loads(out)["data"]["ok"])
            code, out, err = run_cli(["--repo-root", str(self.root), "history", "verify"])
            self.assertEqual(code, 0)
            self.assertIn("verified", out)

        history_mod = self._fake_history(events, {"ok": False, "events": 2, "errors": [{"message": "hash mismatch"}]})
        with mock.patch.dict(sys.modules, {"migration_index.history": history_mod}):
            code, out, err = run_cli(["--repo-root", str(self.root), "--json", "history", "verify"])
        self.assertEqual(code, EXIT_CHECK_FAILED)
        env = json.loads(out)
        self.assertFalse(env["ok"])
        self.assertIn("hash mismatch", out)

    def test_history_diff_uses_blobs(self):
        tx = {
            "transaction_id": "tx_1",
            "affected_paths": [MIGRATION_PATH],
            "before_blobs": {MIGRATION_PATH: "sha_before"},
            "after_blobs": {MIGRATION_PATH: "sha_after"},
            "before_corpus_digest": "1" * 64,
            "after_corpus_digest": "2" * 64,
        }
        blobs = {
            "sha_before": b"UPDATE creature SET name='Old';\n",
            "sha_after": b"UPDATE creature SET name='New';\n",
        }
        history_mod = self._fake_history([], {"ok": True}, tx=tx, blobs=blobs)
        with mock.patch.dict(sys.modules, {"migration_index.history": history_mod}):
            code, out, err = run_cli(
                ["--repo-root", str(self.root), "--json", "history", "diff", "tx_1"]
            )
        self.assertEqual(code, 0, err)
        data = json.loads(out)["data"]
        self.assertEqual(len(data["files"]), 1)
        self.assertEqual(data["files"][0]["path"], MIGRATION_PATH)
        self.assertIn("-UPDATE creature SET name='Old';", data["diff"])
        self.assertIn("+UPDATE creature SET name='New';", data["diff"])
        with mock.patch.dict(sys.modules, {"migration_index.history": history_mod}):
            code, out, err = run_cli(["--repo-root", str(self.root), "history", "diff", "tx_1"])
        self.assertEqual(code, 0)
        self.assertIn("Transaction diff: tx_1", out)
        self.assertIn("+UPDATE creature", out)
        history_mod = self._fake_history([], {"ok": True}, tx=None)
        with mock.patch.dict(sys.modules, {"migration_index.history": history_mod}):
            code, out, err = run_cli(["--repo-root", str(self.root), "--json", "history", "diff", "nope"])
        self.assertEqual(code, EXIT_INVALID)
        self.assertEqual(json.loads(err)["error"]["code"], "unknown_transaction")

    def test_history_missing_journal_maps_to_stale(self):
        class MissingHistory:
            def __init__(self, cfg):
                pass

            def events(self):
                raise FileNotFoundError("history.jsonl")

        history_mod = fake_module("history", History=MissingHistory)
        with mock.patch.dict(sys.modules, {"migration_index.history": history_mod}):
            code, out, err = run_cli(["--repo-root", str(self.root), "--json", "history", "list"])
        self.assertEqual(code, EXIT_STALE)
        self.assertEqual(json.loads(err)["error"]["code"], "missing_history")

    def test_recovery_status_and_restore(self):
        calls = []
        holder = {"status": {"ok": True, "incomplete": [], "journal_events": 4}, "restore": {"ok": True, "status": "recovered"}}

        def recovery_status(cfg):
            return holder["status"]

        def recovery_restore(tx_id, cfg, *, actor_label="owner"):
            calls.append((tx_id, actor_label))
            return holder["restore"]

        transaction_mod = fake_module(
            "transaction", recovery_status=recovery_status, recovery_restore=recovery_restore
        )
        with mock.patch.dict(sys.modules, {"migration_index.transaction": transaction_mod}):
            code, out, err = run_cli(["--repo-root", str(self.root), "--json", "recovery", "status"])
            self.assertEqual(code, 0, err)
            data = json.loads(out)["data"]
            self.assertEqual(data["journal_events"], 4)
            code, out, err = run_cli(["--repo-root", str(self.root), "recovery", "status"])
            self.assertEqual(code, 0)
            self.assertIn("Recovery status (read-only)", out)

            holder["status"] = {"ok": False, "errors": ["journal corrupt"]}
            code, out, err = run_cli(["--repo-root", str(self.root), "--json", "recovery", "status"])
            self.assertEqual(code, EXIT_CHECK_FAILED)

            holder["status"] = {"ok": True, "incomplete": [{"transaction_id": "tx_2", "event_type": "applied"}]}
            code, out, err = run_cli(["--repo-root", str(self.root), "--json", "recovery", "status"])
            self.assertEqual(code, 0)
            self.assertIn("Incomplete transaction(s)", run_cli(["--repo-root", str(self.root), "recovery", "status"])[1])

            code, out, err = run_cli(
                ["--repo-root", str(self.root), "--json", "recovery", "restore", "tx_2", "--actor", "owner"]
            )
            self.assertEqual(code, 0, err)
            self.assertEqual(calls, [("tx_2", "owner")])
            data = json.loads(out)["data"]
            self.assertEqual(data["result"]["status"], "recovered")

            # Default actor is "owner"; empty actor rejected without calling.
            calls.clear()
            code, out, err = run_cli(
                ["--repo-root", str(self.root), "--json", "recovery", "restore", "tx_2"]
            )
            self.assertEqual(code, 0)
            self.assertEqual(calls, [("tx_2", "owner")])
            code, out, err = run_cli(
                ["--repo-root", str(self.root), "--json", "recovery", "restore", "tx_2", "--actor", "  "]
            )
            self.assertEqual(code, EXIT_INVALID)
            self.assertEqual(calls, [("tx_2", "owner")])

            holder["restore"] = {"ok": False, "blocked": True, "status": "blocked"}
            code, out, err = run_cli(
                ["--repo-root", str(self.root), "--json", "recovery", "restore", "tx_2", "--actor", "owner"]
            )
            self.assertEqual(code, EXIT_BLOCKED)


class ReportingTests(unittest.TestCase):
    def test_envelope_sorted_and_error(self):
        env = reporting.json_envelope("stats", {"b": 1, "a": 2})
        self.assertEqual(env["schema_version"], 1)
        self.assertEqual(env["command"], "stats")
        self.assertTrue(env["ok"])
        text = reporting.render_json(env)
        parsed = json.loads(text)
        self.assertEqual(list(parsed.keys()), sorted(parsed.keys()))
        error_env = reporting.json_envelope("stats", ok=False, error={"code": "x", "message": "m", "exit_code": 4})
        self.assertEqual(error_env["error"]["code"], "x")
        self.assertEqual(error_env["error"]["exit_code"], 4)
        self.assertNotIn("data", error_env)

    def test_format_table_and_kv_and_duration(self):
        table = reporting.format_table(["A", "B"], [[1, "x"], [None, True]])
        self.assertIn("A | B", table)
        self.assertIn("1 | x", table)
        self.assertIn("- | yes", table)
        kv = reporting.format_kv({"longer_key": 1, "a": "b"})
        self.assertIn("longer_key : 1", kv)
        self.assertEqual(reporting.format_duration(0.25), "250ms")
        self.assertEqual(reporting.format_duration(1.5), "1.50s")
        self.assertEqual(reporting.format_duration(65), "1m 05s")
        self.assertEqual(reporting.format_bytes(2048), "2.0 KiB")
        self.assertEqual(reporting.format_bytes(512), "512 B")

    def test_format_span_and_value_and_pagination(self):
        span = reporting.format_span(
            {"path": MIGRATION_PATH, "start_line": 3, "end_line": 4, "start_offset": 10, "end_offset": 20}
        )
        self.assertEqual(span, f"{MIGRATION_PATH}:3-4 (offsets 10-20)")
        self.assertEqual(reporting.format_value({"kind": "null"}), "NULL")
        self.assertEqual(reporting.format_value({"kind": "literal", "value": "New", "raw": "'New'"}), "New (raw: 'New')")
        self.assertEqual(reporting.format_value({"kind": "expression", "raw": "NOW()"}), "NOW()")
        self.assertEqual(reporting.format_value({"kind": "variable", "ref": "v"}), "@v")
        page = reporting.paginate(list(range(5)), limit=2, offset=1)
        self.assertEqual(page["items"], [1, 2])
        self.assertEqual(page["total"], 5)
        self.assertTrue(page["truncated"])
        self.assertEqual(page["next_offset"], 3)
        self.assertIn("Showing 2-3 of 5", reporting.format_pagination(page))

    def test_plan_preview_and_diff_preview_truncation(self):
        plan = make_plan()
        preview = reporting.format_plan_preview(plan)
        for token in ("plan_test_1", DIGEST_A, MIGRATION_PATH, "Diff preview:", "remove redundant assignment", "Approval: no automatic approval"):
            self.assertIn(token, preview)
        many = [
            {"path": "sql/migrations/x.sql", "action": "modify", "patch": "".join(f"+line {i}\n" for i in range(200))}
        ]
        diff = reporting.format_diff_preview(many, max_lines=5)
        self.assertIn("truncated", diff)
        self.assertIn("No file changes", reporting.format_diff_preview([]))


if __name__ == "__main__":
    unittest.main()
