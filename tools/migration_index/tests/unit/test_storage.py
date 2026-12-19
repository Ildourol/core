"""Unit tests for migration_index.storage.

These tests focus on storage orchestration, atomic publishing, validation,
staleness/scope detection, SQLite cache behavior and query semantics. Pipeline
stage modules (parser/schema/dependencies/lineage/conflicts/consolidation)
are provided as deterministic in-memory fakes patched into ``sys.modules`` so
the storage tests exercise the real discovery/sqlsplit/core code without
depending on other agents' in-progress modules.
"""

from __future__ import annotations

import contextlib
import copy
import dataclasses
import hashlib
import json
import re
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from migration_index import ORDERING_POLICY, PARSER_VERSION, SCHEMA_VERSION, TOOL_VERSION
from migration_index import model
from migration_index.config import Config
from migration_index.sqlsplit import split_native
from migration_index.storage import (
    IndexInvalidError,
    IndexMissingError,
    ScopeError,
    SpanError,
    StorageError,
    build_index,
    check_index,
    coverage_report,
    load_index,
    query_column,
    query_conflicts,
    query_coverage,
    query_dependencies,
    query_explain,
    query_list,
    query_overrides,
    query_record,
    query_stats,
    query_table,
    rebuild_sqlite,
)
from migration_index.util import canonical_json, read_json, sha256_bytes, sha256_text, validate_active_relpath

STREAM_ORDER = ("world", "characters", "logon", "logs")


# ---------------------------------------------------------------------------
# Deterministic fake pipeline stage modules
# ---------------------------------------------------------------------------


def _value(raw: str) -> dict:
    token = raw.strip()
    if len(token) >= 2 and token[0] in ("'", '"') and token[-1] == token[0]:
        return {
            "kind": "literal",
            "value_type": "string",
            "value": token[1:-1],
            "raw": token,
            "ref": None,
        }
    if re.fullmatch(r"-?\d+", token):
        return {
            "kind": "literal",
            "value_type": "number",
            "value": token,
            "raw": token,
            "ref": None,
        }
    return {"kind": "literal", "value_type": "other", "value": token, "raw": token, "ref": None}


_UPDATE_RE = re.compile(
    r"^UPDATE\s+([A-Za-z_][A-Za-z0-9_]*)\s+SET\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+?)\s+"
    r"WHERE\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+)$",
    re.IGNORECASE | re.DOTALL,
)
_INSERT_RE = re.compile(
    r"^INSERT\s+INTO\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)\s*VALUES\s*\(([^)]*)\)$",
    re.IGNORECASE | re.DOTALL,
)
_DELETE_RE = re.compile(
    r"^DELETE\s+FROM\s+([A-Za-z_][A-Za-z0-9_]*)\s+WHERE\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+)$",
    re.IGNORECASE | re.DOTALL,
)


def _split_csv(text: str) -> list[str]:
    out: list[str] = []
    cur: list[str] = []
    quote = ""
    for ch in text:
        if quote:
            cur.append(ch)
            if ch == quote:
                quote = ""
            continue
        if ch in ("'", '"'):
            quote = ch
            cur.append(ch)
            continue
        if ch == ",":
            out.append("".join(cur).strip())
            cur = []
            continue
        cur.append(ch)
    if cur:
        out.append("".join(cur).strip())
    return [item for item in out if item != ""]


def _fake_parse_migration(migration, cfg):
    module = sys.modules.get("migration_index.parser")
    fail_on = getattr(module, "fail_on_relpath", None) if module is not None else None
    if fail_on is None:
        fail_on = getattr(_fake_parse_migration, "fail_on_relpath", None)
    if fail_on == migration.relpath:
        raise RuntimeError("injected parser failure")
    path = Path(cfg.repo_root) / migration.relpath
    text = path.read_text(encoding="utf-8")
    statements = split_native(text)
    operations: list[dict] = []
    for stmt in statements:
        stmt_text = stmt.text
        extra_flags: list[str] = []
        working_text = stmt_text
        if working_text.upper().startswith("TRUNCATED "):
            extra_flags.append("truncated_operation")
            working_text = working_text[len("TRUNCATED ") :].lstrip()
        source = {
            "start_line": stmt.start_line,
            "end_line": stmt.end_line,
            "start_offset": stmt.start_offset,
            "end_offset": stmt.end_offset,
            "statement_sha256": sha256_text(stmt_text),
        }
        base = {
            "migration_id": migration.migration_id,
            "path": migration.relpath,
            "database": migration.database,
            "stream": migration.stream,
            "statement_ordinal": stmt.ordinal,
            "operation_ordinal": 1,
            "role": "effective",
            "effective": True,
            "target_database": migration.database,
            "alias": None,
            "condition": None,
            "parse_status": "parsed",
            "confidence": "static_exact",
            "raw_excerpt": stmt_text[:240],
            "source": source,
            "flags": extra_flags,
            "diagnostics": [],
            "ddl": None,
        }
        match = _UPDATE_RE.match(working_text)
        if match:
            table, column, raw_value, key_col, raw_key = match.groups()
            value = _value(raw_value)
            key_value = _value(raw_key)
            operations.append(
                {
                    **base,
                    "id": model.operation_id(migration.relpath, stmt.ordinal, 1, "update"),
                    "kind": "update",
                    "table": table,
                    "writes": [{"table": table, "columns": [column], "action": "update"}],
                    "reads": [],
                    "assignments": [
                        {
                            "column": column,
                            "value": value,
                            "target_table": table,
                            "ordinal": 1,
                        }
                    ],
                    "insert": None,
                    "selector": {
                        "type": "predicate",
                        "table": table,
                        "columns": [key_col],
                        "equality_columns": [key_col],
                        "key_columns": [key_col],
                        "key_values": [key_value],
                        "where": None,
                        "raw": working_text,
                        "evidence": "where",
                    },
                }
            )
            continue
        match = _DELETE_RE.match(working_text)
        if match:
            table, key_col, raw_key = match.groups()
            key_value = _value(raw_key)
            operations.append(
                {
                    **base,
                    "id": model.operation_id(migration.relpath, stmt.ordinal, 1, "delete"),
                    "kind": "delete",
                    "table": table,
                    "writes": [{"table": table, "columns": ["*"], "action": "delete"}],
                    "reads": [],
                    "assignments": [],
                    "insert": None,
                    "selector": {
                        "type": "predicate",
                        "table": table,
                        "columns": [key_col],
                        "equality_columns": [key_col],
                        "key_columns": [key_col],
                        "key_values": [key_value],
                        "where": None,
                        "raw": working_text,
                        "evidence": "where",
                    },
                }
            )
            continue
        match = _INSERT_RE.match(working_text)
        if match:
            table, raw_cols, raw_vals = match.groups()
            columns = [_split_csv(raw_cols)[i].strip("` ") for i in range(len(_split_csv(raw_cols)))]
            raw_values = _split_csv(raw_vals)
            values = [_value(item) for item in raw_values]
            row = {col: val for col, val in zip(columns, values)}
            operations.append(
                {
                    **base,
                    "id": model.operation_id(migration.relpath, stmt.ordinal, 1, "insert"),
                    "kind": "insert",
                    "table": table,
                    "writes": [{"table": table, "columns": columns, "action": "insert"}],
                    "reads": [],
                    "assignments": [],
                    "insert": {
                        "columns": columns,
                        "rows": [row],
                        "row_count": 1,
                        "rows_truncated": False,
                        "mode": "values",
                        "ignore": False,
                        "replace": False,
                        "on_duplicate_key_update": False,
                        "select_raw": None,
                    },
                    "selector": {
                        "type": "all_rows",
                        "table": table,
                        "raw": working_text,
                        "evidence": "where",
                    },
                }
            )
            continue
        operations.append(
            {
                **base,
                "id": model.operation_id(migration.relpath, stmt.ordinal, 1, "unresolved"),
                "kind": "unresolved",
                "table": None,
                "writes": [],
                "reads": [],
                "assignments": [],
                "insert": None,
                "selector": {"type": "unknown", "raw": stmt_text, "reason": "unsupported"},
                "parse_status": "unresolved",
                "confidence": "unresolved",
                "diagnostics": [{"code": "unsupported_statement", "severity": "warning"}],
            }
        )

    unresolved_count = sum(1 for op in operations if op["parse_status"] == "unresolved")
    effective_count = sum(1 for op in operations if op["effective"])
    if operations and unresolved_count == len(operations):
        parse_status = "unresolved"
    elif unresolved_count:
        parse_status = "partial"
    else:
        parse_status = "parsed"
    meta = {
        "guard_form": "none",
        "ledger_ids": [],
        "markers": [],
        "encoding": "utf-8",
        "has_bom": text.startswith("\ufeff"),
        "line_ending": "crlf" if "\r\n" in text else "lf",
        "statement_count": len(statements),
        "inner_statement_count": 0,
        "operation_count": len(operations),
        "effective_operation_count": effective_count,
        "unresolved_count": unresolved_count,
        "parse_status": parse_status,
        "diagnostics": [],
    }
    return {"migration": meta, "operations": operations, "diagnostics": []}


def _fake_table(name: str, columns: list[str], pk: list[str] | None = None) -> dict:
    return {
        "name": name,
        "columns": [
            {
                "name": col,
                "type": "int" if col in ("id", "guid", "level", "locked") else "varchar",
                "nullable": col not in (pk or []),
                "default": None,
                "auto_increment": False,
            }
            for col in columns
        ],
        "primary_key": list(pk or []),
        "unique_keys": [],
        "keys": [],
        "foreign_keys": [],
        "source": "baseline",
    }


_FAKE_CATALOG = {
    "world": {
        "users": _fake_table("users", ["id", "name"], ["id"]),
        "notes": _fake_table("notes", ["id", "body"], []),
    },
    "characters": {"chars": _fake_table("chars", ["guid", "level"], ["guid"])},
    "logon": {"account": _fake_table("account", ["id", "locked"], ["id"])},
    "logs": {"entries": _fake_table("entries", ["id", "msg"], ["id"])},
}


def _fake_lookup_table(catalog: dict, database: str, table: str | None) -> dict | None:
    if not isinstance(table, str):
        return None
    db = catalog.get(database) or {}
    if isinstance(db, dict) and "tables" in db:
        db = db["tables"]
    if isinstance(db, dict):
        for key, info in db.items():
            if str(key).lower() == table.lower() or (
                isinstance(info, dict) and str(info.get("name") or "").lower() == table.lower()
            ):
                return info
    return None


def _fake_load_schema_catalog(cfg, *, rebuild: bool = False):
    path = Path(cfg.schema_catalog_path)
    module = sys.modules.get("migration_index.schema")
    if module is not None:
        module.build_calls = getattr(module, "build_calls", 0) + 1
    if not rebuild and path.is_file():
        try:
            loaded = read_json(path)
            if isinstance(loaded, dict):
                return loaded
        except (OSError, ValueError):
            pass
    catalog = copy.deepcopy(_FAKE_CATALOG)
    if getattr(module, "write_catalog_on_build", True) if module is not None else True:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(canonical_json(catalog) + "\n", encoding="utf-8")
    return catalog


class _FakeSchemaState:
    def __init__(self, catalog: dict, database: str | None = None) -> None:
        self.catalog = copy.deepcopy(catalog)
        self.database = database
        self.applied: list[str] = []

    @classmethod
    def from_catalog(cls, catalog: dict) -> "_FakeSchemaState":
        return cls(catalog)

    def for_database(self, database: str) -> "_FakeSchemaState":
        return _FakeSchemaState(self.catalog, database)

    def refine_operation(self, op: dict) -> None:
        table = op.get("table")
        info = _fake_lookup_table(self.catalog, str(op.get("database") or ""), table)
        if info is None:
            return
        pk = list(info.get("primary_key") or [])
        selector = op.get("selector")
        if isinstance(selector, dict) and selector.get("type") == "predicate":
            eq_cols = [str(c).lower() for c in selector.get("equality_columns") or []]
            key_cols = [str(c).lower() for c in selector.get("key_columns") or []]
            key_vals = selector.get("key_values") or []
            if pk and len(pk) == 1 and eq_cols == [pk[0].lower()] and key_cols == [pk[0].lower()]:
                selector["type"] = "exact_single_key"
                selector["key_columns"] = list(pk)
                selector["key_kind"] = "primary"
                selector["evidence"] = "schema"
                op["schema_key_evidence"] = {
                    "evidence": "schema",
                    "key_kind": "primary",
                    "key_columns": list(pk),
                }
                return
            op["schema_key_evidence"] = {"evidence": "where", "key_columns": key_cols}
            return
        if op.get("kind") == "insert":
            insert = op.get("insert") or {}
            columns = [str(c).lower() for c in insert.get("columns") or []]
            rows = insert.get("rows") or []
            if pk and len(pk) == 1 and pk[0].lower() in columns and rows and not insert.get("rows_truncated"):
                original_cols = [str(c) for c in insert.get("columns") or []]
                idx = columns.index(pk[0].lower())
                row = rows[0]
                val = row.get(original_cols[idx]) if isinstance(row, dict) else row[idx]
                op["selector"] = {
                    "type": "exact_single_key",
                    "table": table,
                    "key_columns": list(pk),
                    "key_values": [val],
                    "evidence": "schema",
                    "key_kind": "primary",
                    "raw": selector.get("raw") if isinstance(selector, dict) else None,
                }
                op["schema_key_evidence"] = {
                    "evidence": "schema",
                    "key_kind": "primary",
                    "key_columns": list(pk),
                }
            return

    def apply_operation(self, op: dict) -> None:
        self.applied.append(str(op.get("id")))

    def resolve_key(self, database: str, table: str) -> dict | None:
        info = _fake_lookup_table(self.catalog, database, table)
        if info and info.get("primary_key"):
            return {"key_columns": list(info["primary_key"]), "key_kind": "primary"}
        return None

    def snapshot_digest(self) -> str:
        return sha256_text(canonical_json(self.catalog))


def _dec(value):
    if isinstance(value, dict) and "kind" in value:
        return value.get("value")
    return value


def _fake_signature(cols: list, vals: list) -> str:
    return canonical_json([[str(c).lower(), _dec(v)] for c, v in zip(cols, vals)])


def _fake_build_lineage(operations, dependencies=None, cfg=None):
    entries: list[dict] = []
    overrides: list[dict] = []
    sequence = 0
    last_by_key: dict[tuple, dict] = {}
    finals_by_key: dict[tuple, dict] = {}

    for op in operations:
        if op.get("effective") is not True:
            continue
        table = op.get("table")
        if not table:
            continue
        db = str(op.get("database") or "")
        selector = op.get("selector") or {}
        proven = (
            selector.get("type") in ("exact_single_key", "exact_composite_key")
            and isinstance(selector.get("key_columns"), list)
            and isinstance(selector.get("key_values"), list)
            and len(selector["key_columns"]) == len(selector["key_values"])
            and selector["key_columns"]
        )
        kind = str(op.get("kind") or "")
        base = {
            "database": db,
            "table": table,
            "migration_id": op.get("migration_id"),
            "operation_id": op.get("id"),
            "condition": op.get("condition"),
            "evidence": "static_conditional",
            "source": op.get("source"),
            "notes": "",
        }
        new_entries: list[dict] = []
        if proven:
            kcols = list(selector["key_columns"])
            kvals = list(selector["key_values"])
            sig = _fake_signature(kcols, kvals)
            if kind in ("update",) and op.get("assignments"):
                for assignment in op["assignments"]:
                    sequence += 1
                    new_entries.append(
                        {
                            **base,
                            "sequence": sequence,
                            "event_type": "update",
                            "column": assignment["column"],
                            "value": assignment["value"],
                            "action": "set",
                            "scope": "proven_record",
                            "key_columns": kcols,
                            "key_values": kvals,
                            "key_signature": sig,
                        }
                    )
            elif kind == "insert":
                insert = op.get("insert") or {}
                rows = insert.get("rows") or []
                row = rows[0] if rows and isinstance(rows[0], dict) else {}
                for col, val in row.items():
                    sequence += 1
                    new_entries.append(
                        {
                            **base,
                            "sequence": sequence,
                            "event_type": "insert",
                            "column": col,
                            "value": val,
                            "action": "insert",
                            "scope": "proven_record",
                            "key_columns": kcols,
                            "key_values": kvals,
                            "key_signature": sig,
                        }
                    )
            elif kind == "delete":
                sequence += 1
                new_entries.append(
                    {
                        **base,
                        "sequence": sequence,
                        "event_type": "delete",
                        "column": "*",
                        "value": None,
                        "action": "delete",
                        "scope": "proven_record",
                        "key_columns": kcols,
                        "key_values": kvals,
                        "key_signature": sig,
                    }
                )
        else:
            cols: list[str] = []
            vals: list[object] = []
            for assignment in op.get("assignments") or []:
                cols.append(assignment["column"])
                vals.append(assignment["value"])
            if not cols:
                for write in op.get("writes") or []:
                    for col in write.get("columns") or []:
                        if col != "*":
                            cols.append(col)
                            vals.append(None)
            for col, val in zip(cols, vals):
                sequence += 1
                new_entries.append(
                    {
                        **base,
                        "sequence": sequence,
                        "event_type": kind or "write",
                        "column": col,
                        "value": val,
                        "action": "set",
                        "scope": "broad",
                        "key_columns": [],
                        "key_values": [],
                        "key_signature": None,
                    }
                )
        for entry in new_entries:
            entries.append(entry)
            if entry["scope"] == "proven_record":
                key = (
                    entry["database"],
                    entry["table"],
                    entry["key_signature"],
                    str(entry["column"]).lower(),
                )
                previous = last_by_key.get(key)
                if previous is not None:
                    same_value = canonical_json(previous.get("value")) == canonical_json(entry.get("value"))
                    overrides.append(
                        {
                            "id": model.stable_id(
                                "ovr",
                                previous.get("operation_id"),
                                entry.get("operation_id"),
                                entry.get("column"),
                            ),
                            "kind": "same_value_rewrite" if same_value else "sequential_override",
                            "database": entry["database"],
                            "table": entry["table"],
                            "column": entry["column"],
                            "key_columns": entry["key_columns"],
                            "key_values": entry["key_values"],
                            "key_signature": entry["key_signature"],
                            "from_operation": previous.get("operation_id"),
                            "to_operation": entry.get("operation_id"),
                            "from_migration": previous.get("migration_id"),
                            "to_migration": entry.get("migration_id"),
                        }
                    )
                last_by_key[key] = entry
                finals_by_key[key] = entry
    final_assignments = []
    for key in sorted(finals_by_key.keys()):
        source_entry = finals_by_key[key]
        final = dict(source_entry)
        final["evidence"] = "static_conditional"
        if final.get("action") == "delete":
            final["value"] = None
        final_assignments.append(final)
    return {
        "entries": entries,
        "overrides": overrides,
        "final_assignments": final_assignments,
        "stats": {
            "entries": len(entries),
            "overrides": len(overrides),
            "final_assignments": len(final_assignments),
        },
        "diagnostics": [],
    }


def _fake_build_dependencies(operations, schema_catalog=None, cfg=None):
    dependencies: list[dict] = []
    by_table: dict[tuple[str, str], list[dict]] = {}
    for op in operations:
        if op.get("effective") is not True or not op.get("table"):
            continue
        by_table.setdefault((str(op.get("database")), str(op.get("table"))), []).append(op)
    for (db, table), ops in sorted(by_table.items()):
        for earlier, later in zip(ops, ops[1:]):
            selector = later.get("selector") or {}
            provenance = (
                "proven"
                if selector.get("type") in ("exact_single_key", "exact_composite_key")
                else "possible"
            )
            dependencies.append(
                {
                    "id": model.dependency_id(
                        "write_after_write", earlier["id"], later["id"], db, table
                    ),
                    "type": "write_after_write",
                    "from_operation": earlier["id"],
                    "to_operation": later["id"],
                    "from_migration": earlier.get("migration_id"),
                    "to_migration": later.get("migration_id"),
                    "database": db,
                    "table": table,
                    "columns": sorted(
                        {
                            col
                            for write in (later.get("writes") or [])
                            for col in write.get("columns") or []
                        }
                    ),
                    "selector": selector,
                    "provenance": provenance,
                    "confidence": "static_exact" if provenance == "proven" else "static_conditional",
                    "reason": "consecutive operation on the same table",
                }
            )
    return {
        "dependencies": dependencies,
        "diagnostics": [],
        "stats": {"dependencies": len(dependencies)},
    }


def _fake_build_findings(operations, lineage, dependencies, cfg):
    findings = [
        {
            "id": model.finding_id("sequential_override", "world", "users", "name"),
            "category": "sequential_override",
            "severity": "medium",
            "confidence": "static_conditional",
            "title": "Sequential override on users.name",
            "explanation": "Two updates assign users.name for the same key.",
            "involved_operations": [op["id"] for op in operations[:2]],
            "involved_migrations": sorted({str(op.get("migration_id")) for op in operations[:2]}),
            "source_locations": [
                {
                    "path": operations[0].get("path"),
                    "start_line": operations[0]["source"]["start_line"],
                    "end_line": operations[0]["source"]["end_line"],
                }
            ]
            if operations
            else [],
            "suggested_review": "Review whether the later write supersedes the earlier one.",
            "suppressed": False,
            "suppression": None,
            "database": "world",
            "table": "users",
            "columns": ["name"],
            "metadata": {},
        },
        {
            "id": model.finding_id("coverage_gap", "characters", "chars"),
            "category": "coverage_gap",
            "severity": "low",
            "confidence": "unresolved",
            "title": "Fixture coverage gap",
            "explanation": "Synthetic suppressed finding used for tests.",
            "involved_operations": [],
            "involved_migrations": [],
            "source_locations": [],
            "suggested_review": "Review manually.",
            "suppressed": True,
            "suppression": {"rationale": "test suppression", "owner": "fixture"},
            "database": "characters",
            "table": "chars",
            "columns": [],
            "metadata": {"synthetic": True},
        },
    ]
    conflicts_module = sys.modules.get("migration_index.conflicts")
    if getattr(_fake_build_findings, "bad", False) or getattr(conflicts_module, "bad", False):
        findings[0].pop("id")
        findings[0].pop("title")
    return findings


def _fake_audit_candidates(operations, lineage, dependencies, findings, cfg, **kwargs):
    candidates = [
        {
            "id": model.candidate_id("same_value_rewrite", "world", "users"),
            "type": "same_value_rewrite",
            "classification": "synthetic",
            "proof_status": "unresolved",
            "status": "detected",
            "database": "world",
            "table": "users",
            "columns": ["name"],
            "files": sorted({str(op.get("path")) for op in operations[:1]}),
            "involved_operations": [op["id"] for op in operations[:1]],
            "lineage": [],
            "original_sql": [],
            "proposed_edit": {},
            "source_spans": [],
            "dependency_edges": [],
            "eligibility": {},
            "confidence": "static_symbolic",
            "risks": [],
            "estimated_reduction": {"files": 0, "statements": 0},
            "required_verification": [],
            "recommendation": "review",
            "blockers": ["fixture"],
            "reason": "synthetic candidate",
        }
    ]
    return {
        "candidates": candidates,
        "report": {
            "generated_by": "fake-consolidation",
            "candidate_count": len(candidates),
            "filters": {},
            "diagnostics": [],
        },
        "diagnostics": [],
    }


def _make_fake_modules() -> dict[str, types.ModuleType]:
    parser_mod = types.ModuleType("migration_index.parser")
    parser_mod.parse_migration = _fake_parse_migration
    parser_mod.fail_on_relpath = None

    schema_mod = types.ModuleType("migration_index.schema")
    schema_mod.load_schema_catalog = _fake_load_schema_catalog
    schema_mod.SchemaState = _FakeSchemaState
    schema_mod.build_calls = 0
    schema_mod.write_catalog_on_build = True

    dependencies_mod = types.ModuleType("migration_index.dependencies")
    dependencies_mod.build_dependencies = _fake_build_dependencies

    lineage_mod = types.ModuleType("migration_index.lineage")
    lineage_mod.build_lineage = _fake_build_lineage

    conflicts_mod = types.ModuleType("migration_index.conflicts")
    conflicts_mod.build_findings = _fake_build_findings
    conflicts_mod.bad = False

    consolidation_mod = types.ModuleType("migration_index.consolidation")
    consolidation_mod.audit_candidates = _fake_audit_candidates

    return {
        "parser": parser_mod,
        "schema": schema_mod,
        "dependencies": dependencies_mod,
        "lineage": lineage_mod,
        "conflicts": conflicts_mod,
        "consolidation": consolidation_mod,
    }


@contextlib.contextmanager
def staged_fakes():
    modules = _make_fake_modules()
    mapping = {f"migration_index.{name}": mod for name, mod in modules.items()}
    with mock.patch.dict(sys.modules, mapping):
        _fake_parse_migration.fail_on_relpath = None
        _fake_build_findings.bad = False
        try:
            yield modules
        finally:
            _fake_parse_migration.fail_on_relpath = None
            _fake_build_findings.bad = False


# ---------------------------------------------------------------------------
# Test base and fixture helpers
# ---------------------------------------------------------------------------


DEFAULT_FILES = {
    "20240101000001_world.sql": (
        "UPDATE users SET name='first' WHERE id=1;\n"
        "INSERT INTO users (id,name) VALUES (2,'second');\n"
    ),
    "20240101000002_world.sql": (
        "UPDATE users SET name='third' WHERE id=1;\n"
        "DELETE FROM users WHERE id=3;\n"
    ),
    "20240101000001_characters.sql": "UPDATE chars SET level=5 WHERE guid=10;\n",
    "20240101000001_logon.sql": "UPDATE account SET locked=0 WHERE id=7;\n",
}


class StorageTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def write_fixture(self, files: dict[str, str] | None = None) -> Config:
        files = dict(DEFAULT_FILES if files is None else files)
        (self.root / ".migration-index-fixture").write_text("fixture\n", encoding="utf-8")
        mig_dir = self.root / "sql" / "migrations"
        mig_dir.mkdir(parents=True, exist_ok=True)
        for name, text in files.items():
            (mig_dir / name).write_text(text, encoding="utf-8", newline="")
        return Config(repo_root=self.root, fixture_mode=True)

    def snapshot_generated(self, cfg: Config) -> dict[str, bytes]:
        gen = cfg.generated_dir
        if not gen.is_dir():
            return {}
        out: dict[str, bytes] = {}
        for entry in sorted(gen.iterdir(), key=lambda p: p.name):
            if entry.is_file():
                out[entry.name] = entry.read_bytes()
        return out

    def restore_generated(self, cfg: Config, snapshot: dict[str, bytes]) -> None:
        gen = cfg.generated_dir
        gen.mkdir(parents=True, exist_ok=True)
        for entry in list(gen.iterdir()):
            if entry.is_file() and entry.name not in snapshot:
                entry.unlink()
        for name, data in snapshot.items():
            (gen / name).write_bytes(data)

    def temp_entries_in_parent(self, cfg: Config) -> list[str]:
        parent = cfg.generated_dir.parent
        if not parent.is_dir():
            return []
        return sorted(
            entry.name
            for entry in parent.iterdir()
            if entry.name.startswith(f".{cfg.generated_dir.name}.staging-")
            or entry.name.startswith(f".{cfg.generated_dir.name}.backup-")
        )

    def error_codes(self, check: dict) -> list[str]:
        return [str(err.get("code")) for err in check["errors"]]


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class BuildCheckQueryTests(StorageTestCase):
    def test_build_check_manifest_queries_and_coverage(self) -> None:
        cfg = self.write_fixture()
        with staged_fakes() as mods:
            summary = build_index(cfg)

        self.assertTrue(summary["ok"])
        self.assertEqual(summary["counts"]["files"], 4)
        self.assertEqual(summary["counts"]["statements"], 6)
        self.assertEqual(summary["counts"]["operations"], 6)
        self.assertEqual(summary["counts"]["effective_operations"], 6)
        self.assertEqual(summary["counts"]["unresolved_operations"], 0)
        self.assertEqual(summary["counts"]["dependencies"], 3)
        self.assertEqual(summary["counts"]["findings"], 2)
        self.assertEqual(summary["counts"]["consolidation_candidates"], 1)
        self.assertTrue(summary["sqlite"])
        self.assertTrue((cfg.generated_dir / "index.sqlite").is_file())

        index = load_index(cfg)
        manifest = index["manifest"]
        for key in (
            "schema_version",
            "tool_version",
            "parser_version",
            "ordering_policy",
            "config_fingerprint",
            "corpus_digest",
            "input_fingerprint",
            "counts",
            "streams",
            "scope",
            "artifacts",
            "schema_catalog_sha256",
            "generated_by_tool",
        ):
            self.assertIn(key, manifest)
        self.assertEqual(manifest["schema_version"], SCHEMA_VERSION)
        self.assertEqual(manifest["tool_version"], TOOL_VERSION)
        self.assertEqual(manifest["parser_version"], PARSER_VERSION)
        self.assertEqual(manifest["ordering_policy"], ORDERING_POLICY)
        self.assertEqual(manifest["config_fingerprint"], cfg.config_fingerprint)
        self.assertEqual(
            manifest["schema_catalog_sha256"],
            manifest["artifacts"]["schema_catalog.json"]["sha256"],
        )
        self.assertNotIn("index.sqlite", manifest["artifacts"])
        self.assertNotIn("manifest.json", manifest["artifacts"])
        self.assertNotIn(str(self.root), canonical_json(manifest))
        self.assertNotIn("created_at", manifest)
        self.assertNotIn("timestamp", canonical_json(manifest).lower())
        self.assertEqual(manifest["streams"]["world"]["native_ids"], ["20240101000001", "20240101000002"])
        self.assertEqual(manifest["streams"]["world"]["files"], 2)
        self.assertEqual(manifest["scope"]["counts"]["eligible"], 4)
        self.assertIn("inputs", manifest)
        self.assertEqual(
            set(manifest["inputs"]),
            {f"sql/migrations/{name}" for name in DEFAULT_FILES},
        )

        # Lazy JSONL artifacts.
        self.assertEqual(len(index["migrations"]), 4)
        self.assertEqual([rec["native_id"] for rec in index["migrations"]], [
            "20240101000001",
            "20240101000002",
            "20240101000001",
            "20240101000001",
        ])
        self.assertEqual(len(list(index["operations"])), 6)
        self.assertEqual(index["coverage"]["files"]["indexed"], 4)
        self.assertIs(index["candidates"], index["consolidation_candidates"])

        check = check_index(cfg)
        self.assertTrue(check["ok"], check["errors"])
        self.assertEqual(check["errors"], [])
        self.assertFalse(check["stale"])

        # Artifact hashes match actual files.
        for name, info in manifest["artifacts"].items():
            data = (cfg.generated_dir / name).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), info["sha256"])
            self.assertEqual(len(data), info["bytes"])

        # list
        all_migrations = query_list(cfg, limit=100)
        self.assertEqual(all_migrations["total"], 4)
        self.assertEqual(len(all_migrations["records"]), 4)
        world = query_list(cfg, database="world")
        self.assertEqual(world["total"], 2)
        self.assertEqual(world["records"][0]["native_id"], "20240101000001")
        page = query_list(cfg, database="world", limit=1, offset=1)
        self.assertEqual(page["total"], 2)
        self.assertEqual(len(page["records"]), 1)
        self.assertEqual(page["records"][0]["native_id"], "20240101000002")
        self.assertFalse(page["has_more"])
        with self.assertRaises(ValueError):
            query_list(cfg, database="bogus")
        with self.assertRaises(ValueError):
            query_list(cfg, limit=-1)

        # table
        table_ops = query_table(cfg, "world", "users", limit=2, offset=0)
        self.assertEqual(table_ops["total"], 4)
        self.assertEqual(len(table_ops["records"]), 2)
        self.assertTrue(table_ops["has_more"])
        second_page = query_table(cfg, "world", "users", limit=2, offset=2)
        self.assertEqual(len(second_page["records"]), 2)
        self.assertFalse(second_page["has_more"])
        for op in table_ops["records"] + second_page["records"]:
            self.assertEqual(op["table"], "users")

        # record: exact matches, lineage, final assignment/evidence.
        record = query_record(cfg, "world", "users", {"id": "1"}, column="name")
        self.assertEqual(record["exact_total"], 2)
        self.assertEqual(record["possible_total"], 0)
        self.assertEqual(record["lineage_total"], 2)
        self.assertEqual([entry["value"]["value"] for entry in record["lineage"]], ["first", "third"])
        self.assertEqual(record["final_assignment"]["column"], "name")
        self.assertEqual(record["effective_value"], "third")
        self.assertEqual(record["evidence"], "static_conditional")
        self.assertIsNone(record["verified_effective_value"])
        self.assertTrue(record["matched"])
        self.assertTrue(record["coverage_complete"])

        record_col = query_record(cfg, "world", "users", [("id", "1")], column="name")
        self.assertEqual(record_col["lineage_total"], 2)
        self.assertEqual(record_col["effective_value"], "third")
        self.assertEqual(record_col["final_assignment"]["column"], "name")
        self.assertEqual(record_col["key_pairs"], [["id", "1"]])

        record_all_cols = query_record(cfg, "world", "users", {"id": "1"})
        self.assertIsInstance(record_all_cols["final_assignment"], list)
        self.assertEqual(record_all_cols["effective_value"], {"name": "third"})
        self.assertEqual(record_all_cols["evidence_label"], {"name": "static_conditional"})

        inserted = query_record(cfg, "world", "users", {"id": "2"}, column="name")
        self.assertEqual(inserted["effective_value"], "second")
        self.assertEqual(inserted["exact_total"], 1)

        missing = query_record(cfg, "world", "users", {"id": "99"})
        self.assertFalse(missing["matched"])
        self.assertEqual(missing["lineage_total"], 0)
        self.assertEqual(missing["exact_total"], 0)
        self.assertTrue(missing["coverage_complete"])
        self.assertEqual(missing["coverage_gap_codes"], [])
        self.assertTrue(any("no_indexed_match" in note for note in missing["coverage_notes"]))

        # column
        column = query_column(cfg, "world", "users", "name", limit=10)
        self.assertEqual(column["total"], 3)
        self.assertEqual(len(column["records"]), 3)
        self.assertEqual([entry["value"]["value"] for entry in column["records"]], ["first", "second", "third"])
        self.assertGreaterEqual(column["operations_total"], 3)

        # explain
        first_op = record["exact_matches"][0]
        explained = query_explain(cfg, first_op["id"])
        self.assertEqual(explained["operation"]["id"], first_op["id"])
        self.assertEqual(explained["raw_source"], "UPDATE users SET name='first' WHERE id=1")
        self.assertTrue(explained["statement_sha256_match"])
        self.assertTrue(explained["line_numbers_valid"])
        self.assertFalse(explained["source_changed"])
        self.assertTrue(explained["path"].startswith("sql/migrations/"))
        with self.assertRaises(KeyError):
            query_explain(cfg, "op_does_not_exist")

        # overrides
        overrides = query_overrides(cfg, database="world")
        self.assertEqual(overrides["total"], 1)
        self.assertEqual(overrides["records"][0]["kind"], "sequential_override")
        self.assertEqual(overrides["records"][0]["column"], "name")
        self.assertEqual(query_overrides(cfg, database="characters")["total"], 0)
        self.assertEqual(query_overrides(cfg)["total"], 1)

        # dependencies
        deps = query_dependencies(cfg, migration_id="20240101000002_world")
        self.assertEqual(deps["total"], 2)
        self.assertEqual(deps["summary"]["total"], 2)
        self.assertEqual(deps["summary"]["by_type"]["write_after_write"], 2)
        self.assertEqual(deps["resolved_migration_ids"], ["20240101000002_world"])
        deps_by_native = query_dependencies(cfg, migration_id="20240101000002")
        self.assertEqual(deps_by_native["total"], 2)
        all_deps = query_dependencies(cfg)
        self.assertEqual(all_deps["total"], 3)
        self.assertEqual(all_deps["summary"]["total"], 3)
        with self.assertRaises(KeyError):
            query_dependencies(cfg, migration_id="does_not_exist")

        # conflicts (suppressed visible)
        conflicts = query_conflicts(cfg)
        self.assertEqual(conflicts["total"], 2)
        self.assertEqual(conflicts["summary"]["suppressed"], 1)
        self.assertTrue(any(rec["suppressed"] for rec in conflicts["records"]))
        medium = query_conflicts(cfg, severity="medium")
        self.assertEqual(medium["total"], 1)
        chars = query_conflicts(cfg, database="characters")
        self.assertEqual(chars["total"], 1)
        self.assertTrue(chars["records"][0]["suppressed"])
        with self.assertRaises(ValueError):
            query_conflicts(cfg, severity="critical")

        # stats + coverage
        stats = query_stats(cfg)
        self.assertEqual(stats["counts"]["files"], 4)
        self.assertEqual(stats["findings"]["total"], 2)
        self.assertEqual(stats["findings"]["suppressed"], 1)
        self.assertEqual(stats["candidates"]["total"], 1)
        self.assertTrue(stats["sqlite"]["present"])

        coverage = coverage_report(cfg)
        self.assertEqual(coverage, query_coverage(cfg))
        self.assertEqual(coverage["schema_version"], SCHEMA_VERSION)
        self.assertEqual(coverage["files"]["denominator"], 4)
        self.assertEqual(coverage["files"]["numerator"], 4)
        self.assertEqual(coverage["files"]["parsed"], 4)
        self.assertEqual(coverage["statements"]["native_denominator"], 6)
        self.assertEqual(coverage["statements"]["native_covered"], 6)
        self.assertEqual(coverage["operations"]["denominator"], 6)
        self.assertEqual(coverage["operations"]["numerator"], 6)
        self.assertEqual(coverage["unresolved"]["numerator"], 0)
        self.assertEqual(coverage["construct_counts"]["update"], 4)
        self.assertEqual(coverage["construct_counts"]["insert"], 1)
        self.assertEqual(coverage["construct_counts"]["delete"], 1)
        self.assertEqual(coverage["key_resolution"]["with_schema_key_evidence"], 6)
        self.assertEqual(coverage["key_resolution"]["exact_key_selectors"], 6)
        self.assertTrue(all(isinstance(item, dict) for item in coverage["limitations"]))
        self.assertIn("parser_diagnostics", coverage)
        self.assertIn("dialect_diagnostics", coverage)
        self.assertIn("truncation", coverage)

    def test_coverage_incomplete_vs_missing_match(self) -> None:
        files = {
            "20240101000001_world.sql": (
                "UPDATE users SET name='all' WHERE name='x';\n"
                "TRUNCATED UPDATE users SET name='many' WHERE id=9;\n"
                "UNRESOLVED SQL HERE;\n"
            )
        }
        cfg = self.write_fixture(files)
        with staged_fakes():
            build_index(cfg)

        record = query_record(cfg, "world", "users", {"id": "1"})
        self.assertFalse(record["coverage_complete"])
        self.assertIn("unresolved_operations", record["coverage_gap_codes"])
        self.assertIn("truncated_operations", record["coverage_gap_codes"])
        self.assertGreaterEqual(record["possible_total"], 1)
        self.assertTrue(any(op["kind"] == "update" for op in record["possible_matches"]))
        notes_joined = " ".join(record["coverage_notes"])
        self.assertIn("unresolved_operations", notes_joined)
        self.assertIn("truncated_operations", notes_joined)

        # A table without a primary/unique key cannot prove record identity.
        no_key = query_record(cfg, "world", "notes", {"id": "1"})
        self.assertFalse(no_key["coverage_complete"])
        self.assertIn("schema_key_unavailable", no_key["coverage_gap_codes"])

        # Requesting a non-unique column is incomplete even on a keyed table.
        non_key = query_record(cfg, "world", "users", {"name": "x"})
        self.assertFalse(non_key["coverage_complete"])
        self.assertIn("requested_key_not_unique", non_key["coverage_gap_codes"])

        # Unknown table is incomplete.
        unknown_table = query_record(cfg, "world", "ghost", {"id": "1"})
        self.assertFalse(unknown_table["coverage_complete"])
        self.assertIn("schema_table_missing", unknown_table["coverage_gap_codes"])

        coverage = query_coverage(cfg)
        self.assertEqual(coverage["unresolved"]["operations"], 1)
        self.assertEqual(coverage["files"]["partial"], 1)
        self.assertEqual(coverage["construct_counts"]["unresolved"], 1)
        self.assertTrue(any(item["code"] == "unresolved_operations" for item in coverage["limitations"]))
        self.assertTrue(any(item["code"] == "truncated_operations" for item in coverage["limitations"]))


class DeterminismAndAtomicityTests(StorageTestCase):
    def test_deterministic_rebuild_byte_identical(self) -> None:
        cfg = self.write_fixture()
        with staged_fakes():
            build_index(cfg)
        first = self.snapshot_generated(cfg)
        first.pop("index.sqlite", None)
        with staged_fakes():
            build_index(cfg)
        second = self.snapshot_generated(cfg)
        second.pop("index.sqlite", None)
        self.assertEqual(sorted(first.keys()), sorted(second.keys()))
        for name in first:
            if name.endswith((".json", ".jsonl")):
                self.assertEqual(first[name], second[name], f"artifact {name} differs between rebuilds")

    def test_atomic_failure_leaves_prior_index_untouched(self) -> None:
        cfg = self.write_fixture()
        with staged_fakes():
            build_index(cfg)
        before = self.snapshot_generated(cfg)

        # Parser failure mid-build.
        with staged_fakes() as mods:
            mods["parser"].fail_on_relpath = "sql/migrations/20240101000002_world.sql"
            with self.assertRaises(RuntimeError):
                build_index(cfg)
        self.assertEqual(self.snapshot_generated(cfg), before)
        self.assertEqual(self.temp_entries_in_parent(cfg), [])
        self.assertTrue(check_index(cfg)["ok"])

        # Validation failure after artifacts were written to staging.
        with staged_fakes() as mods:
            mods["conflicts"].bad = True
            with self.assertRaises(StorageError):
                build_index(cfg)
        self.assertEqual(self.snapshot_generated(cfg), before)
        self.assertEqual(self.temp_entries_in_parent(cfg), [])
        self.assertTrue(check_index(cfg)["ok"])

        # Schema rebuild failure also leaves the prior generated tree intact.
        with staged_fakes() as mods:
            def failing_rebuild(cfg, *, rebuild=False):
                if rebuild:
                    raise RuntimeError("injected schema failure")
                return _fake_load_schema_catalog(cfg, rebuild=rebuild)

            mods["schema"].load_schema_catalog = failing_rebuild
            with self.assertRaises(RuntimeError):
                build_index(cfg, rebuild_schema=True)
        self.assertEqual(self.snapshot_generated(cfg), before)
        self.assertEqual(self.temp_entries_in_parent(cfg), [])

    def test_schema_catalog_rebuild_writes_only_staging(self) -> None:
        cfg = self.write_fixture()
        with staged_fakes():
            build_index(cfg)
        before_catalog = (cfg.generated_dir / "schema_catalog.json").read_bytes()
        with staged_fakes() as mods:
            mods["schema"].write_catalog_on_build = True
            summary = build_index(cfg, rebuild_schema=True)
        self.assertTrue(summary["ok"])
        self.assertEqual((cfg.generated_dir / "schema_catalog.json").read_bytes(), before_catalog)
        self.assertEqual(self.temp_entries_in_parent(cfg), [])


class StalenessAndCorruptionTests(StorageTestCase):
    def test_stale_detection_edit_add_remove_and_config_versions(self) -> None:
        cfg = self.write_fixture()
        with staged_fakes():
            build_index(cfg)
        self.assertTrue(check_index(cfg)["ok"])
        mig = self.root / "sql/migrations"

        # Edit an active file (same length, different hash).
        original = (mig / "20240101000001_world.sql").read_bytes()
        changed = original.replace(b"first", b"FIRST")
        self.assertEqual(len(changed), len(original))
        (mig / "20240101000001_world.sql").write_bytes(changed)
        check = check_index(cfg)
        self.assertFalse(check["ok"])
        self.assertTrue(check["stale"])
        codes = self.error_codes(check)
        self.assertIn("stale_changed_input", codes)
        self.assertIn("stale_corpus_digest", codes)
        self.assertIn("stale_input_fingerprint", codes)
        self.assertTrue(check["stale"])
        (mig / "20240101000001_world.sql").write_bytes(original)
        self.assertTrue(check_index(cfg)["ok"])

        # Add a new active migration file.
        new_file = mig / "20240101000003_world.sql"
        new_file.write_text("UPDATE users SET name='x' WHERE id=42;\n", encoding="utf-8")
        check = check_index(cfg)
        self.assertFalse(check["ok"])
        codes = self.error_codes(check)
        self.assertIn("stale_new_input", codes)
        self.assertIn("runner_inventory_mismatch", codes)
        new_file.unlink()
        self.assertTrue(check_index(cfg)["ok"])

        # Remove an active migration file.
        removed = mig / "20240101000001_logon.sql"
        removed_backup = removed.read_bytes()
        removed.unlink()
        check = check_index(cfg)
        self.assertFalse(check["ok"])
        codes = self.error_codes(check)
        self.assertIn("stale_missing_input", codes)
        self.assertIn("runner_inventory_mismatch", codes)
        removed.write_bytes(removed_backup)
        self.assertTrue(check_index(cfg)["ok"])

        # Config fingerprint mismatch.
        other_cfg = dataclasses.replace(cfg, max_insert_rows=7)
        check = check_index(other_cfg)
        self.assertFalse(check["ok"])
        self.assertIn("config_fingerprint_mismatch", self.error_codes(check))
        self.assertTrue(check["stale"])

        # Manifest version mismatches.
        manifest_path = cfg.generated_dir / "manifest.json"
        snapshot = manifest_path.read_bytes()
        manifest = read_json(manifest_path)
        manifest["parser_version"] = "0.0-test"
        manifest_path.write_text(canonical_json(manifest) + "\n", encoding="utf-8")
        check = check_index(cfg)
        self.assertFalse(check["ok"])
        self.assertIn("parser_version_mismatch", self.error_codes(check))
        self.assertTrue(check["stale"])
        manifest = read_json(manifest_path)
        manifest["parser_version"] = PARSER_VERSION
        manifest["schema_version"] = 99
        manifest_path.write_text(canonical_json(manifest) + "\n", encoding="utf-8")
        self.assertIn("schema_version_mismatch", self.error_codes(check_index(cfg)))
        manifest = read_json(manifest_path)
        manifest["schema_version"] = SCHEMA_VERSION
        manifest["ordering_policy"] = "different"
        manifest_path.write_text(canonical_json(manifest) + "\n", encoding="utf-8")
        self.assertIn("ordering_policy_mismatch", self.error_codes(check_index(cfg)))
        manifest_path.write_bytes(snapshot)
        self.assertTrue(check_index(cfg)["ok"])

    def test_missing_manifest_returns_stale(self) -> None:
        cfg = self.write_fixture()
        check = check_index(cfg)
        self.assertFalse(check["ok"])
        self.assertTrue(check["stale"])
        self.assertIn("stale_missing_manifest", self.error_codes(check))
        with self.assertRaises(IndexMissingError):
            load_index(cfg)
        with self.assertRaises(IndexMissingError):
            query_list(cfg)

    def test_corrupt_and_malformed_artifact_detection(self) -> None:
        cfg = self.write_fixture()
        with staged_fakes():
            build_index(cfg)
        snapshot = self.snapshot_generated(cfg)
        self.assertTrue(check_index(cfg)["ok"])

        # Missing artifact.
        (cfg.generated_dir / "coverage.json").unlink()
        check = check_index(cfg)
        self.assertFalse(check["ok"])
        self.assertIn("artifact_missing", self.error_codes(check))
        self.assertTrue(check["stale"])
        self.restore_generated(cfg, snapshot)
        self.assertTrue(check_index(cfg)["ok"])

        # Tampered artifact bytes/hash.
        path = cfg.generated_dir / "migrations.jsonl"
        path.write_bytes(path.read_bytes() + b"\n")
        check = check_index(cfg)
        self.assertFalse(check["ok"])
        self.assertIn("artifact_sha256_mismatch", self.error_codes(check))
        self.assertIn("artifact_bytes_mismatch", self.error_codes(check))
        self.restore_generated(cfg, snapshot)

        # Malformed JSONL record.
        ops_path = cfg.generated_dir / "operations.jsonl"
        ops_path.write_bytes(ops_path.read_bytes() + b"{not json}\n")
        check = check_index(cfg)
        self.assertFalse(check["ok"])
        codes = self.error_codes(check)
        self.assertIn("artifact_parse_error", codes)
        self.assertIn("artifact_sha256_mismatch", codes)
        self.restore_generated(cfg, snapshot)

        # Shape error in a record (even if hash/bytes were updated).
        manifest = read_json(cfg.generated_dir / "manifest.json")
        ops_data = (cfg.generated_dir / "operations.jsonl").read_bytes()
        first_line, rest = ops_data.split(b"\n", 1)
        op = json.loads(first_line.decode("utf-8"))
        op.pop("selector")
        new_ops = (canonical_json(op) + "\n").encode("utf-8") + rest
        (cfg.generated_dir / "operations.jsonl").write_bytes(new_ops)
        manifest["artifacts"]["operations.jsonl"] = {
            "sha256": sha256_bytes(new_ops),
            "bytes": len(new_ops),
        }
        (cfg.generated_dir / "manifest.json").write_text(
            canonical_json(manifest) + "\n", encoding="utf-8"
        )
        check = check_index(cfg)
        self.assertFalse(check["ok"])
        self.assertIn("artifact_shape_error", self.error_codes(check))
        self.restore_generated(cfg, snapshot)

        # Malformed manifest JSON.
        (cfg.generated_dir / "manifest.json").write_text("{broken", encoding="utf-8")
        check = check_index(cfg)
        self.assertFalse(check["ok"])
        self.assertIn("manifest_parse_error", self.error_codes(check))
        self.restore_generated(cfg, snapshot)

        # Manifest missing required fields.
        manifest = read_json(cfg.generated_dir / "manifest.json")
        manifest.pop("counts")
        (cfg.generated_dir / "manifest.json").write_text(
            canonical_json(manifest) + "\n", encoding="utf-8"
        )
        check = check_index(cfg)
        self.assertFalse(check["ok"])
        self.assertIn("manifest_shape_error", self.error_codes(check))
        self.restore_generated(cfg, snapshot)

        # Malformed coverage JSON shape.
        (cfg.generated_dir / "coverage.json").write_text("{}\n", encoding="utf-8")
        check = check_index(cfg)
        self.assertFalse(check["ok"])
        codes = self.error_codes(check)
        self.assertIn("artifact_shape_error", codes)
        self.assertIn("artifact_sha256_mismatch", codes)
        self.restore_generated(cfg, snapshot)
        self.assertTrue(check_index(cfg)["ok"])

    def test_scope_path_validation_and_inventory_changes(self) -> None:
        cfg = self.write_fixture()
        with staged_fakes():
            build_index(cfg)
        snapshot = self.snapshot_generated(cfg)
        manifest_path = cfg.generated_dir / "manifest.json"

        # Manifest scope entries must be safe direct children.
        manifest = read_json(manifest_path)
        manifest["scope"]["ignored"].append(
            {"path": "sql/migrations/old_migrations/secret.sql", "reason": "injected"}
        )
        manifest_path.write_text(canonical_json(manifest) + "\n", encoding="utf-8")
        check = check_index(cfg)
        self.assertFalse(check["ok"])
        self.assertIn("scope_violation", self.error_codes(check))
        self.restore_generated(cfg, snapshot)

        # Absolute scope paths are rejected without touching the filesystem.
        manifest = read_json(manifest_path)
        manifest["scope"]["ignored"].append({"path": "C:/absolute/secret.sql", "reason": "injected"})
        manifest_path.write_text(canonical_json(manifest) + "\n", encoding="utf-8")
        check = check_index(cfg)
        self.assertFalse(check["ok"])
        self.assertIn("scope_violation", self.error_codes(check))
        self.restore_generated(cfg, snapshot)

        # A manifest input path must validate as an active migration path.
        manifest = read_json(manifest_path)
        manifest["inputs"]["sql/migrations/../old_migrations/x.sql"] = "0" * 64
        manifest_path.write_text(canonical_json(manifest) + "\n", encoding="utf-8")
        check = check_index(cfg)
        self.assertFalse(check["ok"])
        self.assertIn("scope_violation", self.error_codes(check))
        self.restore_generated(cfg, snapshot)

        # Scope conflict: an active indexed file listed as ineligible.
        manifest = read_json(manifest_path)
        manifest["scope"]["ineligible"].append(
            {"path": "sql/migrations/20240101000001_world.sql", "reason": "injected"}
        )
        manifest_path.write_text(canonical_json(manifest) + "\n", encoding="utf-8")
        check = check_index(cfg)
        self.assertFalse(check["ok"])
        self.assertIn("scope_conflict", self.error_codes(check))
        self.restore_generated(cfg, snapshot)

        # Non-eligible inventory changes are warnings, not corpus staleness.
        (self.root / "sql/migrations/notes.txt").write_text("not sql\n", encoding="utf-8")
        (self.root / "sql/migrations/badname.sql").write_text("SELECT 1;\n", encoding="utf-8")
        check = check_index(cfg)
        self.assertTrue(check["ok"], check["errors"])
        self.assertTrue(any(w["code"] == "scope_inventory_changed" for w in check["warnings"]))
        (self.root / "sql/migrations/notes.txt").unlink()
        (self.root / "sql/migrations/badname.sql").unlink()
        self.assertTrue(check_index(cfg)["ok"])


class SqliteAndQueryBackendTests(StorageTestCase):
    def test_sqlite_optional_regeneration_and_backend_equivalence(self) -> None:
        cfg = self.write_fixture()
        with staged_fakes():
            build_index(cfg, write_sqlite=False)
        self.assertFalse((cfg.generated_dir / "index.sqlite").exists())
        self.assertTrue(check_index(cfg)["ok"])

        jsonl_queries = {
            "list": query_list(cfg, database="world"),
            "table": query_table(cfg, "world", "users"),
            "record": query_record(cfg, "world", "users", {"id": "1"}),
            "column": query_column(cfg, "world", "users", "name"),
            "overrides": query_overrides(cfg, database="world"),
            "dependencies": query_dependencies(cfg, migration_id="20240101000002_world"),
            "conflicts": query_conflicts(cfg),
        }

        rebuilt = rebuild_sqlite(cfg)
        self.assertTrue(rebuilt["ok"])
        self.assertTrue((cfg.generated_dir / "index.sqlite").is_file())
        self.assertTrue(check_index(cfg)["ok"])

        sqlite_queries = {
            "list": query_list(cfg, database="world"),
            "table": query_table(cfg, "world", "users"),
            "record": query_record(cfg, "world", "users", {"id": "1"}),
            "column": query_column(cfg, "world", "users", "name"),
            "overrides": query_overrides(cfg, database="world"),
            "dependencies": query_dependencies(cfg, migration_id="20240101000002_world"),
            "conflicts": query_conflicts(cfg),
        }
        self.assertEqual(jsonl_queries, sqlite_queries)

        # Corrupt cache: check reports it, queries fall back to JSONL.
        (cfg.generated_dir / "index.sqlite").write_bytes(b"not a sqlite database")
        check = check_index(cfg)
        self.assertFalse(check["ok"])
        codes = self.error_codes(check)
        self.assertTrue(
            "sqlite_corrupt" in codes or "sqlite_inconsistent" in codes,
            f"expected sqlite error, got {codes}",
        )
        fallback_record = query_record(cfg, "world", "users", {"id": "1"})
        self.assertEqual(fallback_record, jsonl_queries["record"])
        self.assertEqual(query_list(cfg, database="world"), jsonl_queries["list"])

        # Rebuild repairs the derived cache without touching canonical artifacts.
        manifest_before = (cfg.generated_dir / "manifest.json").read_bytes()
        rebuild_sqlite(cfg)
        self.assertEqual((cfg.generated_dir / "manifest.json").read_bytes(), manifest_before)
        self.assertTrue(check_index(cfg)["ok"])

        # write_sqlite=False removes an existing cache on a successful swap.
        with staged_fakes():
            build_index(cfg, write_sqlite=False)
        self.assertFalse((cfg.generated_dir / "index.sqlite").exists())
        self.assertEqual(query_record(cfg, "world", "users", {"id": "1"}), jsonl_queries["record"])

        # A stale/mismatched cache is ignored by queries (fallback to JSONL).
        with staged_fakes():
            build_index(cfg, write_sqlite=True)
        # Swap config-related cache meta by rebuilding with a different input then restoring artifacts.
        snapshot = self.snapshot_generated(cfg)
        # Overwrite sqlite bytes with an empty valid sqlite file without tables.
        import sqlite3

        conn = sqlite3.connect(str(cfg.generated_dir / "index.sqlite"))
        conn.execute("CREATE TABLE unrelated (x)")
        conn.commit()
        conn.close()
        self.assertEqual(query_record(cfg, "world", "users", {"id": "1"}), jsonl_queries["record"])
        self.restore_generated(cfg, snapshot)
        self.assertTrue(check_index(cfg)["ok"])

    def test_explain_span_validation_and_scope(self) -> None:
        cfg = self.write_fixture()
        with staged_fakes():
            build_index(cfg, write_sqlite=False)
        ops = list(load_index(cfg)["operations"])
        op_id = ops[0]["id"]
        result = query_explain(cfg, op_id)
        self.assertEqual(result["raw_source"], "UPDATE users SET name='first' WHERE id=1")

        world_path = self.root / "sql/migrations/20240101000001_world.sql"
        original = world_path.read_bytes()

        # Edit the file so the stored span is out of bounds -> span error.
        world_path.write_text("UPDATE x;", encoding="utf-8")
        with self.assertRaises(SpanError):
            query_explain(cfg, op_id)
        world_path.write_bytes(original)

        # Same-length edit: span is valid but source_changed is reported.
        edited = original.replace(b"first", b"FIRST")
        world_path.write_bytes(edited)
        edited_result = query_explain(cfg, op_id)
        self.assertTrue(edited_result["source_changed"])
        self.assertFalse(edited_result["source_file_sha256_match"])
        self.assertFalse(edited_result["statement_sha256_match"])
        self.assertEqual(edited_result["raw_source"], "UPDATE users SET name='FIRST' WHERE id=1")
        world_path.write_bytes(original)
        self.assertFalse(query_explain(cfg, op_id)["source_changed"])

        # Scope: an operation whose stored path escapes/excludes active root is rejected
        # before any file is opened.
        ops_path = cfg.generated_dir / "operations.jsonl"
        lines = ops_path.read_text(encoding="utf-8").splitlines()
        tampered = json.loads(lines[0])
        tampered["path"] = "sql/migrations/../old_migrations/secret.sql"
        lines[0] = canonical_json(tampered)
        ops_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        with self.assertRaises((ScopeError, StorageError)):
            query_explain(cfg, tampered["id"])
        # Nested path under active root is also rejected.
        tampered["path"] = "sql/migrations/nested/secret.sql"
        lines[0] = canonical_json(tampered)
        ops_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        with self.assertRaises((ScopeError, StorageError)):
            query_explain(cfg, tampered["id"])

    def test_query_pagination_bounds(self) -> None:
        cfg = self.write_fixture()
        with staged_fakes():
            build_index(cfg)

        page0 = query_list(cfg, limit=2, offset=0)
        self.assertEqual(page0["total"], 4)
        self.assertEqual(page0["count"], 2)
        self.assertTrue(page0["has_more"])
        page1 = query_list(cfg, limit=2, offset=2)
        self.assertEqual(page1["count"], 2)
        self.assertFalse(page1["has_more"])
        no_records = query_list(cfg, limit=0, offset=0)
        self.assertEqual(no_records["count"], 0)
        self.assertTrue(no_records["has_more"])
        beyond = query_list(cfg, limit=10, offset=100)
        self.assertEqual(beyond["count"], 0)
        self.assertFalse(beyond["has_more"])

        conflicts = query_conflicts(cfg, limit=1, offset=1)
        self.assertEqual(conflicts["total"], 2)
        self.assertEqual(conflicts["count"], 1)
        self.assertFalse(conflicts["has_more"])

        deps = query_dependencies(cfg, limit=1, offset=0)
        self.assertEqual(deps["total"], 3)
        self.assertEqual(deps["count"], 1)
        self.assertTrue(deps["has_more"])

        record = query_record(cfg, "world", "users", {"id": "1"}, limit=1, offset=1)
        self.assertEqual(record["lineage_total"], 2)
        self.assertEqual(len(record["lineage"]), 1)
        self.assertEqual(record["lineage"][0]["value"]["value"], "third")
        self.assertFalse(record["has_more"])


if __name__ == "__main__":
    unittest.main()
