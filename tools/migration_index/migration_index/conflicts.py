"""Override/conflict analysis and documented finding suppressions.

This module classifies override and lifecycle findings separately from parse
errors and integrity failures.  A sequential override is an ordinary record of
later SQL writing a value; it is never treated as a failure by itself.  The
analysis is deliberately conservative: uncertain broad selector overlap is
reported as uncertainty, and a contradictory write is reported only when the
supplied lineage carries explicit evidence of a violated invariant or declared
expectation.

All functions are deterministic and standard-library only.  Inputs supplied by
the parser/lineage/dependency stages are treated as read-only; no SQL is read
or executed here.
"""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
from typing import Any, Iterable

from . import model
from .config import Config
from .util import canonical_json


_DYNAMIC_KINDS = frozenset({"prepare", "execute", "deallocate"})
_WRITE_KINDS = frozenset(
    {
        "update",
        "insert",
        "insert_select",
        "replace",
        "delete",
        "truncate",
        "execute",
    }
)
_BROAD_SELECTOR_TYPES = frozenset(
    {
        "predicate",
        "range",
        "join_derived",
        "subquery_derived",
        "all_rows",
        "unknown",
    }
)
_EXACT_SELECTOR_TYPES = frozenset({"exact_single_key", "exact_composite_key"})
_ALLOWED_MATCH_KEYS = frozenset(
    {
        "id",
        "finding_id",
        "category",
        "severity",
        "confidence",
        "database",
        "table",
        "column",
        "columns",
        "involved_operation",
        "involved_operations",
        "operation",
        "operations",
        "involved_migration",
        "involved_migrations",
        "migration",
        "migrations",
        "title",
        "suppressed",
        "metadata",
    }
)

_OVERRIDE_CATEGORIES = frozenset(
    {
        "sequential_override",
        "same_value_rewrite",
        "repeated_assignment",
        "potential_overlap",
        "contradictory_write",
        "delete_update_conflict",
        "delete_reinsert",
        "duplicate_insert",
        "schema_order_hazard",
        "unresolved_operation",
        "dynamic_sql_unresolved",
        "trigger_possible",
        "coverage_gap",
        "broad_selector_uncertain",
    }
)

_SEVERITY_RANK = {"info": 0, "low": 1, "medium": 2, "high": 3}

_CONTRADICTION_KEYS = (
    "violated_invariant",
    "invariant_violation",
    "invariant",
    "declared_expectation",
    "expectation_violation",
    "expected_expectation",
    "expectation",
    "expected_value",
    "expected",
    "violation",
    "constraint",
    "rule",
    "assertion",
    "contract",
)
_CONTRADICTION_TRUE_KEYS = (
    "expectation_violated",
    "invariant_violated",
    "violates_expectation",
    "violates_invariant",
    "contradiction_proven",
    "has_invariant_evidence",
)


# ---------------------------------------------------------------------------
# Small deterministic helpers
# ---------------------------------------------------------------------------


def _diagnostic(code: str, message: str, *, severity: str = "warning", **extra: Any) -> dict[str, Any]:
    out: dict[str, Any] = {"code": code, "severity": severity, "message": message}
    for key in sorted(extra):
        value = extra[key]
        if value is not None:
            out[key] = value
    return out


def _parse_date(value: str | None) -> date:
    if not value:
        return date.today()
    return date.fromisoformat(str(value))


def _short(value: Any, limit: int = 160) -> str:
    try:
        text = canonical_json(value) if not isinstance(value, str) else value
    except (TypeError, ValueError):
        text = repr(value)
    if len(text) > limit:
        return text[: limit - 3] + "..."
    return text


def _part_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float, bool)):
        return str(value)
    return _short(value, 400)


def _as_columns(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value else []
    if isinstance(value, (list, tuple, set, frozenset)):
        out: list[str] = []
        for item in value:
            if isinstance(item, str) and item:
                out.append(item)
            elif item is not None:
                out.append(str(item))
        return sorted(set(out))
    return [str(value)] if value != "" else []


def _lookup_first(obj: dict[str, Any], keys: Iterable[str]) -> Any:
    for key in keys:
        if key in obj and obj[key] is not None:
            return obj[key]
    return None


def _contains_key(obj: dict[str, Any], keys: Iterable[str]) -> bool:
    return any(key in obj for key in keys)


def _is_scalar_match_value(value: Any) -> bool:
    if value is None or isinstance(value, (str, int, float, bool)):
        return True
    if isinstance(value, list):
        return all(_is_scalar_match_value(item) for item in value)
    return False


def _confidence_value(value: Any, default: str = "static_conditional") -> str:
    if isinstance(value, str) and value in model.EVIDENCE_LEVELS:
        return value
    return default


def _op_is_effective(op: dict[str, Any]) -> bool:
    effective = op.get("effective")
    if isinstance(effective, bool):
        return effective
    role = op.get("role")
    return role not in ("wrapper", "guard", "preamble")


def _selector_type(op: dict[str, Any]) -> str:
    selector = op.get("selector")
    if isinstance(selector, dict):
        value = selector.get("type")
        if isinstance(value, str):
            return value
    return ""


def _op_condition_present(op: dict[str, Any]) -> bool:
    condition = op.get("condition")
    return isinstance(condition, dict) and bool(condition)


def _flags_lower(op: dict[str, Any]) -> list[str]:
    flags = op.get("flags")
    if isinstance(flags, list):
        return [str(item).lower() for item in flags if item is not None]
    return []


def _op_diagnostic_codes(op: dict[str, Any]) -> list[str]:
    diagnostics = op.get("diagnostics")
    codes: list[str] = []
    if isinstance(diagnostics, list):
        for item in diagnostics:
            if isinstance(item, dict):
                code = item.get("code")
                if isinstance(code, str) and code:
                    codes.append(code)
            elif isinstance(item, str) and item:
                codes.append(item)
    return codes


def _op_columns(op: dict[str, Any]) -> list[str]:
    cols: set[str] = set()
    writes = op.get("writes")
    if isinstance(writes, list):
        for write in writes:
            if isinstance(write, dict):
                for col in _as_columns(write.get("columns")):
                    cols.add(col)
    assignments = op.get("assignments")
    if isinstance(assignments, list):
        for assignment in assignments:
            if isinstance(assignment, dict):
                col = assignment.get("column")
                if isinstance(col, str) and col:
                    cols.add(col)
    if not cols:
        reads = op.get("reads")
        if isinstance(reads, list):
            for read in reads:
                if isinstance(read, dict):
                    for col in _as_columns(read.get("columns")):
                        cols.add(col)
    return sorted(cols)


def _source_location_from_op(op: dict[str, Any]) -> dict[str, Any]:
    src = op.get("source") if isinstance(op.get("source"), dict) else {}
    loc: dict[str, Any] = {}
    if isinstance(op.get("id"), str):
        loc["operation_id"] = op["id"]
    if isinstance(op.get("migration_id"), str):
        loc["migration_id"] = op["migration_id"]
    path = op.get("path")
    if isinstance(path, str) and path:
        loc["path"] = path
    for key in (
        "start_line",
        "end_line",
        "start_offset",
        "end_offset",
        "statement_sha256",
    ):
        if key in src and src[key] is not None:
            loc[key] = src[key]
    return loc


def _source_location_sort_key(loc: dict[str, Any]) -> tuple[Any, ...]:
    return (
        str(loc.get("path", "")),
        int(loc.get("start_line", 0) or 0),
        int(loc.get("start_offset", 0) or 0),
        str(loc.get("operation_id", "")),
        canonical_json(loc),
    )


def _normalize_source_locations(locations: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    unique: dict[str, dict[str, Any]] = {}
    for loc in locations:
        if not isinstance(loc, dict):
            continue
        cleaned = {key: value for key, value in loc.items() if value is not None}
        if not cleaned:
            continue
        unique.setdefault(canonical_json(cleaned), cleaned)
    return sorted(unique.values(), key=_source_location_sort_key)


def _normalize_op_ids(values: Iterable[Any]) -> list[str]:
    out: set[str] = set()
    for value in values:
        if isinstance(value, str) and value:
            out.add(value)
        elif isinstance(value, dict):
            op_id = _lookup_first(value, ("operation_id", "op_id", "operation", "id"))
            if isinstance(op_id, str) and op_id:
                out.add(op_id)
    return sorted(out)


def _normalize_migration_ids(values: Iterable[Any]) -> list[str]:
    out: set[str] = set()
    for value in values:
        if isinstance(value, str) and value:
            out.add(value)
    return sorted(out)


# ---------------------------------------------------------------------------
# Finding construction / merging
# ---------------------------------------------------------------------------


class _FindingBuilder:
    def __init__(self, ops_by_id: dict[str, dict[str, Any]]) -> None:
        self.ops_by_id = ops_by_id
        self.findings: dict[str, dict[str, Any]] = {}

    def add(
        self,
        category: str,
        parts: Iterable[Any],
        *,
        severity: str,
        confidence: str,
        title: str,
        explanation: str,
        suggested_review: str,
        database: str | None = None,
        table: str | None = None,
        columns: Any = None,
        involved_operations: Iterable[Any] = (),
        involved_migrations: Iterable[Any] = (),
        metadata: dict[str, Any] | None = None,
        extra_source_locations: Iterable[dict[str, Any]] = (),
    ) -> dict[str, Any] | None:
        op_ids = _normalize_op_ids(involved_operations)
        migration_ids = set(_normalize_migration_ids(involved_migrations))
        locations: list[dict[str, Any]] = []
        for op_id in op_ids:
            op = self.ops_by_id.get(op_id)
            if isinstance(op, dict):
                locations.append(_source_location_from_op(op))
                mid = op.get("migration_id")
                if isinstance(mid, str) and mid:
                    migration_ids.add(mid)
        locations.extend(loc for loc in extra_source_locations if isinstance(loc, dict))
        locations = _normalize_source_locations(locations)

        if severity not in _SEVERITY_RANK:
            severity = "info"
        confidence = _confidence_value(confidence, default="static_conditional")
        fid = model.finding_id(category, *[_part_text(part) for part in parts])
        finding: dict[str, Any] = {
            "id": fid,
            "category": category,
            "severity": severity,
            "confidence": confidence,
            "title": title,
            "explanation": explanation,
            "involved_operations": op_ids,
            "involved_migrations": sorted(migration_ids),
            "source_locations": locations,
            "suggested_review": suggested_review,
            "suppressed": False,
            "suppression": None,
            "database": database if isinstance(database, str) and database else None,
            "table": table if isinstance(table, str) and table else None,
            "columns": _as_columns(columns),
            "metadata": metadata if isinstance(metadata, dict) else {},
        }
        existing = self.findings.get(fid)
        if existing is not None:
            _merge_finding(existing, finding)
        else:
            self.findings[fid] = finding
        return self.findings[fid]


def _merge_finding(existing: dict[str, Any], new: dict[str, Any]) -> None:
    existing["involved_operations"] = sorted(
        set(existing["involved_operations"]) | set(new["involved_operations"])
    )
    existing["involved_migrations"] = sorted(
        set(existing["involved_migrations"]) | set(new["involved_migrations"])
    )
    merged_locations: list[dict[str, Any]] = []
    seen_locations: set[str] = set()
    for loc in list(existing["source_locations"]) + list(new["source_locations"]):
        key = canonical_json(loc)
        if key not in seen_locations:
            seen_locations.add(key)
            merged_locations.append(loc)
    existing["source_locations"] = sorted(merged_locations, key=_source_location_sort_key)
    existing["columns"] = sorted(set(existing["columns"]) | set(new["columns"]))
    if _SEVERITY_RANK.get(new["severity"], 0) > _SEVERITY_RANK.get(existing["severity"], 0):
        existing["severity"] = new["severity"]
    if existing.get("database") is None and new.get("database") is not None:
        existing["database"] = new["database"]
    if existing.get("table") is None and new.get("table") is not None:
        existing["table"] = new["table"]
    existing_meta = existing["metadata"]
    for key, value in new["metadata"].items():
        if key not in existing_meta or existing_meta[key] in (None, "", [], {}):
            existing_meta[key] = value


# ---------------------------------------------------------------------------
# Suppressions
# ---------------------------------------------------------------------------


def _validate_expiry(value: Any) -> tuple[str | None, str | None]:
    if value is None:
        return None, None
    if not isinstance(value, str):
        return None, "expires must be a YYYY-MM-DD string or null"
    text = value.strip()
    if len(text) != 10 or text[4] != "-" or text[7] != "-":
        return None, "expires must use YYYY-MM-DD format"
    try:
        date.fromisoformat(text)
    except ValueError:
        return None, "expires is not a valid calendar date"
    return text, None


def _validate_match(match: Any) -> tuple[str | None, dict[str, Any] | None]:
    if not isinstance(match, dict) or not match:
        return "match must be a non-empty object", None
    cleaned: dict[str, Any] = {}
    for key, value in match.items():
        if not isinstance(key, str) or not key.strip():
            return "match keys must be non-empty strings", None
        if key.startswith("metadata."):
            if not key[len("metadata.") :].strip():
                return f"invalid metadata match key: {key!r}", None
        elif key not in _ALLOWED_MATCH_KEYS:
            return f"unsupported match key: {key!r}", None
        if isinstance(value, dict):
            if key != "metadata":
                return f"match value for {key!r} must be a scalar or list", None
            if not value:
                return "metadata match object must not be empty", None
            # Metadata subset matching is recursive and scalar/list valued.
            cleaned[key] = value
        elif not _is_scalar_match_value(value):
            return f"match value for {key!r} must be a scalar or list of scalars", None
        elif isinstance(value, list) and not value:
            return f"match value for {key!r} must not be an empty list", None
        else:
            cleaned[key] = value
    return None, cleaned


def _validate_suppression_entry(entry: Any) -> tuple[str | None, dict[str, Any] | None]:
    if not isinstance(entry, dict):
        return "suppression entry must be an object", None
    rationale = entry.get("rationale")
    if not isinstance(rationale, str) or not rationale.strip():
        return "rationale is required and must be a non-empty string", None
    owner = entry.get("owner")
    if not isinstance(owner, str) or not owner.strip():
        return "owner is required and must be a non-empty string", None

    expires_raw: Any = entry.get("expires") if "expires" in entry else None
    expires, expiry_error = _validate_expiry(expires_raw)
    if expiry_error:
        return expiry_error, None

    has_finding_id = "finding_id" in entry and entry.get("finding_id") is not None
    has_match = "match" in entry and entry.get("match") is not None

    finding_id: str | None = None
    if has_finding_id:
        raw_id = entry.get("finding_id")
        if not isinstance(raw_id, str) or not raw_id.strip():
            return "finding_id must be a non-empty string", None
        finding_id = raw_id.strip()

    match: dict[str, Any] | None = None
    if has_match:
        match_error, match = _validate_match(entry.get("match"))
        if match_error:
            return match_error, None

    if finding_id is None and match is None:
        return "suppression requires finding_id or match", None

    return None, {
        "rationale": rationale,
        "owner": owner,
        "expires": expires,
        "finding_id": finding_id,
        "match": match,
    }


def load_suppressions(cfg: Config, *, today: str | None = None) -> dict[str, Any]:
    """Load and validate documented suppressions without raising.

    Returns ``{"suppressions": [...], "diagnostics": [...]}``.  Malformed
    entries and an invalid file are ignored with diagnostics.  Expired
    entries remain in the list with ``active: False`` and produce an
    informational diagnostic.  Suppressions are never treated as an error.
    """
    diagnostics: list[dict[str, Any]] = []
    suppressions: list[dict[str, Any]] = []
    try:
        today_date = _parse_date(today)
    except ValueError:
        diagnostics.append(
            _diagnostic(
                "invalid_today",
                "today must be a YYYY-MM-DD date; using current UTC date for expiry checks",
                severity="info",
            )
        )
        today_date = date.today()

    path_value = getattr(cfg, "suppressions_path", None)
    if path_value is None:
        path_value = Path(cfg.repo_root) / getattr(
            cfg, "suppressions_rel", "tools/migration_index/suppressions.json"
        )
    path = Path(path_value)
    rel_label = str(getattr(cfg, "suppressions_rel", "suppressions.json"))

    try:
        if not path.exists():
            return {"suppressions": [], "diagnostics": diagnostics}
        raw_text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        diagnostics.append(
            _diagnostic(
                "invalid_suppressions_file",
                f"cannot read suppressions file {rel_label}: {type(exc).__name__}",
            )
        )
        return {"suppressions": [], "diagnostics": diagnostics}

    try:
        data = json.loads(raw_text)
    except (json.JSONDecodeError, ValueError) as exc:
        diagnostics.append(
            _diagnostic(
                "invalid_suppressions_file",
                f"suppressions file {rel_label} is not valid JSON: {exc.msg if hasattr(exc, 'msg') else 'parse error'}",
            )
        )
        return {"suppressions": [], "diagnostics": diagnostics}

    if not isinstance(data, dict):
        diagnostics.append(
            _diagnostic(
                "invalid_suppressions_file",
                f"suppressions file {rel_label} must contain a JSON object",
            )
        )
        return {"suppressions": [], "diagnostics": diagnostics}

    schema_version = data.get("schema_version")
    if (
        not isinstance(schema_version, int)
        or isinstance(schema_version, bool)
        or schema_version != 1
    ):
        diagnostics.append(
            _diagnostic(
                "invalid_suppressions_schema",
                "suppressions schema_version must be the integer 1; file ignored",
            )
        )
        return {"suppressions": [], "diagnostics": diagnostics}

    extra_top = sorted(set(data.keys()) - {"schema_version", "suppressions"})
    if extra_top:
        diagnostics.append(
            _diagnostic(
                "invalid_suppressions_schema",
                "suppressions file has unexpected top-level keys: " + ", ".join(extra_top),
            )
        )
        return {"suppressions": [], "diagnostics": diagnostics}

    entries = data.get("suppressions")
    if not isinstance(entries, list):
        diagnostics.append(
            _diagnostic(
                "invalid_suppressions_schema",
                "suppressions must be an array; file ignored",
            )
        )
        return {"suppressions": [], "diagnostics": diagnostics}

    for index, raw_entry in enumerate(entries):
        error, normalized = _validate_suppression_entry(raw_entry)
        if error or normalized is None:
            diagnostics.append(
                _diagnostic(
                    "malformed_suppression",
                    f"suppression at index {index} ignored: {error}",
                    severity="warning",
                    suppression_index=index,
                )
            )
            continue
        expires = normalized["expires"]
        expired = False
        if expires is not None:
            expired = today_date > date.fromisoformat(expires)
        normalized["suppression_index"] = index
        normalized["active"] = not expired
        normalized["expired"] = expired
        suppressions.append(normalized)
        if expired:
            diagnostics.append(
                _diagnostic(
                    "expired_suppression",
                    f"suppression at index {index} expired on {expires} and does not suppress findings",
                    severity="info",
                    suppression_index=index,
                    expires=expires,
                )
            )

    return {"suppressions": suppressions, "diagnostics": diagnostics}


def _match_expected_against_scalar(actual: Any, expected: Any) -> bool:
    if isinstance(expected, list):
        return any(actual == item for item in expected)
    return actual == expected


def _match_expected_in_collection(actual_items: list[str], expected: Any) -> bool:
    if isinstance(expected, list):
        return all(str(item) in actual_items for item in expected)
    return str(expected) in actual_items


def _match_clause(key: str, expected: Any, finding: dict[str, Any]) -> bool:
    if key in ("id", "finding_id"):
        return _match_expected_against_scalar(finding.get("id"), expected)
    if key in ("category", "severity", "confidence", "database", "table", "title", "suppressed"):
        return _match_expected_against_scalar(finding.get(key), expected)
    if key in ("column", "columns"):
        return _match_expected_in_collection(list(finding.get("columns") or []), expected)
    if key in (
        "involved_operation",
        "involved_operations",
        "operation",
        "operations",
    ):
        return _match_expected_in_collection(
            list(finding.get("involved_operations") or []), expected
        )
    if key in (
        "involved_migration",
        "involved_migrations",
        "migration",
        "migrations",
    ):
        return _match_expected_in_collection(
            list(finding.get("involved_migrations") or []), expected
        )
    if key == "metadata":
        return _match_metadata_subset(finding.get("metadata") or {}, expected)
    if key.startswith("metadata."):
        cursor: Any = finding.get("metadata") or {}
        for part in key[len("metadata.") :].split("."):
            if not isinstance(cursor, dict) or part not in cursor:
                return False
            cursor = cursor[part]
        return _match_expected_against_scalar(cursor, expected)
    return False


def _match_metadata_subset(actual: Any, expected: Any) -> bool:
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return False
        for key, value in expected.items():
            if key not in actual:
                return False
            if not _match_metadata_subset(actual[key], value):
                return False
        return True
    if isinstance(actual, list):
        if isinstance(expected, list):
            return all(item in actual for item in expected)
        return expected in actual
    if isinstance(expected, list):
        return actual in expected
    return actual == expected


def _suppression_matches(suppression: dict[str, Any], finding: dict[str, Any]) -> bool:
    finding_ref = suppression.get("finding_id")
    if finding_ref is not None and finding_ref != finding.get("id"):
        return False
    match = suppression.get("match")
    if match is not None:
        if not isinstance(match, dict):
            return False
        for key, expected in match.items():
            if not _match_clause(key, expected, finding):
                return False
    return True


def _suppression_view(suppression: dict[str, Any]) -> dict[str, Any]:
    return {
        "rationale": suppression.get("rationale"),
        "owner": suppression.get("owner"),
        "expires": suppression.get("expires"),
        "suppression_index": suppression.get("suppression_index"),
        "active": bool(suppression.get("active", False)),
        "expired": bool(suppression.get("expired", False)),
    }


# ---------------------------------------------------------------------------
# Operation / override / lineage / dependency extraction
# ---------------------------------------------------------------------------


def _record_key_repr(obj: dict[str, Any]) -> str:
    key_signature = obj.get("key_signature")
    if isinstance(key_signature, str) and key_signature:
        return key_signature
    if key_signature is not None:
        return _short(key_signature, 400)
    if "key_values" in obj and obj.get("key_values") is not None:
        return _short(obj.get("key_values"), 400)
    selector = obj.get("selector")
    if isinstance(selector, dict):
        if selector.get("key_signature"):
            return _short(selector.get("key_signature"), 400)
        if selector.get("key_values") is not None:
            return _short(selector.get("key_values"), 400)
    return ""


def _extract_override_op_ids(entry: dict[str, Any]) -> list[str]:
    found: list[str] = []

    def add_value(value: Any) -> None:
        if isinstance(value, str) and value:
            found.append(value)
        elif isinstance(value, dict):
            direct = _lookup_first(value, ("operation_id", "op_id", "operation"))
            if isinstance(direct, str) and direct:
                found.append(direct)
                return
            nested = value.get("operation")
            if isinstance(nested, dict):
                add_value(nested)
                return
            nested_id = value.get("id")
            if isinstance(nested_id, str) and nested_id.startswith("op_"):
                found.append(nested_id)
        elif isinstance(value, list):
            for item in value:
                add_value(item)

    pair_keys = (
        "from_operation",
        "to_operation",
        "from_operation_id",
        "to_operation_id",
        "from_op",
        "to_op",
        "previous_operation",
        "previous_operation_id",
        "previous_op",
        "prior_operation",
        "prior_operation_id",
        "prior_op",
        "current_operation",
        "current_operation_id",
        "current_op",
        "next_operation",
        "next_operation_id",
        "next_op",
        "later_operation",
        "later_operation_id",
        "later_op",
        "earlier_operation",
        "earlier_operation_id",
        "earlier_op",
        "first_operation",
        "first_operation_id",
        "first_op",
        "second_operation",
        "second_operation_id",
        "second_op",
        "old_operation",
        "old_operation_id",
        "new_operation",
        "new_operation_id",
        "source_operation",
        "source_operation_id",
        "target_operation",
        "target_operation_id",
    )
    for key in pair_keys:
        if key in entry:
            add_value(entry.get(key))
    for key in ("operation_ids", "operations", "involved_operations", "ops"):
        if key in entry:
            add_value(entry.get(key))
    if "operation_id" in entry:
        add_value(entry.get("operation_id"))
    for key in (
        "earlier",
        "later",
        "previous",
        "prior",
        "current",
        "next",
        "first",
        "second",
        "from",
        "to",
        "old",
        "new",
        "source",
        "target",
    ):
        value = entry.get(key)
        if isinstance(value, dict):
            add_value(value)
    unique: list[str] = []
    seen: set[str] = set()
    for op_id in found:
        if op_id not in seen:
            seen.add(op_id)
            unique.append(op_id)
    return unique


def _extract_override_direction(entry: dict[str, Any], op_ids: list[str]) -> tuple[str | None, str | None]:
    def pick(keys: Iterable[str]) -> str | None:
        for key in keys:
            value = entry.get(key)
            if isinstance(value, str) and value:
                return value
            if isinstance(value, dict):
                for nested_key in ("operation_id", "op_id", "id"):
                    nested = value.get(nested_key)
                    if isinstance(nested, str) and nested:
                        return nested
                nested = value.get("operation")
                if isinstance(nested, str) and nested:
                    return nested
        return None

    earlier = pick(
        (
            "earlier_operation",
            "earlier_operation_id",
            "earlier_op",
            "previous_operation",
            "previous_operation_id",
            "previous_op",
            "prior_operation",
            "prior_operation_id",
            "prior_op",
            "from_operation",
            "from_operation_id",
            "from_op",
            "first_operation",
            "first_operation_id",
            "first_op",
            "old_operation",
            "old_operation_id",
            "source_operation",
            "source_operation_id",
        )
    )
    later = pick(
        (
            "later_operation",
            "later_operation_id",
            "later_op",
            "current_operation",
            "current_operation_id",
            "current_op",
            "next_operation",
            "next_operation_id",
            "next_op",
            "to_operation",
            "to_operation_id",
            "to_op",
            "second_operation",
            "second_operation_id",
            "second_op",
            "new_operation",
            "new_operation_id",
            "target_operation",
            "target_operation_id",
        )
    )
    if earlier is None:
        earlier = pick(("earlier", "previous", "prior", "first", "from", "old", "source"))
    if later is None:
        later = pick(("later", "current", "next", "second", "to", "new", "target"))
    if earlier is None and later is None and op_ids:
        earlier = op_ids[0]
        later = op_ids[1] if len(op_ids) > 1 else None
    return earlier, later


def _extract_override_values(entry: dict[str, Any]) -> dict[str, Any]:
    values: dict[str, Any] = {}
    earlier = _lookup_first(
        entry,
        (
            "earlier_value",
            "previous_value",
            "from_value",
            "old_value",
            "prior_value",
        ),
    )
    later = _lookup_first(
        entry,
        (
            "later_value",
            "current_value",
            "new_value",
            "to_value",
            "next_value",
            "value",
        ),
    )
    if earlier is None:
        for key in ("earlier", "previous", "prior", "first", "from", "old"):
            sub = entry.get(key)
            if isinstance(sub, dict) and "value" in sub:
                earlier = sub.get("value")
                break
    if later is None:
        for key in ("later", "current", "next", "second", "to", "new"):
            sub = entry.get(key)
            if isinstance(sub, dict) and "value" in sub:
                later = sub.get("value")
                break
    if earlier is not None:
        values["earlier_value"] = earlier
    if later is not None:
        values["later_value"] = later
    if "values" in entry:
        values["values"] = entry.get("values")
    return values


def _override_scope(entry: dict[str, Any], category_hint: str | None = None) -> str:
    scope = entry.get("scope")
    if isinstance(scope, str):
        if scope in ("proven_record", "proven"):
            return "proven_record"
        if scope in ("broad", "possible", "symbolic", "unresolved"):
            return "broad"
    if entry.get("key_signature") or entry.get("key_values") is not None:
        return "proven_record"
    evidence = entry.get("evidence")
    if isinstance(evidence, dict):
        ev_scope = evidence.get("scope")
        if ev_scope in ("proven_record", "proven"):
            return "proven_record"
        if ev_scope in ("broad", "possible", "unresolved", "symbolic"):
            return "broad"
    selector = entry.get("selector")
    if isinstance(selector, dict) and selector.get("type") in _BROAD_SELECTOR_TYPES:
        return "broad"
    if category_hint in ("possible_override", "potential_overlap"):
        return "broad"
    return "proven_record"


def _extract_explicit_contradiction(entry: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    evidence_out: dict[str, Any] = {}
    containers: list[dict[str, Any]] = [entry]
    for key in ("evidence", "metadata", "notes", "proof", "condition", "expectation_evidence"):
        value = entry.get(key)
        if isinstance(value, dict):
            containers.append(value)
            for nested_key in ("evidence", "metadata", "expectation", "invariant"):
                nested = value.get(nested_key)
                if isinstance(nested, dict):
                    containers.append(nested)
    for container in containers:
        for key in _CONTRADICTION_KEYS:
            if key in container:
                value = container.get(key)
                if value is None or value is False or value == "" or value == [] or value == {}:
                    continue
                if isinstance(value, str) and not value.strip():
                    continue
                evidence_out[key] = value
        for key in _CONTRADICTION_TRUE_KEYS:
            if container.get(key) is True:
                evidence_out[key] = True
        for key in ("type", "kind", "reason", "code"):
            value = container.get(key)
            if isinstance(value, str):
                lower = value.lower()
                if any(
                    marker in lower
                    for marker in (
                        "invariant_violation",
                        "invariant violation",
                        "violated_invariant",
                        "invariant_violated",
                        "expectation_violation",
                        "expectation violation",
                        "expectation_violated",
                        "declared_expectation",
                        "explicit_expectation",
                        "contradiction_proven",
                        "violates expectation",
                        "violates invariant",
                        "constraint_violation",
                    )
                ):
                    evidence_out.setdefault("evidence_type", value)
        evidence_value = container.get("evidence")
        if isinstance(evidence_value, str):
            lower = evidence_value.lower()
            if any(
                marker in lower
                for marker in (
                    "violated invariant",
                    "invariant violation",
                    "declared expectation",
                    "expectation violation",
                    "violates expectation",
                    "contradicts declared",
                    "explicit expectation",
                )
            ):
                evidence_out.setdefault("evidence_text", evidence_value)
    for key in ("notes", "reason"):
        value = entry.get(key)
        if isinstance(value, str):
            lower = value.lower()
            if any(
                marker in lower
                for marker in (
                    "violated invariant",
                    "invariant violation",
                    "declared expectation",
                    "expectation violation",
                    "violates expectation",
                    "contradicts declared",
                )
            ):
                evidence_out.setdefault("evidence_text", value)
    if evidence_out:
        return True, evidence_out
    return False, {}


def _entry_event(entry: dict[str, Any]) -> str:
    raw = _lookup_first(entry, ("event_type", "event", "type"))
    if isinstance(raw, str) and raw:
        value = raw.lower()
        if value in ("insert", "update", "replace", "delete"):
            return value
        if value in ("insert_select",):
            return "insert"
    action = entry.get("action")
    if isinstance(action, str):
        lower = action.lower()
        if lower in ("insert", "delete"):
            return lower
        if lower in ("set", "arithmetic", "default", "update"):
            return "update"
    return ""


def _entry_proven_key(entry: dict[str, Any]) -> dict[str, Any] | None:
    scope = entry.get("scope")
    if isinstance(scope, str) and scope not in ("proven_record", "proven"):
        return None
    database = entry.get("database")
    if not isinstance(database, str) or not database:
        database = entry.get("target_database") if isinstance(entry.get("target_database"), str) else None
    table = entry.get("table")
    if not isinstance(table, str) or not table:
        table = entry.get("target_table") if isinstance(entry.get("target_table"), str) else None
    if not database or not table:
        return None
    key_columns = entry.get("key_columns")
    key_values = entry.get("key_values")
    key_signature = entry.get("key_signature")
    if key_signature is None and key_values is None:
        selector = entry.get("selector")
        if isinstance(selector, dict):
            key_signature = selector.get("key_signature")
            key_values = selector.get("key_values")
            if key_columns is None:
                key_columns = selector.get("key_columns")
    if key_signature is None and key_values is None:
        return None
    if isinstance(key_signature, str) and key_signature:
        key_repr = key_signature
    elif key_signature is not None:
        key_repr = _short(key_signature, 400)
    else:
        key_repr = _short(key_values, 400)
    columns_part = _short(key_columns, 200) if key_columns is not None else ""
    key_repr = _record_key_repr(entry) or key_repr
    # A key_signature already identifies the record identity; entries for the
    # same operation may omit key_columns while carrying the same signature.
    if key_signature is not None:
        key_tuple = (database, table, key_repr)
    else:
        key_tuple = (database, table, columns_part, key_repr)
    return {
        "tuple": key_tuple,
        "database": database,
        "table": table,
        "key_columns": key_columns,
        "key_values": key_values,
        "key_signature": key_signature,
        "key_repr": key_repr,
    }


def _op_insert_meta(op: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(op, dict):
        return {}
    insert = op.get("insert")
    return insert if isinstance(insert, dict) else {}


def _op_is_ignore(op: dict[str, Any] | None) -> bool:
    meta = _op_insert_meta(op)
    if meta.get("ignore") is True:
        return True
    flags = _flags_lower(op or {})
    return any("ignore" in flag for flag in flags if "insert" in flag or flag == "ignore")


def _op_is_replace(op: dict[str, Any] | None) -> bool:
    if not isinstance(op, dict):
        return False
    if op.get("kind") == "replace":
        return True
    meta = _op_insert_meta(op)
    return bool(meta.get("replace") is True)


def _op_is_upsert(op: dict[str, Any] | None) -> bool:
    if not isinstance(op, dict):
        return False
    meta = _op_insert_meta(op)
    if meta.get("on_duplicate_key_update"):
        return True
    mode = meta.get("mode")
    if isinstance(mode, str) and any(
        marker in mode.lower() for marker in ("upsert", "on_duplicate", "duplicate_key")
    ):
        return True
    flags = _flags_lower(op)
    return any("upsert" in flag or "on_duplicate" in flag for flag in flags)


def _operation_ref(op: dict[str, Any] | None, op_id: str, migration_id: str | None) -> dict[str, Any]:
    ref: dict[str, Any] = {"operation_id": op_id}
    if migration_id:
        ref["migration_id"] = migration_id
    elif isinstance(op, dict) and isinstance(op.get("migration_id"), str):
        ref["migration_id"] = op.get("migration_id")
    if isinstance(op, dict):
        source = op.get("source")
        if isinstance(source, dict):
            ref["source"] = source
        if isinstance(op.get("path"), str):
            ref["path"] = op.get("path")
    return ref


def _entry_location(entry: dict[str, Any], op: dict[str, Any] | None, op_id: str) -> dict[str, Any]:
    locations: list[dict[str, Any]] = []
    if isinstance(op, dict):
        locations.append(_source_location_from_op(op))
    source = entry.get("source")
    if isinstance(source, dict):
        loc: dict[str, Any] = {}
        if op_id:
            loc["operation_id"] = op_id
        migration = entry.get("migration_id")
        if not isinstance(migration, str) and isinstance(op, dict):
            migration = op.get("migration_id")
        if isinstance(migration, str) and migration:
            loc["migration_id"] = migration
        path = entry.get("path")
        if not isinstance(path, str) and isinstance(op, dict):
            path = op.get("path")
        if isinstance(path, str) and path:
            loc["path"] = path
        for key in (
            "start_line",
            "end_line",
            "start_offset",
            "end_offset",
            "statement_sha256",
        ):
            if key in source and source[key] is not None:
                loc[key] = source[key]
        locations.append(loc)
    return locations  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Operation-derived findings
# ---------------------------------------------------------------------------


def _repeated_assignment_findings(
    builder: _FindingBuilder, operations: list[dict[str, Any]]
) -> None:
    for op in operations:
        assignments = op.get("assignments")
        if not isinstance(assignments, list) or len(assignments) < 2:
            continue
        grouped: dict[tuple[str | None, str], list[dict[str, Any]]] = {}
        for assignment in assignments:
            if not isinstance(assignment, dict):
                continue
            column = assignment.get("column")
            if not isinstance(column, str) or not column:
                continue
            target_table = assignment.get("target_table")
            table_key = target_table if isinstance(target_table, str) and target_table else op.get("table")
            grouped.setdefault((table_key, column), []).append(assignment)
        for (table_name, column), items in grouped.items():
            if len(items) < 2:
                continue
            items_sorted = sorted(
                items,
                key=lambda item: (
                    item.get("ordinal") if isinstance(item.get("ordinal"), int) else 0,
                    canonical_json(item),
                ),
            )
            values = [item.get("value") for item in items_sorted]
            canonical_values = [canonical_json(value) for value in values]
            same_value = len(set(canonical_values)) == 1
            op_id = op.get("id") if isinstance(op.get("id"), str) else ""
            db = op.get("target_database") if isinstance(op.get("target_database"), str) else op.get("database")
            table = table_name if isinstance(table_name, str) else op.get("table")
            database = db if isinstance(db, str) else None
            table_text = table if isinstance(table, str) else None
            ordinals = [
                item.get("ordinal")
                for item in items_sorted
                if isinstance(item.get("ordinal"), int)
            ]
            builder.add(
                "repeated_assignment",
                [
                    database or "",
                    table_text or "",
                    column,
                    op_id,
                    canonical_json(canonical_values),
                ],
                severity="low" if same_value else "medium",
                confidence=_confidence_value(op.get("confidence"), default="static_exact"),
                title=(
                    f"Repeated assignment to {table_text or 'table'}.{column}"
                    + (" with the same value" if same_value else " with differing values")
                ),
                explanation=(
                    f"Statement assigns column {column} {len(items_sorted)} times "
                    + (
                        "with the same literal value. This is a candidate redundancy only "
                        "and is never removed automatically."
                        if same_value
                        else "with different values; MariaDB applies the assignments in order "
                        "so the last assignment wins. Review for an accidental duplicate or "
                        "unexpected overwrite; no automatic deletion is performed."
                    )
                ),
                suggested_review=(
                    "Review whether the later assignment is redundant. Any consolidation or "
                    "edit requires owner approval and verification; differing values require "
                    "checking intended final state."
                ),
                database=database,
                table=table_text,
                columns=[column],
                involved_operations=[op_id] if op_id else [],
                metadata={
                    "op_kind": op.get("kind"),
                    "assignment_count": len(items_sorted),
                    "assignment_ordinals": ordinals,
                    "values": values,
                    "same_value": same_value,
                    "candidate_redundancy_only": True,
                    "automatic_deletion": False,
                    "raw_excerpt": op.get("raw_excerpt"),
                },
            )


def _operation_row_keys(op: dict[str, Any]) -> tuple[list[str], list[tuple[Any, ...]], bool]:
    """Return (key_columns, row_key_value_lists, proven) when available."""
    insert = op.get("insert") if isinstance(op.get("insert"), dict) else {}
    selector = op.get("selector") if isinstance(op.get("selector"), dict) else {}
    truncated = bool(insert.get("rows_truncated")) or bool(selector.get("truncated"))
    if truncated:
        return [], [], False

    key_columns = _lookup_first(op, ("key_columns",))
    if key_columns is None:
        key_columns = _lookup_first(insert, ("key_columns",))
    if key_columns is None:
        key_columns = selector.get("key_columns")
    if not isinstance(key_columns, list):
        key_columns = []

    raw_sets: Any = None
    for key in ("row_keys", "row_key_values"):
        if key in op and op.get(key) is not None:
            raw_sets = op.get(key)
            break
    if raw_sets is None:
        for key in ("row_keys", "row_key_values"):
            if key in insert and insert.get(key) is not None:
                raw_sets = insert.get(key)
                break
    if raw_sets is None and isinstance(selector, dict):
        if selector.get("value_sets") is not None:
            raw_sets = selector.get("value_sets")
        elif selector.get("type") in ("exact_single_key", "exact_composite_key"):
            if selector.get("key_values") is not None:
                raw_sets = [selector.get("key_values")]
                if not key_columns:
                    key_columns = selector.get("key_columns") or []

    if raw_sets is None:
        # Derive from insert columns/rows when key columns are known.
        rows = insert.get("rows")
        columns = insert.get("columns")
        if (
            isinstance(rows, list)
            and isinstance(columns, list)
            and key_columns
            and all(col in columns for col in key_columns)
        ):
            positions = [columns.index(col) for col in key_columns]
            derived: list[list[Any]] = []
            for row in rows:
                if isinstance(row, (list, tuple)):
                    derived.append([row[pos] if pos < len(row) else None for pos in positions])
                elif isinstance(row, dict):
                    derived.append([row.get(col) for col in key_columns])
            raw_sets = derived
        else:
            return [], [], False

    if not isinstance(raw_sets, list):
        return [], [], False
    if not key_columns:
        # Single key sets with explicit scalar values still need columns to be
        # schema-proven; only accept if entries carry key_columns themselves.
        if raw_sets and isinstance(raw_sets[0], dict) and raw_sets[0].get("key_columns"):
            key_columns = list(raw_sets[0].get("key_columns") or [])
        else:
            return [], [], False

    normalized_sets: list[tuple[Any, ...]] = []
    for item in raw_sets:
        if isinstance(item, dict):
            if "key_values" in item:
                values = item.get("key_values")
            elif "values" in item:
                values = item.get("values")
            elif "row" in item:
                values = item.get("row")
            else:
                values = None
        else:
            values = item
        if not isinstance(values, (list, tuple)):
            values = [values]
        normalized_sets.append(tuple(canonical_json(value) for value in values))
    if not normalized_sets:
        return [], [], False
    # If selectors claim key columns, every value list must align in length.
    expected_len = len(key_columns)
    if expected_len and any(len(item) != expected_len for item in normalized_sets):
        # Allow exact single/composite selector normalized as list of one list.
        return [], [], False
    return [str(col) for col in key_columns], normalized_sets, True


def _operation_coverage_findings(
    builder: _FindingBuilder,
    operations: list[dict[str, Any]],
    *,
    emitted_lifecycle: set[tuple[Any, ...]],
) -> None:
    for op in operations:
        if not _op_is_effective(op):
            continue
        op_id = op.get("id") if isinstance(op.get("id"), str) else ""
        kind = op.get("kind") if isinstance(op.get("kind"), str) else ""
        parse_status = op.get("parse_status") if isinstance(op.get("parse_status"), str) else "parsed"
        confidence = op.get("confidence") if isinstance(op.get("confidence"), str) else ""
        flags = _flags_lower(op)
        diagnostic_codes = _op_diagnostic_codes(op)
        database = (
            op.get("target_database")
            if isinstance(op.get("target_database"), str) and op.get("target_database")
            else op.get("database")
            if isinstance(op.get("database"), str)
            else None
        )
        table = op.get("table") if isinstance(op.get("table"), str) else None
        columns = _op_columns(op)
        migration_id = op.get("migration_id") if isinstance(op.get("migration_id"), str) else ""
        raw_excerpt = op.get("raw_excerpt") if isinstance(op.get("raw_excerpt"), str) else None

        unresolved = (
            parse_status == "unresolved"
            or confidence == "unresolved"
            or kind == "unresolved"
        )
        dynamic_marker = (
            kind in _DYNAMIC_KINDS
            or any("dynamic" in flag or "prepared" in flag for flag in flags)
            or any(
                "dynamic" in code.lower() or "prepare" in code.lower()
                for code in diagnostic_codes
            )
        )

        if unresolved:
            if dynamic_marker:
                builder.add(
                    "dynamic_sql_unresolved",
                    [database or "", table or "", op_id],
                    severity="low",
                    confidence="unresolved",
                    title=f"Dynamic SQL could not be statically resolved ({kind or 'unresolved'})",
                    explanation=(
                        "A dynamic/prepared SQL operation is not fully resolvable statically. "
                        "Its runtime statements, affected tables, selectors and values are a "
                        "coverage gap and are not evidence of correctness or failure."
                    ),
                    suggested_review=(
                        "Inspect the prepared/executed SQL manually or document runtime behavior; "
                        "static lineage cannot prove its effects."
                    ),
                    database=database,
                    table=table,
                    columns=columns,
                    involved_operations=[op_id] if op_id else [],
                    involved_migrations=[migration_id] if migration_id else [],
                    metadata={
                        "op_kind": kind,
                        "parse_status": parse_status,
                        "confidence": confidence,
                        "flags": flags,
                        "diagnostic_codes": diagnostic_codes,
                        "raw_excerpt": raw_excerpt,
                        "coverage_limitation": True,
                    },
                )
            else:
                builder.add(
                    "unresolved_operation",
                    [database or "", table or "", op_id],
                    severity="low",
                    confidence="unresolved",
                    title=f"Unresolved effective operation in {op.get('path') or migration_id or 'migration'}",
                    explanation=(
                        "This effective operation could not be parsed completely enough to "
                        "prove its effects. It remains an explicit coverage limitation rather "
                        "than a clean bill of health."
                    ),
                    suggested_review=(
                        "Review the raw SQL statement manually and confirm its target table, "
                        "selector and affected columns; do not assume automatic safety."
                    ),
                    database=database,
                    table=table,
                    columns=columns,
                    involved_operations=[op_id] if op_id else [],
                    involved_migrations=[migration_id] if migration_id else [],
                    metadata={
                        "op_kind": kind,
                        "parse_status": parse_status,
                        "confidence": confidence,
                        "flags": flags,
                        "diagnostic_codes": diagnostic_codes,
                        "raw_excerpt": raw_excerpt,
                        "coverage_limitation": True,
                    },
                )
            continue

        # Coverage gaps from partial parse, truncation, unknown selectors, etc.
        coverage_reasons: list[str] = []
        selector = op.get("selector") if isinstance(op.get("selector"), dict) else {}
        insert = op.get("insert") if isinstance(op.get("insert"), dict) else {}
        if parse_status == "partial":
            coverage_reasons.append("partial_parse")
        if insert.get("rows_truncated") is True:
            coverage_reasons.append("insert_rows_truncated")
        if selector.get("truncated") is True:
            coverage_reasons.append("selector_truncated")
        if selector.get("type") == "unknown":
            coverage_reasons.append("unknown_selector")
        if "rows_truncated" in flags:
            coverage_reasons.append("insert_rows_truncated")
        if any("truncat" in flag for flag in flags) and "insert_rows_truncated" not in coverage_reasons:
            coverage_reasons.append("truncated_values")
        for code in diagnostic_codes:
            lower = code.lower()
            if any(marker in lower for marker in ("truncat", "coverage_gap", "unsupported_construct")):
                reason = f"diagnostic:{code}"
                if reason not in coverage_reasons:
                    coverage_reasons.append(reason)
        if coverage_reasons:
            coverage_reasons = sorted(set(coverage_reasons))
            builder.add(
                "coverage_gap",
                [database or "", table or "", op_id, ",".join(coverage_reasons)],
                severity="info",
                confidence=_confidence_value(
                    confidence, default="static_conditional"
                ),
                title=f"Static coverage limitation for {op.get('path') or migration_id or 'operation'}",
                explanation=(
                    "Static analysis has an explicit coverage limitation for this operation: "
                    + ", ".join(coverage_reasons)
                    + ". The limitation is visible so the index is not treated as a clean bill of health."
                ),
                suggested_review=(
                    "Review the affected SQL/limits manually or with runtime evidence before "
                    "relying on completeness for consolidation or rollback."
                ),
                database=database,
                table=table,
                columns=columns,
                involved_operations=[op_id] if op_id else [],
                involved_migrations=[migration_id] if migration_id else [],
                metadata={
                    "coverage_reasons": coverage_reasons,
                    "op_kind": kind,
                    "parse_status": parse_status,
                    "confidence": confidence,
                    "flags": flags,
                    "raw_excerpt": raw_excerpt,
                    "row_count": insert.get("row_count"),
                    "original_count": selector.get("original_count"),
                    "coverage_limitation": True,
                },
            )

        selector_type = _selector_type(op)
        if (
            kind in _WRITE_KINDS
            and selector_type in _BROAD_SELECTOR_TYPES
            and parse_status != "unresolved"
        ):
            builder.add(
                "broad_selector_uncertain",
                [database or "", table or "", op_id, selector_type],
                severity="low",
                confidence=_confidence_value(
                    confidence or ("static_conditional" if _op_condition_present(op) else "static_symbolic"),
                    default="static_conditional",
                ),
                title=f"Broad/conditional selector may match an uncertain record set on {table or database or 'operation'}",
                explanation=(
                    f"Operation uses a {selector_type or 'broad'} selector whose exact affected "
                    "records cannot be proven statically. This is coverage uncertainty, not a "
                    "proven overlap or failure."
                ),
                suggested_review=(
                    "Inspect the WHERE/condition and schema key evidence; treat its effects as "
                    "uncertain unless narrower exact-key evidence is available."
                ),
                database=database,
                table=table,
                columns=columns,
                involved_operations=[op_id] if op_id else [],
                involved_migrations=[migration_id] if migration_id else [],
                metadata={
                    "selector_type": selector_type,
                    "selector_raw": selector.get("raw") or selector.get("predicate_raw") or selector.get("where") if isinstance(selector, dict) else None,
                    "condition": op.get("condition"),
                    "confidence": confidence,
                    "op_kind": kind,
                    "proof_status": "uncertain",
                },
            )

        # Same-statement duplicate proven keys in INSERT/REPLACE rows.
        if kind in ("insert", "insert_select", "replace") and op_id:
            key_columns, row_sets, proven = _operation_row_keys(op)
            if proven and len(row_sets) > 1:
                seen_rows: dict[tuple[Any, ...], list[int]] = {}
                for index, row_key in enumerate(row_sets, 1):
                    seen_rows.setdefault(row_key, []).append(index)
                duplicates = {
                    key: positions for key, positions in seen_rows.items() if len(positions) > 1
                }
                if duplicates:
                    is_replace = _op_is_replace(op) or kind == "replace"
                    is_upsert = _op_is_upsert(op)
                    if not is_replace and not is_upsert:
                        target_table = table or (op.get("table") if isinstance(op.get("table"), str) else None)
                        target_db = database
                        for row_key, positions in sorted(duplicates.items(), key=lambda item: item[0]):
                            key_repr = canonical_json(list(row_key))
                            ignore = _op_is_ignore(op)
                            pair_part = op_id
                            lifecycle_sig = (
                                "duplicate_insert",
                                target_db or "",
                                target_table or "",
                                key_repr,
                                pair_part,
                            )
                            emitted_lifecycle.add(lifecycle_sig)
                            builder.add(
                                "duplicate_insert",
                                [
                                    target_db or "",
                                    target_table or "",
                                    key_repr,
                                    pair_part,
                                ],
                                severity="medium" if ignore else "high",
                                confidence="static_exact",
                                title=(
                                    f"Duplicate proven key inserted within one statement on "
                                    f"{target_table or target_db or 'table'}"
                                ),
                                explanation=(
                                    "The same proven key appears in multiple rows of one INSERT "
                                    "statement without a delete/replace/upsert between them. "
                                    + (
                                        "INSERT IGNORE may silently ignore the duplicate row(s)."
                                        if ignore
                                        else "The statement may fail with a duplicate-key error or be ignored depending on statement mode."
                                    )
                                ),
                                suggested_review=(
                                    "Review the duplicate row values and key columns; remove or "
                                    "merge intentionally only through an approved, verified edit."
                                ),
                                database=target_db,
                                table=target_table,
                                columns=key_columns,
                                involved_operations=[op_id],
                                involved_migrations=[migration_id] if migration_id else [],
                                metadata={
                                    "key_columns": key_columns,
                                    "key_values": list(row_key),
                                    "duplicate_row_ordinals": positions,
                                    "duplicate_count": len(positions),
                                    "same_operation": True,
                                    "ignore": ignore,
                                    "proof_status": "proven",
                                    "table": target_table,
                                },
                            )


def _op_schema_order_hazard(op: dict[str, Any]) -> str | None:
    flags = _flags_lower(op)
    for flag in flags:
        if any(
            marker in flag
            for marker in ("schema_order", "order_hazard", "dml_before", "ddl_order", "schema_dependency")
        ):
            return flag
    for code in _op_diagnostic_codes(op):
        lower = code.lower()
        if any(
            marker in lower
            for marker in ("schema_order", "order_hazard", "dml_before", "ddl_order")
        ):
            return code
    return None


def _operation_schema_hazards(builder: _FindingBuilder, operations: list[dict[str, Any]]) -> None:
    for op in operations:
        marker = _op_schema_order_hazard(op)
        if not marker:
            continue
        op_id = op.get("id") if isinstance(op.get("id"), str) else ""
        database = (
            op.get("target_database")
            if isinstance(op.get("target_database"), str) and op.get("target_database")
            else op.get("database")
            if isinstance(op.get("database"), str)
            else None
        )
        table = op.get("table") if isinstance(op.get("table"), str) else None
        builder.add(
            "schema_order_hazard",
            [database or "", table or "", op_id, marker],
            severity="medium",
            confidence=_confidence_value(op.get("confidence"), default="static_conditional"),
            title=f"Schema/DML ordering hazard flagged for {table or database or 'operation'}",
            explanation=(
                "The operation/dependency metadata flags a possible DML/DDL ordering issue: "
                + str(marker)
                + ". This can change whether later statements find the expected schema or data."
            ),
            suggested_review=(
                "Verify native migration ordering and table/column creation before dependent "
                "DML; review the flagged operation and dependency edges."
            ),
            database=database,
            table=table,
            columns=_op_columns(op),
            involved_operations=[op_id] if op_id else [],
            involved_migrations=[op.get("migration_id")] if isinstance(op.get("migration_id"), str) else [],
            metadata={
                "hazard_marker": marker,
                "op_kind": op.get("kind"),
                "flags": _flags_lower(op),
                "diagnostic_codes": _op_diagnostic_codes(op),
                "parse_status": op.get("parse_status"),
            },
        )


# ---------------------------------------------------------------------------
# Lineage override findings
# ---------------------------------------------------------------------------


def _override_context(entry: dict[str, Any], ops_by_id: dict[str, dict[str, Any]]) -> dict[str, Any]:
    op_ids = _extract_override_op_ids(entry)
    earlier_op, later_op = _extract_override_direction(entry, op_ids)
    if earlier_op and earlier_op not in op_ids:
        op_ids.insert(0, earlier_op)
    if later_op and later_op not in op_ids:
        op_ids.append(later_op)

    first_op = ops_by_id.get(earlier_op) if earlier_op else None
    if first_op is None and op_ids:
        first_op = ops_by_id.get(op_ids[0])
    second_op = ops_by_id.get(later_op) if later_op else None
    if second_op is None and len(op_ids) > 1:
        second_op = ops_by_id.get(op_ids[-1])

    database = entry.get("database")
    if not isinstance(database, str) or not database:
        database = _lookup_first(entry, ("db", "target_database"))
    if not isinstance(database, str) or not database:
        for candidate in (first_op, second_op):
            if isinstance(candidate, dict):
                value = candidate.get("target_database") or candidate.get("database")
                if isinstance(value, str) and value:
                    database = value
                    break

    table = entry.get("table")
    if not isinstance(table, str) or not table:
        for candidate in (first_op, second_op):
            if isinstance(candidate, dict) and isinstance(candidate.get("table"), str):
                table = candidate.get("table")
                break

    columns: list[str] = []
    raw_columns = _lookup_first(entry, ("columns", "column"))
    if raw_columns is not None:
        columns.extend(_as_columns(raw_columns))
    if not columns:
        for key in ("earlier", "later", "previous", "current", "from", "to"):
            nested = entry.get(key)
            if isinstance(nested, dict):
                nested_col = _lookup_first(nested, ("column", "columns"))
                if nested_col is not None:
                    columns.extend(_as_columns(nested_col))
    if not columns:
        assignments = entry.get("assignments")
        if isinstance(assignments, list):
            for assignment in assignments:
                if isinstance(assignment, dict):
                    columns.extend(_as_columns(assignment.get("column")))
    columns = sorted(set(columns))

    migration_ids: set[str] = set()
    for key in (
        "migration_ids",
        "involved_migrations",
        "migrations",
        "earlier_migration",
        "later_migration",
        "from_migration",
        "to_migration",
        "previous_migration",
        "current_migration",
        "migration_id",
    ):
        value = entry.get(key)
        if isinstance(value, str) and value:
            migration_ids.add(value)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, str) and item:
                    migration_ids.add(item)

    condition = entry.get("condition")
    evidence = entry.get("evidence")
    scope = _override_scope(entry)
    confidence_raw = entry.get("confidence")
    if not isinstance(confidence_raw, str) and isinstance(evidence, dict):
        confidence_raw = evidence.get("confidence")
    if not isinstance(confidence_raw, str):
        confidence_raw = entry.get("evidence_level")
    if isinstance(confidence_raw, str) and confidence_raw in model.EVIDENCE_LEVELS:
        confidence = confidence_raw
    elif scope == "proven_record":
        if condition or any(_op_condition_present(op) for op in (first_op, second_op) if isinstance(op, dict)):
            confidence = "static_conditional"
        else:
            confidence = "static_exact"
    else:
        confidence = "static_conditional"

    extra_locations: list[dict[str, Any]] = []
    source = entry.get("source")
    if isinstance(source, dict):
        loc: dict[str, Any] = {}
        for key in (
            "start_line",
            "end_line",
            "start_offset",
            "end_offset",
            "statement_sha256",
        ):
            if key in source and source[key] is not None:
                loc[key] = source[key]
        path = entry.get("path")
        if isinstance(path, str) and path:
            loc["path"] = path
        op_id = entry.get("operation_id")
        if isinstance(op_id, str) and op_id:
            loc["operation_id"] = op_id
        migration = entry.get("migration_id")
        if isinstance(migration, str) and migration:
            loc["migration_id"] = migration
        if loc:
            extra_locations.append(loc)
    raw_locations = entry.get("source_locations")
    if isinstance(raw_locations, list):
        for loc in raw_locations:
            if isinstance(loc, dict):
                extra_locations.append(loc)

    key_columns = entry.get("key_columns")
    key_values = entry.get("key_values")
    key_signature = entry.get("key_signature")
    selector = entry.get("selector")
    if isinstance(selector, dict):
        if key_columns is None:
            key_columns = selector.get("key_columns")
        if key_values is None:
            key_values = selector.get("key_values")
        if key_signature is None:
            key_signature = selector.get("key_signature")

    return {
        "op_ids": op_ids,
        "earlier_op": earlier_op,
        "later_op": later_op,
        "migration_ids": sorted(migration_ids),
        "database": database if isinstance(database, str) else None,
        "table": table if isinstance(table, str) else None,
        "columns": columns,
        "key_columns": key_columns,
        "key_values": key_values,
        "key_signature": key_signature,
        "key_repr": _record_key_repr(entry),
        "scope": scope,
        "confidence": confidence,
        "condition": condition,
        "evidence": evidence,
        "values": _extract_override_values(entry),
        "source_locations": extra_locations,
        "intervening_read": entry.get("intervening_read"),
        "intervening_read_ops": entry.get("intervening_read_ops"),
        "proof_status": entry.get("proof_status"),
        "notes": entry.get("notes"),
        "metadata": entry.get("metadata") if isinstance(entry.get("metadata"), dict) else {},
    }


def _override_findings(
    builder: _FindingBuilder,
    lineage: dict[str, Any],
    ops_by_id: dict[str, dict[str, Any]],
    *,
    emitted_lifecycle: set[tuple[Any, ...]],
    overlap_pair_keys: set[tuple[Any, ...]],
) -> None:
    overrides = lineage.get("overrides")
    if not isinstance(overrides, list):
        return
    for entry in overrides:
        if not isinstance(entry, dict):
            continue
        raw_kind = entry.get("kind") or entry.get("override_kind") or entry.get("type") or entry.get("category")
        if not isinstance(raw_kind, str) or not raw_kind:
            continue
        kind = raw_kind.lower()
        if kind == "potential_overlap":
            kind = "possible_override"
        ctx = _override_context(entry, ops_by_id)
        op_ids = ctx["op_ids"]
        pair_part = ",".join(sorted(set(op_ids)))
        db = ctx["database"]
        table = ctx["table"]
        columns = ctx["columns"]
        key_repr = ctx["key_repr"]
        key_metadata: dict[str, Any] = {}
        if ctx["key_columns"] is not None:
            key_metadata["key_columns"] = ctx["key_columns"]
        if ctx["key_values"] is not None:
            key_metadata["key_values"] = ctx["key_values"]
        if ctx["key_signature"] is not None:
            key_metadata["key_signature"] = ctx["key_signature"]
        common_meta: dict[str, Any] = {
            "override_kind": raw_kind,
            "scope": ctx["scope"],
            "earlier_operation": ctx["earlier_op"],
            "later_operation": ctx["later_op"],
            "key_columns": ctx["key_columns"],
            "key_values": ctx["key_values"],
            "key_signature": ctx["key_signature"],
            "columns": columns,
            "condition": ctx["condition"],
            "intervening_read": ctx["intervening_read"],
            "intervening_read_ops": ctx["intervening_read_ops"],
            **ctx["values"],
        }
        for key, value in ctx["metadata"].items():
            common_meta.setdefault(key, value)

        common_kwargs: dict[str, Any] = {
            "database": db,
            "table": table,
            "columns": columns,
            "involved_operations": op_ids,
            "involved_migrations": ctx["migration_ids"],
            "extra_source_locations": ctx["source_locations"],
        }

        if kind == "sequential_override":
            description = (
                f"Later SQL writes a value for {table or 'table'}.{','.join(columns) or '*'}"
                if columns
                else f"Later SQL writes {table or 'the same record'}"
            )
            builder.add(
                "sequential_override",
                [db or "", table or "", key_repr, ",".join(columns), pair_part],
                severity="info",
                confidence=ctx["confidence"],
                title=f"Sequential override on {table or 'table'}"
                + (f".{','.join(columns)}" if columns else ""),
                explanation=(
                    f"{description} after an earlier write. This is an ordinary/intentional "
                    "sequential override record, not a failure by itself. "
                    + (
                        "Intervening read operations were recorded."
                        if ctx["intervening_read"]
                        else ""
                    )
                ).strip(),
                suggested_review=(
                    "No action is required unless the earlier value was expected to remain "
                    "final; review intent if the override is unexpected."
                ),
                metadata={
                    **common_meta,
                    "fatal": False,
                    "ordinary_sequential_override": True,
                },
                **common_kwargs,
            )
            continue

        if kind in ("same_value_rewrite", "repeated_assignment"):
            category = "same_value_rewrite" if kind == "same_value_rewrite" else "repeated_assignment"
            builder.add(
                category,
                [db or "", table or "", key_repr, ",".join(columns), pair_part],
                severity="low",
                confidence=ctx["confidence"],
                title=f"{'Same-value rewrite' if category == 'same_value_rewrite' else 'Repeated assignment'} on {table or 'table'}"
                + (f".{','.join(columns)}" if columns else ""),
                explanation=(
                    "Earlier and later writes assign the same literal value to the same proven "
                    "record/column. This is a candidate redundancy only; it is never deleted or "
                    "rewritten automatically."
                ),
                suggested_review=(
                    "Review whether the later assignment is redundant. Any consolidation "
                    "requires owner approval and verification; automatic deletion is never performed."
                ),
                metadata={
                    **common_meta,
                    "candidate_redundancy_only": True,
                    "automatic_deletion": False,
                },
                **common_kwargs,
            )
            continue

        if kind in ("possible_override", "potential_overlap"):
            overlap_pair_keys.add((db or "", table or "", frozenset(op_ids)))
            builder.add(
                "potential_overlap",
                [db or "", table or "", key_repr, ",".join(columns), pair_part],
                severity="low",
                confidence=ctx["confidence"] if ctx["confidence"] != "static_exact" else "static_conditional",
                title=f"Potential overlap on {table or 'table'}"
                + (f".{','.join(columns)}" if columns else ""),
                explanation=(
                    "Broad or conditional selectors may intersect on this table/column. Static "
                    "analysis cannot prove an exact record overlap; this is uncertainty, not a "
                    "proven conflict or wrong-value finding."
                ),
                suggested_review=(
                    "Review the selectors/conditions manually; do not assume the writes are "
                    "disjoint without exact key evidence or runtime observation."
                ),
                metadata={
                    **common_meta,
                    "proof_status": "uncertain",
                    "proven_overlap": False,
                },
                **common_kwargs,
            )
            continue

        if kind == "delete_reinsert":
            builder.add(
                "delete_reinsert",
                [db or "", table or "", key_repr, pair_part],
                severity="medium",
                confidence=ctx["confidence"] if ctx["scope"] == "proven_record" else "static_conditional",
                title=f"Delete/insert lifecycle on {table or 'table'}",
                explanation=(
                    "A proven record key was deleted and later reinserted or replaced. "
                    "Lifecycle risks include triggers, foreign-key cascades, changed "
                    "auto-increment identity/values, and REPLACE performing delete+insert semantics."
                ),
                suggested_review=(
                    "Verify trigger, foreign-key/cascade, auto-increment and REPLACE "
                    "delete+insert semantics are intended for this record."
                ),
                metadata={
                    **common_meta,
                    "lifecycle_notes": ["triggers", "foreign_keys", "auto_increment", "replace_delete_insert"],
                    "proof_status": "proven" if ctx["scope"] == "proven_record" else "uncertain",
                },
                **common_kwargs,
            )
            continue

        if kind == "contradictory_write":
            has_evidence, evidence = _extract_explicit_contradiction(entry)
            if has_evidence:
                builder.add(
                    "contradictory_write",
                    [db or "", table or "", key_repr, ",".join(columns), pair_part],
                    severity="high",
                    confidence=ctx["confidence"],
                    title=f"Contradictory write against explicit expectation on {table or 'table'}",
                    explanation=(
                        "A later write conflicts with explicit evidence of a violated invariant "
                        "or declared expectation (not merely differing values): "
                        + _short(evidence, 220)
                    ),
                    suggested_review=(
                        "Investigate the declared invariant/expectation and determine which "
                        "migration should win before any consolidation or edit."
                    ),
                    metadata={
                        **common_meta,
                        "contradiction_evidence": evidence,
                        "explicit_expectation_evidence": True,
                    },
                    **common_kwargs,
                )
            else:
                # Differing values alone are never promoted to a contradiction.
                fallback_category = (
                    "sequential_override" if ctx["scope"] == "proven_record" else "potential_overlap"
                )
                builder.add(
                    fallback_category,
                    [db or "", table or "", key_repr, ",".join(columns), pair_part],
                    severity="info" if fallback_category == "sequential_override" else "low",
                    confidence=ctx["confidence"],
                    title=(
                        "Differing values without explicit expectation evidence on "
                        f"{table or 'table'}"
                    ),
                    explanation=(
                        "The lineage labeled this edge contradictory, but no explicit violated "
                        "invariant/declared expectation evidence was supplied. Differing values "
                        "alone are treated as an ordinary "
                        + (
                            "sequential override, not a failure."
                            if fallback_category == "sequential_override"
                            else "potential overlap/uncertainty, not a contradiction."
                        )
                    ),
                    suggested_review=(
                        "Review the values and any external invariant documentation; do not "
                        "treat mere value differences as a defect."
                    ),
                    metadata={
                        **common_meta,
                        "downgraded_from": "contradictory_write",
                        "explicit_expectation_evidence": False,
                        "ordinary_sequential_override": fallback_category == "sequential_override",
                    },
                    **common_kwargs,
                )
            continue

        if kind in ("delete_update_conflict", "duplicate_insert", "schema_order_hazard",
                    "unresolved_operation", "dynamic_sql_unresolved", "trigger_possible",
                    "coverage_gap", "broad_selector_uncertain"):
            category = "potential_overlap" if kind == "potential_overlap" else kind
            severity_map = {
                "delete_update_conflict": "medium",
                "duplicate_insert": "high",
                "schema_order_hazard": "medium",
                "unresolved_operation": "low",
                "dynamic_sql_unresolved": "low",
                "trigger_possible": "info",
                "coverage_gap": "info",
                "broad_selector_uncertain": "low",
            }
            builder.add(
                category,
                [db or "", table or "", key_repr, ",".join(columns), pair_part, raw_kind],
                severity=severity_map.get(category, "info"),
                confidence=ctx["confidence"],
                title=f"{category.replace('_', ' ').capitalize()} on {table or 'table'}",
                explanation=(
                    f"Lineage override records a {category} condition between the involved operations."
                ),
                suggested_review=(
                    "Review the involved operations and lifecycle/coverage metadata; use explicit "
                    "evidence rather than assuming a defect."
                ),
                metadata={**common_meta, "proof_status": ctx["proof_status"] or "review"},
                **common_kwargs,
            )
            continue
        # Unknown override kinds are ignored rather than invented as errors.


# ---------------------------------------------------------------------------
# Lineage entry lifecycle findings (duplicate insert/delete hazards)
# ---------------------------------------------------------------------------


def _lineage_entry_findings(
    builder: _FindingBuilder,
    lineage: dict[str, Any],
    ops_by_id: dict[str, dict[str, Any]],
    *,
    emitted_lifecycle: set[tuple[Any, ...]],
) -> None:
    entries = lineage.get("entries")
    if not isinstance(entries, list):
        return

    states: dict[tuple[Any, ...], dict[str, Any]] = {}

    def entry_ref(entry: dict[str, Any], op_id: str, migration_id: str | None) -> dict[str, Any]:
        op = ops_by_id.get(op_id)
        return _operation_ref(op, op_id, migration_id)

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        event = _entry_event(entry)
        if event not in ("insert", "update", "replace", "delete"):
            continue
        key_info = _entry_proven_key(entry)
        if key_info is None:
            continue
        op_id = entry.get("operation_id")
        if not isinstance(op_id, str):
            op_id = entry.get("op_id") if isinstance(entry.get("op_id"), str) else ""
        op = ops_by_id.get(op_id) if op_id else None
        migration_id = entry.get("migration_id")
        if not isinstance(migration_id, str) and isinstance(op, dict):
            migration_id = op.get("migration_id") if isinstance(op.get("migration_id"), str) else None
        if not op_id and not migration_id:
            continue

        # Collapse per-column entries belonging to the same operation/event into
        # one lifecycle event while keeping different operations distinct.
        signature = (op_id, event)
        state = states.setdefault(
            key_info["tuple"],
            {
                "last_signature": None,
                "last_plain_insert": None,
                "barrier_since_insert": False,
                "deleted_pending": None,
                "last_update_write": None,
                "last_event_kind": None,
            },
        )
        if state["last_signature"] == signature:
            continue
        state["last_signature"] = signature

        db = key_info["database"]
        table = key_info["table"]
        key_repr = key_info["key_repr"]
        key_columns = key_info["key_columns"]
        key_values = key_info["key_values"]
        key_signature = key_info["key_signature"]
        columns = _as_columns(entry.get("column") or entry.get("columns"))

        def base_meta(extra: dict[str, Any] | None = None) -> dict[str, Any]:
            meta: dict[str, Any] = {
                "scope": "proven_record",
                "key_columns": key_columns,
                "key_values": key_values,
                "key_signature": key_signature,
                "columns": columns,
                "event": event,
                "sequence": entry.get("sequence"),
                "proof_status": "proven",
            }
            if extra:
                meta.update(extra)
            return meta

        def add_entry_pair(
            category: str,
            earlier: dict[str, Any],
            later: dict[str, Any],
            *,
            severity: str,
            title: str,
            explanation: str,
            suggested_review: str,
            extra_meta: dict[str, Any] | None = None,
        ) -> None:
            first_op = earlier.get("operation_id", "")
            second_op = later.get("operation_id", "")
            op_ids = [value for value in (first_op, second_op) if isinstance(value, str) and value]
            pair_part = ",".join(sorted(set(op_ids)))
            lifecycle_sig = (category, db, table, key_repr, pair_part)
            if lifecycle_sig in emitted_lifecycle:
                return
            emitted_lifecycle.add(lifecycle_sig)
            migration_ids = []
            for ref in (earlier, later):
                mid = ref.get("migration_id")
                if isinstance(mid, str) and mid:
                    migration_ids.append(mid)
            extra_locations: list[dict[str, Any]] = []
            for ref in (earlier, later):
                op_id_ref = ref.get("operation_id")
                if isinstance(op_id_ref, str) and op_id_ref in ops_by_id:
                    continue
                source = ref.get("source")
                loc: dict[str, Any] = {}
                if isinstance(op_id_ref, str) and op_id_ref:
                    loc["operation_id"] = op_id_ref
                if isinstance(ref.get("migration_id"), str):
                    loc["migration_id"] = ref.get("migration_id")
                if isinstance(ref.get("path"), str):
                    loc["path"] = ref.get("path")
                if isinstance(source, dict):
                    for key in (
                        "start_line",
                        "end_line",
                        "start_offset",
                        "end_offset",
                        "statement_sha256",
                    ):
                        if key in source and source[key] is not None:
                            loc[key] = source[key]
                if loc:
                    extra_locations.append(loc)
            metadata = base_meta(extra_meta)
            metadata.update(
                {
                    "earlier_operation": first_op or None,
                    "later_operation": second_op or None,
                    "earlier_migration": earlier.get("migration_id"),
                    "later_migration": later.get("migration_id"),
                    "earlier_event": earlier.get("event"),
                    "later_event": later.get("event"),
                }
            )
            builder.add(
                category,
                [db or "", table or "", key_repr, pair_part],
                severity=severity,
                confidence="static_exact",
                title=title,
                explanation=explanation,
                suggested_review=suggested_review,
                database=db,
                table=table,
                columns=columns or _as_columns(key_columns),
                involved_operations=op_ids,
                involved_migrations=migration_ids,
                metadata=metadata,
                extra_source_locations=extra_locations,
            )

        current_info: dict[str, Any] = {
            "operation_id": op_id,
            "migration_id": migration_id,
            "path": entry.get("path") or (op.get("path") if isinstance(op, dict) else None),
            "source": entry.get("source"),
            "event": event,
            "sequence": entry.get("sequence"),
        }

        if event == "update":
            pending = state["deleted_pending"]
            if pending is not None and not pending.get("reported"):
                pending["reported"] = True
                add_entry_pair(
                    "delete_update_conflict",
                    pending["info"],
                    current_info,
                    severity="medium",
                    title=f"Update after delete on {table}",
                    explanation=(
                        "A proven record key was deleted and later updated without an "
                        "intervening insert/replace. The update may affect zero rows or "
                        "indicate a lifecycle inconsistency."
                    ),
                    suggested_review=(
                        "Verify whether the row is meant to exist again via reinsert, or "
                        "whether the later UPDATE is stale/no-op; check triggers and cascades."
                    ),
                    extra_meta={"hazard": "update_after_delete"},
                )
            state["last_update_write"] = current_info
            state["last_event_kind"] = "update"
            continue

        if event == "replace":
            op_replace = True
        else:
            op_replace = _op_is_replace(op)

        if event == "insert" and not op_replace:
            is_upsert = _op_is_upsert(op)
            if is_upsert:
                # Upsert is an intervening duplicate-resolution barrier.
                state["barrier_since_insert"] = True
                state["last_update_write"] = None
                pending = state["deleted_pending"]
                if pending is not None:
                    add_entry_pair(
                        "delete_reinsert",
                        pending["info"],
                        current_info,
                        severity="medium",
                        title=f"Delete/reinsert lifecycle on {table}",
                        explanation=(
                            "A proven record key was deleted and later reinserted by an upsert. "
                            "Triggers, foreign keys, auto-increment identity and REPLACE/upsert "
                            "lifecycle semantics should be reviewed."
                        ),
                        suggested_review=(
                            "Verify trigger, foreign-key/cascade, auto-increment and upsert "
                            "semantics are intended for this record."
                        ),
                        extra_meta={
                            "lifecycle_notes": ["triggers", "foreign_keys", "auto_increment", "upsert"],
                        },
                    )
                    state["deleted_pending"] = None
                state["last_event_kind"] = "insert"
                continue

            pending = state["deleted_pending"]
            if pending is not None:
                add_entry_pair(
                    "delete_reinsert",
                    pending["info"],
                    current_info,
                    severity="medium",
                    title=f"Delete/reinsert lifecycle on {table}",
                    explanation=(
                        "A proven record key was deleted and later reinserted. Lifecycle "
                        "risks include triggers, foreign-key cascades, changed auto-increment "
                        "identity/values and REPLACE/delete+insert semantics."
                    ),
                    suggested_review=(
                        "Verify trigger, foreign-key/cascade and auto-increment behavior is "
                        "intended for this record."
                    ),
                    extra_meta={
                        "lifecycle_notes": ["triggers", "foreign_keys", "auto_increment", "replace_delete_insert"],
                    },
                )
                state["deleted_pending"] = None

            last_insert = state["last_plain_insert"]
            if last_insert is not None and not state["barrier_since_insert"]:
                ignore = _op_is_ignore(op)
                add_entry_pair(
                    "duplicate_insert",
                    last_insert,
                    current_info,
                    severity="medium" if ignore else "high",
                    title=f"Duplicate proven-key insert on {table}",
                    explanation=(
                        "The same proven record key is inserted again without an intervening "
                        "delete/replace/upsert. The later INSERT may fail with a duplicate-key "
                        "error or be silently ignored depending on statement mode."
                    ),
                    suggested_review=(
                        "Review which insert is authoritative and whether statement mode masks "
                        "the duplicate; remove/merge only through approved, verified edits."
                    ),
                    extra_meta={
                        "same_operation": bool(last_insert.get("operation_id") == op_id),
                        "ignore": ignore,
                    },
                )
            state["last_plain_insert"] = current_info
            state["barrier_since_insert"] = False
            state["last_update_write"] = None
            state["last_event_kind"] = "insert"
            continue

        if event == "insert" or event == "replace":
            # Replace or REPLACE-like insert: intervening barrier and lifecycle edge.
            state["barrier_since_insert"] = True
            state["last_update_write"] = None
            pending = state["deleted_pending"]
            if pending is not None:
                add_entry_pair(
                    "delete_reinsert",
                    pending["info"],
                    current_info,
                    severity="medium",
                    title=f"Delete/reinsert lifecycle on {table}",
                    explanation=(
                        "A proven record key was deleted and later replaced/reinserted. "
                        "REPLACE performs delete+insert semantics that can change triggers, "
                        "foreign-key actions and auto-increment identity."
                    ),
                    suggested_review=(
                        "Verify trigger, foreign-key/cascade, auto-increment and REPLACE "
                        "delete+insert semantics are intended for this record."
                    ),
                    extra_meta={
                        "lifecycle_notes": ["triggers", "foreign_keys", "auto_increment", "replace_delete_insert"],
                    },
                )
                state["deleted_pending"] = None
            state["last_event_kind"] = "replace"
            continue

        if event == "delete":
            last_update = state["last_update_write"]
            if last_update is not None:
                add_entry_pair(
                    "delete_update_conflict",
                    last_update,
                    current_info,
                    severity="low",
                    title=f"Delete after update on {table}",
                    explanation=(
                        "A proven record key was updated and then later deleted, removing the "
                        "previously updated row. This is a lifecycle hazard for later readers "
                        "or writes that expected the updated row to remain."
                    ),
                    suggested_review=(
                        "Confirm the delete is intentional cleanup and that no later migration "
                        "depends on the updated value remaining present."
                    ),
                    extra_meta={"hazard": "delete_after_update"},
                )
            state["deleted_pending"] = {"info": current_info, "reported": False}
            state["barrier_since_insert"] = True
            state["last_update_write"] = None
            state["last_event_kind"] = "delete"
            continue
    # End entries loop


# ---------------------------------------------------------------------------
# Dependency-derived findings
# ---------------------------------------------------------------------------


def _reason_implies_schema_hazard(reason: Any) -> bool:
    if not isinstance(reason, str):
        return False
    lower = reason.lower()
    return any(
        marker in lower
        for marker in (
            "before create",
            "before ddl",
            "dml before",
            "dml_before",
            "table missing",
            "missing table",
            "does not exist",
            "order hazard",
            "ordering hazard",
            "schema order",
            "schema_order",
            "after drop",
            "dml/ ddl",
            "dml/ddl",
        )
    )


def _dependency_findings(
    builder: _FindingBuilder,
    dependencies: list[dict[str, Any]],
    ops_by_id: dict[str, dict[str, Any]],
) -> None:
    for edge in dependencies:
        if not isinstance(edge, dict):
            continue
        edge_type = edge.get("type") or edge.get("edge_type") or edge.get("kind")
        if not isinstance(edge_type, str):
            continue
        edge_type = edge_type.lower()
        provenance = edge.get("provenance") if isinstance(edge.get("provenance"), str) else ""
        reason = edge.get("reason") if isinstance(edge.get("reason"), str) else ""
        from_op = edge.get("from_operation") or edge.get("from_operation_id")
        to_op = edge.get("to_operation") or edge.get("to_operation_id")
        from_op = from_op if isinstance(from_op, str) else ""
        to_op = to_op if isinstance(to_op, str) else ""
        op_ids = [value for value in (from_op, to_op) if value]
        from_migration = edge.get("from_migration")
        to_migration = edge.get("to_migration")
        if not isinstance(from_migration, str):
            from_migration = ops_by_id.get(from_op, {}).get("migration_id") if ops_by_id.get(from_op) else None
        if not isinstance(to_migration, str):
            to_migration = ops_by_id.get(to_op, {}).get("migration_id") if ops_by_id.get(to_op) else None
        migration_ids = [value for value in (from_migration, to_migration) if isinstance(value, str) and value]
        database = edge.get("database") if isinstance(edge.get("database"), str) else None
        table = edge.get("table") if isinstance(edge.get("table"), str) else None
        columns = _as_columns(edge.get("columns"))
        if not columns:
            for op_id in op_ids:
                op = ops_by_id.get(op_id)
                if isinstance(op, dict):
                    columns = _op_columns(op)
                    if columns:
                        break
        edge_id = edge.get("id") if isinstance(edge.get("id"), str) else ""
        confidence = _confidence_value(edge.get("confidence"), default="static_conditional")
        if provenance == "unresolved":
            confidence = "unresolved"
        elif provenance == "possible" and confidence == "static_exact":
            confidence = "static_conditional"
        pair_part = ",".join(sorted(set(op_ids)))

        if edge_type == "trigger_possible":
            builder.add(
                "trigger_possible",
                [database or "", table or "", edge_id or pair_part, ",".join(columns)],
                severity="info",
                confidence=confidence,
                title=f"Possible trigger effects on {table or database or 'table'}",
                explanation=(
                    "A possible trigger relationship was detected"
                    + (f": {reason}" if reason else "")
                    + ". Runtime trigger side effects are a coverage limitation, not proof of a defect."
                ),
                suggested_review=(
                    "Review triggers on the affected table(s) and consider runtime evidence "
                    "if trigger side effects matter for consolidation or rollback."
                ),
                database=database,
                table=table,
                columns=columns,
                involved_operations=op_ids,
                involved_migrations=migration_ids,
                metadata={
                    "dependency_id": edge_id or None,
                    "edge_type": edge_type,
                    "provenance": provenance or None,
                    "confidence": edge.get("confidence"),
                    "reason": reason or None,
                    "selector": edge.get("selector"),
                    "from_operation": from_op or None,
                    "to_operation": to_op or None,
                    "coverage_limitation": True,
                },
            )
            continue

        is_schema_hazard = edge_type in ("schema_order_hazard", "dml_order_hazard")
        if edge_type == "schema_dependency":
            if provenance == "unresolved" or _reason_implies_schema_hazard(reason):
                is_schema_hazard = True
        if is_schema_hazard:
            builder.add(
                "schema_order_hazard",
                [database or "", table or "", edge_id or pair_part, edge_type, ",".join(columns)],
                severity="medium",
                confidence=confidence,
                title=f"Schema/DML ordering hazard on {table or database or 'dependency'}",
                explanation=(
                    "Dependency analysis flagged a schema-order/DML-order hazard"
                    + (f" ({reason})" if reason else "")
                    + ". Verify table/column creation or alteration precedes dependent DML in native order."
                ),
                suggested_review=(
                    "Review the from/to operations and native stream order; ensure DDL precedes "
                    "dependent DML or explicitly account for guarded/conditional execution."
                ),
                database=database,
                table=table,
                columns=columns,
                involved_operations=op_ids,
                involved_migrations=migration_ids,
                metadata={
                    "dependency_id": edge_id or None,
                    "edge_type": edge_type,
                    "provenance": provenance or None,
                    "reason": reason or None,
                    "selector": edge.get("selector"),
                    "from_operation": from_op or None,
                    "to_operation": to_op or None,
                },
            )
            continue


# ---------------------------------------------------------------------------
# Bounded broad-selector overlap from operations
# ---------------------------------------------------------------------------


def _operation_broad_writes(
    operations: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for op in operations:
        if not _op_is_effective(op):
            continue
        kind = op.get("kind") if isinstance(op.get("kind"), str) else ""
        parse_status = op.get("parse_status") if isinstance(op.get("parse_status"), str) else "parsed"
        confidence = op.get("confidence") if isinstance(op.get("confidence"), str) else ""
        if parse_status == "unresolved" or confidence == "unresolved":
            continue
        if kind not in _WRITE_KINDS:
            writes = op.get("writes")
            if not isinstance(writes, list) or not writes:
                continue
        selector_type = _selector_type(op)
        if selector_type not in _BROAD_SELECTOR_TYPES:
            continue
        op_id = op.get("id") if isinstance(op.get("id"), str) else ""
        if not op_id:
            continue
        db = (
            op.get("target_database")
            if isinstance(op.get("target_database"), str) and op.get("target_database")
            else op.get("database")
            if isinstance(op.get("database"), str)
            else None
        )
        writes = op.get("writes") if isinstance(op.get("writes"), list) else []
        targets: dict[str, dict[str, Any]] = {}
        for write in writes:
            if not isinstance(write, dict):
                continue
            target_table = write.get("table")
            if not isinstance(target_table, str) or not target_table:
                target_table = op.get("table") if isinstance(op.get("table"), str) else None
            if not target_table:
                continue
            entry = targets.setdefault(
                target_table,
                {"table": target_table, "columns": set(), "actions": set()},
            )
            for column in _as_columns(write.get("columns")):
                entry["columns"].add(column)
            action = write.get("action")
            if isinstance(action, str) and action:
                entry["actions"].add(action)
        if not targets and isinstance(op.get("table"), str) and op.get("table"):
            targets[op.get("table")] = {
                "table": op.get("table"),
                "columns": set(_op_columns(op)),
                "actions": set(),
            }
        for table, target in sorted(targets.items()):
            records.append(
                {
                    "operation_id": op_id,
                    "migration_id": op.get("migration_id") if isinstance(op.get("migration_id"), str) else None,
                    "database": db,
                    "table": table,
                    "columns": sorted(target["columns"]),
                    "actions": sorted(target["actions"]),
                    "selector_type": selector_type,
                    "condition": op.get("condition"),
                    "confidence": confidence,
                    "kind": kind,
                    "op": op,
                }
            )
    return records


def _operation_overlap_findings(
    builder: _FindingBuilder,
    operations: list[dict[str, Any]],
    *,
    overlap_pair_keys: set[tuple[Any, ...]],
    max_recent_per_table: int = 4,
    compact: bool = False,
) -> None:
    records = _operation_broad_writes(operations)
    if compact:
        # Aggregate broad-write overlap uncertainty per database/table rather
        # than emitting one finding per pairwise operation pair.
        groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for record in records:
            groups.setdefault((record["database"] or "", record["table"] or ""), []).append(record)
        for (db, table), items in sorted(groups.items()):
            if len(items) < 2:
                continue
            cols = sorted({c for item in items for c in item["columns"]})
            op_ids = sorted({item["operation_id"] for item in items})
            if not op_ids:
                continue
            selector_types = sorted({item["selector_type"] for item in items})
            kinds = sorted({item["kind"] for item in items})
            actions = sorted({a for item in items for a in item["actions"]})
            migrations = sorted(
                {item["migration_id"] for item in items if isinstance(item.get("migration_id"), str) and item.get("migration_id")}
            )
            builder.add(
                "potential_overlap",
                [db, table, "", ",".join(cols[:8]), ",".join(selector_types), "compact-table-overlap"],
                severity="low",
                confidence="static_conditional",
                title=f"Potential broad-overlap uncertainty on {table or db or 'table'} ({len(items)} operations)",
                explanation=(
                    f"{len(items)} broad/conditional write operations target {table or db or 'a table'}. "
                    "Their selectors may intersect on this table/column grouping; exact record overlap is uncertain "
                    "and not proven. This aggregated finding must not be interpreted as an exact or contradictory overlap."
                ),
                suggested_review=(
                    "Review selectors/conditions manually or use narrow exact-key evidence/runtime verification; "
                    "do not assume the writes are disjoint or overlapping without proof."
                ),
                database=db or None,
                table=table or None,
                columns=cols,
                involved_operations=op_ids[:8],
                involved_migrations=migrations[:8],
                metadata={
                    "selector_types": selector_types,
                    "actions": actions,
                    "kinds": kinds,
                    "columns": cols,
                    "operation_count": len(items),
                    "all_operation_count": len(op_ids),
                    "sample_operation_ids": op_ids[:8],
                    "truncated_operations": max(0, len(op_ids) - 8),
                    "proof_status": "uncertain",
                    "proven_overlap": False,
                    "exact_overlap": False,
                    "aggregated_broad_overlap": True,
                },
            )
        return
    recent: dict[tuple[str, str], list[dict[str, Any]]] = {}
    seen_op_pairs: set[tuple[Any, ...]] = set()
    for record in records:
        db = record["database"] or ""
        table = record["table"] or ""
        bucket_key = (db, table)
        prior_items = recent.get(bucket_key, [])
        new_columns = set(record["columns"])
        for prior in prior_items:
            if prior["operation_id"] == record["operation_id"]:
                continue
            old_columns = set(prior["columns"])
            if new_columns and old_columns:
                overlap_columns = sorted(new_columns & old_columns)
                if not overlap_columns:
                    continue
            else:
                overlap_columns = sorted(new_columns | old_columns)
            pair_ids = frozenset({prior["operation_id"], record["operation_id"]})
            pair_key = (db, table, pair_ids)
            if pair_key in overlap_pair_keys:
                continue
            # Avoid repeating the same unordered op pair on this table even if
            # multiple column groupings were scanned.
            op_pair_scoped = (
                prior["operation_id"],
                record["operation_id"],
                db,
                table,
                ",".join(overlap_columns),
            )
            if op_pair_scoped in seen_op_pairs:
                continue
            seen_op_pairs.add(op_pair_scoped)
            overlap_pair_keys.add(pair_key)
            selector_types = sorted({prior["selector_type"], record["selector_type"]})
            broad_flag = any(
                value in ("all_rows", "unknown", "join_derived", "subquery_derived")
                for value in selector_types
            )
            op_ids = [prior["operation_id"], record["operation_id"]]
            pair_part = ",".join(sorted(set(op_ids)))
            columns_part = ",".join(overlap_columns)
            builder.add(
                "potential_overlap",
                [db, table, "", columns_part, pair_part],
                severity="medium" if broad_flag else "low",
                confidence="static_conditional",
                title=f"Potential overlap on {table or db or 'table'}"
                + (f".{columns_part}" if columns_part else ""),
                explanation=(
                    "Two broad/conditional write selectors may intersect on the same table/"
                    "column grouping. Their exact record overlap is uncertain and not proven; "
                    "this finding must not be interpreted as an exact or contradictory overlap."
                ),
                suggested_review=(
                    "Review both selectors/conditions manually; narrow selectors or use runtime "
                    "evidence before assuming they affect disjoint records."
                ),
                database=db or None,
                table=table or None,
                columns=overlap_columns,
                involved_operations=op_ids,
                involved_migrations=[
                    value
                    for value in (prior.get("migration_id"), record.get("migration_id"))
                    if isinstance(value, str) and value
                ],
                metadata={
                    "selector_types": selector_types,
                    "actions": sorted(set(prior["actions"]) | set(record["actions"])),
                    "kinds": sorted({prior["kind"], record["kind"]}),
                    "columns": overlap_columns,
                    "proof_status": "uncertain",
                    "proven_overlap": False,
                    "exact_overlap": False,
                    "condition_present": bool(prior.get("condition") or record.get("condition")),
                },
            )
        prior_items.append(record)
        if len(prior_items) > max_recent_per_table:
            prior_items = prior_items[-max_recent_per_table:]
        recent[bucket_key] = prior_items


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def build_findings(
    operations: list[dict[str, Any]],
    lineage: dict[str, Any],
    dependencies: list[dict[str, Any]] | dict[str, Any] | None,
    cfg: Config,
    *,
    today: str | None = None,
    compact: bool = False,
) -> list[dict[str, Any]]:
    """Classify override/lifecycle/coverage findings and apply suppressions.

    Findings are deterministic, identified by :func:`model.finding_id`, and
    ordered by severity (high to info), category, then ID.  Suppressed
    findings remain present with ``suppressed: true``; expired/malformed
    suppressions never hide findings.  Diagnostics for malformed or expired
    suppressions are available from :func:`load_suppressions`.
    """
    operations = list(operations or [])
    if not isinstance(lineage, dict):
        lineage = {}
    if isinstance(dependencies, dict):
        dep_list = dependencies.get("dependencies")
        dependencies_list = dep_list if isinstance(dep_list, list) else []
    elif isinstance(dependencies, list):
        dependencies_list = dependencies
    else:
        dependencies_list = []

    ops_by_id: dict[str, dict[str, Any]] = {}
    for op in operations:
        if isinstance(op, dict) and isinstance(op.get("id"), str):
            ops_by_id.setdefault(op["id"], op)

    builder = _FindingBuilder(ops_by_id)
    emitted_lifecycle: set[tuple[Any, ...]] = set()
    overlap_pair_keys: set[tuple[Any, ...]] = set()

    _operation_coverage_findings(
        builder, operations, emitted_lifecycle=emitted_lifecycle
    )
    _repeated_assignment_findings(builder, operations)
    _operation_schema_hazards(builder, operations)
    _override_findings(
        builder,
        lineage,
        ops_by_id,
        emitted_lifecycle=emitted_lifecycle,
        overlap_pair_keys=overlap_pair_keys,
    )
    _lineage_entry_findings(
        builder,
        lineage,
        ops_by_id,
        emitted_lifecycle=emitted_lifecycle,
    )
    _dependency_findings(builder, dependencies_list, ops_by_id)
    _operation_overlap_findings(
        builder,
        operations,
        overlap_pair_keys=overlap_pair_keys,
        compact=compact,
    )

    findings = list(builder.findings.values())

    loaded = load_suppressions(cfg, today=today)
    suppressions = loaded.get("suppressions") if isinstance(loaded, dict) else []
    if not isinstance(suppressions, list):
        suppressions = []
    for finding in findings:
        active_match: dict[str, Any] | None = None
        expired_match: dict[str, Any] | None = None
        for suppression in suppressions:
            if not isinstance(suppression, dict):
                continue
            if not _suppression_matches(suppression, finding):
                continue
            if suppression.get("active"):
                if active_match is None:
                    active_match = suppression
                break
            if expired_match is None:
                expired_match = suppression
        if active_match is not None:
            finding["suppressed"] = True
            finding["suppression"] = _suppression_view(active_match)
        elif expired_match is not None:
            finding["suppressed"] = False
            finding["suppression"] = _suppression_view(expired_match)
            finding["metadata"]["suppression_status"] = "expired"
            finding["metadata"]["expired_suppression_index"] = expired_match.get(
                "suppression_index"
            )
        else:
            finding["suppressed"] = False
            finding["suppression"] = None

    findings.sort(
        key=lambda item: (
            -_SEVERITY_RANK.get(item.get("severity", "info"), 0),
            str(item.get("category", "")),
            str(item.get("id", "")),
        )
    )
    return findings
