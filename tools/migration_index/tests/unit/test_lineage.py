"""Unit tests for migration_index.lineage (owner A07).

Synthetic operations follow the frozen contracts in INTERFACES.md; tests do
not depend on the parser or on real migration SQL.
"""

from __future__ import annotations

import unittest

from migration_index.lineage import build_lineage, canonical_key_signature, canonical_value_token


def lit(value, value_type="number"):
    return {
        "kind": "literal",
        "value_type": value_type,
        "value": str(value),
        "raw": str(value),
        "ref": None,
    }


def null_value():
    return {"kind": "null", "value_type": None, "value": None, "raw": "NULL", "ref": None}


def expr(raw, ref=None):
    return {
        "kind": "expression",
        "value_type": None,
        "value": None,
        "raw": raw,
        "ref": ref,
    }


def exact_selector(
    key_columns,
    key_values,
    *,
    table="characters",
    evidence="schema",
    selector_type=None,
    key_kind="primary",
    raw="WHERE guid = 1",
):
    if selector_type is None:
        selector_type = "exact_single_key" if len(key_columns) == 1 else "exact_composite_key"
    selector = {
        "type": selector_type,
        "table": table,
        "key_columns": list(key_columns),
        "key_values": list(key_values),
        "key_kind": key_kind,
        "raw": raw,
    }
    if evidence is not None:
        selector["evidence"] = evidence
    return selector


def op_base(
    op_id,
    *,
    kind="update",
    database="characters",
    table="characters",
    migration_id="20240101000001_characters",
    stream="characters",
    target_database=None,
    selector=None,
    assignments=None,
    insert=None,
    writes=None,
    reads=None,
    condition=None,
    confidence="static_exact",
    parse_status="parsed",
    role="effective",
    effective=True,
    flags=None,
    statement_ordinal=1,
    operation_ordinal=1,
    raw_excerpt="",
    source=None,
    metadata=None,
):
    op = {
        "id": op_id,
        "migration_id": migration_id,
        "path": f"sql/migrations/{migration_id}.sql",
        "database": database,
        "stream": stream,
        "statement_ordinal": statement_ordinal,
        "operation_ordinal": operation_ordinal,
        "role": role,
        "effective": effective,
        "kind": kind,
        "table": table,
        "target_database": target_database,
        "alias": None,
        "writes": list(writes or []),
        "reads": list(reads or []),
        "assignments": list(assignments or []),
        "insert": insert,
        "selector": selector,
        "condition": condition,
        "parse_status": parse_status,
        "confidence": confidence,
        "raw_excerpt": raw_excerpt,
        "source": source
        or {
            "start_line": 1,
            "end_line": 1,
            "start_offset": 0,
            "end_offset": 10,
            "statement_sha256": "0" * 64,
        },
        "flags": list(flags or []),
        "diagnostics": [],
        "ddl": None,
    }
    if metadata is not None:
        op["metadata"] = metadata
    return op


def update_op(
    op_id,
    column,
    value,
    *,
    selector=None,
    table="characters",
    database="characters",
    migration_id="20240101000001_characters",
    stream="characters",
    target_database=None,
    condition=None,
    confidence="static_exact",
    parse_status="parsed",
    kind="update",
    assignments=None,
    writes=None,
    reads=None,
    flags=None,
    metadata=None,
    operation_ordinal=1,
    statement_ordinal=1,
):
    if selector is None:
        selector = exact_selector(["guid"], [lit(1)], table=table)
    if assignments is None:
        assignments = [
            {
                "column": column,
                "value": value,
                "target_table": table,
                "ordinal": 1,
            }
        ]
    if writes is None:
        writes = [{"table": table, "columns": [column], "action": "update"}]
    return op_base(
        op_id,
        kind=kind,
        database=database,
        table=table,
        migration_id=migration_id,
        stream=stream,
        target_database=target_database,
        selector=selector,
        assignments=assignments,
        writes=writes,
        reads=reads,
        condition=condition,
        confidence=confidence,
        parse_status=parse_status,
        flags=flags,
        metadata=metadata,
        operation_ordinal=operation_ordinal,
        statement_ordinal=statement_ordinal,
    )


def insert_op(
    op_id,
    *,
    columns,
    rows,
    row_keys=None,
    key_columns=None,
    selector=None,
    table="characters",
    database="characters",
    migration_id="20240101000001_characters",
    stream="characters",
    kind="insert",
    replace=False,
    rows_truncated=False,
    row_count=None,
    select_raw=None,
    ignore=False,
    confidence="static_exact",
    condition=None,
    flags=None,
):
    insert = {
        "columns": list(columns),
        "rows": rows,
        "row_count": len(rows) if row_count is None else row_count,
        "rows_truncated": rows_truncated,
        "mode": "replace" if replace or kind == "replace" else ("insert_select" if kind == "insert_select" else "insert"),
        "ignore": ignore,
        "replace": bool(replace or kind == "replace"),
        "on_duplicate_key_update": None,
        "select_raw": select_raw,
    }
    if row_keys is not None:
        insert["row_keys"] = row_keys
    if key_columns is not None:
        insert["key_columns"] = key_columns
    return op_base(
        op_id,
        kind=kind,
        database=database,
        table=table,
        migration_id=migration_id,
        stream=stream,
        selector=selector,
        insert=insert,
        writes=[{"table": table, "columns": list(columns), "action": "replace" if replace or kind == "replace" else "insert"}],
        confidence=confidence,
        condition=condition,
        flags=flags,
    )


def delete_op(
    op_id,
    selector,
    *,
    table="characters",
    database="characters",
    migration_id="20240101000001_characters",
    stream="characters",
    confidence="static_exact",
    parse_status="parsed",
    writes=None,
):
    return op_base(
        op_id,
        kind="delete",
        database=database,
        table=table,
        migration_id=migration_id,
        stream=stream,
        selector=selector,
        writes=writes or [{"table": table, "columns": [], "action": "delete"}],
        confidence=confidence,
        parse_status=parse_status,
    )


class GoldenLineageTests(unittest.TestCase):
    def test_golden_three_successive_assignments(self):
        ops = [
            update_op(
                "op1",
                "gold",
                lit("5000"),
                migration_id="20240101000001_characters",
                condition={"type": "ledger_guard", "guard_form": "count_if_v0", "ledger_id": "1"},
            ),
            update_op("op2", "gold", lit("4500"), migration_id="20240101000002_characters"),
            update_op("op3", "gold", lit("4800"), migration_id="20240101000003_characters"),
        ]
        result = build_lineage(ops)
        self.assertEqual(set(result), {"entries", "overrides", "final_assignments", "stats", "diagnostics"})
        entries = result["entries"]
        self.assertEqual(len(entries), 3)
        self.assertEqual([e["value"]["value"] for e in entries], ["5000", "4500", "4800"])
        self.assertEqual([e["event"] for e in entries], ["update", "update", "update"])
        self.assertEqual([e["column"] for e in entries], ["gold", "gold", "gold"])
        self.assertTrue(all(e["scope"] == "proven_record" for e in entries))
        self.assertTrue(all(e["action"] == "set" for e in entries))
        self.assertEqual(len({e["key_signature"] for e in entries}), 1)
        self.assertEqual(entries[0]["key_values"][0]["value"], "1")

        overrides = result["overrides"]
        self.assertEqual(len(overrides), 2)
        self.assertEqual([o["kind"] for o in overrides], ["sequential_override", "sequential_override"])
        self.assertEqual([o["earlier_value"]["value"] for o in overrides], ["5000", "4500"])
        self.assertEqual([o["later_value"]["value"] for o in overrides], ["4500", "4800"])
        self.assertTrue(all(o["earlier_operation_id"] == f"op{i}" for i, o in enumerate(overrides, 1)))
        self.assertTrue(all(o["later_operation_id"] == f"op{i}" for i, o in enumerate(overrides, 2)))
        self.assertTrue(all(not o["intervening_read"] for o in overrides))
        self.assertTrue(all(o["values_evidence"]["comparison"] == "different_literal" for o in overrides))
        self.assertEqual(result["stats"]["overrides_by_kind"], {"sequential_override": 2})

        finals = result["final_assignments"]
        self.assertEqual(len(finals), 1)
        final = finals[0]
        self.assertEqual(final["status"], "proven_static")
        self.assertTrue(final["effective_value_known"])
        self.assertEqual(final["effective_value"], "4800")
        self.assertEqual(final["value"]["value"], "4800")
        self.assertEqual(final["evidence"], "static_conditional")
        self.assertEqual(final["latest_operation_id"], "op3")
        self.assertEqual(final["prior_write_count"], 2)
        self.assertEqual([w["value"]["value"] for w in final["prior_writes"]], ["5000", "4500"])
        self.assertEqual(final["initial_state"], "unknown")
        self.assertFalse(final["initial_value_known"])
        self.assertIsNone(final["reason"])
        self.assertNotIn("runtime_observed", {e["evidence"] for e in entries} | {final["evidence"]})

    def test_ids_are_stable_across_rebuilds(self):
        ops = [
            update_op("op1", "gold", lit("5000")),
            update_op("op2", "gold", lit("4500"), migration_id="20240101000002_characters"),
        ]
        first = build_lineage(ops)
        second = build_lineage(ops)
        self.assertEqual([e["id"] for e in first["entries"]], [e["id"] for e in second["entries"]])
        self.assertEqual([o["id"] for o in first["overrides"]], [o["id"] for o in second["overrides"]])
        self.assertEqual(
            [f["id"] for f in first["final_assignments"]],
            [f["id"] for f in second["final_assignments"]],
        )

    def test_same_value_repeat_uses_same_value_rewrite(self):
        ops = [
            update_op("op1", "gold", lit("4800")),
            update_op("op2", "gold", lit("4800.0"), migration_id="20240101000002_characters"),
        ]
        result = build_lineage(ops)
        self.assertEqual(len(result["entries"]), 2)
        self.assertEqual(len(result["overrides"]), 1)
        override = result["overrides"][0]
        self.assertEqual(override["kind"], "same_value_rewrite")
        self.assertTrue(override["values_evidence"]["normalized_equal"])
        self.assertEqual(override["values_evidence"]["comparison"], "equal_literal")
        final = result["final_assignments"][0]
        self.assertEqual(final["effective_value"], "4800.0")
        self.assertEqual(final["status"], "proven_static")

    def test_arithmetic_update_is_expression_and_not_static_final(self):
        ops = [
            update_op("op1", "gold", lit("5000")),
            update_op(
                "op2",
                "gold",
                expr("gold + 100", ref="gold"),
                migration_id="20240101000002_characters",
                reads=[{"table": "characters", "columns": ["gold"], "source": "expression"}],
            ),
        ]
        result = build_lineage(ops)
        entries = result["entries"]
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[1]["action"], "arithmetic")
        self.assertEqual(entries[1]["value"]["kind"], "expression")
        self.assertEqual(entries[1]["evidence"], "static_symbolic")
        self.assertIn("symbolic_value", entries[1]["flags"])
        overrides = result["overrides"]
        self.assertEqual(len(overrides), 1)
        self.assertEqual(overrides[0]["kind"], "possible_override")
        self.assertEqual(overrides[0]["values_evidence"]["comparison"], "not_provably_comparable")
        final = result["final_assignments"][0]
        self.assertEqual(final["status"], "unknown")
        self.assertFalse(final["effective_value_known"])
        self.assertIsNone(final["effective_value"])
        self.assertEqual(final["evidence"], "static_symbolic")
        self.assertEqual(final["reason"], "latest_write_symbolic_expression")
        self.assertEqual(final["latest_known_static"]["effective_value"], "5000")

    def test_delete_reinsert_lifecycle_preserves_prior_entries(self):
        insert = insert_op(
            "op1",
            columns=["guid", "gold"],
            rows=[[lit("1"), lit("100")]],
            row_keys=[{"key_columns": ["guid"], "key_values": [lit("1")]}],
        )
        update = update_op("op2", "gold", lit("200"), migration_id="20240101000002_characters")
        delete = delete_op(
            "op3",
            exact_selector(["guid"], [lit("1")]),
            migration_id="20240101000003_characters",
        )
        reinsert = insert_op(
            "op4",
            columns=["guid", "gold"],
            rows=[[lit("1"), lit("300")]],
            row_keys=[{"key_columns": ["guid"], "key_values": [lit("1")]}],
            migration_id="20240101000004_characters",
        )
        result = build_lineage([insert, update, delete, reinsert])
        events = [e["event"] for e in result["entries"] if e["column"] == "gold" or e["event"] == "delete"]
        self.assertEqual(events, ["insert", "update", "delete", "insert"])
        gold_entries = [e for e in result["entries"] if e["column"] == "gold"]
        self.assertEqual([e["value"]["value"] for e in gold_entries], ["100", "200", "300"])
        delete_entry = [e for e in result["entries"] if e["event"] == "delete"][0]
        self.assertEqual(delete_entry["action"], "delete")
        self.assertIsNone(delete_entry["column"])
        self.assertEqual(delete_entry["scope"], "proven_record")
        overrides = [o for o in result["overrides"] if o["column"] == "gold"]
        self.assertEqual([o["kind"] for o in overrides], ["sequential_override", "delete_reinsert"])
        self.assertEqual(overrides[1]["earlier_value"]["value"], "200")
        self.assertEqual(overrides[1]["later_value"]["value"], "300")
        self.assertEqual(overrides[1]["delete_operation_id"], "op3")
        final = [f for f in result["final_assignments"] if f["column"] == "gold"][0]
        self.assertEqual(final["status"], "proven_static")
        self.assertEqual(final["effective_value"], "300")
        self.assertFalse(final["row_deleted"])
        self.assertEqual(final["write_count"], 3)

    def test_delete_without_reinsert_marks_final_unknown_deleted(self):
        ops = [
            update_op("op1", "gold", lit("100")),
            delete_op("op2", exact_selector(["guid"], [lit(1)]), migration_id="20240101000002_characters"),
        ]
        result = build_lineage(ops)
        final = result["final_assignments"][0]
        self.assertTrue(final["row_deleted"])
        self.assertEqual(final["status"], "unknown")
        self.assertIsNone(final["effective_value"])
        self.assertEqual(final["reason"], "record_deleted")
        self.assertEqual(final["delete_entry_id"], [e["id"] for e in result["entries"] if e["event"] == "delete"][0])

    def test_replace_lifecycle_flags_and_delete_reinsert(self):
        ops = [
            insert_op(
                "op1",
                columns=["guid", "gold"],
                rows=[[lit("1"), lit("100")]],
                row_keys=[{"key_columns": ["guid"], "key_values": [lit("1")]}],
            ),
            insert_op(
                "op2",
                kind="replace",
                columns=["guid", "gold"],
                rows=[[lit("1"), lit("400")]],
                row_keys=[{"key_columns": ["guid"], "key_values": [lit("1")]}],
                migration_id="20240101000002_characters",
            ),
        ]
        result = build_lineage(ops)
        replace_entries = [e for e in result["entries"] if e["event"] == "replace"]
        self.assertEqual(len(replace_entries), 2)
        for entry in replace_entries:
            self.assertIn("may_delete", entry["flags"])
            self.assertIn("may_reinsert", entry["flags"])
        gold_chain = [e for e in result["entries"] if e["column"] == "gold"]
        self.assertEqual([e["value"]["value"] for e in gold_chain], ["100", "400"])
        self.assertEqual([o["kind"] for o in result["overrides"] if o["column"] == "gold"], ["delete_reinsert"])
        final = [f for f in result["final_assignments"] if f["column"] == "gold"][0]
        self.assertEqual(final["status"], "proven_static")
        self.assertEqual(final["effective_value"], "400")

    def test_contradictory_write_requires_explicit_evidence(self):
        # Different literal values alone are never contradictory.
        plain = build_lineage(
            [
                update_op("op1", "gold", lit("5000")),
                update_op("op2", "gold", lit("1"), migration_id="20240101000002_characters"),
            ]
        )
        self.assertEqual(plain["overrides"][0]["kind"], "sequential_override")
        # Explicit metadata violation produces contradictory_write.
        flagged = build_lineage(
            [
                update_op("op1", "gold", lit("5000")),
                update_op(
                    "op2",
                    "gold",
                    lit("1"),
                    migration_id="20240101000002_characters",
                    metadata={"violated_invariant": "gold must not be negative", "expected_value": lit("5000")},
                ),
            ]
        )
        self.assertEqual(flagged["overrides"][0]["kind"], "contradictory_write")
        self.assertIn("contradiction_evidence", flagged["overrides"][0])
        self.assertEqual(flagged["overrides"][0]["contradiction_evidence"]["field"], "violated_invariant")


class ConditionalAndFinalTests(unittest.TestCase):
    def test_conditional_later_write_is_possible_override_not_proven_final(self):
        ops = [
            update_op("op1", "gold", lit("5000")),
            update_op(
                "op2",
                "gold",
                lit("4800"),
                migration_id="20240101000002_characters",
                confidence="static_conditional",
            ),
        ]
        result = build_lineage(ops)
        entries = result["entries"]
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[1]["evidence"], "static_conditional")
        self.assertIn("conditional_write", entries[1]["flags"])
        overrides = result["overrides"]
        self.assertEqual(len(overrides), 1)
        self.assertEqual(overrides[0]["kind"], "possible_override")
        self.assertNotEqual(overrides[0]["kind"], "sequential_override")
        final = result["final_assignments"][0]
        self.assertEqual(final["status"], "unknown")
        self.assertFalse(final["effective_value_known"])
        self.assertIsNone(final["effective_value"])
        self.assertEqual(final["reason"], "latest_write_conditional")
        self.assertEqual(final["latest_known_static"]["effective_value"], "5000")
        self.assertEqual(final["value"]["value"], "4800")
        self.assertEqual(final["latest_operation_id"], "op2")

    def test_conditional_condition_object_also_blocks_proof(self):
        ops = [
            update_op("op1", "gold", lit("5000")),
            update_op(
                "op2",
                "gold",
                lit("4800"),
                migration_id="20240101000002_characters",
                condition={"type": "conditional", "raw": "IF(active = 1, 4800, 5000)"},
            ),
        ]
        result = build_lineage(ops)
        self.assertEqual(result["overrides"][0]["kind"], "possible_override")
        self.assertEqual(result["final_assignments"][0]["status"], "unknown")
        self.assertEqual(result["final_assignments"][0]["reason"], "latest_write_conditional")

    def test_unknown_initial_state_is_explicit_but_assignment_is_static(self):
        result = build_lineage([update_op("op1", "gold", lit("4200"))])
        self.assertEqual(len(result["entries"]), 1)
        self.assertEqual(result["overrides"], [])
        final = result["final_assignments"][0]
        self.assertEqual(final["status"], "proven_static")
        self.assertEqual(final["effective_value"], "4200")
        self.assertEqual(final["initial_state"], "unknown")
        self.assertFalse(final["initial_value_known"])
        self.assertIsNone(final["initial_value"])
        self.assertFalse(final["baseline_rows_indexed"])
        self.assertEqual(final["prior_write_count"], 0)
        self.assertEqual(final["prior_writes"], [])
        self.assertEqual(final["evidence"], "static_conditional")

    def test_default_assignment_is_captured_with_unknown_effective_value(self):
        default_value = {
            "kind": "default",
            "value_type": None,
            "value": None,
            "raw": "DEFAULT",
            "ref": None,
        }
        result = build_lineage([update_op("op1", "gold", default_value)])
        entry = result["entries"][0]
        self.assertEqual(entry["action"], "default")
        self.assertEqual(entry["value"]["kind"], "default")
        final = result["final_assignments"][0]
        self.assertEqual(final["status"], "unknown")
        self.assertEqual(final["reason"], "latest_assignment_uses_column_default")
        self.assertIsNone(final["effective_value"])


class CompositeAndKeyTests(unittest.TestCase):
    def test_composite_keys_ordered_and_cross_database_not_conflated(self):
        selector_ab = exact_selector(["account", "guid"], [lit("acc1", "string"), lit("7")])
        selector_ba = exact_selector(["guid", "account"], [lit("7"), lit("acc1", "string")])
        ops = [
            update_op("op1", "gold", lit("100"), selector=selector_ab),
            update_op("op2", "gold", lit("200"), selector=selector_ab, migration_id="20240101000002_characters"),
            update_op("op3", "gold", lit("300"), selector=selector_ba, migration_id="20240101000003_characters"),
            update_op(
                "op4",
                "gold",
                lit("400"),
                selector=selector_ab,
                database="world",
                stream="world",
                target_database="world",
                migration_id="20240101000001_world",
            ),
        ]
        result = build_lineage(ops)
        self.assertEqual(len(result["entries"]), 4)
        sig_ab = result["entries"][0]["key_signature"]
        sig_ba = result["entries"][2]["key_signature"]
        self.assertNotEqual(sig_ab, sig_ba)
        self.assertEqual(result["entries"][0]["key_columns"], ["account", "guid"])
        self.assertEqual(result["entries"][2]["key_columns"], ["guid", "account"])
        # Only op1->op2 is same db/table/key/column chain.
        self.assertEqual(len(result["overrides"]), 1)
        self.assertEqual(result["overrides"][0]["kind"], "sequential_override")
        self.assertEqual(result["overrides"][0]["earlier_operation_id"], "op1")
        self.assertEqual(result["overrides"][0]["later_operation_id"], "op2")
        finals = result["final_assignments"]
        self.assertEqual(len(finals), 3)
        by_db = {(f["database"], f["key_signature"]): f for f in finals}
        self.assertEqual(by_db[("characters", sig_ab)]["effective_value"], "200")
        self.assertEqual(by_db[("characters", sig_ba)]["effective_value"], "300")
        self.assertIn(("world", sig_ab), by_db)
        self.assertEqual(by_db[("world", sig_ab)]["effective_value"], "400")

    def test_canonical_key_signature_normalizes_numbers_and_null_distinctly(self):
        sig_a = canonical_key_signature(["guid"], [lit("4800")])
        sig_b = canonical_key_signature(["guid"], [lit("4800.0")])
        sig_c = canonical_key_signature(["guid"], [lit("4800", "string")])
        sig_null = canonical_key_signature(["guid"], [null_value()])
        self.assertEqual(sig_a, sig_b)
        self.assertNotEqual(sig_a, sig_c)
        self.assertNotEqual(sig_a, sig_null)
        self.assertEqual(canonical_value_token(lit("1e3")), "num:1000")
        self.assertEqual(canonical_value_token(lit("-0.0")), "num:0")
        self.assertEqual(canonical_value_token(null_value()), "null")

    def test_finite_key_set_expands_bounded_keys_and_marks_truncation(self):
        selector = {
            "type": "finite_key_set",
            "table": "characters",
            "key_columns": ["guid"],
            "value_sets": [[lit("1")], [lit("2")]],
            "truncated": False,
            "original_count": 2,
            "raw": "WHERE guid IN (1,2)",
            "evidence": "schema",
        }
        ops = [update_op("op1", "gold", lit("50"), selector=selector, assignments=[
            {"column": "gold", "value": lit("50"), "target_table": "characters", "ordinal": 1}
        ])]
        result = build_lineage(ops)
        proven = [e for e in result["entries"] if e["scope"] == "proven_record"]
        self.assertEqual(len(proven), 2)
        self.assertEqual(len({e["key_signature"] for e in proven}), 2)
        self.assertEqual(len(result["final_assignments"]), 2)

        truncated_selector = dict(selector, truncated=True, original_count=100)
        result_trunc = build_lineage(
            [update_op("op2", "gold", lit("50"), selector=truncated_selector, assignments=[
                {"column": "gold", "value": lit("50"), "target_table": "characters", "ordinal": 1}
            ])]
        )
        self.assertTrue(any(
            e["scope"] == "broad" and "truncated_key_set" in e["flags"]
            for e in result_trunc["entries"]
        ))
        self.assertTrue(any(d["code"] == "finite_key_set_truncated" for d in result_trunc["diagnostics"]))


class InsertTests(unittest.TestCase):
    def test_multi_row_insert_creates_one_entry_per_key_row_column(self):
        insert = insert_op(
            "op1",
            columns=["guid", "gold", "name"],
            rows=[
                [lit("1"), lit("100"), lit("Alpha", "string")],
                [lit("2"), lit("200"), lit("Beta", "string")],
            ],
            row_keys=[
                {"key_columns": ["guid"], "key_values": [lit("1")]},
                {"key_columns": ["guid"], "key_values": [lit("2")]},
            ],
        )
        update = update_op(
            "op2",
            "gold",
            lit("150"),
            selector=exact_selector(["guid"], [lit("1")]),
            migration_id="20240101000002_characters",
        )
        result = build_lineage([insert, update])
        insert_entries = [e for e in result["entries"] if e["operation_id"] == "op1"]
        self.assertEqual(len(insert_entries), 6)
        self.assertTrue(all(e["event"] == "insert" and e["action"] == "insert" for e in insert_entries))
        self.assertTrue(all(e["scope"] == "proven_record" for e in insert_entries))
        sigs = {e["key_signature"] for e in insert_entries}
        self.assertEqual(len(sigs), 2)
        gold_by_sig = {
            e["key_signature"]: e["value"]["value"]
            for e in insert_entries
            if e["column"] == "gold"
        }
        self.assertEqual(sorted(gold_by_sig.values()), ["100", "200"])
        overrides = result["overrides"]
        self.assertEqual(len(overrides), 1)
        self.assertEqual(overrides[0]["kind"], "sequential_override")
        self.assertEqual(overrides[0]["earlier_value"]["value"], "100")
        self.assertEqual(overrides[0]["later_value"]["value"], "150")
        finals = {(f["key_signature"], f["column"]): f for f in result["final_assignments"]}
        self.assertEqual(finals[(overrides[0]["key_signature"], "gold")]["effective_value"], "150")
        other_sig = next(s for s in sigs if s != overrides[0]["key_signature"])
        self.assertEqual(finals[(other_sig, "gold")]["effective_value"], "200")

    def test_insert_derives_row_keys_from_schema_evidence(self):
        selector = {
            "type": "finite_key_set",
            "table": "characters",
            "key_columns": ["guid"],
            "value_sets": [[lit("10")], [lit("11")]],
            "truncated": False,
            "original_count": 2,
            "raw": "",
            "evidence": "schema",
        }
        insert = insert_op(
            "op1",
            columns=["guid", "gold"],
            rows=[[lit("10"), lit("5")], [lit("11"), lit("6")]],
            selector=selector,
        )
        result = build_lineage([insert])
        proven = [e for e in result["entries"] if e["scope"] == "proven_record"]
        self.assertEqual(len(proven), 4)
        finals = [f for f in result["final_assignments"] if f["column"] == "gold"]
        self.assertEqual(len(finals), 2)

    def test_truncated_insert_keeps_coverage_gap_and_proven_indexed_rows(self):
        insert = insert_op(
            "op1",
            columns=["guid", "gold"],
            rows=[[lit("1"), lit("100")]],
            row_keys=[{"key_columns": ["guid"], "key_values": [lit("1")]}],
            rows_truncated=True,
            row_count=500,
        )
        result = build_lineage([insert])
        proven = [e for e in result["entries"] if e["scope"] == "proven_record"]
        broad = [e for e in result["entries"] if e["scope"] == "broad"]
        self.assertEqual(len(proven), 2)
        self.assertEqual(len(broad), 1)
        self.assertIn("rows_truncated", broad[0]["flags"])
        self.assertIsNone(broad[0]["column"])
        self.assertTrue(any(d["code"] == "insert_rows_truncated" for d in result["diagnostics"]))
        self.assertEqual(result["stats"]["truncated_inserts"], 1)

    def test_insert_select_is_symbolic_broad_coverage_gap(self):
        insert = insert_op(
            "op1",
            kind="insert_select",
            columns=["guid", "gold"],
            rows=[],
            select_raw="SELECT id, 100 FROM other_table",
            confidence="static_symbolic",
        )
        result = build_lineage([insert])
        entries = result["entries"]
        self.assertEqual(len(entries), 2)
        self.assertTrue(all(e["scope"] == "broad" for e in entries))
        self.assertTrue(all(e["event"] == "insert" for e in entries))
        self.assertTrue(all(e["evidence"] == "static_symbolic" for e in entries))
        self.assertTrue(all(e["value"]["kind"] == "unknown" for e in entries))
        self.assertTrue(all("coverage_gap" in e["flags"] for e in entries))
        self.assertEqual(result["final_assignments"], [])

    def test_insert_without_schema_key_evidence_is_broad_not_proven(self):
        insert = insert_op(
            "op1",
            columns=["guid", "gold"],
            rows=[[lit("1"), lit("100")]],
            key_columns=["guid"],
            selector=exact_selector(["guid"], [lit("1")], evidence=None),
        )
        result = build_lineage([insert])
        self.assertTrue(result["entries"])
        self.assertTrue(all(e["scope"] == "broad" for e in result["entries"]))
        self.assertEqual(result["final_assignments"], [])
        self.assertEqual(result["overrides"], [])
        self.assertTrue(any(d["code"] == "unproven_selector_key" for d in result["diagnostics"]))


class BroadScopeTests(unittest.TestCase):
    def test_broad_update_is_queryable_and_marks_later_broad_possible(self):
        proven = update_op("op1", "gold", lit("100"))
        broad = update_op(
            "op2",
            "gold",
            lit("9999"),
            migration_id="20240101000002_characters",
            selector={
                "type": "predicate",
                "table": "characters",
                "where": {"column": "gold", "op": ">", "value": lit("0")},
                "columns": ["gold"],
                "raw": "WHERE gold > 0",
                "equality_columns": [],
                "in_values": [],
                "evidence": "where",
            },
            writes=[{"table": "characters", "columns": ["gold"], "action": "update"}],
        )
        result = build_lineage([proven, broad])
        entries = result["entries"]
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0]["scope"], "proven_record")
        self.assertEqual(entries[1]["scope"], "broad")
        broad_entry = entries[1]
        self.assertIsNone(broad_entry["key_signature"])
        self.assertIn("broad_scope", broad_entry["flags"])
        self.assertIn("coverage_gap", broad_entry["flags"])
        self.assertEqual(broad_entry["selector"]["raw"], "WHERE gold > 0")
        self.assertEqual(broad_entry["selector_type"], "predicate")
        # A proven record gets a possible override edge to the broad write.
        self.assertGreaterEqual(len(result["overrides"]), 1)
        kinds = {edge["kind"] for edge in result["overrides"]}
        self.assertEqual(kinds, {"possible_override"})
        edge = next(e for e in result["overrides"] if e["later_entry_id"] == broad_entry["id"])
        self.assertEqual(edge["later_scope"], "broad")
        self.assertEqual(edge["earlier_value"]["value"], "100")
        self.assertEqual(edge["later_value"]["value"], "9999")
        # Broad later write makes the proven final effective value unknown.
        final = result["final_assignments"][0]
        self.assertEqual(final["status"], "unknown")
        self.assertIsNone(final["effective_value"])
        self.assertEqual(final["reason"], "possible_later_broad_write")
        self.assertTrue(final["effective_value_known"] is False)
        self.assertIn("op2", final["possible_later_broad_operations"])

    def test_standalone_broad_delete_and_all_rows_are_not_proven_finals(self):
        ops = [
            delete_op(
                "op1",
                {
                    "type": "all_rows",
                    "table": "characters",
                    "raw": "DELETE FROM characters",
                    "columns": None,
                },
            ),
            update_op(
                "op2",
                "gold",
                lit("1"),
                selector={"type": "all_rows", "table": "characters", "raw": "UPDATE characters SET gold=1"},
                migration_id="20240101000002_characters",
            ),
        ]
        result = build_lineage(ops)
        self.assertTrue(all(e["scope"] == "broad" for e in result["entries"]))
        self.assertEqual(result["final_assignments"], [])
        self.assertEqual(result["overrides"], [])
        self.assertEqual(result["stats"]["entries"], 2)

    def test_unresolved_operation_emits_coverage_gap_and_diagnostic(self):
        op = op_base(
            "op1",
            kind="unresolved",
            table="characters",
            parse_status="unresolved",
            confidence="unresolved",
            raw_excerpt="CALL unknown_proc();",
        )
        result = build_lineage([op])
        self.assertEqual(len(result["entries"]), 1)
        gap = result["entries"][0]
        self.assertEqual(gap["scope"], "broad")
        self.assertEqual(gap["event"], "unresolved")
        self.assertEqual(gap["evidence"], "unresolved")
        self.assertIn("coverage_gap", gap["flags"])
        self.assertEqual(result["stats"]["unresolved_operations"], 1)
        self.assertEqual(result["diagnostics"][0]["code"], "unresolved_operation")
        self.assertEqual(result["diagnostics"][0]["operation_id"], "op1")

    def test_non_effective_wrapper_guard_control_are_ignored(self):
        ops = [
            op_base("op_wrapper", role="wrapper", effective=False, kind="other"),
            op_base("op_guard", role="guard", effective=False, kind="ledger_select"),
            op_base("op_control", role="guard", effective=False, kind="control"),
            update_op("op_eff", "gold", lit("123")),
        ]
        result = build_lineage(ops)
        self.assertEqual([e["operation_id"] for e in result["entries"]], ["op_eff"])
        self.assertEqual(result["stats"]["operations_ignored_non_effective"], 3)
        self.assertEqual(result["stats"]["operations_effective"], 1)


class InterveningReadTests(unittest.TestCase):
    def test_read_operation_between_writes_blocks_override_claim(self):
        ops = [
            update_op("op1", "gold", lit("5000")),
            update_op(
                "op_read",
                "x",
                lit("1"),
                table="audit",
                selector={
                    "type": "predicate",
                    "table": "audit",
                    "where": None,
                    "columns": ["x"],
                    "raw": "WHERE x = 1",
                    "equality_columns": [],
                    "in_values": [],
                    "evidence": "where",
                },
                reads=[{"table": "characters", "columns": ["gold"], "source": "expression"}],
                writes=[{"table": "audit", "columns": ["x"], "action": "update"}],
                migration_id="20240101000002_characters",
            ),
            update_op("op3", "gold", lit("4500"), migration_id="20240101000003_characters"),
        ]
        result = build_lineage(ops)
        edges = [e for e in result["overrides"] if e["column"] == "gold"]
        self.assertEqual(len(edges), 1)
        edge = edges[0]
        self.assertEqual(edge["kind"], "sequential_override")
        self.assertTrue(edge["intervening_read"])
        self.assertEqual(edge["intervening_read_ops"], ["op_read"])

    def test_dependency_read_edge_detects_intervening_read(self):
        ops = [
            update_op("op1", "gold", lit("5000")),
            op_base(
                "op_read",
                kind="other",
                table="characters",
                migration_id="20240101000002_characters",
                role="effective",
                effective=True,
            ),
            update_op("op3", "gold", lit("4500"), migration_id="20240101000003_characters"),
        ]
        deps = [
            {
                "id": "dep_1",
                "type": "read_after_write",
                "from_operation": "op1",
                "to_operation": "op_read",
                "from_migration": "20240101000001_characters",
                "to_migration": "20240101000002_characters",
                "database": "characters",
                "table": "characters",
                "columns": ["gold"],
                "selector": None,
                "provenance": "proven",
                "confidence": "static_exact",
                "reason": "read after write",
            }
        ]
        result = build_lineage(ops, deps)
        edges = [e for e in result["overrides"] if e["column"] == "gold"]
        self.assertEqual(len(edges), 1)
        self.assertTrue(edges[0]["intervening_read"])
        self.assertEqual(edges[0]["intervening_read_ops"], ["op_read"])
        self.assertEqual(edges[0]["intervening_read_dependencies"], ["dep_1"])

    def test_read_of_different_key_does_not_match_proven_key(self):
        selector2 = exact_selector(["guid"], [lit("2")])
        ops = [
            update_op("op1", "gold", lit("5000"), selector=exact_selector(["guid"], [lit("1")])),
            update_op(
                "op_read",
                "gold",
                lit("77"),
                selector=selector2,
                reads=[{"table": "characters", "columns": ["gold"], "source": "where"}],
                migration_id="20240101000002_characters",
            ),
            update_op(
                "op3",
                "gold",
                lit("4500"),
                selector=exact_selector(["guid"], [lit("1")]),
                migration_id="20240101000003_characters",
            ),
        ]
        result = build_lineage(ops)
        edges = [
            e
            for e in result["overrides"]
            if e["key_signature"] == result["entries"][0]["key_signature"] and e["column"] == "gold"
        ]
        self.assertEqual(len(edges), 1)
        self.assertEqual(edges[0]["kind"], "sequential_override")
        self.assertFalse(edges[0]["intervening_read"])


class SchemaEvidenceAndOrderingTests(unittest.TestCase):
    def test_schema_evidence_vs_missing_key(self):
        proven = update_op(
            "op_proven",
            "gold",
            lit("10"),
            selector=exact_selector(["guid"], [lit(1)], evidence="schema"),
        )
        missing_evidence = update_op(
            "op_no_evidence",
            "gold",
            lit("20"),
            selector=exact_selector(["guid"], [lit(1)], evidence=None),
            migration_id="20240101000002_characters",
        )
        missing_key = update_op(
            "op_missing_key",
            "gold",
            lit("30"),
            selector={
                "type": "exact_single_key",
                "table": "characters",
                "evidence": "schema",
                "raw": "WHERE guid = 1",
            },
            migration_id="20240101000003_characters",
        )
        non_literal_key = update_op(
            "op_expr_key",
            "gold",
            lit("40"),
            selector=exact_selector(["guid"], [expr("1 + 1")], evidence="schema"),
            migration_id="20240101000004_characters",
        )
        result = build_lineage([proven, missing_evidence, missing_key, non_literal_key])
        proven_entries = [e for e in result["entries"] if e["scope"] == "proven_record"]
        broad_entries = [e for e in result["entries"] if e["scope"] == "broad"]
        self.assertEqual(len(proven_entries), 1)
        self.assertEqual(proven_entries[0]["operation_id"], "op_proven")
        self.assertEqual(len(broad_entries), 3)
        self.assertTrue(all(e["key_signature"] is None for e in broad_entries))
        self.assertTrue(all("coverage_gap" in e["flags"] for e in broad_entries))
        codes = [d["code"] for d in result["diagnostics"]]
        self.assertEqual(codes.count("unproven_selector_key"), 3)
        # Only the proven record has a proven final assignment; broad writes
        # never become proven entries. A later broad write to the same column
        # is linked only as possible_override (never sequential_override).
        self.assertEqual(len(result["final_assignments"]), 1)
        self.assertEqual(result["final_assignments"][0]["latest_known_static"]["operation_id"], "op_proven")
        self.assertTrue(all(o["kind"] == "possible_override" for o in result["overrides"]))
        self.assertFalse(any(o["kind"] == "sequential_override" for o in result["overrides"]))

    def test_runner_order_sorts_within_stream_but_not_across_databases(self):
        # Input deliberately reversed; runner_order encodes native order.
        op_late = update_op(
            "op_late",
            "gold",
            lit("4800"),
            migration_id="20240101000002_characters",
            condition={"type": "ledger_guard", "ledger_id": "2", "guard_form": "count_if_v0"},
        )
        op_early = update_op(
            "op_early",
            "gold",
            lit("5000"),
            migration_id="20240101000001_characters",
            condition={"type": "ledger_guard", "ledger_id": "1", "guard_form": "count_if_v0"},
        )
        op_late["runner_order"] = 2
        op_early["runner_order"] = 1
        result = build_lineage([op_late, op_early])
        self.assertEqual([e["operation_id"] for e in result["entries"]], ["op_early", "op_late"])
        self.assertEqual(result["overrides"][0]["kind"], "sequential_override")
        self.assertEqual(result["final_assignments"][0]["effective_value"], "4800")

    def test_cross_database_same_names_and_keys_are_independent(self):
        ops = [
            update_op("op1", "gold", lit("100"), database="characters", stream="characters"),
            update_op(
                "op2",
                "gold",
                lit("200"),
                database="world",
                stream="world",
                target_database="world",
                migration_id="20240101000001_world",
            ),
        ]
        result = build_lineage(ops)
        self.assertEqual(result["overrides"], [])
        self.assertEqual(len(result["final_assignments"]), 2)
        self.assertEqual(
            {(f["database"], f["effective_value"]) for f in result["final_assignments"]},
            {("characters", "100"), ("world", "200")},
        )

    def test_performance_smoke_linear_chain(self):
        # 300 writes to the same record must produce exactly 299 adjacent edges.
        ops = [
            update_op(
                f"op{i:04d}",
                "gold",
                lit(str(1000 + i)),
                migration_id=f"20240101{i:06d}_characters",
                statement_ordinal=1,
            )
            for i in range(300)
        ]
        result = build_lineage(ops)
        self.assertEqual(len(result["entries"]), 300)
        self.assertEqual(len(result["overrides"]), 299)
        self.assertTrue(all(o["kind"] == "sequential_override" for o in result["overrides"]))
        self.assertEqual(result["final_assignments"][0]["effective_value"], "1299")


if __name__ == "__main__":
    unittest.main()
