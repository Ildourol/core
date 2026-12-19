"""Command-line interface for the active migration index.

Entry point: ``main(argv=None) -> int``.

Exit codes:
  0 ok
  1 check / verification failure
  2 invalid argument / config / unknown ID
  3 stale or missing index / artifact
  4 blocked (eligibility / approval / verification refusal / scope)
  5 verification infrastructure unavailable

The CLI consumes only canonical index artifacts and the frozen module APIs in
``INTERFACES.md``. Modules are imported lazily inside command handlers so the
help text and argument parsing work independently of optional runtime pieces.
No SQL is ever executed and no active migration SQL is mutated by this module
except through the assigned plan/apply/rollback/recovery APIs.
"""

from __future__ import annotations

import argparse
import difflib
import importlib
import inspect
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from . import SCHEMA_VERSION, TOOL_VERSION
from .model import (
    EXIT_BLOCKED,
    EXIT_CHECK_FAILED,
    EXIT_INVALID,
    EXIT_OK,
    EXIT_STALE,
    EXIT_UNAVAILABLE,
)
from .util import (
    EXCLUDED_DIR_NAMES,
    ConfigError,
    ScopeError,
    assert_no_symlink_components,
    canonical_json,
    is_within,
    normalize_relpath,
    pretty_json,
    read_json,
    read_jsonl,
    sha256_bytes,
    validate_active_relpath,
    write_json_atomic,
)
from . import reporting

STREAM_ORDER = {"world": 0, "characters": 1, "logon": 2, "logs": 3}
CANDIDATE_TYPES = (
    "fully_superseded_file",
    "partially_superseded_file",
    "exact_duplicate",
    "same_value_rewrite",
    "merge_candidate",
    "correction_chain",
    "manual_review",
)
STRATEGIES = ("prune", "remove-file", "combine", "split")
SEVERITIES = ("high", "medium", "low", "info")
_PLAN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


# ---------------------------------------------------------------------------
# Errors and results
# ---------------------------------------------------------------------------


class CliError(Exception):
    """Structured CLI error with a machine code and documented exit code."""

    def __init__(
        self,
        code: str,
        arg2: Any = None,
        arg3: Any = EXIT_INVALID,
        details: Any = None,
    ) -> None:
        # Accept both (code, message, exit_code) and (code, exit_code, message)
        # so call sites remain readable in either order.
        if isinstance(arg2, int) and isinstance(arg3, str):
            exit_code, message = arg2, arg3
        elif isinstance(arg2, str) and isinstance(arg3, int):
            message, exit_code = arg2, arg3
        elif isinstance(arg2, int) and arg3 is None:
            exit_code, message = arg2, ""
        elif isinstance(arg2, str) and arg3 is None:
            message, exit_code = arg2, EXIT_INVALID
        else:
            message = "" if arg2 is None else str(arg2)
            exit_code = arg3 if isinstance(arg3, int) else EXIT_INVALID
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = exit_code
        self.details = details


class CliUsageError(CliError):
    def __init__(self, message: str, usage: str = "") -> None:
        super().__init__(
            "usage_error",
            message,
            EXIT_INVALID,
            details={"usage": usage} if usage else None,
        )
        self.usage = usage


@dataclass
class CommandResult:
    data: Any
    exit_code: int = EXIT_OK
    human: str = ""


class _ArgumentParser(argparse.ArgumentParser):
    """ArgumentParser that raises instead of calling sys.exit on errors."""

    def error(self, message: str) -> None:  # type: ignore[override]
        raise CliUsageError(message, self.format_usage())


def _lazy(name: str) -> Any:
    return importlib.import_module(f".{name}", __package__)


# ---------------------------------------------------------------------------
# Streams and small utilities
# ---------------------------------------------------------------------------


def _write_stream(stream: Any, text: str | None) -> None:
    if text is None:
        return
    if not text.endswith("\n"):
        text += "\n"
    try:
        stream.write(text)
    except UnicodeEncodeError:
        enc = getattr(stream, "encoding", None) or "utf-8"
        stream.write(text.encode(enc, errors="replace").decode(enc, errors="replace"))
    try:
        stream.flush()
    except Exception:
        pass


def _print_stdout(text: str | None) -> None:
    _write_stream(sys.stdout, text)


def _print_stderr(text: str | None) -> None:
    _write_stream(sys.stderr, text)


def _classify_exception(exc: BaseException) -> tuple[str, int, str]:
    if isinstance(exc, CliError):
        return exc.code, exc.exit_code, exc.message
    if isinstance(exc, ConfigError):
        return "invalid_config", EXIT_INVALID, str(exc) or "invalid configuration"
    if isinstance(exc, ScopeError):
        return "scope_violation", EXIT_BLOCKED, str(exc) or "scope violation"
    name = type(exc).__name__
    lname = name.lower()
    msg = str(exc) or name
    code_attr = getattr(exc, "code", None)
    code = code_attr if isinstance(code_attr, str) and code_attr else None
    exit_attr = getattr(exc, "exit_code", None)
    if isinstance(exit_attr, int) and 0 <= exit_attr <= 5:
        return code or "error", exit_attr, msg
    status = getattr(exc, "status", None)
    if isinstance(status, str):
        sl = status.lower()
        if sl in ("blocked", "refused", "rejected", "unavailable", "stale", "invalid"):
            mapping = {
                "blocked": EXIT_BLOCKED,
                "refused": EXIT_BLOCKED,
                "rejected": EXIT_BLOCKED,
                "unavailable": EXIT_UNAVAILABLE,
                "stale": EXIT_STALE,
                "invalid": EXIT_INVALID,
            }
            return code or sl, mapping[sl], msg
    if lname in ("indexmissingerror", "indexinvaliderror", "indexstaleerror"):
        return code or "stale_index", EXIT_STALE, msg
    if lname == "consolidationerror":
        low = msg.lower()
        if any(
            k in low
            for k in (
                "not proven",
                "eligib",
                "blocked",
                "unsafe",
                "scope",
                "outside active",
                "active migrations",
                "cannot prove",
                "native order",
            )
        ):
            return code or "blocked", EXIT_BLOCKED, msg
        return code or "invalid_argument", EXIT_INVALID, msg
    if "unavailable" in lname or isinstance(exc, ConnectionError):
        return code or "verification_unavailable", EXIT_UNAVAILABLE, msg
    if any(k in lname for k in ("blocked", "refus", "approval", "eligib", "scope")):
        return code or "blocked", EXIT_BLOCKED, msg
    if isinstance(exc, json.JSONDecodeError):
        return code or "stale_index", EXIT_STALE, f"malformed JSON artifact: {msg}"
    if isinstance(exc, FileNotFoundError):
        return code or "missing_artifact", EXIT_STALE, msg
    if isinstance(exc, (KeyError,)) or any(
        k in lname for k in ("stale", "missing", "corrupt", "notfound")
    ):
        return code or "stale_index", EXIT_STALE, msg
    if any(k in lname for k in ("config", "invalid", "usage")):
        return code or "invalid_argument", EXIT_INVALID, msg
    if isinstance(exc, (ValueError, TypeError)):
        return code or "invalid_argument", EXIT_INVALID, msg
    if isinstance(exc, OSError):
        return code or "io_error", EXIT_STALE, msg
    return code or "internal_error", EXIT_CHECK_FAILED, f"{name}: {msg}" if msg else name


def _emit_error(
    code: str,
    exit_code: int,
    message: str,
    *,
    json_output: bool,
    command: str | None,
    details: Any = None,
    human_prefix: str | None = None,
) -> int:
    if json_output:
        env = reporting.json_envelope(
            command,
            ok=False,
            error={
                "code": code,
                "message": message,
                "exit_code": exit_code,
                "details": details,
            },
        )
        _print_stderr(reporting.render_json(env))
    else:
        prefix = human_prefix if human_prefix else ""
        text = prefix + f"error [{code}]: {message}"
        _print_stderr(text)
    return exit_code


def _emit_exception(exc: BaseException, *, json_output: bool, command: str | None) -> int:
    code, exit_code, message = _classify_exception(exc)
    details = getattr(exc, "details", None)
    return _emit_error(
        code,
        exit_code,
        message,
        json_output=json_output,
        command=command,
        details=details,
    )


# ---------------------------------------------------------------------------
# Artifact access helpers (read-only)
# ---------------------------------------------------------------------------


def _artifact_declared(manifest: Mapping[str, Any], filename: str) -> bool:
    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, Mapping):
        return False
    stem = Path(filename).stem
    for key in artifacts:
        text = str(key).replace("\\", "/")
        if text == filename or Path(text).name == filename or text == stem:
            return True
    return False


def _read_manifest(cfg: Any) -> dict[str, Any]:
    path = cfg.generated_dir / "manifest.json"
    if not path.is_file():
        raise CliError(
            "missing_index",
            EXIT_STALE,
            f"index manifest not found: {cfg.generated_rel}/manifest.json (run build)",
        )
    try:
        manifest = read_json(path)
    except Exception as exc:
        raise CliError(
            "stale_index",
            EXIT_STALE,
            f"cannot read index manifest {cfg.generated_rel}/manifest.json: {exc}",
        ) from exc
    if not isinstance(manifest, dict):
        raise CliError("stale_index", EXIT_STALE, "index manifest is not a JSON object")
    schema_version = manifest.get("schema_version")
    if schema_version != SCHEMA_VERSION:
        raise CliError(
            "stale_index",
            EXIT_STALE,
            f"index manifest schema_version {schema_version!r} does not match {SCHEMA_VERSION}",
        )
    return manifest


def _ensure_index(cfg: Any) -> tuple[dict[str, Any], Any]:
    """Validate the index through storage.load_index and return manifest."""
    storage = _lazy("storage")
    try:
        loaded = storage.load_index(cfg)
    except (ConfigError, ScopeError, CliError):
        raise
    except Exception as exc:
        lname = type(exc).__name__.lower()
        if isinstance(
            exc,
            (FileNotFoundError, KeyError, json.JSONDecodeError, ValueError, OSError),
        ) or any(k in lname for k in ("stale", "missing", "corrupt", "index")):
            raise CliError(
                "stale_index",
                EXIT_STALE,
                f"index is stale, missing or invalid: {exc}",
            ) from exc
        raise
    if isinstance(loaded, Mapping):
        ok = loaded.get("ok")
        stale = loaded.get("stale") is True
        status = str(loaded.get("status", "")).lower()
        if ok is False or stale or status in ("stale", "missing", "invalid", "corrupt"):
            detail = (
                loaded.get("errors")
                or loaded.get("message")
                or loaded.get("reason")
                or "index validation failed"
            )
            raise CliError("stale_index", EXIT_STALE, f"index is stale or invalid: {detail}")
    manifest = _read_manifest(cfg)
    return manifest, loaded


def _load_jsonl_artifact(
    cfg: Any,
    manifest: Mapping[str, Any],
    filename: str,
    *,
    required: bool = False,
) -> list[Any]:
    path = cfg.generated_dir / filename
    declared = _artifact_declared(manifest, filename)
    if not path.is_file():
        if required or declared:
            raise CliError(
                "missing_artifact",
                EXIT_STALE,
                f"index artifact missing: {cfg.generated_rel}/{filename}",
            )
        return []
    try:
        rows = read_jsonl(path)
    except Exception as exc:
        raise CliError(
            "stale_index",
            EXIT_STALE,
            f"malformed index artifact {cfg.generated_rel}/{filename}: {exc}",
        ) from exc
    return rows


def _load_json_artifact(
    cfg: Any,
    manifest: Mapping[str, Any],
    filename: str,
    *,
    required: bool = False,
) -> Any:
    path = cfg.generated_dir / filename
    declared = _artifact_declared(manifest, filename)
    if not path.is_file():
        if required or declared:
            raise CliError(
                "missing_artifact",
                EXIT_STALE,
                f"index artifact missing: {cfg.generated_rel}/{filename}",
            )
        return None
    try:
        return read_json(path)
    except Exception as exc:
        raise CliError(
            "stale_index",
            EXIT_STALE,
            f"malformed index artifact {cfg.generated_rel}/{filename}: {exc}",
        ) from exc


def _load_schema_catalog(cfg: Any, manifest: Mapping[str, Any]) -> dict[str, Any] | None:
    candidates = [cfg.schema_catalog_path, cfg.generated_dir / "schema_catalog.json"]
    seen: set[str] = set()
    for path in candidates:
        key = str(path)
        if key in seen:
            continue
        seen.add(key)
        if path.is_file():
            try:
                data = read_json(path)
            except Exception as exc:
                raise CliError(
                    "stale_index",
                    EXIT_STALE,
                    f"cannot read schema catalog: {exc}",
                ) from exc
            if not isinstance(data, dict):
                raise CliError("stale_index", EXIT_STALE, "schema catalog is not a JSON object")
            return data
    catalog_name = Path(cfg.schema_catalog_rel).name or "schema_catalog.json"
    if _artifact_declared(manifest, "schema_catalog.json") or _artifact_declared(manifest, catalog_name):
        raise CliError(
            "missing_artifact",
            EXIT_STALE,
            f"schema catalog artifact missing: {cfg.schema_catalog_rel}",
        )
    return None


def _norm(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip().lower()


def _same(a: Any, b: Any) -> bool:
    return _norm(a) == _norm(b)


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _public_page(page: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in page.items() if k != "items"}


def _save_plan_if_possible(plan: Any, cfg: Any) -> None:
    if not isinstance(plan, dict):
        return
    try:
        consolidation = _lazy("consolidation")
    except ImportError:
        return
    saver = getattr(consolidation, "save_plan", None)
    if callable(saver):
        saver(plan, cfg)


# ---------------------------------------------------------------------------
# Schema helpers
# ---------------------------------------------------------------------------


def _col_name(col: Any) -> str:
    if isinstance(col, Mapping):
        for key in ("name", "column", "column_name"):
            if col.get(key) is not None:
                return str(col[key])
        return ""
    return str(col)


def _find_table(catalog: Mapping[str, Any] | None, database: str, table: str) -> dict[str, Any] | None:
    if not isinstance(catalog, Mapping):
        return None
    db_entry: Any = None
    for key, value in catalog.items():
        if _same(key, database) and isinstance(value, Mapping):
            db_entry = value
            break
    if db_entry is None:
        return None
    tables = db_entry.get("tables") if isinstance(db_entry.get("tables"), Mapping) else db_entry
    if not isinstance(tables, Mapping):
        return None
    for name, info in tables.items():
        if _same(name, table) and isinstance(info, Mapping):
            return dict(info)
    return None


def _declared_key_sets(table_info: Mapping[str, Any] | None) -> list[list[str]]:
    if not isinstance(table_info, Mapping):
        return []
    sets: list[list[str]] = []
    pk = table_info.get("primary_key") or []
    if isinstance(pk, (list, tuple)) and pk:
        sets.append([_col_name(c) for c in pk if _col_name(c)])
    for unique in table_info.get("unique_keys") or []:
        cols = unique.get("columns") if isinstance(unique, Mapping) else unique
        if isinstance(cols, (list, tuple)) and cols:
            sets.append([_col_name(c) for c in cols if _col_name(c)])
    return sets


def _table_columns(table_info: Mapping[str, Any] | None) -> list[str]:
    if not isinstance(table_info, Mapping):
        return []
    out: list[str] = []
    for col in table_info.get("columns") or []:
        name = _col_name(col)
        if name:
            out.append(name)
    return out


def _key_is_declared(table_info: Mapping[str, Any] | None, key_columns: Sequence[str]) -> bool:
    desired = {_norm(c) for c in key_columns}
    for key_set in _declared_key_sets(table_info):
        if {_norm(c) for c in key_set} == desired:
            return True
    return False


# ---------------------------------------------------------------------------
# Operation / lineage helpers
# ---------------------------------------------------------------------------


def _op_database(op: Mapping[str, Any]) -> Any:
    return op.get("target_database") or op.get("database")


def _op_table(op: Mapping[str, Any]) -> Any:
    return op.get("table")


def _op_touches_table(op: Mapping[str, Any], database: str, table: str) -> bool:
    if not isinstance(op, Mapping):
        return False
    op_db = _op_database(op)
    op_table = _op_table(op)
    if op_table is not None and _same(op_table, table):
        if op_db is None or _same(op_db, database):
            return True
    for write in op.get("writes") or []:
        if isinstance(write, Mapping) and _same(write.get("table"), table):
            w_db = write.get("database") or op_db
            if w_db is None or _same(w_db, database):
                return True
    for read in op.get("reads") or []:
        if isinstance(read, Mapping) and _same(read.get("table"), table):
            r_db = read.get("database") or op_db
            if r_db is None or _same(r_db, database):
                return True
    return False


def _op_touches_database(op: Mapping[str, Any], database: str) -> bool:
    if not isinstance(op, Mapping):
        return False
    if _same(_op_database(op), database) or _same(op.get("database"), database):
        return True
    for key in ("writes", "reads"):
        for item in op.get(key) or []:
            if isinstance(item, Mapping) and _same(item.get("database"), database):
                return True
    return False


def _migration_order_map(migrations: Sequence[Any]) -> dict[str, int]:
    order: dict[str, int] = {}
    for idx, migration in enumerate(migrations):
        if not isinstance(migration, Mapping):
            continue
        for key in ("id", "migration_id"):
            value = migration.get(key)
            if value:
                order[str(value)] = idx
    return order


def _entry_sort_key(entry: Mapping[str, Any], order_map: Mapping[str, int]) -> tuple[Any, ...]:
    migration_id = entry.get("migration_id")
    midx = order_map.get(str(migration_id), len(order_map) + 1)
    return (
        midx,
        str(entry.get("path") or ""),
        _safe_int(entry.get("statement_ordinal"), 0),
        _safe_int(entry.get("operation_ordinal"), 0),
        _safe_int(entry.get("sequence"), 0),
        str(entry.get("operation_id") or ""),
        str(entry.get("column") or ""),
        str(entry.get("event_type") or entry.get("event") or ""),
    )


def _op_sort_key(op: Mapping[str, Any], order_map: Mapping[str, int]) -> tuple[Any, ...]:
    migration_id = op.get("migration_id")
    midx = order_map.get(str(migration_id), len(order_map) + 1)
    return (
        midx,
        str(op.get("path") or ""),
        _safe_int(op.get("statement_ordinal"), 0),
        _safe_int(op.get("operation_ordinal"), 0),
        str(op.get("id") or ""),
    )


def _value_matches(value: Any, text: str) -> bool:
    if isinstance(value, Mapping):
        kind = value.get("kind")
        if kind == "null":
            return text.upper() in ("NULL", "\\N", "")
        if kind == "default":
            return text.upper() == "DEFAULT"
        for field in ("value", "raw"):
            candidate = value.get(field)
            if candidate is not None and str(candidate) == text:
                return True
        return False
    if isinstance(value, bool):
        return str(value).lower() == text.lower()
    return str(value) == text


def _enrich_entry(entry: Mapping[str, Any], op: Mapping[str, Any] | None) -> dict[str, Any]:
    out = dict(entry)
    if isinstance(op, Mapping):
        if not out.get("database"):
            out["database"] = _op_database(op)
        if not out.get("table"):
            out["table"] = _op_table(op)
        if not out.get("path") and op.get("path"):
            out["path"] = op.get("path")
        if out.get("statement_ordinal") is None and op.get("statement_ordinal") is not None:
            out["statement_ordinal"] = op.get("statement_ordinal")
        if out.get("operation_ordinal") is None and op.get("operation_ordinal") is not None:
            out["operation_ordinal"] = op.get("operation_ordinal")
        if not out.get("source") and op.get("source") is not None:
            out["source"] = op.get("source")
        if not out.get("confidence") and op.get("confidence"):
            out["confidence"] = op.get("confidence")
        if not out.get("evidence") and op.get("confidence"):
            out["evidence"] = op.get("confidence")
    return out


def _derive_entries_from_operations(operations: Sequence[Any]) -> list[dict[str, Any]]:
    """Best-effort fallback when lineage.jsonl was not produced."""
    entries: list[dict[str, Any]] = []
    for op in operations:
        if not isinstance(op, Mapping):
            continue
        if op.get("effective") is False:
            continue
        table = _op_table(op)
        if table is None:
            continue
        db = _op_database(op)
        selector = op.get("selector") if isinstance(op.get("selector"), Mapping) else {}
        sel_type = selector.get("type")
        exact = sel_type in ("exact_single_key", "exact_composite_key")
        key_columns = list(selector.get("key_columns") or [])
        key_values = list(selector.get("key_values") or [])
        scope = "proven_record" if exact else "broad"
        condition = op.get("condition")
        source = op.get("source")
        path = op.get("path")
        migration_id = op.get("migration_id")
        operation_id = op.get("id")
        evidence = op.get("confidence")
        kind = str(op.get("kind") or "")
        common = {
            "database": db,
            "table": table,
            "migration_id": migration_id,
            "operation_id": operation_id,
            "path": path,
            "statement_ordinal": op.get("statement_ordinal"),
            "operation_ordinal": op.get("operation_ordinal"),
            "scope": scope,
            "key_columns": key_columns,
            "key_values": key_values,
            "condition": condition,
            "evidence": evidence,
            "confidence": op.get("confidence"),
            "source": source,
        }
        assignments = op.get("assignments") or []
        if assignments:
            for ordinal, assignment in enumerate(assignments, 1):
                if not isinstance(assignment, Mapping):
                    continue
                column = assignment.get("column") or assignment.get("target_column")
                if column is None:
                    continue
                item = dict(common)
                item.update(
                    {
                        "column": column,
                        "value": assignment.get("value"),
                        "action": "set",
                        "sequence": assignment.get("ordinal", ordinal),
                        "event_type": "update",
                        "table": assignment.get("target_table") or table,
                    }
                )
                entries.append(item)
            continue
        insert = op.get("insert")
        if isinstance(insert, Mapping) and kind in ("insert", "insert_select", "replace"):
            columns = list(insert.get("columns") or [])
            rows = insert.get("rows") or []
            row_maps: list[dict[str, Any]] = []
            for row in rows:
                if isinstance(row, Mapping):
                    row_maps.append(dict(row))
                elif isinstance(row, (list, tuple)):
                    row_maps.append({columns[i]: row[i] for i in range(min(len(columns), len(row)))})
            if not row_maps:
                row_maps = [{}]
            for row_ordinal, row_map in enumerate(row_maps, 1):
                for column in columns:
                    item = dict(common)
                    item.update(
                        {
                            "column": column,
                            "value": row_map.get(column),
                            "action": "insert",
                            "sequence": row_ordinal,
                            "event_type": kind,
                        }
                    )
                    if not exact and not row_map:
                        item["value"] = None
                    entries.append(item)
            if not columns:
                item = dict(common)
                item.update(
                    {
                        "column": None,
                        "value": None,
                        "action": "insert",
                        "sequence": 1,
                        "event_type": kind,
                    }
                )
                entries.append(item)
            continue
        if kind in ("delete", "replace") or op.get("writes"):
            action = "delete" if kind == "delete" else kind or "write"
            item = dict(common)
            item.update(
                {
                    "column": None,
                    "value": None,
                    "action": action,
                    "sequence": 1,
                    "event_type": kind or "write",
                }
            )
            entries.append(item)
    return entries


def _load_lineage_entries(
    cfg: Any,
    manifest: Mapping[str, Any],
    operations: Sequence[Any],
    migrations: Sequence[Any],
) -> tuple[list[dict[str, Any]], bool]:
    path = cfg.generated_dir / "lineage.jsonl"
    declared = _artifact_declared(manifest, "lineage.jsonl")
    present = path.is_file()
    if present:
        try:
            rows = read_jsonl(path)
        except Exception as exc:
            raise CliError(
                "stale_index",
                EXIT_STALE,
                f"malformed index artifact {cfg.generated_rel}/lineage.jsonl: {exc}",
            ) from exc
    else:
        if declared:
            raise CliError(
                "missing_artifact",
                EXIT_STALE,
                f"index artifact missing: {cfg.generated_rel}/lineage.jsonl",
            )
        rows = _derive_entries_from_operations(operations)
    ops_by_id = {
        str(op.get("id")): op for op in operations if isinstance(op, Mapping) and op.get("id") is not None
    }
    enriched: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        op = ops_by_id.get(str(row.get("operation_id"))) if row.get("operation_id") is not None else None
        enriched.append(_enrich_entry(row, op))
    order_map = _migration_order_map(migrations)
    enriched.sort(key=lambda e: _entry_sort_key(e, order_map))
    return enriched, present


def _load_overrides(
    cfg: Any,
    manifest: Mapping[str, Any],
    operations: Sequence[Any],
) -> tuple[list[dict[str, Any]], bool]:
    path = cfg.generated_dir / "overrides.jsonl"
    declared = _artifact_declared(manifest, "overrides.jsonl")
    present = path.is_file()
    if present:
        try:
            rows = read_jsonl(path)
        except Exception as exc:
            raise CliError(
                "stale_index",
                EXIT_STALE,
                f"malformed index artifact {cfg.generated_rel}/overrides.jsonl: {exc}",
            ) from exc
    else:
        if declared:
            raise CliError(
                "missing_artifact",
                EXIT_STALE,
                f"index artifact missing: {cfg.generated_rel}/overrides.jsonl",
            )
        rows = []
    ops_by_id = {
        str(op.get("id")): op for op in operations if isinstance(op, Mapping) and op.get("id") is not None
    }
    out: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        item = dict(row)
        op = None
        for key in (
            "operation_id",
            "later_operation_id",
            "earlier_operation_id",
            "to_operation",
            "from_operation",
            "later_operation",
            "earlier_operation",
        ):
            if item.get(key) is not None and str(item.get(key)) in ops_by_id:
                op = ops_by_id[str(item.get(key))]
                break
        if op is not None:
            item = _enrich_entry(item, op)
        if item.get("operation_id") is None and item.get("later_operation_id") is not None:
            item["operation_id"] = item.get("later_operation_id")
        if item.get("operation_id") is None and item.get("to_operation") is not None:
            item["operation_id"] = item.get("to_operation")
        if not item.get("evidence") and op is not None and op.get("confidence"):
            item["evidence"] = op.get("confidence")
        out.append(item)
    return out, present


def _load_final_assignments(cfg: Any, manifest: Mapping[str, Any]) -> list[Any]:
    filename = "final_assignments.jsonl"
    path = cfg.generated_dir / filename
    declared = _artifact_declared(manifest, filename)
    if not path.is_file():
        if declared:
            raise CliError(
                "missing_artifact",
                EXIT_STALE,
                f"index artifact missing: {cfg.generated_rel}/{filename}",
            )
        return []
    try:
        return read_jsonl(path)
    except Exception as exc:
        raise CliError(
            "stale_index",
            EXIT_STALE,
            f"malformed index artifact {cfg.generated_rel}/{filename}: {exc}",
        ) from exc


def _normalize_final_artifact(
    final_entries: Sequence[Any],
    database: str,
    table: str,
    *,
    key_map: Mapping[str, str] | None = None,
    column: str | None = None,
    exact_entries: Sequence[Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Filter final_assignments.jsonl records and normalize display fields."""
    source_by_op_col: dict[tuple[str, str], Mapping[str, Any]] = {}
    for entry in exact_entries or []:
        op_id = entry.get("operation_id")
        col = entry.get("column")
        if op_id is not None and col is not None:
            source_by_op_col[(str(op_id), _norm(col))] = entry
    out: list[dict[str, Any]] = []
    for raw in final_entries:
        if not isinstance(raw, Mapping):
            continue
        if not _same(raw.get("database"), database) or not _same(raw.get("table"), table):
            continue
        if column is not None and not _same(raw.get("column"), column):
            continue
        if key_map is not None and not _entry_matches_key_map(raw, None, key_map):
            continue
        item = dict(raw)
        if not item.get("migration_id") and item.get("latest_migration_id"):
            item["migration_id"] = item.get("latest_migration_id")
        if not item.get("operation_id") and item.get("latest_operation_id"):
            item["operation_id"] = item.get("latest_operation_id")
        item.setdefault(
            "evidence",
            item.get("confidence") or "static_conditional",
        )
        col = item.get("column")
        op_id = item.get("operation_id")
        if isinstance(op_id, str) and isinstance(col, str):
            origin = source_by_op_col.get((op_id, _norm(col)))
            if origin is not None:
                if not item.get("source") and origin.get("source") is not None:
                    item["source"] = origin.get("source")
                if not item.get("path") and origin.get("path"):
                    item["path"] = origin.get("path")
                if not item.get("confidence") and origin.get("confidence"):
                    item["confidence"] = origin.get("confidence")
        out.append(item)
    out.sort(key=lambda r: str(r.get("column") or "").lower())
    return out


def _is_broad_entry(entry: Mapping[str, Any], op: Mapping[str, Any] | None) -> bool:
    scope = str(entry.get("scope") or "").lower()
    if scope in ("broad", "possible", "possible_broad", "predicate", "range", "all_rows"):
        return True
    if scope in ("proven_record", "exact", "proven"):
        return False
    if entry.get("key_columns") and entry.get("key_values") is not None:
        return False
    if isinstance(op, Mapping):
        selector = op.get("selector") if isinstance(op.get("selector"), Mapping) else {}
        if selector.get("type") in ("exact_single_key", "exact_composite_key"):
            return False
    return True


def _entry_key_data(
    entry: Mapping[str, Any], op: Mapping[str, Any] | None
) -> tuple[list[Any], list[Any]]:
    key_columns = list(entry.get("key_columns") or [])
    key_values = list(entry.get("key_values") or [])
    if (not key_columns or not key_values) and isinstance(op, Mapping):
        selector = op.get("selector") if isinstance(op.get("selector"), Mapping) else {}
        if selector.get("type") in ("exact_single_key", "exact_composite_key"):
            key_columns = list(selector.get("key_columns") or key_columns)
            key_values = list(selector.get("key_values") or key_values)
    return key_columns, key_values


def _entry_matches_key_map(
    entry: Mapping[str, Any], op: Mapping[str, Any] | None, key_map: Mapping[str, str]
) -> bool:
    key_columns, key_values = _entry_key_data(entry, op)
    if not key_columns or len(key_columns) != len(key_values):
        return False
    if len(key_columns) != len(key_map):
        return False
    entry_map: dict[str, Any] = {}
    for col, val in zip(key_columns, key_values):
        entry_map[_norm(col)] = val
    if set(entry_map.keys()) != {_norm(c) for c in key_map.keys()}:
        return False
    for col, wanted in key_map.items():
        value = entry_map.get(_norm(col))
        if not _value_matches(value, str(wanted)):
            return False
    return True


def _compute_final_assignments(
    entries: Sequence[Mapping[str, Any]], *, column: str | None = None
) -> list[dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for entry in entries:
        col = entry.get("column")
        if col is None:
            continue
        if column is not None and not _same(col, column):
            continue
        latest[_norm(col)] = dict(entry)
    result: list[dict[str, Any]] = []
    for col_norm in sorted(latest.keys()):
        entry = latest[col_norm]
        evidence = entry.get("evidence") or entry.get("confidence") or "static_conditional"
        result.append(
            {
                "column": entry.get("column"),
                "value": entry.get("value"),
                "action": entry.get("action"),
                "event_type": entry.get("event_type"),
                "migration_id": entry.get("migration_id"),
                "operation_id": entry.get("operation_id"),
                "evidence": evidence,
                "confidence": entry.get("confidence"),
                "condition": entry.get("condition"),
                "path": entry.get("path"),
                "source": entry.get("source"),
                "key_columns": entry.get("key_columns") or [],
                "key_values": entry.get("key_values") or [],
                "notes": "latest known static write; not a runtime-observed value unless evidence is runtime_observed",
            }
        )
    return result


def _verified_effective_value(exact_entries: Sequence[Mapping[str, Any]], column: str | None) -> dict[str, Any]:
    runtime: Mapping[str, Any] | None = None
    for entry in exact_entries:
        if column is not None and not _same(entry.get("column"), column):
            continue
        if str(entry.get("evidence") or "") == "runtime_observed":
            runtime = entry
    if runtime is not None:
        return {
            "known": True,
            "value": runtime.get("value"),
            "column": runtime.get("column"),
            "evidence": "runtime_observed",
            "migration_id": runtime.get("migration_id"),
            "operation_id": runtime.get("operation_id"),
            "note": "runtime observed evidence is present in the index",
        }
    return {
        "known": False,
        "value": None,
        "column": column,
        "evidence": "unobserved",
        "note": "static index only: runtime effective database value has not been observed",
    }


def _truncated_operation(op: Mapping[str, Any]) -> bool:
    insert = op.get("insert")
    if isinstance(insert, Mapping):
        if insert.get("rows_truncated") is True:
            return True
        row_count = insert.get("row_count")
        rows = insert.get("rows")
        if isinstance(row_count, int) and isinstance(rows, (list, tuple)) and len(rows) < row_count:
            return True
    selector = op.get("selector")
    if isinstance(selector, Mapping):
        if selector.get("truncated") is True:
            return True
    for flag in op.get("flags") or []:
        if "truncat" in str(flag).lower():
            return True
    return False


def _is_unresolved_operation(op: Mapping[str, Any]) -> bool:
    if str(op.get("kind") or "") == "unresolved":
        return True
    if str(op.get("parse_status") or "") == "unresolved":
        return True
    for flag in op.get("flags") or []:
        if "unresolved" in str(flag).lower() or "dynamic_sql" in str(flag).lower():
            return True
    return False


def _table_coverage_gaps(
    database: str,
    table: str,
    table_ops: Sequence[Mapping[str, Any]],
    catalog: Mapping[str, Any] | None,
    *,
    key_columns: Sequence[str] | None = None,
    column: str | None = None,
    lineage_present: bool = True,
) -> list[dict[str, str]]:
    gaps: list[dict[str, str]] = []
    seen: set[str] = set()

    def add(code: str, message: str) -> None:
        if code not in seen:
            seen.add(code)
            gaps.append({"code": code, "message": message})

    if catalog is None:
        add("schema_catalog_missing", "schema catalog is unavailable; key/column completeness cannot be verified")
    else:
        info = _find_table(catalog, database, table)
        if info is None:
            add("schema_table_missing", f"schema metadata for {database}.{table} is missing")
        else:
            if key_columns is not None:
                if not key_columns:
                    add("key_missing", "no record key was supplied")
                elif not _key_is_declared(info, key_columns):
                    add(
                        "key_not_declared",
                        "requested key columns "
                        + ",".join(key_columns)
                        + f" are not a declared primary or unique key for {database}.{table}",
                    )
            if column is not None:
                names = {_norm(c) for c in _table_columns(info)}
                if names and _norm(column) not in names:
                    add(
                        "column_not_declared",
                        f"column {column!r} is not declared for {database}.{table} in the schema catalog",
                    )
    unresolved = sum(1 for op in table_ops if _is_unresolved_operation(op))
    if unresolved:
        add(
            "unresolved_operations",
            f"{unresolved} unresolved operation(s) for {database}.{table}; indexed writes may be missing",
        )
    partial = sum(
        1
        for op in table_ops
        if not _is_unresolved_operation(op) and str(op.get("parse_status") or "") == "partial"
    )
    if partial:
        add(
            "partial_operations",
            f"{partial} partially parsed operation(s) for {database}.{table}; details may be incomplete",
        )
    truncated = sum(1 for op in table_ops if _truncated_operation(op))
    if truncated:
        add(
            "truncated_rows",
            f"{truncated} operation(s) for {database}.{table} have truncated rows/IN lists; some keys may be omitted",
        )
    if not lineage_present:
        add(
            "lineage_artifact_missing",
            "lineage.jsonl is not present; record writes were derived from operations and may be incomplete",
        )
    return gaps


def _relevant_dependencies(
    dependencies: Sequence[Any],
    database: str,
    table: str,
    op_ids: set[str],
    key_map: Mapping[str, str],
    columns: set[str],
    *,
    limit: int = 100,
) -> tuple[list[dict[str, Any]], int]:
    out: list[dict[str, Any]] = []
    for dep in dependencies:
        if not isinstance(dep, Mapping):
            continue
        dep_db = dep.get("database")
        dep_table = dep.get("table")
        if dep_db is not None and dep_db != "" and not _same(dep_db, database):
            continue
        if dep_table is not None and dep_table != "" and not _same(dep_table, table):
            continue
        from_op = str(dep.get("from_operation") or "")
        to_op = str(dep.get("to_operation") or "")
        include = from_op in op_ids or to_op in op_ids
        if not include and dep_table and _same(dep_table, table):
            selector = dep.get("selector")
            if isinstance(selector, Mapping) and key_map:
                sel_cols = list(selector.get("key_columns") or [])
                sel_vals = list(selector.get("key_values") or [])
                if (
                    len(sel_cols) == len(sel_vals) == len(key_map)
                    and {_norm(c) for c in sel_cols} == {_norm(c) for c in key_map}
                ):
                    include = all(
                        _value_matches(sel_vals[i], str(key_map[sel_cols[i]]))
                        for i in range(len(sel_cols))
                        if sel_cols[i] in key_map
                    )
            if not include and key_map and len(selector or {}) == 0 and not columns:
                include = False
            if not include and columns:
                dep_cols = {_norm(c) for c in dep.get("columns") or []}
                if dep_cols & {_norm(c) for c in columns}:
                    include = True
        if include:
            out.append(dict(dep))
    out.sort(key=lambda d: (str(d.get("id") or ""), str(d.get("type") or "")))
    total = len(out)
    return out[:limit], total


def _parse_key_values(raw_values: Sequence[str] | None, *, required: bool = True) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for raw in raw_values or []:
        text = str(raw)
        if "=" not in text:
            raise CliError(
                "invalid_key_syntax",
                EXIT_INVALID,
                f"invalid --key {text!r}: expected COLUMN=VALUE",
            )
        column, value = text.split("=", 1)
        column = column.strip()
        if not column:
            raise CliError(
                "invalid_key_syntax",
                EXIT_INVALID,
                f"invalid --key {text!r}: column name must not be empty",
            )
        if any(ch.isspace() for ch in column):
            raise CliError(
                "invalid_key_syntax",
                EXIT_INVALID,
                f"invalid --key {text!r}: column name must not contain whitespace",
            )
        pairs.append((column, value))
    if required and not pairs:
        raise CliError("invalid_key_syntax", EXIT_INVALID, "at least one --key COLUMN=VALUE is required")
    seen: dict[str, str] = {}
    for column, value in pairs:
        key = _norm(column)
        if key in seen and seen[key] != value:
            raise CliError(
                "invalid_key_syntax",
                EXIT_INVALID,
                f"conflicting values supplied for key column {column!r}",
            )
        seen[key] = value
    return pairs


def _nonempty(value: Any, name: str) -> str:
    text = "" if value is None else str(value).strip()
    if not text:
        raise CliError("invalid_argument", EXIT_INVALID, f"{name} must not be empty")
    return text


def _resolve_input_path(cfg: Any, raw: str) -> Path:
    path = Path(raw)
    if path.is_absolute():
        return path
    cwd_path = (Path.cwd() / path)
    if cwd_path.exists():
        return cwd_path
    repo_path = cfg.repo_root / path
    if repo_path.exists():
        return repo_path
    return cwd_path


def _load_expected_differences(cfg: Any, raw: str | None) -> Any:
    if raw is None:
        return None
    path = _resolve_input_path(cfg, raw)
    if not path.is_file():
        raise CliError("invalid_argument", EXIT_INVALID, f"expected-differences file not found: {raw}")
    try:
        data = read_json(path)
    except Exception as exc:
        raise CliError(
            "invalid_argument",
            EXIT_INVALID,
            f"cannot parse expected-differences JSON {raw}: {exc}",
        ) from exc
    if not isinstance(data, (list, dict)):
        raise CliError(
            "invalid_argument",
            EXIT_INVALID,
            "expected-differences must be a JSON array or object",
        )
    return data


def _validate_output_path(cfg: Any, raw: str) -> Path:
    path = Path(raw)
    resolved = (path if path.is_absolute() else Path.cwd() / path).resolve()
    try:
        resolved.relative_to(cfg.migrations_dir.resolve())
        raise CliError(
            "scope_violation",
            EXIT_BLOCKED,
            f"refusing to write output inside active migrations directory: {raw}",
        )
    except ValueError:
        pass
    for part in resolved.parts:
        if part.lower() in EXCLUDED_DIR_NAMES:
            raise CliError(
                "scope_violation",
                EXIT_BLOCKED,
                f"refusing to write output inside excluded directory: {raw}",
            )
    return resolved


# ---------------------------------------------------------------------------
# Result exit mapping / small formatters
# ---------------------------------------------------------------------------


def _apply_exit(result: Any) -> int:
    if not isinstance(result, Mapping):
        return EXIT_OK if result else EXIT_CHECK_FAILED
    exit_code = result.get("exit_code")
    if isinstance(exit_code, int) and not isinstance(exit_code, bool) and 0 <= exit_code <= 5:
        return exit_code
    status = str(result.get("status") or result.get("result") or "").lower()
    if result.get("unavailable") is True or status == "unavailable":
        return EXIT_UNAVAILABLE
    if result.get("blocked") is True or status in ("blocked", "refused", "rejected"):
        return EXIT_BLOCKED
    if result.get("ok") is True or result.get("committed") is True:
        return EXIT_OK
    if result.get("ok") is False or status in ("aborted", "failed", "error", "verification_failed"):
        return EXIT_CHECK_FAILED
    if status in ("committed", "applied", "recovered", "rolled_back", "ok", "success"):
        return EXIT_OK
    return EXIT_OK


def _verification_exit(result: Any) -> int:
    if not isinstance(result, Mapping):
        return EXIT_OK if result else EXIT_CHECK_FAILED
    exit_code = result.get("exit_code")
    if isinstance(exit_code, int) and not isinstance(exit_code, bool) and 0 <= exit_code <= 5:
        return exit_code
    status = str(result.get("status") or "").lower()
    if result.get("unavailable") is True or "unavailable" in status or result.get("error_code") == "unavailable":
        return EXIT_UNAVAILABLE
    if result.get("blocked") is True or result.get("refused") is True or status in ("blocked", "refused", "rejected", "preflight_failed"):
        return EXIT_BLOCKED
    if result.get("verified") is True:
        return EXIT_OK
    if result.get("verified") is False:
        return EXIT_CHECK_FAILED
    if result.get("ok") is True or status in ("ok", "verified", "passed"):
        return EXIT_OK
    if result.get("ok") is False or status in ("failed", "error"):
        return EXIT_CHECK_FAILED
    return EXIT_OK


def _summarize_mapping(data: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in sorted(data.keys()):
        value = data[key]
        if isinstance(value, bool) or value is None or isinstance(value, (int, float)):
            out[str(key)] = value
        elif isinstance(value, str):
            out[str(key)] = reporting.truncate_text(value, 300)
        elif isinstance(value, (list, tuple)):
            if len(value) <= 5 and all(isinstance(v, (str, int, float, bool)) for v in value):
                out[str(key)] = ", ".join(str(v) for v in value)
            else:
                out[str(key)] = f"[{len(value)} items]"
        elif isinstance(value, Mapping):
            out[str(key)] = reporting.truncate_text(canonical_json(value), 240)
        else:
            out[str(key)] = reporting.truncate_text(str(value), 240)
    return out


def _human_result(result: Any, title: str) -> str:
    lines = [f"{title}:"]
    if isinstance(result, Mapping):
        if result:
            lines.append(reporting.format_kv(_summarize_mapping(result), indent=2))
        else:
            lines.append("  (empty result)")
    elif result is None:
        lines.append("  (no result)")
    else:
        lines.append("  " + reporting.truncate_text(str(result), 500))
    return "\n".join(lines)


def _human_verification(
    result: Any,
    *,
    mode: str,
    plan_id: str | None = None,
    profile: str | None = None,
) -> str:
    lines = [f"Verification mode: {mode}"]
    if plan_id:
        lines.append(f"Plan: {plan_id}")
    if profile:
        lines.append(f"Profile: {profile}")
    if not isinstance(result, Mapping):
        lines.append(f"Status: {'verified' if result else 'failed'}")
        return "\n".join(lines)
    verified = result.get("verified")
    if result.get("unavailable") is True:
        status = "unavailable"
    elif verified is True:
        status = "verified"
    elif verified is False:
        status = "failed/not verified"
    else:
        status = str(result.get("status") or "unknown")
    lines.append(f"Status: {status}")
    if result.get("verification_kind"):
        lines.append(f"Verification kind: {result.get('verification_kind')}")
    if "runtime_verified" in result:
        lines.append(f"Runtime verified: {'yes' if result.get('runtime_verified') else 'no'}")
    if result.get("verification_kind") == "fixture-synthetic" or result.get("runtime_verified") is False:
        lines.append("Evidence label: fixture-synthetic is NOT MariaDB runtime evidence")
    for key in ("verification_digest", "plan_digest", "generated_at", "profile_fingerprint"):
        if result.get(key):
            lines.append(f"{key}: {result.get(key)}")
    if result.get("evidence_path"):
        lines.append(f"Evidence: {result.get('evidence_path')}")
    elif result.get("verification_digest"):
        lines.append("Evidence file: state/verifications/<plan_digest>.json")
    mismatches = result.get("mismatches") or []
    lines.append(f"Mismatches: {len(mismatches) if isinstance(mismatches, (list, tuple)) else mismatches}")
    if isinstance(mismatches, list):
        for mismatch in mismatches[:20]:
            if isinstance(mismatch, Mapping):
                summary = canonical_json(mismatch)
            else:
                summary = str(mismatch)
            lines.append("  - " + reporting.truncate_text(summary, 300))
        if len(mismatches) > 20:
            lines.append(f"  ... {len(mismatches) - 20} more mismatch(es)")
    errors = result.get("errors") or []
    if isinstance(errors, list) and errors:
        lines.append(f"Errors: {len(errors)}")
        for err in errors[:20]:
            text = canonical_json(err) if isinstance(err, Mapping) else str(err)
            lines.append("  - " + reporting.truncate_text(text, 300))
        if len(errors) > 20:
            lines.append(f"  ... {len(errors) - 20} more error(s)")
    warnings = result.get("warnings") or []
    if isinstance(warnings, list) and warnings:
        lines.append(f"Warnings: {len(warnings)}")
        for warning in warnings[:10]:
            text = canonical_json(warning) if isinstance(warning, Mapping) else str(warning)
            lines.append("  - " + reporting.truncate_text(text, 300))
    for key in ("message", "error", "reason"):
        if result.get(key):
            lines.append(f"{key}: {reporting.truncate_text(str(result.get(key)), 400)}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Command handlers
# ---------------------------------------------------------------------------


def _display_relpath(cfg: Any, raw: Any) -> Any:
    if not isinstance(raw, str) or not raw:
        return raw
    candidate = Path(raw)
    if not candidate.is_absolute():
        return raw
    try:
        return candidate.resolve(strict=False).relative_to(cfg.repo_root.resolve(strict=False)).as_posix()
    except (ValueError, OSError):
        return candidate.name


def _sanitize_verification_result(cfg: Any, result: Any) -> Any:
    if not isinstance(result, Mapping):
        return result
    out = dict(result)
    if "evidence_path" in out:
        out["evidence_path"] = _display_relpath(cfg, out.get("evidence_path"))
    evidence = out.get("evidence")
    if isinstance(evidence, Mapping):
        ev = dict(evidence)
        if "evidence_path" in ev:
            ev["evidence_path"] = _display_relpath(cfg, ev.get("evidence_path"))
        out["evidence"] = ev
    return out


def _extract_counts(result: Any) -> dict[str, Any]:
    if isinstance(result, Mapping):
        counts = result.get("counts")
        if isinstance(counts, Mapping):
            return dict(counts)
        manifest = result.get("manifest")
        if isinstance(manifest, Mapping) and isinstance(manifest.get("counts"), Mapping):
            return dict(manifest["counts"])
    return {}


def _cmd_build(args: argparse.Namespace, cfg: Any) -> CommandResult:
    storage = _lazy("storage")
    write_sqlite = not bool(getattr(args, "no_sqlite", False))
    rebuild_schema = bool(getattr(args, "rebuild_schema", False))
    result = storage.build_index(cfg, write_sqlite=write_sqlite, rebuild_schema=rebuild_schema)

    snapshot_info: Any = None
    journal = cfg.history_dir / "history.jsonl"
    if not journal.exists():
        try:
            discovery_mod = _lazy("discovery")
            history_mod = _lazy("history")
            discovery = discovery_mod.discover(cfg)
            history_cls = getattr(history_mod, "History")
            snapshot_info = _call_history_static(history_cls, "ensure_initial_snapshot", cfg, discovery)
            if snapshot_info is None:
                snapshot_info = {"ok": True, "created": False, "note": "no initial snapshot event recorded"}
        except Exception as exc:  # best-effort wiring; index build already succeeded
            snapshot_info = {
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
            }

    counts = _extract_counts(result)
    docs_info = _regenerate_docs_after_mutation(cfg, verify_index=False)
    lines = ["Status: ok", f"Index: {cfg.generated_rel}/manifest.json"]
    if counts:
        lines.append(
            "Counts: "
            + ", ".join(f"{k}={counts[k]}" for k in sorted(counts.keys()))
        )
    lines.append(f"SQLite cache: {'written' if write_sqlite else 'skipped (--no-sqlite)'}")
    lines.append(f"Schema rebuild: {'yes' if rebuild_schema else 'no'}")
    if snapshot_info is not None:
        if isinstance(snapshot_info, Mapping) and snapshot_info.get("ok") is False:
            lines.append(f"Initial history snapshot: warning: {snapshot_info.get('error')}")
        else:
            lines.append("Initial history snapshot: recorded (journal was absent)")
    if isinstance(docs_info, Mapping) and docs_info.get("ok"):
        lines.append(
            f"Documentation catalogue: generated ({docs_info.get('files')} files, "
            f"{docs_info.get('migrations')} migration report(s)) at {docs_info.get('docs_dir')}"
        )
    else:
        lines.append(
            "Documentation catalogue: STALE/warning: "
            + str((docs_info or {}).get("error") if isinstance(docs_info, Mapping) else docs_info)
            + "; run `mi.py docs generate`"
        )
    data = {
        "status": "ok",
        "result": result,
        "counts": counts,
        "no_sqlite": not write_sqlite,
        "rebuild_schema": rebuild_schema,
        "initial_snapshot": snapshot_info,
        "generated": f"{cfg.generated_rel}/manifest.json",
        "docs": docs_info,
    }
    return CommandResult(data, EXIT_OK, "\n".join(lines))


def _call_history_static(history_cls: Any, method_name: str, cfg: Any, *args: Any, **kwargs: Any) -> Any:
    fn = getattr(history_cls, method_name)
    try:
        sig = inspect.signature(fn)
        params = [
            p
            for p in sig.parameters.values()
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        ]
    except (TypeError, ValueError):
        params = []
    if params and params[0].name in ("self",):
        instance = history_cls(cfg)
        return fn(instance, cfg, *args, **kwargs)
    return fn(cfg, *args, **kwargs)


def _cmd_check(args: argparse.Namespace, cfg: Any) -> CommandResult:
    storage = _lazy("storage")
    try:
        result = storage.check_index(cfg)
    except (ConfigError, CliError):
        raise
    except Exception as exc:  # any check failure reports exit 1 without writing
        result = {
            "ok": False,
            "errors": [
                {
                    "code": "check_failed",
                    "message": f"{type(exc).__name__}: {exc}",
                }
            ],
            "warnings": [],
        }
    if not isinstance(result, Mapping):
        result = {"ok": bool(result), "errors": [], "warnings": []}
    data = dict(result)
    ok = bool(data.get("ok"))
    data["ok"] = ok
    errors = list(data.get("errors") or [])
    warnings = list(data.get("warnings") or [])
    data["errors"] = errors
    data["warnings"] = warnings
    lines = [f"Status: {'ok' if ok else 'failed'}", f"Errors: {len(errors)}", f"Warnings: {len(warnings)}"]
    for err in errors:
        lines.append("  ERROR: " + _issue_text(err))
    for warning in warnings:
        if not ok or warning:
            lines.append("  WARN: " + _issue_text(warning))
    return CommandResult(data, EXIT_OK if ok else EXIT_CHECK_FAILED, "\n".join(lines))


def _issue_text(issue: Any) -> str:
    if isinstance(issue, Mapping):
        code = issue.get("code") or issue.get("severity") or "issue"
        message = issue.get("message") or canonical_json(issue)
        path = issue.get("path")
        loc = f" [{path}]" if path else ""
        return f"[{code}]{loc} {message}"
    return str(issue)


def _cmd_stats(args: argparse.Namespace, cfg: Any) -> CommandResult:
    manifest, _ = _ensure_index(cfg)
    counts = manifest.get("counts") if isinstance(manifest.get("counts"), Mapping) else {}
    data = {
        "status": "ok",
        "schema_version": manifest.get("schema_version"),
        "tool_version": manifest.get("tool_version"),
        "parser_version": manifest.get("parser_version"),
        "ordering_policy": manifest.get("ordering_policy"),
        "corpus_digest": manifest.get("corpus_digest"),
        "config_fingerprint": manifest.get("config_fingerprint"),
        "input_fingerprint": manifest.get("input_fingerprint"),
        "counts": dict(counts),
        "streams": manifest.get("streams") or {},
        "scope": manifest.get("scope") or {},
        "artifacts": manifest.get("artifacts") or {},
    }
    lines = ["Status: ok", f"Index: {cfg.generated_rel}/manifest.json"]
    lines.append(f"Corpus digest: {data['corpus_digest']}")
    if counts:
        lines.append("Counts:")
        lines.append(reporting.format_kv({k: counts[k] for k in sorted(counts.keys())}, indent=2))
    streams = data["streams"]
    if isinstance(streams, Mapping) and streams:
        lines.append("Streams:")
        for name in sorted(streams.keys()):
            value = streams[name]
            if isinstance(value, Mapping):
                lines.append(f"  {name}: " + reporting.format_kv(_summarize_mapping(value)).replace("\n", ", "))
            else:
                lines.append(f"  {name}: {value}")
    return CommandResult(data, EXIT_OK, "\n".join(lines))


def _cmd_list(args: argparse.Namespace, cfg: Any) -> CommandResult:
    manifest, _ = _ensure_index(cfg)
    migrations = _load_jsonl_artifact(cfg, manifest, "migrations.jsonl", required=True)
    database = _nonempty(args.database, "--database")
    items = [
        dict(m)
        for m in migrations
        if isinstance(m, Mapping)
        and (_same(m.get("database"), database) or _same(m.get("stream"), database))
    ]
    items.sort(
        key=lambda m: (
            STREAM_ORDER.get(_norm(m.get("database") or m.get("stream")), 99),
            _safe_int(m.get("order_index", m.get("runner_order")), 0),
            str(m.get("native_id") or ""),
            str(m.get("path") or ""),
        )
    )
    page = reporting.paginate(items, limit=getattr(args, "limit", None), offset=getattr(args, "offset", 0))
    public = _public_page(page)
    data = {
        "database": database,
        "counts": {"total": len(items)},
        "pagination": public,
        "migrations": page["items"],
    }
    lines = [f"Migrations for database {database}: {len(items)} total"]
    rows = [
        [
            m.get("path"),
            m.get("native_id"),
            m.get("operation_count"),
            m.get("effective_operation_count"),
            m.get("unresolved_count"),
            m.get("parse_status"),
            m.get("bytes"),
            str(m.get("sha256") or "")[:12],
        ]
        for m in page["items"]
    ]
    if rows:
        lines.append(
            reporting.format_table(
                ["Path", "Native ID", "Ops", "Effective", "Unresolved", "Status", "Bytes", "SHA256"],
                rows,
            )
        )
    else:
        lines.append("No migrations indexed for this database.")
    lines.append(reporting.format_pagination(public))
    return CommandResult(data, EXIT_OK, "\n".join(lines))


def _cmd_table(args: argparse.Namespace, cfg: Any) -> CommandResult:
    manifest, _ = _ensure_index(cfg)
    database = _nonempty(args.database, "--database")
    table = _nonempty(args.table, "--table")
    operations = _load_jsonl_artifact(cfg, manifest, "operations.jsonl", required=True)
    migrations = _load_jsonl_artifact(cfg, manifest, "migrations.jsonl", required=True)
    findings = _load_jsonl_artifact(cfg, manifest, "findings.jsonl")
    dependencies = _load_jsonl_artifact(cfg, manifest, "dependencies.jsonl")
    catalog = _load_schema_catalog(cfg, manifest)
    order_map = _migration_order_map(migrations)

    table_ops = [
        dict(op)
        for op in operations
        if isinstance(op, Mapping) and _op_touches_table(op, database, table)
    ]
    table_ops.sort(key=lambda op: _op_sort_key(op, order_map))
    schema_info = _find_table(catalog, database, table)
    key_sets = _declared_key_sets(schema_info)
    gaps = _table_coverage_gaps(database, table, table_ops, catalog)

    entries, lineage_present = _load_lineage_entries(cfg, manifest, operations, migrations)
    table_entries = [
        e
        for e in entries
        if _same(e.get("database"), database) and _same(e.get("table"), table)
    ]
    # Recompute gaps now that lineage presence is known.
    gaps = _table_coverage_gaps(
        database, table, table_ops, catalog, lineage_present=lineage_present
    )
    table_deps = [
        d
        for d in dependencies
        if isinstance(d, Mapping)
        and (not d.get("database") or _same(d.get("database"), database))
        and (not d.get("table") or _same(d.get("table"), table))
    ]
    table_findings = [
        f
        for f in findings
        if isinstance(f, Mapping)
        and _same(f.get("database"), database)
        and _same(f.get("table"), table)
    ]
    finals = _compute_final_assignments(table_entries)
    effective_count = sum(1 for op in table_ops if op.get("effective") is True)
    unresolved_count = sum(1 for op in table_ops if _is_unresolved_operation(op))
    counts = {
        "operations": len(table_ops),
        "effective_operations": effective_count,
        "writes": sum(1 for op in table_ops if op.get("writes")),
        "reads": sum(1 for op in table_ops if op.get("reads")),
        "unresolved_operations": unresolved_count,
        "lineage_entries": len(table_entries),
        "final_assignments": len(finals),
        "dependencies": len(table_deps),
        "findings": len(table_findings),
    }
    page = reporting.paginate(table_ops, limit=getattr(args, "limit", None), offset=getattr(args, "offset", 0))
    public = _public_page(page)
    data = {
        "database": database,
        "table": table,
        "schema": schema_info,
        "keys": {
            "primary_key": (schema_info or {}).get("primary_key", []) if schema_info else [],
            "unique_keys": (schema_info or {}).get("unique_keys", []) if schema_info else [],
            "declared_key_sets": key_sets,
        },
        "columns": _table_columns(schema_info),
        "counts": counts,
        "coverage": {"complete": not gaps, "gaps": gaps},
        "coverage_gaps": gaps,
        "pagination": public,
        "operations": page["items"],
    }
    lines = [f"Table: {database}.{table}"]
    lines.append(f"Operation count: {counts['operations']} (effective={effective_count}, writes={counts['writes']}, reads={counts['reads']}, unresolved={unresolved_count})")
    if schema_info:
        lines.append("Schema: present")
        if key_sets:
            lines.append("Declared keys: " + "; ".join("(" + ", ".join(ks) + ")" for ks in key_sets))
        else:
            lines.append("Declared keys: none")
        cols = _table_columns(schema_info)
        if cols:
            lines.append(f"Columns ({len(cols)}): " + ", ".join(cols))
    else:
        lines.append("Schema: missing from schema catalog")
    lines.append(
        f"Lineage entries: {counts['lineage_entries']}  Final static assignments: {counts['final_assignments']}  "
        f"Dependencies: {counts['dependencies']}  Findings: {counts['findings']}"
    )
    lines.extend(reporting.format_coverage_gaps(gaps))
    rows = []
    for op in page["items"]:
        source = op.get("source") if isinstance(op.get("source"), Mapping) else {}
        span = reporting.format_span(source, fallback_path=op.get("path"))
        rows.append(
            [
                op.get("migration_id"),
                f"{op.get('statement_ordinal')}.{op.get('operation_ordinal')}",
                op.get("kind"),
                op.get("role"),
                op.get("effective"),
                op.get("parse_status"),
                op.get("confidence"),
                span,
                op.get("id"),
            ]
        )
    if rows:
        lines.append(
            reporting.format_table(
                ["Migration", "Ord", "Kind", "Role", "Effective", "Status", "Confidence", "Span", "Operation"],
                rows,
            )
        )
    else:
        lines.append("No indexed operations touch this table.")
    lines.append(reporting.format_pagination(public))
    return CommandResult(data, EXIT_OK, "\n".join(lines))


def _entry_span(entry: Mapping[str, Any]) -> str:
    source = entry.get("source")
    if not isinstance(source, Mapping):
        source = None
    return reporting.format_span(source, fallback_path=entry.get("path"))


def _entry_table_row(entry: Mapping[str, Any]) -> list[Any]:
    return [
        entry.get("migration_id"),
        entry.get("operation_id"),
        entry.get("column") or "*",
        entry.get("action") or entry.get("event_type") or entry.get("event"),
        reporting.format_value(entry.get("value")),
        entry.get("scope") or "-",
        entry.get("evidence") or entry.get("confidence") or "-",
        entry.get("confidence") or "-",
        _entry_span(entry),
    ]


WRITE_HEADERS = ["Migration", "Operation", "Column", "Action", "Value", "Scope", "Evidence", "Confidence", "Span"]


def _filter_entries_for_column(entry: Mapping[str, Any], column: str | None, *, broad: bool) -> bool:
    if column is None:
        return True
    col = entry.get("column")
    if col is not None:
        return _same(col, column)
    cols = entry.get("columns")
    if isinstance(cols, (list, tuple)) and cols:
        return any(_same(c, column) for c in cols)
    # Whole-row writes on broad selectors may affect any column.
    return broad


def _cmd_record(args: argparse.Namespace, cfg: Any) -> CommandResult:
    manifest, _ = _ensure_index(cfg)
    database = _nonempty(args.database, "--database")
    table = _nonempty(args.table, "--table")
    key_pairs = _parse_key_values(getattr(args, "key", None), required=True)
    key_map = {col: val for col, val in key_pairs}
    column = args.column.strip() if getattr(args, "column", None) is not None else None
    if column is not None and not column:
        raise CliError("invalid_argument", EXIT_INVALID, "--column must not be empty")

    operations = _load_jsonl_artifact(cfg, manifest, "operations.jsonl", required=True)
    migrations = _load_jsonl_artifact(cfg, manifest, "migrations.jsonl", required=True)
    dependencies = _load_jsonl_artifact(cfg, manifest, "dependencies.jsonl")
    final_artifacts = _load_final_assignments(cfg, manifest)
    catalog = _load_schema_catalog(cfg, manifest)
    entries, lineage_present = _load_lineage_entries(cfg, manifest, operations, migrations)
    ops_by_id = {
        str(op.get("id")): op for op in operations if isinstance(op, Mapping) and op.get("id") is not None
    }
    order_map = _migration_order_map(migrations)

    table_ops = [op for op in operations if isinstance(op, Mapping) and _op_touches_table(op, database, table)]
    gaps = _table_coverage_gaps(
        database,
        table,
        table_ops,
        catalog,
        key_columns=[c for c, _ in key_pairs],
        column=column,
        lineage_present=lineage_present,
    )

    exact: list[dict[str, Any]] = []
    broad: list[dict[str, Any]] = []
    for entry in entries:
        if not (_same(entry.get("database"), database) and _same(entry.get("table"), table)):
            continue
        op = ops_by_id.get(str(entry.get("operation_id")) or "")
        is_broad = _is_broad_entry(entry, op)
        if is_broad:
            if not _filter_entries_for_column(entry, column, broad=True):
                continue
            broad.append(entry)
        else:
            if column is not None and not _same(entry.get("column"), column):
                continue
            if _entry_matches_key_map(entry, op, key_map):
                exact.append(entry)
    exact.sort(key=lambda e: _entry_sort_key(e, order_map))
    broad.sort(key=lambda e: _entry_sort_key(e, order_map))

    limit = getattr(args, "limit", None)
    offset = getattr(args, "offset", 0)
    exact_page = reporting.paginate(exact, limit=limit, offset=offset)
    broad_page = reporting.paginate(broad, limit=limit, offset=offset)
    artifact_finals = _normalize_final_artifact(
        final_artifacts,
        database,
        table,
        key_map=key_map,
        column=column,
        exact_entries=exact,
    )
    finals = (
        artifact_finals
        if artifact_finals
        else _compute_final_assignments(exact, column=column)
    )
    verified = _verified_effective_value(exact, column)
    if not verified.get("known"):
        for item in artifact_finals:
            if str(item.get("evidence") or "") == "runtime_observed":
                verified = {
                    "known": True,
                    "value": item.get("value"),
                    "column": item.get("column"),
                    "evidence": "runtime_observed",
                    "migration_id": item.get("migration_id"),
                    "operation_id": item.get("operation_id"),
                    "note": "runtime observed evidence is present in the index",
                }
                break

    involved_ids = {
        str(e.get("operation_id"))
        for e in list(exact) + list(broad)
        if e.get("operation_id") is not None
    }
    columns = {column} if column else {str(e.get("column")) for e in exact if e.get("column")}
    dep_items, dep_total = _relevant_dependencies(
        dependencies, database, table, involved_ids, key_map, columns, limit=cfg.max_display_rows
    )

    # A broad possible match means absence is not proven even without schema/truncation gaps.
    if not exact and broad and not any(g.get("code") == "possible_broad_matches" for g in gaps):
        gaps = list(gaps) + [
            {
                "code": "possible_broad_matches",
                "message": f"{len(broad)} broad selector write(s) may affect this record without proven exact key",
            }
        ]
        gaps.sort(key=lambda g: str(g.get("code") or ""))
    complete = len(gaps) == 0
    if exact:
        status = "matched"
        message = f"{len(exact)} exact write(s) found for this record key"
        if not complete:
            message += "; coverage is incomplete for this table/key"
    elif gaps:
        status = "incomplete_coverage"
        message = "No indexed match; coverage is incomplete for this table/key, so absence cannot be proven"
    else:
        status = "no_indexed_match"
        message = "No indexed write matches this record key (coverage complete for this query)"

    exact_public = _public_page(exact_page)
    broad_public = _public_page(broad_page)
    data = {
        "database": database,
        "table": table,
        "key": key_map,
        "key_columns": [c for c, _ in key_pairs],
        "column": column,
        "result_status": status,
        "message": message,
        "coverage": {"complete": complete, "gaps": gaps},
        "exact_matches": {"items": exact_page["items"], "pagination": exact_public},
        "possible_broad_matches": {"items": broad_page["items"], "pagination": broad_public},
        "pagination": exact_public,
        "final_static_assignments": finals,
        "verified_effective_value": verified,
        "dependencies": {
            "total": dep_total,
            "items": dep_items,
            "truncated": dep_total > len(dep_items),
        },
        "counts": {
            "exact_matches": len(exact),
            "possible_broad_matches": len(broad),
            "final_static_assignments": len(finals),
            "dependencies": dep_total,
        },
    }
    lines = [
        f"Record: {database}.{table} key={canonical_json(key_map)}" + (f" column={column}" if column else ""),
        f"Status: {status}",
        f"Message: {message}",
    ]
    lines.extend(reporting.format_coverage_gaps(gaps))
    lines.append(f"Exact matches: {len(exact)}")
    if exact_page["items"]:
        lines.append(
            reporting.format_table(WRITE_HEADERS, [_entry_table_row(e) for e in exact_page["items"]])
        )
    else:
        lines.append("  (none)")
    lines.append(reporting.format_pagination(exact_public))
    lines.append(
        f"Possible broad matches (separate, not exact proof): {len(broad)}"
    )
    if broad_page["items"]:
        lines.append(
            reporting.format_table(WRITE_HEADERS, [_entry_table_row(e) for e in broad_page["items"]])
        )
    else:
        lines.append("  (none)")
    lines.append(reporting.format_pagination(broad_public))
    if finals:
        lines.append("Final static assignment(s):")
        for item in finals:
            lines.append(
                "  - "
                f"{item.get('column')} = {reporting.format_value(item.get('value'))} "
                f"(action={item.get('action')}, evidence={item.get('evidence')}, "
                f"migration={item.get('migration_id')}, operation={item.get('operation_id')}, "
                f"span={reporting.format_span(item.get('source'), fallback_path=item.get('path'))})"
            )
    else:
        lines.append("Final static assignment(s): none")
    if verified.get("known"):
        lines.append(
            f"Verified effective value: {reporting.format_value(verified.get('value'))} "
            f"(evidence={verified.get('evidence')})"
        )
    else:
        lines.append(
            "Verified effective value: not observed (static index only; "
            "no runtime observation evidence recorded)"
        )
    lines.append(f"Related dependencies: {dep_total}")
    return CommandResult(data, EXIT_OK, "\n".join(lines))


def _cmd_column(args: argparse.Namespace, cfg: Any) -> CommandResult:
    manifest, _ = _ensure_index(cfg)
    database = _nonempty(args.database, "--database")
    table = _nonempty(args.table, "--table")
    column = _nonempty(args.column, "--column")
    operations = _load_jsonl_artifact(cfg, manifest, "operations.jsonl", required=True)
    migrations = _load_jsonl_artifact(cfg, manifest, "migrations.jsonl", required=True)
    final_artifacts = _load_final_assignments(cfg, manifest)
    catalog = _load_schema_catalog(cfg, manifest)
    entries, lineage_present = _load_lineage_entries(cfg, manifest, operations, migrations)
    ops_by_id = {
        str(op.get("id")): op for op in operations if isinstance(op, Mapping) and op.get("id") is not None
    }
    order_map = _migration_order_map(migrations)
    table_ops = [op for op in operations if isinstance(op, Mapping) and _op_touches_table(op, database, table)]
    gaps = _table_coverage_gaps(
        database,
        table,
        table_ops,
        catalog,
        column=column,
        lineage_present=lineage_present,
    )
    exact: list[dict[str, Any]] = []
    broad: list[dict[str, Any]] = []
    for entry in entries:
        if not (_same(entry.get("database"), database) and _same(entry.get("table"), table)):
            continue
        op = ops_by_id.get(str(entry.get("operation_id")) or "")
        is_broad = _is_broad_entry(entry, op)
        if is_broad:
            if _filter_entries_for_column(entry, column, broad=True):
                broad.append(entry)
        else:
            if _same(entry.get("column"), column):
                exact.append(entry)
    exact.sort(key=lambda e: _entry_sort_key(e, order_map))
    broad.sort(key=lambda e: _entry_sort_key(e, order_map))
    limit = getattr(args, "limit", None)
    offset = getattr(args, "offset", 0)
    exact_page = reporting.paginate(exact, limit=limit, offset=offset)
    broad_page = reporting.paginate(broad, limit=limit, offset=offset)

    latest_by_record: dict[str, dict[str, Any]] = {}
    for entry in exact:
        key_columns, key_values = _entry_key_data(entry, ops_by_id.get(str(entry.get("operation_id")) or ""))
        signature = canonical_json([key_columns, key_values]) if key_columns else str(entry.get("key_signature") or "")
        latest_by_record[signature] = dict(entry)
    finals = []
    for signature in sorted(latest_by_record.keys()):
        entry = latest_by_record[signature]
        key_columns, key_values = _entry_key_data(entry, ops_by_id.get(str(entry.get("operation_id")) or ""))
        finals.append(
            {
                "column": entry.get("column"),
                "key_columns": key_columns,
                "key_values": key_values,
                "value": entry.get("value"),
                "action": entry.get("action"),
                "migration_id": entry.get("migration_id"),
                "operation_id": entry.get("operation_id"),
                "evidence": entry.get("evidence") or entry.get("confidence") or "static_conditional",
                "confidence": entry.get("confidence"),
                "source": entry.get("source"),
                "path": entry.get("path"),
                "notes": "latest known static write per record; not runtime observed",
            }
        )
    artifact_finals = _normalize_final_artifact(
        final_artifacts,
        database,
        table,
        column=column,
        exact_entries=exact,
    )
    if artifact_finals:
        finals = artifact_finals
    # Reads of this column (from read records or predicate/condition column lists).
    reads_items: list[dict[str, Any]] = []
    for op in sorted(
        (o for o in operations if isinstance(o, Mapping)),
        key=lambda o: _op_sort_key(o, order_map),
    ):
        if not (_op_touches_database(op, database) or _same(op.get("database"), database)):
            continue
        matched_cols: list[str] = []
        for read in op.get("reads") or []:
            if not isinstance(read, Mapping) or not _same(read.get("table"), table):
                continue
            rcols = read.get("columns")
            if isinstance(rcols, (list, tuple)):
                if any(_same(c, column) for c in rcols):
                    matched_cols.extend(str(c) for c in rcols if _same(c, column))
            elif rcols is None:
                matched_cols.append(column)
        selector = op.get("selector") if isinstance(op.get("selector"), Mapping) else {}
        if _op_touches_table(op, database, table):
            sel_cols = selector.get("columns") if isinstance(selector.get("columns"), (list, tuple)) else []
            if any(_same(c, column) for c in sel_cols):
                matched_cols.append(column)
            where = selector.get("where")
            if isinstance(where, Mapping) and column.lower() in canonical_json(where).lower():
                matched_cols.append(column)
        if matched_cols:
            source = op.get("source") if isinstance(op.get("source"), Mapping) else {}
            reads_items.append(
                {
                    "operation_id": op.get("id"),
                    "migration_id": op.get("migration_id"),
                    "kind": op.get("kind"),
                    "effective": op.get("effective"),
                    "confidence": op.get("confidence"),
                    "evidence": op.get("confidence"),
                    "parse_status": op.get("parse_status"),
                    "source": source,
                    "path": op.get("path"),
                    "columns": sorted(set(matched_cols)),
                }
            )
    reads_page = reporting.paginate(reads_items, limit=limit, offset=offset)
    reads_public = _public_page(reads_page)
    complete = len(gaps) == 0
    if exact:
        status = "matched"
        message = f"{len(exact)} exact write(s) found for column {column}"
        if not complete:
            message += "; coverage is incomplete"
    elif gaps:
        status = "incomplete_coverage"
        message = "No indexed match; coverage is incomplete for this table/column, so absence cannot be proven"
    else:
        status = "no_indexed_match"
        message = f"No indexed write matches column {column} (coverage complete for this query)"
    exact_public = _public_page(exact_page)
    broad_public = _public_page(broad_page)
    data = {
        "database": database,
        "table": table,
        "column": column,
        "result_status": status,
        "message": message,
        "coverage": {"complete": complete, "gaps": gaps},
        "exact_matches": {"items": exact_page["items"], "pagination": exact_public},
        "possible_broad_matches": {"items": broad_page["items"], "pagination": broad_public},
        "reads": {"items": reads_page["items"], "pagination": reads_public},
        "pagination": exact_public,
        "final_static_assignments": finals,
        "counts": {
            "exact_matches": len(exact),
            "possible_broad_matches": len(broad),
            "final_static_assignments": len(finals),
            "reads": len(reads_items),
        },
    }
    lines = [
        f"Column: {database}.{table}.{column}",
        f"Status: {status}",
        f"Message: {message}",
    ]
    lines.extend(reporting.format_coverage_gaps(gaps))
    lines.append(f"Exact writes: {len(exact)}")
    if exact_page["items"]:
        lines.append(
            reporting.format_table(WRITE_HEADERS, [_entry_table_row(e) for e in exact_page["items"]])
        )
    else:
        lines.append("  (none)")
    lines.append(reporting.format_pagination(exact_public))
    lines.append(f"Possible broad matches (separate, not exact proof): {len(broad)}")
    if broad_page["items"]:
        lines.append(
            reporting.format_table(WRITE_HEADERS, [_entry_table_row(e) for e in broad_page["items"]])
        )
    else:
        lines.append("  (none)")
    lines.append(reporting.format_pagination(broad_public))
    if finals:
        lines.append("Final static assignment(s) per record:")
        for item in finals:
            key_text = canonical_json(dict(zip(item["key_columns"], item["key_values"]))) if item["key_columns"] else "?"
            lines.append(
                f"  - key={key_text} {item.get('column')} = {reporting.format_value(item.get('value'))} "
                f"(action={item.get('action')}, evidence={item.get('evidence')}, "
                f"migration={item.get('migration_id')}, operation={item.get('operation_id')})"
            )
    else:
        lines.append("Final static assignment(s): none")
    lines.append(f"Reads of column: {len(reads_items)}")
    if reads_page["items"]:
        lines.append(
            reporting.format_table(
                ["Migration", "Operation", "Kind", "Evidence", "Span"],
                [
                    [
                        r.get("migration_id"),
                        r.get("operation_id"),
                        r.get("kind"),
                        r.get("evidence") or "-",
                        reporting.format_span(r.get("source"), fallback_path=r.get("path")),
                    ]
                    for r in reads_page["items"]
                ],
            )
        )
    else:
        lines.append("  (none)")
    lines.append(reporting.format_pagination(reads_public))
    return CommandResult(data, EXIT_OK, "\n".join(lines))


def _call_query_explain(storage: Any, cfg: Any, operation_id: str) -> Any:
    fn = getattr(storage, "query_explain", None)
    if not callable(fn):
        return None
    try:
        sig = inspect.signature(fn)
        params = [
            p
            for p in sig.parameters.values()
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        ]
    except (TypeError, ValueError):
        params = []
    first = params[0].name.lower() if params else ""
    if first.startswith("cfg") or first in ("config", "config_obj"):
        return fn(cfg, operation_id)
    if len(params) >= 2 and params[1].name.lower() in ("cfg", "config", "config_obj"):
        return fn(operation_id, cfg)
    return fn(operation_id, cfg)


def _read_validated_snippet(
    cfg: Any, relpath: str, source: Mapping[str, Any], *, encoding: str | None = None
) -> tuple[str, bool, int, int]:
    try:
        rel = validate_active_relpath(relpath, cfg.migrations_rel)
    except ScopeError as exc:
        raise CliError("scope_violation", EXIT_BLOCKED, str(exc)) from exc
    path = cfg.repo_root / rel
    try:
        assert_no_symlink_components(path, cfg.repo_root)
    except ScopeError as exc:
        raise CliError("scope_violation", EXIT_BLOCKED, str(exc)) from exc
    if not is_within(path, cfg.migrations_dir):
        raise CliError("scope_violation", EXIT_BLOCKED, f"path escapes active migrations root: {rel}")
    if not path.is_file():
        raise CliError("stale_index", EXIT_STALE, f"active migration file not found: {rel}")
    raw = path.read_bytes()
    enc = encoding or "utf-8"
    try:
        text = raw.decode(enc)
    except (LookupError, UnicodeDecodeError):
        text = raw.decode("utf-8", errors="replace")
    start = _safe_int(source.get("start_offset"), 0)
    end = _safe_int(source.get("end_offset"), start)
    if start < 0:
        start = 0
    if end < start:
        end = start
    snippet = text[start:end]
    clipped = False
    max_chars = 12000
    if len(snippet) > max_chars:
        snippet = snippet[:max_chars]
        clipped = True
    return snippet, clipped, start, end


def _cmd_explain(args: argparse.Namespace, cfg: Any) -> CommandResult:
    manifest, _ = _ensure_index(cfg)
    operation_id = _nonempty(args.operation, "--operation")
    storage = _lazy("storage")
    extra: Any = None
    op: dict[str, Any] | None = None
    migration_encoding = None
    try:
        extra = _call_query_explain(storage, cfg, operation_id)
    except KeyError as exc:
        raise CliError(
            "unknown_operation", EXIT_INVALID, f"unknown operation id: {operation_id}"
        ) from exc
    except (FileNotFoundError, ValueError, OSError):
        extra = None
    if isinstance(extra, Mapping) and isinstance(extra.get("operation"), Mapping):
        # Prefer the indexed operation returned by SQLite/fallback lookup so
        # explain does not load the multi-hundred-MB operations JSONL.
        op = dict(extra["operation"])
        if isinstance(extra.get("encoding"), str) and extra.get("encoding"):
            migration_encoding = extra["encoding"]
    if op is None:
        operations = _load_jsonl_artifact(cfg, manifest, "operations.jsonl", required=True)
        migrations = _load_jsonl_artifact(cfg, manifest, "migrations.jsonl", required=True)
        for item in operations:
            if isinstance(item, Mapping) and str(item.get("id")) == operation_id:
                op = dict(item)
                break
        if op is None:
            raise CliError("unknown_operation", EXIT_INVALID, f"unknown operation id: {operation_id}")
        for migration in migrations:
            if isinstance(migration, Mapping) and str(migration.get("id") or "") == str(op.get("migration_id") or ""):
                migration_encoding = migration.get("encoding")
                break
        if extra is None:
            try:
                extra = _call_query_explain(storage, cfg, operation_id)
            except FileNotFoundError as exc:
                raise CliError("stale_index", EXIT_STALE, f"operation source file missing: {exc}") from exc
            except (ValueError, KeyError, OSError):
                # A missing/corrupt query cache should not prevent the validated read.
                extra = None
    try:
        relpath = validate_active_relpath(str(op.get("path") or ""), cfg.migrations_rel)
    except ScopeError as exc:
        raise CliError("scope_violation", EXIT_BLOCKED, str(exc)) from exc
    source = op.get("source") if isinstance(op.get("source"), Mapping) else {}
    if isinstance(extra, Mapping):
        extra_path = extra.get("path")
        if extra_path:
            try:
                extra_rel = validate_active_relpath(str(extra_path), cfg.migrations_rel)
            except ScopeError as exc:
                raise CliError("scope_violation", EXIT_BLOCKED, str(exc)) from exc
            if extra_rel != relpath:
                relpath = extra_rel
    snippet, clipped, start, end = _read_validated_snippet(
        cfg, relpath, source, encoding=migration_encoding
    )
    if not snippet and op.get("raw_excerpt"):
        snippet = str(op.get("raw_excerpt"))
    data: dict[str, Any] = {}
    if isinstance(extra, Mapping):
        for key, value in extra.items():
            if "abs_path" in str(key) or str(key) in ("absolute_path",):
                continue
            if str(key) in ("raw_source", "snippet") and isinstance(value, str) and len(value) > 12000:
                value = value[:12000]
            data[str(key)] = value
    data.update(
        {
            "operation_id": operation_id,
            "operation": op,
            "path": relpath,
            "span": {
                "path": relpath,
                "start_line": source.get("start_line"),
                "end_line": source.get("end_line"),
                "start_offset": source.get("start_offset", start),
                "end_offset": source.get("end_offset", end),
                "statement_sha256": source.get("statement_sha256"),
            },
            "evidence": op.get("confidence"),
            "confidence": op.get("confidence"),
            "parse_status": op.get("parse_status"),
            "kind": op.get("kind"),
            "database": _op_database(op),
            "table": op.get("table"),
            "migration_id": op.get("migration_id"),
            "condition": op.get("condition"),
            "diagnostics": op.get("diagnostics") or [],
            "sql_snippet": snippet,
            "source_snippet": snippet,
            "snippet": snippet,
            "snippet_truncated": clipped,
        }
    )
    lines = [
        f"Operation: {operation_id}",
        f"Migration: {op.get('migration_id')}  Database: {_op_database(op)}  Table: {op.get('table')}",
        f"Kind: {op.get('kind')}  Role: {op.get('role')}  Effective: {'yes' if op.get('effective') else 'no'}",
        f"Evidence: {op.get('confidence')}  Parse status: {op.get('parse_status')}",
        "Path: " + relpath,
        "Span: lines "
        f"{source.get('start_line')}-{source.get('end_line')} "
        f"(offsets {source.get('start_offset')}-{source.get('end_offset')})",
    ]
    if source.get("statement_sha256"):
        lines.append(f"Statement SHA256: {source.get('statement_sha256')}")
    if op.get("selector"):
        lines.append("Selector: " + reporting.truncate_text(canonical_json(op.get("selector")), 300))
    if op.get("condition"):
        lines.append(f"Condition: {canonical_json(op.get('condition'))}")
    lines.append("SQL snippet:")
    for snippet_line in snippet.splitlines() or [""]:
        lines.append("  " + snippet_line)
    if clipped:
        lines.append("  ... (snippet truncated)")
    for diag in op.get("diagnostics") or []:
        lines.append("Diagnostic: " + _issue_text(diag))
    return CommandResult(data, EXIT_OK, "\n".join(lines))


def _cmd_overrides(args: argparse.Namespace, cfg: Any) -> CommandResult:
    manifest, _ = _ensure_index(cfg)
    database = _nonempty(args.database, "--database")
    operations = _load_jsonl_artifact(cfg, manifest, "operations.jsonl", required=True)
    overrides, present = _load_overrides(cfg, manifest, operations)
    ops_by_id = {
        str(op.get("id")): op for op in operations if isinstance(op, Mapping) and op.get("id") is not None
    }
    filtered: list[dict[str, Any]] = []
    for item in overrides:
        if item.get("database") and not _same(item.get("database"), database):
            continue
        if not item.get("database"):
            op = ops_by_id.get(str(item.get("operation_id") or ""))
            if op is not None:
                if not _op_touches_database(op, database):
                    continue
                item = _enrich_entry(item, op)
            else:
                continue
        filtered.append(item)

    def sort_key(item: Mapping[str, Any]) -> tuple[Any, ...]:
        return (
            str(item.get("table") or ""),
            canonical_json(item.get("key_columns") or []),
            canonical_json(item.get("key_values") or []),
            str(item.get("kind") or item.get("type") or ""),
            str(item.get("id") or ""),
        )

    filtered.sort(key=sort_key)
    page = reporting.paginate(filtered, limit=getattr(args, "limit", None), offset=getattr(args, "offset", 0))
    public = _public_page(page)
    by_kind: dict[str, int] = {}
    for item in filtered:
        kind = str(item.get("kind") or item.get("type") or "unknown")
        by_kind[kind] = by_kind.get(kind, 0) + 1
    data = {
        "database": database,
        "available": present,
        "counts": {"total": len(filtered), "by_kind": by_kind},
        "pagination": public,
        "overrides": page["items"],
    }
    lines = [f"Overrides for database {database}: {len(filtered)} total"]
    if not present:
        lines.append("Note: overrides.jsonl artifact was not produced by the index.")
    if by_kind:
        lines.append("Kinds: " + ", ".join(f"{k}={by_kind[k]}" for k in sorted(by_kind.keys())))
    rows = []
    for item in page["items"]:
        rows.append(
            [
                item.get("kind") or item.get("type"),
                item.get("table"),
                canonical_json(item.get("key_values") or []),
                item.get("column") or "*",
                item.get("migration_id") or item.get("from_migration"),
                item.get("evidence") or item.get("confidence") or "-",
                _entry_span(item),
            ]
        )
    if rows:
        lines.append(
            reporting.format_table(
                ["Kind", "Table", "Key", "Column", "Migration", "Evidence", "Span"], rows, max_col_width=60
            )
        )
    else:
        lines.append("No overrides recorded for this database.")
    lines.append(reporting.format_pagination(public))
    return CommandResult(data, EXIT_OK, "\n".join(lines))


def _cmd_conflicts(args: argparse.Namespace, cfg: Any) -> CommandResult:
    manifest, _ = _ensure_index(cfg)
    findings = _load_jsonl_artifact(cfg, manifest, "findings.jsonl", required=True)
    severity = getattr(args, "severity", None)
    database = getattr(args, "database", None)
    if database is not None:
        database = _nonempty(database, "--database")
    items: list[dict[str, Any]] = []
    for finding in findings:
        if not isinstance(finding, Mapping):
            continue
        if severity and not _same(finding.get("severity"), severity):
            continue
        if database is not None and not _same(finding.get("database"), database):
            continue
        items.append(dict(finding))
    items.sort(
        key=lambda f: (
            reporting.SEVERITY_ORDER.get(_norm(f.get("severity")), 99),
            str(f.get("id") or ""),
        )
    )
    by_severity: dict[str, int] = {}
    suppressed_count = 0
    for item in items:
        sev = str(item.get("severity") or "unknown")
        by_severity[sev] = by_severity.get(sev, 0) + 1
        if item.get("suppressed") is True:
            suppressed_count += 1
    page = reporting.paginate(items, limit=getattr(args, "limit", None), offset=getattr(args, "offset", 0))
    public = _public_page(page)
    data = {
        "severity": severity,
        "database": database,
        "counts": {
            "total": len(items),
            "by_severity": by_severity,
            "suppressed": suppressed_count,
            "visible": len(items),
        },
        "pagination": public,
        "findings": page["items"],
    }
    lines = [
        f"Findings: {len(items)} total"
        + (f" (severity={severity})" if severity else "")
        + (f" (database={database})" if database else ""),
        "Severities: " + (", ".join(f"{k}={by_severity[k]}" for k in sorted(by_severity.keys())) or "none"),
        f"Suppressed: {suppressed_count} (suppressed findings remain visible with suppressed=true)",
    ]
    rows = []
    for item in page["items"]:
        locs = item.get("source_locations") or []
        first_span = ""
        if isinstance(locs, (list, tuple)) and locs:
            first_span = reporting.format_span(locs[0]) if isinstance(locs[0], Mapping) else str(locs[0])
        elif isinstance(locs, Mapping):
            first_span = reporting.format_span(locs)
        rows.append(
            [
                item.get("id"),
                item.get("severity"),
                "yes" if item.get("suppressed") is True else "no",
                item.get("category"),
                item.get("database"),
                item.get("table"),
                item.get("title"),
                first_span,
            ]
        )
    if rows:
        lines.append(
            reporting.format_table(
                ["ID", "Severity", "Suppressed", "Category", "Database", "Table", "Title", "Span"],
                rows,
                max_col_width=55,
            )
        )
    else:
        lines.append("No conflicts/findings matched.")
    lines.append(reporting.format_pagination(public))
    return CommandResult(data, EXIT_OK, "\n".join(lines))


def _cmd_dependencies(args: argparse.Namespace, cfg: Any) -> CommandResult:
    manifest, _ = _ensure_index(cfg)
    requested = _nonempty(args.migration, "--migration")
    migrations = _load_jsonl_artifact(cfg, manifest, "migrations.jsonl", required=True)
    canonical_id: str | None = None
    migration_summary: dict[str, Any] | None = None
    native_matches: list[tuple[str, Mapping[str, Any]]] = []
    for migration in migrations:
        if not isinstance(migration, Mapping):
            continue
        mid = str(migration.get("id") or migration.get("migration_id") or "")
        if mid == requested:
            canonical_id = mid
            migration_summary = dict(migration)
            break
        if str(migration.get("native_id") or "") == requested:
            native_matches.append((mid, migration))
    if canonical_id is None:
        if len(native_matches) == 1:
            canonical_id, migration_summary = native_matches[0][0], dict(native_matches[0][1])
        elif len(native_matches) > 1:
            options = ", ".join(sorted(mid for mid, _ in native_matches))
            raise CliError(
                "ambiguous_migration_id",
                EXIT_INVALID,
                f"native migration id {requested!r} exists in multiple streams: {options}; pass the full migration id",
            )
        else:
            raise CliError("unknown_migration", EXIT_INVALID, f"unknown migration id: {requested}")
    migrations_ids = {canonical_id, requested}

    dependencies = _load_jsonl_artifact(cfg, manifest, "dependencies.jsonl")
    operations = _load_jsonl_artifact(cfg, manifest, "operations.jsonl", required=True)
    ops_by_id = {
        str(op.get("id")): op for op in operations if isinstance(op, Mapping) and op.get("id") is not None
    }
    items: list[dict[str, Any]] = []
    for dep in dependencies:
        if not isinstance(dep, Mapping):
            continue
        from_mig = str(dep.get("from_migration") or "")
        to_mig = str(dep.get("to_migration") or "")
        if from_mig not in migrations_ids and to_mig not in migrations_ids:
            continue
        item = dict(dep)
        from_op = ops_by_id.get(str(dep.get("from_operation") or ""))
        to_op = ops_by_id.get(str(dep.get("to_operation") or ""))
        if from_op is not None:
            item["from_source"] = from_op.get("source")
            item["from_path"] = from_op.get("path")
        if to_op is not None:
            item["to_source"] = to_op.get("source")
            item["to_path"] = to_op.get("path")
        items.append(item)
    items.sort(
        key=lambda d: (
            str(d.get("id") or ""),
            str(d.get("type") or ""),
            str(d.get("from_operation") or ""),
            str(d.get("to_operation") or ""),
        )
    )
    page = reporting.paginate(items, limit=getattr(args, "limit", None), offset=getattr(args, "offset", 0))
    public = _public_page(page)
    by_type: dict[str, int] = {}
    for item in items:
        typ = str(item.get("type") or "unknown")
        by_type[typ] = by_type.get(typ, 0) + 1
    data = {
        "migration_id": canonical_id,
        "migration": migration_summary,
        "counts": {"total": len(items), "by_type": by_type},
        "pagination": public,
        "dependencies": page["items"],
    }
    lines = [
        f"Dependencies for migration {canonical_id}: {len(items)} total",
    ]
    if migration_summary:
        lines.append(f"Path: {migration_summary.get('path')}")
    if by_type:
        lines.append("Types: " + ", ".join(f"{k}={by_type[k]}" for k in sorted(by_type.keys())))
    rows = []
    for dep in page["items"]:
        source = dep.get("from_source") if isinstance(dep.get("from_source"), Mapping) else None
        fallback = dep.get("from_path")
        if dep.get("from_migration") not in migrations_ids and isinstance(dep.get("to_source"), Mapping):
            source = dep.get("to_source")
            fallback = dep.get("to_path")
        span = reporting.format_span(source, fallback_path=fallback)
        rows.append(
            [
                dep.get("type"),
                dep.get("provenance"),
                dep.get("confidence"),
                dep.get("from_migration"),
                dep.get("from_operation"),
                dep.get("to_migration"),
                dep.get("to_operation"),
                dep.get("database"),
                dep.get("table"),
                canonical_json(dep.get("columns") or []),
                span,
                reporting.truncate_text(str(dep.get("reason") or ""), 80),
            ]
        )
    if rows:
        lines.append(
            reporting.format_table(
                [
                    "Type",
                    "Provenance",
                    "Confidence",
                    "From Migration",
                    "From Op",
                    "To Migration",
                    "To Op",
                    "Database",
                    "Table",
                    "Columns",
                    "Span",
                    "Reason",
                ],
                rows,
                max_col_width=42,
            )
        )
    else:
        lines.append("No dependencies recorded for this migration.")
    lines.append(reporting.format_pagination(public))
    return CommandResult(data, EXIT_OK, "\n".join(lines))


def _cmd_coverage(args: argparse.Namespace, cfg: Any) -> CommandResult:
    storage = _lazy("storage")
    try:
        report = storage.coverage_report(cfg)
    except (ConfigError, ScopeError, CliError):
        raise
    except Exception as exc:
        lname = type(exc).__name__.lower()
        if isinstance(
            exc,
            (FileNotFoundError, KeyError, json.JSONDecodeError, ValueError, OSError),
        ) or any(k in lname for k in ("stale", "missing", "corrupt", "index")):
            raise CliError(
                "stale_index",
                EXIT_STALE,
                f"coverage report unavailable: {exc}",
            ) from exc
        raise
    if not isinstance(report, Mapping):
        report = {"report": report}
    else:
        report = dict(report)
    lines = ["Status: coverage report loaded"]
    for section in ("files", "statements", "operations", "unresolved"):
        if section in report:
            value = report[section]
            lines.append(f"{section.capitalize()}:")
            if isinstance(value, Mapping):
                lines.append(reporting.format_kv(_summarize_mapping(value), indent=2))
            else:
                lines.append(f"  {value}")
    constructs = report.get("construct_counts")
    if isinstance(constructs, Mapping) and constructs:
        lines.append("Construct counts:")
        lines.append(
            reporting.format_table(
                ["Construct", "Count"],
                [[k, constructs[k]] for k in sorted(constructs.keys())],
            )
        )
    limitations = report.get("limitations") or []
    if isinstance(limitations, list) and limitations:
        lines.append(f"Limitations: {len(limitations)}")
        for limitation in limitations[:20]:
            if isinstance(limitation, Mapping):
                code = limitation.get("code") or limitation.get("kind") or "limitation"
                message = limitation.get("message") or limitation.get("description") or canonical_json(limitation)
                lines.append(f"  - [{code}] {message}")
            else:
                lines.append(f"  - {limitation}")
        if len(limitations) > 20:
            lines.append(f"  ... {len(limitations) - 20} more limitation(s)")
    else:
        lines.append("Limitations: none recorded")
    return CommandResult(report, EXIT_OK, "\n".join(lines))


def _load_plan(cfg: Any, plan_id: str) -> dict[str, Any]:
    plan_id = _nonempty(plan_id, "PLAN_ID")
    if not _PLAN_ID_RE.fullmatch(plan_id) or ".." in plan_id:
        raise CliError("invalid_plan_id", EXIT_INVALID, f"invalid plan id: {plan_id!r}")
    consolidation = _lazy("consolidation")
    try:
        plan = consolidation.load_plan(plan_id, cfg)
    except FileNotFoundError as exc:
        raise CliError("unknown_plan", EXIT_INVALID, f"unknown plan id: {plan_id}") from exc
    except (KeyError, ValueError) as exc:
        text = str(exc).lower()
        if "not found" in text or "unknown" in text or "no such" in text:
            raise CliError("unknown_plan", EXIT_INVALID, f"unknown plan id: {plan_id}") from exc
        if "digest mismatch" in text:
            raise CliError(
                "plan_digest_mismatch",
                EXIT_BLOCKED,
                f"plan {plan_id} failed digest validation (stale or tampered plan artifact)",
            ) from exc
        raise
    if not isinstance(plan, Mapping):
        raise CliError("stale_plan", EXIT_STALE, f"plan artifact is not a JSON object: {plan_id}")
    return dict(plan)


def _cmd_verify(args: argparse.Namespace, cfg: Any) -> CommandResult:
    profile = _nonempty(args.profile, "--profile")
    verification = _lazy("verification")
    plan_id = getattr(args, "plan", None)
    plan: dict[str, Any] | None = None
    state_before = _documentation_state_digest(cfg)
    if plan_id:
        plan = _load_plan(cfg, plan_id)
        result = verification.verify_plan(plan, profile, cfg)
        mode = "plan"
    else:
        result = verification.verify_active_corpus(profile, cfg)
        mode = "active-corpus"
    exit_code = _verification_exit(result)
    sanitized = _sanitize_verification_result(cfg, result)
    docs_info = None
    if _documentation_state_digest(cfg) != state_before:
        docs_info = _regenerate_docs_after_mutation(cfg, verify_index=False)
    data = {
        "mode": mode,
        "profile": _display_relpath(cfg, profile) if isinstance(profile, str) and Path(profile).is_absolute() else profile,
        "plan_id": (plan or {}).get("plan_id") if plan else None,
        "plan_digest": (plan or {}).get("plan_digest") if plan else None,
        "verification": sanitized,
        "docs": docs_info,
    }
    human = _human_verification(
        sanitized,
        mode=mode,
        plan_id=(plan or {}).get("plan_id") if plan else None,
        profile=str(data["profile"]),
    )
    if docs_info is not None:
        human += "\n\n" + _docs_status_line(docs_info)
    return CommandResult(data, exit_code, human)


def _cmd_consolidation_audit(args: argparse.Namespace, cfg: Any) -> CommandResult:
    manifest, _ = _ensure_index(cfg)
    operations = _load_jsonl_artifact(cfg, manifest, "operations.jsonl", required=True)
    migrations = _load_jsonl_artifact(cfg, manifest, "migrations.jsonl", required=True)
    dependencies = _load_jsonl_artifact(cfg, manifest, "dependencies.jsonl")
    findings = _load_jsonl_artifact(cfg, manifest, "findings.jsonl")
    entries, lineage_present = _load_lineage_entries(cfg, manifest, operations, migrations)
    overrides, overrides_present = _load_overrides(cfg, manifest, operations)
    order_map = _migration_order_map(migrations)
    lineage_bundle = {
        "entries": entries,
        "overrides": overrides,
        "final_assignments": _compute_final_assignments(entries),
        "stats": {
            "entries": len(entries),
            "overrides": len(overrides),
            "lineage_artifact_present": lineage_present,
            "overrides_artifact_present": overrides_present,
        },
        "diagnostics": [],
    }
    filters: dict[str, Any] = {}
    if getattr(args, "database", None):
        filters["database"] = _nonempty(args.database, "--database")
    if getattr(args, "table", None):
        filters["table"] = _nonempty(args.table, "--table")
    if getattr(args, "key", None):
        key_pairs = _parse_key_values(args.key, required=True)
        filters["key"] = {col: val for col, val in key_pairs}
    if getattr(args, "file", None):
        filters["file"] = _nonempty(args.file, "--file")
    if getattr(args, "candidate_type", None):
        filters["candidate_type"] = args.candidate_type
    eligibility = None
    try:
        eligibility_mod = _lazy("eligibility")
        loader = getattr(eligibility_mod, "load_eligibility", None)
        if callable(loader):
            eligibility = loader(cfg)
    except (FileNotFoundError, ModuleNotFoundError):
        eligibility = None
    consolidation = _lazy("consolidation")
    result = consolidation.audit_candidates(
        operations,
        lineage_bundle,
        dependencies,
        findings,
        cfg,
        eligibility=eligibility,
        filters=filters or None,
    )
    if not isinstance(result, Mapping):
        result = {"candidates": result}
    data = dict(result)
    if filters:
        data.setdefault("filters", filters)
    output_display = None
    if getattr(args, "output", None):
        out_path = _validate_output_path(cfg, args.output)
        write_json_atomic(out_path, result)
        output_display = str(args.output)
        data["output"] = output_display
    candidates = data.get("candidates") or []
    if not isinstance(candidates, list):
        candidates = []
    by_status: dict[str, int] = {}
    by_type: dict[str, int] = {}
    for cand in candidates:
        if not isinstance(cand, Mapping):
            continue
        st = str(cand.get("status") or "unknown")
        by_status[st] = by_status.get(st, 0) + 1
        typ = str(cand.get("type") or "unknown")
        by_type[typ] = by_type.get(typ, 0) + 1
    lines = [f"Consolidation audit: {len(candidates)} candidate(s)"]
    if by_status:
        lines.append("Statuses: " + ", ".join(f"{k}={by_status[k]}" for k in sorted(by_status.keys())))
    if by_type:
        lines.append("Types: " + ", ".join(f"{k}={by_type[k]}" for k in sorted(by_type.keys())))
    rows = []
    for cand in candidates:
        files = cand.get("files") or []
        reduction = cand.get("estimated_reduction") or {}
        blockers = cand.get("blockers") or []
        rows.append(
            [
                cand.get("id"),
                cand.get("type"),
                cand.get("status"),
                cand.get("proof_status"),
                cand.get("classification"),
                cand.get("database"),
                cand.get("table"),
                ",".join(str(f) for f in files) if isinstance(files, list) else str(files),
                canonical_json(reduction) if isinstance(reduction, Mapping) else str(reduction),
                len(blockers) if isinstance(blockers, list) else blockers,
            ]
        )
    if rows:
        lines.append(
            reporting.format_table(
                [
                    "ID",
                    "Type",
                    "Status",
                    "Proof",
                    "Classification",
                    "Database",
                    "Table",
                    "Files",
                    "Reduction",
                    "Blockers",
                ],
                rows,
                max_col_width=48,
            )
        )
    else:
        lines.append("No consolidation candidates matched the requested filters.")
    if output_display:
        lines.append(f"Report written: {output_display}")
    return CommandResult(data, EXIT_OK, "\n".join(lines))


def _human_candidate(candidate: Mapping[str, Any]) -> str:
    lines = [f"Candidate: {candidate.get('id')}"]
    for key in (
        "type",
        "classification",
        "proof_status",
        "status",
        "database",
        "table",
        "key_columns",
        "key_values",
        "columns",
        "confidence",
        "recommendation",
        "reason",
        "confidence",
    ):
        if key in candidate and candidate.get(key) is not None:
            value = candidate.get(key)
            if isinstance(value, (list, dict)):
                value = canonical_json(value)
            lines.append(f"{key}: {value}")
    files = candidate.get("files") or []
    if files:
        lines.append("Files:")
        for item in files:
            lines.append(f"  - {item}")
    spans = candidate.get("source_spans") or []
    if spans:
        lines.append("Source spans:")
        for line in reporting.format_source_locations(spans):
            lines.append(f"  - {line}")
    eligibility = candidate.get("eligibility")
    if isinstance(eligibility, Mapping):
        lines.append("Eligibility:")
        for path in sorted(eligibility.keys()):
            info = eligibility[path]
            if isinstance(info, Mapping):
                reasons = info.get("reasons") or []
                lines.append(
                    f"  - {path}: eligible={'yes' if info.get('eligible') else 'no'} "
                    f"status={info.get('status')} reasons={len(reasons)}"
                )
            else:
                lines.append(f"  - {path}: {info}")
    reduction = candidate.get("estimated_reduction")
    if isinstance(reduction, Mapping):
        lines.append("Estimated reduction: " + reporting.format_kv(_summarize_mapping(reduction)).replace("\n", ", "))
    risks = candidate.get("risks") or []
    if risks:
        lines.append("Risks:")
        for risk in risks:
            lines.append("  - " + (canonical_json(risk) if isinstance(risk, (Mapping, list)) else str(risk)))
    blockers = candidate.get("blockers") or []
    if blockers:
        lines.append("Blockers:")
        for blocker in blockers:
            lines.append("  - " + (canonical_json(blocker) if isinstance(blocker, (Mapping, list)) else str(blocker)))
    required = candidate.get("required_verification") or []
    if required:
        lines.append("Required verification:")
        for req in required:
            lines.append("  - " + (canonical_json(req) if isinstance(req, (Mapping, list)) else str(req)))
    edit = candidate.get("proposed_edit")
    if edit:
        lines.append("Proposed edit: " + reporting.truncate_text(canonical_json(edit), 2000))
    sql = candidate.get("original_sql")
    if sql:
        lines.append("Original SQL excerpt:")
        for sql_line in reporting.truncate_text(str(sql), 2000).splitlines():
            lines.append("  " + sql_line)
    return "\n".join(lines)


def _cmd_consolidation_show(args: argparse.Namespace, cfg: Any) -> CommandResult:
    manifest, _ = _ensure_index(cfg)
    candidate_id = _nonempty(args.candidate_id, "CANDIDATE_ID")
    candidates = _load_jsonl_artifact(cfg, manifest, "consolidation_candidates.jsonl")
    found: dict[str, Any] | None = None
    for item in candidates:
        if isinstance(item, Mapping) and str(item.get("id") or "") == candidate_id:
            found = dict(item)
            break
    if found is None:
        raise CliError("unknown_candidate", EXIT_INVALID, f"unknown candidate id: {candidate_id}")
    return CommandResult(found, EXIT_OK, _human_candidate(found))


def _split_batch_ids(batch_values: Sequence[str] | None) -> list[str]:
    out: list[str] = []
    for raw in batch_values or []:
        for part in re.split(r"[,\s]+", str(raw).strip()):
            if part:
                out.append(part)
    return out


def _cmd_consolidation_plan(args: argparse.Namespace, cfg: Any) -> CommandResult:
    candidates: list[str] = []
    for cid in getattr(args, "candidate", None) or []:
        cid = str(cid).strip()
        if cid:
            candidates.append(cid)
    candidates.extend(_split_batch_ids(getattr(args, "batch", None)))
    deduped: list[str] = []
    for cid in candidates:
        if cid not in deduped:
            deduped.append(cid)
    if not deduped:
        raise CliError(
            "invalid_argument",
            EXIT_INVALID,
            "at least one --candidate or --batch candidate id is required",
        )
    strategy = getattr(args, "strategy", None) or "prune"
    if strategy not in STRATEGIES:
        raise CliError("invalid_argument", EXIT_INVALID, f"invalid strategy: {strategy}")
    target = getattr(args, "target", None)
    new_id = getattr(args, "new_id", None)
    if target is not None:
        target = _nonempty(target, "--target")
    if new_id is not None:
        new_id = _nonempty(new_id, "--new-id")
    if strategy == "combine" and not target:
        raise CliError("invalid_argument", EXIT_INVALID, "--target ACTIVE_FILE is required for strategy combine")
    if strategy == "split" and not new_id:
        raise CliError("invalid_argument", EXIT_INVALID, "--new-id ID is required for strategy split")
    expected = _load_expected_differences(cfg, getattr(args, "expected_differences", None))
    reason = getattr(args, "reason", None)
    consolidation = _lazy("consolidation")
    plan = consolidation.build_plan_from_candidates(
        deduped,
        strategy,
        cfg,
        target=target,
        new_id=new_id,
        reason=reason,
        expected_differences=expected,
    )
    if not isinstance(plan, Mapping):
        raise CliError("stale_plan", EXIT_STALE, "consolidation module returned a non-object plan")
    plan = dict(plan)
    _save_plan_if_possible(plan, cfg)
    docs_info = _regenerate_docs_after_mutation(cfg, verify_index=False)
    data = {
        "plan": plan,
        "plan_id": plan.get("plan_id"),
        "plan_digest": plan.get("plan_digest"),
        "affected_paths": plan.get("affected_paths") or [],
        "docs": docs_info,
    }
    human = reporting.format_plan_preview(plan) + "\n\n" + _docs_status_line(docs_info)
    return CommandResult(data, EXIT_OK, human)


def _cmd_edit_plan(args: argparse.Namespace, cfg: Any) -> CommandResult:
    relpath_raw = _nonempty(args.file, "--file")
    try:
        relpath = validate_active_relpath(relpath_raw, cfg.migrations_rel)
    except ScopeError as exc:
        raise CliError("scope_violation", EXIT_BLOCKED, str(exc)) from exc
    patch_raw = _nonempty(args.patch, "--patch")
    patch_path = _resolve_input_path(cfg, patch_raw)
    if not patch_path.is_file():
        raise CliError("invalid_argument", EXIT_INVALID, f"patch file not found: {patch_raw}")
    reason = _nonempty(args.reason, "--reason")
    expected = _load_expected_differences(cfg, getattr(args, "expected_differences", None))
    editing = _lazy("editing")
    plan = editing.build_edit_plan(
        relpath,
        str(patch_path),
        reason,
        cfg,
        expected_differences=expected,
    )
    if not isinstance(plan, Mapping):
        raise CliError("stale_plan", EXIT_STALE, "editing module returned a non-object plan")
    plan = dict(plan)
    _save_plan_if_possible(plan, cfg)
    docs_info = _regenerate_docs_after_mutation(cfg, verify_index=False)
    data = {
        "plan": plan,
        "plan_id": plan.get("plan_id"),
        "plan_digest": plan.get("plan_digest"),
        "affected_paths": plan.get("affected_paths") or [],
        "docs": docs_info,
    }
    human = reporting.format_plan_preview(plan) + "\n\n" + _docs_status_line(docs_info)
    return CommandResult(data, EXIT_OK, human)


def _cmd_plan_show(args: argparse.Namespace, cfg: Any) -> CommandResult:
    plan = _load_plan(cfg, args.plan_id)
    return CommandResult(plan, EXIT_OK, reporting.format_plan_preview(plan, max_diff_lines=200))


def _cmd_plan_verify(args: argparse.Namespace, cfg: Any) -> CommandResult:
    plan = _load_plan(cfg, args.plan_id)
    profile = _nonempty(args.profile, "--profile")
    verification = _lazy("verification")
    state_before = _documentation_state_digest(cfg)
    result = verification.verify_plan(plan, profile, cfg)
    exit_code = _verification_exit(result)
    sanitized = _sanitize_verification_result(cfg, result)
    profile_display = _display_relpath(cfg, profile) if Path(profile).is_absolute() else profile
    docs_info = (
        _regenerate_docs_after_mutation(cfg, verify_index=False)
        if _documentation_state_digest(cfg) != state_before
        else None
    )
    data = {
        "mode": "plan",
        "plan_id": plan.get("plan_id", args.plan_id),
        "plan_digest": plan.get("plan_digest"),
        "profile": profile_display,
        "verification": sanitized,
        "docs": docs_info,
    }
    human = _human_verification(
        sanitized,
        mode="plan",
        plan_id=str(plan.get("plan_id", args.plan_id)),
        profile=str(profile_display),
    )
    if docs_info is not None:
        human += "\n\n" + _docs_status_line(docs_info)
    return CommandResult(data, exit_code, human)


def _require_approval(args: argparse.Namespace) -> tuple[str, str]:
    digest = getattr(args, "approve_digest", None)
    actor = getattr(args, "actor", None)
    digest_text = "" if digest is None else str(digest).strip()
    actor_text = "" if actor is None else str(actor).strip()
    if not digest_text:
        raise CliError(
            "missing_approval",
            EXIT_INVALID,
            "--approve-digest SHA256 is required and must be non-empty",
        )
    if not actor_text:
        raise CliError(
            "missing_actor",
            EXIT_INVALID,
            "--actor LABEL is required and must be non-empty",
        )
    return digest_text, actor_text


def _cmd_plan_apply(args: argparse.Namespace, cfg: Any) -> CommandResult:
    digest, actor = _require_approval(args)
    plan = _load_plan(cfg, args.plan_id)
    plan_digest = str(plan.get("plan_digest") or "")
    if not plan_digest:
        raise CliError("invalid_plan", EXIT_STALE, "plan has no plan_digest; cannot apply")
    if digest != plan_digest:
        raise CliError(
            "approval_digest_mismatch",
            EXIT_BLOCKED,
            f"approval digest does not match plan digest {plan_digest}",
        )
    preview = reporting.format_plan_preview(plan)
    transaction = _lazy("transaction")
    result = transaction.apply_plan(
        args.plan_id,
        digest,
        cfg,
        actor_label=actor,
        reason=getattr(args, "reason", None),
    )
    exit_code = _apply_exit(result)
    apply_reason = getattr(args, "reason", None)
    docs_info = _regenerate_docs_after_mutation(cfg, verify_index=False) if exit_code == EXIT_OK else None
    data = {
        "plan_id": plan.get("plan_id", args.plan_id),
        "plan_digest": plan_digest,
        "affected_paths": plan.get("affected_paths") or [],
        "owner_reason": plan.get("owner_reason"),
        "actor": actor,
        "reason": apply_reason,
        "result": result,
        "docs": docs_info,
    }
    human_lines = [preview]
    if apply_reason:
        human_lines.append(f"Apply reason: {apply_reason}")
    human_lines.append(_human_result(result, "Apply result"))
    if docs_info is not None:
        human_lines.append(_docs_status_line(docs_info))
    return CommandResult(data, exit_code, "\n\n".join(human_lines))


def _history_object(cfg: Any) -> Any:
    history = _lazy("history")
    cls = getattr(history, "History")
    return cls(cfg)


def _require_history_journal(history_obj: Any) -> None:
    journal_path = getattr(history_obj, "journal_path", None)
    if journal_path is not None:
        try:
            exists = Path(journal_path).is_file()
        except OSError:
            exists = False
        if not exists:
            raise CliError(
                "missing_history",
                EXIT_STALE,
                "maintenance history journal not found (no history recorded yet)",
            )


def _cmd_rollback_plan(args: argparse.Namespace, cfg: Any) -> CommandResult:
    tx_id = _nonempty(args.tx_id, "TX")
    history_obj = _history_object(cfg)
    _require_history_journal(history_obj)
    tx = history_obj.transaction(tx_id)
    if tx is None:
        raise CliError("unknown_transaction", EXIT_INVALID, f"unknown transaction id: {tx_id}")
    rollback = _lazy("rollback")
    plan = rollback.build_rollback_plan(tx_id, cfg)
    if not isinstance(plan, Mapping):
        raise CliError("stale_plan", EXIT_STALE, "rollback module returned a non-object plan")
    plan = dict(plan)
    if plan.get("ok") is False or (plan.get("plan_id") is None and plan.get("plan_digest") is None):
        exit_code = _apply_exit(plan)
        data = {
            "transaction_id": tx_id,
            "blocked": exit_code != EXIT_OK,
            "result": plan,
        }
        return CommandResult(
            data,
            exit_code,
            _human_result(plan, f"Rollback plan {tx_id}"),
        )
    _save_plan_if_possible(plan, cfg)
    docs_info = _regenerate_docs_after_mutation(cfg, verify_index=False)
    data = {
        "transaction_id": tx_id,
        "plan": plan,
        "plan_id": plan.get("plan_id"),
        "plan_digest": plan.get("plan_digest"),
        "affected_paths": plan.get("affected_paths") or [],
        "docs": docs_info,
    }
    human = reporting.format_plan_preview(plan) + "\n\n" + _docs_status_line(docs_info)
    return CommandResult(data, EXIT_OK, human)


def _cmd_rollback_verify(args: argparse.Namespace, cfg: Any) -> CommandResult:
    return _cmd_plan_verify(args, cfg)


def _cmd_rollback_apply(args: argparse.Namespace, cfg: Any) -> CommandResult:
    digest, actor = _require_approval(args)
    plan = _load_plan(cfg, args.plan_id)
    plan_kind = plan.get("plan_kind")
    if plan_kind is not None and str(plan_kind) != "rollback":
        raise CliError(
            "not_rollback_plan",
            EXIT_BLOCKED,
            f"plan {args.plan_id} has plan_kind {plan_kind!r}, expected 'rollback'",
        )
    plan_digest = str(plan.get("plan_digest") or "")
    if not plan_digest:
        raise CliError("invalid_plan", EXIT_STALE, "plan has no plan_digest; cannot apply rollback")
    if digest != plan_digest:
        raise CliError(
            "approval_digest_mismatch",
            EXIT_BLOCKED,
            f"approval digest does not match rollback plan digest {plan_digest}",
        )
    preview = reporting.format_plan_preview(plan)
    rollback = _lazy("rollback")
    result = rollback.apply_rollback(
        args.plan_id,
        digest,
        cfg,
        actor_label=actor,
    )
    exit_code = _apply_exit(result)
    docs_info = _regenerate_docs_after_mutation(cfg, verify_index=False) if exit_code == EXIT_OK else None
    data = {
        "plan_id": plan.get("plan_id", args.plan_id),
        "plan_digest": plan_digest,
        "affected_paths": plan.get("affected_paths") or [],
        "owner_reason": plan.get("owner_reason"),
        "actor": actor,
        "result": result,
        "docs": docs_info,
    }
    human = preview + "\n\n" + _human_result(result, "Rollback apply result")
    if docs_info is not None:
        human += "\n\n" + _docs_status_line(docs_info)
    return CommandResult(data, exit_code, human)


def _history_events(cfg: Any) -> list[dict[str, Any]]:
    history_obj = _history_object(cfg)
    _require_history_journal(history_obj)
    try:
        events = history_obj.events()
    except FileNotFoundError as exc:
        raise CliError(
            "missing_history",
            EXIT_STALE,
            f"maintenance history journal not found: {exc}",
        ) from exc
    except ValueError as exc:
        raise CliError(
            "corrupt_history",
            EXIT_STALE,
            f"history journal is malformed: {exc}",
        ) from exc
    out = [dict(ev) for ev in events or [] if isinstance(ev, Mapping)]
    out.sort(key=lambda ev: (_safe_int(ev.get("seq"), 0), str(ev.get("event_id") or "")))
    return out


def _cmd_history_list(args: argparse.Namespace, cfg: Any) -> CommandResult:
    events = _history_events(cfg)
    page = reporting.paginate(events, limit=getattr(args, "limit", None), offset=getattr(args, "offset", 0))
    public = _public_page(page)
    by_type: dict[str, int] = {}
    for ev in events:
        typ = str(ev.get("event_type") or "unknown")
        by_type[typ] = by_type.get(typ, 0) + 1
    data = {
        "counts": {"total": len(events), "by_type": by_type},
        "pagination": public,
        "events": page["items"],
    }
    lines = [f"History events: {len(events)} total"]
    if by_type:
        lines.append("Types: " + ", ".join(f"{k}={by_type[k]}" for k in sorted(by_type.keys())))
    rows = [
        [
            ev.get("seq"),
            ev.get("timestamp"),
            ev.get("event_type"),
            ev.get("transaction_id"),
            ev.get("actor_label"),
            str(ev.get("plan_digest") or "")[:12] or "-",
            len(ev.get("affected_paths") or []),
        ]
        for ev in page["items"]
    ]
    if rows:
        lines.append(
            reporting.format_table(
                ["Seq", "Timestamp", "Type", "Transaction", "Actor", "Plan Digest", "Paths"],
                rows,
            )
        )
    else:
        lines.append("No history events recorded.")
    lines.append(reporting.format_pagination(public))
    return CommandResult(data, EXIT_OK, "\n".join(lines))


def _cmd_history_show(args: argparse.Namespace, cfg: Any) -> CommandResult:
    tx_id = _nonempty(args.tx_id, "TX")
    events = _history_events(cfg)
    matches = [
        ev
        for ev in events
        if str(ev.get("transaction_id") or "") == tx_id or str(ev.get("event_id") or "") == tx_id
    ]
    if not matches:
        raise CliError("unknown_transaction", EXIT_INVALID, f"unknown transaction or event id: {tx_id}")
    data = {"transaction_id": tx_id, "events": matches}
    lines = [f"History transaction: {tx_id} ({len(matches)} event(s))"]
    for ev in matches:
        lines.append("")
        lines.append(reporting.format_kv(_summarize_mapping(ev), indent=2))
    return CommandResult(data, EXIT_OK, "\n".join(lines))


def _blob_map(value: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    if isinstance(value, Mapping):
        for key, entry in value.items():
            if isinstance(entry, Mapping):
                path = entry.get("path") or entry.get("relpath") or key
                sha = entry.get("sha256") or entry.get("sha") or entry.get("blob")
            else:
                path = key
                sha = entry
            if isinstance(sha, str) and sha:
                out[str(path)] = sha
    elif isinstance(value, (list, tuple)):
        for entry in value:
            if isinstance(entry, Mapping):
                path = entry.get("path") or entry.get("relpath") or entry.get("file")
                sha = entry.get("sha256") or entry.get("sha") or entry.get("blob")
                if path and isinstance(sha, str) and sha:
                    out[str(path)] = sha
            elif isinstance(entry, str) and ":" in entry:
                path, sha = entry.split(":", 1)
                out[path] = sha
    return out


def _read_blob(history_obj: Any, sha: str | None) -> tuple[bytes | None, bool]:
    if not sha:
        return None, False
    getter = getattr(history_obj, "get_blob", None)
    if not callable(getter):
        return None, False
    try:
        data = getter(sha)
    except (KeyError, FileNotFoundError, OSError, ValueError):
        return None, False
    if isinstance(data, str):
        data = data.encode("utf-8")
    return (bytes(data), True) if data is not None else (None, False)


def _transaction_diff(history_obj: Any, tx: Mapping[str, Any]) -> list[dict[str, Any]]:
    before_map = _blob_map(tx.get("before_blobs"))
    after_map = _blob_map(tx.get("after_blobs"))
    patch_by_path: dict[str, str] = {}
    for entry in tx.get("files") or []:
        if not isinstance(entry, Mapping):
            continue
        path = entry.get("path")
        if not path:
            continue
        if entry.get("before_sha256") and path not in before_map:
            before_map[str(path)] = str(entry.get("before_sha256"))
        if entry.get("after_sha256") and path not in after_map:
            after_map[str(path)] = str(entry.get("after_sha256"))
        if entry.get("patch"):
            patch_by_path[str(path)] = str(entry.get("patch"))
    paths = sorted(
        set(str(p) for p in (tx.get("affected_paths") or []))
        | set(before_map.keys())
        | set(after_map.keys())
        | set(patch_by_path.keys())
    )
    files: list[dict[str, Any]] = []
    for path in paths:
        before_sha = before_map.get(path)
        after_sha = after_map.get(path)
        before_bytes, before_ok = _read_blob(history_obj, before_sha)
        after_bytes, after_ok = _read_blob(history_obj, after_sha)
        diff_text = ""
        if before_bytes is not None or after_bytes is not None:
            before_lines = (
                before_bytes.decode("utf-8", errors="replace").splitlines(keepends=True)
                if before_bytes is not None
                else []
            )
            after_lines = (
                after_bytes.decode("utf-8", errors="replace").splitlines(keepends=True)
                if after_bytes is not None
                else []
            )
            chunks = list(
                difflib.unified_diff(
                    before_lines,
                    after_lines,
                    fromfile=f"a/{path}" if before_bytes is not None else "/dev/null",
                    tofile=f"b/{path}" if after_bytes is not None else "/dev/null",
                )
            )
            diff_text = "".join(chunks)
        elif path in patch_by_path:
            diff_text = patch_by_path[path]
        files.append(
            {
                "path": path,
                "before_sha256": before_sha,
                "after_sha256": after_sha,
                "before_available": before_ok,
                "after_available": after_ok,
                "before_missing_preimage": bool(before_sha and not before_ok),
                "after_missing_preimage": bool(after_sha and not after_ok),
                "diff": diff_text,
            }
        )
    return files


def _cmd_history_diff(args: argparse.Namespace, cfg: Any) -> CommandResult:
    tx_id = _nonempty(args.tx_id, "TX")
    history_obj = _history_object(cfg)
    _require_history_journal(history_obj)
    try:
        tx = history_obj.transaction(tx_id)
    except FileNotFoundError as exc:
        raise CliError("missing_history", EXIT_STALE, f"maintenance history journal not found: {exc}") from exc
    if tx is None:
        raise CliError("unknown_transaction", EXIT_INVALID, f"unknown transaction id: {tx_id}")
    if not isinstance(tx, Mapping):
        tx = {"transaction": tx}
    tx = dict(tx)
    files = _transaction_diff(history_obj, tx)
    combined = "\n".join(
        f"== {item['path']} ==\n{item['diff']}".rstrip() + "\n" for item in files
    )
    data = {
        "transaction_id": tx_id,
        "transaction": tx,
        "files": files,
        "diff": combined,
    }
    lines = [f"Transaction diff: {tx_id} ({len(files)} path(s))"]
    for item in files:
        lines.append("")
        lines.append(
            f"Path: {item['path']}  "
            f"before={str(item.get('before_sha256') or '-')[:12]} after={str(item.get('after_sha256') or '-')[:12]}"
        )
        if item.get("before_missing_preimage"):
            lines.append("  (before preimage missing from history blobs)")
        if item.get("after_missing_preimage"):
            lines.append("  (after preimage missing from history blobs)")
        diff_text = item.get("diff") or ""
        if diff_text:
            for line in diff_text.splitlines()[:400]:
                lines.append("  " + line)
            if len(diff_text.splitlines()) > 400:
                lines.append("  ... diff truncated")
        else:
            lines.append("  (no diff available)")
    if not files:
        lines.append("No affected paths recorded for this transaction.")
    return CommandResult(data, EXIT_OK, "\n".join(lines))


def _cmd_history_verify(args: argparse.Namespace, cfg: Any) -> CommandResult:
    history_obj = _history_object(cfg)
    try:
        result = history_obj.verify()
    except FileNotFoundError as exc:
        raise CliError("missing_history", EXIT_STALE, f"maintenance history journal not found: {exc}") from exc
    if not isinstance(result, Mapping):
        result = {"ok": bool(result)}
    result = dict(result)
    ok = bool(result.get("ok"))
    result["ok"] = ok
    errors = result.get("errors") or []
    lines = [
        f"Status: {'ok' if ok else 'failed'}",
        "History hash chain: " + ("verified" if ok else "FAILED"),
        f"Events: {result.get('events', 0)}",
        f"Errors: {len(errors) if isinstance(errors, (list, tuple)) else errors}",
    ]
    if isinstance(errors, list):
        for err in errors:
            lines.append("  ERROR: " + _issue_text(err))
    return CommandResult(result, EXIT_OK if ok else EXIT_CHECK_FAILED, "\n".join(lines))


def _cmd_recovery_status(args: argparse.Namespace, cfg: Any) -> CommandResult:
    transaction = _lazy("transaction")
    result = transaction.recovery_status(cfg)
    if not isinstance(result, Mapping):
        result = {"result": result}
    result = dict(result)
    lines = ["Recovery status (read-only):"]
    lines.append(reporting.format_kv(_summarize_mapping(result), indent=2))
    incomplete = result.get("incomplete") or result.get("incomplete_transactions") or []
    if isinstance(incomplete, list) and incomplete:
        lines.append("Incomplete transaction(s):")
        for item in incomplete:
            if isinstance(item, Mapping):
                lines.append("  - " + canonical_json(_summarize_mapping(item)))
            else:
                lines.append(f"  - {item}")
    elif result.get("in_progress") or result.get("pending"):
        lines.append("Incomplete transaction metadata is present; inspect details above.")
    exit_code = EXIT_OK
    if result.get("ok") is False:
        exit_code = EXIT_CHECK_FAILED
    return CommandResult(result, exit_code, "\n".join(lines))


def _cmd_recovery_restore(args: argparse.Namespace, cfg: Any) -> CommandResult:
    tx_id = _nonempty(args.tx_id, "TX")
    actor_raw = getattr(args, "actor", None)
    actor = "owner" if actor_raw is None else str(actor_raw).strip()
    if not actor:
        raise CliError("invalid_argument", EXIT_INVALID, "--actor must not be empty")
    transaction = _lazy("transaction")
    result = transaction.recovery_restore(tx_id, cfg, actor_label=actor)
    exit_code = _apply_exit(result)
    docs_info = _regenerate_docs_after_mutation(cfg, verify_index=False) if exit_code == EXIT_OK else None
    data = {
        "transaction_id": tx_id,
        "actor": actor,
        "result": result,
        "docs": docs_info,
    }
    human = _human_result(result, f"Recovery restore {tx_id}")
    if docs_info is not None:
        human += "\n\n" + _docs_status_line(docs_info)
    return CommandResult(data, exit_code, human)


def _regenerate_docs_after_mutation(cfg: Any, *, verify_index: bool = False) -> dict[str, Any]:
    """Best-effort catalogue refresh after a committed/refresh workflow.

    A committed source transaction or index rebuild is never rolled back if
    documentation rendering fails; instead the CLI reports the stale
    documentation state and the safe regeneration command.
    """
    try:
        documentation = _lazy("documentation")
        result = documentation.generate_docs(cfg, verify_index=verify_index)
        if not isinstance(result, Mapping):
            result = {"status": "generated"}
        out = dict(result)
        out["ok"] = out.get("ok", True) is not False
        return out
    except Exception as exc:  # pragma: no cover - error path exercised by tests
        code = getattr(exc, "code", "docs_stale")
        exit_code = getattr(exc, "exit_code", None)
        return {
            "ok": False,
            "status": "stale_docs",
            "error_code": code,
            "exit_code": exit_code if isinstance(exit_code, int) else None,
            "error": f"{type(exc).__name__}: {exc}",
            "remediation": "python -B tools/migration_index/mi.py docs generate",
            "note": "The index/transaction result above was not rolled back; regenerate documentation with the remediation command.",
        }


def _documentation_state_digest(cfg: Any) -> str | None:
    try:
        documentation = _lazy("documentation")
        _, digest = documentation._scan_state(cfg)
        return str(digest)
    except Exception:
        return None


def _docs_status_line(info: Any) -> str:
    if isinstance(info, Mapping) and info.get("ok"):
        return (
            f"Documentation catalogue: refreshed ({info.get('files')} files, "
            f"{info.get('migrations')} migration report(s)) at {info.get('docs_dir')}"
        )
    error = info.get("error") if isinstance(info, Mapping) else info
    return (
        f"Documentation catalogue: STALE ({error}); "
        "run `python -B tools/migration_index/mi.py docs generate`. "
        "Committed history/index evidence was not rolled back."
    )


def _cmd_docs_generate(args: argparse.Namespace, cfg: Any) -> CommandResult:
    documentation = _lazy("documentation")
    result = documentation.generate_docs(cfg, verify_index=True)
    if not isinstance(result, Mapping):
        result = {"status": "generated"}
    data = dict(result)
    lines = [
        "Status: generated",
        f"Documentation: {data.get('docs_dir')}",
        f"Manifest: {data.get('manifest', '')}",
        f"Files: {data.get('files')}",
        f"Migrations: {data.get('migrations')}",
        f"Categories: {data.get('categories')}",
        f"Transactions: {data.get('transactions')}",
        f"Input fingerprint: {data.get('input_fingerprint')}",
    ]
    return CommandResult(data, EXIT_OK, "\n".join(lines))


def _cmd_docs_verify(args: argparse.Namespace, cfg: Any) -> CommandResult:
    documentation = _lazy("documentation")
    result = documentation.verify_docs(cfg)
    if not isinstance(result, Mapping):
        result = {"ok": bool(result)}
    data = dict(result)
    ok = bool(data.get("ok"))
    data["ok"] = ok
    errors = data.get("errors") or []
    warnings = data.get("warnings") or []
    lines = [
        f"Status: {'ok' if ok else 'failed'}",
        f"Documentation: {data.get('docs_dir', 'docs/database/migration-index/catalogue')}",
        f"Errors: {len(errors)}",
        f"Warnings: {len(warnings)}",
    ]
    if isinstance(data.get("counts"), Mapping):
        lines.append("Counts: " + ", ".join(f"{k}={v}" for k, v in sorted(data["counts"].items())))
    for err in errors:
        if isinstance(err, Mapping):
            lines.append(f"  ERROR: [{err.get('code')}] {err.get('message')}")
        else:
            lines.append(f"  ERROR: {err}")
    return CommandResult(data, EXIT_OK if ok else EXIT_CHECK_FAILED, "\n".join(lines))


def _cmd_docs_migration(args: argparse.Namespace, cfg: Any) -> CommandResult:
    documentation = _lazy("documentation")
    query = getattr(args, "migration", None)
    result = documentation.query_docs_migration(cfg, query)
    data = dict(result)
    content = str(data.get("markdown") or "")
    lines = [
        f"Migration: {data.get('migration_id')}",
        f"Source: {data.get('path')}",
        f"Report: {data.get('report')}",
        f"SHA-256: {data.get('sha256')}",
        "",
        content,
    ]
    return CommandResult(data, EXIT_OK, "\n".join(lines).rstrip() + "\n")


def _cmd_docs_category(args: argparse.Namespace, cfg: Any) -> CommandResult:
    documentation = _lazy("documentation")
    result = documentation.query_docs_category(cfg, getattr(args, "category", None))
    data = dict(result)
    content = str(data.get("markdown") or "")
    lines = [
        f"Category: {data.get('category')} ({data.get('title')})",
        f"Report: {data.get('report')}",
        f"SHA-256: {data.get('sha256')}",
        "",
        content,
    ]
    return CommandResult(data, EXIT_OK, "\n".join(lines).rstrip() + "\n")


def _cmd_docs_history(args: argparse.Namespace, cfg: Any) -> CommandResult:
    documentation = _lazy("documentation")
    result = documentation.query_docs_history(cfg)
    data = dict(result)
    lines = [
        f"Documentation catalogue: {data.get('docs_dir')}",
        f"Transactions: {data.get('transaction_count')}",
    ]
    for key, path in sorted((data.get("reports") or {}).items()):
        lines.append(f"  {key}: {path}")
    for tx, path in sorted((data.get("transactions") or {}).items()):
        lines.append(f"  transaction {tx}: {path}")
    return CommandResult(data, EXIT_OK, "\n".join(lines))


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError(f"invalid integer: {text!r}")
    if value < 1:
        raise argparse.ArgumentTypeError("must be >= 1")
    return value


def _nonnegative_int(text: str) -> int:
    try:
        value = int(text)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError(f"invalid integer: {text!r}")
    if value < 0:
        raise argparse.ArgumentTypeError("must be >= 0")
    return value


def _lower_text(text: str) -> str:
    return str(text).strip().lower()


def _add_global_options(parser: argparse.ArgumentParser, *, suppress: bool) -> None:
    if suppress:
        parser.add_argument("--repo-root", default=argparse.SUPPRESS, metavar="PATH", help="repository root")
        parser.add_argument("--config", default=argparse.SUPPRESS, metavar="PATH", help="config.toml path")
        parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="print JSON envelope")
        parser.add_argument("--limit", type=_positive_int, default=argparse.SUPPRESS, metavar="N", help="page size limit")
        parser.add_argument("--offset", type=_nonnegative_int, default=argparse.SUPPRESS, metavar="N", help="page offset")
    else:
        parser.add_argument("--repo-root", default=None, metavar="PATH", help="repository root (default: repository containing this tool)")
        parser.add_argument("--config", default=None, metavar="PATH", help="path to config.toml")
        parser.add_argument("--json", action="store_true", default=False, help="print machine JSON envelope (schema_version 1)")
        parser.add_argument("--limit", type=_positive_int, default=None, metavar="N", help="page size limit (default: all)")
        parser.add_argument("--offset", type=_nonnegative_int, default=0, metavar="N", help="page offset (default: 0)")


def _add_subparsers(parser: argparse.ArgumentParser, *, required: bool = False) -> Any:
    return parser.add_subparsers(parser_class=_ArgumentParser, required=required)


def _leaf(parent: argparse.ArgumentParser, name: str, command: str, help_text: str) -> _ArgumentParser:
    parser = parent.add_parser(name, help=help_text, description=help_text)
    _add_global_options(parser, suppress=True)
    parser.set_defaults(command=command)
    return parser


def build_parser() -> argparse.ArgumentParser:
    parser = _ArgumentParser(
        prog="migration-index",
        description=(
            "Active SQL migration intelligence, consolidation planning and rollback tooling. "
            "Read-only commands never mutate SQL; applying a plan requires an exact digest and a non-empty actor label."
        ),
        epilog=(
            "Exit codes: 0 ok, 1 check/verification failure, 2 invalid argument/config/unknown ID, "
            "3 stale/missing index or artifact, 4 blocked (eligibility/approval/verification/scope), "
            "5 verification infrastructure unavailable. Global options --repo-root, --config, --json, "
            "--limit, --offset may be placed before or after subcommands."
        ),
    )
    parser.add_argument("--version", action="version", version=f"migration-index {TOOL_VERSION}")
    _add_global_options(parser, suppress=False)
    sub = _add_subparsers(parser, required=False)

    # build
    p = _leaf(sub, "build", "build", "Build the canonical index artifacts (writes generated/ only; never mutates SQL)")
    p.add_argument("--no-sqlite", action="store_true", help="skip the optional SQLite query cache")
    p.add_argument("--rebuild-schema", action="store_true", help="rebuild the schema catalog baseline")

    # check
    _leaf(sub, "check", "check", "Check index freshness/integrity without writing anything")

    # stats
    _leaf(sub, "stats", "stats", "Show manifest counts, streams and digests")

    # list
    p = _leaf(sub, "list", "list", "List indexed migrations for a database stream")
    p.add_argument("--database", required=True, metavar="DB", help="world | characters | logon | logs")

    # table
    p = _leaf(sub, "table", "table", "Show indexed operations, schema keys and coverage for one table")
    p.add_argument("--database", required=True, metavar="DB")
    p.add_argument("--table", required=True, metavar="T")

    # record
    p = _leaf(sub, "record", "record", "Show writes, broad possible matches and final static values for one record key")
    p.add_argument("--database", required=True, metavar="DB")
    p.add_argument("--table", required=True, metavar="T")
    p.add_argument("--key", action="append", required=True, metavar="COL=VALUE", help="key column=value (repeatable; composite keys require every column)")
    p.add_argument("--column", default=None, metavar="C", help="restrict to one column")

    # column
    p = _leaf(sub, "column", "column", "Show indexed writes to one column across records")
    p.add_argument("--database", required=True, metavar="DB")
    p.add_argument("--table", required=True, metavar="T")
    p.add_argument("--column", required=True, metavar="C")

    # explain
    p = _leaf(sub, "explain", "explain", "Explain one operation with its source span and SQL snippet")
    p.add_argument("--operation", required=True, metavar="OP_ID", help="operation id")

    # overrides
    p = _leaf(sub, "overrides", "overrides", "List lineage override edges for a database")
    p.add_argument("--database", required=True, metavar="DB")

    # conflicts
    p = _leaf(sub, "conflicts", "conflicts", "List conflict/finding records (suppressed findings stay visible)")
    p.add_argument("--severity", choices=SEVERITIES, type=_lower_text, default=None, metavar="LEVEL", help="high | medium | low | info")
    p.add_argument("--database", default=None, metavar="DB")

    # dependencies
    p = _leaf(sub, "dependencies", "dependencies", "List dependency edges involving one migration id")
    p.add_argument("--migration", required=True, metavar="MIGRATION_ID")

    # coverage
    _leaf(sub, "coverage", "coverage", "Show index coverage counts and limitations")

    # verify
    p = _leaf(sub, "verify", "verify", "Verify the active corpus (or a plan with --plan) using a verification profile")
    p.add_argument("--profile", required=True, metavar="PATH")
    p.add_argument("--plan", default=None, metavar="PLAN_ID")

    # consolidation
    cons = sub.add_parser("consolidation", help="Consolidation candidate audit and planning commands")
    _add_global_options(cons, suppress=True)
    cons_sub = _add_subparsers(cons, required=True)
    p = _leaf(cons_sub, "audit", "consolidation audit", "Audit index artifacts for consolidation candidates")
    p.add_argument("--output", default=None, metavar="PATH", help="write the full audit JSON report to PATH")
    p.add_argument("--database", default=None, metavar="DB")
    p.add_argument("--table", default=None, metavar="T")
    p.add_argument("--key", action="append", default=None, metavar="COL=VALUE")
    p.add_argument("--file", default=None, metavar="PATH")
    p.add_argument("--candidate-type", choices=CANDIDATE_TYPES, default=None, metavar="TYPE")
    p = _leaf(cons_sub, "show", "consolidation show", "Show one consolidation candidate in detail")
    p.add_argument("candidate_id", metavar="CANDIDATE_ID")
    p = _leaf(cons_sub, "plan", "consolidation plan", "Build a digest-bound consolidation plan from candidate ids")
    p.add_argument("--candidate", action="append", default=None, metavar="CANDIDATE_ID")
    p.add_argument("--strategy", choices=STRATEGIES, default="prune", metavar="STRATEGY", help="prune | remove-file | combine | split")
    p.add_argument("--target", default=None, metavar="ACTIVE_FILE")
    p.add_argument("--new-id", default=None, metavar="ID")
    p.add_argument("--reason", default=None, metavar="TEXT")
    p.add_argument("--expected-differences", default=None, metavar="PATH")
    p.add_argument("--batch", action="extend", nargs="+", default=None, metavar="IDS", help="batch candidate ids (comma or space separated)")

    # edit
    edit = sub.add_parser("edit", help="Manual edit planning commands")
    _add_global_options(edit, suppress=True)
    edit_sub = _add_subparsers(edit, required=True)
    p = _leaf(edit_sub, "plan", "edit plan", "Build a digest-bound manual edit plan from a unified diff patch")
    p.add_argument("--file", required=True, metavar="ACTIVE_FILE")
    p.add_argument("--patch", required=True, metavar="PATCH_PATH")
    p.add_argument("--reason", required=True, metavar="TEXT")
    p.add_argument("--expected-differences", default=None, metavar="PATH")

    # plan
    plan = sub.add_parser("plan", help="Inspect, verify and apply maintenance plans")
    _add_global_options(plan, suppress=True)
    plan_sub = _add_subparsers(plan, required=True)
    p = _leaf(plan_sub, "show", "plan show", "Show a plan with its digest, paths and diff preview")
    p.add_argument("plan_id", metavar="PLAN_ID")
    p = _leaf(plan_sub, "verify", "plan verify", "Verify a plan against a disposable verification profile")
    p.add_argument("plan_id", metavar="PLAN_ID")
    p.add_argument("--profile", required=True, metavar="PATH")
    p = _leaf(plan_sub, "apply", "plan apply", "Apply a plan (requires exact --approve-digest and non-empty --actor)")
    p.add_argument("plan_id", metavar="PLAN_ID")
    p.add_argument("--approve-digest", required=True, metavar="SHA256")
    p.add_argument("--actor", required=True, metavar="LABEL")
    p.add_argument("--reason", default=None, metavar="TEXT")

    # history
    hist = sub.add_parser("history", help="Maintenance history journal commands (read-only)")
    _add_global_options(hist, suppress=True)
    hist_sub = _add_subparsers(hist, required=True)
    _leaf(hist_sub, "list", "history list", "List history journal events")
    p = _leaf(hist_sub, "show", "history show", "Show events for one transaction or event id")
    p.add_argument("tx_id", metavar="TX")
    p = _leaf(hist_sub, "diff", "history diff", "Show before/after blob diff for one transaction")
    p.add_argument("tx_id", metavar="TX")
    _leaf(hist_sub, "verify", "history verify", "Verify the append-only history hash chain")

    # rollback
    rb = sub.add_parser("rollback", help="Plan, verify and apply rollbacks")
    _add_global_options(rb, suppress=True)
    rb_sub = _add_subparsers(rb, required=True)
    p = _leaf(rb_sub, "plan", "rollback plan", "Build and save a rollback plan for a committed transaction")
    p.add_argument("tx_id", metavar="TX")
    p = _leaf(rb_sub, "verify", "rollback verify", "Verify a rollback plan against a disposable verification profile")
    p.add_argument("plan_id", metavar="PLAN_ID")
    p.add_argument("--profile", required=True, metavar="PATH")
    p = _leaf(rb_sub, "apply", "rollback apply", "Apply a rollback plan (requires exact --approve-digest and non-empty --actor)")
    p.add_argument("plan_id", metavar="PLAN_ID")
    p.add_argument("--approve-digest", required=True, metavar="SHA256")
    p.add_argument("--actor", required=True, metavar="LABEL")

    # recovery
    rec = sub.add_parser("recovery", help="Transaction recovery status and exact-byte restore")
    _add_global_options(rec, suppress=True)
    rec_sub = _add_subparsers(rec, required=True)
    _leaf(rec_sub, "status", "recovery status", "Show incomplete/pending transaction recovery status (read-only)")
    p = _leaf(rec_sub, "restore", "recovery restore", "Restore the exact preimages of an incomplete transaction")
    p.add_argument("tx_id", metavar="TX")
    p.add_argument("--actor", default="owner", metavar="LABEL")

    # docs
    docs = sub.add_parser("docs", help="Human-readable generated migration catalogue commands")
    _add_global_options(docs, suppress=True)
    docs_sub = _add_subparsers(docs, required=True)
    _leaf(docs_sub, "generate", "docs generate", "Generate the human-readable catalogue and reports from a current index/ledger")
    _leaf(docs_sub, "verify", "docs verify", "Read-only verification of generated catalogue freshness, ownership, hashes and links")
    p = _leaf(docs_sub, "migration", "docs migration", "Show the generated report for one migration id or path")
    p.add_argument("migration", metavar="ID_OR_PATH")
    p = _leaf(docs_sub, "category", "docs category", "Show one generated category report")
    p.add_argument("category", metavar="CATEGORY")
    _leaf(docs_sub, "history", "docs history", "Show generated history report paths and transaction pages")

    return parser


# ---------------------------------------------------------------------------
# Dispatch table and entry point
# ---------------------------------------------------------------------------

HANDLERS: dict[str, Any] = {
    "build": _cmd_build,
    "check": _cmd_check,
    "stats": _cmd_stats,
    "list": _cmd_list,
    "table": _cmd_table,
    "record": _cmd_record,
    "column": _cmd_column,
    "explain": _cmd_explain,
    "overrides": _cmd_overrides,
    "conflicts": _cmd_conflicts,
    "dependencies": _cmd_dependencies,
    "coverage": _cmd_coverage,
    "verify": _cmd_verify,
    "consolidation audit": _cmd_consolidation_audit,
    "consolidation show": _cmd_consolidation_show,
    "consolidation plan": _cmd_consolidation_plan,
    "edit plan": _cmd_edit_plan,
    "plan show": _cmd_plan_show,
    "plan verify": _cmd_plan_verify,
    "plan apply": _cmd_plan_apply,
    "history list": _cmd_history_list,
    "history show": _cmd_history_show,
    "history diff": _cmd_history_diff,
    "history verify": _cmd_history_verify,
    "rollback plan": _cmd_rollback_plan,
    "rollback verify": _cmd_rollback_verify,
    "rollback apply": _cmd_rollback_apply,
    "recovery status": _cmd_recovery_status,
    "recovery restore": _cmd_recovery_restore,
    "docs generate": _cmd_docs_generate,
    "docs verify": _cmd_docs_verify,
    "docs migration": _cmd_docs_migration,
    "docs category": _cmd_docs_category,
    "docs history": _cmd_docs_history,
}


def main(argv: Sequence[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    json_requested = "--json" in raw_argv
    parser = build_parser()
    try:
        args = parser.parse_args(raw_argv)
    except CliUsageError as exc:
        if json_requested:
            return _emit_error(
                exc.code,
                exc.exit_code,
                exc.message,
                json_output=True,
                command=None,
                details=exc.details,
            )
        prefix = (exc.usage or "").rstrip("\n")
        text = (prefix + "\n" if prefix else "") + f"error [{exc.code}]: {exc.message}"
        _print_stderr(text)
        return exc.exit_code
    except SystemExit as exc:
        code = exc.code
        if code is None:
            return EXIT_OK
        if isinstance(code, int):
            return code
        return EXIT_INVALID

    json_output = bool(getattr(args, "json", False)) or json_requested
    command = getattr(args, "command", None)
    if not command:
        message = "a command is required; run with --help to list commands"
        usage = parser.format_usage()
        if json_output:
            return _emit_error(
                "missing_command",
                EXIT_INVALID,
                message,
                json_output=True,
                command=None,
                details={"usage": usage},
            )
        return _emit_error(
            "missing_command",
            EXIT_INVALID,
            message,
            json_output=False,
            command=None,
            human_prefix=usage,
        )

    try:
        config_mod = _lazy("config")
        cfg = config_mod.load_config(
            repo_root=getattr(args, "repo_root", None),
            config_path=getattr(args, "config", None),
        )
    except Exception as exc:
        return _emit_exception(exc, json_output=json_output, command=command)

    handler = HANDLERS.get(command)
    if handler is None:
        return _emit_error(
            "unknown_command",
            EXIT_INVALID,
            f"unknown command: {command}",
            json_output=json_output,
            command=command,
        )
    try:
        result = handler(args, cfg)
    except Exception as exc:
        return _emit_exception(exc, json_output=json_output, command=command)

    if not isinstance(result, CommandResult):
        result = CommandResult(result)
    if json_output:
        envelope = reporting.json_envelope(
            command,
            result.data,
            ok=(result.exit_code == EXIT_OK),
        )
        _print_stdout(reporting.render_json(envelope))
    else:
        text = result.human
        if not text:
            if result.data is not None:
                text = reporting.render_json(result.data)
            else:
                text = ""
        if text:
            _print_stdout(text)
    return result.exit_code


__all__ = ["main", "build_parser", "HANDLERS", "CliError", "CommandResult"]
