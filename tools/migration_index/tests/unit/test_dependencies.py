"""Unit tests for migration_index.dependencies (owner A09).

Synthetic operations follow the frozen contracts in INTERFACES.md; tests do
not read migration SQL or touch any repository data.
"""

from __future__ import annotations

import random
import time
import types
import unittest

from migration_index import model
from migration_index.dependencies import build_dependencies


def lit(value, value_type: str = "number") -> dict:
    return {
        "kind": "literal",
        "value_type": value_type,
        "value": str(value),
        "raw": str(value),
        "ref": None,
    }


def exact_selector(
    table: str,
    key_columns: list[str],
    key_values: list[dict],
    *,
    selector_type: str | None = None,
    key_kind: str = "primary",
) -> dict:
    if selector_type is None:
        selector_type = "exact_single_key" if len(key_columns) == 1 else "exact_composite_key"
    return {
        "type": selector_type,
        "table": table,
        "key_columns": list(key_columns),
        "key_values": list(key_values),
        "key_kind": key_kind,
        "evidence": "schema",
        "raw": "WHERE key = value",
    }


def finite_selector(
    table: str,
    key_columns: list[str],
    value_sets: list[list[dict]],
    *,
    truncated: bool = False,
    original_count: int | None = None,
) -> dict:
    return {
        "type": "finite_key_set",
        "table": table,
        "key_columns": list(key_columns),
        "value_sets": [list(values) for values in value_sets],
        "truncated": truncated,
        "original_count": original_count if original_count is not None else len(value_sets),
        "raw": "WHERE key IN (...)",
        "evidence": "schema",
    }


def broad_selector(table: str, selector_type: str = "predicate", columns: list[str] | None = None) -> dict:
    return {
        "type": selector_type,
        "table": table,
        "where": None,
        "columns": list(columns or []),
        "raw": "WHERE value > 0",
        "equality_columns": [],
        "in_values": [],
        "evidence": "where",
    }


def make_op(
    op_id: str,
    *,
    migration_id: str = "20240101000001_world",
    database: str = "world",
    stream: str | None = None,
    statement_ordinal: int = 1,
    operation_ordinal: int = 1,
    kind: str = "update",
    table: str | None = None,
    target_database: str | None = None,
    alias: str | None = None,
    writes: list[dict] | None = None,
    reads: list[dict] | None = None,
    selector: dict | None = None,
    assignments: list[dict] | None = None,
    insert: dict | None = None,
    ddl: dict | None = None,
    flags: list[str] | None = None,
    parse_status: str = "parsed",
    confidence: str = "static_exact",
    role: str = "effective",
    effective: bool = True,
    runner_order: int | None = None,
) -> dict:
    op = {
        "id": op_id,
        "migration_id": migration_id,
        "path": f"sql/migrations/{migration_id}.sql",
        "database": database,
        "stream": stream or database,
        "statement_ordinal": statement_ordinal,
        "operation_ordinal": operation_ordinal,
        "role": role,
        "effective": effective,
        "kind": kind,
        "table": table,
        "target_database": target_database if target_database is not None else database,
        "alias": alias,
        "writes": list(writes or []),
        "reads": list(reads or []),
        "assignments": list(assignments or []),
        "insert": insert,
        "selector": selector,
        "condition": None,
        "parse_status": parse_status,
        "confidence": confidence,
        "raw_excerpt": f"{kind} synthetic",
        "source": {
            "start_line": 1,
            "end_line": 1,
            "start_offset": 0,
            "end_offset": 10,
            "statement_sha256": f"sha-{op_id}",
        },
        "flags": list(flags or []),
        "diagnostics": [],
        "ddl": ddl,
    }
    if runner_order is not None:
        op["runner_order"] = runner_order
    return op


def write_op(
    op_id: str,
    *,
    table: str = "items",
    columns: list[str] | None = None,
    selector: dict | None = None,
    kind: str = "update",
    **kwargs,
) -> dict:
    columns = list(columns or ["gold"])
    return make_op(
        op_id,
        kind=kind,
        table=table,
        writes=[{"table": table, "columns": columns, "action": kind}],
        selector=selector,
        **kwargs,
    )


def read_op(
    op_id: str,
    *,
    table: str = "items",
    columns: list[str] | None = None,
    selector: dict | None = None,
    source: str = "where",
    **kwargs,
) -> dict:
    columns = list(columns or ["gold"])
    return make_op(
        op_id,
        kind=kwargs.pop("kind", "other"),
        table=table,
        writes=[],
        reads=[{"table": table, "columns": columns, "source": source}],
        selector=selector,
        **kwargs,
    )


def exact(table: str, key: str = "id", value: int = 1) -> dict:
    return exact_selector(table, [key], [lit(value)])


def edge_pairs(result: dict, dep_type: str | None = None) -> list[tuple[str, str]]:
    return [
        (edge["from_operation"], edge["to_operation"])
        for edge in result["dependencies"]
        if dep_type is None or edge["type"] == dep_type
    ]


class DependencyTests(unittest.TestCase):
    def test_ddl_then_dml_and_dml_before_later_ddl(self) -> None:
        create = make_op(
            "op_create",
            kind="create_table",
            table="items",
            statement_ordinal=1,
            ddl={"action": "create_table", "table": "items", "temporary": False},
        )
        insert = write_op(
            "op_insert",
            table="items",
            columns=["id", "gold"],
            selector=exact("items", "id", 1),
            kind="insert",
            statement_ordinal=2,
        )
        alter = make_op(
            "op_alter",
            kind="alter_table",
            table="items",
            statement_ordinal=3,
            ddl={"action": "alter_table", "table": "items"},
        )
        update = write_op(
            "op_update",
            table="items",
            columns=["gold"],
            selector=exact("items", "id", 2),
            statement_ordinal=4,
        )
        result = build_dependencies([create, insert, alter, update])
        schema_edges = [e for e in result["dependencies"] if e["type"] == "schema_dependency"]
        pairs = {(e["from_operation"], e["to_operation"]) for e in schema_edges}
        self.assertIn(("op_create", "op_insert"), pairs)
        self.assertIn(("op_insert", "op_alter"), pairs)
        self.assertIn(("op_alter", "op_update"), pairs)
        for edge in schema_edges:
            self.assertEqual(edge["provenance"], "proven")
            self.assertEqual(edge["confidence"], "static_exact")
            self.assertEqual(edge["database"], "world")
            self.assertEqual(edge["table"], "items")
            self.assertEqual(edge["columns"], [])

    def test_read_after_write_proven_and_subquery_typed(self) -> None:
        write = write_op(
            "op_write",
            columns=["name", "gold"],
            selector=exact("items", "id", 7),
        )
        select = read_op(
            "op_read",
            columns=["gold", "name"],
            selector=exact("items", "id", 7),
            source="where",
        )
        subquery = read_op(
            "op_subquery",
            columns=["gold"],
            selector=exact("items", "id", 7),
            source="subquery",
        )
        result = build_dependencies([write, select, subquery])
        raw = [e for e in result["dependencies"] if e["type"] == "read_after_write"]
        self.assertEqual(len(raw), 2)
        select_edge = next(e for e in raw if e["to_operation"] == "op_read")
        self.assertEqual(select_edge["from_operation"], "op_write")
        self.assertEqual(select_edge["columns"], ["gold", "name"])
        self.assertEqual(select_edge["provenance"], "proven")
        self.assertEqual(select_edge["confidence"], "static_exact")
        self.assertEqual(select_edge["database"], "world")
        self.assertEqual(select_edge["table"], "items")
        self.assertEqual(select_edge["selector"]["match"], "exact_record_column")

        sub_edges = [e for e in result["dependencies"] if e["type"] == "subquery_read"]
        self.assertEqual(len(sub_edges), 1)
        self.assertEqual(sub_edges[0]["from_operation"], "op_write")
        self.assertEqual(sub_edges[0]["to_operation"], "op_subquery")
        self.assertEqual(sub_edges[0]["columns"], ["gold"])
        self.assertEqual(sub_edges[0]["provenance"], "proven")

    def test_write_after_read(self) -> None:
        reader = read_op(
            "op_read",
            columns=["gold"],
            selector=exact("items", "id", 1),
        )
        writer = write_op(
            "op_write",
            columns=["gold"],
            selector=exact("items", "id", 1),
        )
        other_key = write_op(
            "op_other",
            columns=["gold"],
            selector=exact("items", "id", 2),
        )
        result = build_dependencies([reader, writer, other_key])
        war = [e for e in result["dependencies"] if e["type"] == "write_after_read"]
        self.assertEqual(len(war), 1)
        self.assertEqual(war[0]["from_operation"], "op_read")
        self.assertEqual(war[0]["to_operation"], "op_write")
        self.assertEqual(war[0]["columns"], ["gold"])
        self.assertEqual(war[0]["provenance"], "proven")
        self.assertEqual(war[0]["confidence"], "static_exact")

    def test_broad_read_before_exact_write_is_possible_war(self) -> None:
        reader = read_op(
            "op_broad_read",
            columns=["gold"],
            selector=broad_selector("items"),
        )
        writer = write_op(
            "op_exact_write",
            columns=["gold"],
            selector=exact("items", "id", 3),
        )
        result = build_dependencies([reader, writer])
        war = [e for e in result["dependencies"] if e["type"] == "write_after_read"]
        self.assertEqual(len(war), 1)
        self.assertEqual(war[0]["from_operation"], "op_broad_read")
        self.assertEqual(war[0]["to_operation"], "op_exact_write")
        self.assertEqual(war[0]["provenance"], "possible")
        self.assertEqual(war[0]["confidence"], "static_conditional")

    def test_write_after_write_proven_vs_possible_and_same_value(self) -> None:
        first = write_op(
            "op_w1",
            columns=["gold"],
            selector=exact("items", "id", 1),
        )
        same_value = write_op(
            "op_w2",
            columns=["gold"],
            selector=exact("items", "id", 1),
        )
        different_key = write_op(
            "op_w3",
            columns=["gold"],
            selector=exact("items", "id", 2),
        )
        broad = write_op(
            "op_w4",
            columns=["gold"],
            selector=broad_selector("items", "all_rows"),
        )
        exact_after_broad = write_op(
            "op_w5",
            columns=["gold"],
            selector=exact("items", "id", 1),
        )
        result = build_dependencies([first, same_value, different_key, broad, exact_after_broad])

        def _find(result, from_id, to_id, dep_type="write_after_write"):
            return [
                e
                for e in result["dependencies"]
                if e["type"] == dep_type
                and e["from_operation"] == from_id
                and e["to_operation"] == to_id
            ]

        proven = _find(result, "op_w1", "op_w2")
        self.assertEqual(len(proven), 1)
        self.assertEqual(proven[0]["provenance"], "proven")
        self.assertEqual(proven[0]["confidence"], "static_exact")
        self.assertEqual(proven[0]["columns"], ["gold"])

        # Different exact key: disjoint records, no proven/direct WAW.
        self.assertEqual(_find(result, "op_w2", "op_w3"), [])

        # Broad write after the latest writer on the column: possible.
        broad_edges = _find(result, "op_w3", "op_w4")
        self.assertEqual(len(broad_edges), 1)
        self.assertEqual(broad_edges[0]["provenance"], "possible")
        self.assertEqual(broad_edges[0]["confidence"], "static_conditional")

        # Exact write after broad write gets proven same-record edge from the
        # last exact writer and a possible edge from the broad writer.
        from_exact = _find(result, "op_w2", "op_w5")
        self.assertEqual(len(from_exact), 1)
        self.assertEqual(from_exact[0]["provenance"], "proven")
        from_broad = _find(result, "op_w4", "op_w5")
        self.assertEqual(len(from_broad), 1)
        self.assertEqual(from_broad[0]["provenance"], "possible")

    def test_broad_overlap_raw_waw_war_are_bounded_possible_edges(self) -> None:
        exact_write = write_op(
            "op_w1",
            columns=["gold"],
            selector=exact("items", "id", 1),
        )
        broad_read = read_op(
            "op_r_broad",
            columns=["gold"],
            selector=broad_selector("items", "predicate"),
        )
        far_write = write_op(
            "op_w2",
            columns=["gold"],
            selector=exact("items", "id", 9),
        )
        all_write = write_op(
            "op_w3",
            columns=["gold"],
            selector=broad_selector("items", "all_rows"),
        )
        all_read = read_op(
            "op_r_all",
            columns=["gold"],
            selector=broad_selector("items", "all_rows"),
        )
        result = build_dependencies([exact_write, broad_read, far_write, all_write, all_read])

        raw = {(e["from_operation"], e["to_operation"]): e for e in result["dependencies"] if e["type"] == "read_after_write"}
        self.assertIn(("op_w1", "op_r_broad"), raw)
        self.assertEqual(raw[("op_w1", "op_r_broad")]["provenance"], "possible")
        self.assertEqual(raw[("op_w1", "op_r_broad")]["columns"], ["gold"])
        self.assertIn(("op_w3", "op_r_all"), raw)
        self.assertEqual(raw[("op_w3", "op_r_all")]["provenance"], "possible")

        waw = {(e["from_operation"], e["to_operation"]): e for e in result["dependencies"] if e["type"] == "write_after_write"}
        self.assertIn(("op_w2", "op_w3"), waw)  # broad write after latest exact write
        self.assertEqual(waw[("op_w2", "op_w3")]["provenance"], "possible")

        war = {(e["from_operation"], e["to_operation"]): e for e in result["dependencies"] if e["type"] == "write_after_read"}
        self.assertIn(("op_r_broad", "op_w2"), war)
        self.assertEqual(war[("op_r_broad", "op_w2")]["provenance"], "possible")
        # Bounded: far_write does not receive an all-pairs set of WAR edges.
        self.assertNotIn(("op_r_all", "op_w1"), war)

    def test_join_read_self_join_and_alias_same_table(self) -> None:
        write_a = write_op(
            "op_wa",
            table="a",
            columns=["x"],
            selector=exact("a", "id", 1),
        )
        select_b = make_op(
            "op_select_join",
            kind="other",
            table="b",
            selector=exact("b", "id", 4),
            reads=[
                {"table": "a", "columns": ["x"], "source": "join"},
                {"table": "b", "columns": ["id"], "source": "where"},
            ],
        )
        self_join = read_op(
            "op_self_join",
            table="a",
            columns=["x"],
            selector=None,
            source="join",
        )
        self_join["reads"].append({"table": "a", "columns": ["x"], "source": "join"})
        update_alias = write_op(
            "op_alias",
            table="a",
            columns=["x"],
            selector=exact("a", "id", 1),
            alias="i",
        )
        result = build_dependencies([write_a, select_b, self_join, update_alias])

        # Join reading table a after a write to a creates a possible RAW edge.
        join_edges = [
            e
            for e in result["dependencies"]
            if e["from_operation"] == "op_wa" and e["to_operation"] == "op_select_join"
        ]
        self.assertEqual(len(join_edges), 1)
        self.assertEqual(join_edges[0]["type"], "read_after_write")
        self.assertEqual(join_edges[0]["table"], "a")
        self.assertEqual(join_edges[0]["columns"], ["x"])
        self.assertEqual(join_edges[0]["provenance"], "possible")

        # No self-edges for self-join or aliased self table access.
        for edge in result["dependencies"]:
            self.assertNotEqual(edge["from_operation"], edge["to_operation"])
        alias_waw = [
            e
            for e in result["dependencies"]
            if e["type"] == "write_after_write"
            and e["from_operation"] == "op_wa"
            and e["to_operation"] == "op_alias"
        ]
        self.assertEqual(len(alias_waw), 1)

    def test_independent_streams_same_table_name_never_conflated(self) -> None:
        world_write = write_op(
            "op_world_write",
            table="items",
            columns=["gold"],
            selector=exact("items", "id", 1),
            migration_id="20240101000001_world",
            database="world",
        )
        world_read = read_op(
            "op_world_read",
            table="items",
            columns=["gold"],
            selector=exact("items", "id", 1),
            migration_id="20240101000002_world",
            database="world",
        )
        chars_write = write_op(
            "op_char_write",
            table="items",
            columns=["gold"],
            selector=exact("items", "id", 1),
            migration_id="20240101000001_characters",
            database="characters",
        )
        chars_read = read_op(
            "op_char_read",
            table="items",
            columns=["gold"],
            selector=exact("items", "id", 1),
            migration_id="20240101000002_characters",
            database="characters",
        )
        logon_write = write_op(
            "op_logon_write",
            table="items",
            columns=["gold"],
            selector=exact("items", "id", 1),
            migration_id="20240101000001_logon",
            database="logon",
        )
        result = build_dependencies([world_write, world_read, chars_write, chars_read, logon_write])
        raw = [(e["from_operation"], e["to_operation"], e["database"]) for e in result["dependencies"] if e["type"] == "read_after_write"]
        self.assertIn(("op_world_write", "op_world_read", "world"), raw)
        self.assertIn(("op_char_write", "op_char_read", "characters"), raw)
        self.assertEqual(len(raw), 2)
        databases = {e["database"] for e in result["dependencies"]}
        self.assertEqual(databases, {"world", "characters"})
        # Cross-stream pairs are absent and each edge stays in its own DB.
        for edge in result["dependencies"]:
            if edge["from_operation"].startswith("op_world"):
                self.assertEqual(edge["database"], "world")
            if edge["from_operation"].startswith("op_char"):
                self.assertEqual(edge["database"], "characters")
            self.assertFalse(edge["from_operation"].startswith("op_logon") or edge["to_operation"].startswith("op_logon"))
        pairs = set(edge_pairs(result))
        self.assertNotIn(("op_world_write", "op_char_read"), pairs)
        self.assertNotIn(("op_char_write", "op_world_read"), pairs)
        self.assertNotIn(("op_logon_write", "op_world_read"), pairs)

    def test_cross_database_qualified_target_and_read(self) -> None:
        qualified_write = write_op(
            "op_qualified_write",
            table="items",
            columns=["gold"],
            selector=exact("items", "id", 5),
            migration_id="20240101000001_world",
            database="world",
            target_database="characters",
        )
        char_read = read_op(
            "op_char_read",
            table="items",
            columns=["gold"],
            selector=exact("items", "id", 5),
            migration_id="20240101000002_characters",
            database="characters",
        )
        world_read = read_op(
            "op_world_read",
            table="items",
            columns=["gold"],
            selector=exact("items", "id", 5),
            migration_id="20240101000003_world",
            database="world",
        )
        result = build_dependencies([qualified_write, char_read, world_read])
        raw = [e for e in result["dependencies"] if e["type"] == "read_after_write"]
        self.assertEqual(len(raw), 1)
        self.assertEqual(raw[0]["from_operation"], "op_qualified_write")
        self.assertEqual(raw[0]["to_operation"], "op_char_read")
        self.assertEqual(raw[0]["database"], "characters")
        self.assertEqual(raw[0]["table"], "items")

        # Explicit qualified read entry from another stream database.
        world_write = write_op(
            "op_world_write",
            table="items",
            columns=["gold"],
            selector=exact("items", "id", 9),
            migration_id="20240101000004_world",
            database="world",
        )
        cross_read = make_op(
            "op_cross_read",
            kind="other",
            table="world.items",
            database="characters",
            migration_id="20240101000003_characters",
            reads=[{"table": "world.items", "columns": ["gold"], "source": "where"}],
            selector=exact_selector("world.items", ["id"], [lit(9)]),
        )
        # Give the cross read later ordering than the world write by
        # statement ordinal within its own stream is independent; use a
        # separate characters migration read against the qualified target.
        cross_result = build_dependencies([cross_read, world_write])
        raw2 = [e for e in cross_result["dependencies"] if e["type"] == "read_after_write"]
        self.assertEqual(len(raw2), 1)
        self.assertEqual(raw2[0]["database"], "world")
        self.assertEqual(raw2[0]["from_operation"], "op_world_write")
        self.assertEqual(raw2[0]["to_operation"], "op_cross_read")

    def test_foreign_key_possible_edges(self) -> None:
        catalog = {
            "characters": {
                "tables": {
                    "users": {
                        "name": "users",
                        "columns": [{"name": "id"}],
                        "primary_key": ["id"],
                        "foreign_keys": [],
                    },
                    "orders": {
                        "name": "orders",
                        "columns": [{"name": "id"}, {"name": "user_id"}],
                        "primary_key": ["id"],
                        "foreign_keys": [
                            {
                                "name": "fk_orders_user",
                                "columns": ["user_id"],
                                "ref_table": "users",
                                "ref_columns": ["id"],
                            }
                        ],
                    },
                }
            }
        }
        write_user = write_op(
            "op_user1",
            table="users",
            columns=["id", "name"],
            selector=exact("users", "id", 1),
            database="characters",
            migration_id="20240101000001_characters",
        )
        write_order = write_op(
            "op_order1",
            table="orders",
            columns=["id", "user_id"],
            selector=exact("orders", "id", 10),
            database="characters",
            migration_id="20240101000002_characters",
        )
        write_order2 = write_op(
            "op_order2",
            table="orders",
            columns=["id", "user_id"],
            selector=exact("orders", "id", 11),
            database="characters",
            migration_id="20240101000003_characters",
        )
        write_user2 = write_op(
            "op_user2",
            table="users",
            columns=["id", "name"],
            selector=exact("users", "id", 2),
            database="characters",
            migration_id="20240101000004_characters",
        )
        result = build_dependencies(
            [write_user, write_order, write_order2, write_user2], schema_catalog=catalog
        )
        fk_edges = [e for e in result["dependencies"] if e["type"] == "foreign_key_possible"]
        self.assertTrue(fk_edges)
        for edge in fk_edges:
            self.assertEqual(edge["provenance"], "possible")
            self.assertEqual(edge["confidence"], "static_conditional")
            self.assertEqual(edge["database"], "characters")
            self.assertEqual(edge["table"], "orders")
            self.assertEqual(edge["columns"], ["user_id"])
        fk_pairs = {(e["from_operation"], e["to_operation"]) for e in fk_edges}
        self.assertIn(("op_user1", "op_order1"), fk_pairs)
        self.assertIn(("op_user1", "op_order2"), fk_pairs)
        # Parent write after earlier child write also creates possible FK edge.
        self.assertIn(("op_order2", "op_user2"), fk_pairs)

        without_catalog = build_dependencies([write_user, write_order])
        self.assertEqual(
            [e for e in without_catalog["dependencies"] if e["type"] == "foreign_key_possible"],
            [],
        )

    def test_foreign_key_next_relevant_read_on_related_table(self) -> None:
        catalog = {
            "characters": {
                "users": {
                    "name": "users",
                    "columns": [{"name": "id"}],
                    "foreign_keys": [],
                },
                "orders": {
                    "name": "orders",
                    "columns": [{"name": "id"}, {"name": "user_id"}],
                    "foreign_keys": [
                        {
                            "name": "fk_orders_user",
                            "columns": ["user_id"],
                            "ref_table": "users",
                            "ref_columns": ["id"],
                        }
                    ],
                },
            }
        }
        child_write = write_op(
            "op_child_write",
            table="orders",
            columns=["id", "user_id"],
            selector=exact("orders", "id", 1),
            database="characters",
            migration_id="20240101000001_characters",
        )
        parent_read = read_op(
            "op_parent_read",
            table="users",
            columns=["id"],
            selector=exact("users", "id", 1),
            database="characters",
            migration_id="20240101000002_characters",
        )
        result = build_dependencies([child_write, parent_read], schema_catalog=catalog)
        fk_edges = [e for e in result["dependencies"] if e["type"] == "foreign_key_possible"]
        self.assertEqual(len(fk_edges), 1)
        self.assertEqual(fk_edges[0]["from_operation"], "op_child_write")
        self.assertEqual(fk_edges[0]["to_operation"], "op_parent_read")
        self.assertEqual(fk_edges[0]["table"], "orders")
        self.assertEqual(fk_edges[0]["columns"], ["user_id"])
        self.assertEqual(fk_edges[0]["provenance"], "possible")

    def test_trigger_and_dynamic_unresolved_edges_only_when_flagged(self) -> None:
        write = write_op(
            "op_write",
            columns=["gold"],
            selector=exact("items", "id", 1),
        )
        execute = make_op(
            "op_execute",
            kind="execute",
            table="items",
            statement_ordinal=2,
            parse_status="unresolved",
            confidence="unresolved",
            flags=["dynamic_sql"],
        )
        select = read_op(
            "op_read",
            columns=["gold"],
            selector=exact("items", "id", 1),
            statement_ordinal=3,
        )
        plain_unresolved = make_op(
            "op_plain",
            kind="unresolved",
            table=None,
            statement_ordinal=4,
            parse_status="unresolved",
            confidence="unresolved",
            flags=[],
        )
        result = build_dependencies([write, execute, select, plain_unresolved])
        trigger_edges = [e for e in result["dependencies"] if e["type"] == "trigger_possible"]
        pairs = {(e["from_operation"], e["to_operation"]) for e in trigger_edges}
        self.assertIn(("op_write", "op_execute"), pairs)
        self.assertIn(("op_execute", "op_read"), pairs)
        for edge in trigger_edges:
            self.assertEqual(edge["provenance"], "unresolved")
            self.assertEqual(edge["confidence"], "unresolved")
            self.assertEqual(edge["table"], "items")
        self.assertFalse(any(e["to_operation"] == "op_plain" or e["from_operation"] == "op_plain" for e in result["dependencies"]))

    def test_finite_composite_and_truncated_key_selectors(self) -> None:
        composite_a = write_op(
            "op_comp_a",
            table="grid",
            columns=["value"],
            selector=exact_selector(
                "grid", ["account", "slot"], [lit("acc1", "string"), lit(7)]
            ),
        )
        composite_b = write_op(
            "op_comp_b",
            table="grid",
            columns=["value"],
            selector=exact_selector(
                "grid", ["slot", "account"], [lit(7), lit("acc1", "string")]
            ),
        )
        finite = write_op(
            "op_finite",
            table="finite",
            columns=["gold"],
            selector=finite_selector(
                "finite", ["id"], [[lit(1)], [lit(2)]], truncated=False
            ),
        )
        read_hit = read_op(
            "op_finite_hit",
            table="finite",
            columns=["gold"],
            selector=exact("finite", "id", 2),
        )
        read_miss = read_op(
            "op_finite_miss",
            table="finite",
            columns=["gold"],
            selector=exact("finite", "id", 3),
        )
        truncated_write = write_op(
            "op_trunc_write",
            table="trunc",
            columns=["gold"],
            selector=finite_selector(
                "trunc", ["id"], [[lit(1)]], truncated=True, original_count=100
            ),
        )
        read_trunc_miss = read_op(
            "op_trunc_read",
            table="trunc",
            columns=["gold"],
            selector=exact("trunc", "id", 50),
        )
        result = build_dependencies(
            [composite_a, composite_b, finite, read_hit, read_miss, truncated_write, read_trunc_miss]
        )
        waw = [e for e in result["dependencies"] if e["type"] == "write_after_write"]
        self.assertTrue(
            any(
                e["from_operation"] == "op_comp_a"
                and e["to_operation"] == "op_comp_b"
                and e["provenance"] == "proven"
                for e in waw
            )
        )
        raw = [e for e in result["dependencies"] if e["type"] == "read_after_write"]
        self.assertTrue(
            any(
                e["from_operation"] == "op_finite"
                and e["to_operation"] == "op_finite_hit"
                and e["provenance"] == "proven"
                for e in raw
            )
        )
        self.assertFalse(
            any(
                e["from_operation"] == "op_finite" and e["to_operation"] == "op_finite_miss"
                for e in raw
            )
        )
        trunc_edge = [
            e
            for e in raw
            if e["from_operation"] == "op_trunc_write" and e["to_operation"] == "op_trunc_read"
        ]
        self.assertEqual(len(trunc_edge), 1)
        self.assertEqual(trunc_edge[0]["provenance"], "possible")

    def test_key_set_cap_gracefully_degrades_to_possible(self) -> None:
        cfg = types.SimpleNamespace(max_in_values=2)
        write = write_op(
            "op_many",
            table="many",
            columns=["gold"],
            selector=finite_selector(
                "many", ["id"], [[lit(1)], [lit(2)], [lit(3)]], truncated=False
            ),
        )
        read = read_op(
            "op_read_third",
            table="many",
            columns=["gold"],
            selector=exact("many", "id", 3),
        )
        result = build_dependencies([write, read], cfg=cfg)
        self.assertEqual(result["stats"]["key_set_cap_hits"], 1)
        self.assertTrue(any(d["code"] == "key_set_tracking_capped" for d in result["diagnostics"]))
        raw = [e for e in result["dependencies"] if e["type"] == "read_after_write"]
        self.assertTrue(raw)
        self.assertTrue(all(e["provenance"] in ("proven", "possible") for e in raw))

    def test_deterministic_ids_fields_and_order(self) -> None:
        ops = [
            write_op(
                "op_m2",
                columns=["gold"],
                selector=exact("items", "id", 2),
                migration_id="20240101000002_world",
                statement_ordinal=2,
                runner_order=2,
            ),
            write_op(
                "op_m1",
                columns=["gold"],
                selector=exact("items", "id", 1),
                migration_id="20240101000001_world",
                statement_ordinal=1,
                runner_order=1,
            ),
            read_op(
                "op_m3",
                columns=["gold"],
                selector=exact("items", "id", 1),
                migration_id="20240101000003_world",
                statement_ordinal=3,
                runner_order=3,
            ),
            write_op(
                "op_char1",
                columns=["gold"],
                selector=exact("items", "id", 1),
                database="characters",
                migration_id="20240101000001_characters",
                statement_ordinal=1,
                runner_order=1,
            ),
            read_op(
                "op_char2",
                columns=["gold"],
                selector=exact("items", "id", 1),
                database="characters",
                migration_id="20240101000002_characters",
                statement_ordinal=2,
                runner_order=2,
            ),
        ]
        first = build_dependencies(list(ops))
        shuffled = list(ops)
        random.Random(7).shuffle(shuffled)
        second = build_dependencies(shuffled)
        self.assertEqual(first, second)

        required_fields = {
            "id",
            "type",
            "from_operation",
            "to_operation",
            "from_migration",
            "to_migration",
            "database",
            "table",
            "columns",
            "selector",
            "provenance",
            "confidence",
            "reason",
        }
        ids = set()
        for edge in first["dependencies"]:
            self.assertEqual(set(edge.keys()), required_fields)
            self.assertTrue(edge["id"].startswith("dep_"))
            self.assertNotIn(edge["id"], ids)
            ids.add(edge["id"])
            self.assertEqual(
                edge["id"],
                model.dependency_id(
                    edge["type"],
                    edge["from_operation"],
                    edge["to_operation"],
                    edge["table"],
                    edge["columns"],
                ),
            )
            self.assertEqual(edge["columns"], sorted(edge["columns"]))
            self.assertIn(edge["provenance"], ("proven", "possible", "unresolved"))
            self.assertIn(
                edge["confidence"],
                ("static_exact", "static_conditional", "static_symbolic", "unresolved"),
            )
            self.assertIsInstance(edge["selector"], dict)
            self.assertTrue(edge["reason"])

        pairs = set(edge_pairs(first))
        self.assertIn(("op_m1", "op_m3"), pairs)
        self.assertIn(("op_char1", "op_char2"), pairs)
        # World and characters streams stay independent.
        self.assertNotIn(("op_m1", "op_char2"), pairs)
        self.assertNotIn(("op_char1", "op_m3"), pairs)

    def test_runner_order_sorts_within_stream(self) -> None:
        later = write_op(
            "op_later",
            selector=exact("items", "id", 1),
            migration_id="20240101000002_world",
            runner_order=2,
        )
        earlier = write_op(
            "op_earlier",
            selector=exact("items", "id", 1),
            migration_id="20240101000001_world",
            runner_order=1,
        )
        result = build_dependencies([later, earlier])
        waw = [e for e in result["dependencies"] if e["type"] == "write_after_write"]
        self.assertEqual(len(waw), 1)
        self.assertEqual(waw[0]["from_operation"], "op_earlier")
        self.assertEqual(waw[0]["to_operation"], "op_later")

    def test_large_synthetic_stream_performance_sanity(self) -> None:
        ops: list[dict] = []
        count = 10000
        for index in range(count):
            key_value = index % 64
            if index % 3 == 0:
                ops.append(
                    read_op(
                        f"op_r_{index}",
                        table="items",
                        columns=["gold"],
                        selector=exact("items", "id", key_value),
                        statement_ordinal=index + 1,
                    )
                )
            else:
                ops.append(
                    write_op(
                        f"op_w_{index}",
                        table="items",
                        columns=["gold", "name"],
                        selector=exact("items", "id", key_value),
                        statement_ordinal=index + 1,
                    )
                )
        start = time.perf_counter()
        result = build_dependencies(ops)
        elapsed = time.perf_counter() - start
        self.assertEqual(result["stats"]["operation_count"], count)
        self.assertGreater(result["stats"]["dependency_count"], 0)
        self.assertLess(result["stats"]["dependency_count"], count * 12)
        self.assertLess(elapsed, 15.0)


if __name__ == "__main__":
    unittest.main()
