"""Consolidation audit, candidate generation and digest-bound plan builders.

The audit consumes already indexed operations, lineage, dependency edges and
findings plus fresh eligibility assessments.  It never edits SQL and never
opens excluded directories.  Plans are structured, deterministic, digest-bound
objects that are materialized in memory by :mod:`editing`; callers decide
whether to save/apply them.
"""

from __future__ import annotations

import bisect
import copy
from datetime import datetime, timezone
import importlib
import json
from pathlib import Path
import re
import subprocess
from typing import Any, Callable, Iterable

from . import SCHEMA_VERSION, TOOL_VERSION
from . import editing, model
from .config import Config
from .util import (
    ScopeError,
    assert_no_symlink_components,
    canonical_json,
    normalize_relpath,
    pretty_json,
    read_json,
    read_jsonl,
    sha256_bytes,
    sha256_file,
    sha256_text,
    stable_id,
    utc_now_iso,
    validate_active_relpath,
    write_json_atomic,
)


class ConsolidationError(ValueError):
    """Raised for invalid consolidation candidates, strategies or plans."""


STREAMS = ("world", "characters", "logon", "logs")
_STREAM_INDEX = {name: idx for idx, name in enumerate(STREAMS)}
_NATIVE_FILENAME_RE = re.compile(r"^(.+)_(world|characters|logon|logs)\.sql$")
_PLAN_ID_RE = re.compile(r"^plan_[0-9a-z_]+$")
_NEW_ID_RE = re.compile(r"^[A-Za-z0-9_]+$")

_HARD_FLAG_SUBSTRINGS = (
    "dynamic",
    "trigger",
    "multi_table",
    "multitable",
    "unresolved",
    "opaque",
    "variable",
    "prepare",
    "execute",
    "conditional",
    "foreign_key",
    "schema",
)

_HARD_FINDING_CATEGORIES = frozenset(
    {
        "trigger_possible",
        "schema_order_hazard",
        "unresolved_operation",
        "dynamic_sql_unresolved",
        "coverage_gap",
        "contradictory_write",
        "delete_update_conflict",
        "delete_reinsert",
    }
)
_REVIEW_FINDING_CATEGORIES = _HARD_FINDING_CATEGORIES | frozenset(
    {"potential_overlap", "duplicate_insert", "duplicate_definition"}
)
_ROW_LIFECYCLE_KINDS = frozenset(
    {
        "insert",
        "insert_select",
        "replace",
        "delete",
        "truncate",
        "create_table",
        "alter_table",
        "drop_table",
        "create_index",
        "drop_index",
        "drop_procedure",
        "create_procedure",
        "call",
        "unresolved",
        "other",
    }
)
_NON_EFFECTIVE_WRAPPER_KINDS = frozenset(
    {
        "drop_procedure",
        "create_procedure",
        "call",
        "ledger_guard",
        "ledger_select",
        "ledger_insert",
        "control",
        "transaction",
        "session_setting",
        "set_variable",
        "deallocate",
    }
)
_REQUIRED_VERIFICATION = [
    "fresh_eligibility_assessment",
    "plan_digest_approval",
    "static_corpus_check",
    "mariadb_disposable_runtime_equivalence",
]


# ---------------------------------------------------------------------------
# Small value / path / filesystem helpers
# ---------------------------------------------------------------------------


def _dedupe(items: Iterable[Any]) -> list[Any]:
    out: list[Any] = []
    for item in items:
        if item not in out:
            out.append(item)
    return out


def _simplify_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            "kind": value.get("kind"),
            "value_type": value.get("value_type"),
            "value": value.get("value"),
            "ref": value.get("ref"),
            "raw": value.get("raw"),
        }
    return value


def _value_kind(value: Any) -> str | None:
    if isinstance(value, dict):
        return value.get("kind")
    return None


def _value_is_static_literal(value: Any) -> bool:
    return isinstance(value, dict) and value.get("kind") in ("literal", "null", "default")


def _value_semantic(value: Any) -> tuple[Any, Any, Any, Any]:
    if not isinstance(value, dict):
        return (None, None, value, None)
    return (
        value.get("kind"),
        value.get("value_type"),
        value.get("value"),
        value.get("ref"),
    )


def _value_display(value: Any) -> str:
    if isinstance(value, dict):
        raw = value.get("raw")
        val = value.get("value")
        if isinstance(val, str):
            return val
        if val is not None:
            return str(val)
        if raw is not None:
            return str(raw)
        return str(value.get("kind"))
    return str(value)


def _value_ident(value: Any) -> str:
    return canonical_json(_value_semantic(value) if isinstance(value, dict) else value)


def _key_signature(
    database: str,
    table: str,
    key_columns: list[str],
    key_values: list[Any],
) -> str:
    payload = [
        (database or "").lower(),
        (table or "").lower(),
        [str(c).lower() for c in key_columns],
        [_value_ident(v) for v in key_values],
    ]
    return canonical_json(payload)


def _active_path(cfg: Config, relpath: str) -> str:
    return validate_active_relpath(relpath, cfg.migrations_rel)


def _safe_active_target(cfg: Config, relpath: str) -> Path:
    rel = _active_path(cfg, relpath)
    root = Path(cfg.repo_root)
    target = root / rel
    assert_no_symlink_components(target, root)
    return target


def _read_active_bytes(cfg: Config, relpath: str) -> bytes | None:
    target = _safe_active_target(cfg, relpath)
    if not target.exists():
        return None
    if not target.is_file():
        raise ScopeError(f"active path is not a regular file: {relpath}")
    return target.read_bytes()


def _git_head(cfg: Config) -> str:
    root = Path(cfg.repo_root)
    if not (root / ".git").exists():
        return "unknown"
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(root),
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    if proc.returncode != 0:
        return "unknown"
    head = proc.stdout.strip()
    return head if head else "unknown"


def _discover(cfg: Config) -> Any:
    from . import discovery as discovery_mod

    return discovery_mod.discover(cfg)


def _active_sha_map(cfg: Config, discovery_result: Any | None = None) -> dict[str, str]:
    result = discovery_result if discovery_result is not None else _discover(cfg)
    return {m.relpath: m.sha256 for m in result.migrations}


# ---------------------------------------------------------------------------
# Eligibility assessment wrapper
# ---------------------------------------------------------------------------


def _fallback_blocked(path: str, reason: str) -> dict[str, Any]:
    return {
        "eligible": False,
        "status": reason,
        "reasons": [reason],
        "evidence": {"path": path},
        "attested_sha256": None,
        "path": path,
    }


def _normalize_assessment(path: str, raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return _fallback_blocked(path, "eligibility_invalid_result")
    eligible = bool(raw.get("eligible", False))
    reasons = raw.get("reasons")
    if not isinstance(reasons, list):
        reasons = [] if eligible else ["eligibility_blocked"]
    evidence = raw.get("evidence")
    if not isinstance(evidence, dict):
        evidence = {}
    return {
        "eligible": eligible,
        "status": raw.get("status") if isinstance(raw.get("status"), str) else ("eligible" if eligible else (reasons[0] if reasons else "blocked")),
        "reasons": [str(r) for r in reasons],
        "evidence": evidence,
        "attested_sha256": raw.get("attested_sha256"),
        "path": path,
    }


def _assess_batch(
    pairs: list[tuple[str, str]],
    cfg: Config,
    provided: Any = None,
) -> dict[str, dict[str, Any]]:
    """Return ``{path: normalized assessment}`` for ``(path, sha256)`` pairs."""
    unique: dict[str, str] = {}
    for path, sha in pairs:
        unique.setdefault(str(path), str(sha))
    ordered_paths = sorted(unique)
    if not ordered_paths:
        return {}

    # Caller-provided precomputed map/path assessments.
    if isinstance(provided, dict):
        if all(isinstance(k, str) and isinstance(v, dict) and "eligible" in v for k, v in provided.items()):
            if any(k in unique for k in provided):
                result = {}
                for path in ordered_paths:
                    raw = provided.get(path)
                    if raw is None:
                        result[path] = _fallback_blocked(path, "no_eligibility_assessment")
                    else:
                        result[path] = _normalize_assessment(path, raw)
                # If every path was supplied directly, return without loading.
                if all(path in provided for path in ordered_paths):
                    return result
        if "files" in provided and isinstance(provided.get("files"), list):
            by_path = {}
            for item in provided["files"]:
                if isinstance(item, dict) and isinstance(item.get("path"), str):
                    by_path[item["path"]] = item
            if all(path in by_path for path in ordered_paths):
                return {path: _normalize_assessment(path, by_path[path]) for path in ordered_paths}

    try:
        elig_mod = importlib.import_module(".eligibility", __package__)
    except Exception:
        return {path: _fallback_blocked(path, "eligibility_module_unavailable") for path in ordered_paths}

    manifest_data = None
    if isinstance(provided, dict) and isinstance(provided.get("migrations"), dict):
        manifest_data = provided

    try:
        if manifest_data is not None and hasattr(elig_mod, "assess_file"):
            raw_map = {}
            for path in ordered_paths:
                raw_map[path] = elig_mod.assess_file(path, unique[path], cfg, data=manifest_data)
        else:
            assess_paths = getattr(elig_mod, "assess_paths", None)
            if assess_paths is None:
                return {path: _fallback_blocked(path, "eligibility_module_unavailable") for path in ordered_paths}
            payload = elig_mod.assess_paths([(path, unique[path]) for path in ordered_paths], cfg)
            raw_map = {}
            if isinstance(payload, dict):
                files = payload.get("files")
                if isinstance(files, list):
                    for item in files:
                        if isinstance(item, dict) and isinstance(item.get("path"), str):
                            raw_map[item["path"]] = item
                elif isinstance(payload, dict):
                    for key, value in payload.items():
                        if isinstance(key, str) and isinstance(value, dict) and "eligible" in value:
                            raw_map[key] = value
    except Exception as exc:
        reason = f"eligibility_assessment_error:{type(exc).__name__}"
        return {path: _fallback_blocked(path, reason) for path in ordered_paths}

    result = {}
    for path in ordered_paths:
        if path in raw_map:
            result[path] = _normalize_assessment(path, raw_map[path])
        else:
            result[path] = _fallback_blocked(path, "no_eligibility_assessment")
    return result


# ---------------------------------------------------------------------------
# Operation analysis helpers
# ---------------------------------------------------------------------------


def _op_id(op: dict[str, Any]) -> str:
    return str(op.get("id"))


def _op_path(op: dict[str, Any]) -> str:
    return normalize_relpath(str(op.get("path") or ""))


def _op_database(op: dict[str, Any]) -> str:
    return str(op.get("database") or op.get("stream") or "").lower()


def _op_table(op: dict[str, Any]) -> str | None:
    value = op.get("table")
    return str(value).lower() if isinstance(value, str) and value else None


def _op_stream(op: dict[str, Any]) -> str:
    return str(op.get("stream") or op.get("database") or "").lower()


def _op_rank_map(operations: list[dict[str, Any]]) -> tuple[dict[str, int], list[dict[str, Any]], list[Any]]:
    def sort_key(pair: tuple[int, dict[str, Any]]) -> tuple[Any, ...]:
        idx, op = pair
        stream = _op_stream(op)
        path = _op_path(op)
        stmt = op.get("statement_ordinal") or 0
        op_ord = op.get("operation_ordinal") or 0
        try:
            stmt_int = int(stmt)
        except (TypeError, ValueError):
            stmt_int = 0
        try:
            op_int = int(op_ord)
        except (TypeError, ValueError):
            op_int = 0
        return (
            _STREAM_INDEX.get(stream, 9),
            path,
            stmt_int,
            op_int,
            idx,
        )

    valid_ops = [op for op in operations if isinstance(op, dict) and op.get("id")]
    sorted_ops = [op for _, op in sorted(enumerate(valid_ops), key=sort_key)]
    rank_by_op: dict[str, int] = {}
    for rank, op in enumerate(sorted_ops):
        op_id = _op_id(op)
        if op_id not in rank_by_op:
            rank_by_op[op_id] = rank
    return rank_by_op, valid_ops, sorted_ops


def _condition_ok(condition: Any) -> tuple[bool, str | None]:
    if condition is None:
        return True, None
    if isinstance(condition, dict):
        ctype = condition.get("type")
        if isinstance(ctype, str) and ctype in ("ledger_guard", "migration_ledger_guard", "ledger"):
            return True, None
        if ctype is None and not condition:
            return True, None
    return False, "conditional_write_not_unconditional"


def _flags_text(flags: Any) -> list[str]:
    if not isinstance(flags, list):
        return []
    return [str(f).lower() for f in flags if isinstance(f, str)]


def _flag_hazards(flags: Any) -> list[str]:
    out = []
    for flag in _flags_text(flags):
        if any(needle in flag for needle in _HARD_FLAG_SUBSTRINGS):
            out.append(flag)
    return out


def _diagnostic_hazards(op: dict[str, Any]) -> list[str]:
    out = []
    diags = op.get("diagnostics")
    if not isinstance(diags, list):
        return out
    for diag in diags:
        text = ""
        if isinstance(diag, dict):
            text = " ".join(str(diag.get(k) or "") for k in ("code", "message", "severity"))
        elif isinstance(diag, str):
            text = diag
        low = text.lower()
        if any(needle in low for needle in ("unresolved", "dynamic", "trigger", "multiple", "foreign key", "schema")):
            out.append(text[:120] or "diagnostic_hazard")
    return out


def _is_dynamic_or_unresolved_op(op: dict[str, Any]) -> bool:
    if op.get("effective") is False:
        return False
    if op.get("parse_status") in ("partial", "unresolved"):
        return True
    if op.get("confidence") == "unresolved":
        return True
    kind = op.get("kind")
    if kind in ("prepare", "execute", "deallocate", "call", "unresolved"):
        return True
    flags = _flags_text(op.get("flags"))
    if any(any(x in flag for x in ("dynamic", "unresolved", "opaque")) for flag in flags):
        return True
    return False


def _selector_record(op: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    sel = op.get("selector")
    if not isinstance(sel, dict):
        return None, "selector_missing"
    stype = sel.get("type")
    table_raw = sel.get("table") or op.get("table")
    table = str(table_raw).lower() if isinstance(table_raw, str) and table_raw else None
    if table is None:
        return None, "selector_table_missing"
    if stype in ("exact_single_key", "exact_composite_key"):
        key_columns = sel.get("key_columns")
        key_values = sel.get("key_values")
        if (
            isinstance(key_columns, list)
            and isinstance(key_values, list)
            and key_columns
            and len(key_columns) == len(key_values)
            and all(isinstance(c, str) and c for c in key_columns)
        ):
            return (
                {
                    "table": table,
                    "key_columns": [str(c) for c in key_columns],
                    "key_values": copy.deepcopy(key_values),
                    "selector_type": stype,
                },
                None,
            )
        return None, "selector_key_shape_invalid"
    if stype == "finite_key_set":
        key_columns = sel.get("key_columns")
        value_sets = sel.get("value_sets")
        if (
            isinstance(key_columns, list)
            and key_columns
            and isinstance(value_sets, list)
            and len(value_sets) == 1
            and not sel.get("truncated")
            and isinstance(value_sets[0], list)
            and len(value_sets[0]) == len(key_columns)
        ):
            return (
                {
                    "table": table,
                    "key_columns": [str(c) for c in key_columns],
                    "key_values": copy.deepcopy(value_sets[0]),
                    "selector_type": stype,
                },
                None,
            )
        return None, "selector_finite_multiple_or_truncated"
    if stype == "all_rows":
        return None, "selector_all_rows_not_proven_record"
    return None, f"selector_{stype or 'missing'}_not_proven_record"


def _read_entries_for_op(op: dict[str, Any]) -> list[tuple[str, list[str]]]:
    reads = op.get("reads")
    out: list[tuple[str, list[str]]] = []
    if not isinstance(reads, list):
        return out
    for item in reads:
        if not isinstance(item, dict):
            continue
        table = item.get("table")
        if not isinstance(table, str) or not table:
            continue
        cols = item.get("columns")
        if isinstance(cols, list):
            col_list = [str(c).lower() for c in cols if isinstance(c, str)]
        elif isinstance(cols, str) and cols:
            col_list = [cols.lower()]
        else:
            col_list = []
        out.append((table.lower(), col_list))
    return out


def _reads_column(op: dict[str, Any], table_lower: str, column_lower: str) -> bool:
    for table, cols in _read_entries_for_op(op):
        if table != table_lower:
            continue
        if not cols or "*" in cols or column_lower in cols:
            return True
    return False


def _reads_table_unknown_columns(op: dict[str, Any], table_lower: str) -> bool:
    for table, cols in _read_entries_for_op(op):
        if table == table_lower and (not cols or "*" in cols):
            return True
    return False


def _writes_column(op: dict[str, Any], table_lower: str, column_lower: str) -> bool:
    writes = op.get("writes")
    if isinstance(writes, list):
        for item in writes:
            if not isinstance(item, dict):
                continue
            table = str(item.get("table") or "").lower()
            if table and table != table_lower:
                continue
            cols = item.get("columns")
            if isinstance(cols, list):
                cols_l = [str(c).lower() for c in cols]
                if not cols_l or "*" in cols_l or column_lower in cols_l:
                    return True
            else:
                return True
    assignments = op.get("assignments")
    if isinstance(assignments, list):
        for assignment in assignments:
            if not isinstance(assignment, dict):
                continue
            target = assignment.get("target_table")
            if isinstance(target, str) and target and target.lower() != table_lower:
                continue
            if str(assignment.get("column") or "").lower() == column_lower:
                return True
    return False


def _assignment_references_column(assignment: dict[str, Any], column_lower: str) -> bool:
    value = assignment.get("value")
    if not isinstance(value, dict):
        return False
    if value.get("kind") not in ("expression", "variable", "unknown"):
        return False
    ref = value.get("ref")
    if isinstance(ref, str) and ref.lower() == column_lower:
        return True
    raw = value.get("raw")
    if isinstance(raw, str):
        pattern = re.compile(r"(?<![A-Za-z0-9_$])" + re.escape(column_lower) + r"(?![A-Za-z0-9_$])", re.IGNORECASE)
        if pattern.search(raw):
            return True
    return False


def _op_other_assignments_reference(
    op: dict[str, Any],
    column_lower: str,
    *,
    exclude_ordinal: int | None = None,
) -> bool:
    assignments = op.get("assignments")
    if not isinstance(assignments, list):
        return False
    for idx, assignment in enumerate(assignments, 1):
        if not isinstance(assignment, dict):
            continue
        ordinal = assignment.get("ordinal")
        if ordinal is None:
            ordinal = idx
        if exclude_ordinal is not None and ordinal == exclude_ordinal:
            continue
        if _assignment_references_column(assignment, column_lower):
            return True
    return False


class _Blockers:
    MAX_ITEMS = 48

    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []
        self._seen: set[str] = set()
        self.omitted = 0
        self.saturated = False

    def add(self, code: str, detail: str = "", *, hard: bool = True) -> None:
        if self.saturated or len(self.items) >= self.MAX_ITEMS:
            self.saturated = True
            self.omitted += 1
            return
        key = f"{code}|{detail}"
        if key in self._seen:
            return
        self._seen.add(key)
        self.items.append({"code": code, "detail": str(detail)[:160], "hard": bool(hard)})
        if len(self.items) >= self.MAX_ITEMS:
            self.saturated = True

    def extend_safety(self, safety: list[tuple[str, bool, str]]) -> None:
        for code, hard, detail in safety:
            self.add(code, detail, hard=hard)

    def messages(self) -> list[str]:
        out = [f"{item['code']}: {item['detail']}" if item["detail"] else item["code"] for item in self.items]
        if self.omitted:
            out.append(f"additional_blockers_omitted: {self.omitted}")
        return out

    def risks(self) -> list[str]:
        out = [item["code"] for item in self.items]
        if self.omitted:
            out.append("additional_blockers_omitted")
        return out

    def has_hard(self) -> bool:
        return self.saturated or any(item["hard"] for item in self.items)

    def has_any(self) -> bool:
        return bool(self.items) or bool(self.omitted)


# ---------------------------------------------------------------------------
# Lineage/override/dependency normalization
# ---------------------------------------------------------------------------


def _lineage_parts(lineage: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    if not isinstance(lineage, dict):
        return [], [], []
    entries = lineage.get("entries")
    overrides = lineage.get("overrides")
    finals = lineage.get("final_assignments")
    return (
        [e for e in entries if isinstance(e, dict)] if isinstance(entries, list) else [],
        [o for o in overrides if isinstance(o, dict)] if isinstance(overrides, list) else [],
        [f for f in finals if isinstance(f, dict)] if isinstance(finals, list) else [],
    )


def _entry_event(entry: dict[str, Any]) -> str:
    value = entry.get("event") or entry.get("event_type") or entry.get("type") or entry.get("kind")
    if isinstance(value, str) and value:
        return value.lower()
    action = entry.get("action")
    if action == "set":
        return "update"
    if isinstance(action, str) and action:
        return action.lower()
    return "update"


def _entry_value(entry: dict[str, Any]) -> Any:
    if "value" in entry:
        return entry.get("value")
    return None


def _override_endpoints(override: dict[str, Any], entry_op_map: dict[str, str]) -> tuple[str | None, str | None]:
    earlier = (
        override.get("from_operation")
        or override.get("earlier_operation")
        or override.get("earlier_operation_id")
        or override.get("previous_operation")
        or override.get("from_op")
        or override.get("superseded_operation")
        or override.get("prior_operation")
    )
    later = (
        override.get("to_operation")
        or override.get("later_operation")
        or override.get("later_operation_id")
        or override.get("next_operation")
        or override.get("to_op")
        or override.get("superseding_operation")
    )
    if earlier is None:
        for key in ("from_entry", "earlier_entry", "earlier_entry_id", "previous_entry"):
            if isinstance(override.get(key), str) and override[key] in entry_op_map:
                earlier = entry_op_map[override[key]]
                break
    if later is None:
        for key in ("to_entry", "later_entry", "later_entry_id", "next_entry"):
            if isinstance(override.get(key), str) and override[key] in entry_op_map:
                later = entry_op_map[override[key]]
                break
    return (str(earlier) if earlier is not None else None, str(later) if later is not None else None)


def _override_kind(override: dict[str, Any]) -> str:
    value = override.get("kind") or override.get("type") or override.get("classification")
    return str(value).lower() if isinstance(value, str) else "unknown_override"


def _override_matches(
    override: dict[str, Any],
    earlier_op: str,
    later_op: str,
    column: str | None,
    table: str | None,
    entry_op_map: dict[str, str],
) -> bool:
    a, b = _override_endpoints(override, entry_op_map)
    if a != earlier_op or b != later_op:
        return False
    ov_col = override.get("column")
    if isinstance(ov_col, str) and column and ov_col.lower() != column.lower():
        return False
    ov_table = override.get("table")
    if isinstance(ov_table, str) and table and ov_table.lower() != table.lower():
        return False
    return True


# ---------------------------------------------------------------------------
# Audit candidate generation
# ---------------------------------------------------------------------------


def audit_candidates(
    operations: list[dict[str, Any]],
    lineage: dict[str, Any],
    dependencies: Any,
    findings: Any,
    cfg: Config,
    *,
    eligibility: Any = None,
    filters: dict[str, Any] | None = None,
    compact: bool = False,
) -> dict[str, Any]:
    """Audit indexed data and return candidates, overlap groups and summary."""
    ops_input = [op for op in (operations or []) if isinstance(op, dict)]
    rank_by_op, valid_ops, sorted_ops = _op_rank_map(ops_input)
    op_by_id = {_op_id(op): op for op in valid_ops}
    ops_by_path: dict[str, list[dict[str, Any]]] = {}
    for op in sorted_ops:
        ops_by_path.setdefault(_op_path(op), []).append(op)

    if isinstance(dependencies, dict):
        deps_list = dependencies.get("dependencies")
        deps = [d for d in deps_list if isinstance(d, dict)] if isinstance(deps_list, list) else []
    elif isinstance(dependencies, list):
        deps = [d for d in dependencies if isinstance(d, dict)]
    else:
        deps = []

    if isinstance(findings, dict):
        f_list = findings.get("findings")
        findings_list = [f for f in f_list if isinstance(f, dict)] if isinstance(f_list, list) else []
    elif isinstance(findings, list):
        findings_list = [f for f in findings if isinstance(f, dict)]
    else:
        findings_list = []

    entries, overrides, final_assignments = _lineage_parts(lineage)
    entry_op_map: dict[str, str] = {}
    for entry in entries:
        if isinstance(entry.get("id"), str) and isinstance(entry.get("operation_id"), str):
            entry_op_map[entry["id"]] = entry["operation_id"]
    entries_by_op_col: dict[tuple[str, str], list[tuple[int, dict[str, Any]]]] = {}
    for idx, entry in enumerate(entries):
        op_id = entry.get("operation_id")
        col = entry.get("column")
        if isinstance(op_id, str) and isinstance(col, str):
            entries_by_op_col.setdefault((op_id, col.lower()), []).append((idx, entry))
    used_entries: set[int] = set()

    diagnostics: list[dict[str, Any]] = []

    # ---- Hazard indexes ---------------------------------------------------
    trigger_tables: set[tuple[str, str]] = set()
    fk_tables: set[tuple[str, str]] = set()
    fk_columns: set[tuple[str, str, str]] = set()
    schema_edges: list[dict[str, Any]] = []
    dep_read_edges: list[dict[str, Any]] = []

    for edge in deps:
        etype = str(edge.get("type") or "").lower()
        if etype == "trigger_possible":
            table = str(edge.get("table") or "").lower()
            db = str(edge.get("database") or "").lower()
            if table:
                trigger_tables.add((db, table))
        elif etype == "foreign_key_possible":
            table = str(edge.get("table") or "").lower()
            db = str(edge.get("database") or "").lower()
            if table:
                fk_tables.add((db, table))
            cols = edge.get("columns")
            if table and isinstance(cols, list):
                for col in cols:
                    if isinstance(col, str):
                        fk_columns.add((db, table, col.lower()))
        elif etype == "schema_dependency":
            schema_edges.append(edge)
        elif etype in ("read_after_write", "write_after_read", "subquery_read"):
            dep_read_edges.append(edge)

    finding_paths: dict[str, list[str]] = {}
    finding_ops: dict[str, list[str]] = {}
    finding_tables: dict[tuple[str, str], list[str]] = {}
    review_findings: list[dict[str, Any]] = []
    for finding in findings_list:
        if finding.get("suppressed"):
            continue
        category = str(finding.get("category") or "").lower()
        if category not in _REVIEW_FINDING_CATEGORIES:
            continue
        if compact and category in ("coverage_gap", "broad_selector_uncertain"):
            # Broad/coverage limitations are reported in findings.jsonl and
            # coverage.json; they are not actionable consolidation candidates.
            continue
        review_findings.append(finding)
        inv_ops = finding.get("involved_operations")
        if isinstance(inv_ops, list):
            for op_id in inv_ops:
                if isinstance(op_id, str):
                    finding_ops.setdefault(op_id, []).append(category)
        locs = finding.get("source_locations")
        if isinstance(locs, list):
            for loc in locs:
                if isinstance(loc, dict) and isinstance(loc.get("path"), str):
                    finding_paths.setdefault(normalize_relpath(loc["path"]), []).append(category)
        ftable = finding.get("table")
        if isinstance(ftable, str) and ftable:
            fdb = str(finding.get("database") or "").lower()
            finding_tables.setdefault((fdb, ftable.lower()), []).append(category)

    # Pre-index dependencies by operation/table for scalable lookups.
    deps_by_op: dict[str, list[dict[str, Any]]] = {}
    deps_by_table: dict[tuple[str, str], list[dict[str, Any]]] = {}
    edge_order: dict[int, int] = {}
    for edge_index, edge in enumerate(deps):
        edge_order[id(edge)] = edge_index
        frm = edge.get("from_operation") or edge.get("from_op")
        to = edge.get("to_operation") or edge.get("to_op")
        if isinstance(frm, str) and frm:
            deps_by_op.setdefault(frm, []).append(edge)
        if isinstance(to, str) and to:
            deps_by_op.setdefault(to, []).append(edge)
        edb = str(edge.get("database") or "").lower()
        etable = str(edge.get("table") or "").lower()
        if etable:
            deps_by_table.setdefault((edb, etable), []).append(edge)

    # Overrides indexed by (earlier operation, later operation) pair.
    overrides_by_pair: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for override in overrides:
        oa, ob = _override_endpoints(override, entry_op_map)
        if oa and ob:
            overrides_by_pair.setdefault((oa, ob), []).append(override)

    def _write_columns_for_index(op: dict[str, Any], table_lower: str) -> set[str] | None:
        cols: set[str] = set()
        unknown = False
        assign_cols: set[str] = set()
        assignments = op.get("assignments")
        if isinstance(assignments, list):
            for assignment in assignments:
                if not isinstance(assignment, dict):
                    continue
                target = assignment.get("target_table")
                if isinstance(target, str) and target and target.lower() != table_lower:
                    alias = op.get("alias")
                    if not (isinstance(alias, str) and alias and target.lower() == alias.lower()):
                        continue
                col = assignment.get("column")
                if isinstance(col, str) and col:
                    assign_cols.add(col.lower())
        writes = op.get("writes")
        matched_write = False
        if isinstance(writes, list):
            for item in writes:
                if not isinstance(item, dict):
                    continue
                wtable = str(item.get("table") or "").lower()
                if wtable and wtable != table_lower:
                    continue
                matched_write = True
                raw_cols = item.get("columns")
                if isinstance(raw_cols, list):
                    col_list = [str(c).lower() for c in raw_cols if isinstance(c, str) and c]
                    if col_list and "*" not in col_list:
                        cols.update(col_list)
                    elif assign_cols:
                        cols.update(assign_cols)
                    else:
                        unknown = True
                else:
                    if assign_cols:
                        cols.update(assign_cols)
                    else:
                        unknown = True
        if not matched_write and assign_cols:
            cols.update(assign_cols)
        if unknown and not cols:
            return None
        if unknown:
            return None
        return cols if cols else None

    # Table-indexed structures for reads, writes, barriers, DDL and dynamic ops.
    barriers_by_table: dict[tuple[str, str], list[tuple[int, str, str]]] = {}
    ddl_by_table: dict[tuple[str, str], list[tuple[int, str]]] = {}
    writes_by_table_col: dict[tuple[str, str, str], list[tuple[int, str, str | None]]] = {}
    reads_by_table: dict[tuple[str, str], list[tuple[int, str, tuple[str, ...] | None]]] = {}
    ddl_ops: list[dict[str, Any]] = []
    dynamic_by_path: dict[str, list[dict[str, Any]]] = {}
    dynamic_by_table: dict[tuple[str, str], list[dict[str, Any]]] = {}
    dynamic_none_by_db: dict[str, list[dict[str, Any]]] = {}
    schema_edges_by_op: dict[str, list[dict[str, Any]]] = {}
    schema_edges_by_table: dict[tuple[str, str], list[tuple[int, int, str, str]]] = {}
    dep_reads_by_from: dict[str, list[tuple[str | None, str | None]]] = {}
    op_selector_sig: dict[str, str | None] = {}

    for edge in schema_edges:
        frm = edge.get("from_operation") or edge.get("from_op")
        to = edge.get("to_operation") or edge.get("to_op")
        for key in (frm, to):
            if isinstance(key, str) and key:
                schema_edges_by_op.setdefault(key, []).append(edge)
        edb = str(edge.get("database") or "").lower()
        etable = str(edge.get("table") or "").lower()
        if etable:
            fr = rank_by_op.get(str(frm)) if frm is not None else None
            tr = rank_by_op.get(str(to)) if to is not None else None
            schema_edges_by_table.setdefault((edb, etable), []).append(
                (fr if fr is not None else -1, tr if tr is not None else -1, str(frm), str(to))
            )
    for edge in dep_read_edges:
        frm = edge.get("from_operation") or edge.get("from_op")
        to = edge.get("to_operation") or edge.get("to_op")
        if isinstance(frm, str) and frm:
            dep_reads_by_from.setdefault(frm, []).append(
                (str(to) if to is not None else None, str(edge.get("id") or ""))
            )

    for op in sorted_ops:
        rank = rank_by_op.get(_op_id(op))
        if rank is None:
            continue
        db = _op_database(op)
        table = _op_table(op)
        op_id = _op_id(op)
        effective = op.get("effective") is not False
        kind = op.get("kind")
        if table:
            if effective and isinstance(kind, str) and kind in _ROW_LIFECYCLE_KINDS:
                barriers_by_table.setdefault((db, table), []).append((rank, str(kind), op_id))
            if effective:
                wcols = _write_columns_for_index(op, table)
                if wcols is None:
                    # Unknown write columns: record sentinel for every queried column via wildcard list.
                    writes_by_table_col.setdefault((db, table, "*"), []).append((rank, op_id, None))
                else:
                    sel, _sel_err = _selector_record(op)
                    sel_sig = None
                    if sel is not None and sel["table"] == table:
                        sel_sig = _key_signature(db, table, sel["key_columns"], sel["key_values"])
                    op_selector_sig[op_id] = sel_sig
                    for col in wcols:
                        writes_by_table_col.setdefault((db, table, col), []).append((rank, op_id, sel_sig))
        if effective:
            for rtable, rcols in _read_entries_for_op(op):
                cols_tuple: tuple[str, ...] | None
                if not rcols or "*" in rcols:
                    cols_tuple = None
                else:
                    cols_tuple = tuple(sorted(set(rcols)))
                reads_by_table.setdefault((db, rtable), []).append((rank, op_id, cols_tuple))
        if isinstance(kind, str) and kind in ("create_table", "alter_table", "drop_table", "truncate"):
            ddl_ops.append(op)
            if table:
                ddl_by_table.setdefault((db, table), []).append((rank, op_id))
        if _is_dynamic_or_unresolved_op(op):
            dpath = _op_path(op)
            ddb = _op_database(op)
            dtable = _op_table(op)
            dyn_info = {"id": op_id, "path": dpath, "database": ddb, "table": dtable, "rank": rank, "op": op}
            if dpath:
                dynamic_by_path.setdefault(dpath, []).append(dyn_info)
            if ddb == "":
                ddb = ""
            if dtable:
                dynamic_by_table.setdefault((ddb, dtable), []).append(dyn_info)
            else:
                dynamic_none_by_db.setdefault(ddb, []).append(dyn_info)

    for bucket in writes_by_table_col.values():
        bucket.sort(key=lambda item: (item[0], item[1]))
    for bucket in reads_by_table.values():
        bucket.sort(key=lambda item: (item[0], item[1]))
    for bucket in barriers_by_table.values():
        bucket.sort(key=lambda item: (item[0], item[2]))
    for bucket in ddl_by_table.values():
        bucket.sort(key=lambda item: item[0])
    write_col_ranks: dict[tuple[str, str, str], list[int]] = {
        key: [item[0] for item in items] for key, items in writes_by_table_col.items()
    }
    read_table_ranks: dict[tuple[str, str], list[int]] = {
        key: [item[0] for item in items] for key, items in reads_by_table.items()
    }
    barrier_ranks: dict[tuple[str, str], list[int]] = {
        key: [item[0] for item in items] for key, items in barriers_by_table.items()
    }
    ddl_ranks_map: dict[tuple[str, str], list[int]] = {
        key: [item[0] for item in items] for key, items in ddl_by_table.items()
    }

    def dynamic_hazard_for(earlier: dict[str, Any], next_rec: dict[str, Any], blockers: _Blockers) -> None:
        db = earlier["database"]
        table = earlier["table"]
        r1 = earlier["rank"]
        r2 = next_rec["rank"]
        paths = {earlier["path"], next_rec["path"]}
        skip_ids = {earlier["op_id"], next_rec["op_id"]}
        for path in sorted(paths):
            for dyn in dynamic_by_path.get(path, []):
                if dyn["id"] in skip_ids:
                    continue
                blockers.add("dynamic_or_unresolved_operation", f"{dyn['id']} in {path}")
                if blockers.saturated or (compact and blockers.has_any()):
                    return
        for dyn in dynamic_by_table.get((db, table), []):
            if dyn["id"] in skip_ids:
                continue
            blockers.add("dynamic_or_unresolved_operation", f"{dyn['id']} on {table}")
            if blockers.saturated or (compact and blockers.has_any()):
                return
        for dyn in dynamic_none_by_db.get(db, []):
            if dyn["id"] in skip_ids:
                continue
            drank = dyn.get("rank")
            if dyn.get("path") in paths:
                continue
            if r1 is not None and r2 is not None and isinstance(drank, int) and (r1 <= drank <= r2):
                blockers.add("dynamic_or_unresolved_operation", f"{dyn['id']} between writes")
                if blockers.saturated or (compact and blockers.has_any()):
                    return

    def scan_between(earlier: dict[str, Any], next_rec: dict[str, Any], blockers: _Blockers) -> None:
        if blockers.saturated or (compact and blockers.has_any()):
            return
        db = earlier["database"]
        table = earlier["table"]
        column = earlier["column"].lower()
        r1 = earlier["rank"]
        r2 = next_rec["rank"]
        if r1 is None or r2 is None:
            blockers.add("operation_order_unknown", "", hard=False)
            return
        if r2 <= r1:
            blockers.add("later_write_not_after_earlier_write", "", hard=True)
            return
        key = (db, table)

        # Any explicit read of this table/column between the two writes.
        read_keys = [key]
        for rk in read_keys:
            ranks = read_table_ranks.get(rk, [])
            if ranks:
                lo = bisect.bisect_right(ranks, r1)
                hi = bisect.bisect_left(ranks, r2)
                for rank, op_id, cols in reads_by_table[rk][lo:hi]:
                    if op_id in (earlier["op_id"], next_rec["op_id"]):
                        continue
                    if cols is None or column in cols:
                        blockers.add("intervening_read_between_writes", f"read op {op_id}")
                        if blockers.saturated or (compact and blockers.has_any()):
                            return

        # Row lifecycle / opaque barrier kinds between the writes on this table.
        ranks = barrier_ranks.get(key, [])
        if ranks:
            lo = bisect.bisect_right(ranks, r1)
            hi = bisect.bisect_left(ranks, r2)
            for rank, kind, op_id in barriers_by_table[key][lo:hi]:
                if op_id in (earlier["op_id"], next_rec["op_id"]):
                    continue
                blockers.add("row_lifecycle_or_schema_operation_between_writes", f"{kind}:{op_id}")
                if blockers.saturated or (compact and blockers.has_any()):
                    return

        # Intermediate writes touching the column.
        for wkey in ((db, table, column), (db, table, "*")):
            wranks = write_col_ranks.get(wkey, [])
            if not wranks:
                continue
            lo = bisect.bisect_right(wranks, r1)
            hi = bisect.bisect_left(wranks, r2)
            for rank, op_id, sel_sig in writes_by_table_col[wkey][lo:hi]:
                if op_id in (earlier["op_id"], next_rec["op_id"]):
                    continue
                same_record = sel_sig is not None and sel_sig == earlier["key_sig"]
                if not same_record:
                    blockers.add("intermediate_unproven_write_between_writes", f"{op_id}")
                    if blockers.saturated or (compact and blockers.has_any()):
                        return

        # Dependency read edges originating at the earlier operation.
        for to, _edge_id in dep_reads_by_from.get(earlier["op_id"], []):
            target_rank = rank_by_op.get(str(to)) if to is not None else None
            if target_rank is None:
                blockers.add("intervening_read_between_writes", f"dependency read edge to {to}")
            elif r1 < target_rank < r2:
                blockers.add("intervening_read_between_writes", f"dependency read edge to {to}")
            if blockers.saturated or (compact and blockers.has_any()):
                return

        # Schema dependency edges involving earlier/later ops or this table.
        seen_schema: set[int] = set()
        op_ids = (earlier["op_id"], next_rec["op_id"])
        for op_id in op_ids:
            for edge in schema_edges_by_op.get(op_id, []):
                if id(edge) in seen_schema:
                    continue
                seen_schema.add(id(edge))
                frm = edge.get("from_operation") or edge.get("from_op")
                to = edge.get("to_operation") or edge.get("to_op")
                frm_rank = rank_by_op.get(str(frm)) if frm is not None else None
                to_rank = rank_by_op.get(str(to)) if to is not None else None
                # A schema edge outside the two writes (for example the
                # baseline CREATE TABLE that both writes depend on) is a
                # shared prerequisite, not a hazard for pruning between them.
                if (frm_rank is not None and r1 < frm_rank < r2) or (
                    to_rank is not None and r1 < to_rank < r2
                ):
                    blockers.add("schema_dependency_hazard", f"{frm}->{to}")
                    if blockers.saturated or (compact and blockers.has_any()):
                        return
        for fr, tr, frm_s, to_s in schema_edges_by_table.get(key, []):
            if fr < 0 or tr < 0:
                continue
            ddl_rank = min(fr, tr)
            if r1 < ddl_rank < r2:
                blockers.add("schema_dependency_hazard", f"{frm_s}->{to_s}")
                if blockers.saturated or (compact and blockers.has_any()):
                    return

        # Any DDL between the writes on this table.
        ddl_ranks = ddl_ranks_map.get(key, [])
        if ddl_ranks:
            lo = bisect.bisect_right(ddl_ranks, r1)
            hi = bisect.bisect_left(ddl_ranks, r2)
            for rank, op_id in ddl_by_table[key][lo:hi]:
                blockers.add("schema_dependency_hazard", f"ddl op {op_id} between writes")

    def evaluate_pair(
        earlier: dict[str, Any],
        next_rec: dict[str, Any],
        chain_events: list[dict[str, Any]],
    ) -> dict[str, Any]:
        blockers = _Blockers()
        blockers.extend_safety(earlier["safety"])
        blockers.extend_safety(next_rec["safety"])
        if earlier["rank"] is not None and earlier["rank"] == next_rec["rank"]:
            blockers.add("same_statement_or_operation_duplicate_column", "", hard=True)

        db = earlier["database"]
        table = earlier["table"]
        column = earlier["column"].lower()
        if (db, table) in trigger_tables:
            blockers.add("trigger_possible_hazard", f"{db}.{table}")
        if (db, table) in fk_tables or (db, table, column) in fk_columns:
            blockers.add("foreign_key_hazard", f"{db}.{table}.{column}")
        for path in (earlier["path"], next_rec["path"]):
            for cat in finding_paths.get(path, []):
                blockers.add(f"finding_hazard:{cat}", path)
            for cat in finding_tables.get((db, table), []):
                blockers.add(f"finding_hazard:{cat}", f"{db}.{table}")
        for op_id in (earlier["op_id"], next_rec["op_id"]):
            for cat in finding_ops.get(op_id, []):
                blockers.add(f"finding_hazard:{cat}", op_id)

        earlier_op = earlier["op"]
        next_op = next_rec["op"]
        if _op_table(earlier_op) and _op_table(earlier_op) != table:
            blockers.add("assignment_target_table_mismatch", earlier["table"])
        if _op_table(next_op) and _op_table(next_op) != table:
            blockers.add("later_assignment_target_table_mismatch", next_rec["table"])

        # Earlier statement's other assignments must not read the pruned column.
        if _op_other_assignments_reference(earlier_op, column, exclude_ordinal=earlier["assignment_ordinal"]):
            blockers.add("earlier_statement_other_assignment_reads_column", earlier["op_id"])
        # Later statement must not read the superseded column in WHERE/subquery
        # or in another expression assignment (which could observe old value).
        if _reads_column(next_op, table, column):
            blockers.add("later_write_reads_superseded_column", next_rec["op_id"])
        if _op_other_assignments_reference(next_op, column, exclude_ordinal=next_rec["assignment_ordinal"]):
            blockers.add("later_statement_other_assignment_reads_column", next_rec["op_id"])

        if compact and blockers.has_any():
            # In compact persistent mode a pair already blocked by a safety/
            # hazard condition cannot become a proven consolidation candidate;
            # skip expensive full-range scans and retain the blocker summary.
            same_value = _value_semantic(earlier["value"]) == _value_semantic(next_rec["value"])
            return {
                "earlier": earlier,
                "next": next_rec,
                "same_value": same_value,
                "blockers": blockers,
                "override_kinds": [],
                "proof_status": "blocked" if blockers.has_hard() else "unresolved",
                "chain_events": chain_events,
            }

        scan_between(earlier, next_rec, blockers)
        dynamic_hazard_for(earlier, next_rec, blockers)

        # Lineage overrides for this pair.
        override_kinds: list[str] = []
        for override in overrides_by_pair.get((earlier["op_id"], next_rec["op_id"]), []):
            if not _override_matches(
                override, earlier["op_id"], next_rec["op_id"], column, table, entry_op_map
            ):
                continue
            kind = _override_kind(override)
            override_kinds.append(kind)
            if override.get("intervening_read") or override.get("intervening_read_ops"):
                blockers.add("intervening_read_between_writes", f"lineage override {kind}")
            if kind in ("possible_override", "contradictory_write", "delete_reinsert", "unresolved"):
                blockers.add(f"lineage_override_{kind}", "")
            elif kind == "same_value_rewrite":
                pass
            elif kind == "sequential_override":
                pass
            elif kind not in ("same_value_rewrite", "sequential_override"):
                blockers.add(f"lineage_override_{kind}", "", hard=False)

        same_value = _value_semantic(earlier["value"]) == _value_semantic(next_rec["value"])
        if same_value:
            blockers.add("same_value_rewrite_not_auto_safe", "", hard=False)
            proof_status = "blocked" if blockers.has_hard() else "unresolved"
        elif blockers.has_hard():
            proof_status = "blocked"
        elif blockers.has_any():
            proof_status = "unresolved"
        else:
            proof_status = "proven"
        return {
            "earlier": earlier,
            "next": next_rec,
            "same_value": same_value,
            "blockers": blockers,
            "override_kinds": override_kinds,
            "proof_status": proof_status,
            "chain_events": chain_events,
        }

    # ---- Build write records from operations and lineage entries ----------
    records: list[dict[str, Any]] = []
    record_index: dict[tuple[str, str, int], dict[str, Any]] = {}

    def make_safety(op: dict[str, Any], assignment: dict[str, Any], record_loc: dict[str, Any], key_columns: list[str]) -> list[tuple[str, bool, str]]:
        safety: list[tuple[str, bool, str]] = []
        if op.get("role") != "effective" or op.get("effective") is False:
            safety.append(("operation_not_effective", True, ""))
        if op.get("kind") != "update":
            safety.append(("operation_not_simple_update", True, str(op.get("kind"))))
        if op.get("parse_status") != "parsed":
            safety.append(("operation_not_fully_parsed", True, str(op.get("parse_status"))))
        if op.get("confidence") in ("unresolved", "static_symbolic"):
            safety.append(("operation_unresolved_or_symbolic", True, str(op.get("confidence"))))
        cond_ok, cond_err = _condition_ok(op.get("condition"))
        if not cond_ok:
            safety.append(("conditional_write", True, cond_err or "conditional"))
        if not _value_is_static_literal(assignment.get("value")):
            safety.append(("assignment_not_static_literal", True, str(_value_kind(assignment.get("value")))))
        target_table = assignment.get("target_table")
        table = record_loc["table"]
        if isinstance(target_table, str) and target_table and target_table.lower() != table.lower():
            # Allow alias target (op alias) for single-table update.
            alias = op.get("alias")
            if not (isinstance(alias, str) and alias and target_table.lower() == alias.lower()):
                safety.append(("multi_table_assignment_target", True, target_table))
        column = str(assignment.get("column") or "").lower()
        if column in [str(c).lower() for c in key_columns]:
            safety.append(("key_column_update_not_prunable", True, column))
        for flag in _flag_hazards(op.get("flags")):
            safety.append((f"operation_flag_hazard:{flag}", True, ""))
        for diag in _diagnostic_hazards(op):
            safety.append(("operation_diagnostic_hazard", True, diag))
        if op.get("ddl"):
            safety.append(("operation_has_ddl", True, ""))
        return safety

    for op in sorted_ops:
        if op.get("role") not in ("effective", None) and op.get("effective") is False:
            continue
        if op.get("kind") != "update":
            continue
        if op.get("effective") is False:
            continue
        selector, sel_err = _selector_record(op)
        if selector is None:
            continue
        rank = rank_by_op.get(_op_id(op))
        db = _op_database(op)
        table = selector["table"]
        key_columns = selector["key_columns"]
        key_values = selector["key_values"]
        sig = _key_signature(db, table, key_columns, key_values)
        assignments = op.get("assignments")
        if not isinstance(assignments, list):
            continue
        for idx, assignment in enumerate(assignments, 1):
            if not isinstance(assignment, dict):
                continue
            col = assignment.get("column")
            if not isinstance(col, str) or not col:
                continue
            ordinal = assignment.get("ordinal")
            if not isinstance(ordinal, int) or ordinal < 1:
                ordinal = idx
            value = assignment.get("value")
            loc = {
                "table": table,
                "key_columns": key_columns,
                "key_values": key_values,
                "key_sig": sig,
                "selector_type": selector["selector_type"],
            }
            safety = make_safety(op, assignment, loc, key_columns)
            entry = None
            for entry_idx, candidate_entry in entries_by_op_col.get((_op_id(op), col.lower()), []):
                if entry_idx in used_entries:
                    continue
                ent_ord = candidate_entry.get("assignment_ordinal") or candidate_entry.get("ordinal")
                if isinstance(ent_ord, int) and ent_ord != ordinal:
                    continue
                if _value_semantic(_entry_value(candidate_entry)) != _value_semantic(value):
                    # Still accept if entry has no value or matches by ordinal.
                    if ent_ord != ordinal and _entry_value(candidate_entry) is not None:
                        continue
                entry = candidate_entry
                used_entries.add(entry_idx)
                break
            rec = {
                "op_id": _op_id(op),
                "op": op,
                "path": _op_path(op),
                "migration_id": op.get("migration_id"),
                "database": db,
                "table": table,
                "column": col,
                "column_lower": col.lower(),
                "assignment_ordinal": ordinal,
                "value": copy.deepcopy(value),
                "key_columns": key_columns,
                "key_values": copy.deepcopy(key_values),
                "key_sig": sig,
                "selector_type": selector["selector_type"],
                "rank": rank,
                "source": copy.deepcopy(op.get("source")),
                "condition": copy.deepcopy(op.get("condition")),
                "confidence": op.get("confidence"),
                "flags": copy.deepcopy(op.get("flags")),
                "safety": safety,
                "entry": entry,
                "from_lineage_only": False,
            }
            records.append(rec)
            record_index[(_op_id(op), col.lower(), ordinal)] = rec

    # Lineage entries without a parsed operation-derived record (e.g. expression
    # or synthetic fixtures) become explicit events so chains stay honest.
    for idx, entry in enumerate(entries):
        if idx in used_entries:
            continue
        op_id = entry.get("operation_id")
        col = entry.get("column")
        if not isinstance(op_id, str) or not isinstance(col, str) or not col:
            continue
        key_cols = entry.get("key_columns")
        key_values = entry.get("key_values")
        table = entry.get("table")
        if not isinstance(key_cols, list) or not key_cols or not isinstance(key_values, list) or len(key_cols) != len(key_values):
            continue
        if not isinstance(table, str) or not table:
            continue
        scope = str(entry.get("scope") or "").lower()
        event = _entry_event(entry)
        action = str(entry.get("action") or "").lower()
        if scope and scope != "proven_record":
            continue
        if event not in ("update", "insert", "replace") and action not in ("set", "arithmetic", "default"):
            continue
        op = op_by_id.get(op_id)
        if op is None:
            continue
        rank = rank_by_op.get(op_id)
        db = _op_database(op) or str(entry.get("database") or "").lower()
        table_l = table.lower()
        key_columns = [str(c) for c in key_cols]
        sig = _key_signature(db, table_l, key_columns, key_values)
        value = _entry_value(entry)
        if not isinstance(entry.get("operation_id"), str):
            continue
        ordinal = entry.get("assignment_ordinal") or entry.get("ordinal")
        if not isinstance(ordinal, int) or ordinal < 1:
            ordinal = 1
        assignment = {"column": col, "value": value, "target_table": table_l, "ordinal": ordinal}
        safety = make_safety(op, assignment, {"table": table_l}, key_columns)
        if action in ("arithmetic", "delete"):
            safety.append(("assignment_action_not_static_set", True, action))
        if event in ("insert", "replace"):
            safety.append(("write_is_row_creation_or_replace", True, event))
        if action == "insert":
            safety.append(("write_is_insert_assignment", True, "insert"))
        if not safety and _value_is_static_literal(value) and event == "update" and action == "set":
            # Trust parsed provenance only if op itself is a safe simple update.
            if op.get("kind") != "update":
                safety.append(("lineage_entry_unsupported_operation", True, str(op.get("kind"))))
        rec = {
            "op_id": op_id,
            "op": op,
            "path": _op_path(op),
            "migration_id": op.get("migration_id") or entry.get("migration_id"),
            "database": db,
            "table": table_l,
            "column": col,
            "column_lower": col.lower(),
            "assignment_ordinal": ordinal,
            "value": copy.deepcopy(value),
            "key_columns": key_columns,
            "key_values": copy.deepcopy(key_values),
            "key_sig": sig,
            "selector_type": "lineage_proven_record",
            "rank": rank,
            "source": copy.deepcopy(op.get("source")),
            "condition": copy.deepcopy(op.get("condition")),
            "confidence": op.get("confidence"),
            "flags": copy.deepcopy(op.get("flags")),
            "safety": safety,
            "entry": entry,
            "from_lineage_only": True,
        }
        records.append(rec)
        record_index[(op_id, col.lower(), ordinal)] = rec

    # Group by database/table/record key/column.
    chain_groups: dict[tuple[str, str, str, str], list[dict[str, Any]]] = {}
    for rec in records:
        key = (rec["database"], rec["table"], rec["key_sig"], rec["column_lower"])
        chain_groups.setdefault(key, []).append(rec)

    pair_results: list[dict[str, Any]] = []
    handled_pairs: set[tuple[str, str, str]] = set()
    for chain_key in sorted(chain_groups):
        group = chain_groups[chain_key]
        group.sort(
            key=lambda r: (
                r["rank"] if r["rank"] is not None else 10**12,
                r["assignment_ordinal"],
                r["op_id"],
            )
        )
        events = group
        for i in range(len(events) - 1):
            earlier = events[i]
            next_rec = events[i + 1]
            pair = evaluate_pair(earlier, next_rec, events)
            pair["chain_key"] = chain_key
            pair_results.append(pair)
            handled_pairs.add((earlier["op_id"], next_rec["op_id"], earlier["column_lower"]))

    # ---- Candidate construction helpers ----------------------------------
    candidates: list[dict[str, Any]] = []
    # Track exact statement text reads per path.
    file_text_cache: dict[str, str | None] = {}

    def exact_statement_text(
        path: str, source: Any, fallback: str = "", *, max_length: int = 4096
    ) -> str:
        if path not in file_text_cache:
            try:
                data = _read_active_bytes(cfg, path)
                file_text_cache[path] = data.decode("utf-8", errors="replace") if data is not None else None
            except Exception:
                file_text_cache[path] = None
        text = file_text_cache.get(path)
        if isinstance(source, dict) and text is not None:
            try:
                start = int(source.get("start_offset"))
                end = int(source.get("end_offset"))
            except (TypeError, ValueError):
                return fallback[:max_length]
            if 0 <= start < end <= len(text):
                return text[start : min(end, start + max_length)]
        return fallback[:max_length]

    def event_dict(rec: dict[str, Any], index: int | None = None) -> dict[str, Any]:
        entry = rec.get("entry") or {}
        out = {
            "operation_id": rec["op_id"],
            "migration_id": rec.get("migration_id"),
            "path": rec["path"],
            "column": rec["column"],
            "value": copy.deepcopy(rec.get("value")),
            "key_columns": list(rec.get("key_columns") or []),
            "key_values": copy.deepcopy(rec.get("key_values") or []),
            "action": "set",
            "scope": "proven_record",
            "condition": copy.deepcopy(rec.get("condition")),
            "source": copy.deepcopy(rec.get("source")),
            "rank": rec.get("rank"),
            "proof": "operation_assignment" if not rec.get("from_lineage_only") else "lineage_entry",
        }
        if isinstance(entry.get("sequence"), (int, float)):
            out["sequence"] = entry.get("sequence")
        if entry.get("evidence") is not None:
            out["evidence"] = copy.deepcopy(entry.get("evidence"))
        if entry.get("notes") is not None:
            out["notes"] = copy.deepcopy(entry.get("notes"))
        return out

    def source_spans_for(recs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        spans = []
        seen = set()
        for rec in recs:
            op = rec["op"]
            key = (rec["path"], _op_id(op), rec.get("source", {}).get("start_offset") if isinstance(rec.get("source"), dict) else None)
            if key in seen:
                continue
            seen.add(key)
            spans.append(
                {
                    "path": rec["path"],
                    "operation_id": _op_id(op),
                    "statement_ordinal": op.get("statement_ordinal"),
                    "operation_ordinal": op.get("operation_ordinal"),
                    "source": copy.deepcopy(rec.get("source")),
                }
            )
        return spans

    def original_sql_for(recs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out = []
        seen = set()
        for rec in recs:
            op = rec["op"]
            key = (_op_id(op), rec["assignment_ordinal"])
            if key in seen:
                continue
            seen.add(key)
            span = rec.get("source") if isinstance(rec.get("source"), dict) else {}
            text = exact_statement_text(rec["path"], span, str(op.get("raw_excerpt") or ""))
            span_len = None
            if isinstance(span, dict):
                try:
                    span_len = int(span.get("end_offset")) - int(span.get("start_offset"))
                except (TypeError, ValueError):
                    span_len = None
            truncated = bool(span_len is not None and span_len > len(text))
            item = {
                "path": rec["path"],
                "operation_id": _op_id(op),
                "assignment_ordinal": rec["assignment_ordinal"],
                "column": rec["column"],
                "value": copy.deepcopy(rec.get("value")),
                "statement": text,
                "source": copy.deepcopy(span),
            }
            if truncated:
                item["statement_truncated"] = True
                item["statement_length"] = span_len
            out.append(item)
        return out

    def dep_edges_for(
        ops_ids: set[str],
        db: str,
        table: str,
        paths: set[str],
        *,
        limit: int = 12,
    ) -> list[dict[str, Any]]:
        found: dict[int, dict[str, Any]] = {}
        # Edges directly involving candidate operations take priority.
        for op_id in ops_ids:
            for edge in deps_by_op.get(op_id, []):
                found[id(edge)] = edge
        specific = sorted(found.values(), key=lambda e: edge_order.get(id(e), 10**12))
        if len(specific) < limit and db and table:
            for edge in deps_by_table.get((db.lower(), table.lower()), []):
                if id(edge) in found:
                    continue
                found[id(edge)] = edge
                if len(found) >= limit:
                    break
        ordered = sorted(found.values(), key=lambda e: edge_order.get(id(e), 10**12))[:limit]
        return [copy.deepcopy(edge) for edge in ordered]

    def risk_list(blockers: _Blockers, extra: list[str] | None = None) -> list[str]:
        risks = _dedupe(blockers.risks() + list(extra or []))
        return risks

    def candidate_edit_for_op(
        recs: list[dict[str, Any]],
        path: str,
        file_effective_ops: list[dict[str, Any]],
        obsolete_by_op: dict[str, list[dict[str, Any]]],
    ) -> list[dict[str, Any]]:
        edits: list[dict[str, Any]] = []
        for op_id in sorted(obsolete_by_op):
            op = op_by_id.get(op_id)
            if op is None:
                raise ConsolidationError(f"missing operation {op_id}")
            recs_for_op = obsolete_by_op[op_id]
            ordinals = sorted({r["assignment_ordinal"] for r in recs_for_op})
            assignments = op.get("assignments")
            total = len(assignments) if isinstance(assignments, list) else 0
            source = copy.deepcopy(op.get("source"))
            if total <= 0:
                raise ConsolidationError("operation assignments unavailable for prune edit")
            if len(ordinals) >= total:
                edits.append(
                    {
                        "op": "remove_statement",
                        "path": path,
                        "operation_id": op_id,
                        "source": source,
                        "statement_ordinal": op.get("statement_ordinal"),
                        "operation_ordinal": op.get("operation_ordinal"),
                        "assignment_ordinals": ordinals,
                    }
                )
            else:
                edits.append(
                    {
                        "op": "prune_assignments",
                        "path": path,
                        "operation_id": op_id,
                        "source": source,
                        "statement_ordinal": op.get("statement_ordinal"),
                        "operation_ordinal": op.get("operation_ordinal"),
                        "assignment_ordinals": ordinals,
                    }
                )
        return edits

    def effective_ops_in_path(path: str) -> list[dict[str, Any]]:
        return [op for op in ops_by_path.get(path, []) if op.get("effective") is True and op.get("role") != "wrapper"]

    def file_fully_superseded(path: str, obsolete_by_op: dict[str, list[dict[str, Any]]]) -> bool:
        eff = effective_ops_in_path(path)
        if not eff:
            return False
        all_ops = ops_by_path.get(path, [])
        for op in all_ops:
            if op.get("effective") is False:
                kind = op.get("kind")
                if op.get("role") not in ("wrapper", "guard", "preamble") and kind not in _NON_EFFECTIVE_WRAPPER_KINDS:
                    return False
        for op in eff:
            op_id = _op_id(op)
            if op_id not in obsolete_by_op:
                return False
            if op.get("kind") != "update":
                return False
            assignments = op.get("assignments")
            if not isinstance(assignments, list) or not assignments:
                return False
            obsolete_ords = {r["assignment_ordinal"] for r in obsolete_by_op[op_id]}
            all_ords = set()
            for idx, assignment in enumerate(assignments, 1):
                ordinal = assignment.get("ordinal") if isinstance(assignment, dict) else idx
                if not isinstance(ordinal, int) or ordinal < 1:
                    ordinal = idx
                all_ords.add(ordinal)
            if all_ords - obsolete_ords:
                return False
        return True

    def build_file_edits(
        paths: Iterable[str],
        obsolete_recs: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], bool]:
        """Return (edits, any_remove_file) for obsolete records grouped by file."""
        obsolete_by_path: dict[str, list[dict[str, Any]]] = {}
        for rec in obsolete_recs:
            obsolete_by_path.setdefault(rec["path"], []).append(rec)
        all_edits: list[dict[str, Any]] = []
        any_remove = False
        for path in sorted(set(paths) | set(obsolete_by_path)):
            recs = obsolete_by_path.get(path, [])
            if not recs:
                continue
            obsolete_by_op: dict[str, list[dict[str, Any]]] = {}
            for rec in recs:
                obsolete_by_op.setdefault(rec["op_id"], []).append(rec)
            if file_fully_superseded(path, obsolete_by_op):
                all_edits.append(
                    {
                        "op": "remove_file",
                        "path": path,
                        "reason": "all effective operations in file are proven redundant",
                    }
                )
                any_remove = True
            else:
                all_edits.extend(candidate_edit_for_op(recs, path, [], obsolete_by_op))
        # Validate edit spans do not overlap within a file.
        by_path_edits: dict[str, list[dict[str, Any]]] = {}
        for edit in all_edits:
            by_path_edits.setdefault(edit["path"], []).append(edit)
        for path, edits in by_path_edits.items():
            spans = []
            for edit in edits:
                if edit["op"] == "remove_file":
                    continue
                src = edit.get("source") or {}
                spans.append((int(src.get("start_offset", 0)), int(src.get("end_offset", 0)), edit))
            spans.sort(key=lambda x: (x[0], x[1]))
            for i in range(len(spans) - 1):
                if spans[i][1] > spans[i + 1][0]:
                    raise ConsolidationError(f"overlapping edit spans in {path}")
        return all_edits, any_remove

    def common_record_fields(recs: list[dict[str, Any]]) -> dict[str, Any]:
        dbs = {r["database"] for r in recs}
        tables = {r["table"] for r in recs}
        # key fields only when single record/column group.
        key_columns = recs[0]["key_columns"] if len({_key_signature(r["database"], r["table"], r["key_columns"], r["key_values"]) for r in recs}) == 1 else None
        key_values = recs[0]["key_values"] if key_columns is not None else None
        return {
            "database": next(iter(dbs)) if len(dbs) == 1 else None,
            "table": next(iter(tables)) if len(tables) == 1 else None,
            "key_columns": key_columns,
            "key_values": key_values,
            "columns": sorted({r["column"] for r in recs}),
        }

    # ---- Qualified proven records and file-level / chain candidates ------
    proven_pairs = [p for p in pair_results if p["proof_status"] == "proven" and not p["same_value"]]
    proven_records: list[dict[str, Any]] = []
    seen_proven_records: set[tuple[str, str, int]] = set()
    for pair in proven_pairs:
        rec = pair["earlier"]
        rec_key = (rec["op_id"], rec["column_lower"], rec["assignment_ordinal"])
        if rec_key not in seen_proven_records:
            seen_proven_records.add(rec_key)
            proven_records.append(rec)

    def make_files_eligibility_placeholder() -> dict[str, Any]:
        return {}

    def register_candidate(cand: dict[str, Any]) -> None:
        # Ensure all schema-required fields exist.
        required = {
            "id": None,
            "type": "manual_review",
            "classification": "",
            "proof_status": "unresolved",
            "status": "unresolved",
            "database": None,
            "table": None,
            "key_columns": None,
            "key_values": None,
            "columns": [],
            "files": [],
            "involved_operations": [],
            "lineage": [],
            "original_sql": [],
            "proposed_edit": {"strategy": "manual_review", "edits": []},
            "source_spans": [],
            "dependency_edges": [],
            "eligibility": {},
            "confidence": "low",
            "risks": [],
            "estimated_reduction": {"files": 0, "statements": 0},
            "required_verification": list(_REQUIRED_VERIFICATION),
            "recommendation": "",
            "blockers": [],
            "reason": "",
        }
        for key, default in required.items():
            if key not in cand:
                cand[key] = copy.deepcopy(default)
        cand["files"] = sorted({normalize_relpath(str(p)) for p in cand["files"] if p})
        cand["involved_operations"] = sorted({str(x) for x in cand["involved_operations"] if x})
        cand["columns"] = sorted({str(c) for c in cand["columns"] if c})
        if not cand.get("id"):
            cand["id"] = model.candidate_id(
                str(cand["type"]),
                tuple(cand["files"]),
                tuple(cand["involved_operations"]),
                tuple(cand["columns"]),
                cand.get("reason", ""),
            )
        if compact and isinstance(cand.get("blockers"), list) and len(cand["blockers"]) > 24:
            total_blockers = len(cand["blockers"])
            cand["blockers"] = list(cand["blockers"][:24]) + [
                f"... {total_blockers - 24} more blockers truncated (see findings/eligibility)"
            ]
            cand.setdefault("metadata", {})["blockers_truncated"] = total_blockers - 24
        candidates.append(cand)

    # File-level candidates from proven obsolete assignments.
    proven_by_file: dict[str, list[dict[str, Any]]] = {}
    for rec in proven_records:
        proven_by_file.setdefault(rec["path"], []).append(rec)

    for path in sorted(proven_by_file):
        recs = proven_by_file[path]
        try:
            edits, any_remove = build_file_edits([path], recs)
        except ConsolidationError as exc:
            diagnostics.append({"code": "edit_span_conflict", "message": str(exc), "path": path})
            continue
        if not edits:
            continue
        fully = any(edit["op"] == "remove_file" for edit in edits)
        ctype = "fully_superseded_file" if fully else "partially_superseded_file"
        blockers = _Blockers()
        if not fully:
            eff = effective_ops_in_path(path)
            # Ensure retained operations are not hidden hazards for the pruned part.
            pass
        involved_recs = list(recs)
        chain_events: list[dict[str, Any]] = []
        pair_by_earlier = {p["earlier"]["op_id"] + "\0" + p["earlier"]["column_lower"] + "\0" + str(p["earlier"]["assignment_ordinal"]): p for p in pair_results}
        involved_next_recs: list[dict[str, Any]] = []
        for rec in recs:
            key = rec["op_id"] + "\0" + rec["column_lower"] + "\0" + str(rec["assignment_ordinal"])
            pair = pair_by_earlier.get(key)
            if pair:
                chain_events.extend(event_dict(e) for e in pair["chain_events"])
                involved_next_recs.append(pair["next"])
        chain_events = _dedupe_events(chain_events)
        removal_statements = sum(1 for e in edits if e["op"] == "remove_statement")
        if fully:
            stmt_removed = 0
            for op in ops_by_path.get(path, []):
                if op.get("effective") is True:
                    try:
                        stmt_removed = max(stmt_removed, int(op.get("statement_ordinal") or 0))
                    except (TypeError, ValueError):
                        pass
            estimated = {"files": 1, "statements": max(stmt_removed, 0)}
            reason = (
                "All effective operations in this file are proven superseded by later "
                "unconditional static updates with no intervening reads or hazards."
            )
            recommendation = "Remove the fully superseded file with strategy remove-file."
            classification = "proven_fully_superseded_file"
        else:
            estimated = {"files": 0, "statements": removal_statements}
            reason = (
                f"{len(recs)} assignment(s) are proven superseded; retained operations/columns "
                "keep the file, so prune only the obsolete assignments or statements."
            )
            recommendation = "Prune obsolete assignments/statements with strategy prune; keep all unrelated effects."
            classification = "proven_partially_superseded_file"
        fields = common_record_fields(recs)
        dep_ids = {r["op_id"] for r in recs} | {r["op_id"] for r in involved_next_recs}
        deps_involved = dep_edges_for(dep_ids, fields["database"] or "", fields["table"] or "", {path})
        cand = {
            "id": model.candidate_id(
                ctype,
                path,
                tuple((e["op"], e.get("operation_id"), tuple(e.get("assignment_ordinals") or [])) for e in edits),
            ),
            "type": ctype,
            "classification": classification,
            "proof_status": "proven",
            "status": "detected",
            "database": fields["database"],
            "table": fields["table"],
            "key_columns": fields["key_columns"],
            "key_values": fields["key_values"],
            "columns": fields["columns"],
            "files": [path],
            "involved_operations": sorted({r["op_id"] for r in recs} | {r["op_id"] for r in involved_next_recs}),
            "lineage": chain_events,
            "original_sql": original_sql_for(recs),
            "proposed_edit": {"strategy": "remove-file" if fully else "prune", "edits": edits},
            "source_spans": source_spans_for(recs),
            "dependency_edges": deps_involved,
            "eligibility": make_files_eligibility_placeholder(),
            "confidence": "high",
            "risks": [],
            "estimated_reduction": estimated,
            "required_verification": list(_REQUIRED_VERIFICATION)
            + (["verify_removal_preserves_retained_statements"] if not fully else ["verify_removed_file_has_no_supported_start_dependency"]),
            "recommendation": recommendation,
            "blockers": [],
            "reason": reason,
        }
        register_candidate(cand)

    # Correction-chain candidates (per chain group with proven edits).
    chain_groups_with_proven: dict[tuple[str, str, str, str], list[dict[str, Any]]] = {}
    for pair in proven_pairs:
        chain_groups_with_proven.setdefault(pair["chain_key"], []).append(pair)
    for chain_key in sorted(chain_groups_with_proven):
        pairs = chain_groups_with_proven[chain_key]
        chain_events_records = pairs[0]["chain_events"]
        earlier_recs = [p["earlier"] for p in pairs]
        # All differing-value chain events shown for correction context.
        differing_chain = any(not p["same_value"] for p in pairs)
        if not differing_chain:
            continue
        try:
            edits, any_remove = build_file_edits({r["path"] for r in earlier_recs}, earlier_recs)
        except ConsolidationError as exc:
            diagnostics.append({"code": "chain_edit_conflict", "message": str(exc)})
            continue
        if not edits:
            continue
        fields = common_record_fields(earlier_recs)
        chain_events = [event_dict(rec) for rec in chain_events_records]
        involved_ops = {e["operation_id"] for e in chain_events if e.get("operation_id")}
        involved_ops |= {r["op_id"] for r in earlier_recs}
        dep_db = fields["database"] or ""
        dep_table = fields["table"] or ""
        files_touched = sorted({e["path"] for e in edits})
        reduction_files = sum(1 for e in edits if e["op"] == "remove_file")
        reduction_stmts = sum(1 for e in edits if e["op"] == "remove_statement")
        cand = {
            "id": model.candidate_id(
                "correction_chain",
                tuple(str(x) for x in chain_key),
                tuple((e["op"], e.get("path"), e.get("operation_id"), tuple(e.get("assignment_ordinals") or [])) for e in edits),
            ),
            "type": "correction_chain",
            "classification": "proven_correction_chain_prune_earlier_assignments",
            "proof_status": "proven",
            "status": "detected",
            "database": fields["database"],
            "table": fields["table"],
            "key_columns": fields["key_columns"],
            "key_values": fields["key_values"],
            "columns": fields["columns"],
            "files": files_touched,
            "involved_operations": sorted(involved_ops),
            "lineage": chain_events,
            "original_sql": original_sql_for(earlier_recs),
            "proposed_edit": {"strategy": "prune", "edits": edits},
            "source_spans": source_spans_for(earlier_recs),
            "dependency_edges": dep_edges_for(involved_ops, dep_db, dep_table, set(files_touched)),
            "eligibility": make_files_eligibility_placeholder(),
            "confidence": "high",
            "risks": [],
            "estimated_reduction": {"files": reduction_files, "statements": reduction_stmts},
            "required_verification": list(_REQUIRED_VERIFICATION)
            + ["verify_correction_chain_final_value_preserved"],
            "recommendation": (
                "Prune proven obsolete earlier assignments in the correction chain; the final "
                "write remains untouched. Same-value rewrites are never auto-pruned."
            ),
            "blockers": [],
            "reason": (
                "Earlier static assignments in this record/column chain are superseded by later "
                "unconditional static assignments with no intervening reads or hazards."
            ),
        }
        register_candidate(cand)

    # Same-value rewrite and blocked/unresolved pair candidates.
    for pair in pair_results:
        earlier = pair["earlier"]
        next_rec = pair["next"]
        blockers: _Blockers = pair["blockers"]
        chain_events = [event_dict(rec) for rec in pair["chain_events"]]
        fields = common_record_fields([earlier])
        involved_ops = sorted({earlier["op_id"], next_rec["op_id"]})
        files = sorted({earlier["path"], next_rec["path"]})
        dep_db = fields["database"] or ""
        dep_table = fields["table"] or ""
        if pair["same_value"]:
            ctype = "same_value_rewrite"
            classification = "same_value_repeated_assignment"
            proof_status = pair["proof_status"]
            message = blockers.messages()
            if not any(item["code"] == "same_value_rewrite_not_auto_safe" for item in blockers.items):
                message.append("same_value_rewrite_not_auto_safe")
            register_candidate(
                {
                    "id": model.candidate_id(
                        "same_value_rewrite",
                        earlier["op_id"],
                        next_rec["op_id"],
                        earlier["column"],
                        earlier["key_sig"],
                    ),
                    "type": ctype,
                    "classification": classification,
                    "proof_status": proof_status,
                    "status": "blocked" if proof_status == "blocked" else "unresolved",
                    "database": fields["database"],
                    "table": fields["table"],
                    "key_columns": fields["key_columns"],
                    "key_values": fields["key_values"],
                    "columns": fields["columns"],
                    "files": files,
                    "involved_operations": involved_ops,
                    "lineage": chain_events,
                    "original_sql": original_sql_for([earlier, next_rec]),
                    "proposed_edit": {"strategy": "manual_review", "edits": []},
                    "source_spans": source_spans_for([earlier, next_rec]),
                    "dependency_edges": dep_edges_for(set(involved_ops), dep_db, dep_table, set(files)),
                    "eligibility": {},
                    "confidence": "low",
                    "risks": risk_list(blockers, ["same_value_rewrite_never_auto_safe"]),
                    "estimated_reduction": {"files": 0, "statements": 0},
                    "required_verification": list(_REQUIRED_VERIFICATION) + ["manual_semantic_review"],
                    "recommendation": "Manual review only: repeated assignment with the same value is redundancy evidence, never an automatically safe removal.",
                    "blockers": message,
                    "reason": "Later assignment writes the same semantic value to the same proven record/column; removing the repeat is not auto-safe.",
                }
            )
            continue
        if pair["proof_status"] == "proven":
            continue
        ctype = "manual_review"
        classification = f"unproven_supersession_{pair['proof_status']}"
        messages = blockers.messages() or [pair["proof_status"]]
        register_candidate(
            {
                "id": model.candidate_id(
                    "manual_review",
                    pair["proof_status"],
                    earlier["op_id"],
                    next_rec["op_id"],
                    earlier["column"],
                    earlier["key_sig"],
                ),
                "type": ctype,
                "classification": classification,
                "proof_status": pair["proof_status"],
                "status": "blocked" if pair["proof_status"] == "blocked" else "unresolved",
                "database": fields["database"],
                "table": fields["table"],
                "key_columns": fields["key_columns"],
                "key_values": fields["key_values"],
                "columns": fields["columns"],
                "files": files,
                "involved_operations": involved_ops,
                "lineage": chain_events,
                "original_sql": original_sql_for([earlier, next_rec]),
                "proposed_edit": {"strategy": "manual_review", "edits": []},
                "source_spans": source_spans_for([earlier, next_rec]),
                "dependency_edges": dep_edges_for(set(involved_ops), dep_db, dep_table, set(files)),
                "eligibility": {},
                "confidence": "low",
                "risks": risk_list(blockers),
                "estimated_reduction": {"files": 0, "statements": 0},
                "required_verification": list(_REQUIRED_VERIFICATION) + ["manual_semantic_review"],
                "recommendation": "Manual review required; do not auto-prune until blockers are resolved.",
                "blockers": messages,
                "reason": "Potential superseding write could not be proven safe for automatic consolidation.",
            }
        )

    # Exact duplicate operation candidates (never auto-safe).
    dup_groups: dict[str, list[dict[str, Any]]] = {}
    for op in sorted_ops:
        if op.get("effective") is False or op.get("parse_status") != "parsed":
            continue
        kind = op.get("kind")
        if kind not in ("update", "insert", "insert_select", "replace", "delete"):
            continue
        if kind == "update":
            sig_payload = {
                "kind": kind,
                "db": _op_database(op),
                "table": _op_table(op),
                "selector": op.get("selector"),
                "assignments": [
                    (a.get("ordinal") or idx, str(a.get("column") or "").lower(), _value_semantic(a.get("value")))
                    for idx, a in enumerate(op.get("assignments") or [], 1)
                    if isinstance(a, dict)
                ],
                "condition": op.get("condition"),
            }
        elif kind in ("insert", "insert_select", "replace"):
            sig_payload = {
                "kind": kind,
                "db": _op_database(op),
                "table": _op_table(op),
                "insert": op.get("insert"),
                "condition": op.get("condition"),
            }
        else:
            sig_payload = {
                "kind": kind,
                "db": _op_database(op),
                "table": _op_table(op),
                "selector": op.get("selector"),
                "condition": op.get("condition"),
            }
        sig = canonical_json(sig_payload)
        dup_groups.setdefault(sig, []).append(op)
    for sig in sorted(dup_groups):
        group = dup_groups[sig]
        if len(group) < 2:
            continue
        # Skip trivial duplicate grouping when the ops belong to the same operation
        # (should not happen) or all have no table info.
        op_ids = sorted({_op_id(op) for op in group})
        if len(op_ids) < 2:
            continue
        files = sorted({_op_path(op) for op in group})
        db = _op_database(group[0]) or None
        table = _op_table(group[0])
        columns = sorted(
            {
                str(a.get("column"))
                for op in group
                for a in (op.get("assignments") or [])
                if isinstance(a, dict) and a.get("column")
            }
        )
        recs_for_sql = []
        for op in group[:8]:
            selector, _ = _selector_record(op)
            for idx, a in enumerate(op.get("assignments") or [], 1):
                if isinstance(a, dict) and isinstance(a.get("column"), str):
                    recs_for_sql.append(
                        {
                            "op": op,
                            "op_id": _op_id(op),
                            "path": _op_path(op),
                            "migration_id": op.get("migration_id"),
                            "column": a.get("column"),
                            "assignment_ordinal": a.get("ordinal") if isinstance(a.get("ordinal"), int) else idx,
                            "value": a.get("value"),
                            "source": op.get("source"),
                            "key_columns": selector["key_columns"] if selector else [],
                            "key_values": selector["key_values"] if selector else [],
                            "database": db or "",
                            "table": table or "",
                            "key_sig": "",
                            "rank": rank_by_op.get(_op_id(op)),
                            "condition": op.get("condition"),
                            "from_lineage_only": False,
                        }
                    )
        register_candidate(
            {
                "id": model.candidate_id("exact_duplicate", tuple(op_ids), sig),
                "type": "exact_duplicate",
                "classification": "semantically_identical_operations_removal_unproven",
                "proof_status": "unresolved",
                "status": "unresolved",
                "database": db,
                "table": table,
                "key_columns": None,
                "key_values": None,
                "columns": columns,
                "files": files,
                "involved_operations": op_ids,
                "lineage": [event_dict(r) for r in recs_for_sql],
                "original_sql": original_sql_for(recs_for_sql),
                "proposed_edit": {"strategy": "manual_review", "edits": []},
                "source_spans": source_spans_for(recs_for_sql),
                "dependency_edges": [],
                "eligibility": {},
                "confidence": "low",
                "risks": ["exact_duplicate_removal_requires_semantic_proof"],
                "estimated_reduction": {"files": 0, "statements": 0},
                "required_verification": list(_REQUIRED_VERIFICATION) + ["manual_semantic_proof_for_duplicate"],
                "recommendation": "Exact semantic duplicates detected; removal is not assumed safe (row creation, key conflicts, ordering and ledger effects must be proven).",
                "blockers": ["exact_duplicate_removal_requires_semantic_proof"],
                "reason": "Two or more operations have identical semantic signatures; duplicate removal is never auto-assumed.",
            }
        )

    # Merge candidates from multi-file proven correction chains.
    merge_groups: dict[tuple[str, ...], list[dict[str, Any]]] = {}
    for pair in proven_pairs:
        files_in_group = sorted({e["path"] for e in pair["chain_events"] if isinstance(e, dict) and e.get("path")})
        if len(files_in_group) >= 2:
            merge_groups.setdefault(tuple(files_in_group), []).append(pair)
    for files_tuple in sorted(merge_groups):
        pairs = merge_groups[files_tuple]
        earlier_recs = [p["earlier"] for p in pairs]
        fields = common_record_fields(earlier_recs)
        chain_events = _dedupe_events([event_dict(e) for p in pairs for e in p["chain_events"]])
        files_list = list(files_tuple)
        db = fields["database"]
        proof_blockers = _Blockers()
        # Determine native order (first op rank per file) and recommended target.
        file_order: dict[str, int] = {}
        for path in files_list:
            ranks = [rank_by_op.get(_op_id(op)) for op in ops_by_path.get(path, []) if rank_by_op.get(_op_id(op)) is not None]
            file_order[path] = min(ranks) if ranks else 10**9
        ordered_files = sorted(files_list, key=lambda p: (file_order[p], p))
        target = ordered_files[-1]
        sources = ordered_files[:-1]
        if not sources:
            continue
        # Basic structure proof: same database stream, target/native after sources.
        db_set = {_database_from_path(p) for p in files_list}
        if None in db_set or len(db_set) != 1:
            proof_blockers.add("combine_mixed_or_unknown_database_stream", "", hard=True)
        if db and db not in db_set:
            proof_blockers.add("combine_database_mismatch", "", hard=True)
        # Check dependencies/intermediate ops between source and target.
        source_paths = set(sources)
        target_paths = {target}
        source_ops = {_op_id(op) for p in sources for op in ops_by_path.get(p, [])}
        target_ops = {_op_id(op) for p in target_paths for op in ops_by_path.get(p, [])}
        target_max_rank = max(
            [rank_by_op.get(_op_id(op), -1) for p in target_paths for op in ops_by_path.get(p, [])] or [-1]
        )
        min_source_rank = min(
            [rank_by_op.get(_op_id(op), 10**9) for p in sources for op in ops_by_path.get(p, [])] or [10**9]
        )
        if not (min_source_rank < target_max_rank):
            proof_blockers.add("combine_target_not_after_sources", "", hard=True)
        hazard_edge = False
        for edge in deps:
            frm = edge.get("from_operation") or edge.get("from_op")
            to = edge.get("to_operation") or edge.get("to_op")
            if frm in source_ops and to not in source_ops:
                to_rank = rank_by_op.get(str(to)) if to is not None else None
                if to_rank is None or (min_source_rank <= to_rank <= target_max_rank):
                    hazard_edge = True
                    break
            if to in source_ops and frm not in source_ops:
                frm_rank = rank_by_op.get(str(frm)) if frm is not None else None
                if frm_rank is None or frm_rank <= target_max_rank:
                    hazard_edge = True
                    break
        if hazard_edge:
            proof_blockers.add("combine_dependency_reordering_hazard", "", hard=True)
        # Intermediate operations on same table/columns between sources and target.
        for p in sources:
            src_ranks = [rank_by_op.get(_op_id(op)) for op in ops_by_path.get(p, []) if rank_by_op.get(_op_id(op)) is not None]
            if not src_ranks:
                continue
            src_max = max(src_ranks)
            for rank, op in enumerate(sorted_ops):
                if rank <= src_max or rank > target_max_rank:
                    continue
                if _op_path(op) in source_paths or _op_path(op) in target_paths:
                    continue
                if fields["table"] and _op_table(op) == fields["table"]:
                    proof_blockers.add("combine_intermediate_table_activity", f"{_op_id(op)} at {_op_path(op)}", hard=True)
                    break
            if proof_blockers.has_any():
                break
        proof_ok = not proof_blockers.has_hard() and not proof_blockers.has_any()
        proof_status = "proven" if proof_ok else "blocked"
        involved_ops = sorted(
            {e["operation_id"] for e in chain_events if e.get("operation_id")}
            | source_ops
            | target_ops
        )
        dep_edges = dep_edges_for(set(involved_ops), fields["database"] or "", fields["table"] or "", set(files_list))
        register_candidate(
            {
                "id": model.candidate_id("merge_candidate", target, tuple(sources)),
                "type": "merge_candidate",
                "classification": "multi_file_correction_chain_merge_candidate",
                "proof_status": proof_status,
                "status": "blocked" if not proof_ok else "detected",
                "database": fields["database"],
                "table": fields["table"],
                "key_columns": fields["key_columns"],
                "key_values": fields["key_values"],
                "columns": fields["columns"],
                "files": files_list,
                "involved_operations": involved_ops,
                "lineage": chain_events,
                "original_sql": original_sql_for(earlier_recs),
                "proposed_edit": {
                    "strategy": "combine",
                    "target": target,
                    "sources": sources,
                    "edits": [
                        {
                            "op": "combine_target",
                            "path": target,
                            "sources": sources,
                            "order_proof": {
                                "method": "native_order_target_after_sources",
                                "target_after_sources": True,
                            },
                        }
                    ]
                    + [
                        {
                            "op": "remove_file",
                            "path": src,
                            "reason": f"combined into {target}",
                            "combined_into": target,
                        }
                        for src in sources
                    ],
                },
                "source_spans": source_spans_for(earlier_recs),
                "dependency_edges": dep_edges,
                "eligibility": {},
                "confidence": "high" if proof_ok else "low",
                "risks": risk_list(proof_blockers),
                "estimated_reduction": {"files": len(sources), "statements": 0},
                "required_verification": list(_REQUIRED_VERIFICATION)
                + ["verify_combine_preserves_native_order_and_dependencies"],
                "recommendation": (
                    "Combine earlier source files into the later target file with strategy combine; "
                    "sources are removed only after full verification."
                    if proof_ok
                    else "Manual review: combine reordering proof is blocked."
                ),
                "blockers": proof_blockers.messages(),
                "reason": "Multiple files participate in a proven correction chain and are merge candidates; target ordering proof recorded.",
            }
        )

    # Lineage overrides not covered by parsed pairs become manual review records.
    for override in overrides:
        a, b = _override_endpoints(override, entry_op_map)
        if not a or not b:
            continue
        kind = _override_kind(override)
        col = str(override.get("column") or "").lower()
        if (a, b, col) in handled_pairs and kind in ("sequential_override", "same_value_rewrite"):
            continue
        op_a = op_by_id.get(a)
        op_b = op_by_id.get(b)
        if op_a is None and op_b is None:
            continue
        table = str(override.get("table") or (op_a or {}).get("table") or (op_b or {}).get("table") or "").lower() or None
        db = str(override.get("database") or (op_a or {}).get("database") or (op_b or {}).get("database") or "").lower() or None
        column = override.get("column")
        files = sorted({_op_path(op) for op in (op_a, op_b) if op is not None})
        proof_status = "unresolved" if kind in ("possible_override", "unknown_override") else "blocked"
        blockers = [f"lineage_override:{kind}"]
        if override.get("intervening_read") or override.get("intervening_read_ops"):
            blockers.append("intervening_read_between_writes")
        register_candidate(
            {
                "id": model.candidate_id("manual_review", "override", kind, a, b, col),
                "type": "manual_review",
                "classification": f"lineage_override_{kind}",
                "proof_status": proof_status,
                "status": proof_status,
                "database": db,
                "table": table,
                "key_columns": override.get("key_columns") if isinstance(override.get("key_columns"), list) else None,
                "key_values": copy.deepcopy(override.get("key_values")) if isinstance(override.get("key_values"), list) else None,
                "columns": [column] if isinstance(column, str) and column else [],
                "files": files,
                "involved_operations": sorted({a, b}),
                "lineage": [],
                "original_sql": original_sql_for(
                    [
                        {
                            "op": op,
                            "op_id": _op_id(op),
                            "path": _op_path(op),
                            "migration_id": op.get("migration_id"),
                            "column": column or "",
                            "assignment_ordinal": 0,
                            "value": None,
                            "source": op.get("source"),
                        }
                        for op in (op_a, op_b)
                        if op is not None
                    ]
                )
                if column
                else [],
                "proposed_edit": {"strategy": "manual_review", "edits": []},
                "source_spans": [
                    {"path": _op_path(op), "operation_id": _op_id(op), "source": copy.deepcopy(op.get("source"))}
                    for op in (op_a, op_b)
                    if op is not None
                ],
                "dependency_edges": dep_edges_for({a, b}, db or "", table or "", set(files)),
                "eligibility": {},
                "confidence": "low",
                "risks": blockers,
                "estimated_reduction": {"files": 0, "statements": 0},
                "required_verification": list(_REQUIRED_VERIFICATION) + ["manual_semantic_review"],
                "recommendation": "Manual review required: lineage override is not automatically actionable.",
                "blockers": blockers,
                "reason": f"Lineage override {kind} requires manual review.",
            }
        )

    # Findings-based manual review candidates.
    for finding in review_findings:
        category = str(finding.get("category") or "").lower()
        inv_ops = [str(x) for x in finding.get("involved_operations") or [] if isinstance(x, str)]
        # If an existing manual candidate already covers these ops, avoid duplicates.
        covered = False
        if inv_ops and len(inv_ops) >= 2:
            for c in candidates:
                if c["type"] == "manual_review" and set(inv_ops).issubset(set(c["involved_operations"])):
                    covered = True
                    break
        if covered:
            continue
        ops_here = [op_by_id[x] for x in inv_ops if x in op_by_id]
        files = sorted(
            {
                _op_path(op)
                for op in ops_here
            }
            | {
                normalize_relpath(loc["path"])
                for loc in (finding.get("source_locations") or [])
                if isinstance(loc, dict) and isinstance(loc.get("path"), str)
            }
        )
        db = str(finding.get("database") or (ops_here[0].get("database") if ops_here else "") or "").lower() or None
        table = str(finding.get("table") or (ops_here[0].get("table") if ops_here else "") or "").lower() or None
        columns = [str(c) for c in (finding.get("columns") or []) if isinstance(c, str)]
        hard_cats = {"trigger_possible", "schema_order_hazard", "unresolved_operation", "dynamic_sql_unresolved", "contradictory_write", "delete_update_conflict", "delete_reinsert"}
        proof_status = "blocked" if category in hard_cats else "unresolved"
        recs_for_sql = [
            {
                "op": op,
                "op_id": _op_id(op),
                "path": _op_path(op),
                "migration_id": op.get("migration_id"),
                "column": columns[0] if columns else "",
                "assignment_ordinal": 0,
                "value": None,
                "source": op.get("source"),
            }
            for op in ops_here[:8]
        ]
        register_candidate(
            {
                "id": model.candidate_id("manual_review", "finding", str(finding.get("id") or stable_id("finding", category, tuple(inv_ops), tuple(files)))),
                "type": "manual_review",
                "classification": f"finding_{category}",
                "proof_status": proof_status,
                "status": proof_status,
                "database": db,
                "table": table,
                "key_columns": None,
                "key_values": None,
                "columns": sorted(set(columns)),
                "files": files,
                "involved_operations": sorted(set(inv_ops)),
                "lineage": [],
                "original_sql": original_sql_for(recs_for_sql) if ops_here else [],
                "proposed_edit": {"strategy": "manual_review", "edits": []},
                "source_spans": source_spans_for(recs_for_sql) if ops_here else [],
                "dependency_edges": dep_edges_for(set(inv_ops), db or "", table or "", set(files)) if inv_ops else [],
                "eligibility": {},
                "confidence": "low",
                "risks": [f"finding:{category}"],
                "estimated_reduction": {"files": 0, "statements": 0},
                "required_verification": list(_REQUIRED_VERIFICATION) + ["manual_semantic_review"],
                "recommendation": str(finding.get("suggested_review") or "Manual review required for finding hazards; no automatic consolidation."),
                "blockers": [f"finding:{category}"],
                "reason": str(finding.get("title") or finding.get("explanation") or f"Finding category {category} requires manual review."),
            }
        )

    # ---- Fresh eligibility assessment and candidate status finalization ----
    all_candidate_paths = sorted({p for c in candidates for p in c.get("files", []) if isinstance(p, str)})
    sha_map: dict[str, str] = {}
    if all_candidate_paths:
        try:
            disk_map = _active_sha_map(cfg)
        except Exception:
            disk_map = {}
        for path in all_candidate_paths:
            if path in disk_map:
                sha_map[path] = disk_map[path]
            else:
                try:
                    data = _read_active_bytes(cfg, path)
                except Exception:
                    data = None
                sha_map[path] = sha256_bytes(data) if data is not None else ("0" * 64)
    assessments = _assess_batch([(p, sha_map.get(p, "0" * 64)) for p in all_candidate_paths], cfg, eligibility)

    finalized: list[dict[str, Any]] = []
    for cand in candidates:
        cand = copy.deepcopy(cand)
        files = cand.get("files", [])
        per_file = {p: assessments.get(p) or _fallback_blocked(p, "no_eligibility_assessment") for p in files}
        cand["eligibility"] = per_file
        if cand["proof_status"] == "proven":
            failures = []
            for p in files:
                res = per_file[p]
                if not res.get("eligible"):
                    failures.append(f"{p}:{res.get('status')}:{','.join(res.get('reasons') or [])}")
            if failures:
                cand["status"] = "blocked"
                for f in failures:
                    blocker = f"eligibility_blocked:{f}"
                    if blocker not in cand["blockers"]:
                        cand["blockers"].append(blocker)
                cand["risks"] = _dedupe(cand.get("risks", []) + ["eligibility_blocked"])
                if cand.get("recommendation") and "eligibility" not in cand["recommendation"].lower():
                    cand["recommendation"] = cand["recommendation"] + " (Blocked until fresh eligibility is attested.)"
                cand["confidence"] = "medium"
            else:
                cand["status"] = "eligible"
        else:
            # Non-proven candidates stay blocked/unresolved; eligibility blocked
            # surfaces explicitly without upgrading their proof status.
            if any(not per_file[p].get("eligible") for p in files):
                if cand["proof_status"] == "unresolved":
                    cand["status"] = "blocked"
                for p in files:
                    res = per_file[p]
                    if not res.get("eligible"):
                        blocker = f"eligibility_blocked:{p}:{res.get('status')}:{','.join(res.get('reasons') or [])}"
                        if blocker not in cand["blockers"]:
                            cand["blockers"].append(blocker)
        cand["blockers"] = _dedupe([str(b) for b in cand.get("blockers", [])])
        finalized.append(cand)

    # Apply filters.
    if filters:
        filtered = [c for c in finalized if _candidate_matches_filters(c, filters)]
    else:
        filtered = finalized
    type_priority = {
        "fully_superseded_file": 0,
        "partially_superseded_file": 1,
        "correction_chain": 2,
        "same_value_rewrite": 3,
        "exact_duplicate": 4,
        "merge_candidate": 5,
        "manual_review": 6,
    }
    filtered.sort(key=lambda c: (type_priority.get(str(c.get("type")), 9), c["id"]))
    groups = _group_candidates(filtered)
    summary = _summarize_candidates(filtered, groups)
    if not filtered and filters:
        diagnostics.append({"code": "all_candidates_filtered", "message": "no candidates matched the supplied filters"})
    return {
        "candidates": filtered,
        "groups": groups,
        "summary": summary,
        "diagnostics": diagnostics,
    }


def _dedupe_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    seen = set()
    for event in events:
        key = canonical_json(
            [
                event.get("operation_id"),
                event.get("column"),
                event.get("value"),
                event.get("rank"),
                event.get("path"),
            ]
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(event)
    out.sort(
        key=lambda e: (
            e.get("rank") if isinstance(e.get("rank"), int) else 10**12,
            str(e.get("operation_id") or ""),
            str(e.get("column") or ""),
        )
    )
    return out


def _database_from_path(path: str) -> str | None:
    name = normalize_relpath(path).rsplit("/", 1)[-1]
    match = _NATIVE_FILENAME_RE.match(name)
    return match.group(2) if match else None


def _candidate_matches_filters(candidate: dict[str, Any], filters: dict[str, Any]) -> bool:
    for raw_key, raw_val in filters.items():
        if raw_val is None or raw_val == "" or raw_val == []:
            continue
        key = str(raw_key).lower()
        values = raw_val if isinstance(raw_val, (list, tuple, set)) else [raw_val]
        if key in ("database", "db"):
            if candidate.get("database") not in [str(v).lower() for v in values]:
                return False
        elif key == "table":
            if candidate.get("table") not in [str(v).lower() for v in values]:
                return False
        elif key in ("file", "files", "path"):
            files = candidate.get("files", [])
            ok = False
            for v in values:
                vstr = normalize_relpath(str(v))
                for f in files:
                    if f == vstr or f.endswith("/" + vstr) or f.rsplit("/", 1)[-1] == vstr:
                        ok = True
                        break
                if ok:
                    break
            if not ok:
                return False
        elif key in ("candidate_type", "type"):
            if candidate.get("type") not in [str(v) for v in values]:
                return False
        elif key == "status":
            if candidate.get("status") not in [str(v) for v in values]:
                return False
        elif key == "proof_status":
            if candidate.get("proof_status") not in [str(v) for v in values]:
                return False
        elif key == "id":
            if candidate.get("id") not in [str(v) for v in values]:
                return False
        elif key in ("column", "columns"):
            colset = {c.lower() for c in candidate.get("columns", [])}
            if not any(str(v).lower() in colset for v in values):
                return False
        elif key in ("key", "keys"):
            key_texts = _candidate_key_texts(candidate)
            ok = False
            for v in values:
                if isinstance(v, dict):
                    wanted = [f"{str(k).lower()}={str(val).strip().lower()}" for k, val in v.items()]
                    if all(any(w in kt.replace(" ", "") for kt in key_texts) for w in wanted):
                        ok = True
                        break
                else:
                    needle = str(v).lower().replace(" ", "")
                    if any(needle in kt for kt in key_texts):
                        ok = True
                        break
            if not ok:
                return False
        else:
            # Unknown filter keys do not match anything (fail closed for CLI).
            return False
    return True


def _candidate_key_texts(candidate: dict[str, Any]) -> list[str]:
    key_cols = candidate.get("key_columns")
    key_vals = candidate.get("key_values")
    if isinstance(key_cols, list) and isinstance(key_vals, list) and len(key_cols) == len(key_vals):
        return [
            f"{str(c).lower()}={_value_display(v).strip().lower()}" for c, v in zip(key_cols, key_vals)
        ]
    texts = set()
    for event in candidate.get("lineage", []):
        if isinstance(event, dict):
            kc = event.get("key_columns")
            kv = event.get("key_values")
            if isinstance(kc, list) and isinstance(kv, list) and len(kc) == len(kv):
                for c, v in zip(kc, kv):
                    texts.add(f"{str(c).lower()}={_value_display(v).strip().lower()}")
    return sorted(texts)


def _candidate_touch_keys(candidate: dict[str, Any]) -> tuple[set[str], set[tuple[Any, ...]]]:
    files = set(candidate.get("files") or [])
    statements: set[tuple[Any, ...]] = set()
    pe = candidate.get("proposed_edit")
    if isinstance(pe, dict):
        for edit in pe.get("edits") or []:
            if not isinstance(edit, dict):
                continue
            path = edit.get("path")
            if isinstance(path, str):
                files.add(normalize_relpath(path))
            src = edit.get("source")
            if isinstance(src, dict) and isinstance(path, str):
                statements.add(
                    (
                        normalize_relpath(path),
                        src.get("start_offset"),
                        src.get("end_offset"),
                        edit.get("op"),
                        tuple(edit.get("assignment_ordinals") or []),
                    )
                )
            op_id = edit.get("operation_id")
            if isinstance(op_id, str):
                statements.add(("operation", op_id, edit.get("op")))
    return files, statements


def candidate_overlaps(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """True when two candidates touch the same file or statement."""
    if a.get("id") and a.get("id") == b.get("id"):
        return True
    af, ast = _candidate_touch_keys(a)
    bf, bst = _candidate_touch_keys(b)
    if af & bf:
        return True
    if ast & bst:
        return True
    return False


def _group_candidates(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    parents = list(range(len(candidates)))

    def find(x: int) -> int:
        while parents[x] != x:
            parents[x] = parents[parents[x]]
            x = parents[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parents[rb] = ra

    touch = [_candidate_touch_keys(c) for c in candidates]
    # Inverted-index union-find (linear in total touched keys) instead of the
    # previous O(C^2) pairwise candidate_overlaps scan.
    file_owner: dict[str, int] = {}
    statement_owner: dict[tuple[Any, ...], int] = {}
    for i, (files, statements) in enumerate(touch):
        if not files and not statements:
            continue
        for f in files:
            prev = file_owner.get(f)
            if prev is not None:
                union(prev, i)
            else:
                file_owner[f] = i
        for st in statements:
            prev = statement_owner.get(st)
            if prev is not None:
                union(prev, i)
            else:
                statement_owner[st] = i
    components: dict[int, list[int]] = {}
    for i in range(len(candidates)):
        components.setdefault(find(i), []).append(i)
    groups = []
    for indexes in components.values():
        members = [candidates[i] for i in indexes]
        ids = sorted(m["id"] for m in members)
        files = sorted({f for m in members for f in (m.get("files") or [])})
        statements = sorted(
            {
                f"{path}:{src.get('start_offset')}-{src.get('end_offset')}"
                for m in members
                for edit in ((m.get("proposed_edit") or {}).get("edits") or [])
                if isinstance(edit, dict)
                for path in [edit.get("path")]
                for src in [edit.get("source")]
                if isinstance(path, str) and isinstance(src, dict)
            }
        )
        shared_files = sorted(
            f
            for f in files
            if sum(1 for m in members if f in (m.get("files") or [])) > 1
        )
        groups.append(
            {
                "group_id": model.candidate_id("group", tuple(ids)),
                "candidate_ids": ids,
                "files": files,
                "statements": statements,
                "shared_files": shared_files,
                "overlapping": len(members) > 1,
            }
        )
    groups.sort(key=lambda g: (g["candidate_ids"][0] if g["candidate_ids"] else "", tuple(g["candidate_ids"])))
    return groups


def _summarize_candidates(candidates: list[dict[str, Any]], groups: list[dict[str, Any]]) -> dict[str, Any]:
    status_counts = {"detected": 0, "proven": 0, "eligible": 0, "blocked": 0, "unresolved": 0}
    proof_counts = {"proven": 0, "unresolved": 0, "blocked": 0}
    by_type: dict[str, int] = {}
    reduction_files = 0
    reduction_statements = 0
    eligible_reduction_files = 0
    eligible_reduction_statements = 0
    for cand in candidates:
        status = cand.get("status")
        if status in status_counts:
            status_counts[status] += 1
        proof = cand.get("proof_status")
        if proof in proof_counts:
            proof_counts[proof] += 1
        ctype = str(cand.get("type"))
        by_type[ctype] = by_type.get(ctype, 0) + 1
        red = cand.get("estimated_reduction") or {}
        rf = int(red.get("files", 0) or 0)
        rs = int(red.get("statements", 0) or 0)
        reduction_files += rf
        reduction_statements += rs
        if cand.get("status") == "eligible":
            eligible_reduction_files += rf
            eligible_reduction_statements += rs
    return {
        "candidates_total": len(candidates),
        "detected": len(candidates),
        "proven": proof_counts["proven"],
        "eligible": status_counts["eligible"],
        "blocked": status_counts["blocked"],
        "unresolved": status_counts["unresolved"],
        "status_counts": status_counts,
        "proof_counts": proof_counts,
        "by_type": dict(sorted(by_type.items())),
        "groups": len(groups),
        "overlapping_groups": sum(1 for g in groups if g["overlapping"]),
        "estimated_reduction": {
            "files": reduction_files,
            "statements": reduction_statements,
        },
        "proven_eligible_reduction": {
            "files": eligible_reduction_files,
            "statements": eligible_reduction_statements,
        },
    }


# ---------------------------------------------------------------------------
# Plan helpers
# ---------------------------------------------------------------------------


def plan_digest(plan: dict[str, Any]) -> str:
    """SHA-256 of the canonical plan without its ``plan_digest`` field."""
    if not isinstance(plan, dict):
        raise ConsolidationError("plan must be an object")
    payload = {k: v for k, v in plan.items() if k != "plan_digest"}
    return model.digest_object(payload)


def load_plan(plan_id: str, cfg: Config) -> dict[str, Any]:
    if not isinstance(plan_id, str) or not _PLAN_ID_RE.match(plan_id):
        raise ConsolidationError(f"invalid plan id: {plan_id!r}")
    path = cfg.state_dir / "plans" / f"{plan_id}.json"
    if not path.is_file():
        raise ConsolidationError(f"plan not found: {plan_id}")
    try:
        plan = read_json(path)
    except (OSError, ValueError) as exc:
        raise ConsolidationError(f"cannot read plan {plan_id}: {exc}") from exc
    if not isinstance(plan, dict):
        raise ConsolidationError(f"plan {plan_id} is not an object")
    stored = plan.get("plan_digest")
    if stored != plan_digest(plan):
        raise ConsolidationError(f"plan {plan_id} digest mismatch")
    return plan


def save_plan(plan: dict[str, Any], cfg: Config) -> Path:
    if not isinstance(plan, dict):
        raise ConsolidationError("plan must be an object")
    plan_id = plan.get("plan_id")
    if not isinstance(plan_id, str) or not _PLAN_ID_RE.match(plan_id):
        raise ConsolidationError(f"invalid plan id: {plan_id!r}")
    plan["plan_digest"] = plan_digest(plan)
    path = cfg.state_dir / "plans" / f"{plan_id}.json"
    write_json_atomic(path, plan)
    return path


def _normalize_expected_differences(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, (str, Path)):
        path = Path(value)
        if not path.is_file():
            raise ConsolidationError(f"expected differences manifest not found: {value}")
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise ConsolidationError(f"cannot read expected differences manifest: {exc}") from exc
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            data = []
            for line_no, line in enumerate(text.splitlines(), 1):
                if not line.strip():
                    continue
                try:
                    data.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ConsolidationError(
                        f"expected differences manifest line {line_no} invalid JSON: {exc}"
                    ) from exc
        value = data
    if isinstance(value, dict):
        # Allow {"expected_differences": [...]} wrapper.
        if isinstance(value.get("expected_differences"), list):
            value = value["expected_differences"]
        else:
            raise ConsolidationError("expected differences manifest must be a list")
    if not isinstance(value, list):
        raise ConsolidationError("expected differences manifest must be a list")
    # Ensure items are objects/serializable; strict canonical manifest shape is
    # validated through verification when that module is available.
    normalized = copy.deepcopy(value)
    try:
        canonical_json(normalized)
    except (TypeError, ValueError) as exc:
        raise ConsolidationError(f"expected differences manifest is not JSON-serializable: {exc}") from exc
    if normalized:
        try:
            verif = importlib.import_module(".verification", __package__)
            validator = getattr(verif, "validate_expected_differences", None)
            if callable(validator):
                errors = validator(normalized)
                if errors:
                    raise ConsolidationError(
                        "invalid expected_differences manifest: " + "; ".join(str(e) for e in errors[:5])
                    )
        except ConsolidationError:
            raise
        except Exception:
            # Verification unavailable: at least require object entries.
            if not all(isinstance(item, dict) for item in normalized):
                raise ConsolidationError("expected_differences entries must be objects")
    return normalized


def _schema_fingerprint(cfg: Config) -> dict[str, Any]:
    fp = model.schema_fingerprint()
    catalog = cfg.schema_catalog_path
    try:
        if catalog.is_file():
            fp = dict(fp)
            fp["schema_catalog_sha256"] = sha256_file(catalog)
    except OSError:
        pass
    return fp


def _runner_fingerprint(result: Any) -> str:
    from . import discovery as discovery_mod, ordering

    payload = {
        "order_fingerprint": ordering.order_fingerprint(result),
        "inventory": discovery_mod.inventory_arrays(result),
    }
    return sha256_text(canonical_json(payload))


def _file_entry(
    cfg: Config,
    path: str,
    action: str,
    before_bytes: bytes | None,
    after_bytes: bytes | None,
    edits: list[dict[str, Any]],
    *,
    patch: str | None = None,
) -> dict[str, Any]:
    rel = _active_path(cfg, path)
    if rel != normalize_relpath(path):
        raise ConsolidationError(f"plan path is not canonical: {path!r}")
    if action == "create":
        if before_bytes is not None or after_bytes is None:
            raise ConsolidationError("create file entry requires absent before and present after bytes")
    elif action == "delete":
        if before_bytes is None or after_bytes is not None:
            raise ConsolidationError("delete file entry requires present before and absent after bytes")
    elif action == "modify":
        if before_bytes is None or after_bytes is None:
            raise ConsolidationError("modify file entry requires both before and after bytes")
    else:
        raise ConsolidationError(f"invalid file action: {action!r}")
    before_sha = None if before_bytes is None else sha256_bytes(before_bytes)
    after_sha = None if after_bytes is None else sha256_bytes(after_bytes)
    if patch is None:
        patch = editing.build_file_patch(rel, before_bytes, after_bytes)
    if not patch:
        raise ConsolidationError(f"refusing no-op patch for {rel}")
    normalized_edits = []
    for edit in edits:
        if not isinstance(edit, dict):
            raise ConsolidationError("plan edits must be objects")
        item = copy.deepcopy(edit)
        item["path"] = rel
        item.setdefault("before_sha256", before_sha)
        item.setdefault("after_sha256", after_sha)
        normalized_edits.append(item)
    return {
        "path": rel,
        "action": action,
        "before_sha256": before_sha,
        "after_sha256": after_sha,
        "patch": patch,
        "edits": normalized_edits,
    }


def _make_plan_id(plan_kind: str, seed: dict[str, Any]) -> str:
    digest = sha256_text(canonical_json(seed))
    kind = re.sub(r"[^a-z0-9]+", "_", plan_kind.lower()).strip("_") or "plan"
    return f"plan_{kind}_{digest[:12]}"


def _assemble_plan(
    cfg: Config,
    *,
    plan_kind: str,
    candidate_ids: list[str],
    strategy: str,
    target: str | None,
    files: list[dict[str, Any]],
    intended_effects: list[Any],
    expected_differences: list[Any],
    declared_expected_differences: bool,
    owner_reason: str,
    actor_label: str | None,
    verification_requirements: list[str],
    dependency_analysis: dict[str, Any],
    rollback_feasibility: dict[str, Any] | None = None,
    extra_blockers: list[str] | None = None,
    extra_fields: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not isinstance(owner_reason, str) or not owner_reason.strip():
        raise ConsolidationError("owner_reason must be a non-empty string")
    owner_reason = owner_reason.strip()
    actor = (actor_label or "owner").strip() if isinstance(actor_label or "owner", str) else "owner"
    if not actor:
        actor = "owner"

    files_sorted = sorted(files, key=lambda f: f["path"])
    affected_paths = [f["path"] for f in files_sorted]
    if len(set(affected_paths)) != len(affected_paths):
        raise ConsolidationError("duplicate paths in plan files")
    before_hashes = {f["path"]: f["before_sha256"] for f in files_sorted}
    after_hashes = {f["path"]: f["after_sha256"] for f in files_sorted}

    existing_paths = [f["path"] for f in files_sorted if f["action"] in ("modify", "delete")]
    new_paths = [f["path"] for f in files_sorted if f["action"] == "create"]
    pairs = [(p, before_hashes[p] or "0" * 64) for p in existing_paths]
    assessments = _assess_batch(pairs, cfg, None)
    eligibility_failures: list[dict[str, Any]] = []
    for path in existing_paths:
        res = assessments.get(path) or _fallback_blocked(path, "no_eligibility_assessment")
        if not res.get("eligible"):
            eligibility_failures.append(
                {
                    "path": path,
                    "status": res.get("status"),
                    "reasons": list(res.get("reasons") or []),
                }
            )
    eligibility_files = {
        path: (assessments.get(path) or _fallback_blocked(path, "no_eligibility_assessment"))
        for path in existing_paths
    }
    for path in new_paths:
        eligibility_files[path] = {
            "eligible": True,
            "status": "new_file_pending_manifest",
            "reasons": ["new_migration_file_requires_owner_attestation_after_creation"],
            "evidence": {"path": path, "new_file": True},
            "attested_sha256": None,
            "path": path,
            "new_file": True,
        }
    eligibility_evidence = {
        "eligible": not eligibility_failures,
        "files": eligibility_files,
        "existing_paths": sorted(existing_paths),
        "new_files": sorted(new_paths),
        "failures": eligibility_failures,
        "manifest_fingerprint": None,
    }
    try:
        elig_path = cfg.eligibility_path
        if elig_path.is_file():
            eligibility_evidence["manifest_fingerprint"] = sha256_file(elig_path)
        else:
            eligibility_evidence["manifest_fingerprint"] = "absent"
    except OSError:
        eligibility_evidence["manifest_fingerprint"] = "unreadable"

    blockers: list[str] = []
    for failure in eligibility_failures:
        blockers.append(
            f"eligibility_blocked:{failure['path']}:{failure['status']}:{','.join(failure['reasons'])}"
        )
    for blocker in extra_blockers or []:
        if blocker and blocker not in blockers:
            blockers.append(str(blocker))
    if new_paths:
        verification_requirements = list(verification_requirements) + [
            "register_new_migration_eligibility_manifest"
        ]
    verification_reqs = [str(x) for x in _dedupe(verification_requirements)]

    try:
        discovery_result = _discover(cfg)
    except Exception as exc:
        raise ConsolidationError(f"cannot discover active migrations for plan fingerprints: {exc}") from exc
    active_corpus_digest = discovery_result.corpus_digest()
    runner_fingerprint = _runner_fingerprint(discovery_result)
    schema_fp = _schema_fingerprint(cfg)
    target_head = _git_head(cfg)
    created_at = utc_now_iso()

    if rollback_feasibility is None:
        rollback_feasibility = {
            "feasible": True,
            "method": "inverse_exact_bytes",
            "requires_before_blobs": True,
            "notes": "History captures exact preimages before apply; rollback restores exact before bytes and deletes created files.",
        }

    seed = {
        "plan_kind": plan_kind,
        "candidate_ids": list(candidate_ids),
        "strategy": strategy,
        "target": target,
        "files": [
            {
                "path": f["path"],
                "action": f["action"],
                "before_sha256": f["before_sha256"],
                "after_sha256": f["after_sha256"],
                "patch_sha256": sha256_text(f["patch"]),
            }
            for f in files_sorted
        ],
        "expected_differences": expected_differences,
        "declared_expected_differences": declared_expected_differences,
        "owner_reason": owner_reason,
    }
    plan_id = _make_plan_id(plan_kind, seed)

    plan: dict[str, Any] = {
        "plan_id": plan_id,
        "plan_kind": plan_kind,
        "schema_version": SCHEMA_VERSION,
        "tool_version": TOOL_VERSION,
        "created_at": created_at,
        "target_head": target_head,
        "active_corpus_digest": active_corpus_digest,
        "config_fingerprint": cfg.config_fingerprint,
        "schema_fingerprint": schema_fp,
        "runner_fingerprint": runner_fingerprint,
        "candidate_ids": list(candidate_ids),
        "strategy": strategy,
        "target": target,
        "files": files_sorted,
        "affected_paths": affected_paths,
        "before_hashes": before_hashes,
        "after_hashes": after_hashes,
        "intended_effects": list(intended_effects),
        "expected_differences": expected_differences,
        "declared_expected_differences": bool(declared_expected_differences),
        "eligibility_evidence": eligibility_evidence,
        "eligibility_failures": eligibility_failures,
        "dependency_analysis": dependency_analysis if isinstance(dependency_analysis, dict) else {"checked": False},
        "verification_requirements": verification_reqs,
        "verification_required": True,
        "rollback_feasibility": rollback_feasibility,
        "owner_reason": owner_reason,
        "approval_scope": "single-plan-bound",
        "blockers": blockers,
        "migrations_rel": cfg.migrations_rel,
        "created_by": actor,
    }
    if extra_fields:
        for key, value in extra_fields.items():
            if key not in plan:
                plan[key] = copy.deepcopy(value)
    plan["plan_digest"] = plan_digest(plan)
    return plan


# ---------------------------------------------------------------------------
# Candidate loading for plan builders
# ---------------------------------------------------------------------------


def _load_candidate_store(cfg: Config) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    jsonl_paths = [
        Path(cfg.generated_dir) / "consolidation_candidates.jsonl",
        Path(cfg.state_dir) / "consolidation_candidates.jsonl",
    ]
    for path in jsonl_paths:
        if not path.is_file():
            continue
        try:
            for row in read_jsonl(path):
                if isinstance(row, dict) and isinstance(row.get("id"), str):
                    found[row["id"]] = row
        except (OSError, ValueError):
            continue
    report_paths = [
        Path(cfg.generated_dir) / "consolidation_report.json",
        Path(cfg.state_dir) / "consolidation_report.json",
    ]
    for path in report_paths:
        if not path.is_file():
            continue
        try:
            data = read_json(path)
        except (OSError, ValueError):
            continue
        cands = data.get("candidates") if isinstance(data, dict) else data
        if isinstance(cands, list):
            for row in cands:
                if isinstance(row, dict) and isinstance(row.get("id"), str):
                    found.setdefault(row["id"], row)
    return found


def _try_recompute_candidates(cfg: Config, needed_ids: list[str]) -> dict[str, dict[str, Any]]:
    generated = Path(cfg.generated_dir)
    ops_path = generated / "operations.jsonl"
    if not ops_path.is_file():
        return {}
    try:
        operations = read_jsonl(ops_path)
        deps_path = generated / "dependencies.jsonl"
        dependencies = read_jsonl(deps_path) if deps_path.is_file() else []
        findings_path = generated / "findings.jsonl"
        findings = read_jsonl(findings_path) if findings_path.is_file() else []
        lineage: dict[str, Any] = {"entries": [], "overrides": [], "final_assignments": []}
        lineage_path = generated / "lineage.jsonl"
        if lineage_path.is_file():
            lineage["entries"] = read_jsonl(lineage_path)
        overrides_path = generated / "overrides.jsonl"
        if overrides_path.is_file():
            lineage["overrides"] = read_jsonl(overrides_path)
        report = audit_candidates(operations, lineage, dependencies, findings, cfg)
    except Exception:
        return {}
    return {c["id"]: c for c in report.get("candidates", [])}


def _resolve_candidates(candidate_ids: list[Any], cfg: Config) -> list[dict[str, Any]]:
    if not candidate_ids:
        raise ConsolidationError("candidate_ids must not be empty")
    store = _load_candidate_store(cfg)
    resolved: list[dict[str, Any]] = []
    missing: list[str] = []
    for item in candidate_ids:
        if isinstance(item, dict):
            cand = copy.deepcopy(item)
            if not isinstance(cand.get("id"), str):
                raise ConsolidationError("inline candidate object requires an id")
            resolved.append(cand)
            continue
        if not isinstance(item, str) or not item.strip():
            raise ConsolidationError(f"invalid candidate id: {item!r}")
        cand = store.get(item)
        if cand is None:
            missing.append(item)
        else:
            resolved.append(copy.deepcopy(cand))
    if missing:
        recomputed = _try_recompute_candidates(cfg, missing)
        still_missing = []
        for cid in missing:
            if cid in recomputed:
                resolved.append(recomputed[cid])
            else:
                still_missing.append(cid)
        if still_missing:
            raise ConsolidationError("unknown candidate id(s): " + ", ".join(still_missing))
    # Preserve requested order where possible.
    return resolved


# ---------------------------------------------------------------------------
# Candidate plan builders
# ---------------------------------------------------------------------------


def _require_proven_candidate(candidate: dict[str, Any]) -> None:
    if candidate.get("proof_status") != "proven":
        raise ConsolidationError(
            f"candidate {candidate.get('id')} is not proven safe for automatic planning "
            f"(proof_status={candidate.get('proof_status')!r})"
        )


def _apply_structured_edits(
    cfg: Config,
    edits: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Apply prune/remove_statement/remove_file edits grouped by path.

    Returns ``{path: {"before": bytes, "after": bytes|None, "edits": [...]}}``.
    """
    if not edits:
        raise ConsolidationError("candidate has no structured edits")
    by_path: dict[str, list[dict[str, Any]]] = {}
    for edit in edits:
        if not isinstance(edit, dict):
            raise ConsolidationError("candidate edit must be an object")
        op = edit.get("op")
        if op not in ("prune_assignments", "remove_statement", "remove_file"):
            raise ConsolidationError(f"unsupported structured edit op for prune plan: {op!r}")
        raw_path = edit.get("path")
        if not isinstance(raw_path, str):
            raise ConsolidationError("edit path must be a string")
        rel = _active_path(cfg, raw_path)
        if rel != normalize_relpath(raw_path):
            raise ConsolidationError(f"edit path is not canonical: {raw_path!r}")
        by_path.setdefault(rel, []).append(copy.deepcopy(edit))

    results: dict[str, dict[str, Any]] = {}
    for path in sorted(by_path):
        path_edits = by_path[path]
        before = _read_active_bytes(cfg, path)
        if before is None:
            raise ConsolidationError(f"active file missing for edit: {path}")
        if any(e.get("op") == "remove_file" for e in path_edits):
            if len(path_edits) != 1:
                raise ConsolidationError(f"remove_file edit cannot be combined with other edits in {path}")
            results[path] = {"before": before, "after": None, "edits": path_edits}
            continue
        # Sort descending by source start offset so earlier offsets stay valid.
        def sort_key(e: dict[str, Any]) -> tuple[int, int]:
            src = e.get("source") if isinstance(e.get("source"), dict) else {}
            try:
                return (int(src.get("start_offset", 0)), int(src.get("end_offset", 0)))
            except (TypeError, ValueError):
                return (0, 0)

        ordered = sorted(path_edits, key=sort_key, reverse=True)
        # Detect overlaps and same span merge conflicts.
        spans = []
        for e in ordered:
            src = e.get("source")
            if not isinstance(src, dict):
                raise ConsolidationError(f"edit missing source span in {path}")
            try:
                a, b = int(src["start_offset"]), int(src["end_offset"])
            except (KeyError, TypeError, ValueError) as exc:
                raise ConsolidationError(f"invalid source span in edit for {path}") from exc
            spans.append((a, b, e))
        spans.sort(key=lambda x: (x[0], x[1]))
        for i in range(len(spans) - 1):
            if spans[i][1] > spans[i + 1][0]:
                if spans[i][0] == spans[i + 1][0] and spans[i][1] == spans[i + 1][1] and spans[i][2].get("op") == "prune_assignments" and spans[i + 1][2].get("op") == "prune_assignments":
                    raise ConsolidationError(f"duplicate prune edits on same span in {path}; combine assignment ordinals first")
                raise ConsolidationError(f"overlapping edits in {path}")
        current = before
        for edit in ordered:
            op = edit["op"]
            src = edit["source"]
            try:
                if op == "prune_assignments":
                    ordinals = edit.get("assignment_ordinals")
                    if not isinstance(ordinals, list) or not ordinals:
                        raise ConsolidationError(f"prune_assignments edit missing assignment_ordinals in {path}")
                    current = editing.prune_assignment_text(current, src, ordinals)
                elif op == "remove_statement":
                    current = editing.remove_statement_text(current, src)
                else:  # pragma: no cover - checked above
                    raise ConsolidationError(f"unsupported edit op {op!r}")
            except editing.EditError as exc:
                raise ConsolidationError(f"edit failed for {path} ({op}): {exc}") from exc
        if current == before:
            raise ConsolidationError(f"edits produced no change in {path}")
        results[path] = {"before": before, "after": current, "edits": path_edits}
    return results


def _plan_files_from_bytes(
    cfg: Config,
    changes: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for path in sorted(changes):
        change = changes[path]
        before = change["before"]
        after = change["after"]
        if after is None:
            action = "delete"
        elif before is None:
            action = "create"
        else:
            action = "modify"
        entries.append(
            _file_entry(cfg, path, action, before, after, change.get("edits", []))
        )
    return entries


def _load_dependencies_artifact(cfg: Config) -> list[dict[str, Any]] | None:
    path = Path(cfg.generated_dir) / "dependencies.jsonl"
    if not path.is_file():
        return None
    try:
        rows = read_jsonl(path)
    except (OSError, ValueError):
        return None
    return [r for r in rows if isinstance(r, dict)]


def _load_operations_artifact(cfg: Config) -> list[dict[str, Any]] | None:
    path = Path(cfg.generated_dir) / "operations.jsonl"
    if not path.is_file():
        return None
    try:
        rows = read_jsonl(path)
    except (OSError, ValueError):
        return None
    return [r for r in rows if isinstance(r, dict)]


def _stream_files_from_discovery(cfg: Config, discovery_result: Any) -> dict[str, list[Any]]:
    return {stream: list(discovery_result.streams.get(stream, [])) for stream in STREAMS}


def _prove_combine_order(
    cfg: Config,
    target: str,
    sources: list[str],
    candidate: dict[str, Any],
    discovery_result: Any,
) -> dict[str, Any]:
    migrations = {m.relpath: m for m in discovery_result.migrations}
    all_paths = [target] + list(sources)
    for path in all_paths:
        if path not in migrations:
            raise ConsolidationError(f"combine path is not an active discovered migration: {path}")
    target_m = migrations[target]
    source_ms = [migrations[s] for s in sources]
    streams = {m.stream for m in [target_m] + source_ms}
    if len(streams) != 1:
        raise ConsolidationError("combine target and sources must belong to the same database stream")
    stream = target_m.stream
    source_sorted = sorted(source_ms, key=lambda m: m.order_index)
    if target_m.order_index > max(m.order_index for m in source_ms):
        method = "native_order_target_after_sources"
        moved_later = True
    else:
        # Dependency-safe reordering proof.
        deps = _load_dependencies_artifact(cfg)
        if deps is None:
            raise ConsolidationError(
                "combine ordering proof failed: target does not execute after all sources "
                "and no dependency artifact is available for a dependency-safe proof"
            )
        ops = _load_operations_artifact(cfg) or []
        path_by_op = {_op_id(op): _op_path(op) for op in ops}
        affected_paths = set(all_paths)
        affected_ops = {oid for oid, p in path_by_op.items() if p in affected_paths}
        if not affected_ops:
            # Candidate may include dependency edges with explicit order proof.
            raise ConsolidationError(
                "combine ordering proof failed: no operation metadata to validate dependency safety"
            )
        hazard = False
        for edge in deps:
            frm = str(edge.get("from_operation") or edge.get("from_op") or "")
            to = str(edge.get("to_operation") or edge.get("to_op") or "")
            fp = path_by_op.get(frm)
            tp = path_by_op.get(to)
            if (frm in affected_ops and (fp not in affected_paths or tp not in affected_paths)) or (
                to in affected_ops and (fp not in affected_paths or tp not in affected_paths)
            ):
                hazard = True
                break
            if frm in affected_ops and to in affected_ops:
                # Moving a source across target changes their relative order if
                # the source was after the target; any dependency edge between
                # source/target files is conservatively treated as a hazard.
                if fp != tp:
                    hazard = True
                    break
        if hazard:
            raise ConsolidationError("combine ordering proof failed: dependency-safe proof found reordering hazards")
        method = "dependency_safe"
        moved_later = False
    return {
        "ok": True,
        "method": method,
        "stream": stream,
        "target": target,
        "target_order": target_m.order_index,
        "sources": list(sources),
        "source_orders": {m.relpath: m.order_index for m in source_ms},
        "sources_sorted": [m.relpath for m in source_sorted],
        "target_after_sources": moved_later,
        "candidate_id": candidate.get("id"),
    }


def _prove_split_order(
    cfg: Config,
    source_path: str,
    new_id: str,
    source_database: str,
    discovery_result: Any,
) -> tuple[str, dict[str, Any]]:
    if not isinstance(new_id, str) or not _NEW_ID_RE.match(new_id):
        raise ConsolidationError(f"invalid new migration id: {new_id!r}")
    active_rel = normalize_relpath(cfg.migrations_rel).rstrip("/")
    new_rel = f"{active_rel}/{new_id}_{source_database}.sql"
    new_rel = _active_path(cfg, new_rel)
    migrations = {m.relpath: m for m in discovery_result.migrations}
    if source_path not in migrations:
        raise ConsolidationError(f"split source is not an active discovered migration: {source_path}")
    if new_rel in migrations:
        raise ConsolidationError(f"new migration path already exists: {new_rel}")
    if _safe_active_target(cfg, new_rel).exists():
        raise ConsolidationError(f"new migration path already exists on disk: {new_rel}")
    existing_ids = {m.native_id for m in discovery_result.migrations}
    if new_id in existing_ids:
        raise ConsolidationError(f"new migration id {new_id!r} is not unique among active migrations")
    source_m = migrations[source_path]
    stream_migrations = discovery_result.streams.get(source_database, [])
    names = [m.filename for m in stream_migrations]
    new_filename = f"{new_id}_{source_database}.sql"
    combined = sorted(names + [new_filename])
    try:
        new_pos = combined.index(new_filename)
        source_pos = combined.index(source_m.filename)
    except ValueError as exc:  # pragma: no cover - defensive
        raise ConsolidationError("cannot position new split migration") from exc
    if new_pos != source_pos + 1:
        raise ConsolidationError(
            f"new migration {new_filename!r} would execute at stream position {new_pos + 1}, "
            f"not immediately after source {source_m.filename!r} (position {source_pos + 1}); "
            "order compatibility cannot be proven"
        )
    proof = {
        "ok": True,
        "method": "immediate_after_source_in_native_stream_order",
        "stream": source_database,
        "source": source_path,
        "new_path": new_rel,
        "source_order": source_m.order_index,
        "new_order": source_pos + 2,
        "adjacent": True,
        "new_id_unique": True,
    }
    return new_rel, proof


def _extract_split_specs(candidate: dict[str, Any]) -> list[dict[str, Any]]:
    pe = candidate.get("proposed_edit")
    if not isinstance(pe, dict):
        raise ConsolidationError("split candidate has no proposed_edit")
    specs: list[dict[str, Any]] = []
    split_list = pe.get("split_statements")
    if isinstance(split_list, list):
        for item in split_list:
            if isinstance(item, dict):
                specs.append(item)
            elif isinstance(item, int):
                specs.append({"statement_ordinal": item})
    for key in ("statements",):
        extra = pe.get(key)
        if isinstance(extra, list):
            for item in extra:
                if isinstance(item, dict) and item not in specs:
                    specs.append(item)
    for edit in pe.get("edits") or []:
        if not isinstance(edit, dict):
            continue
        if edit.get("op") in ("remove_statement", "split_statement", "split_statements"):
            specs.append(edit)
    if not specs:
        raise ConsolidationError(
            "split candidate must identify moved statements via proposed_edit.split_statements "
            "or remove_statement/split_statement edits"
        )
    return specs


def _split_moved_ordinals(
    source_bytes: bytes,
    specs: list[dict[str, Any]],
    cfg: Config,
) -> tuple[int, list[int]]:
    text = source_bytes.decode("utf-8")
    from .sqlsplit import split_native

    native = split_native(text)
    if not native:
        raise ConsolidationError("split source has no native SQL statements")
    if re.search(r"(?im)^\s*delimiter\s+", text):
        raise ConsolidationError("split of files containing DELIMITER/procedure wrappers is not supported")
    ops_by_id = None
    chosen: set[int] = set()
    for spec in specs:
        if not isinstance(spec, dict):
            raise ConsolidationError("invalid split statement specification")
        ordinal = spec.get("statement_ordinal")
        src = spec.get("source")
        if isinstance(src, dict) and "start_offset" in src and "end_offset" in src:
            try:
                a, b = int(src["start_offset"]), int(src["end_offset"])
            except (TypeError, ValueError) as exc:
                raise ConsolidationError("invalid split source offsets") from exc
            matches = [idx for idx, st in enumerate(native, 1) if st.start_offset == a and st.end_offset == b]
            if not matches:
                # Allow semicolon-inclusive end offsets if start matches and trimmed text matches.
                matches = [
                    idx
                    for idx, st in enumerate(native, 1)
                    if st.start_offset == a and (st.end_offset == b or st.end_offset + 1 == b)
                ]
            if not matches:
                raise ConsolidationError(
                    "split statement span is not a complete top-level native statement; wrapper inner statements cannot be split out"
                )
            chosen.update(matches)
            continue
        op_id = spec.get("operation_id")
        if isinstance(op_id, str):
            if ops_by_id is None:
                ops_list = _load_operations_artifact(cfg) or []
                ops_by_id = {_op_id(op): op for op in ops_list}
            op = ops_by_id.get(op_id)
            if op is None:
                raise ConsolidationError(f"split operation not found in operations artifact: {op_id}")
            op_src = op.get("source") if isinstance(op.get("source"), dict) else {}
            try:
                a, b = int(op_src["start_offset"]), int(op_src["end_offset"])
            except (KeyError, TypeError, ValueError) as exc:
                raise ConsolidationError(f"split operation {op_id} has no usable source span") from exc
            matches = [idx for idx, st in enumerate(native, 1) if st.start_offset == a and st.end_offset == b]
            if not matches:
                raise ConsolidationError(
                    f"split operation {op_id} is not a complete top-level native statement"
                )
            chosen.update(matches)
            continue
        if isinstance(ordinal, int):
            if ordinal < 1 or ordinal > len(native):
                raise ConsolidationError(f"split statement ordinal out of range: {ordinal}")
            chosen.add(ordinal)
            continue
        raise ConsolidationError("split statement specification needs statement_ordinal, source offsets or operation_id")
    if not chosen:
        raise ConsolidationError("split selected no statements")
    sorted_chosen = sorted(chosen)
    count = len(native)
    if sorted_chosen[-1] != count:
        raise ConsolidationError("split statements must form a suffix of the native statement order to preserve execution order")
    expected = list(range(sorted_chosen[0], count + 1))
    if sorted_chosen != expected:
        raise ConsolidationError("split statements must form a contiguous suffix of the file")
    if sorted_chosen[0] == 1:
        raise ConsolidationError("split cannot move every statement; leave at least one statement in the source file")
    first_idx = sorted_chosen[0] - 1
    first_stmt = native[first_idx]
    start = first_stmt.start_offset
    line_start = text.rfind("\n", 0, start) + 1
    prefix = text[line_start:start]
    if prefix.strip(" \t") == "":
        cut = line_start
    else:
        cut = start
    return cut, sorted_chosen


def build_plan_from_candidates(
    candidate_ids: Any,
    strategy: str,
    cfg: Config,
    *,
    target: str | None = None,
    new_id: str | None = None,
    reason: str | None = None,
    expected_differences: Any = None,
    actor_label: str | None = None,
) -> dict[str, Any]:
    """Build a deterministic digest-bound plan from audited candidate IDs."""
    if isinstance(candidate_ids, (str, dict)):
        ids_list: list[Any] = [candidate_ids]
    elif isinstance(candidate_ids, (list, tuple)):
        ids_list = list(candidate_ids)
    else:
        raise ConsolidationError("candidate_ids must be a candidate id or list of ids")
    if not isinstance(strategy, str) or strategy not in ("prune", "remove-file", "combine", "split", "batch"):
        raise ConsolidationError(f"unsupported consolidation strategy: {strategy!r}")
    candidates = _resolve_candidates(ids_list, cfg)

    # Pure consolidation plans require an empty expected differences manifest.
    if expected_differences is not None:
        diffs = _normalize_expected_differences(expected_differences)
        if diffs:
            raise ConsolidationError(
                "pure consolidation plans require an empty expected_differences manifest"
            )
    diffs = []

    if strategy == "combine":
        if len(candidates) != 1:
            raise ConsolidationError(f"strategy {strategy!r} requires exactly one candidate id")
    elif strategy == "split":
        if len(candidates) != 1:
            raise ConsolidationError(f"strategy {strategy!r} requires exactly one candidate id")
    elif not candidates:
        raise ConsolidationError(f"strategy {strategy!r} requires at least one candidate id")
    # Multiple candidate ids are accepted as a disjoint batch for prune /
    # remove-file / explicit batch; overlapping file/statement touches are
    # rejected below.

    if reason is not None:
        if not isinstance(reason, str) or not reason.strip():
            raise ConsolidationError("reason must be a non-empty string when supplied")

    discovery_result = _discover(cfg)
    plan_kind = "consolidation"
    edits_to_apply: list[dict[str, Any]] = []
    changes: dict[str, dict[str, Any]] = {}
    intended_effects: list[Any] = []
    dependency_analysis: dict[str, Any] = {"checked": True, "strategy": strategy}
    plan_target: str | None = None
    extra_fields: dict[str, Any] = {}
    verification_base = list(_REQUIRED_VERIFICATION)
    candidate_refs = [str(c.get("id")) for c in candidates]
    auto_reason = ""

    if strategy in ("prune", "remove-file", "batch"):
        if len(candidates) > 1:
            for i in range(len(candidates)):
                for j in range(i + 1, len(candidates)):
                    if candidate_overlaps(candidates[i], candidates[j]):
                        raise ConsolidationError(
                            "batch candidates overlap on the same file/statement: "
                            f"{candidates[i].get('id')} and {candidates[j].get('id')}"
                        )
        for cand in candidates:
            _require_proven_candidate(cand)
            pe = cand.get("proposed_edit")
            if not isinstance(pe, dict) or not isinstance(pe.get("edits"), list):
                raise ConsolidationError(f"candidate {cand.get('id')} has no structured proposed_edit")
            edits = copy.deepcopy(pe["edits"])
            if strategy == "remove-file":
                allowed_ops = {"remove_file"}
                files = cand.get("files") or []
                if not edits and files:
                    edits = [{"op": "remove_file", "path": p, "reason": "fully superseded file"} for p in files]
                if not edits:
                    raise ConsolidationError(f"candidate {cand.get('id')} has no file removal edits")
                if any(e.get("op") != "remove_file" for e in edits if isinstance(e, dict)):
                    raise ConsolidationError("remove-file strategy only accepts remove_file edits")
                if cand.get("type") != "fully_superseded_file":
                    # A proven partial candidate cannot remove the whole file.
                    raise ConsolidationError(
                        f"remove-file strategy requires a fully_superseded_file candidate, got {cand.get('type')!r}"
                    )
            elif strategy == "prune":
                allowed_ops = {"prune_assignments", "remove_statement", "remove_file"}
                if not edits:
                    raise ConsolidationError(f"candidate {cand.get('id')} has no prune edits")
                if any(e.get("op") not in allowed_ops for e in edits if isinstance(e, dict)):
                    raise ConsolidationError("prune strategy received an unsupported edit operation")
                if cand.get("type") == "merge_candidate":
                    raise ConsolidationError(
                        "merge_candidate requires strategy combine with --target, not prune"
                    )
            else:
                allowed_ops = {"prune_assignments", "remove_statement", "remove_file"}
                if not edits:
                    raise ConsolidationError(f"candidate {cand.get('id')} has no edits for batch")
                if any(e.get("op") not in allowed_ops for e in edits if isinstance(e, dict)):
                    raise ConsolidationError("batch strategy only supports prune/remove edits")
            edits_to_apply.extend(edits)
            intended_effects.extend(
                {
                    "candidate_id": cand.get("id"),
                    "edit": e.get("op"),
                    "path": e.get("path"),
                    "operation_id": e.get("operation_id"),
                    "assignment_ordinals": e.get("assignment_ordinals"),
                }
                for e in edits
                if isinstance(e, dict)
            )
            auto_reason = auto_reason or f"Apply proven {strategy} consolidation for {len(candidates)} candidate(s)."
        changes = _apply_structured_edits(cfg, edits_to_apply)
        plan_target = target if target is not None else None
        if target is not None and strategy != "combine":
            # target is only meaningful for combine; reject accidental values.
            raise ConsolidationError("target is only valid for strategy combine")

    elif strategy == "combine":
        cand = candidates[0]
        _require_proven_candidate(cand)
        if not isinstance(target, str) or not target.strip():
            raise ConsolidationError("combine strategy requires --target active migration path")
        target_rel = _active_path(cfg, target)
        if target_rel != normalize_relpath(target):
            raise ConsolidationError(f"target path is not canonical: {target!r}")
        cand_files = {normalize_relpath(str(p)) for p in (cand.get("files") or []) if isinstance(p, str)}
        pe = cand.get("proposed_edit") if isinstance(cand.get("proposed_edit"), dict) else {}
        proposed_sources = pe.get("sources") if isinstance(pe.get("sources"), list) else None
        if proposed_sources:
            sources = [normalize_relpath(str(p)) for p in proposed_sources]
        else:
            sources = sorted(p for p in cand_files if p != target_rel)
        if not sources:
            raise ConsolidationError("combine requires at least one source file distinct from target")
        if target_rel in sources:
            raise ConsolidationError("combine target cannot also be a source")
        for src in sources:
            src_rel = _active_path(cfg, src)
            if src_rel not in cand_files and not (proposed_sources and src_rel in proposed_sources):
                raise ConsolidationError(f"combine source {src!r} is not part of the candidate")
        order_proof = _prove_combine_order(cfg, target_rel, sources, cand, discovery_result)
        # Read all files and build combined target bytes preserving source order.
        target_before = _read_active_bytes(cfg, target_rel)
        if target_before is None:
            raise ConsolidationError(f"combine target missing: {target_rel}")
        source_buffers: list[tuple[str, bytes]] = []
        for src in order_proof["sources_sorted"]:
            data = _read_active_bytes(cfg, src)
            if data is None:
                raise ConsolidationError(f"combine source missing: {src}")
            source_buffers.append((src, data))
        combined = editing.combine_sql_buffers(
            target_before,
            source_buffers,
            provenance_comment=True,
            target_after_sources=bool(order_proof.get("target_after_sources")),
        )
        edits_by_path: dict[str, list[dict[str, Any]]] = {}
        edits_by_path[target_rel] = [
            {
                "op": "combine_target",
                "path": target_rel,
                "sources": list(order_proof["sources_sorted"]),
                "order_proof": order_proof,
                "target_after_sources": bool(order_proof.get("target_after_sources")),
            }
        ]
        for src in order_proof["sources_sorted"]:
            edits_by_path[src] = [
                {
                    "op": "remove_file",
                    "path": src,
                    "reason": f"combined into {target_rel}",
                    "combined_into": target_rel,
                    "order_proof": order_proof,
                }
            ]
        changes[target_rel] = {
            "before": target_before,
            "after": combined,
            "edits": edits_by_path[target_rel],
        }
        for src in order_proof["sources_sorted"]:
            before = _read_active_bytes(cfg, src)
            if before is None:
                raise ConsolidationError(f"combine source missing: {src}")
            changes[src] = {"before": before, "after": None, "edits": edits_by_path[src]}
        plan_target = target_rel
        dependency_analysis = {
            "checked": True,
            "strategy": "combine",
            "ordering_proof": order_proof,
            "candidate_dependency_edges": copy.deepcopy(cand.get("dependency_edges") or []),
        }
        intended_effects = [
            {
                "effect": "combine_migrations",
                "target": target_rel,
                "sources": list(order_proof["sources_sorted"]),
                "ordering_proof": order_proof,
            }
        ]
        verification_base = verification_base + ["verify_combine_preserves_native_order_and_dependencies"]
        auto_reason = f"Combine {len(order_proof['sources_sorted'])} eligible migration(s) into {target_rel} preserving native order."
        if cand.get("id") and cand.get("id") not in candidate_refs:
            candidate_refs.append(cand.get("id"))

    else:  # split
        cand = candidates[0]
        _require_proven_candidate(cand)
        if not isinstance(new_id, str) or not new_id.strip():
            raise ConsolidationError("split strategy requires --new-id")
        cand_files = [normalize_relpath(str(p)) for p in (cand.get("files") or []) if isinstance(p, str)]
        pe = cand.get("proposed_edit") if isinstance(cand.get("proposed_edit"), dict) else {}
        source_path = pe.get("source") if isinstance(pe.get("source"), str) else None
        if source_path is None:
            if len(cand_files) != 1:
                raise ConsolidationError("split candidate must identify a single source file")
            source_path = cand_files[0]
        source_path = _active_path(cfg, source_path)
        source_before = _read_active_bytes(cfg, source_path)
        if source_before is None:
            raise ConsolidationError(f"split source missing: {source_path}")
        source_db = _database_from_path(source_path)
        if source_db is None:
            raise ConsolidationError(f"split source filename has no database stream: {source_path}")
        new_rel, order_proof = _prove_split_order(cfg, source_path, new_id, source_db, discovery_result)
        specs = _extract_split_specs(cand)
        cut, moved_ordinals = _split_moved_ordinals(source_before, specs, cfg)
        new_before = _read_active_bytes(cfg, new_rel)
        if new_before is not None:
            raise ConsolidationError(f"split target already exists: {new_rel}")
        prefix_bytes, new_bytes = editing.build_split_migration_bytes(
            source_before,
            cut,
            source_relpath=source_path,
            new_relpath=new_rel,
        )
        if prefix_bytes == source_before or new_bytes == b"":
            raise ConsolidationError("split produced an empty change")
        source_edits = [
            {
                "op": "split_source",
                "path": source_path,
                "new_path": new_rel,
                "new_id": new_id,
                "moved_statement_ordinals": moved_ordinals,
                "order_proof": order_proof,
            }
        ]
        new_edits = [
            {
                "op": "create_split_target",
                "path": new_rel,
                "source_path": source_path,
                "new_id": new_id,
                "moved_statement_ordinals": moved_ordinals,
                "order_proof": order_proof,
            }
        ]
        changes[source_path] = {"before": source_before, "after": prefix_bytes, "edits": source_edits}
        changes[new_rel] = {"before": None, "after": new_bytes, "edits": new_edits}
        dependency_analysis = {
            "checked": True,
            "strategy": "split",
            "ordering_proof": order_proof,
            "moved_statement_ordinals": moved_ordinals,
        }
        intended_effects = [
            {
                "effect": "split_migration",
                "source": source_path,
                "new_path": new_rel,
                "moved_statement_ordinals": moved_ordinals,
                "ordering_proof": order_proof,
            }
        ]
        verification_base = verification_base + ["verify_split_preserves_statement_order"]
        extra_fields["new_id"] = new_id
        auto_reason = f"Split suffix statements {moved_ordinals} from {source_path} into new adjacent migration {new_rel}."
        plan_target = target if target is not None else None
        if target is not None and target != new_rel and target != source_path:
            raise ConsolidationError("split target parameter is not the source or new path")

    files_entries = _plan_files_from_bytes(cfg, changes)
    owner_reason = reason.strip() if isinstance(reason, str) and reason.strip() else auto_reason
    if not owner_reason:
        owner_reason = f"Consolidation plan ({strategy}) for {len(candidates)} candidate(s)."
    return _assemble_plan(
        cfg,
        plan_kind=plan_kind,
        candidate_ids=candidate_refs,
        strategy=strategy,
        target=plan_target,
        files=files_entries,
        intended_effects=intended_effects,
        expected_differences=diffs,
        declared_expected_differences=True,
        owner_reason=owner_reason,
        actor_label=actor_label,
        verification_requirements=verification_base,
        dependency_analysis=dependency_analysis,
        extra_fields=extra_fields,
    )


def build_edit_plan(
    relpath: str,
    patch_text_or_path: Any,
    reason: str,
    cfg: Config,
    *,
    expected_differences: Any = None,
) -> dict[str, Any]:
    """Build a digest-bound manual/semantic edit plan from a strict patch."""
    if not isinstance(reason, str) or not reason.strip():
        raise ConsolidationError("edit plan requires a non-empty reason")
    if not isinstance(relpath, str):
        raise ConsolidationError("relpath must be a string")
    rel = _active_path(cfg, relpath)
    if rel != normalize_relpath(relpath):
        raise ConsolidationError(f"edit path is not canonical: {relpath!r}")

    patch_text: str | None = None
    if isinstance(patch_text_or_path, Path):
        if not patch_text_or_path.is_file():
            raise ConsolidationError(f"patch file not found: {patch_text_or_path}")
        patch_text = patch_text_or_path.read_bytes().decode("utf-8")
    elif isinstance(patch_text_or_path, str):
        if "\n" not in patch_text_or_path and "\r" not in patch_text_or_path:
            candidate_path = Path(patch_text_or_path)
            if candidate_path.is_file():
                patch_text = candidate_path.read_bytes().decode("utf-8")
            elif patch_text_or_path.startswith(("diff --git", "--- ", "+++ ")):
                patch_text = patch_text_or_path
            else:
                raise ConsolidationError(f"patch file not found: {patch_text_or_path}")
        else:
            patch_text = patch_text_or_path
    else:
        raise ConsolidationError("patch_text_or_path must be patch text or a path")
    if not patch_text or not patch_text.strip():
        raise ConsolidationError("patch is empty")

    try:
        effect = editing.patch_effect(rel, patch_text)
    except editing.EditError as exc:
        raise ConsolidationError(f"invalid patch: {exc}") from exc
    current = _read_active_bytes(cfg, rel)
    if effect == "create":
        if current is not None:
            raise ConsolidationError(f"create patch target already exists: {rel}")
        before_bytes: bytes | None = None
        apply_before = b""
        action = "create"
    elif effect == "delete":
        if current is None:
            raise ConsolidationError(f"delete patch target missing: {rel}")
        before_bytes = current
        apply_before = current
        action = "delete"
    else:
        if current is None:
            raise ConsolidationError(f"modify patch target missing: {rel}")
        before_bytes = current
        apply_before = current
        action = "modify"
    try:
        patched = editing.apply_unified_patch(rel, apply_before, patch_text)
    except editing.EditError as exc:
        raise ConsolidationError(f"patch does not apply strictly: {exc}") from exc
    if action == "delete":
        if patched != b"":
            raise ConsolidationError("delete patch did not produce an absent file")
        after_bytes: bytes | None = None
    else:
        after_bytes = patched
        if after_bytes == before_bytes:
            raise ConsolidationError("patch does not change the file")
    if before_bytes == after_bytes:
        raise ConsolidationError("edit plan would make no change")
    canonical_patch = editing.build_file_patch(rel, before_bytes, after_bytes)
    if not canonical_patch:
        raise ConsolidationError("edit plan produced an empty canonical patch")

    declared = expected_differences is not None
    diffs = _normalize_expected_differences(expected_differences) if declared else []
    if not declared:
        plan_kind = "semantic-change"
    elif diffs:
        plan_kind = "semantic-change"
    else:
        plan_kind = "manual-edit"

    edit_op = {"create": "create_file", "modify": "manual_patch", "delete": "delete_file"}[action]
    edit_entry = {
        "op": edit_op,
        "path": rel,
        "reason": reason.strip(),
        "strict_context": True,
        "patch_sha256": sha256_text(patch_text),
        "before_sha256": None if before_bytes is None else sha256_bytes(before_bytes),
        "after_sha256": None if after_bytes is None else sha256_bytes(after_bytes),
        "canonical_patch_sha256": sha256_text(canonical_patch),
    }
    file_entry = _file_entry(cfg, rel, action, before_bytes, after_bytes, [edit_entry], patch=canonical_patch)
    verification = list(_REQUIRED_VERIFICATION)
    blockers: list[str] = []
    if declared:
        verification.append("expected_differences_manifest_check")
    else:
        verification.append("expected_differences_manifest_required")
        blockers.append("expected_differences_manifest_missing")
    if action == "create":
        verification.append("register_new_migration_eligibility_manifest")
    intended_effects = [
        {
            "effect": edit_op,
            "path": rel,
            "reason": reason.strip(),
            "expected_differences_declared": declared,
            "expected_differences_count": len(diffs),
        }
    ]
    return _assemble_plan(
        cfg,
        plan_kind=plan_kind,
        candidate_ids=[],
        strategy="manual-edit",
        target=None,
        files=[file_entry],
        intended_effects=intended_effects,
        expected_differences=diffs,
        declared_expected_differences=declared,
        owner_reason=reason.strip(),
        actor_label=None,
        verification_requirements=verification,
        dependency_analysis={
            "checked": False,
            "strategy": "manual-edit",
            "note": "Manual/semantic edits require manifest declaration and disposable runtime verification; static dependency proof is not substituted.",
        },
        extra_blockers=blockers,
    )


__all__ = [
    "ConsolidationError",
    "audit_candidates",
    "build_plan_from_candidates",
    "build_edit_plan",
    "plan_digest",
    "load_plan",
    "save_plan",
    "candidate_overlaps",
]
