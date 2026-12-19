"""Unit tests for migration_index.conflicts (override/conflict analyst)."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from migration_index import model
from migration_index.config import Config
from migration_index.conflicts import build_findings, load_suppressions


def value(kind: str, raw: str, value_text: str | None = None) -> dict:
    return {
        "kind": kind,
        "value_type": "number" if kind == "literal" else None,
        "value": value_text if value_text is not None else raw,
        "raw": raw,
        "ref": None,
    }


def make_op(op_id: str, **overrides) -> dict:
    base = {
        "id": op_id,
        "migration_id": "20260101000001_world",
        "path": "sql/migrations/20260101000001_world.sql",
        "database": "world",
        "stream": "world",
        "statement_ordinal": 1,
        "operation_ordinal": 1,
        "role": "effective",
        "effective": True,
        "kind": "update",
        "table": "creature",
        "target_database": "world",
        "alias": None,
        "writes": [{"table": "creature", "columns": ["health"], "action": "update"}],
        "reads": [],
        "assignments": [],
        "insert": None,
        "selector": {
            "type": "exact_single_key",
            "table": "creature",
            "key_columns": ["guid"],
            "key_values": [value("literal", "1", "1")],
            "evidence": "schema",
            "key_kind": "primary",
            "raw": "WHERE guid = 1",
        },
        "condition": None,
        "parse_status": "parsed",
        "confidence": "static_exact",
        "raw_excerpt": "UPDATE creature SET health = 1 WHERE guid = 1",
        "source": {
            "start_line": 1,
            "end_line": 1,
            "start_offset": 0,
            "end_offset": 10,
            "statement_sha256": f"sha-{op_id}",
        },
        "flags": [],
        "diagnostics": [],
        "ddl": None,
    }
    base.update(overrides)
    return base


def exact_selector(guid: int = 1) -> dict:
    return {
        "type": "exact_single_key",
        "table": "creature",
        "key_columns": ["guid"],
        "key_values": [value("literal", str(guid), str(guid))],
        "evidence": "schema",
        "key_kind": "primary",
        "raw": f"WHERE guid = {guid}",
    }


def broad_selector(selector_type: str = "predicate") -> dict:
    return {
        "type": selector_type,
        "table": "creature",
        "key_columns": [],
        "where": None,
        "columns": ["health"],
        "raw": "WHERE health < 10",
        "equality_columns": [],
        "in_values": [],
        "evidence": "where",
    }


class ConflictTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / ".migration-index-fixture").write_text("fixture\n", encoding="utf-8")
        self.cfg = Config(repo_root=self.root, fixture_mode=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write_suppressions(self, data: object) -> None:
        path = self.cfg.suppressions_path
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(data, sort_keys=True, indent=2))

    def find_category(self, findings: list[dict], category: str) -> list[dict]:
        return [item for item in findings if item["category"] == category]

    def test_sequential_override_is_informational_not_fatal(self) -> None:
        op1 = make_op("op_" + "1" * 16)
        op2 = make_op("op_" + "2" * 16, migration_id="20260101000002_world")
        lineage = {
            "entries": [],
            "overrides": [
                {
                    "kind": "sequential_override",
                    "database": "world",
                    "table": "creature",
                    "column": "health",
                    "key_columns": ["guid"],
                    "key_values": [value("literal", "1", "1")],
                    "key_signature": "guid=1",
                    "scope": "proven_record",
                    "earlier_operation": op1["id"],
                    "later_operation": op2["id"],
                    "earlier_value": value("literal", "100", "100"),
                    "later_value": value("literal", "200", "200"),
                }
            ],
            "final_assignments": [],
            "stats": {},
            "diagnostics": [],
        }
        findings = build_findings([op1, op2], lineage, [], self.cfg, today="2026-12-19")
        sequential = self.find_category(findings, "sequential_override")
        self.assertEqual(len(sequential), 1)
        finding = sequential[0]
        self.assertEqual(finding["severity"], "info")
        self.assertFalse(finding["metadata"]["fatal"])
        self.assertTrue(finding["metadata"]["ordinary_sequential_override"])
        self.assertEqual(finding["table"], "creature")
        self.assertEqual(finding["columns"], ["health"])
        self.assertEqual(set(finding["involved_operations"]), {op1["id"], op2["id"]})
        self.assertTrue(finding["source_locations"])
        self.assertFalse(finding["suppressed"])

    def test_uncertain_overlap_is_not_exact(self) -> None:
        op1 = make_op(
            "op_" + "a" * 16,
            selector=broad_selector("predicate"),
        )
        op2 = make_op(
            "op_" + "b" * 16,
            migration_id="20260101000002_world",
            selector=broad_selector("range"),
        )
        findings = build_findings([op1, op2], {"entries": [], "overrides": []}, [], self.cfg,
                                  today="2026-12-19")
        overlaps = self.find_category(findings, "potential_overlap")
        self.assertEqual(len(overlaps), 1)
        overlap = overlaps[0]
        self.assertIn(overlap["severity"], ("low", "medium"))
        self.assertFalse(overlap["metadata"]["proven_overlap"])
        self.assertFalse(overlap["metadata"]["exact_overlap"])
        self.assertEqual(overlap["metadata"]["proof_status"], "uncertain")
        self.assertEqual(overlap["table"], "creature")
        self.assertIn("health", overlap["columns"])
        # Broad selector coverage uncertainty is visible separately.
        broad = self.find_category(findings, "broad_selector_uncertain")
        self.assertEqual(len(broad), 2)

        # Lineage possible_override is uncertainty too, never a contradiction.
        first = make_op("op_" + "c" * 16)
        second = make_op("op_" + "d" * 16, migration_id="20260101000002_world")
        lineage = {
            "entries": [],
            "overrides": [
                {
                    "kind": "possible_override",
                    "database": "world",
                    "table": "creature",
                    "column": "health",
                    "from_operation": first["id"],
                    "to_operation": second["id"],
                }
            ],
        }
        lineage_findings = build_findings([first, second], lineage, [], self.cfg, today="2026-12-19")
        self.assertFalse(self.find_category(lineage_findings, "contradictory_write"))
        possible = self.find_category(lineage_findings, "potential_overlap")
        self.assertEqual(len(possible), 1)
        self.assertFalse(possible[0]["metadata"]["proven_overlap"])

    def test_same_value_rewrite_and_repeated_assignment_are_candidates_only(self) -> None:
        op1 = make_op("op_" + "3" * 16)
        op2 = make_op("op_" + "4" * 16, migration_id="20260101000002_world")
        lineage = {
            "entries": [],
            "overrides": [
                {
                    "kind": "same_value_rewrite",
                    "database": "world",
                    "table": "creature",
                    "columns": ["health"],
                    "key_signature": "guid=1",
                    "scope": "proven_record",
                    "from_operation": op1["id"],
                    "to_operation": op2["id"],
                }
            ],
        }
        findings = build_findings([op1, op2], lineage, [], self.cfg, today="2026-12-19")
        same = self.find_category(findings, "same_value_rewrite")
        self.assertEqual(len(same), 1)
        self.assertEqual(same[0]["severity"], "low")
        self.assertTrue(same[0]["metadata"]["candidate_redundancy_only"])
        self.assertFalse(same[0]["metadata"]["automatic_deletion"])

        repeated_op = make_op(
            "op_" + "5" * 16,
            assignments=[
                {
                    "column": "health",
                    "value": value("literal", "50", "50"),
                    "target_table": "creature",
                    "ordinal": 1,
                },
                {
                    "column": "health",
                    "value": value("literal", "50", "50"),
                    "target_table": "creature",
                    "ordinal": 2,
                },
            ],
        )
        repeated_findings = build_findings(
            [repeated_op], {"entries": [], "overrides": []}, [], self.cfg, today="2026-12-19"
        )
        repeated = self.find_category(repeated_findings, "repeated_assignment")
        self.assertEqual(len(repeated), 1)
        self.assertTrue(repeated[0]["metadata"]["same_value"])
        self.assertTrue(repeated[0]["metadata"]["candidate_redundancy_only"])
        self.assertFalse(repeated[0]["metadata"]["automatic_deletion"])

    def test_duplicate_insert_with_proven_key_across_and_within_operations(self) -> None:
        op1 = make_op("op_" + "6" * 16, kind="insert", selector=exact_selector(1))
        op2 = make_op("op_" + "7" * 16, kind="insert", selector=exact_selector(1),
                      migration_id="20260101000002_world")
        entries = [
            {
                "event_type": "insert",
                "database": "world",
                "table": "creature",
                "operation_id": op1["id"],
                "migration_id": op1["migration_id"],
                "sequence": 1,
                "column": "health",
                "scope": "proven_record",
                "key_columns": ["guid"],
                "key_values": [value("literal", "1", "1")],
                "key_signature": "guid=1",
            },
            {
                "event_type": "insert",
                "database": "world",
                "table": "creature",
                "operation_id": op2["id"],
                "migration_id": op2["migration_id"],
                "sequence": 2,
                "column": "health",
                "scope": "proven_record",
                "key_columns": ["guid"],
                "key_values": [value("literal", "1", "1")],
                "key_signature": "guid=1",
            },
        ]
        findings = build_findings(
            [op1, op2], {"entries": entries, "overrides": []}, [], self.cfg, today="2026-12-19"
        )
        duplicates = self.find_category(findings, "duplicate_insert")
        self.assertEqual(len(duplicates), 1)
        duplicate = duplicates[0]
        self.assertEqual(duplicate["severity"], "high")
        self.assertEqual(duplicate["metadata"]["proof_status"], "proven")
        self.assertEqual(duplicate["metadata"]["key_columns"], ["guid"])
        self.assertEqual(duplicate["involved_operations"], sorted([op1["id"], op2["id"]]))

        # Same-statement duplicate key via refined row_keys.
        row_op = make_op(
            "op_" + "8" * 16,
            kind="insert",
            table="creature",
            writes=[{"table": "creature", "columns": ["guid", "health"], "action": "insert"}],
            selector={
                "type": "finite_key_set",
                "table": "creature",
                "key_columns": ["guid"],
                "value_sets": [
                    [value("literal", "9", "9")],
                    [value("literal", "9", "9")],
                ],
                "truncated": False,
                "original_count": 2,
                "raw": "INSERT ... (9, 100), (9, 200)",
                "evidence": "schema",
            },
            insert={
                "columns": ["guid", "health"],
                "rows": [],
                "row_count": 2,
                "rows_truncated": False,
                "mode": "insert",
                "ignore": False,
                "replace": False,
                "on_duplicate_key_update": False,
                "select_raw": None,
            },
        )
        same_stmt = self.find_category(
            build_findings([row_op], {"entries": [], "overrides": []}, [], self.cfg,
                           today="2026-12-19"),
            "duplicate_insert",
        )
        self.assertEqual(len(same_stmt), 1)
        self.assertTrue(same_stmt[0]["metadata"]["same_operation"])
        self.assertEqual(same_stmt[0]["metadata"]["duplicate_row_ordinals"], [1, 2])

        # An intervening delete makes a later insert delete/reinsert lifecycle,
        # not a duplicate plain insert.
        del_op = make_op("op_" + "9" * 16, kind="delete")
        entries_with_delete = [
            entries[0],
            {
                "event_type": "delete",
                "database": "world",
                "table": "creature",
                "operation_id": del_op["id"],
                "migration_id": del_op["migration_id"],
                "sequence": 2,
                "scope": "proven_record",
                "key_signature": "guid=1",
            },
            entries[1],
        ]
        lifecycle_findings = build_findings(
            [op1, del_op, op2],
            {"entries": entries_with_delete, "overrides": []},
            [],
            self.cfg,
            today="2026-12-19",
        )
        self.assertFalse(self.find_category(lifecycle_findings, "duplicate_insert"))
        self.assertEqual(len(self.find_category(lifecycle_findings, "delete_reinsert")), 1)

    def test_delete_reinsert_override_and_lifecycle_notes(self) -> None:
        op1 = make_op("op_" + "e" * 16, kind="delete")
        op2 = make_op("op_" + "f" * 16, kind="insert")
        lineage = {
            "entries": [],
            "overrides": [
                {
                    "kind": "delete_reinsert",
                    "database": "world",
                    "table": "creature",
                    "column": "health",
                    "key_signature": "guid=1",
                    "scope": "proven_record",
                    "from_operation": op1["id"],
                    "to_operation": op2["id"],
                }
            ],
        }
        findings = build_findings([op1, op2], lineage, [], self.cfg, today="2026-12-19")
        reinserts = self.find_category(findings, "delete_reinsert")
        self.assertEqual(len(reinserts), 1)
        self.assertEqual(reinserts[0]["severity"], "medium")
        notes = set(reinserts[0]["metadata"]["lifecycle_notes"])
        self.assertIn("triggers", notes)
        self.assertIn("auto_increment", notes)
        self.assertIn("replace_delete_insert", notes)

    def test_contradictory_write_requires_explicit_expectation_evidence(self) -> None:
        op1 = make_op("op_" + "10" * 16)
        op2 = make_op("op_" + "11" * 16, migration_id="20260101000002_world")
        base_override = {
            "kind": "contradictory_write",
            "database": "world",
            "table": "creature",
            "column": "health",
            "key_signature": "guid=1",
            "scope": "proven_record",
            "from_operation": op1["id"],
            "to_operation": op2["id"],
            "earlier_value": value("literal", "100", "100"),
            "later_value": value("literal", "200", "200"),
        }
        no_evidence = dict(base_override)
        findings = build_findings(
            [op1, op2], {"entries": [], "overrides": [no_evidence]}, [], self.cfg,
            today="2026-12-19"
        )
        self.assertFalse(self.find_category(findings, "contradictory_write"))
        downgraded = self.find_category(findings, "sequential_override")
        self.assertEqual(len(downgraded), 1)
        self.assertFalse(downgraded[0]["metadata"]["explicit_expectation_evidence"])
        self.assertEqual(downgraded[0]["severity"], "info")

        with_evidence = dict(
            base_override,
            evidence={"violated_invariant": "health must remain 100 until quest unlock"},
        )
        findings2 = build_findings(
            [op1, op2], {"entries": [], "overrides": [with_evidence]}, [], self.cfg,
            today="2026-12-19"
        )
        contradictions = self.find_category(findings2, "contradictory_write")
        self.assertEqual(len(contradictions), 1)
        self.assertEqual(contradictions[0]["severity"], "high")
        self.assertTrue(contradictions[0]["metadata"]["explicit_expectation_evidence"])
        self.assertIn("violated_invariant", contradictions[0]["metadata"]["contradiction_evidence"])

    def test_stable_ids_and_deterministic_order_across_rebuilds(self) -> None:
        op1 = make_op("op_" + "12" * 16)
        op2 = make_op("op_" + "13" * 16, migration_id="20260101000002_world")
        lineage = {
            "entries": [],
            "overrides": [
                {
                    "kind": "sequential_override",
                    "database": "world",
                    "table": "creature",
                    "column": "health",
                    "key_signature": "guid=1",
                    "scope": "proven_record",
                    "from_operation": op1["id"],
                    "to_operation": op2["id"],
                }
            ],
        }
        first = build_findings([op1, op2], lineage, [], self.cfg, today="2026-12-19")
        rebuilt_ops = [dict(op1), dict(op2)]
        rebuilt_lineage = json.loads(json.dumps(lineage))
        second = build_findings(rebuilt_ops, rebuilt_lineage, [], self.cfg, today="2026-12-19")
        self.assertEqual([item["id"] for item in first], [item["id"] for item in second])
        self.assertEqual([item["category"] for item in first], [item["category"] for item in second])
        for finding in first:
            self.assertRegex(finding["id"], r"^find_[0-9a-f]+$")
        # Ordering is severity (high to info), then category, then id.
        ranks = {"info": 0, "low": 1, "medium": 2, "high": 3}
        keys = [(-ranks[f["severity"]], f["category"], f["id"]) for f in first]
        self.assertEqual(keys, sorted(keys))
        # Built through model.finding_id helper.
        self.assertTrue(all(item["id"].startswith("find_") for item in first))
        self.assertTrue(callable(model.finding_id))

    def test_suppression_visible_rationale_match_and_expiry(self) -> None:
        op1 = make_op("op_" + "14" * 16)
        op2 = make_op("op_" + "15" * 16, migration_id="20260101000002_world")
        lineage = {
            "entries": [],
            "overrides": [
                {
                    "kind": "sequential_override",
                    "database": "world",
                    "table": "creature",
                    "column": "health",
                    "key_signature": "guid=1",
                    "scope": "proven_record",
                    "from_operation": op1["id"],
                    "to_operation": op2["id"],
                }
            ],
        }
        initial = build_findings([op1, op2], lineage, [], self.cfg, today="2026-12-19")
        target_id = self.find_category(initial, "sequential_override")[0]["id"]

        self.write_suppressions(
            {
                "schema_version": 1,
                "suppressions": [
                    {
                        "finding_id": target_id,
                        "rationale": "Intentional later health tuning migration.",
                        "owner": "realm-owner",
                        "expires": "2030-01-01",
                    }
                ],
            }
        )
        loaded = load_suppressions(self.cfg, today="2026-12-19")
        self.assertEqual(loaded["diagnostics"], [])
        self.assertEqual(len(loaded["suppressions"]), 1)
        suppressed_findings = build_findings(
            [op1, op2], lineage, [], self.cfg, today="2026-12-19"
        )
        # Suppressed findings stay visible and present.
        self.assertEqual(len(suppressed_findings), len(initial))
        target = [item for item in suppressed_findings if item["id"] == target_id][0]
        self.assertTrue(target["suppressed"])
        self.assertTrue(target["suppression"]["active"])
        self.assertEqual(target["suppression"]["suppression_index"], 0)
        self.assertEqual(target["suppression"]["owner"], "realm-owner")
        self.assertEqual(
            target["suppression"]["rationale"], "Intentional later health tuning migration."
        )
        self.assertEqual(target["suppression"]["expires"], "2030-01-01")

        # Match-dict suppression also works.
        self.write_suppressions(
            {
                "schema_version": 1,
                "suppressions": [
                    {
                        "match": {
                            "category": "sequential_override",
                            "table": "creature",
                            "database": "world",
                            "column": "health",
                            "involved_operation": op2["id"],
                        },
                        "rationale": "Matcher-based intentional override.",
                        "owner": "owner",
                    }
                ],
            }
        )
        matched = [item for item in build_findings(
            [op1, op2], lineage, [], self.cfg, today="2026-12-19"
        ) if item["id"] == target_id][0]
        self.assertTrue(matched["suppressed"])
        self.assertIsNone(matched["suppression"]["expires"])

        # Expired suppressions do not suppress and are marked expired with a
        # diagnostic from load_suppressions.
        self.write_suppressions(
            {
                "schema_version": 1,
                "suppressions": [
                    {
                        "finding_id": target_id,
                        "rationale": "Old suppression that expired.",
                        "owner": "owner",
                        "expires": "2024-01-01",
                    }
                ],
            }
        )
        loaded_expired = load_suppressions(self.cfg, today="2026-12-19")
        self.assertTrue(
            any(diag["code"] == "expired_suppression" for diag in loaded_expired["diagnostics"])
        )
        expired_findings = build_findings(
            [op1, op2], lineage, [], self.cfg, today="2026-12-19"
        )
        expired_target = [item for item in expired_findings if item["id"] == target_id][0]
        self.assertFalse(expired_target["suppressed"])
        self.assertFalse(expired_target["suppression"]["active"])
        self.assertTrue(expired_target["suppression"]["expired"])
        self.assertEqual(expired_target["metadata"]["suppression_status"], "expired")

        # Same suppression is active before the expiry date.
        loaded_active = load_suppressions(self.cfg, today="2023-12-31")
        self.assertFalse(
            any(diag["code"] == "expired_suppression" for diag in loaded_active["diagnostics"])
        )

    def test_malformed_suppressions_are_ignored_with_diagnostics_not_errors(self) -> None:
        op1 = make_op("op_" + "16" * 16)
        op2 = make_op("op_" + "17" * 16, migration_id="20260101000002_world")
        lineage = {
            "entries": [],
            "overrides": [
                {
                    "kind": "sequential_override",
                    "database": "world",
                    "table": "creature",
                    "column": "health",
                    "key_signature": "guid=1",
                    "scope": "proven_record",
                    "from_operation": op1["id"],
                    "to_operation": op2["id"],
                }
            ],
        }
        target_id = self.find_category(
            build_findings([op1, op2], lineage, [], self.cfg, today="2026-12-19"),
            "sequential_override",
        )[0]["id"]
        self.write_suppressions(
            {
                "schema_version": 1,
                "suppressions": [
                    {"finding_id": target_id, "rationale": "missing owner"},
                    {"finding_id": target_id, "rationale": "bad expiry", "owner": "o", "expires": "01/02/2030"},
                    {"finding_id": target_id, "rationale": "bad match", "owner": "o", "match": {"unknown_key": "x"}},
                    {"rationale": "no selector", "owner": "o"},
                    {"rationale": "valid one", "owner": "o", "finding_id": target_id,
                     "expires": "2030-01-01"},
                ],
            }
        )
        loaded = load_suppressions(self.cfg, today="2026-12-19")
        malformed = [d for d in loaded["diagnostics"] if d["code"] == "malformed_suppression"]
        self.assertEqual(len(malformed), 4)
        self.assertEqual([s["suppression_index"] for s in loaded["suppressions"]], [4])
        findings = build_findings([op1, op2], lineage, [], self.cfg, today="2026-12-19")
        target = [item for item in findings if item["id"] == target_id][0]
        self.assertTrue(target["suppressed"])
        self.assertEqual(target["suppression"]["suppression_index"], 4)
        self.assertEqual(target["suppression"]["rationale"], "valid one")

        # Invalid JSON and bad schema are diagnostics, never raised exceptions.
        with self.cfg.suppressions_path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write("{not json")
        loaded_bad_json = load_suppressions(self.cfg)
        self.assertTrue(
            any(diag["code"] == "invalid_suppressions_file" for diag in loaded_bad_json["diagnostics"])
        )
        self.assertEqual(loaded_bad_json["suppressions"], [])
        findings_bad_json = build_findings([op1, op2], lineage, [], self.cfg, today="2026-12-19")
        self.assertTrue(any(item["id"] == target_id for item in findings_bad_json))

        self.write_suppressions({"schema_version": 2, "suppressions": []})
        loaded_schema = load_suppressions(self.cfg)
        self.assertTrue(
            any(diag["code"] == "invalid_suppressions_schema" for diag in loaded_schema["diagnostics"])
        )

    def test_unresolved_dynamic_truncated_and_dependency_coverage_findings(self) -> None:
        unresolved_op = make_op(
            "op_" + "18" * 16,
            kind="other",
            parse_status="unresolved",
            confidence="unresolved",
            selector={"type": "unknown", "table": "creature", "reason": "unsupported"},
            raw_excerpt="SOME UNSUPPORTED SQL",
        )
        dynamic_op = make_op(
            "op_" + "19" * 16,
            kind="execute",
            parse_status="unresolved",
            confidence="unresolved",
            flags=["dynamic_sql"],
            selector={"type": "unknown", "table": "creature", "reason": "dynamic"},
        )
        truncated_op = make_op(
            "op_" + "20" * 16,
            kind="insert",
            parse_status="partial",
            selector={"type": "unknown", "table": "creature", "reason": "truncated"},
            insert={
                "columns": ["guid", "health"],
                "rows": [],
                "row_count": 1000,
                "rows_truncated": True,
                "mode": "insert",
                "ignore": False,
                "replace": False,
                "on_duplicate_key_update": False,
                "select_raw": None,
            },
        )
        ddl_op = make_op(
            "op_" + "21" * 16,
            kind="create_table",
            table="creature",
            writes=[],
            selector={"type": "unknown", "table": "creature", "reason": "ddl"},
        )
        findings = build_findings(
            [unresolved_op, dynamic_op, truncated_op, ddl_op],
            {"entries": [], "overrides": []},
            [
                {
                    "id": "dep_" + "1" * 16,
                    "type": "trigger_possible",
                    "from_operation": unresolved_op["id"],
                    "to_operation": truncated_op["id"],
                    "database": "world",
                    "table": "creature",
                    "columns": ["health"],
                    "provenance": "possible",
                    "confidence": "static_conditional",
                    "reason": "upstream table has possible trigger",
                },
                {
                    "id": "dep_" + "2" * 16,
                    "type": "schema_dependency",
                    "from_operation": ddl_op["id"],
                    "to_operation": truncated_op["id"],
                    "database": "world",
                    "table": "creature",
                    "columns": [],
                    "provenance": "unresolved",
                    "confidence": "unresolved",
                    "reason": "DML before CREATE TABLE in dependency metadata",
                },
            ],
            self.cfg,
            today="2026-12-19",
        )
        unresolved = self.find_category(findings, "unresolved_operation")
        self.assertEqual(len(unresolved), 1)
        self.assertEqual(unresolved[0]["severity"], "low")
        self.assertTrue(unresolved[0]["metadata"]["coverage_limitation"])
        self.assertEqual(self.find_category(findings, "dynamic_sql_unresolved")[0]["severity"], "low")
        coverage = self.find_category(findings, "coverage_gap")
        self.assertTrue(coverage)
        self.assertTrue(any("partial_parse" in item["metadata"]["coverage_reasons"] for item in coverage))
        self.assertTrue(any("insert_rows_truncated" in item["metadata"]["coverage_reasons"] for item in coverage))
        trigger = self.find_category(findings, "trigger_possible")
        self.assertEqual(len(trigger), 1)
        self.assertEqual(trigger[0]["severity"], "info")
        hazard = self.find_category(findings, "schema_order_hazard")
        self.assertEqual(len(hazard), 1)
        self.assertEqual(hazard[0]["severity"], "medium")

    def test_delete_update_conflict_both_directions(self) -> None:
        insert_op = make_op("op_" + "22" * 16, kind="insert")
        delete_op = make_op("op_" + "23" * 16, kind="delete")
        update_op = make_op("op_" + "24" * 16, kind="update")
        key_fields = {
            "database": "world",
            "table": "creature",
            "scope": "proven_record",
            "key_columns": ["guid"],
            "key_values": [value("literal", "5", "5")],
            "key_signature": "guid=5",
        }
        entries = [
            dict(key_fields, event_type="insert", operation_id=insert_op["id"], sequence=1,
                 migration_id=insert_op["migration_id"]),
            dict(key_fields, event_type="delete", operation_id=delete_op["id"], sequence=2,
                 migration_id=delete_op["migration_id"]),
            dict(key_fields, event_type="update", operation_id=update_op["id"], sequence=3,
                 migration_id=update_op["migration_id"]),
        ]
        findings = build_findings(
            [insert_op, delete_op, update_op],
            {"entries": entries, "overrides": []},
            [],
            self.cfg,
            today="2026-12-19",
        )
        conflicts = self.find_category(findings, "delete_update_conflict")
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["metadata"]["hazard"], "update_after_delete")
        self.assertEqual(conflicts[0]["severity"], "medium")
        self.assertEqual(set(conflicts[0]["involved_operations"]), {delete_op["id"], update_op["id"]})

        # Update then delete.
        update_op2 = make_op("op_" + "25" * 16, kind="update")
        delete_op2 = make_op("op_" + "26" * 16, kind="delete")
        entries2 = [
            dict(key_fields, event_type="insert", operation_id=insert_op["id"], sequence=1,
                 migration_id=insert_op["migration_id"]),
            dict(key_fields, event_type="update", operation_id=update_op2["id"], sequence=2,
                 migration_id=update_op2["migration_id"]),
            dict(key_fields, event_type="delete", operation_id=delete_op2["id"], sequence=3,
                 migration_id=delete_op2["migration_id"]),
        ]
        findings2 = build_findings(
            [insert_op, update_op2, delete_op2],
            {"entries": entries2, "overrides": []},
            [],
            self.cfg,
            today="2026-12-19",
        )
        conflicts2 = self.find_category(findings2, "delete_update_conflict")
        self.assertEqual(len(conflicts2), 1)
        self.assertEqual(conflicts2[0]["metadata"]["hazard"], "delete_after_update")
        self.assertEqual(conflicts2[0]["severity"], "low")


if __name__ == "__main__":
    unittest.main()
