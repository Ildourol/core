"""Unit tests for migration_index.consolidation (audit + plan builders)."""

from __future__ import annotations

from collections import Counter
import copy
import json
from pathlib import Path
import tempfile
import unittest

from migration_index import consolidation, editing, model
from migration_index.config import Config
from migration_index.sqlsplit import split_native
from migration_index.util import canonical_json, sha256_bytes, sha256_text


class FixtureEnv:
    def __init__(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="mi-consolidation-test-")
        self.root = Path(self._tmp.name).resolve()
        (self.root / ".migration-index-fixture").write_text("fixture\n", encoding="utf-8")
        (self.root / "sql" / "migrations").mkdir(parents=True, exist_ok=True)
        (self.root / "tools" / "migration_index").mkdir(parents=True, exist_ok=True)
        self.cfg = Config(repo_root=self.root, fixture_mode=True)

    def close(self) -> None:
        self._tmp.cleanup()

    def write(self, relpath: str, data: bytes | str) -> Path:
        path = self.root / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, str):
            path.write_bytes(data.encode("utf-8"))
        else:
            path.write_bytes(data)
        return path

    def read(self, relpath: str) -> bytes | None:
        path = self.root / relpath
        return path.read_bytes() if path.is_file() else None

    def write_eligibility(self, allowed_relpaths: list[str] | None = None, status_map: dict[str, str] | None = None) -> None:
        if allowed_relpaths is None:
            allowed_relpaths = sorted(
                str(p.relative_to(self.root)).replace("\\", "/")
                for p in (self.root / "sql" / "migrations").glob("*.sql")
            )
        entries = {}
        for rel in allowed_relpaths:
            path = self.root / rel
            name = path.name
            stem = name[: -len(".sql")]
            native_id, database = stem.rsplit("_", 1)
            entries[rel] = {
                "native_id": native_id,
                "database": database,
                "sha256": sha256_bytes(path.read_bytes()),
                "status": (status_map or {}).get(rel, "unreleased-confirmed"),
                "evidence": "unit test owner attestation",
                "owner_attestation": {
                    "actor": "unit-owner",
                    "date": "2026-01-01",
                    "statement": "Synthetic fixture file may be consolidated in unit tests.",
                },
                "supported_deployment_scope": "solo-gm-realm",
                "upgrade_compatibility": {
                    "checked": True,
                    "starting_points": [],
                    "contains_id": False,
                    "placement_dependencies": "no supported starting point depends on original placement",
                },
                "assessed_at": "2026-01-01",
                "expires": "2099-01-01",
            }
        manifest = {"schema_version": 1, "migrations": entries}
        self.write("tools/migration_index/eligibility.json", json.dumps(manifest, sort_keys=True, indent=2) + "\n")

    def write_candidates(self, candidates: list[dict]) -> None:
        lines = "".join(canonical_json(c) + "\n" for c in candidates)
        self.write("tools/migration_index/generated/consolidation_candidates.jsonl", lines)


def value_literal(value, value_type: str | None = None) -> dict:
    if value_type is None:
        if isinstance(value, int):
            value_type = "number"
        else:
            value_type = "string"
    if value_type == "string":
        raw = "'" + str(value).replace("'", "''") + "'"
    else:
        raw = str(value)
    return {
        "kind": "literal",
        "value_type": value_type,
        "value": str(value),
        "raw": raw,
        "ref": None,
    }


def _migration_id_for(relpath: str) -> str:
    name = relpath.rsplit("/", 1)[-1]
    return name[: -len(".sql")]


def _statement_info(env: FixtureEnv, relpath: str, statement_ordinal: int = 1) -> tuple[dict, str]:
    raw = env.read(relpath)
    assert raw is not None
    text = raw.decode("utf-8")
    stmts = split_native(text)
    st = stmts[statement_ordinal - 1]
    source = {
        "start_line": st.start_line,
        "end_line": st.end_line,
        "start_offset": st.start_offset,
        "end_offset": st.end_offset,
        "statement_sha256": sha256_text(st.text),
    }
    return source, st.text


def make_update_op(
    env: FixtureEnv,
    relpath: str,
    *,
    database: str = "characters",
    table: str = "characters",
    key_columns: list[str] | None = None,
    key_values: list[dict] | None = None,
    assignments: list[tuple[str, dict]],
    statement_ordinal: int = 1,
    operation_ordinal: int = 1,
    condition=None,
    flags: list[str] | None = None,
    parse_status: str = "parsed",
    confidence: str = "static_exact",
    kind: str = "update",
    reads: list[dict] | None = None,
    role: str = "effective",
    effective: bool = True,
) -> dict:
    key_columns = key_columns or ["guid"]
    key_values = key_values or [value_literal(1)]
    source, stmt_text = _statement_info(env, relpath, statement_ordinal)
    mig_id = _migration_id_for(relpath)
    assign_dicts = [
        {
            "column": col,
            "value": val,
            "target_table": table,
            "ordinal": idx,
        }
        for idx, (col, val) in enumerate(assignments, 1)
    ]
    op_id = model.operation_id(relpath, statement_ordinal, operation_ordinal, kind)
    return {
        "id": op_id,
        "migration_id": mig_id,
        "path": relpath,
        "database": database,
        "stream": database,
        "statement_ordinal": statement_ordinal,
        "operation_ordinal": operation_ordinal,
        "role": role,
        "effective": effective,
        "kind": kind,
        "table": table,
        "target_database": database,
        "alias": None,
        "writes": [{"table": table, "columns": [c for c, _ in assignments], "action": "update"}],
        "reads": reads if reads is not None else [{"table": table, "columns": list(key_columns), "source": "where"}],
        "assignments": assign_dicts,
        "insert": None,
        "selector": {
            "type": "exact_composite_key" if len(key_columns) > 1 else "exact_single_key",
            "table": table,
            "key_columns": list(key_columns),
            "key_values": copy.deepcopy(key_values),
            "evidence": "schema",
            "key_kind": "primary",
            "raw": "WHERE " + " AND ".join(f"{c} = ?" for c in key_columns),
        },
        "condition": condition,
        "parse_status": parse_status,
        "confidence": confidence,
        "raw_excerpt": stmt_text[:240],
        "source": source,
        "flags": list(flags or []),
        "diagnostics": [],
        "ddl": None,
    }


def make_insert_op(
    env: FixtureEnv,
    relpath: str,
    *,
    database: str = "characters",
    table: str = "characters",
    columns: list[str],
    rows: list[list],
    statement_ordinal: int = 1,
    operation_ordinal: int = 1,
) -> dict:
    source, stmt_text = _statement_info(env, relpath, statement_ordinal)
    kind = "insert"
    return {
        "id": model.operation_id(relpath, statement_ordinal, operation_ordinal, kind),
        "migration_id": _migration_id_for(relpath),
        "path": relpath,
        "database": database,
        "stream": database,
        "statement_ordinal": statement_ordinal,
        "operation_ordinal": operation_ordinal,
        "role": "effective",
        "effective": True,
        "kind": kind,
        "table": table,
        "target_database": database,
        "alias": None,
        "writes": [{"table": table, "columns": list(columns), "action": "insert"}],
        "reads": [],
        "assignments": [],
        "insert": {
            "columns": list(columns),
            "rows": rows,
            "row_count": len(rows),
            "rows_truncated": False,
            "mode": "values",
            "ignore": False,
            "replace": False,
            "on_duplicate_key_update": None,
            "select_raw": None,
        },
        "selector": {"type": "all_rows", "table": table, "raw": ""},
        "condition": None,
        "parse_status": "parsed",
        "confidence": "static_exact",
        "raw_excerpt": stmt_text[:240],
        "source": source,
        "flags": [],
        "diagnostics": [],
        "ddl": None,
    }


def make_read_op(
    env: FixtureEnv,
    relpath: str,
    *,
    database: str = "characters",
    table: str = "characters",
    columns: list[str],
    statement_ordinal: int = 1,
    kind: str = "other",
    parse_status: str = "parsed",
    flags: list[str] | None = None,
) -> dict:
    source, stmt_text = _statement_info(env, relpath, statement_ordinal)
    return {
        "id": model.operation_id(relpath, statement_ordinal, 1, kind),
        "migration_id": _migration_id_for(relpath),
        "path": relpath,
        "database": database,
        "stream": database,
        "statement_ordinal": statement_ordinal,
        "operation_ordinal": 1,
        "role": "effective",
        "effective": True,
        "kind": kind,
        "table": table,
        "target_database": database,
        "alias": None,
        "writes": [],
        "reads": [{"table": table, "columns": list(columns), "source": "select"}],
        "assignments": [],
        "insert": None,
        "selector": {"type": "all_rows", "table": table, "raw": ""},
        "condition": None,
        "parse_status": parse_status,
        "confidence": "static_exact" if parse_status == "parsed" else "unresolved",
        "raw_excerpt": stmt_text[:240],
        "source": source,
        "flags": list(flags or []),
        "diagnostics": [],
        "ddl": None,
    }


def build_lineage(ops_with_entries: list[dict], overrides_ops: list[tuple[str, str, str]] | None = None) -> dict:
    entries = []
    seq = 1
    by_key = {}
    for op in ops_with_entries:
        if op.get("kind") != "update":
            continue
        selector = op.get("selector") or {}
        for assignment in op.get("assignments") or []:
            entry = {
                "id": f"entry_{seq}",
                "sequence": seq,
                "operation_id": op["id"],
                "migration_id": op["migration_id"],
                "event": "update",
                "event_type": "update",
                "action": "set",
                "scope": "proven_record",
                "database": op["database"],
                "table": op["table"],
                "column": assignment["column"],
                "value": copy.deepcopy(assignment["value"]),
                "key_columns": list(selector.get("key_columns") or []),
                "key_values": copy.deepcopy(selector.get("key_values") or []),
                "key_signature": canonical_json(
                    [op["database"], op["table"], selector.get("key_columns"), selector.get("key_values")]
                ),
                "condition": copy.deepcopy(op.get("condition")),
                "evidence": {"selector": selector.get("type")},
                "source": copy.deepcopy(op.get("source")),
                "notes": "",
            }
            entries.append(entry)
            by_key[(op["table"], assignment["column"], op["id"])] = entry
            seq += 1
    overrides = []
    if overrides_ops:
        for earlier_id, later_id, column in overrides_ops:
            overrides.append(
                {
                    "kind": "sequential_override",
                    "from_operation": earlier_id,
                    "to_operation": later_id,
                    "database": "characters",
                    "table": "characters",
                    "column": column,
                    "intervening_read": False,
                    "intervening_read_ops": [],
                }
            )
    finals = []
    if ops_with_entries:
        last = None
        for op in ops_with_entries:
            if op.get("kind") == "update":
                last = op
        if last is not None:
            selector = last.get("selector") or {}
            for assignment in last.get("assignments") or []:
                finals.append(
                    {
                        "operation_id": last["id"],
                        "column": assignment["column"],
                        "value": copy.deepcopy(assignment["value"]),
                        "key_columns": list(selector.get("key_columns") or []),
                        "key_values": copy.deepcopy(selector.get("key_values") or []),
                    }
                )
    return {"entries": entries, "overrides": overrides, "final_assignments": finals, "stats": {}, "diagnostics": []}


FILE1 = "sql/migrations/20200101000000_characters.sql"
FILE2 = "sql/migrations/20200101000001_characters.sql"
FILE3 = "sql/migrations/20200101000002_characters.sql"


def setup_golden_chain(env: FixtureEnv, *, with_name_fix: bool = True):
    if with_name_fix:
        file1_bytes = (
            b"\xef\xbb\xbf-- header comment\r\n"
            b"UPDATE characters SET level = 5000, name = 'Hero' WHERE guid = 1;\r\n"
            b"-- unrelated trailer\r\n"
        )
    else:
        file1_bytes = b"UPDATE characters SET level = 5000 WHERE guid = 1;\n"
    env.write(FILE1, file1_bytes)
    env.write(FILE2, b"UPDATE characters SET level = 4500 WHERE guid = 1;\n")
    env.write(FILE3, b"UPDATE characters SET level = 4800 WHERE guid = 1;\n")
    env.write_eligibility()
    if with_name_fix:
        op1 = make_update_op(
            env,
            FILE1,
            assignments=[("level", value_literal(5000)), ("name", value_literal("Hero"))],
        )
    else:
        op1 = make_update_op(env, FILE1, assignments=[("level", value_literal(5000))])
    op2 = make_update_op(env, FILE2, assignments=[("level", value_literal(4500))])
    op3 = make_update_op(env, FILE3, assignments=[("level", value_literal(4800))])
    ops = [op1, op2, op3]
    lineage = build_lineage(
        ops,
        overrides_ops=[(op1["id"], op2["id"], "level"), (op2["id"], op3["id"], "level")],
    )
    return ops, lineage


class AuditGoldenTests(unittest.TestCase):
    def setUp(self):
        self.env = FixtureEnv()

    def tearDown(self):
        self.env.close()

    def test_golden_chain_candidates_prune_partial_and_correction_chain(self):
        ops, lineage = setup_golden_chain(self.env)
        report = consolidation.audit_candidates(ops, lineage, [], [], self.env.cfg)
        candidates = report["candidates"]
        by_type = {}
        for c in candidates:
            by_type.setdefault(c["type"], []).append(c)

        # Correction chain candidate shows 5000 -> 4500 -> 4800 and prunes earlier assignments.
        self.assertIn("correction_chain", by_type)
        chain_cands = by_type["correction_chain"]
        self.assertEqual(len(chain_cands), 1)
        chain = chain_cands[0]
        self.assertEqual(chain["proof_status"], "proven")
        self.assertEqual(chain["status"], "eligible")
        values = [e["value"]["value"] for e in chain["lineage"]]
        self.assertEqual(values, ["5000", "4500", "4800"])
        edit_ops = {(e["op"], e["path"], tuple(e.get("assignment_ordinals") or [])) for e in chain["proposed_edit"]["edits"]}
        self.assertIn(("prune_assignments", FILE1, (1,)), edit_ops)
        self.assertIn(("remove_file", FILE2, ()), edit_ops)

        # Partial file candidate prunes only the obsolete assignment in place.
        self.assertIn("partially_superseded_file", by_type)
        partial = [c for c in by_type["partially_superseded_file"] if FILE1 in c["files"]][0]
        self.assertEqual(partial["proof_status"], "proven")
        self.assertEqual(partial["status"], "eligible")
        self.assertEqual(partial["files"], [FILE1])
        self.assertEqual(len(partial["proposed_edit"]["edits"]), 1)
        edit = partial["proposed_edit"]["edits"][0]
        self.assertEqual(edit["op"], "prune_assignments")
        self.assertEqual(edit["assignment_ordinals"], [1])
        self.assertIn("name = 'Hero'", partial["original_sql"][0]["statement"])
        self.assertEqual(partial["columns"], ["level"])
        self.assertEqual(partial["key_columns"], ["guid"])
        self.assertEqual(partial["lineage"][0]["value"]["value"], "5000")

        # Fully superseded file candidate for file2 (single obsolete statement).
        self.assertIn("fully_superseded_file", by_type)
        full = [c for c in by_type["fully_superseded_file"] if FILE2 in c["files"]][0]
        self.assertEqual(full["proof_status"], "proven")
        self.assertEqual(full["proposed_edit"]["edits"][0]["op"], "remove_file")
        self.assertEqual(full["estimated_reduction"]["files"], 1)

        # Merge candidate across chain files.
        self.assertIn("merge_candidate", by_type)
        merge = by_type["merge_candidate"][0]
        self.assertEqual(merge["proof_status"], "proven")
        self.assertEqual(merge["files"], [FILE1, FILE2, FILE3])
        self.assertEqual(merge["proposed_edit"]["target"], FILE3)
        self.assertEqual(merge["proposed_edit"]["sources"], [FILE1, FILE2])

        # Overlapping candidates are grouped together.
        group_with_partial_and_chain = [
            g
            for g in report["groups"]
            if partial["id"] in g["candidate_ids"] and chain["id"] in g["candidate_ids"]
        ]
        self.assertTrue(group_with_partial_and_chain)
        self.assertTrue(group_with_partial_and_chain[0]["overlapping"])
        self.assertIn(FILE1, group_with_partial_and_chain[0]["shared_files"])

        summary = report["summary"]
        self.assertEqual(summary["candidates_total"], len(candidates))
        self.assertGreaterEqual(summary["proven"], 3)
        self.assertGreaterEqual(summary["eligible"], 3)
        self.assertEqual(summary["detected"], len(candidates))
        self.assertIn("status_counts", summary)
        self.assertIn("proof_counts", summary)
        self.assertIsInstance(report["diagnostics"], list)

        # No speculative candidate is labeled safe.
        for c in candidates:
            if c["proof_status"] != "proven":
                self.assertNotEqual(c["status"], "eligible")
                self.assertEqual((c["proposed_edit"] or {}).get("edits"), [])

        # Write candidates and build plans from partial/full/correction-chain candidates.
        self.env.write_candidates(candidates)

        # Plan digest sensitivity.
        plan = consolidation.build_plan_from_candidates(
            partial["id"], "prune", self.env.cfg, reason="prune superseded level assignment"
        )
        self.assertEqual(plan["plan_kind"], "consolidation")
        self.assertEqual(plan["strategy"], "prune")
        self.assertEqual(plan["candidate_ids"], [partial["id"]])
        self.assertEqual(plan["expected_differences"], [])
        self.assertTrue(plan["declared_expected_differences"])
        self.assertTrue(plan["verification_required"])
        self.assertEqual(plan["approval_scope"], "single-plan-bound")
        self.assertEqual(plan["plan_digest"], consolidation.plan_digest(plan))
        self.assertEqual(plan["target_head"], "unknown")
        self.assertEqual(plan["blockers"], [])
        self.assertEqual(len(plan["files"]), 1)
        fentry = plan["files"][0]
        self.assertEqual(fentry["path"], FILE1)
        self.assertEqual(fentry["action"], "modify")
        self.assertEqual(fentry["before_sha256"], sha256_bytes(self.env.read(FILE1)))
        self.assertNotIn("level = 5000", editing.apply_unified_patch(FILE1, self.env.read(FILE1), fentry["patch"]).decode("utf-8"))
        self.assertEqual(editing.validate_plan_files(plan, self.env.cfg), [])
        materialized = editing.materialize_plan(plan, self.env.read)
        out = materialized[FILE1]
        self.assertTrue(out.startswith(b"\xef\xbb\xbf-- header comment\r\n"))
        self.assertNotIn(b"level = 5000", out)
        self.assertIn(b"name = 'Hero'", out)
        self.assertIn(b"-- unrelated trailer\r\n", out)
        self.assertEqual(out.count(b"\r\n"), self.env.read(FILE1).count(b"\r\n"))
        self.assertEqual(fentry["after_sha256"], sha256_bytes(out))
        # Patch is deterministic canonical diff.
        self.assertEqual(fentry["patch"], editing.build_file_patch(FILE1, self.env.read(FILE1), out))
        for edit in fentry["edits"]:
            self.assertEqual(edit["before_sha256"], fentry["before_sha256"])
            self.assertEqual(edit["after_sha256"], fentry["after_sha256"])
            self.assertEqual(edit["op"], "prune_assignments")

        # plan_digest changes on any field / patch / eligibility / hash change.
        base_digest = consolidation.plan_digest(plan)
        mutations = [
            lambda p: p.__setitem__("owner_reason", "different reason"),
            lambda p: p["files"][0].__setitem__("patch", p["files"][0]["patch"] + "\n"),
            lambda p: p["files"][0].__setitem__("after_sha256", "0" * 64),
            lambda p: p["before_hashes"].__setitem__(FILE1, "1" * 64),
            lambda p: p["eligibility_evidence"]["files"][FILE1].__setitem__("status", "blocked"),
            lambda p: p.__setitem__("runner_fingerprint", "2" * 64),
            lambda p: p.__setitem__("config_fingerprint", "3" * 64),
            lambda p: p["schema_fingerprint"].__setitem__("schema_version", 99),
            lambda p: p.__setitem__("verification_requirements", ["something-else"]),
        ]
        for mutate in mutations:
            mutated = copy.deepcopy(plan)
            mutate(mutated)
            self.assertNotEqual(consolidation.plan_digest(mutated), base_digest)

        # Rebuilding after eligibility changes changes the plan digest.
        self.env.write_eligibility([FILE2, FILE3])  # file1 now blocked
        plan_blocked = consolidation.build_plan_from_candidates(
            partial["id"], "prune", self.env.cfg, reason="prune superseded level assignment"
        )
        self.assertTrue(plan_blocked["eligibility_failures"])
        self.assertTrue(plan_blocked["blockers"])
        self.assertNotEqual(plan_blocked["plan_digest"], plan["plan_digest"])

        # Save / load plan roundtrip and tamper rejection.
        saved = consolidation.save_plan(plan, self.env.cfg)
        self.assertEqual(saved, self.env.cfg.state_dir / "plans" / f"{plan['plan_id']}.json")
        loaded = consolidation.load_plan(plan["plan_id"], self.env.cfg)
        self.assertEqual(loaded, plan)
        tampered = copy.deepcopy(plan)
        tampered["owner_reason"] = "tampered"
        saved.write_text(json.dumps(tampered), encoding="utf-8")
        with self.assertRaises(consolidation.ConsolidationError):
            consolidation.load_plan(plan["plan_id"], self.env.cfg)

        # Restore eligible manifest for full-file / chain plan tests.
        self.env.write_eligibility()
        full = [c for c in by_type["fully_superseded_file"] if FILE2 in c["files"]][0]
        full_plan = consolidation.build_plan_from_candidates(
            full["id"], "remove-file", self.env.cfg, reason="remove superseded file"
        )
        self.assertEqual(full_plan["files"][0]["action"], "delete")
        self.assertIsNone(full_plan["files"][0]["after_sha256"])
        self.assertEqual(editing.materialize_plan(full_plan, self.env.read), {FILE2: None})
        self.assertEqual(editing.validate_plan_files(full_plan, self.env.cfg), [])

        chain_plan = consolidation.build_plan_from_candidates(
            chain["id"], "prune", self.env.cfg, reason="prune correction chain earlier writes"
        )
        self.assertEqual(sorted(f["path"] for f in chain_plan["files"]), [FILE1, FILE2])
        actions = {f["path"]: f["action"] for f in chain_plan["files"]}
        self.assertEqual(actions, {FILE1: "modify", FILE2: "delete"})
        chain_mat = editing.materialize_plan(chain_plan, self.env.read)
        self.assertIsNone(chain_mat[FILE2])
        self.assertNotIn(b"level = 5000", chain_mat[FILE1])
        self.assertIn(b"name = 'Hero'", chain_mat[FILE1])

        # Unproven candidates cannot be used to build plans.
        self.env.write_eligibility()
        # (No unproven candidate in the pure golden chain; covered elsewhere.)

    def test_overlap_and_batch_rejects_overlapping_candidates(self):
        ops, lineage = setup_golden_chain(self.env)
        report = consolidation.audit_candidates(ops, lineage, [], [], self.env.cfg)
        self.env.write_candidates(report["candidates"])
        partial = [c for c in report["candidates"] if c["type"] == "partially_superseded_file"][0]
        chain = [c for c in report["candidates"] if c["type"] == "correction_chain"][0]
        with self.assertRaises(consolidation.ConsolidationError):
            consolidation.build_plan_from_candidates(
                [partial["id"], chain["id"]],
                "batch",
                self.env.cfg,
                reason="overlapping batch",
            )
        # Multiple ids with non-batch strategy rejected.
        with self.assertRaises(consolidation.ConsolidationError):
            consolidation.build_plan_from_candidates(
                [partial["id"], chain["id"]],
                "prune",
                self.env.cfg,
                reason="two ids for prune",
            )

    def test_insert_creation_retained_and_statement_removal_partial(self):
        file0 = "sql/migrations/20200101000000_characters.sql"
        file1 = "sql/migrations/20200101000001_characters.sql"
        file2 = "sql/migrations/20200101000002_characters.sql"
        file3 = "sql/migrations/20200101000003_characters.sql"
        self.env.write(file0, b"INSERT INTO characters (guid, level) VALUES (1, 1);\n")
        self.env.write(
            file1,
            b"INSERT INTO characters (guid, level) VALUES (2, 1);\n"
            b"UPDATE characters SET level = 5000 WHERE guid = 1;\n",
        )
        self.env.write(file2, b"UPDATE characters SET level = 4500 WHERE guid = 1;\n")
        self.env.write(file3, b"UPDATE characters SET level = 4800 WHERE guid = 1;\n")
        self.env.write_eligibility()
        op0 = make_insert_op(self.env, file0, columns=["guid", "level"], rows=[["1", "1"]])
        op1_insert = make_insert_op(self.env, file1, columns=["guid", "level"], rows=[["2", "1"]], statement_ordinal=1)
        op1_update = make_update_op(self.env, file1, assignments=[("level", value_literal(5000))], statement_ordinal=2)
        op2 = make_update_op(self.env, file2, assignments=[("level", value_literal(4500))])
        op3 = make_update_op(self.env, file3, assignments=[("level", value_literal(4800))])
        ops = [op0, op1_insert, op1_update, op2, op3]
        lineage = build_lineage(
            [op1_update, op2, op3],
            overrides_ops=[(op1_update["id"], op2["id"], "level"), (op2["id"], op3["id"], "level")],
        )
        report = consolidation.audit_candidates(ops, lineage, [], [], self.env.cfg)
        candidates = report["candidates"]
        # Insert-only file0 never becomes a removable candidate.
        for c in candidates:
            if c["type"] in ("fully_superseded_file", "partially_superseded_file", "correction_chain"):
                self.assertNotIn(file0, c["files"])
        # File1 keeps its INSERT creation and is partial, not fully superseded.
        file1_cands = [
            c
            for c in candidates
            if c["type"] in ("fully_superseded_file", "partially_superseded_file") and file1 in c["files"]
        ]
        self.assertEqual(len(file1_cands), 1)
        cand = file1_cands[0]
        self.assertEqual(cand["type"], "partially_superseded_file")
        self.assertNotIn("fully_superseded_file", [c["type"] for c in candidates if file1 in c["files"]])
        self.assertEqual(cand["proposed_edit"]["edits"][0]["op"], "remove_statement")
        self.env.write_candidates(candidates)
        plan = consolidation.build_plan_from_candidates(
            cand["id"], "prune", self.env.cfg, reason="remove only obsolete update statement"
        )
        out = editing.materialize_plan(plan, self.env.read)[file1]
        self.assertIn(b"INSERT INTO characters (guid, level) VALUES (2, 1);\n", out)
        self.assertNotIn(b"level = 5000", out)
        self.assertEqual(out, b"INSERT INTO characters (guid, level) VALUES (2, 1);\n")

        # Fully superseded file without unrelated effects: remove-file plan.
        full = [c for c in candidates if c["type"] == "fully_superseded_file" and file2 in c["files"]][0]
        full_plan = consolidation.build_plan_from_candidates(
            full["id"], "remove-file", self.env.cfg, reason="delete superseded file"
        )
        self.assertEqual(editing.materialize_plan(full_plan, self.env.read), {file2: None})

    def test_protected_eligibility_blocks_candidate_and_plan(self):
        ops, lineage = setup_golden_chain(self.env)
        self.env.write_eligibility([FILE2, FILE3])  # FILE1 missing -> protected
        report = consolidation.audit_candidates(ops, lineage, [], [], self.env.cfg)
        partial = [c for c in report["candidates"] if c["type"] == "partially_superseded_file" and FILE1 in c["files"]][0]
        self.assertEqual(partial["proof_status"], "proven")
        self.assertEqual(partial["status"], "blocked")
        self.assertTrue(any("eligibility_blocked" in b for b in partial["blockers"]))
        self.assertIn(FILE1, partial["eligibility"])
        self.assertFalse(partial["eligibility"][FILE1]["eligible"])
        # Fresh plan still saved/built with eligibility_failures and blockers.
        self.env.write_candidates(report["candidates"])
        plan = consolidation.build_plan_from_candidates(partial["id"], "prune", self.env.cfg, reason="try blocked prune")
        self.assertTrue(plan["eligibility_failures"])
        self.assertEqual(plan["eligibility_failures"][0]["path"], FILE1)
        self.assertTrue(plan["blockers"])
        self.assertFalse(plan["eligibility_evidence"]["eligible"])
        saved = consolidation.save_plan(plan, self.env.cfg)
        self.assertTrue(saved.is_file())
        loaded = consolidation.load_plan(plan["plan_id"], self.env.cfg)
        self.assertEqual(loaded["plan_digest"], plan["plan_digest"])
        # Other file eligibility remains available on multi-file candidates.
        chain = [c for c in report["candidates"] if c["type"] == "correction_chain"][0]
        self.assertTrue(chain["eligibility"][FILE2]["eligible"])
        self.assertFalse(chain["eligibility"][FILE1]["eligible"])

    def test_conditional_and_arithmetic_writes_blocked(self):
        f1 = "sql/migrations/20200101000000_characters.sql"
        f2 = "sql/migrations/20200101000001_characters.sql"
        self.env.write(f1, b"UPDATE characters SET level = 5000 WHERE guid = 1;\n")
        self.env.write(f2, b"UPDATE characters SET level = 4500 WHERE guid = 1 AND @flag = 1;\n")
        self.env.write_eligibility([f1, f2])
        op1 = make_update_op(self.env, f1, assignments=[("level", value_literal(5000))])
        op2 = make_update_op(
            self.env,
            f2,
            assignments=[("level", value_literal(4500))],
            condition={"type": "conditional", "raw": "@flag = 1"},
            confidence="static_conditional",
        )
        lineage = build_lineage([op1, op2])
        report = consolidation.audit_candidates([op1, op2], lineage, [], [], self.env.cfg)
        self.assertFalse([c for c in report["candidates"] if c["proof_status"] == "proven" and c["proposed_edit"].get("edits")])
        blocked = [c for c in report["candidates"] if f1 in c["files"] and c["proof_status"] == "blocked"]
        self.assertTrue(blocked)
        self.assertTrue(any("conditional_write" in " ".join(c["blockers"]) for c in blocked))
        self.assertEqual(blocked[0]["type"], "manual_review")
        self.assertEqual(blocked[0]["proposed_edit"]["edits"], [])

        # Arithmetic / expression assignment on the earlier write blocks pruning.
        f3 = "sql/migrations/20200101000002_characters.sql"
        f4 = "sql/migrations/20200101000003_characters.sql"
        self.env.write(f3, b"UPDATE characters SET level = level + 1 WHERE guid = 1;\n")
        self.env.write(f4, b"UPDATE characters SET level = 99 WHERE guid = 1;\n")
        expr = {"kind": "expression", "value_type": None, "value": None, "raw": "level + 1", "ref": "level"}
        op3 = make_update_op(self.env, f3, assignments=[("level", expr)])
        op4 = make_update_op(self.env, f4, assignments=[("level", value_literal(99))])
        report2 = consolidation.audit_candidates([op3, op4], build_lineage([op3, op4]), [], [], self.env.cfg)
        self.assertFalse([c for c in report2["candidates"] if c["proof_status"] == "proven"])
        self.assertTrue(any(c["type"] == "manual_review" and "assignment_not_static_literal" in " ".join(c["blockers"]) for c in report2["candidates"]))

    def test_intermediate_read_and_dependency_edge_block(self):
        f1 = "sql/migrations/20200101000000_characters.sql"
        f_read = "sql/migrations/20200101000001_characters.sql"
        f2 = "sql/migrations/20200101000002_characters.sql"
        self.env.write(f1, b"UPDATE characters SET level = 5000 WHERE guid = 1;\n")
        self.env.write(f_read, b"SELECT level FROM characters WHERE guid = 1;\n")
        self.env.write(f2, b"UPDATE characters SET level = 4800 WHERE guid = 1;\n")
        self.env.write_eligibility([f1, f_read, f2])
        op1 = make_update_op(self.env, f1, assignments=[("level", value_literal(5000))])
        op_read = make_read_op(self.env, f_read, table="characters", columns=["level"], kind="other")
        op2 = make_update_op(self.env, f2, assignments=[("level", value_literal(4800))])
        lineage = build_lineage([op1, op2])
        report = consolidation.audit_candidates([op1, op_read, op2], lineage, [], [], self.env.cfg)
        self.assertFalse([c for c in report["candidates"] if c["proof_status"] == "proven"])
        blocked = [c for c in report["candidates"] if c["proof_status"] == "blocked"]
        self.assertTrue(blocked)
        self.assertTrue(any("intervening_read_between_writes" in " ".join(c["blockers"]) for c in blocked))
        self.assertEqual(blocked[0]["proposed_edit"]["edits"], [])

        # Dependency read_after_write edge in the result shape also blocks.
        deps = {
            "dependencies": [
                {
                    "id": "dep_test",
                    "type": "read_after_write",
                    "from_operation": op1["id"],
                    "to_operation": op_read["id"],
                    "from_migration": op1["migration_id"],
                    "to_migration": op_read["migration_id"],
                    "database": "characters",
                    "table": "characters",
                    "columns": ["level"],
                    "provenance": "proven",
                }
            ],
            "diagnostics": [],
            "stats": {},
        }
        report_dep = consolidation.audit_candidates([op1, op_read, op2], lineage, deps, [], self.env.cfg)
        self.assertFalse([c for c in report_dep["candidates"] if c["proof_status"] == "proven"])

    def test_dynamic_and_unresolved_operations_block(self):
        f1 = "sql/migrations/20200101000000_characters.sql"
        f2 = "sql/migrations/20200101000001_characters.sql"
        f_dyn = "sql/migrations/20200101000002_characters.sql"
        self.env.write(f1, b"UPDATE characters SET level = 5000 WHERE guid = 1;\n")
        self.env.write(f2, b"UPDATE characters SET level = 4800 WHERE guid = 1;\n")
        self.env.write(f_dyn, b"EXECUTE stmt_dynamic_level;\n")
        self.env.write_eligibility([f1, f2, f_dyn])
        op1 = make_update_op(self.env, f1, assignments=[("level", value_literal(5000))])
        op2 = make_update_op(self.env, f2, assignments=[("level", value_literal(4800))])
        op_dyn = make_read_op(
            self.env,
            f_dyn,
            table="characters",
            columns=[],
            kind="execute",
            parse_status="unresolved",
            flags=["dynamic_sql"],
        )
        report = consolidation.audit_candidates([op1, op_dyn, op2], build_lineage([op1, op2]), [], [], self.env.cfg)
        self.assertFalse([c for c in report["candidates"] if c["proof_status"] == "proven"])
        self.assertTrue(any("dynamic_or_unresolved_operation" in " ".join(c["blockers"]) for c in report["candidates"]))

        # Unresolved earlier update op parse status is blocked explicitly.
        op1_unresolved = make_update_op(
            self.env,
            f1,
            assignments=[("level", value_literal(5000))],
            parse_status="unresolved",
            confidence="unresolved",
        )
        report2 = consolidation.audit_candidates(
            [op1_unresolved, op2], build_lineage([op1_unresolved, op2]), [], [], self.env.cfg
        )
        self.assertFalse([c for c in report2["candidates"] if c["proof_status"] == "proven"])
        self.assertTrue(any(c["proof_status"] in ("blocked", "unresolved") for c in report2["candidates"]))

    def test_exact_duplicate_and_same_value_not_assumed_safe(self):
        f1 = "sql/migrations/20200101000000_characters.sql"
        f2 = "sql/migrations/20200101000001_characters.sql"
        sql = b"UPDATE characters SET level = 5000 WHERE guid = 1;\n"
        self.env.write(f1, sql)
        self.env.write(f2, sql)
        self.env.write_eligibility([f1, f2])
        op1 = make_update_op(self.env, f1, assignments=[("level", value_literal(5000))])
        op2 = make_update_op(self.env, f2, assignments=[("level", value_literal(5000))])
        report = consolidation.audit_candidates([op1, op2], build_lineage([op1, op2]), [], [], self.env.cfg)
        types = Counter(c["type"] for c in report["candidates"])
        self.assertIn("exact_duplicate", types)
        self.assertIn("same_value_rewrite", types)
        for c in report["candidates"]:
            self.assertNotEqual(c["proof_status"], "proven")
            self.assertNotEqual(c["status"], "eligible")
            self.assertEqual(c["proposed_edit"]["edits"], [])
            self.assertTrue(c["blockers"])
        exact = [c for c in report["candidates"] if c["type"] == "exact_duplicate"][0]
        self.assertEqual(exact["proof_status"], "unresolved")
        self.assertTrue(any("exact_duplicate" in b for b in exact["blockers"]))
        same = [c for c in report["candidates"] if c["type"] == "same_value_rewrite"][0]
        self.assertEqual(same["proof_status"], "unresolved")
        self.assertTrue(any("same_value_rewrite_not_auto_safe" in b for b in same["blockers"]))
        self.env.write_candidates(report["candidates"])
        for cid in (exact["id"], same["id"]):
            with self.assertRaises(consolidation.ConsolidationError):
                consolidation.build_plan_from_candidates(cid, "prune", self.env.cfg, reason="not safe")
            with self.assertRaises(consolidation.ConsolidationError):
                consolidation.build_plan_from_candidates(cid, "remove-file", self.env.cfg, reason="not safe")

    def test_manual_review_findings_and_filters(self):
        ops, lineage = setup_golden_chain(self.env)
        findings = [
            {
                "id": model.finding_id("trigger_possible", "characters"),
                "category": "trigger_possible",
                "severity": "high",
                "confidence": "unresolved",
                "title": "Possible trigger",
                "explanation": "Trigger possibility requires review.",
                "involved_operations": [ops[0]["id"]],
                "involved_migrations": [ops[0]["migration_id"]],
                "source_locations": [{"path": FILE1}],
                "suggested_review": "Inspect triggers.",
                "suppressed": False,
                "suppression": None,
                "database": "characters",
                "table": "characters",
                "columns": ["level"],
                "metadata": {},
            }
        ]
        report = consolidation.audit_candidates(ops, lineage, [], findings, self.env.cfg)
        # Finding hazard blocks the chain pair and surfaces a manual_review candidate.
        chain = [c for c in report["candidates"] if c["type"] == "correction_chain"]
        self.assertFalse(chain)
        blocked = [c for c in report["candidates"] if c["proof_status"] == "blocked"]
        self.assertTrue(blocked)
        self.assertTrue(any("finding_hazard:trigger_possible" in " ".join(c["blockers"]) for c in blocked))
        self.assertTrue(any(c["type"] == "manual_review" for c in report["candidates"]))

        # Filters narrow candidates and summary counts.
        report_no_findings = consolidation.audit_candidates(
            ops, lineage, [], [], self.env.cfg, filters={"candidate_type": "partially_superseded_file"}
        )
        self.assertEqual(len(report_no_findings["candidates"]), 1)
        self.assertEqual(report_no_findings["candidates"][0]["type"], "partially_superseded_file")
        self.assertEqual(report_no_findings["summary"]["candidates_total"], 1)
        report_db = consolidation.audit_candidates(
            ops, lineage, [], [], self.env.cfg, filters={"database": "characters", "table": "characters", "key": "guid=1"}
        )
        self.assertTrue(report_db["candidates"])
        report_file = consolidation.audit_candidates(
            ops, lineage, [], [], self.env.cfg, filters={"file": "20200101000001_characters.sql"}
        )
        self.assertTrue(report_file["candidates"])
        self.assertTrue(all(FILE2 in c["files"] for c in report_file["candidates"]))
        report_empty = consolidation.audit_candidates(
            ops, lineage, [], [], self.env.cfg, filters={"database": "world", "table": "no_such_table"}
        )
        self.assertEqual(report_empty["candidates"], [])
        self.assertTrue(any(d.get("code") == "all_candidates_filtered" for d in report_empty["diagnostics"]))


class CombineSplitPlanTests(unittest.TestCase):
    def setUp(self):
        self.env = FixtureEnv()

    def tearDown(self):
        self.env.close()

    def test_combine_plan_materializes_lossless_and_requires_order_proof(self):
        ops, lineage = setup_golden_chain(self.env)
        report = consolidation.audit_candidates(ops, lineage, [], [], self.env.cfg)
        self.env.write_candidates(report["candidates"])
        merge = [c for c in report["candidates"] if c["type"] == "merge_candidate"][0]
        plan = consolidation.build_plan_from_candidates(
            merge["id"], "combine", self.env.cfg, target=FILE3, reason="combine chain files into latest"
        )
        self.assertEqual(plan["strategy"], "combine")
        self.assertEqual(plan["target"], FILE3)
        self.assertEqual(plan["plan_kind"], "consolidation")
        self.assertEqual(plan["expected_differences"], [])
        self.assertTrue(plan["dependency_analysis"]["checked"])
        proof = plan["dependency_analysis"]["ordering_proof"]
        self.assertEqual(proof["method"], "native_order_target_after_sources")
        self.assertTrue(proof["target_after_sources"])
        actions = {f["path"]: f["action"] for f in plan["files"]}
        self.assertEqual(actions, {FILE1: "delete", FILE2: "delete", FILE3: "modify"})
        self.assertEqual(editing.validate_plan_files(plan, self.env.cfg), [])
        materialized = editing.materialize_plan(plan, self.env.read)
        self.assertIsNone(materialized[FILE1])
        self.assertIsNone(materialized[FILE2])
        combined = materialized[FILE3]
        file3_original = self.env.read(FILE3)
        self.assertTrue(combined.endswith(file3_original))
        self.assertIn(b"UPDATE characters SET level = 5000", combined)
        self.assertIn(b"UPDATE characters SET level = 4500", combined)
        self.assertLess(combined.index(b"level = 5000"), combined.index(b"level = 4500"))
        self.assertLess(combined.index(b"level = 4500"), combined.index(b"level = 4800"))
        self.assertIn(b"-- consolidated from " + FILE1.encode(), combined)
        self.assertIn(b"-- consolidated from " + FILE2.encode(), combined)
        self.assertIn(b"-- header comment", combined)
        # Target is the exact suffix; source comments/headers preserved.
        self.assertTrue(combined.endswith(b"UPDATE characters SET level = 4800 WHERE guid = 1;\n"))
        target_entry = [f for f in plan["files"] if f["path"] == FILE3][0]
        self.assertEqual(target_entry["after_sha256"], sha256_bytes(combined))
        self.assertEqual(target_entry["edits"][0]["op"], "combine_target")
        for src in (FILE1, FILE2):
            entry = [f for f in plan["files"] if f["path"] == src][0]
            self.assertEqual(entry["edits"][0]["op"], "remove_file")
            self.assertEqual(entry["edits"][0]["combined_into"], FILE3)

        # Target before sources (without dependency proof artifact) rejected.
        bad_candidate = {
            "id": "cand_combine_bad_order",
            "type": "merge_candidate",
            "proof_status": "proven",
            "files": [FILE1, FILE2, FILE3],
            "proposed_edit": {"strategy": "combine", "sources": [FILE2, FILE3], "edits": []},
        }
        with self.assertRaises(consolidation.ConsolidationError):
            consolidation.build_plan_from_candidates(
                bad_candidate, "combine", self.env.cfg, target=FILE1, reason="wrong order"
            )
        # Non-empty expected differences rejected for pure consolidation.
        with self.assertRaises(consolidation.ConsolidationError):
            consolidation.build_plan_from_candidates(
                merge["id"],
                "combine",
                self.env.cfg,
                target=FILE3,
                reason="semantic combine",
                expected_differences=[{"description": "changed"}],
            )

    def test_split_plan_materializes_suffix_and_proves_unique_order(self):
        source = "sql/migrations/20200101000000_characters.sql"
        source_bytes = (
            b"\xef\xbb\xbf-- split header\r\n"
            b"UPDATE characters SET level = 1 WHERE guid = 1;\r\n"
            b"UPDATE characters SET level = 2 WHERE guid = 2;\r\n"
            b"UPDATE characters SET level = 3 WHERE guid = 3;\r\n"
        )
        self.env.write(source, source_bytes)
        self.env.write_eligibility([source])
        candidate = {
            "id": "cand_split_test",
            "type": "partially_superseded_file",
            "proof_status": "proven",
            "files": [source],
            "proposed_edit": {
                "strategy": "split",
                "source": source,
                "split_statements": [{"statement_ordinal": 2}, {"statement_ordinal": 3}],
                "edits": [],
            },
        }
        new_id = "20200101000001"
        plan = consolidation.build_plan_from_candidates(
            candidate, "split", self.env.cfg, new_id=new_id, reason="split trailing statements"
        )
        new_path = f"sql/migrations/{new_id}_characters.sql"
        self.assertEqual(plan["strategy"], "split")
        self.assertEqual(plan["new_id"], new_id)
        self.assertEqual(plan["expected_differences"], [])
        proof = plan["dependency_analysis"]["ordering_proof"]
        self.assertEqual(proof["method"], "immediate_after_source_in_native_stream_order")
        self.assertTrue(proof["adjacent"])
        actions = {f["path"]: f["action"] for f in plan["files"]}
        self.assertEqual(actions, {source: "modify", new_path: "create"})
        self.assertIn(new_path, plan["eligibility_evidence"]["new_files"])
        self.assertEqual(plan["eligibility_evidence"]["files"][new_path]["status"], "new_file_pending_manifest")
        self.assertIn("register_new_migration_eligibility_manifest", plan["verification_requirements"])
        self.assertEqual(editing.validate_plan_files(plan, self.env.cfg), [])
        materialized = editing.materialize_plan(plan, self.env.read)
        source_after = materialized[source]
        new_bytes = materialized[new_path]
        self.assertTrue(source_after.startswith(b"\xef\xbb\xbf-- split header\r\n"))
        self.assertIn(b"UPDATE characters SET level = 1 WHERE guid = 1;\r\n", source_after)
        self.assertNotIn(b"level = 2", source_after)
        self.assertNotIn(b"level = 3", source_after)
        self.assertTrue(new_bytes.startswith(b"\xef\xbb\xbf"))
        self.assertIn(b"-- split from sql/migrations/20200101000000_characters.sql", new_bytes)
        self.assertIn(b"UPDATE characters SET level = 2 WHERE guid = 2;\r\n", new_bytes)
        self.assertIn(b"UPDATE characters SET level = 3 WHERE guid = 3;\r\n", new_bytes)
        self.assertNotIn(b"level = 1", new_bytes)
        # Exact raw suffix preserved.
        suffix_start = source_bytes.index(b"UPDATE characters SET level = 2")
        self.assertTrue(new_bytes.endswith(source_bytes[suffix_start:]))
        source_entry = [f for f in plan["files"] if f["path"] == source][0]
        self.assertEqual(source_entry["edits"][0]["op"], "split_source")
        self.assertEqual(source_entry["edits"][0]["moved_statement_ordinals"], [2, 3])

        # Duplicate/invalid new ids rejected.
        with self.assertRaises(consolidation.ConsolidationError):
            consolidation.build_plan_from_candidates(candidate, "split", self.env.cfg, new_id="20200101000000", reason="dup id")
        with self.assertRaises(consolidation.ConsolidationError):
            consolidation.build_plan_from_candidates(candidate, "split", self.env.cfg, new_id="../evil", reason="bad id")
        with self.assertRaises(consolidation.ConsolidationError):
            consolidation.build_plan_from_candidates(candidate, "split", self.env.cfg, new_id=None, reason="missing id")
        # Non-adjacent order rejected when another active file sorts between source and new id.
        self.env.write("sql/migrations/20200101000005_characters.sql", b"UPDATE characters SET level = 9 WHERE guid = 9;\n")
        with self.assertRaises(consolidation.ConsolidationError):
            consolidation.build_plan_from_candidates(candidate, "split", self.env.cfg, new_id="20200101000010", reason="not adjacent")
        self.env.write("sql/migrations/20200101000005_characters.sql", b"")
        (self.env.root / "sql/migrations/20200101000005_characters.sql").unlink()
        # Moving non-suffix statements rejected.
        bad_suffix_candidate = copy.deepcopy(candidate)
        bad_suffix_candidate["proposed_edit"]["split_statements"] = [{"statement_ordinal": 2}]
        with self.assertRaises(consolidation.ConsolidationError):
            consolidation.build_plan_from_candidates(bad_suffix_candidate, "split", self.env.cfg, new_id=new_id, reason="non suffix")
        # Moving all statements rejected.
        all_candidate = copy.deepcopy(candidate)
        all_candidate["proposed_edit"]["split_statements"] = [{"statement_ordinal": 1}, {"statement_ordinal": 2}, {"statement_ordinal": 3}]
        with self.assertRaises(consolidation.ConsolidationError):
            consolidation.build_plan_from_candidates(all_candidate, "split", self.env.cfg, new_id=new_id, reason="all")


if __name__ == "__main__":
    unittest.main()
