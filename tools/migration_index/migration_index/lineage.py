"""Record/column lineage over parsed migration operations.

The lineage builder is a pure, deterministic, standard-library transformation
from effective migration operations (plus optional dependency edges) to:

* chronological record/column entries (proven records and broad scopes),
* adjacent override edges per proven record/column,
* final assignment summaries per proven record/column,
* deterministic stats and diagnostics.

Key invariants
--------------
* Non-effective wrapper/guard/preamble/control operations are ignored.
* A proven record key requires schema evidence from a refined selector
  (``exact_single_key`` / ``exact_composite_key`` / ``finite_key_set``) or
  schema-derived INSERT ``row_keys``.  Without schema evidence a write stays a
  ``broad`` coverage-gap entry; keys are never invented from column names.
* Broad/predicate/all_rows/subquery/join writes are retained in separate
  ``scope="broad"`` entries so possible broad matches stay queryable.
* ``key_signature`` is canonical JSON of ordered ``[column, typed_token]``
  pairs.  Numbers are normalized as exact decimal text (``Decimal`` without
  binary float conversion; ``4800`` == ``4800.0``), SQL NULL is ``"null"``,
  and strings are tagged (``"4800"`` != ``4800``).
* Entries preserve every intermediate write, including same-value repeats and
  delete/reinsert lifecycles.  Prior entries are never dropped.
* Overrides are only between adjacent writes for the same proven
  ``(database, table, key_signature, column)``.  Three writes produce two
  adjacent edges (never an all-pairs triangle).  ``contradictory_write`` is
  emitted only when explicit metadata/evidence reports a violated invariant or
  expectation, never merely because literal values differ.
* Final assignments are static summaries.  They are never runtime-observed
  evidence; ``evidence`` is one of ``static_conditional``, ``static_symbolic``
  or ``unresolved``.  Effective values are only reported when a later broad,
  conditional or symbolic write cannot change the proven static assignment.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from decimal import Decimal, InvalidOperation
import json
import re
from typing import Any, Iterable

from . import model


def _json_compact(obj: Any) -> str:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False, allow_nan=False)

# Standard streams (kept local to avoid importing discovery in hot paths).
STREAMS = ("world", "characters", "logon", "logs")

_WRITE_EVENTS = ("insert", "update", "replace")


# ---------------------------------------------------------------------------
# Small generic helpers
# ---------------------------------------------------------------------------


def _as_mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    return list(value) if isinstance(value, (list, tuple)) else []


def _text(value: Any, default: str = "") -> str:
    if value is None:
        return default
    return str(value)


def _op_runner_order(op: dict[str, Any]) -> int | None:
    for key in ("runner_order", "migration_runner_order", "migration_order", "order_index"):
        value = op.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    migration = op.get("migration")
    if isinstance(migration, dict):
        for key in ("runner_order", "migration_runner_order", "migration_order", "order_index"):
            value = migration.get(key)
            if isinstance(value, int) and not isinstance(value, bool):
                return value
    return None


def _is_effective_operation(op: dict[str, Any]) -> bool:
    role = _text(op.get("role")).lower()
    if role in ("wrapper", "guard", "preamble"):
        return False
    if op.get("effective") is False:
        return False
    if op.get("effective") is True:
        return True
    return role == "effective"


def _ordered_operations(operations: Iterable[dict[str, Any]]) -> tuple[list[dict[str, Any]], int, int]:
    """Return effective operations in native stream/migration/operation order.

    Operations in each stream are ordered by ``runner_order`` when every
    effective operation in that stream carries one; otherwise original input
    order is preserved.  Operation order inside a migration is preserved via
    the original index tie-breaker.
    """
    effective: list[tuple[int, dict[str, Any]]] = []
    ignored = 0
    total = 0
    for index, op in enumerate(operations or []):
        if not isinstance(op, dict):
            continue
        total += 1
        if not _is_effective_operation(op):
            ignored += 1
            continue
        effective.append((index, op))

    stream_order: list[str] = []
    by_stream: dict[str, list[tuple[int, dict[str, Any]]]] = {}
    for index, op in effective:
        stream = _text(op.get("stream") or op.get("database") or op.get("target_database"))
        if stream not in by_stream:
            by_stream[stream] = []
            stream_order.append(stream)
        by_stream[stream].append((index, op))

    ordered: list[dict[str, Any]] = []
    for stream in stream_order:
        group = by_stream[stream]
        op_orders = [_op_runner_order(op) for _, op in group]
        if group and all(order is not None for order in op_orders):
            group = sorted(group, key=lambda pair: (_op_runner_order(pair[1]), pair[0]))
        elif group and any(order is not None for order in op_orders):
            migration_orders: dict[str, int] = {}
            for index, (orig_index, op) in enumerate(group):
                order = _op_runner_order(op)
                if order is not None:
                    mid = _text(op.get("migration_id") or f"__pos_{orig_index}")
                    migration_orders.setdefault(mid, order)
            mids = {_text(op.get("migration_id") or f"__pos_{index}") for index, (_, op) in enumerate(group)}
            if mids and all(mid in migration_orders for mid in mids):
                def _stream_key(pair: tuple[int, dict[str, Any]]) -> tuple[int, int]:
                    orig_index, op = pair
                    mid = _text(op.get("migration_id") or f"__pos_{orig_index}")
                    return (migration_orders[mid], orig_index)

                group = sorted(group, key=_stream_key)
        ordered.extend(op for _, op in group)
    return ordered, ignored, total


# ---------------------------------------------------------------------------
# Value and key canonicalization
# ---------------------------------------------------------------------------

_DECIMAL_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")
_ARITHMETIC_RE = re.compile(r"[A-Za-z0-9_`)\]\s][+\-*/%][A-Za-z0-9_`(\s]")
_CANONICAL_ACTIONS = frozenset({"set", "arithmetic", "default", "delete", "insert"})


def _copy_value(value: Any) -> dict[str, Any]:
    """Return a JSON-safe Value object copy with the contract keys present."""
    if isinstance(value, dict):
        if (
            "kind" in value
            and "value_type" in value
            and "value" in value
            and "raw" in value
            and "ref" in value
        ):
            return dict(value)
        out = dict(value)
        kind = out.get("kind")
        if not kind:
            if out.get("value") is None and out.get("raw") is None:
                kind = "unknown"
            else:
                kind = "literal"
            out["kind"] = kind
        if "value_type" not in out:
            out["value_type"] = None
        if "value" not in out:
            out["value"] = None
        if "raw" not in out:
            out["raw"] = None
        if "ref" not in out:
            out["ref"] = None
        return out
    if value is None:
        return {
            "kind": "unknown",
            "value_type": None,
            "value": None,
            "raw": None,
            "ref": None,
        }
    if isinstance(value, bool):
        return {
            "kind": "literal",
            "value_type": "boolean",
            "value": "true" if value else "false",
            "raw": "true" if value else "false",
            "ref": None,
        }
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        text = str(value)
        return {
            "kind": "literal",
            "value_type": "number",
            "value": text,
            "raw": text,
            "ref": None,
        }
    text = str(value)
    return {
        "kind": "literal",
        "value_type": "string",
        "value": text,
        "raw": text,
        "ref": None,
    }


def _unknown_value(raw: Any = None, ref: Any = None) -> dict[str, Any]:
    return {
        "kind": "unknown",
        "value_type": None,
        "value": None,
        "raw": raw,
        "ref": ref,
    }


def _normalize_decimal_text(text: str) -> str | None:
    candidate = text.strip()
    if not candidate:
        return None
    # Fast path for the very common exact integer literal (including 4800.0
    # is handled by Decimal below).
    sign = ""
    digits = candidate
    if digits[:1] in ("+", "-"):
        sign = digits[0]
        digits = digits[1:]
    if digits.isdigit():
        normalized_digits = digits.lstrip("0") or "0"
        if normalized_digits == "0":
            return "0"
        return ("-" if sign == "-" else "") + normalized_digits
    try:
        dec = Decimal(candidate)
    except (InvalidOperation, ValueError):
        return None
    if not dec.is_finite():
        return "nan" if dec.is_nan() else ("inf" if dec.is_signed() is False else "-inf")
    rendered = format(dec, "f")
    negative = rendered.startswith("-")
    if rendered[:1] in ("+", "-"):
        rendered = rendered[1:]
    if rendered.startswith("."):
        rendered = "0" + rendered
    if "." in rendered:
        integer_part, fraction = rendered.split(".", 1)
        integer_part = integer_part.lstrip("0") or "0"
        fraction = fraction.rstrip("0")
        rendered = integer_part + (("." + fraction) if fraction else "")
    else:
        rendered = rendered.lstrip("0") or "0"
    if rendered == "0":
        negative = False
    return ("-" if negative else "") + rendered


def canonical_value_token(value: Any) -> str | None:
    """Canonical comparable token for a literal/NULL Value, else ``None``.

    Numbers are normalized as exact decimal text via ``Decimal`` (no binary
    float conversion) so ``4800`` and ``4800.0`` compare equal while JSON floats
    are never produced.  Strings are length/type tagged so SQL string ``"4800"``
    is distinct from numeric ``4800``.  SQL NULL is ``"null"``.
    """
    if isinstance(value, dict):
        kind = value.get("kind")
        if kind == "null":
            return "null"
        if kind != "literal":
            return None
        value_type = _text(value.get("value_type") or "other").lower()
        text = value.get("value")
        if text is None:
            text = value.get("raw")
    else:
        val = _copy_value(value)
        return canonical_value_token(val)
    if text is None:
        return None
    text = str(text)
    if value_type == "number":
        normalized = _normalize_decimal_text(text)
        return "num:" + (normalized if normalized is not None else text.strip().lower())
    if value_type == "string":
        return "str:" + text
    if value_type == "boolean":
        lowered = text.strip().lower()
        if lowered in ("1", "true", "t", "yes"):
            lowered = "true"
        elif lowered in ("0", "false", "f", "no"):
            lowered = "false"
        return "bool:" + lowered
    if value_type == "hex":
        lowered = text.strip().lower()
        if lowered.startswith("0x"):
            lowered = lowered[2:]
        return "hex:" + lowered
    return "other:" + text


def canonical_key_signature(key_columns: list[str] | tuple[str, ...], key_values: list[Any]) -> str | None:
    """Deterministic signature over ordered key columns and literal values."""
    if not key_columns or not key_values or len(key_columns) != len(key_values):
        return None
    parts: list[list[str]] = []
    for column, value in zip(key_columns, key_values):
        token = canonical_value_token(value)
        if token is None:
            return None
        parts.append([str(column), token])
    return _json_compact(parts)


def _value_is_concrete(value: dict[str, Any]) -> bool:
    return canonical_value_token(value) is not None


def _value_is_symbolic(value: dict[str, Any]) -> bool:
    return value.get("kind") in ("expression", "variable", "unknown")


def _looks_arithmetic(value: dict[str, Any], explicit_action: Any = None, flags: Iterable[str] = ()) -> bool:
    if explicit_action == "arithmetic":
        return True
    for flag in flags or ():
        if "arithmetic" in str(flag).lower():
            return True
    raw = _text(value.get("raw"))
    if raw and _ARITHMETIC_RE.search(raw):
        return True
    return False


def _action_for_assignment(assignment: dict[str, Any], value: dict[str, Any], op_flags: Iterable[str] = ()) -> str:
    explicit = _text(assignment.get("action")).lower()
    if explicit in _CANONICAL_ACTIONS:
        return explicit
    kind = value.get("kind")
    if kind == "default":
        return "default"
    if kind == "expression":
        if _looks_arithmetic(value, explicit, op_flags):
            return "arithmetic"
        return "set"
    return "set"


def _condition_is_conditional(condition: Any) -> bool:
    """Whether an operation condition makes the write value conditional.

    Migration ledger guards (``{"type":"ledger_guard", ...}``) are procedural
    execution guards, not row-value conditionals, and are excluded.
    """
    if condition is None:
        return False
    if isinstance(condition, dict):
        if condition.get("conditional") is False:
            return False
        ctype = _text(condition.get("type") or condition.get("kind")).lower()
        if ctype == "ledger_guard":
            return False
        if "guard_form" in condition and "ledger_id" in condition:
            return False
        if ctype in ("", "none"):
            return bool(condition.get("raw") or condition.get("expression"))
        return True
    if isinstance(condition, str):
        return bool(condition.strip())
    return bool(condition)


def _op_flags(op: dict[str, Any]) -> list[str]:
    return [str(flag) for flag in _as_list(op.get("flags"))]


def _flags_are_conditional(op: dict[str, Any], assignment: dict[str, Any] | None = None) -> bool:
    flags: list[str] = _op_flags(op)
    if isinstance(assignment, dict):
        flags.extend(str(f) for f in _as_list(assignment.get("flags")))
    for flag in flags:
        lowered = flag.lower()
        if "conditional" in lowered:
            return True
        if lowered in ("if", "else", "case", "branch", "where_condition", "insert_ignore"):
            return True
    if isinstance(assignment, dict) and assignment.get("conditional") is True:
        return True
    return False


# ---------------------------------------------------------------------------
# Selector analysis
# ---------------------------------------------------------------------------


def _safe_selector_copy(selector: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(selector, dict):
        return None
    # Shallow copy keeps raw/where references without deep walking huge ASTs.
    return dict(selector)


def _selector_key_table(selector: dict[str, Any] | None, op: dict[str, Any]) -> str | None:
    if isinstance(selector, dict):
        table = selector.get("table")
        if table:
            return str(table)
    table = op.get("table")
    return str(table) if table else None


def _selector_db(op: dict[str, Any], selector: dict[str, Any] | None = None) -> str:
    if isinstance(selector, dict):
        for key in ("target_database", "database"):
            if selector.get(key):
                return str(selector[key])
    for key in ("target_database", "database", "stream"):
        if op.get(key):
            return str(op[key])
    return ""


def _analyze_selector(
    selector: dict[str, Any] | None,
    op: dict[str, Any],
    diagnostics: list[dict[str, Any]],
) -> dict[str, Any]:
    """Extract proven record keys from a schema-refined selector."""
    sel_type = _text(selector.get("type")).lower() if isinstance(selector, dict) else ""
    table = _selector_key_table(selector, op)
    database = _selector_db(op, selector)
    info: dict[str, Any] = {
        "type": sel_type or None,
        "table": table,
        "database": database,
        "keys": [],
        "broad": True,
        "truncated": False,
        "original_count": None,
        "reason": None,
        "selector": selector if isinstance(selector, dict) else None,
    }
    if not isinstance(selector, dict):
        info["reason"] = "missing_selector"
        return info

    evidence = _text(selector.get("evidence")).lower()
    if sel_type in ("exact_single_key", "exact_composite_key"):
        if evidence != "schema":
            info["reason"] = "selector_missing_schema_evidence"
            diagnostics.append(
                {
                    "code": "unproven_selector_key",
                    "severity": "warning",
                    "message": "exact selector lacks schema key evidence; write kept as broad coverage gap",
                    "operation_id": op.get("id"),
                    "migration_id": op.get("migration_id"),
                    "database": database,
                    "table": table,
                    "details": {"selector_type": sel_type, "evidence": evidence or None},
                }
            )
            return info
        key_columns_raw = selector.get("key_columns")
        key_values_raw = selector.get("key_values")
        if not isinstance(key_columns_raw, (list, tuple)) or not isinstance(key_values_raw, (list, tuple)):
            info["reason"] = "selector_missing_key_columns_or_values"
            diagnostics.append(
                {
                    "code": "unproven_selector_key",
                    "severity": "warning",
                    "message": "exact selector is missing key_columns/key_values; write kept as broad coverage gap",
                    "operation_id": op.get("id"),
                    "migration_id": op.get("migration_id"),
                    "database": database,
                    "table": table,
                    "details": {"selector_type": sel_type},
                }
            )
            return info
        key_columns = [str(col) for col in key_columns_raw]
        if not key_columns or len(key_columns) != len(key_values_raw):
            info["reason"] = "selector_key_shape_mismatch"
            diagnostics.append(
                {
                    "code": "unproven_selector_key",
                    "severity": "warning",
                    "message": "exact selector key_columns/key_values shape mismatch; write kept as broad coverage gap",
                    "operation_id": op.get("id"),
                    "migration_id": op.get("migration_id"),
                    "database": database,
                    "table": table,
                    "details": {"key_columns": len(key_columns), "key_values": len(key_values_raw)},
                }
            )
            return info
        if sel_type == "exact_single_key" and len(key_columns) != 1:
            info["reason"] = "single_key_selector_not_single_column"
            diagnostics.append(
                {
                    "code": "unproven_selector_key",
                    "severity": "warning",
                    "message": "exact_single_key selector has != 1 key column; write kept as broad coverage gap",
                    "operation_id": op.get("id"),
                    "migration_id": op.get("migration_id"),
                    "database": database,
                    "table": table,
                }
            )
            return info
        if sel_type == "exact_composite_key" and len(key_columns) < 2:
            info["reason"] = "composite_key_selector_not_composite"
            diagnostics.append(
                {
                    "code": "unproven_selector_key",
                    "severity": "warning",
                    "message": "exact_composite_key selector has < 2 key columns; write kept as broad coverage gap",
                    "operation_id": op.get("id"),
                    "migration_id": op.get("migration_id"),
                    "database": database,
                    "table": table,
                }
            )
            return info
        key_values = [_copy_value(v) for v in key_values_raw]
        signature = canonical_key_signature(key_columns, key_values)
        if signature is None:
            info["reason"] = "selector_key_value_not_static_literal"
            diagnostics.append(
                {
                    "code": "unproven_selector_key",
                    "severity": "warning",
                    "message": "exact selector key value is not a static literal/NULL; write kept as broad coverage gap",
                    "operation_id": op.get("id"),
                    "migration_id": op.get("migration_id"),
                    "database": database,
                    "table": table,
                }
            )
            return info
        info["keys"] = [
            {
                "key_columns": key_columns,
                "key_values": key_values,
                "key_signature": signature,
                "key_kind": selector.get("key_kind"),
                "evidence": "schema",
            }
        ]
        info["broad"] = False
        return info

    if sel_type == "finite_key_set":
        if evidence != "schema":
            info["reason"] = "selector_missing_schema_evidence"
            diagnostics.append(
                {
                    "code": "unproven_selector_key",
                    "severity": "warning",
                    "message": "finite_key_set selector lacks schema key evidence; write kept as broad coverage gap",
                    "operation_id": op.get("id"),
                    "migration_id": op.get("migration_id"),
                    "database": database,
                    "table": table,
                }
            )
            return info
        key_columns_raw = selector.get("key_columns")
        value_sets = selector.get("value_sets")
        if not isinstance(key_columns_raw, (list, tuple)) or not key_columns_raw or not isinstance(value_sets, (list, tuple)):
            info["reason"] = "finite_key_set_missing_key_columns_or_values"
            diagnostics.append(
                {
                    "code": "unproven_selector_key",
                    "severity": "warning",
                    "message": "finite_key_set selector is missing key columns or value sets; write kept as broad coverage gap",
                    "operation_id": op.get("id"),
                    "migration_id": op.get("migration_id"),
                    "database": database,
                    "table": table,
                }
            )
            return info
        key_columns = [str(col) for col in key_columns_raw]
        keys: list[dict[str, Any]] = []
        seen: set[str] = set()
        for value_set in value_sets:
            if not isinstance(value_set, (list, tuple)) or len(value_set) != len(key_columns):
                continue
            key_values = [_copy_value(v) for v in value_set]
            signature = canonical_key_signature(key_columns, key_values)
            if signature is None or signature in seen:
                continue
            seen.add(signature)
            keys.append(
                {
                    "key_columns": key_columns,
                    "key_values": key_values,
                    "key_signature": signature,
                    "key_kind": selector.get("key_kind"),
                    "evidence": "schema",
                }
            )
        truncated = bool(selector.get("truncated"))
        info["keys"] = keys
        info["truncated"] = truncated
        info["original_count"] = selector.get("original_count")
        info["broad"] = not keys or truncated
        if not keys and not truncated:
            info["reason"] = "finite_key_set_no_valid_keys"
        elif truncated:
            info["reason"] = "finite_key_set_truncated"
            diagnostics.append(
                {
                    "code": "finite_key_set_truncated",
                    "severity": "warning",
                    "message": "finite_key_set selector was truncated; expanded keys are proven and remainder is a coverage gap",
                    "operation_id": op.get("id"),
                    "migration_id": op.get("migration_id"),
                    "database": database,
                    "table": table,
                    "details": {
                        "expanded_keys": len(keys),
                        "original_count": selector.get("original_count"),
                    },
                }
            )
        return info

    info["reason"] = f"selector_type_{sel_type or 'unknown'}"
    return info


# ---------------------------------------------------------------------------
# Insert row-key extraction
# ---------------------------------------------------------------------------


def _schema_evidence_sources(op: dict[str, Any], selector: dict[str, Any] | None, insert: dict[str, Any]) -> bool:
    for source in (
        selector.get("evidence") if isinstance(selector, dict) else None,
        insert.get("evidence"),
        insert.get("key_evidence"),
        op.get("schema_key_evidence"),
        op.get("key_evidence"),
    ):
        if isinstance(source, str) and source.lower() == "schema":
            return True
        if source is True:
            return True
        if isinstance(source, dict):
            ev = source.get("evidence")
            if isinstance(ev, str) and ev.lower() == "schema":
                return True
            if ev is True:
                return True
            if any(key in source for key in ("key_columns", "primary_key", "unique_keys", "key_kind")):
                return True
    return False


def _row_values_for_columns(
    row: Any,
    columns: list[str],
) -> dict[str, dict[str, Any]]:
    """Map column name -> Value for one insert row."""
    result: dict[str, dict[str, Any]] = {}
    if isinstance(row, dict):
        for column in columns:
            if column in row:
                result[column] = _copy_value(row[column])
        return result
    if isinstance(row, (list, tuple)):
        for index, column in enumerate(columns):
            if index < len(row):
                result[column] = _copy_value(row[index])
    return result


def _extract_insert_keys(
    op: dict[str, Any],
    insert: dict[str, Any],
    selector: dict[str, Any] | None,
    sel_info: dict[str, Any],
    columns: list[str],
    rows: list[Any],
) -> dict[str, Any]:
    """Extract schema-proven row keys for INSERT rows when available."""
    row_keys_source: Any = None
    row_keys_origin: str | None = None
    for origin, candidate in (
        ("insert.row_keys", insert.get("row_keys")),
        ("selector.row_keys", selector.get("row_keys") if isinstance(selector, dict) else None),
        ("op.row_keys", op.get("row_keys")),
    ):
        if candidate is not None:
            row_keys_source = candidate
            row_keys_origin = origin
            break

    key_columns: list[str] | None = None
    key_lists: list[list[Any]] | None = None
    explicit_rows = False

    if row_keys_source is not None:
        explicit_rows = True
        if isinstance(row_keys_source, dict):
            raw_columns = (
                row_keys_source.get("key_columns")
                or insert.get("key_columns")
                or (selector or {}).get("key_columns")
                or op.get("key_columns")
            )
            if isinstance(raw_columns, (list, tuple)) and raw_columns:
                key_columns = [str(c) for c in raw_columns]
            raw_lists = None
            for candidate_key in ("rows", "value_sets", "key_values", "keys"):
                if isinstance(row_keys_source.get(candidate_key), (list, tuple)):
                    raw_lists = list(row_keys_source[candidate_key])
                    break
            if raw_lists is not None:
                key_lists = raw_lists  # type: ignore[assignment]
        elif isinstance(row_keys_source, (list, tuple)):
            items = list(row_keys_source)
            if items and all(isinstance(item, dict) and "key_values" in item for item in items):
                raw_columns = items[0].get("key_columns") or insert.get("key_columns") or (selector or {}).get("key_columns")
                if isinstance(raw_columns, (list, tuple)) and raw_columns:
                    key_columns = [str(c) for c in raw_columns]
                key_lists = [list(item.get("key_values") or []) for item in items]
            elif items and all(isinstance(item, dict) and "kind" in item and "key_values" not in item for item in items):
                raw_columns = (
                    insert.get("key_columns")
                    or (selector or {}).get("key_columns")
                    or op.get("key_columns")
                )
                if isinstance(raw_columns, (list, tuple)) and len(raw_columns) == 1:
                    key_columns = [str(raw_columns[0])]
                    key_lists = [[item] for item in items]
            elif items and all(isinstance(item, dict) and "key_values" not in item for item in items):
                raw_columns = (
                    insert.get("key_columns")
                    or (selector or {}).get("key_columns")
                    or op.get("key_columns")
                )
                if (not isinstance(raw_columns, (list, tuple)) or not raw_columns) and items:
                    raw_columns = [str(c) for c in items[0].keys() if not str(c).startswith("_")]
                if isinstance(raw_columns, (list, tuple)) and raw_columns:
                    key_columns = [str(c) for c in raw_columns]
                    key_lists = [[item.get(col) for col in key_columns] for item in items]
            else:
                raw_columns = (
                    insert.get("key_columns")
                    or (selector or {}).get("key_columns")
                    or op.get("key_columns")
                )
                if isinstance(raw_columns, (list, tuple)) and raw_columns:
                    key_columns = [str(c) for c in raw_columns]
                key_lists = [list(item) if isinstance(item, (list, tuple)) else [] for item in items]
        # Explicit row_keys is schema-refinement output; still honor falsey
        # evidence fields if they explicitly deny schema provenance.
        if isinstance(row_keys_source, dict) and str(row_keys_source.get("evidence") or "").lower() not in ("", "schema"):
            explicit_rows = False

    if key_columns is None:
        candidate_columns = insert.get("key_columns") or op.get("key_columns")
        if candidate_columns is None and isinstance(selector, dict):
            sel_type = _text(selector.get("type")).lower()
            if sel_type in ("finite_key_set", "exact_single_key", "exact_composite_key"):
                candidate_columns = selector.get("key_columns")
        if isinstance(candidate_columns, (list, tuple)) and candidate_columns:
            key_columns = [str(c) for c in candidate_columns]

    if key_lists is None and isinstance(selector, dict):
        sel_type = _text(selector.get("type")).lower()
        if sel_type == "finite_key_set" and isinstance(selector.get("value_sets"), (list, tuple)):
            key_lists = [list(vs) if isinstance(vs, (list, tuple)) else [] for vs in selector["value_sets"]]
        elif sel_type in ("exact_single_key", "exact_composite_key"):
            key_lists = [list(selector.get("key_values") or [])]

    schema_ok = explicit_rows or _schema_evidence_sources(op, selector, insert)
    if isinstance(selector, dict) and _text(selector.get("evidence")).lower() == "schema":
        schema_ok = True
    if not schema_ok:
        key_lists = None

    key_columns_valid = bool(key_columns)
    row_key_values: list[list[dict[str, Any]] | None] = []
    if not key_columns_valid or not schema_ok:
        return {
            "evidence": False,
            "key_columns": key_columns if schema_ok and key_columns_valid else None,
            "row_keys": [None for _ in rows],
            "truncated_key_set": bool(sel_info.get("truncated")),
            "reason": "missing_schema_key_evidence",
            "origin": row_keys_origin,
        }

    assert key_columns is not None
    derived_from_rows = False
    for index, row in enumerate(rows):
        values_raw: list[Any] | None = None
        if key_lists is not None and index < len(key_lists):
            candidate = key_lists[index]
            if isinstance(candidate, (list, tuple)):
                values_raw = list(candidate)
        if values_raw is None and key_columns_valid and all(col in columns for col in key_columns):
            row_map = _row_values_for_columns(row, columns)
            if all(col in row_map for col in key_columns):
                values_raw = [row_map[col] for col in key_columns]
                derived_from_rows = True
        if values_raw is None or len(values_raw) != len(key_columns):
            row_key_values.append(None)
            continue
        key_values = [_copy_value(v) for v in values_raw]
        signature = canonical_key_signature(key_columns, key_values)
        if signature is None:
            row_key_values.append(None)
            continue
        row_key_values.append(key_values)
    if derived_from_rows:
        # Value tokens were already proven; schema_ok is true above.
        pass
    return {
        "evidence": True,
        "key_columns": key_columns,
        "row_keys": row_key_values,
        "truncated_key_set": bool(sel_info.get("truncated")),
        "reason": None,
        "origin": row_keys_origin,
    }


# ---------------------------------------------------------------------------
# Read-access indexing for intervening read detection
# ---------------------------------------------------------------------------


class _ReadEvent:
    __slots__ = ("pos", "op_id", "database", "table", "columns", "restricted", "key_sigs", "dep_ids", "source")

    def __init__(
        self,
        pos: int,
        op_id: str,
        database: str,
        table: str | None,
        columns: tuple[str, ...] | None,
        restricted: bool,
        key_sigs: frozenset[str],
        source: str = "",
    ) -> None:
        self.pos = pos
        self.op_id = op_id
        self.database = database
        self.table = table
        self.columns = columns
        self.restricted = restricted
        self.key_sigs = key_sigs
        self.dep_ids: set[str] = set()
        self.source = source


class _ReadBucket:
    __slots__ = ("events", "positions")

    def __init__(self) -> None:
        self.events: list[_ReadEvent] = []
        self.positions: list[int] = []

    def finalize(self) -> None:
        self.events.sort(key=lambda event: (event.pos, event.op_id, event.table or "", event.columns or ()))
        self.positions = [event.pos for event in self.events]

    def between(self, pos_low: int, pos_high: int) -> list[_ReadEvent]:
        if not self.events or pos_high <= pos_low + 1:
            return []
        start = bisect_right(self.positions, pos_low)
        end = bisect_left(self.positions, pos_high)
        if start >= end:
            return []
        return self.events[start:end]


class _ReadIndex:
    def __init__(self) -> None:
        self.by_column: dict[tuple[str, str, str], _ReadBucket] = {}
        self.by_table: dict[tuple[str, str], _ReadBucket] = {}
        self._unrestricted_table: dict[tuple[str, str], list[_ReadEvent]] = {}

    def add(self, event: _ReadEvent) -> None:
        if event.table is None:
            return
        table_key = (event.database, event.table)
        if event.columns is None:
            bucket = self.by_table.setdefault(table_key, _ReadBucket())
            bucket.events.append(event)
            return
        if not event.columns:
            bucket = self.by_table.setdefault(table_key, _ReadBucket())
            bucket.events.append(event)
            return
        for column in event.columns:
            bucket = self.by_column.setdefault((event.database, event.table, column), _ReadBucket())
            bucket.events.append(event)

    def finalize(self) -> None:
        for bucket in self.by_column.values():
            bucket.finalize()
        for bucket in self.by_table.values():
            bucket.finalize()

    def query(
        self,
        database: str,
        table: str | None,
        key_signature: str | None,
        column: str | None,
        pos_low: int,
        pos_high: int,
        endpoint_op_ids: set[str],
    ) -> tuple[list[str], list[str]]:
        if table is None or column is None or pos_high <= pos_low + 1:
            return [], []
        candidates: list[_ReadEvent] = []
        column_bucket = self.by_column.get((database, table, column))
        if column_bucket is not None:
            candidates.extend(column_bucket.between(pos_low, pos_high))
        table_bucket = self.by_table.get((database, table))
        if table_bucket is not None:
            candidates.extend(table_bucket.between(pos_low, pos_high))
        matches: dict[str, tuple[int, _ReadEvent]] = {}
        for event in candidates:
            if event.op_id in endpoint_op_ids:
                continue
            if event.restricted:
                if key_signature is None or key_signature not in event.key_sigs:
                    continue
            existing = matches.get(event.op_id)
            if existing is None or event.pos < existing[0]:
                matches[event.op_id] = (event.pos, event)
        ordered = sorted(matches.items(), key=lambda item: (item[1][0], item[0]))
        op_ids = [op_id for op_id, _ in ordered]
        dep_ids: list[str] = []
        seen_deps: set[str] = set()
        for _, (_, event) in ordered:
            for dep_id in sorted(event.dep_ids):
                if dep_id not in seen_deps:
                    seen_deps.add(dep_id)
                    dep_ids.append(dep_id)
        return op_ids, dep_ids


# ---------------------------------------------------------------------------
# Contradiction / invariant evidence
# ---------------------------------------------------------------------------


_TRUTHY_KEYS = frozenset(
    {
        "violated_invariant",
        "invariant_violated",
        "invariant_violation",
        "expectation_violated",
        "expectation_violation",
        "violates_expectation",
        "contradictory_write",
        "contradiction",
        "contradicts_expectation",
    }
)


def _contains_contradiction_flag(flags: Iterable[str]) -> bool:
    for flag in flags:
        lowered = str(flag).lower()
        if any(token in lowered for token in ("contradict", "invariant", "expectation_violat", "expectation_viol", "violated_expect")):
            return True
    return False


def _mapping_contradiction(mapping: Any) -> dict[str, Any] | None:
    if not isinstance(mapping, dict):
        return None
    for key, value in mapping.items():
        lowered = str(key).lower()
        if lowered in _TRUTHY_KEYS and bool(value):
            return {str(key): value, "field": str(key), "value": value}
        if lowered in ("invariant", "expectation") and value:
            if isinstance(value, dict):
                if value.get("violated") is True or value.get("violation") is True:
                    return {str(key): value, "field": str(key), "value": value}
            # An invariant string alone is not proof of violation unless
            # accompanied by explicit mismatch/violated metadata.
        if lowered in ("expected_value", "expected") and isinstance(mapping.get("actual_value"), (dict, int, float, str)):
            expected = mapping.get(key)
            actual = mapping.get("actual_value")
            exp_tok = canonical_value_token(_copy_value(expected))
            act_tok = canonical_value_token(_copy_value(actual))
            if exp_tok is not None and act_tok is not None and exp_tok != act_tok:
                return {
                    "expected_value": expected,
                    "actual_value": actual,
                    "expected": expected,
                    "actual": actual,
                    "mismatch": True,
                    "field": str(key),
                    "value": expected,
                }
    return None


def _operation_contradiction(op: dict[str, Any]) -> dict[str, Any] | None:
    for key in (
        "invariant_violation",
        "expectation_violation",
        "contradictory_write",
        "contradicts_expectation",
        "violated_invariant",
        "expected_mismatch",
    ):
        value = op.get(key)
        if value:
            return {key: value, "field": key, "value": value}
    for mapping_key in ("metadata", "evidence", "expectation", "invariant", "lineage_metadata"):
        found = _mapping_contradiction(op.get(mapping_key))
        if found:
            found = dict(found)
            found["source"] = mapping_key
            return found
    if _contains_contradiction_flag(_op_flags(op)):
        flags = [f for f in _op_flags(op) if _contains_contradiction_flag([f])]
        return {"flags": flags, "field": "flags", "value": flags}
    diagnostics = _as_list(op.get("diagnostics"))
    for diag in diagnostics:
        if isinstance(diag, dict):
            code = _text(diag.get("code")).lower()
            if "contradict" in code or "invariant" in code or "expectation" in code:
                return {"diagnostic": diag}
    return None


def _dependency_contradiction(
    deps_by_op: dict[str, list[dict[str, Any]]],
    earlier_op_id: str,
    later_op_id: str,
) -> dict[str, Any] | None:
    pair = {earlier_op_id, later_op_id}
    candidates: list[dict[str, Any]] = []
    seen_ids: set[int] = set()
    for op_id in (later_op_id, earlier_op_id):
        for dep in deps_by_op.get(op_id, []):
            if id(dep) in seen_ids:
                continue
            seen_ids.add(id(dep))
            candidates.append(dep)
    for dep in candidates:
        endpoints = {dep.get("from_operation"), dep.get("to_operation")}
        if not endpoints.intersection(pair):
            continue
        if dep.get("from_operation") not in pair or dep.get("to_operation") not in pair:
            # Allow a dependency involving the later operation when it carries
            # explicit violation evidence, even if the earlier endpoint differs.
            if later_op_id not in endpoints:
                continue
        dtype = _text(dep.get("type")).lower()
        reason = _text(dep.get("reason")).lower()
        provenance = _text(dep.get("provenance")).lower()
        if any(token in dtype for token in ("contradict", "invariant", "expectation_violation")):
            return {"dependency_id": dep.get("id"), "type": dep.get("type"), "reason": dep.get("reason")}
        if any(token in reason for token in ("violated invariant", "violated expectation", "contradicts")):
            if provenance in ("proven", "possible", ""):
                return {"dependency_id": dep.get("id"), "type": dep.get("type"), "reason": dep.get("reason")}
    return None


# ---------------------------------------------------------------------------
# Main builder
# ---------------------------------------------------------------------------


def build_lineage(
    operations: list[dict],
    dependencies: list[dict] | None = None,
    cfg: Any = None,
    *,
    compact: bool = False,
) -> dict:
    """Build chronological record/column lineage, overrides and final state."""
    del cfg  # Reserved by contract; lineage behavior is config-independent.
    diagnostics: list[dict[str, Any]] = []
    ops_list = operations if isinstance(operations, list) else []
    ordered_ops, ignored_ops, total_ops = _ordered_operations(ops_list)

    # Dependencies may be passed directly as a list or wrapped.
    deps: list[dict[str, Any]] = []
    if isinstance(dependencies, dict):
        deps = [d for d in _as_list(dependencies.get("dependencies")) if isinstance(d, dict)]
    elif isinstance(dependencies, (list, tuple)):
        deps = [d for d in dependencies if isinstance(d, dict)]

    op_positions: dict[str, int] = {}
    op_by_id: dict[str, dict[str, Any]] = {}
    for pos, op in enumerate(ordered_ops):
        op_id = _text(op.get("id"))
        if op_id:
            op_positions[op_id] = pos
            op_by_id[op_id] = op
    deps_by_op: dict[str, list[dict[str, Any]]] = {}
    for dep in deps:
        for endpoint_key in ("from_operation", "to_operation"):
            endpoint = _text(dep.get(endpoint_key))
            if endpoint:
                deps_by_op.setdefault(endpoint, []).append(dep)

    entries: list[dict[str, Any]] = []
    sequence_counter = 0
    op_local_counter: dict[str, int] = {}
    selector_cache: dict[str, dict[str, Any]] = {}
    read_events: list[_ReadEvent] = []
    effective_op_ids: set[str] = set()
    skipped_effective_ops = 0
    unresolved_operation_count = 0
    truncated_insert_count = 0
    entries_by_op: dict[str, list[dict[str, Any]]] = {}

    def next_local(op_id: str) -> int:
        value = op_local_counter.get(op_id, 0) + 1
        op_local_counter[op_id] = value
        return value

    def add_diag(
        code: str,
        message: str,
        *,
        severity: str = "warning",
        op: dict[str, Any] | None = None,
        database: str | None = None,
        table: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        item: dict[str, Any] = {
            "code": code,
            "severity": severity,
            "message": message,
        }
        if op is not None:
            item["operation_id"] = op.get("id")
            item["migration_id"] = op.get("migration_id")
            database = database if database is not None else _selector_db(op)
            table = table if table is not None else op.get("table")
        if database not in (None, ""):
            item["database"] = database
        if table:
            item["table"] = table
        if details:
            item["details"] = details
        diagnostics.append(item)

    def emit_entry(
        *,
        op: dict[str, Any],
        database: str,
        table: str | None,
        event: str,
        column: str | None,
        value: dict[str, Any] | None,
        action: str,
        scope: str,
        key_info: dict[str, Any] | None = None,
        evidence: str = "static_exact",
        flags: Iterable[str] = (),
        notes: Iterable[str] = (),
        condition: Any = None,
        selector: dict[str, Any] | None = None,
        ordinal: Any = None,
        row_index: int | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        nonlocal sequence_counter
        sequence_counter += 1
        op_id = _text(op.get("id")) or f"{op.get('migration_id')}:{op.get('statement_ordinal')}:{op.get('operation_ordinal')}"
        key_columns = None
        key_values = None
        key_signature = None
        if scope == "proven_record" and key_info is not None:
            key_columns = list(key_info.get("key_columns") or [])
            key_values = [_copy_value(v) for v in (key_info.get("key_values") or [])]
            key_signature = key_info.get("key_signature")
        flag_list: list[str] = []
        for flag in flags:
            if flag is None:
                continue
            text_flag = str(flag)
            if text_flag and text_flag not in flag_list:
                flag_list.append(text_flag)
        note_list: list[str] = []
        for note in notes:
            if note is None:
                continue
            text_note = str(note)
            if text_note and text_note not in note_list:
                note_list.append(text_note)
        entry: dict[str, Any] = {
            "id": model.stable_id(
                "lin",
                database,
                table or "",
                key_signature or "broad",
                column or "",
                op_id,
                event,
                action,
                next_local(op_id),
            ),
            "database": database,
            "table": table,
            "migration_id": op.get("migration_id"),
            "operation_id": op.get("id"),
            "operation_kind": op.get("kind"),
            "sequence": sequence_counter,
            "column": column,
            "event": event,
            "value": _copy_value(value) if value is not None else None,
            "action": action,
            "scope": scope,
            "key_columns": key_columns,
            "key_values": key_values,
            "key_signature": key_signature,
            "condition": condition if condition is not None else op.get("condition"),
            "evidence": evidence,
            "source": dict(op.get("source") or {}) if isinstance(op.get("source"), dict) else op.get("source"),
            "flags": flag_list,
            "notes": note_list,
            "selector_type": (selector or {}).get("type") if isinstance(selector, dict) else None,
        }
        if scope == "broad" and isinstance(selector, dict) and not compact:
            entry["selector"] = _safe_selector_copy(selector)
            if selector.get("raw") is not None:
                entry["selector_raw"] = selector.get("raw")
        elif not compact:
            entry["selector"] = None
        if compact:
            # Compact persisted records keep essential provenance without
            # duplicating large WHERE ASTs/notes/guard metadata on every entry.
            for drop_key in (
                "notes",
                "condition",
                "selector",
                "selector_raw",
                "ordinal",
                "operation_kind",
                "selector_type",
            ):
                entry.pop(drop_key, None)
            if isinstance(entry.get("flags"), list):
                # Keep only the compact flag vocabulary relevant to coverage.
                keep_flags = [
                    f
                    for f in entry["flags"]
                    if f in ("broad_scope", "coverage_gap", "unresolved", "rows_truncated", "conditional_write", "symbolic_value")
                ]
                if keep_flags:
                    entry["flags"] = keep_flags
                else:
                    entry.pop("flags", None)
        if ordinal is not None:
            entry["ordinal"] = ordinal
        if row_index is not None:
            entry["row_index"] = row_index
        if extra:
            for key, val in extra.items():
                if key not in entry:
                    entry[key] = val
        entries.append(entry)
        entries_by_op.setdefault(op_id, []).append(entry)
        return entry

    def entry_evidence(
        op: dict[str, Any],
        value: dict[str, Any],
        scope: str,
        *,
        assignment: dict[str, Any] | None = None,
        extra_conditional: bool = False,
        extra_symbolic: bool = False,
    ) -> tuple[str, bool, bool, bool]:
        """Return (evidence, conditional, symbolic, unresolved)."""
        kind = _text(op.get("kind")).lower()
        confidence = _text(op.get("confidence")).lower()
        parse_status = _text(op.get("parse_status")).lower()
        condition_obj = op.get("condition")
        ledger_guard_only = False
        if isinstance(condition_obj, dict):
            ctype = _text(condition_obj.get("type") or condition_obj.get("kind")).lower()
            if ctype == "ledger_guard" or (
                "guard_form" in condition_obj and "ledger_id" in condition_obj
            ):
                ledger_guard_only = True
        unresolved = kind == "unresolved" or parse_status == "unresolved" or confidence == "unresolved"
        symbolic = extra_symbolic or _value_is_symbolic(value) or confidence == "static_symbolic"
        selector_obj = op.get("selector") if isinstance(op.get("selector"), dict) else {}
        selector_conditional = bool(selector_obj.get("conditional") or selector_obj.get("extra_predicates"))
        conditional = (
            extra_conditional
            or selector_conditional
            or _condition_is_conditional(condition_obj)
            or _flags_are_conditional(op, assignment)
            or (confidence == "static_conditional" and not ledger_guard_only)
            or parse_status == "partial"
            or value.get("kind") == "default"
        )
        if unresolved:
            return "unresolved", conditional, symbolic, True
        if symbolic:
            return "static_symbolic", conditional, symbolic, False
        if conditional:
            return "static_conditional", conditional, symbolic, False
        if scope == "broad":
            return "static_conditional", conditional, symbolic, False
        if confidence in ("", "static_exact") or (confidence == "static_conditional" and ledger_guard_only):
            return "static_exact", conditional, symbolic, False
        if confidence in ("static_conditional", "static_symbolic", "runtime_observed"):
            return ("static_symbolic" if confidence == "static_symbolic" else "static_conditional"), conditional, symbolic, False
        return "static_conditional", conditional, symbolic, False

    def common_flags(
        evidence: str,
        *,
        scope: str,
        conditional: bool = False,
        symbolic: bool = False,
        unresolved: bool = False,
        extra: Iterable[str] = (),
    ) -> list[str]:
        flags: list[str] = list(extra)
        if scope == "broad":
            flags.extend(["broad_scope", "coverage_gap"])
        if conditional:
            flags.append("conditional_write")
        if symbolic:
            flags.append("symbolic_value")
        if unresolved or evidence == "unresolved":
            flags.append("unresolved")
        return flags

    def add_read_events_for_op(
        op: dict[str, Any],
        pos: int,
        sel_info: dict[str, Any],
    ) -> None:
        op_id = _text(op.get("id"))
        if not op_id:
            return
        selector = op.get("selector") if isinstance(op.get("selector"), dict) else None
        sel_table = sel_info.get("table")
        sel_db = sel_info.get("database")
        sel_keys = sel_info.get("keys") or []
        sel_sigs = frozenset(k.get("key_signature") for k in sel_keys if k.get("key_signature"))
        reads = _as_list(op.get("reads"))
        for read in reads:
            if not isinstance(read, dict):
                continue
            rtable = read.get("table") or op.get("table") or sel_table
            if not rtable:
                continue
            rdb = _text(read.get("database") or read.get("target_database"))
            if not rdb:
                rdb = _selector_db(op, read) if (read.get("database") or read.get("target_database")) else _selector_db(op, selector)
            raw_columns = read.get("columns")
            if isinstance(raw_columns, (list, tuple)) and raw_columns:
                columns: tuple[str, ...] | None = tuple(str(c) for c in raw_columns)
            else:
                columns = None
            source = _text(read.get("source")).lower()
            restricted = False
            key_sigs: frozenset[str] = frozenset()
            if (
                sel_keys
                and sel_table
                and str(rtable) == str(sel_table)
                and rdb == sel_db
                and source not in ("subquery", "join", "select", "derived", "insert_select", "src")
            ):
                restricted = True
                key_sigs = sel_sigs
            event = _ReadEvent(pos, op_id, rdb, str(rtable), columns, restricted, key_sigs, source)
            read_events.append(event)

    # ------------------------------------------------------------------
    # Pass 1: emit chronological entries
    # ------------------------------------------------------------------

    for pos, op in enumerate(ordered_ops):
        op_id = _text(op.get("id"))
        if op_id:
            effective_op_ids.add(op_id)
        selector = op.get("selector") if isinstance(op.get("selector"), dict) else None
        sel_info = _analyze_selector(selector, op, diagnostics)
        if op_id:
            selector_cache[op_id] = sel_info
        add_read_events_for_op(op, pos, sel_info)

        kind = _text(op.get("kind")).lower()
        parse_status = _text(op.get("parse_status")).lower()
        confidence = _text(op.get("confidence")).lower()
        op_database = _selector_db(op, None)
        sel_database = sel_info.get("database") or op_database
        sel_table = sel_info.get("table")
        sel_keys: list[dict[str, Any]] = sel_info.get("keys") or []

        def emit_proven_pair(
            key_info: dict[str, Any],
            *,
            table: str | None,
            database: str,
            event: str,
            column: str | None,
            value: dict[str, Any],
            action: str,
            evidence: str,
            flags: Iterable[str],
            notes: Iterable[str] = (),
            condition: Any = None,
            selector_obj: dict[str, Any] | None = None,
            ordinal: Any = None,
            row_index: int | None = None,
            extra: dict[str, Any] | None = None,
        ) -> dict[str, Any]:
            return emit_entry(
                op=op,
                database=database,
                table=table,
                event=event,
                column=column,
                value=value,
                action=action,
                scope="proven_record",
                key_info=key_info,
                evidence=evidence,
                flags=flags,
                notes=notes,
                condition=condition,
                selector=selector_obj,
                ordinal=ordinal,
                row_index=row_index,
                extra=extra,
            )

        def emit_broad(
            *,
            table: str | None,
            database: str,
            event: str,
            column: str | None,
            value: dict[str, Any] | None,
            action: str,
            evidence: str,
            flags: Iterable[str],
            notes: Iterable[str] = (),
            condition: Any = None,
            selector_obj: dict[str, Any] | None = None,
            ordinal: Any = None,
            row_index: int | None = None,
            extra: dict[str, Any] | None = None,
        ) -> dict[str, Any]:
            return emit_entry(
                op=op,
                database=database,
                table=table,
                event=event,
                column=column,
                value=value,
                action=action,
                scope="broad",
                key_info=None,
                evidence=evidence,
                flags=flags,
                notes=notes,
                condition=condition,
                selector=selector_obj,
                ordinal=ordinal,
                row_index=row_index,
                extra=extra,
            )

        def emit_truncated_selector_gap() -> None:
            if not sel_info.get("truncated"):
                return
            is_delete = _text(op.get("kind")).lower() == "delete"
            value = None if is_delete else _unknown_value(raw=selector.get("raw") if isinstance(selector, dict) else None)
            flags = ["coverage_gap", "truncated_key_set", "broad_scope"]
            if is_delete:
                flags.append("row_delete")
            emit_broad(
                table=sel_table or op.get("table"),
                database=sel_database,
                event="delete" if is_delete else "update",
                column=None,
                value=value,
                action="delete" if is_delete else "unknown",
                evidence="static_conditional",
                flags=flags,
                notes=[
                    "finite_key_set_truncated_remainder",
                    f"expanded_keys={len(sel_keys)}",
                    f"original_count={sel_info.get('original_count')}",
                ],
                selector_obj=selector,
                extra={"truncated": True, "original_count": sel_info.get("original_count")},
            )

        if kind == "update":
            assignments_raw = _as_list(op.get("assignments"))
            assignments = [a for a in assignments_raw if isinstance(a, dict)]
            if not assignments:
                # Fallback to writes metadata: preserve columns with unknown values.
                for write in _as_list(op.get("writes")):
                    if not isinstance(write, dict):
                        continue
                    wtable = write.get("table") or op.get("table")
                    wdb = _text(write.get("database") or write.get("target_database")) or op_database
                    for column in _as_list(write.get("columns")):
                        assignments.append(
                            {
                                "column": str(column),
                                "value": _unknown_value(),
                                "target_table": wtable,
                                "ordinal": len(assignments) + 1,
                                "_database": wdb,
                                "_fallback_write": True,
                            }
                        )
            proven_assignments: list[dict[str, Any]] = []
            broad_assignments: list[dict[str, Any]] = []
            for assignment in assignments:
                target_table = assignment.get("target_table") or op.get("table") or sel_table
                target_db = _text(
                    assignment.get("database")
                    or assignment.get("target_database")
                    or assignment.get("_database")
                ) or op_database
                if (
                    sel_keys
                    and sel_table
                    and str(target_table) == str(sel_table)
                    and target_db == sel_database
                ):
                    proven_assignments.append({**assignment, "_target_table": str(target_table), "_target_db": target_db})
                else:
                    broad_assignments.append({**assignment, "_target_table": str(target_table) if target_table else None, "_target_db": target_db})

            if proven_assignments and sel_keys:
                for key_info in sel_keys:
                    for assignment in proven_assignments:
                        column = assignment.get("column")
                        if column is None:
                            continue
                        column = str(column)
                        value = _copy_value(assignment.get("value"))
                        action = _action_for_assignment(assignment, value, _op_flags(op))
                        evidence, conditional, symbolic, unresolved = entry_evidence(
                            op, value, "proven_record", assignment=assignment
                        )
                        flags = common_flags(
                            evidence,
                            scope="proven_record",
                            conditional=conditional,
                            symbolic=symbolic,
                            unresolved=unresolved,
                            extra=(),
                        )
                        if action == "arithmetic":
                            flags.append("arithmetic_assignment")
                        if assignment.get("_fallback_write"):
                            flags.append("missing_assignment_value")
                        notes = [f"selector:{sel_info.get('type')}"]
                        if assignment.get("_fallback_write"):
                            notes.append("assignment_missing_used_unknown")
                        emit_proven_pair(
                            key_info,
                            table=assignment.get("_target_table") or op.get("table"),
                            database=assignment.get("_target_db") or op_database,
                            event="update",
                            column=column,
                            value=value,
                            action=action,
                            evidence=evidence,
                            flags=flags,
                            notes=notes,
                            selector_obj=selector,
                            ordinal=assignment.get("ordinal"),
                        )

            for assignment in broad_assignments:
                column = assignment.get("column")
                if column is None:
                    continue
                column = str(column)
                value = _copy_value(assignment.get("value"))
                action = _action_for_assignment(assignment, value, _op_flags(op))
                evidence, conditional, symbolic, unresolved = entry_evidence(
                    op, value, "broad", assignment=assignment
                )
                flags = common_flags(
                    evidence,
                    scope="broad",
                    conditional=conditional,
                    symbolic=symbolic,
                    unresolved=unresolved,
                    extra=("broad_selector",),
                )
                if action == "arithmetic":
                    flags.append("arithmetic_assignment")
                if assignment.get("_fallback_write"):
                    flags.append("missing_assignment_value")
                notes = [f"selector:{sel_info.get('type') or 'missing'}"]
                if sel_info.get("reason"):
                    notes.append(str(sel_info["reason"]))
                if assignment.get("_fallback_write"):
                    notes.append("assignment_missing_used_unknown")
                emit_broad(
                    table=assignment.get("_target_table") or sel_table or op.get("table"),
                    database=assignment.get("_target_db") or op_database,
                    event="update",
                    column=column,
                    value=value,
                    action=action,
                    evidence=evidence,
                    flags=flags,
                    notes=notes,
                    selector_obj=selector,
                    ordinal=assignment.get("ordinal"),
                )

            emit_truncated_selector_gap()
            if parse_status == "unresolved" or confidence == "unresolved":
                unresolved_operation_count += 1
                add_diag(
                    "unresolved_operation",
                    "effective update operation is unresolved; known assignments were indexed with unresolved evidence",
                    op=op,
                    database=op_database,
                    table=sel_table or op.get("table"),
                )

        elif kind in ("insert", "replace", "insert_select"):
            insert = op.get("insert") if isinstance(op.get("insert"), dict) else {}
            mode = _text(insert.get("mode")).lower()
            is_replace = kind == "replace" or bool(insert.get("replace")) or mode == "replace"
            select_raw = insert.get("select_raw")
            is_select = kind == "insert_select" or bool(select_raw) or mode in ("insert_select", "select")
            columns_raw = insert.get("columns")
            if isinstance(columns_raw, (list, tuple)) and columns_raw:
                columns = [str(c) for c in columns_raw]
            else:
                columns = []
            rows_raw = insert.get("rows")
            rows = list(rows_raw) if isinstance(rows_raw, (list, tuple)) else []
            row_count = insert.get("row_count")
            if not isinstance(row_count, int) or isinstance(row_count, bool):
                row_count = len(rows)
            rows_truncated = bool(insert.get("rows_truncated"))
            insert_table = op.get("table") or sel_table
            if not insert_table:
                writes = [w for w in _as_list(op.get("writes")) if isinstance(w, dict) and w.get("table")]
                if writes:
                    insert_table = writes[0].get("table")
            insert_db = op_database
            event = "replace" if is_replace else "insert"
            replace_flags = ["replace_event", "may_delete", "may_reinsert"] if is_replace else []

            if not columns:
                write_columns: list[str] = []
                for write in _as_list(op.get("writes")):
                    if isinstance(write, dict) and str(write.get("table") or "") == str(insert_table or ""):
                        for col in _as_list(write.get("columns")):
                            if str(col) not in write_columns:
                                write_columns.append(str(col))
                columns = write_columns

            if rows and not is_select:
                key_extract = _extract_insert_keys(op, insert, selector, sel_info, columns, rows)
                key_columns = key_extract.get("key_columns")
                row_keys = key_extract.get("row_keys") or []
                if not columns and row_keys:
                    # Derive columns only from struct info if parser omitted them.
                    columns = []
                proven_row_count = 0
                unproven_row_count = 0
                for row_index, row in enumerate(rows):
                    row_map = _row_values_for_columns(row, columns)
                    key_values = row_keys[row_index] if row_index < len(row_keys) else None
                    signature = (
                        canonical_key_signature(key_columns, key_values)
                        if key_columns and key_values is not None
                        else None
                    )
                    if signature is not None and key_columns and key_values is not None:
                        proven_row_count += 1
                        key_info = {
                            "key_columns": key_columns,
                            "key_values": key_values,
                            "key_signature": signature,
                            "key_kind": insert.get("key_kind"),
                            "evidence": "schema",
                        }
                        emit_columns = columns if columns else list(row_map.keys())
                        for column in emit_columns:
                            value = row_map.get(column, _unknown_value())
                            action = "insert"
                            evidence, conditional, symbolic, unresolved = entry_evidence(
                                op,
                                value,
                                "proven_record",
                                extra_conditional=bool(insert.get("ignore")),
                            )
                            flags = common_flags(
                                evidence,
                                scope="proven_record",
                                conditional=conditional,
                                symbolic=symbolic,
                                unresolved=unresolved,
                                extra=tuple(replace_flags),
                            )
                            if insert.get("ignore"):
                                flags.append("insert_ignore")
                            if insert.get("on_duplicate_key_update"):
                                flags.append("on_duplicate_key_update")
                            notes = [f"insert_columns:{','.join(columns)}"] if columns else []
                            emit_proven_pair(
                                key_info,
                                table=str(insert_table) if insert_table else None,
                                database=insert_db,
                                event=event,
                                column=column,
                                value=value,
                                action=action,
                                evidence=evidence,
                                flags=flags,
                                notes=notes,
                                selector_obj=selector,
                                ordinal=row_index,
                                row_index=row_index,
                            )
                    else:
                        unproven_row_count += 1
                if unproven_row_count:
                    flags = common_flags(
                        "static_conditional",
                        scope="broad",
                        conditional=True,
                        extra=tuple(replace_flags) + ("missing_schema_key_evidence",),
                    )
                    emit_columns = columns if columns else [None]
                    for column in emit_columns:
                        emit_broad(
                            table=str(insert_table) if insert_table else None,
                            database=insert_db,
                            event=event,
                            column=column,
                            value=_unknown_value(raw=f"{unproven_row_count} unkeyed row(s)"),
                            action="insert",
                            evidence="static_conditional",
                            flags=flags,
                            notes=[
                                "insert_rows_without_proven_key",
                                f"row_count={row_count}",
                                f"unproven_rows={unproven_row_count}",
                                f"key_evidence={key_extract.get('reason') or 'missing'}",
                            ],
                            selector_obj=selector,
                        )
                if rows_truncated:
                    truncated_insert_count += 1
                    gap_flags = common_flags(
                        "static_conditional",
                        scope="broad",
                        conditional=True,
                        extra=("rows_truncated", "insert_rows_truncated") + tuple(replace_flags),
                    )
                    gap_entry = emit_broad(
                        table=str(insert_table) if insert_table else None,
                        database=insert_db,
                        event=event,
                        column=None,
                        value=_unknown_value(raw="rows_truncated"),
                        action="insert",
                        evidence="static_conditional",
                        flags=gap_flags,
                        notes=[
                            "insert_rows_truncated",
                            f"row_count={row_count}",
                            f"rows_indexed={len(rows)}",
                        ],
                        selector_obj=selector,
                        extra={
                            "rows_truncated": True,
                            "row_count": row_count,
                            "rows_indexed": len(rows),
                        },
                    )
                    add_diag(
                        "insert_rows_truncated",
                        "insert rows were truncated; indexed rows are proven and remaining rows are a broad coverage gap",
                        op=op,
                        database=insert_db,
                        table=str(insert_table) if insert_table else None,
                        details={"row_count": row_count, "rows_indexed": len(rows), "gap_entry_id": gap_entry["id"]},
                    )
                # ON DUPLICATE KEY UPDATE writes only when duplicate keys exist.
                odu = insert.get("on_duplicate_key_update")
                if odu:
                    odu_assignments: list[dict[str, Any]] = []
                    if isinstance(odu, list):
                        for item in odu:
                            if isinstance(item, dict):
                                if "column" in item:
                                    odu_assignments.append(item)
                                elif isinstance(item.get("assignments"), list):
                                    odu_assignments.extend(a for a in item["assignments"] if isinstance(a, dict))
                    elif isinstance(odu, dict):
                        if isinstance(odu.get("assignments"), list):
                            odu_assignments = [a for a in odu["assignments"] if isinstance(a, dict)]
                        elif "column" in odu:
                            odu_assignments = [odu]
                    if odu_assignments and key_extract.get("evidence"):
                        for row_index, key_values in enumerate(row_keys):
                            if key_values is None or not key_columns:
                                continue
                            signature = canonical_key_signature(key_columns, key_values)
                            if signature is None:
                                continue
                            key_info = {
                                "key_columns": key_columns,
                                "key_values": key_values,
                                "key_signature": signature,
                                "key_kind": insert.get("key_kind"),
                                "evidence": "schema",
                            }
                            for assignment in odu_assignments:
                                column = assignment.get("column")
                                if column is None:
                                    continue
                                value = _copy_value(assignment.get("value"))
                                action = _action_for_assignment(assignment, value, _op_flags(op))
                                evidence, conditional, symbolic, unresolved = entry_evidence(
                                    op,
                                    value,
                                    "proven_record",
                                    assignment=assignment,
                                    extra_conditional=True,
                                )
                                flags = common_flags(
                                    evidence,
                                    scope="proven_record",
                                    conditional=True,
                                    symbolic=symbolic,
                                    unresolved=unresolved,
                                    extra=("on_duplicate_key_update",),
                                )
                                emit_proven_pair(
                                    key_info,
                                    table=str(insert_table) if insert_table else None,
                                    database=insert_db,
                                    event="update",
                                    column=str(column),
                                    value=value,
                                    action=action,
                                    evidence=evidence,
                                    flags=flags,
                                    notes=["on_duplicate_key_update_branch"],
                                    selector_obj=selector,
                                    ordinal=assignment.get("ordinal"),
                                    row_index=row_index,
                                )
            else:
                # INSERT SELECT / symbolic source or REPLACE without rows.
                symbolic_raw = select_raw if select_raw is not None else (op.get("raw_excerpt") or "")
                value = _unknown_value(raw=symbolic_raw)
                flags = common_flags(
                    "static_symbolic",
                    scope="broad",
                    symbolic=True,
                    extra=tuple(replace_flags) + ("insert_select", "symbolic_source"),
                )
                emit_columns = columns if columns else [None]
                for column in emit_columns:
                    emit_broad(
                        table=str(insert_table) if insert_table else None,
                        database=insert_db,
                        event=event,
                        column=column,
                        value=value,
                        action="insert",
                        evidence="static_symbolic",
                        flags=flags,
                        notes=[
                            "insert_select_or_symbolic_source",
                            f"select_raw={symbolic_raw}" if symbolic_raw else "select_source_unknown",
                        ],
                        selector_obj=selector,
                    )
                if rows_truncated:
                    truncated_insert_count += 1
                    emit_broad(
                        table=str(insert_table) if insert_table else None,
                        database=insert_db,
                        event=event,
                        column=None,
                        value=_unknown_value(raw="rows_truncated"),
                        action="insert",
                        evidence="static_symbolic",
                        flags=common_flags(
                            "static_symbolic",
                            scope="broad",
                            symbolic=True,
                            extra=("rows_truncated",) + tuple(replace_flags),
                        ),
                        notes=["insert_rows_truncated", f"row_count={row_count}"],
                        selector_obj=selector,
                    )
            if parse_status == "unresolved" or confidence == "unresolved":
                unresolved_operation_count += 1
                gap_entry = emit_broad(
                    table=str(insert_table) if insert_table else None,
                    database=insert_db,
                    event="unresolved",
                    column=None,
                    value=_unknown_value(raw=op.get("raw_excerpt") or (selector.get("raw") if isinstance(selector, dict) else None)),
                    action="unknown",
                    evidence="unresolved",
                    flags=["broad_scope", "coverage_gap", "unresolved_operation"],
                    notes=[
                        f"operation_kind:{kind or 'unknown'}",
                        "unresolved_operation_coverage_gap",
                    ],
                    selector_obj=selector,
                )
                add_diag(
                    "unresolved_operation",
                    "effective insert/replace operation is unresolved; emitted as a broad coverage gap",
                    op=op,
                    database=insert_db,
                    table=str(insert_table) if insert_table else None,
                    details={"gap_entry_id": gap_entry["id"]},
                )

        elif kind == "delete":
            targets: list[tuple[str, str | None]] = []
            seen_targets: set[tuple[str, str | None]] = set()
            for write in _as_list(op.get("writes")):
                if not isinstance(write, dict):
                    continue
                wtable = write.get("table")
                if not wtable:
                    continue
                wdb = _text(write.get("database") or write.get("target_database")) or op_database
                pair = (wdb, str(wtable))
                if pair not in seen_targets:
                    seen_targets.add(pair)
                    targets.append(pair)
            default_table = sel_table or op.get("table")
            if not targets and default_table:
                targets.append((op_database, str(default_table)))
            if not targets:
                targets.append((op_database, None))
            matched_proven_table = False
            delete_unresolved = kind == "unresolved" or parse_status == "unresolved" or confidence == "unresolved"
            delete_conditional = (
                _condition_is_conditional(op.get("condition"))
                or _flags_are_conditional(op)
                or confidence == "static_conditional"
            )
            for target_db, target_table in targets:
                if (
                    sel_keys
                    and sel_table
                    and target_table is not None
                    and str(target_table) == str(sel_table)
                    and target_db == sel_database
                ):
                    matched_proven_table = True
                    for key_info in sel_keys:
                        evidence = (
                            "unresolved"
                            if delete_unresolved
                            else ("static_conditional" if delete_conditional else "static_exact")
                        )
                        flags = common_flags(
                            evidence,
                            scope="proven_record",
                            conditional=delete_conditional,
                            symbolic=False,
                            unresolved=delete_unresolved,
                            extra=("row_delete",),
                        )
                        emit_proven_pair(
                            key_info,
                            table=str(target_table),
                            database=target_db,
                            event="delete",
                            column=None,
                            value=None,
                            action="delete",
                            evidence=evidence,
                            flags=flags,
                            notes=[f"selector:{sel_info.get('type')}", "record_row_existence_delete"],
                            selector_obj=selector,
                        )
                else:
                    if delete_unresolved:
                        evidence = "unresolved"
                    elif sel_info.get("reason") == "selector_missing_schema_evidence" or sel_info.get("reason") == "selector_missing_key_columns_or_values":
                        evidence = "unresolved"
                    else:
                        evidence = "static_conditional"
                    flags = common_flags(
                        evidence,
                        scope="broad",
                        conditional=delete_conditional,
                        symbolic=False,
                        unresolved=delete_unresolved,
                        extra=("row_delete", "broad_selector"),
                    )
                    notes = [f"selector:{sel_info.get('type') or 'missing'}", "broad_delete"]
                    if sel_info.get("reason"):
                        notes.append(str(sel_info["reason"]))
                    emit_broad(
                        table=str(target_table) if target_table else None,
                        database=target_db,
                        event="delete",
                        column=None,
                        value=None,
                        action="delete",
                        evidence=evidence,
                        flags=flags,
                        notes=notes,
                        selector_obj=selector,
                    )
            emit_truncated_selector_gap()
            if parse_status == "unresolved" or confidence == "unresolved":
                unresolved_operation_count += 1
                add_diag(
                    "unresolved_operation",
                    "effective delete operation is unresolved; indexed as unresolved coverage gap",
                    op=op,
                    database=op_database,
                    table=sel_table or op.get("table"),
                )

        elif kind in ("truncate", "drop_table"):
            table = op.get("table") or sel_table
            if not table:
                for write in _as_list(op.get("writes")):
                    if isinstance(write, dict) and write.get("table"):
                        table = write.get("table")
                        break
            evidence = (
                "unresolved"
                if (kind == "unresolved" or parse_status == "unresolved" or confidence == "unresolved")
                else "static_conditional"
            )
            conditional = (
                _condition_is_conditional(op.get("condition"))
                or _flags_are_conditional(op)
                or confidence == "static_conditional"
            )
            unresolved = evidence == "unresolved"
            flags = common_flags(
                evidence,
                scope="broad",
                conditional=conditional,
                symbolic=False,
                unresolved=unresolved,
                extra=("row_delete", "ddl_" + kind, "broad_selector"),
            )
            emit_broad(
                table=str(table) if table else None,
                database=op_database,
                event="delete",
                column=None,
                value=None,
                action="delete",
                evidence=evidence,
                flags=flags,
                notes=[f"operation_kind:{kind}", "all_rows_deleted_or_dropped"],
                selector_obj=selector,
            )

        elif (
            kind in ("unresolved", "execute", "call")
            or parse_status == "unresolved"
            or confidence == "unresolved"
        ):
            unresolved_operation_count += 1
            table = op.get("table") or sel_table
            if not table:
                for write in _as_list(op.get("writes")):
                    if isinstance(write, dict) and write.get("table"):
                        table = write.get("table")
                        break
            raw = op.get("raw_excerpt") or (selector.get("raw") if isinstance(selector, dict) else None)
            value = _unknown_value(raw=raw)
            flags = ["broad_scope", "coverage_gap", "unresolved_operation"]
            if kind in ("execute", "call"):
                flags.append("dynamic_sql_unresolved" if kind == "execute" else "unresolved_procedure_call")
            emit_broad(
                table=str(table) if table else None,
                database=op_database,
                event="unresolved",
                column=None,
                value=value,
                action="unknown",
                evidence="unresolved",
                flags=flags,
                notes=[
                    f"operation_kind:{kind or 'unknown'}",
                    f"parse_status:{parse_status or 'unknown'}",
                    "unresolved_operation_coverage_gap",
                ],
                selector_obj=selector,
            )
            add_diag(
                "dynamic_sql_unresolved" if kind == "execute" else "unresolved_operation",
                "effective operation is unresolved and emitted as a broad coverage gap",
                op=op,
                database=op_database,
                table=str(table) if table else None,
                details={"kind": kind, "parse_status": parse_status, "confidence": confidence},
            )

        else:
            # Generic fallback for unknown effective operations that expose
            # writes metadata, or for known non-DML operations.
            writes = [w for w in _as_list(op.get("writes")) if isinstance(w, dict)]
            if writes:
                emitted_any = False
                for write in writes:
                    wtable = write.get("table") or op.get("table")
                    wdb = _text(write.get("database") or write.get("target_database")) or op_database
                    waction = _text(write.get("action")).lower()
                    columns = [str(c) for c in _as_list(write.get("columns"))]
                    if not columns:
                        columns = [None]  # type: ignore[list-item]
                    for column in columns:
                        if waction == "delete":
                            event = "delete"
                            action = "delete"
                            value = None
                        elif waction in ("insert", "replace"):
                            event = "replace" if waction == "replace" else "insert"
                            action = "insert"
                            value = _unknown_value(raw=op.get("raw_excerpt"))
                        else:
                            event = "update"
                            action = "set"
                            value = _unknown_value(raw=op.get("raw_excerpt"))
                        evidence, conditional, symbolic, unresolved = entry_evidence(op, value or _unknown_value(), "broad")
                        flags = common_flags(
                            evidence,
                            scope="broad",
                            conditional=conditional,
                            symbolic=symbolic,
                            unresolved=unresolved,
                            extra=("generic_write",),
                        )
                        note_list = [f"operation_kind:{kind or 'unknown'}", f"write_action:{waction or 'unknown'}"]
                        if sel_info.get("reason"):
                            note_list.append(str(sel_info["reason"]))
                        emit_broad(
                            table=str(wtable) if wtable else None,
                            database=wdb,
                            event=event,
                            column=column,
                            value=value,
                            action=action,
                            evidence=evidence,
                            flags=flags,
                            notes=note_list,
                            selector_obj=selector,
                        )
                        emitted_any = True
                if not emitted_any:
                    skipped_effective_ops += 1
            else:
                if parse_status == "unresolved":
                    unresolved_operation_count += 1
                    add_diag(
                        "unresolved_operation",
                        "effective operation is unresolved without write metadata",
                        op=op,
                        database=op_database,
                        table=sel_table or op.get("table"),
                    )
                    emit_broad(
                        table=sel_table or op.get("table"),
                        database=op_database,
                        event="unresolved",
                        column=None,
                        value=_unknown_value(raw=op.get("raw_excerpt")),
                        action="unknown",
                        evidence="unresolved",
                        flags=["broad_scope", "coverage_gap", "unresolved_operation"],
                        notes=[f"operation_kind:{kind or 'unknown'}", "unresolved_operation_coverage_gap"],
                        selector_obj=selector,
                    )
                else:
                    skipped_effective_ops += 1

    # ------------------------------------------------------------------
    # Pass 2: read index (operation reads + dependency read edges)
    # ------------------------------------------------------------------

    for dep in deps:
        dtype = _text(dep.get("type")).lower()
        if "read" not in dtype and dtype not in ("subquery_read",):
            continue
        frm_id = _text(dep.get("from_operation"))
        to_id = _text(dep.get("to_operation"))
        frm_op = op_by_id.get(frm_id)
        to_op = op_by_id.get(to_id)
        read_id: str | None = None
        if frm_op is not None and to_op is not None:
            frm_reads = bool(_as_list(frm_op.get("reads")))
            to_reads = bool(_as_list(to_op.get("reads")))
            if frm_reads and not to_reads:
                read_id = frm_id
            elif to_reads and not frm_reads:
                read_id = to_id
            elif frm_reads and to_reads:
                # Prefer endpoint with matching dependency table.
                dep_table = dep.get("table")
                if dep_table and any(
                    isinstance(r, dict) and str(r.get("table") or "") == str(dep_table)
                    for r in _as_list(frm_op.get("reads"))
                ):
                    read_id = frm_id
                elif dep_table and any(
                    isinstance(r, dict) and str(r.get("table") or "") == str(dep_table)
                    for r in _as_list(to_op.get("reads"))
                ):
                    read_id = to_id
                else:
                    read_id = to_id if dtype == "read_after_write" else frm_id
            else:
                if dtype == "read_after_write":
                    read_id = to_id
                elif dtype == "write_after_read":
                    read_id = frm_id
                else:
                    # subquery_read or unknown read dependency: prefer SELECT-like target.
                    if to_op is not None and _text(to_op.get("kind")).lower() in ("insert_select", "select"):
                        read_id = to_id
                    elif frm_op is not None and _text(frm_op.get("kind")).lower() in ("insert_select", "select"):
                        read_id = frm_id
                    else:
                        read_id = to_id
        elif frm_op is not None:
            read_id = frm_id
        elif to_op is not None:
            read_id = to_id
        if not read_id or read_id not in op_positions:
            continue
        read_op = op_by_id.get(read_id)
        if read_op is None:
            continue
        dep_db = _text(dep.get("database")) or _selector_db(read_op)
        dep_table = dep.get("table") or read_op.get("table")
        if not dep_table:
            sel = read_op.get("selector") if isinstance(read_op.get("selector"), dict) else None
            dep_table = _selector_key_table(sel, read_op)
        raw_columns = dep.get("columns")
        if isinstance(raw_columns, (list, tuple)) and raw_columns:
            columns: tuple[str, ...] | None = tuple(str(c) for c in raw_columns)
        else:
            columns = None
        sel_info = selector_cache.get(read_id, {})
        restricted = False
        key_sigs: frozenset[str] = frozenset()
        if sel_info.get("keys") and sel_info.get("table") and str(dep_table) == str(sel_info.get("table")):
            restricted = True
            key_sigs = frozenset(k.get("key_signature") for k in sel_info["keys"] if k.get("key_signature"))
        event = _ReadEvent(
            op_positions[read_id],
            read_id,
            dep_db,
            str(dep_table) if dep_table else None,
            columns,
            restricted,
            key_sigs,
            "dependency",
        )
        if dep.get("id"):
            event.dep_ids.add(str(dep.get("id")))
        read_events.append(event)

    read_index = _ReadIndex()
    for event in read_events:
        read_index.add(event)
    read_index.finalize()

    # ------------------------------------------------------------------
    # Pass 3: overrides and final assignments
    # ------------------------------------------------------------------

    entries_by_id: dict[str, dict[str, Any]] = {entry["id"]: entry for entry in entries}
    proven_groups: dict[tuple[str, str, str, str], list[dict[str, Any]]] = {}
    proven_records: dict[tuple[str, str, str], dict[str, Any]] = {}
    record_deletes: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    broad_by_column: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    broad_by_table: dict[tuple[str, str], list[dict[str, Any]]] = {}

    for entry in entries:
        database = entry.get("database") or ""
        table = entry.get("table")
        if entry.get("scope") == "proven_record":
            key_sig = entry.get("key_signature")
            if table is None or key_sig is None:
                continue
            record_key = (database, str(table), str(key_sig))
            meta = proven_records.setdefault(
                record_key,
                {
                    "key_columns": entry.get("key_columns") or [],
                    "key_values": entry.get("key_values") or [],
                    "key_signature": key_sig,
                },
            )
            if not meta["key_values"] and entry.get("key_values"):
                meta["key_columns"] = entry.get("key_columns") or []
                meta["key_values"] = entry.get("key_values")
            if entry.get("event") == "delete" and entry.get("column") is None:
                record_deletes.setdefault(record_key, []).append(entry)
            elif entry.get("event") in _WRITE_EVENTS and entry.get("column") is not None:
                group_key = (database, str(table), str(key_sig), str(entry.get("column")))
                proven_groups.setdefault(group_key, []).append(entry)
        elif entry.get("scope") == "broad" and table is not None:
            table_key = (database, str(table))
            column = entry.get("column")
            if column is not None:
                broad_by_column.setdefault((database, str(table), str(column)), []).append(entry)
            else:
                broad_by_table.setdefault(table_key, []).append(entry)

    for bucket in broad_by_column.values():
        bucket.sort(key=lambda e: e["sequence"])
    for bucket in broad_by_table.values():
        bucket.sort(key=lambda e: e["sequence"])

    broad_col_positions: dict[tuple[str, str, str], list[int]] = {
        key: [e["sequence"] for e in bucket] for key, bucket in broad_by_column.items()
    }
    broad_table_positions: dict[tuple[str, str], list[int]] = {
        key: [e["sequence"] for e in bucket] for key, bucket in broad_by_table.items()
    }

    def broad_entries_after(
        database: str,
        table: str,
        column: str,
        sequence: int,
        *,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        col_key = (database, table, column)
        col_bucket = broad_by_column.get(col_key)
        col_start = 0
        if col_bucket:
            positions = broad_col_positions[col_key]
            col_start = bisect_right(positions, sequence)
            end = None if limit is None else col_start + limit
            results.extend(col_bucket[col_start:end])
        table_key = (database, table)
        table_bucket = broad_by_table.get(table_key)
        if table_bucket:
            positions = broad_table_positions[table_key]
            start = bisect_right(positions, sequence)
            if limit is not None and results:
                # We only need a bounded merged sample; take enough from the
                # table bucket to merge with the column bucket sample.
                end = start + max(limit, 1) * 2
                results.extend(table_bucket[start:end])
            else:
                end = None if limit is None else start + limit
                results.extend(table_bucket[start:end])
        results.sort(key=lambda e: (e["sequence"], e["id"]))
        if limit is not None:
            results = results[:limit]
        return results

    def has_broad_after(database: str, table: str, column: str, sequence: int) -> bool:
        col_key = (database, table, column)
        col_bucket = broad_by_column.get(col_key)
        if col_bucket:
            positions = broad_col_positions[col_key]
            if bisect_right(positions, sequence) < len(col_bucket):
                return True
        table_key = (database, table)
        table_bucket = broad_by_table.get(table_key)
        if table_bucket:
            positions = broad_table_positions[table_key]
            if bisect_right(positions, sequence) < len(table_bucket):
                return True
        return False

    def intervening_reads(
        database: str,
        table: str,
        key_signature: str,
        column: str | None,
        earlier_op_id: str,
        later_op_id: str,
    ) -> tuple[bool, list[str], list[str]]:
        pos_earlier = op_positions.get(earlier_op_id)
        pos_later = op_positions.get(later_op_id)
        if pos_earlier is None or pos_later is None or pos_later <= pos_earlier:
            return False, [], []
        endpoints = {str(earlier_op_id), str(later_op_id)}
        read_ops, dep_ids = read_index.query(
            database,
            table,
            key_signature,
            column,
            pos_earlier,
            pos_later,
            endpoints,
        )
        return bool(read_ops), read_ops, dep_ids

    override_list: list[dict[str, Any]] = []

    def make_override(
        kind: str,
        *,
        earlier: dict[str, Any],
        later: dict[str, Any],
        record_key: tuple[str, str, str],
        column: str | None,
        key_columns: list[str],
        key_values: list[Any],
        reason: str | None = None,
        contradiction_evidence: dict[str, Any] | None = None,
        delete_entry: dict[str, Any] | None = None,
        comparison: str | None = None,
    ) -> dict[str, Any]:
        database, table, key_sig = record_key
        earlier_op_id = earlier.get("operation_id")
        later_op_id = later.get("operation_id")
        intervening, read_ops, dep_ids = intervening_reads(
            database,
            table,
            key_sig,
            column,
            str(earlier_op_id or ""),
            str(later_op_id or ""),
        )
        earlier_value = _copy_value(earlier.get("value")) if earlier.get("value") is not None else None
        later_value = _copy_value(later.get("value")) if later.get("value") is not None else None
        earlier_token = canonical_value_token(earlier_value) if earlier_value is not None else None
        later_token = canonical_value_token(later_value) if later_value is not None else None
        if comparison is None:
            if earlier_token is not None and later_token is not None:
                comparison = "equal_literal" if earlier_token == later_token else "different_literal"
            else:
                comparison = "not_comparable"
        values_evidence = {
            "earlier_evidence": earlier.get("evidence"),
            "later_evidence": later.get("evidence"),
            "earlier_action": earlier.get("action"),
            "later_action": later.get("action"),
            "earlier_value_kind": (earlier_value or {}).get("kind"),
            "later_value_kind": (later_value or {}).get("kind"),
            "earlier_normalized": earlier_token,
            "later_normalized": later_token,
            "comparison": comparison,
            "normalized_equal": (
                earlier_token == later_token
                if earlier_token is not None and later_token is not None
                else None
            ),
        }
        edge: dict[str, Any] = {
            "id": model.stable_id(
                "ovr",
                kind,
                database,
                table,
                key_sig,
                column or "",
                earlier.get("id") or "",
                later.get("id") or "",
            ),
            "kind": kind,
            "type": kind,
            "database": database,
            "table": table,
            "key_columns": list(key_columns),
            "key_values": [_copy_value(v) for v in key_values],
            "key_signature": key_sig,
            "column": column,
            "earlier_operation_id": earlier_op_id,
            "later_operation_id": later_op_id,
            "earlier_migration_id": earlier.get("migration_id"),
            "later_migration_id": later.get("migration_id"),
            "earlier_entry_id": earlier.get("id"),
            "later_entry_id": later.get("id"),
            "earlier_sequence": earlier.get("sequence"),
            "later_sequence": later.get("sequence"),
            "earlier_value": earlier_value,
            "later_value": later_value,
            "earlier_action": earlier.get("action"),
            "later_action": later.get("action"),
            "earlier_scope": earlier.get("scope"),
            "later_scope": later.get("scope"),
            "values_evidence": values_evidence,
            "intervening_read": intervening,
            "intervening_read_ops": read_ops,
            "intervening_read_dependencies": dep_ids,
            "proven": kind in ("sequential_override", "same_value_rewrite", "delete_reinsert", "contradictory_write"),
            "scope": "proven_record",
            "reason": reason,
        }
        if delete_entry is not None:
            edge["delete_entry_id"] = delete_entry.get("id")
            edge["delete_operation_id"] = delete_entry.get("operation_id")
            edge["delete_sequence"] = delete_entry.get("sequence")
        if contradiction_evidence:
            edge["contradiction_evidence"] = contradiction_evidence
            edge["evidence"] = contradiction_evidence
        if later.get("condition") is not None:
            edge["later_condition"] = later.get("condition")
        if earlier.get("condition") is not None:
            edge["earlier_condition"] = earlier.get("condition")
        override_list.append(edge)
        return edge

    def contradiction_for_pair(
        earlier: dict[str, Any],
        later: dict[str, Any],
    ) -> dict[str, Any] | None:
        earlier_op = op_by_id.get(str(earlier.get("operation_id") or ""))
        later_op = op_by_id.get(str(later.get("operation_id") or ""))
        if later_op is not None:
            found = _operation_contradiction(later_op)
            if found:
                return found
        if earlier_op is not None and earlier_op is not later_op:
            found = _operation_contradiction(earlier_op)
            if found and found.get("field") in ("contradictory_write", "invariant_violation", "expectation_violation"):
                return found
        dep_found = _dependency_contradiction(
            deps_by_op,
            str(earlier.get("operation_id") or ""),
            str(later.get("operation_id") or ""),
        )
        if dep_found:
            return dep_found
        return None

    def classify_and_emit_pair(
        earlier: dict[str, Any],
        later: dict[str, Any],
        *,
        record_key: tuple[str, str, str],
        column: str,
        key_columns: list[str],
        key_values: list[Any],
        delete_between: list[dict[str, Any]],
    ) -> None:
        contradiction = contradiction_for_pair(earlier, later)
        if contradiction is not None:
            make_override(
                "contradictory_write",
                earlier=earlier,
                later=later,
                record_key=record_key,
                column=column,
                key_columns=key_columns,
                key_values=key_values,
                reason="explicit_invariant_or_expectation_violation_evidence",
                contradiction_evidence=contradiction,
                comparison="contradictory_evidence",
            )
            return
        if later.get("event") == "replace" or delete_between:
            make_override(
                "delete_reinsert",
                earlier=earlier,
                later=later,
                record_key=record_key,
                column=column,
                key_columns=key_columns,
                key_values=key_values,
                reason="replace_or_delete_reinsert_lifecycle",
                delete_entry=delete_between[-1] if delete_between else None,
                comparison="delete_reinsert",
            )
            return
        earlier_tok = canonical_value_token(earlier.get("value")) if earlier.get("value") is not None else None
        later_tok = canonical_value_token(later.get("value")) if later.get("value") is not None else None
        earlier_static = earlier.get("evidence") == "static_exact" and earlier_tok is not None
        later_static = later.get("evidence") == "static_exact" and later_tok is not None
        if earlier_static and later_static:
            if earlier_tok == later_tok:
                make_override(
                    "same_value_rewrite",
                    earlier=earlier,
                    later=later,
                    record_key=record_key,
                    column=column,
                    key_columns=key_columns,
                    key_values=key_values,
                    reason="adjacent_proven_equal_literal_rewrite",
                    comparison="equal_literal",
                )
            else:
                make_override(
                    "sequential_override",
                    earlier=earlier,
                    later=later,
                    record_key=record_key,
                    column=column,
                    key_columns=key_columns,
                    key_values=key_values,
                    reason="adjacent_proven_literal_override",
                    comparison="different_literal",
                )
            return
        reason = "adjacent_write_not_provably_static_literal"
        if later.get("scope") == "broad" or earlier.get("scope") == "broad":
            reason = "broad_scope_cannot_prove_record_override"
        elif later.get("evidence") == "static_conditional":
            reason = "conditional_write_cannot_prove_override"
        elif later.get("evidence") == "static_symbolic" or earlier.get("evidence") == "static_symbolic":
            reason = "symbolic_expression_cannot_prove_override"
        elif later.get("evidence") == "unresolved" or earlier.get("evidence") == "unresolved":
            reason = "unresolved_write_cannot_prove_override"
        make_override(
            "possible_override",
            earlier=earlier,
            later=later,
            record_key=record_key,
            column=column,
            key_columns=key_columns,
            key_values=key_values,
            reason=reason,
            comparison="not_provably_comparable",
        )

    # Adjacent proven-record writes per record/column.
    for group_key in sorted(proven_groups):
        database, table, key_sig, column = group_key
        chain = sorted(proven_groups[group_key], key=lambda e: (e["sequence"], e["id"]))
        if not chain:
            continue
        record_key = (database, table, key_sig)
        meta = proven_records.get(record_key, {"key_columns": [], "key_values": []})
        key_columns = list(meta.get("key_columns") or [])
        key_values = list(meta.get("key_values") or [])
        deletes = sorted(record_deletes.get(record_key, []), key=lambda e: e["sequence"])
        delete_seqs = [d["sequence"] for d in deletes]

        def deletes_between(seq_low: int, seq_high: int) -> list[dict[str, Any]]:
            if not deletes:
                return []
            start = bisect_right(delete_seqs, seq_low)
            end = bisect_left(delete_seqs, seq_high)
            if start >= end:
                return []
            return deletes[start:end]

        # If a delete happened after a previous record lifecycle and before the
        # very first observed column write, still emit a delete/reinsert edge.
        first_entry = chain[0]
        earlier_deletes = [d for d in deletes if d["sequence"] < first_entry["sequence"]]
        if earlier_deletes and first_entry.get("event") in ("insert", "replace", "update"):
            delete_entry = earlier_deletes[-1]
            make_override(
                "delete_reinsert",
                earlier=delete_entry,
                later=first_entry,
                record_key=record_key,
                column=column,
                key_columns=key_columns,
                key_values=key_values,
                reason="reinsert_after_delete",
                delete_entry=delete_entry,
                comparison="delete_reinsert",
            )
        for index in range(1, len(chain)):
            earlier = chain[index - 1]
            later = chain[index]
            between = deletes_between(earlier["sequence"], later["sequence"])
            classify_and_emit_pair(
                earlier,
                later,
                record_key=record_key,
                column=column,
                key_columns=key_columns,
                key_values=key_values,
                delete_between=between,
            )

    # Broad-scope possible overrides for each proven record/column chain.
    # Broad entries remain queryable on their own; these edges only connect
    # them to an affected proven record when one exists. In compact persistent
    # mode the cross-product broad->every-record expansion is skipped; broad
    # overlap uncertainty is reported by conflict findings instead.
    seen_broad_edge_signatures: set[tuple[str, str, str, str, str]] = set()
    for group_key in ([] if compact else sorted(proven_groups)):
        database, table, key_sig, column = group_key
        chain = sorted(proven_groups[group_key], key=lambda e: (e["sequence"], e["id"]))
        if not chain:
            continue
        record_key = (database, table, key_sig)
        meta = proven_records.get(record_key, {"key_columns": [], "key_values": []})
        key_columns = list(meta.get("key_columns") or [])
        key_values = list(meta.get("key_values") or [])
        first_seq = chain[0]["sequence"]
        broad_matches = broad_entries_after(database, table, column, first_seq - 1)
        if not broad_matches:
            continue
        timeline: list[dict[str, Any]] = list(chain) + broad_matches
        timeline.sort(key=lambda e: (e["sequence"], e["id"]))
        for idx in range(1, len(timeline)):
            earlier = timeline[idx - 1]
            later = timeline[idx]
            if earlier.get("scope") == "proven_record" and later.get("scope") == "proven_record":
                continue
            if earlier.get("scope") == "broad" and later.get("scope") == "broad":
                continue
            if earlier.get("operation_id") == later.get("operation_id"):
                continue
            edge_sig = (
                database,
                table,
                key_sig,
                str(earlier.get("id") or ""),
                str(later.get("id") or ""),
            )
            if edge_sig in seen_broad_edge_signatures:
                continue
            seen_broad_edge_signatures.add(edge_sig)
            make_override(
                "possible_override",
                earlier=earlier,
                later=later,
                record_key=record_key,
                column=column,
                key_columns=key_columns,
                key_values=key_values,
                reason="broad_scope_write_cannot_prove_record_override",
                comparison="broad_scope",
            )

    # Final assignments per proven record/column.
    final_assignments: list[dict[str, Any]] = []
    for group_key in sorted(proven_groups):
        database, table, key_sig, column = group_key
        chain = sorted(proven_groups[group_key], key=lambda e: (e["sequence"], e["id"]))
        if not chain:
            continue
        if (
            compact
            and len(chain) == 1
            and chain[0].get("event") in ("insert", "replace")
            and chain[0].get("action") == "insert"
        ):
            # Row-creation-only final summaries are omitted in compact mode;
            # lineage entries carry exact inserted values, and any later
            # update/delete restores a final summary.
            continue
        record_key = (database, table, key_sig)
        meta = proven_records.get(record_key, {"key_columns": [], "key_values": []})
        latest = chain[-1]
        deletes = sorted(record_deletes.get(record_key, []), key=lambda e: e["sequence"])
        last_delete = deletes[-1] if deletes else None
        reinsert_after_delete = False
        if last_delete is not None:
            last_delete_seq = last_delete["sequence"]
            reinsert_after_delete = any(
                entry.get("sequence", 0) > last_delete_seq
                and entry.get("event") in ("insert", "replace")
                for entry in chain
            )
        row_deleted = bool(last_delete is not None and not reinsert_after_delete)
        latest_delete = last_delete if row_deleted else None
        later_broad_ops: list[str] = []
        if compact:
            later_broad_exists = has_broad_after(
                database, table, column, latest["sequence"]
            )
            later_broad = (
                broad_entries_after(
                    database, table, column, latest["sequence"], limit=16
                )
                if later_broad_exists
                else []
            )
        else:
            later_broad = broad_entries_after(database, table, column, latest["sequence"])
            later_broad_exists = bool(later_broad)
        for broad_entry in later_broad:
            op_id = _text(broad_entry.get("operation_id"))
            if op_id and op_id not in later_broad_ops:
                later_broad_ops.append(op_id)
                if compact and len(later_broad_ops) >= 8:
                    break
        latest_value = _copy_value(latest.get("value"))
        latest_token = canonical_value_token(latest_value)
        latest_kind = latest_value.get("kind")
        latest_flags = set(latest.get("flags") or [])
        latest_evidence = latest.get("evidence")

        known_static_entry: dict[str, Any] | None = None
        for candidate in reversed(chain):
            if candidate.get("evidence") == "static_exact" and canonical_value_token(candidate.get("value")) is not None:
                known_static_entry = candidate
                break

        status = "unknown"
        effective_known = False
        effective_value: Any = None
        effective_value_type: Any = None
        evidence = "static_conditional"
        reason: str | None = None

        if latest_evidence == "unresolved" or "unresolved" in latest_flags:
            evidence = "unresolved"
            reason = "latest_write_unresolved"
        elif latest_kind == "default":
            evidence = "static_conditional"
            reason = "latest_assignment_uses_column_default"
        elif latest_evidence == "static_symbolic" or "symbolic_value" in latest_flags:
            evidence = "static_symbolic"
            reason = "latest_write_symbolic_expression"
        elif latest_evidence == "static_conditional" or "conditional_write" in latest_flags:
            evidence = "static_conditional"
            reason = "latest_write_conditional"
        elif latest_token is None:
            evidence = "static_conditional"
            reason = "latest_value_not_static_literal"
        elif row_deleted:
            evidence = "static_conditional"
            reason = "record_deleted"
        elif later_broad_exists:
            evidence = "static_conditional"
            reason = "possible_later_broad_write"
        else:
            evidence = "static_conditional"
            status = "proven_static"
            effective_known = True
            effective_value = None if latest_kind == "null" else latest_value.get("value")
            effective_value_type = "null" if latest_kind == "null" else latest_value.get("value_type")

        prior_writes: list[dict[str, Any]] = []
        for earlier in chain[:-1]:
            prior_writes.append(
                {
                    "entry_id": earlier.get("id"),
                    "operation_id": earlier.get("operation_id"),
                    "migration_id": earlier.get("migration_id"),
                    "sequence": earlier.get("sequence"),
                    "value": _copy_value(earlier.get("value")),
                    "action": earlier.get("action"),
                    "evidence": earlier.get("evidence"),
                }
            )
        known_static_info = None
        if known_static_entry is not None:
            value_copy = _copy_value(known_static_entry.get("value"))
            known_static_info = {
                "entry_id": known_static_entry.get("id"),
                "operation_id": known_static_entry.get("operation_id"),
                "migration_id": known_static_entry.get("migration_id"),
                "sequence": known_static_entry.get("sequence"),
                "value": value_copy,
                "effective_value": None if value_copy.get("kind") == "null" else value_copy.get("value"),
            }
        final_item: dict[str, Any] = {
            "id": model.stable_id("final", database, table, key_sig, column),
            "database": database,
            "table": table,
            "key_columns": list(meta.get("key_columns") or []),
            "key_values": [_copy_value(v) for v in (meta.get("key_values") or [])],
            "key_signature": key_sig,
            "column": column,
            "latest_entry_id": latest.get("id"),
            "latest_operation_id": latest.get("operation_id"),
            "latest_migration_id": latest.get("migration_id"),
            "latest_sequence": latest.get("sequence"),
            "action": latest.get("action"),
            "value": latest_value,
            "evidence": evidence,
            "status": status,
            "effective_value": effective_value,
            "effective_value_type": effective_value_type,
            "effective_value_kind": latest_kind if effective_known else None,
            "effective_value_known": effective_known,
            "reason": reason,
            "latest_known_static": known_static_info,
            "initial_state": "unknown",
            "initial_value_known": False,
            "initial_value": None,
            "baseline_rows_indexed": False,
            "prior_writes": prior_writes,
            "prior_write_count": len(prior_writes),
            "entry_ids": [entry.get("id") for entry in chain],
            "row_deleted": row_deleted,
            "delete_entry_id": latest_delete.get("id") if latest_delete else None,
            "possible_later_broad_write": bool(later_broad_exists),
            "possible_later_broad_operations": later_broad_ops,
            "write_count": len(chain),
        }
        if compact:
            final_item.pop("prior_writes", None)
            final_item.pop("entry_ids", None)
            if isinstance(final_item.get("possible_later_broad_operations"), list):
                final_item["possible_later_broad_operations"] = final_item[
                    "possible_later_broad_operations"
                ][:8]
        final_assignments.append(final_item)

    override_list.sort(
        key=lambda edge: (
            edge.get("later_sequence") or 0,
            edge.get("earlier_sequence") or 0,
            edge.get("database") or "",
            edge.get("table") or "",
            edge.get("key_signature") or "",
            edge.get("column") or "",
            edge.get("kind") or "",
            edge.get("id") or "",
        )
    )
    for index, edge in enumerate(override_list, 1):
        edge["sequence"] = index

    final_assignments.sort(
        key=lambda item: (
            item.get("database") or "",
            item.get("table") or "",
            item.get("key_signature") or "",
            item.get("column") or "",
            item.get("id") or "",
        )
    )

    # Stats.
    event_counts: dict[str, int] = {}
    action_counts: dict[str, int] = {}
    evidence_counts: dict[str, int] = {}
    proven_entries = 0
    broad_entries = 0
    coverage_gap_entries = 0
    for entry in entries:
        event = str(entry.get("event"))
        action = str(entry.get("action"))
        evidence_name = str(entry.get("evidence"))
        event_counts[event] = event_counts.get(event, 0) + 1
        action_counts[action] = action_counts.get(action, 0) + 1
        evidence_counts[evidence_name] = evidence_counts.get(evidence_name, 0) + 1
        if entry.get("scope") == "proven_record":
            proven_entries += 1
        else:
            broad_entries += 1
        if "coverage_gap" in (entry.get("flags") or []):
            coverage_gap_entries += 1
    override_kind_counts: dict[str, int] = {}
    for edge in override_list:
        kind_name = str(edge.get("kind"))
        override_kind_counts[kind_name] = override_kind_counts.get(kind_name, 0) + 1
    final_known = sum(1 for item in final_assignments if item.get("status") == "proven_static")
    final_unknown = sum(1 for item in final_assignments if item.get("status") != "proven_static")

    stats: dict[str, Any] = {
        "operations_total": total_ops,
        "operations_effective": len(ordered_ops),
        "operations_ignored_non_effective": ignored_ops,
        "operations_skipped_non_dml": skipped_effective_ops,
        "unresolved_operations": unresolved_operation_count,
        "truncated_inserts": truncated_insert_count,
        "entries": len(entries),
        "entries_proven_record": proven_entries,
        "entries_broad": broad_entries,
        "coverage_gap_entries": coverage_gap_entries,
        "entries_by_event": event_counts,
        "entries_by_action": action_counts,
        "entries_by_evidence": evidence_counts,
        "proven_records": len(proven_records),
        "proven_record_columns": len(proven_groups),
        "overrides": len(override_list),
        "overrides_by_kind": override_kind_counts,
        "overrides_with_intervening_read": sum(1 for e in override_list if e.get("intervening_read")),
        "final_assignments": len(final_assignments),
        "final_assignments_known_static": final_known,
        "final_assignments_unknown": final_unknown,
        "diagnostics": len(diagnostics),
    }

    return {
        "entries": entries,
        "overrides": override_list,
        "final_assignments": final_assignments,
        "stats": stats,
        "diagnostics": diagnostics,
    }
