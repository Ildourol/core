"""Deterministic index storage, validation, coverage and read-only queries.

This module owns the on-disk generated index artifacts and the read-side
helpers used by the CLI and reporting layers:

* :func:`build_index` runs the full static pipeline (discovery -> parser with
  per-stream schema evolution -> dependencies -> lineage -> conflicts ->
  consolidation candidates -> coverage -> manifest) into a private staging
  directory and atomically swaps the generated directory only after every
  artifact validates.
* :func:`check_index` is strictly read-only and validates the manifest,
  artifact hashes/bytes, JSON/JSONL shapes, counts, scope paths, active-corpus
  staleness and the optional SQLite cache.
* :func:`load_index` validates the manifest and exposes JSONL artifacts as
  lazy iterables.
* ``query_*`` helpers read either the optional SQLite cache or, if the cache is
  missing or inconsistent, the canonical JSONL artifacts directly. SQLite is
  never authoritative and can be regenerated with :func:`rebuild_sqlite`.

Return shapes for query helpers (all include ``total``, ``limit``, ``offset``,
``count``, ``has_more`` and ``records`` unless noted):

* ``query_list``: migration records (filtered by database, native order).
* ``query_table``: operations touching a table.
* ``query_column``: lineage writes for a column in ``records`` plus bounded
  ``operations`` touching the column.
* ``query_record``: exact/possible operations, chronological lineage writes
  (paginated), final assignment/effective value with evidence label, and a
  coverage assessment that distinguishes "no indexed match" from incomplete
  coverage.
* ``query_overrides``: override edges.
* ``query_dependencies``: dependency edges filtered by migration, with summary.
* ``query_conflicts``: findings (suppressed findings remain visible).
* ``query_stats`` / ``query_coverage`` / ``coverage_report``: summaries.

No function in this module writes to ``sql/migrations`` or reads excluded
directories such as ``old_migrations``.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import dataclasses
import hashlib
import importlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
from typing import Any, Iterable, Iterator, Mapping, Sequence

from . import ORDERING_POLICY, PARSER_VERSION, SCHEMA_VERSION, TOOL_VERSION
from . import discovery as discovery_mod
from . import model
from .config import Config
from .ordering import flatten_order
from .sqlsplit import LineIndex
from .util import (
    ScopeError,
    assert_no_symlink_components,
    atomic_write_bytes,
    canonical_json,
    iter_jsonl,
    normalize_relpath,
    read_json,
    read_jsonl,
    sha256_bytes,
    sha256_file,
    sha256_text,
    validate_active_relpath,
)

STREAMS = ("world", "characters", "logon", "logs")
_STREAM_ORDER = {stream: idx for idx, stream in enumerate(STREAMS)}

MANIFEST_FILENAME = "manifest.json"
SQLITE_FILENAME = "index.sqlite"
SQLITE_CACHE_VERSION = "1"

REQUIRED_ARTIFACTS = (
    "migrations.jsonl",
    "operations.jsonl",
    "dependencies.jsonl",
    "findings.jsonl",
    "coverage.json",
    "lineage.jsonl",
    "overrides.jsonl",
    "consolidation_candidates.jsonl",
    "consolidation_report.json",
    "schema_catalog.json",
)

ALL_JSONL_ARTIFACTS = (
    "migrations.jsonl",
    "operations.jsonl",
    "dependencies.jsonl",
    "findings.jsonl",
    "lineage.jsonl",
    "overrides.jsonl",
    "final_assignments.jsonl",
    "consolidation_candidates.jsonl",
)

ALL_JSON_ARTIFACTS = (
    "coverage.json",
    "consolidation_report.json",
    "schema_catalog.json",
)

# Stale/missing conditions that should map to CLI exit code 3.
STALE_CODES = frozenset(
    {
        "stale_missing_manifest",
        "artifact_missing",
        "stale_missing_input",
        "stale_new_input",
        "stale_changed_input",
        "stale_corpus_digest",
        "stale_input_fingerprint",
        "config_fingerprint_mismatch",
        "schema_version_mismatch",
        "parser_version_mismatch",
        "ordering_policy_mismatch",
        "tool_version_mismatch",
        "runner_inventory_mismatch",
    }
)

_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_ABS_WIN = re.compile(r"^[A-Za-z]:[\\/]")

STAGE_MODULES = ("schema", "parser", "dependencies", "lineage", "conflicts", "consolidation")

RECORD_REQUIRED_KEYS: dict[str, tuple[str, ...]] = {
    "migrations.jsonl": (
        "id",
        "native_id",
        "database",
        "stream",
        "path",
        "sha256",
        "bytes",
        "runner_discovered",
        "runner_order",
        "guard_form",
        "ledger_ids",
        "markers",
        "statement_count",
        "inner_statement_count",
        "operation_count",
        "effective_operation_count",
        "unresolved_count",
        "parse_status",
        "encoding",
        "line_ending",
        "has_bom",
        "diagnostics",
    ),
    "operations.jsonl": (
        "id",
        "migration_id",
        "path",
        "database",
        "stream",
        "statement_ordinal",
        "operation_ordinal",
        "role",
        "effective",
        "kind",
        "writes",
        "reads",
        "selector",
        "condition",
        "parse_status",
        "confidence",
        "raw_excerpt",
        "source",
        "flags",
        "diagnostics",
    ),
    "dependencies.jsonl": (
        "id",
        "type",
        "from_operation",
        "to_operation",
        "from_migration",
        "to_migration",
        "provenance",
        "confidence",
        "reason",
    ),
    "findings.jsonl": (
        "id",
        "category",
        "severity",
        "confidence",
        "title",
        "explanation",
        "involved_operations",
        "involved_migrations",
        "source_locations",
        "suggested_review",
        "suppressed",
        "suppression",
    ),
    "consolidation_candidates.jsonl": (
        "id",
        "type",
        "classification",
        "proof_status",
        "status",
        "database",
        "table",
        "columns",
        "files",
        "involved_operations",
        "lineage",
        "original_sql",
        "proposed_edit",
        "source_spans",
        "dependency_edges",
        "eligibility",
        "confidence",
        "risks",
        "estimated_reduction",
        "required_verification",
        "recommendation",
        "blockers",
        "reason",
    ),
    "lineage.jsonl": (),
    "overrides.jsonl": (),
    "final_assignments.jsonl": (),
}


# ---------------------------------------------------------------------------
# Errors and issue containers
# ---------------------------------------------------------------------------


class StorageError(RuntimeError):
    """Base error for index storage problems."""


class IndexMissingError(StorageError, FileNotFoundError):
    """The index or one of its required artifacts does not exist."""


class IndexInvalidError(StorageError, ValueError):
    """The index manifest/artifact is malformed or structurally invalid."""


class IndexStaleError(StorageError):
    """The index does not match the active corpus or configuration."""


class SpanError(StorageError, ValueError):
    """An operation source span is invalid or cannot be read safely."""


class _Issue(dict):
    """Structured check issue that still prints as a readable message."""

    def __init__(self, code: str, message: str, **extra: Any) -> None:
        super().__init__(code=code, message=message, **extra)

    def __str__(self) -> str:  # pragma: no cover - convenience only
        return str(self.get("message") or self.get("code") or "")


# ---------------------------------------------------------------------------
# Low-level helpers
# ---------------------------------------------------------------------------


def _stage_modules() -> dict[str, Any]:
    """Import pipeline stages lazily.

    Errors are never swallowed: during development/final integration a missing
    module must fail loudly instead of silently producing a partial index.
    """
    package = __package__ or "migration_index"
    return {name: importlib.import_module(f".{name}", package) for name in STAGE_MODULES}


def _write_staged_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def _write_json_artifact(path: Path, obj: Any) -> dict[str, Any]:
    data = (canonical_json(obj) + "\n").encode("utf-8")
    _write_staged_bytes(path, data)
    return {"sha256": sha256_bytes(data), "bytes": len(data)}


def _write_jsonl_artifact(path: Path, rows: Iterable[Any]) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    hasher = hashlib.sha256()
    size = 0
    count = 0
    with path.open("wb") as handle:
        for row in rows:
            data = (canonical_json(row) + "\n").encode("utf-8")
            handle.write(data)
            hasher.update(data)
            size += len(data)
            count += 1
        handle.flush()
        os.fsync(handle.fileno())
    return {"sha256": hasher.hexdigest(), "bytes": size, "count": count}


def _input_fingerprint(input_map: Mapping[str, str]) -> str:
    canonical_map = {str(k): str(v) for k, v in sorted(input_map.items())}
    return sha256_text(canonical_json(canonical_map))


def _sorted_input_map(discovered: Iterable[Any]) -> dict[str, str]:
    return {m.relpath: m.sha256 for m in sorted(discovered, key=lambda x: x.relpath)}


def _validate_scope_child_path(relpath: Any, migrations_rel: str) -> str:
    """Validate a direct child path recorded in scope inventory.

    Scope inventory includes ignored directories (which are never traversed)
    and non-SQL children, so this is intentionally weaker than
    ``validate_active_relpath`` for the extension, but it still rejects
    traversal, absolute paths, nested paths and paths inside excluded
    directories (a direct child named ``old_migrations`` is only a record that
    the directory was not traversed).
    """
    raw = str(relpath)
    if not raw or raw.startswith("/") or raw.startswith("\\") or _ABS_WIN.match(raw):
        raise ScopeError(f"absolute or empty scope path rejected: {raw!r}")
    if "\\" in raw:
        raise ScopeError(f"non-canonical scope path rejected: {raw!r}")
    rel = normalize_relpath(raw)
    if not rel or rel.startswith("/") or (len(rel) > 1 and rel[1] == ":"):
        raise ScopeError(f"absolute or empty scope path rejected: {rel!r}")
    parts = rel.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ScopeError(f"path traversal or empty segment rejected: {raw!r}")
    active = normalize_relpath(migrations_rel).rstrip("/")
    active_parts = active.split("/") if active else []
    if len(parts) != len(active_parts) + 1 or parts[:-1] != active_parts:
        raise ScopeError(f"path is not a direct child of active migrations root: {raw!r}")
    return rel


def _find_absolute_paths(obj: Any, prefix: str = "") -> list[str]:
    """Find strings that look like absolute filesystem paths inside JSON data."""
    found: list[str] = []
    if isinstance(obj, dict):
        for key in sorted(obj.keys(), key=lambda x: str(x)):
            found.extend(_find_absolute_paths(obj[key], f"{prefix}.{key}" if prefix else str(key)))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            found.extend(_find_absolute_paths(item, f"{prefix}[{idx}]"))
    elif isinstance(obj, str):
        if (
            obj.startswith("/")
            or obj.startswith("\\\\")
            or _ABS_WIN.match(obj)
        ):
            found.append(prefix or "<root>")
    return found


def _manifest_structure_errors(manifest: Any, cfg: Config | None = None) -> list[_Issue]:
    errors: list[_Issue] = []
    if not isinstance(manifest, dict):
        return [_Issue("manifest_shape_error", "manifest must be a JSON object")]

    required = (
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
    )
    for key in required:
        if key not in manifest:
            errors.append(_Issue("manifest_shape_error", f"manifest is missing required field {key!r}", field=key))

    if "schema_version" in manifest and not isinstance(manifest["schema_version"], int):
        errors.append(_Issue("manifest_shape_error", "manifest.schema_version must be an integer", field="schema_version"))
    for key in ("tool_version", "parser_version", "ordering_policy", "generated_by_tool"):
        if key in manifest and not isinstance(manifest[key], str):
            errors.append(_Issue("manifest_shape_error", f"manifest.{key} must be a string", field=key))
    for key in ("config_fingerprint", "corpus_digest", "input_fingerprint", "schema_catalog_sha256"):
        if key in manifest:
            value = manifest[key]
            if not isinstance(value, str) or not _HEX64.fullmatch(value):
                errors.append(
                    _Issue("manifest_shape_error", f"manifest.{key} must be a 64-char sha256 hex string", field=key)
                )

    counts = manifest.get("counts")
    if not isinstance(counts, dict):
        if "counts" in manifest:
            errors.append(_Issue("manifest_shape_error", "manifest.counts must be an object", field="counts"))
    else:
        for key in ("files", "statements", "operations", "effective_operations", "unresolved_operations"):
            if key not in counts:
                errors.append(
                    _Issue("manifest_shape_error", f"manifest.counts is missing {key!r}", field=f"counts.{key}")
                )
        for key, value in counts.items():
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                errors.append(
                    _Issue(
                        "manifest_shape_error",
                        f"manifest.counts.{key} must be a non-negative integer",
                        field=f"counts.{key}",
                    )
                )

    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, dict):
        if "artifacts" in manifest:
            errors.append(_Issue("manifest_shape_error", "manifest.artifacts must be an object", field="artifacts"))
    else:
        for name, info in artifacts.items():
            if not isinstance(name, str) or not name:
                errors.append(_Issue("manifest_shape_error", "artifact names must be non-empty strings", field="artifacts"))
                continue
            if (
                "/" in name
                or "\\" in name
                or name in (".", "..")
                or name in (MANIFEST_FILENAME, SQLITE_FILENAME)
            ):
                errors.append(
                    _Issue(
                        "manifest_shape_error",
                        f"invalid artifact name in manifest: {name!r}",
                        field="artifacts",
                        artifact=name,
                    )
                )
            if not isinstance(info, dict):
                errors.append(
                    _Issue("manifest_shape_error", f"artifact entry {name!r} must be an object", artifact=name)
                )
                continue
            digest = info.get("sha256")
            size = info.get("bytes")
            if not isinstance(digest, str) or not _HEX64.fullmatch(digest):
                errors.append(
                    _Issue("manifest_shape_error", f"artifact {name!r} has invalid sha256", artifact=name)
                )
            if not isinstance(size, int) or isinstance(size, bool) or size < 0:
                errors.append(_Issue("manifest_shape_error", f"artifact {name!r} has invalid bytes", artifact=name))

    streams = manifest.get("streams")
    if not isinstance(streams, dict):
        if "streams" in manifest:
            errors.append(_Issue("manifest_shape_error", "manifest.streams must be an object", field="streams"))
    else:
        for stream in STREAMS:
            info = streams.get(stream)
            if not isinstance(info, dict):
                errors.append(
                    _Issue(
                        "manifest_shape_error",
                        f"manifest.streams is missing stream {stream!r}",
                        field="streams",
                        stream=stream,
                    )
                )
                continue
            for key in ("files", "bytes"):
                if key in info and (not isinstance(info[key], int) or isinstance(info[key], bool) or info[key] < 0):
                    errors.append(
                        _Issue(
                            "manifest_shape_error",
                            f"manifest.streams.{stream}.{key} must be a non-negative integer",
                            field=f"streams.{stream}.{key}",
                        )
                    )
            if "native_ids" in info and not isinstance(info["native_ids"], list):
                errors.append(
                    _Issue(
                        "manifest_shape_error",
                        f"manifest.streams.{stream}.native_ids must be a list",
                        field=f"streams.{stream}.native_ids",
                    )
                )

    scope = manifest.get("scope")
    if not isinstance(scope, dict):
        if "scope" in manifest:
            errors.append(_Issue("manifest_shape_error", "manifest.scope must be an object", field="scope"))
    else:
        for key in ("diagnostics", "ineligible", "ignored"):
            if not isinstance(scope.get(key), list):
                errors.append(
                    _Issue(
                        "manifest_shape_error",
                        f"manifest.scope.{key} must be a list",
                        field=f"scope.{key}",
                    )
                )

    inputs = manifest.get("inputs")
    if inputs is not None:
        if not isinstance(inputs, dict):
            errors.append(_Issue("manifest_shape_error", "manifest.inputs must be an object", field="inputs"))
        else:
            for path, digest in inputs.items():
                if not isinstance(path, str) or not isinstance(digest, str) or not _HEX64.fullmatch(digest):
                    errors.append(
                        _Issue(
                            "manifest_shape_error",
                            f"manifest.inputs entry for {path!r} is invalid",
                            field="inputs",
                        )
                    )

    for loc in _find_absolute_paths(manifest):
        errors.append(
            _Issue(
                "scope_violation",
                f"absolute path string found in manifest at {loc}",
                field=loc,
            )
        )
    if cfg is not None:
        root_text = str(cfg.repo_root)
        if root_text and root_text in canonical_json(manifest):
            errors.append(
                _Issue(
                    "scope_violation",
                    "manifest contains the absolute repository root path",
                    field="<manifest>",
                )
            )
    return errors


def _manifest_version_errors(manifest: Mapping[str, Any], expected_tool_version: str | None = None) -> list[_Issue]:
    errors: list[_Issue] = []
    if manifest.get("schema_version") != SCHEMA_VERSION:
        errors.append(
            _Issue(
                "schema_version_mismatch",
                f"manifest schema_version {manifest.get('schema_version')!r} != {SCHEMA_VERSION}",
                expected=SCHEMA_VERSION,
                actual=manifest.get("schema_version"),
            )
        )
    if manifest.get("parser_version") != PARSER_VERSION:
        errors.append(
            _Issue(
                "parser_version_mismatch",
                f"manifest parser_version {manifest.get('parser_version')!r} != {PARSER_VERSION}",
                expected=PARSER_VERSION,
                actual=manifest.get("parser_version"),
            )
        )
    if manifest.get("ordering_policy") != ORDERING_POLICY:
        errors.append(
            _Issue(
                "ordering_policy_mismatch",
                f"manifest ordering_policy {manifest.get('ordering_policy')!r} != {ORDERING_POLICY}",
                expected=ORDERING_POLICY,
                actual=manifest.get("ordering_policy"),
            )
        )
    tool_expected = expected_tool_version or TOOL_VERSION
    if manifest.get("tool_version") != tool_expected:
        errors.append(
            _Issue(
                "tool_version_mismatch",
                f"manifest tool_version {manifest.get('tool_version')!r} != {tool_expected}",
                expected=tool_expected,
                actual=manifest.get("tool_version"),
            )
        )
    return errors


# ---------------------------------------------------------------------------
# Build pipeline
# ---------------------------------------------------------------------------


def _resolve_schema_cfg(cfg: Config, staging: Path) -> Config:
    staging_catalog = staging / "schema_catalog.json"
    try:
        rel = staging_catalog.resolve().relative_to(cfg.repo_root).as_posix()
    except ValueError:
        rel = str(staging_catalog.resolve())
    return dataclasses.replace(cfg, schema_catalog_rel=rel)


def _prepare_schema_catalog(
    cfg: Config,
    staging: Path,
    schema_mod: Any,
    *,
    rebuild_schema: bool,
) -> dict[str, Any]:
    staging_catalog = staging / "schema_catalog.json"
    if not rebuild_schema and cfg.schema_catalog_path.is_file():
        try:
            _write_staged_bytes(staging_catalog, cfg.schema_catalog_path.read_bytes())
        except OSError:
            pass
    schema_cfg = _resolve_schema_cfg(cfg, staging)
    catalog = schema_mod.load_schema_catalog(schema_cfg, rebuild=rebuild_schema)
    if not isinstance(catalog, dict):
        raise StorageError("schema.load_schema_catalog returned a non-dict catalog")
    return catalog


def _merge_migration_record(migration: Any, pmeta: dict[str, Any], parsed: dict[str, Any], ops: list[dict[str, Any]]) -> dict[str, Any]:
    effective_count = sum(1 for op in ops if op.get("effective") is True)
    unresolved_count = sum(1 for op in ops if op.get("parse_status") == "unresolved")
    operation_count = len(ops)
    diagnostics: list[Any] = []
    for source in (pmeta.get("diagnostics") or [], parsed.get("diagnostics") or []):
        if isinstance(source, list):
            for item in source:
                if item not in diagnostics:
                    diagnostics.append(item)
    parse_status = pmeta.get("parse_status")
    if parse_status not in ("parsed", "partial", "unresolved"):
        if unresolved_count and operation_count and unresolved_count == operation_count:
            parse_status = "unresolved"
        elif unresolved_count or any(op.get("parse_status") == "partial" for op in ops):
            parse_status = "partial"
        else:
            parse_status = "parsed"
    flags = sorted({str(f) for f in list(getattr(migration, "flags", ()) or ()) + list(pmeta.get("flags") or [])})
    record: dict[str, Any] = {
        "id": migration.migration_id,
        "native_id": migration.native_id,
        "database": migration.database,
        "stream": migration.stream,
        "path": migration.relpath,
        "sha256": migration.sha256,
        "bytes": migration.bytes,
        "runner_discovered": True,
        "runner_order": migration.order_index,
        "guard_form": pmeta.get("guard_form", "none"),
        "ledger_ids": list(pmeta.get("ledger_ids") or []),
        "markers": list(pmeta.get("markers") or []),
        "statement_count": int(pmeta.get("statement_count", 0) or 0),
        "inner_statement_count": int(pmeta.get("inner_statement_count", 0) or 0),
        "operation_count": operation_count,
        "effective_operation_count": effective_count,
        "unresolved_count": unresolved_count,
        "parse_status": parse_status,
        "encoding": pmeta.get("encoding", "utf-8"),
        "line_ending": pmeta.get("line_ending", "lf"),
        "has_bom": bool(pmeta.get("has_bom", False)),
        "diagnostics": diagnostics,
        "flags": flags,
    }
    return record


def _run_parse_pipeline(
    cfg: Config,
    discovery: Any,
    modules: Mapping[str, Any],
    staging: Path,
    *,
    rebuild_schema: bool,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    schema_mod = modules["schema"]
    parser_mod = modules["parser"]

    catalog = _prepare_schema_catalog(cfg, staging, schema_mod, rebuild_schema=rebuild_schema)
    ordered = flatten_order(discovery)
    state_all = schema_mod.SchemaState.from_catalog(catalog)

    migration_records: list[dict[str, Any]] = []
    ordered_operations: list[tuple[tuple[int, int, int, int, int], dict[str, Any]]] = []

    for stream in STREAMS:
        state = state_all.for_database(stream)
        stream_migrations = [m for m in ordered if m.stream == stream]
        for migration in stream_migrations:
            parsed = parser_mod.parse_migration(migration, cfg)
            if not isinstance(parsed, dict):
                raise StorageError(f"parser returned non-dict for {migration.relpath}")
            raw_ops = parsed.get("operations")
            if raw_ops is None:
                raw_ops = []
            if not isinstance(raw_ops, list):
                raise StorageError(f"parser returned non-list operations for {migration.relpath}")
            ops = [op for op in raw_ops]
            for op in ops:
                if not isinstance(op, dict):
                    raise StorageError(f"parser returned non-dict operation for {migration.relpath}")
                state.refine_operation(op)
                state.apply_operation(op)
            pmeta = parsed.get("migration")
            if not isinstance(pmeta, dict):
                pmeta = {}
            record = _merge_migration_record(migration, pmeta, parsed, ops)
            migration_records.append(record)
            for parser_index, op in enumerate(ops):
                op.setdefault("migration_id", migration.migration_id)
                op.setdefault("path", migration.relpath)
                op.setdefault("database", migration.database)
                op.setdefault("stream", migration.stream)
                order_key = (
                    _STREAM_ORDER[stream],
                    migration.order_index,
                    int(op.get("statement_ordinal", 0) or 0),
                    int(op.get("operation_ordinal", 0) or 0),
                    parser_index,
                )
                ordered_operations.append((order_key, op))

    ordered_operations.sort(key=lambda item: item[0])
    operations = [item[1] for item in ordered_operations]
    return migration_records, operations, catalog


def _build_coverage(
    cfg: Config,
    discovery: Any,
    migration_records: list[dict[str, Any]],
    operations: list[dict[str, Any]],
    dependencies: list[dict[str, Any]],
    findings: list[dict[str, Any]],
    lineage: dict[str, Any],
    overrides: list[dict[str, Any]],
    final_assignments: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
    catalog: dict[str, Any],
    stage_diagnostics: Mapping[str, Any],
) -> dict[str, Any]:
    file_count = len(discovery.migrations)
    indexed_count = len(migration_records)
    parsed_files = sum(1 for rec in migration_records if rec.get("parse_status") == "parsed")
    partial_files = sum(1 for rec in migration_records if rec.get("parse_status") == "partial")
    unresolved_files = sum(1 for rec in migration_records if rec.get("parse_status") == "unresolved")

    files_section = {
        "discovered": file_count,
        "indexed": indexed_count,
        "parsed": parsed_files,
        "partial": partial_files,
        "unresolved": unresolved_files,
        "ineligible": len(discovery.ineligible),
        "ignored": len(discovery.ignored),
        "bytes": sum(int(rec.get("bytes", 0) or 0) for rec in migration_records),
        "denominator": file_count,
        "numerator": indexed_count,
        "all_discovered_indexed": indexed_count == file_count,
    }

    native_total = sum(int(rec.get("statement_count", 0) or 0) for rec in migration_records)
    inner_total = sum(int(rec.get("inner_statement_count", 0) or 0) for rec in migration_records)
    native_slots = set()
    inner_ops = 0
    for op in operations:
        stmt_ord = op.get("statement_ordinal")
        op_ord = op.get("operation_ordinal", 1)
        if isinstance(stmt_ord, int) and stmt_ord > 0:
            native_slots.add((op.get("migration_id"), stmt_ord))
        if isinstance(op_ord, int) and op_ord > 1:
            inner_ops += 1
    native_covered = min(native_total, len(native_slots)) if native_total else len(native_slots)
    statements_section = {
        "native": native_total,
        "inner": inner_total,
        "native_denominator": native_total,
        "native_covered": native_covered,
        "inner_denominator": inner_total,
        "inner_indexed_operations": inner_ops,
        "denominator": native_total + inner_total,
        "numerator": native_covered + inner_ops,
    }

    op_parsed = sum(1 for op in operations if op.get("parse_status") == "parsed")
    op_partial = sum(1 for op in operations if op.get("parse_status") == "partial")
    op_unresolved = sum(1 for op in operations if op.get("parse_status") == "unresolved")
    op_effective = sum(1 for op in operations if op.get("effective") is True)
    confidence_counts: dict[str, int] = {}
    kind_counts: dict[str, int] = {}
    role_counts: dict[str, int] = {}
    flag_counts: dict[str, int] = {}
    by_db: dict[str, dict[str, int]] = {
        stream: {
            "operations": 0,
            "effective_operations": 0,
            "unresolved_operations": 0,
            "parsed": 0,
            "partial": 0,
            "unresolved": 0,
        }
        for stream in STREAMS
    }
    unresolved_by_db: dict[str, int] = {stream: 0 for stream in STREAMS}
    unresolved_by_kind: dict[str, int] = {}
    unresolved_effective = 0
    insert_rows_truncated = 0
    in_values_truncated = 0
    truncated_ops = 0
    schema_key_evidence_ops = 0
    selector_types: dict[str, int] = {}
    ddl_actions: dict[str, int] = {}
    diagnostic_by_code: dict[str, int] = {}
    diagnostic_by_severity: dict[str, int] = {}
    parser_diagnostics_total = 0

    def add_diag(diag: Any) -> None:
        nonlocal parser_diagnostics_total
        if not isinstance(diag, dict):
            return
        parser_diagnostics_total += 1
        code = str(diag.get("code") or diag.get("type") or "unknown")
        sev = str(diag.get("severity") or "info")
        diagnostic_by_code[code] = diagnostic_by_code.get(code, 0) + 1
        diagnostic_by_severity[sev] = diagnostic_by_severity.get(sev, 0) + 1

    for rec in migration_records:
        for diag in rec.get("diagnostics") or []:
            add_diag(diag)

    for op in operations:
        kind = str(op.get("kind") or "unknown")
        role = str(op.get("role") or "unknown")
        db = str(op.get("database") or op.get("stream") or "unknown")
        conf = str(op.get("confidence") or "unresolved")
        status = str(op.get("parse_status") or "unresolved")
        kind_counts[kind] = kind_counts.get(kind, 0) + 1
        role_counts[role] = role_counts.get(role, 0) + 1
        confidence_counts[conf] = confidence_counts.get(conf, 0) + 1
        flag_truncated = False
        for flag in op.get("flags") or []:
            fs = str(flag)
            flag_counts[fs] = flag_counts.get(fs, 0) + 1
            if "truncat" in fs.lower():
                flag_truncated = True
        if db in by_db:
            bucket = by_db[db]
            bucket["operations"] += 1
            if op.get("effective") is True:
                bucket["effective_operations"] += 1
            if status == "unresolved":
                bucket["unresolved_operations"] += 1
                unresolved_by_db[db] = unresolved_by_db.get(db, 0) + 1
            if status in ("parsed", "partial", "unresolved"):
                bucket[status] += 1
        if status == "unresolved":
            unresolved_by_kind[kind] = unresolved_by_kind.get(kind, 0) + 1
            if op.get("effective") is True:
                unresolved_effective += 1
        for diag in op.get("diagnostics") or []:
            add_diag(diag)
        selector = op.get("selector")
        sel_type = "unknown"
        if isinstance(selector, dict):
            sel_type = str(selector.get("type") or "unknown")
            if selector.get("truncated"):
                in_values_truncated += 1
        selector_types[sel_type] = selector_types.get(sel_type, 0) + 1
        if op.get("schema_key_evidence"):
            schema_key_evidence_ops += 1
        insert = op.get("insert")
        trunc_here = flag_truncated
        if isinstance(insert, dict) and insert.get("rows_truncated"):
            insert_rows_truncated += 1
            trunc_here = True
        if isinstance(selector, dict) and selector.get("truncated"):
            trunc_here = True
        for diag in op.get("diagnostics") or []:
            if isinstance(diag, dict) and "truncat" in str(diag.get("code") or "").lower():
                trunc_here = True
        if trunc_here:
            truncated_ops += 1
        ddl = op.get("ddl")
        if isinstance(ddl, dict):
            action = str(ddl.get("action") or kind)
            ddl_actions[action] = ddl_actions.get(action, 0) + 1

    operations_section = {
        "total": len(operations),
        "effective": op_effective,
        "non_effective": len(operations) - op_effective,
        "parsed": op_parsed,
        "partial": op_partial,
        "unresolved": op_unresolved,
        "denominator": len(operations),
        "numerator": len(operations) - op_unresolved,
        "by_database": {stream: by_db[stream]["operations"] for stream in STREAMS},
        "by_kind": kind_counts,
        "by_role": role_counts,
        "confidence": confidence_counts,
    }
    unresolved_section = {
        "operations": op_unresolved,
        "partial_operations": op_partial,
        "effective_operations": unresolved_effective,
        "migrations": unresolved_files,
        "denominator": len(operations),
        "numerator": op_unresolved,
        "by_database": unresolved_by_db,
        "by_kind": unresolved_by_kind,
    }
    construct_counts: dict[str, Any] = dict(kind_counts)
    construct_counts.update(
        {
            "by_kind": kind_counts,
            "flags": flag_counts,
            "ddl_actions": ddl_actions,
            "updates": kind_counts.get("update", 0),
            "inserts": kind_counts.get("insert", 0) + kind_counts.get("insert_select", 0),
            "replaces": kind_counts.get("replace", 0),
            "deletes": kind_counts.get("delete", 0),
            "dynamic_sql_operations": (
                kind_counts.get("prepare", 0)
                + kind_counts.get("execute", 0)
                + kind_counts.get("deallocate", 0)
            ),
            "procedure_wrappers": (
                kind_counts.get("create_procedure", 0)
                + kind_counts.get("drop_procedure", 0)
                + kind_counts.get("call", 0)
            ),
            "ledger_guards": (
                kind_counts.get("ledger_guard", 0) + kind_counts.get("ledger_select", 0)
            ),
            "transactions": kind_counts.get("transaction", 0),
            "session_settings": kind_counts.get("session_setting", 0),
            "set_variables": kind_counts.get("set_variable", 0),
        }
    )

    truncation_section = {
        "insert_rows_truncated": insert_rows_truncated,
        "in_values_truncated": in_values_truncated,
        "truncated_operations": truncated_ops,
        "max_insert_rows": cfg.max_insert_rows,
        "max_in_values": cfg.max_in_values,
        "max_display_rows": cfg.max_display_rows,
    }

    key_resolution = {
        "with_schema_key_evidence": schema_key_evidence_ops,
        "without_schema_key_evidence": len(operations) - schema_key_evidence_ops,
        "selector_types": selector_types,
        "exact_key_selectors": selector_types.get("exact_single_key", 0)
        + selector_types.get("exact_composite_key", 0),
        "finite_key_sets": selector_types.get("finite_key_set", 0),
        "predicate_or_range": selector_types.get("predicate", 0) + selector_types.get("range", 0),
        "unproven_selectors": selector_types.get("all_rows", 0)
        + selector_types.get("unknown", 0)
        + selector_types.get("join_derived", 0)
        + selector_types.get("subquery_derived", 0),
    }

    dialect_diagnostic_codes = {
        code: count
        for code, count in diagnostic_by_code.items()
        if any(token in code.lower() for token in ("dialect", "executable", "quote", "charset", "delimiter", "dynamic", "comment"))
    }
    dialect_section = {
        "executable_comments": flag_counts.get("executable_comment", 0),
        "dynamic_sql_operations": construct_counts["dynamic_sql_operations"],
        "procedure_wrappers": construct_counts["procedure_wrappers"],
        "by_code": dialect_diagnostic_codes,
    }

    stage_diag_counts: dict[str, int] = {}
    for name, diags in stage_diagnostics.items():
        if isinstance(diags, list):
            stage_diag_counts[name] = len(diags)
        elif isinstance(diags, int):
            stage_diag_counts[name] = diags
        else:
            stage_diag_counts[name] = 0

    limitations: list[dict[str, Any]] = [
        {
            "code": "static_analysis_only",
            "severity": "info",
            "description": "The index reflects static analysis of active SQL files only; no database state is observed.",
        },
        {
            "code": "no_runtime_verification",
            "severity": "info",
            "description": "verified_effective_value is populated only when runtime evidence exists; normally it is null.",
        },
        {
            "code": "independent_database_streams",
            "severity": "info",
            "description": "Ordering is proven per database stream; no global ordering across independent streams is inferred.",
        },
        {
            "code": "bounded_insert_rows",
            "severity": "info",
            "description": f"Multi-row INSERT expansion is capped at {cfg.max_insert_rows} rows; truncation is reported.",
        },
        {
            "code": "bounded_in_values",
            "severity": "info",
            "description": f"IN-list value capture is capped at {cfg.max_in_values} values; truncation is reported.",
        },
    ]
    if op_unresolved:
        limitations.append(
            {
                "code": "unresolved_operations",
                "severity": "warning",
                "description": f"{op_unresolved} operation(s) could not be fully parsed and remain coverage gaps.",
            }
        )
    if op_partial:
        limitations.append(
            {
                "code": "partial_operations",
                "severity": "warning",
                "description": f"{op_partial} operation(s) were parsed only partially.",
            }
        )
    if truncation_section["truncated_operations"]:
        limitations.append(
            {
                "code": "truncated_operations",
                "severity": "warning",
                "description": f"{truncation_section['truncated_operations']} operation(s) hit configured row/IN-list bounds.",
            }
        )
    if not catalog or not any(isinstance(v, dict) and v for v in catalog.values()):
        limitations.append(
            {
                "code": "schema_catalog_empty",
                "severity": "warning",
                "description": "The schema catalog is empty; key resolution evidence may be missing.",
            }
        )
    if discovery.diagnostics:
        limitations.append(
            {
                "code": "discovery_diagnostics",
                "severity": "warning",
                "description": f"Discovery recorded {len(discovery.diagnostics)} scope/path diagnostic(s).",
            }
        )

    coverage = {
        "schema_version": SCHEMA_VERSION,
        "files": files_section,
        "statements": statements_section,
        "operations": operations_section,
        "unresolved": unresolved_section,
        "construct_counts": construct_counts,
        "parser_diagnostics": {
            "total": parser_diagnostics_total,
            "by_code": diagnostic_by_code,
            "by_severity": diagnostic_by_severity,
        },
        "dialect_diagnostics": dialect_section,
        "discovery_diagnostics": {
            "total": len(discovery.diagnostics),
            "by_code": _count_codes(discovery.diagnostics),
            "ineligible": len(discovery.ineligible),
            "ignored": len(discovery.ignored),
        },
        "truncation": truncation_section,
        "key_resolution": key_resolution,
        "stage_diagnostics": stage_diag_counts,
        "lineage": {
            "entries": len(lineage.get("entries") or []) if isinstance(lineage, dict) else 0,
            "overrides": len(overrides),
            "final_assignments": len(final_assignments),
            "diagnostics": len(lineage.get("diagnostics") or []) if isinstance(lineage, dict) else 0,
        },
        "findings": {"total": len(findings), "suppressed": sum(1 for f in findings if f.get("suppressed"))},
        "consolidation": {"candidates": len(candidates)},
        "limitations": limitations,
    }
    return coverage


def _count_codes(items: Iterable[Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in items:
        if isinstance(item, dict):
            code = str(item.get("code") or item.get("type") or "unknown")
            counts[code] = counts.get(code, 0) + 1
    return counts


def _rename_dir_retry(src: Path, dst: Path, *, attempts: int = 12) -> None:
    import time

    last_error: OSError | None = None
    for attempt in range(attempts):
        try:
            os.rename(src, dst)
            return
        except PermissionError as exc:
            last_error = exc
            time.sleep(0.25 * (attempt + 1))
        except OSError as exc:
            # Windows can report sharing violations briefly while AV/indexers
            # scan newly written files; retry only transient access errors.
            if getattr(exc, "winerror", None) not in (5, 32, 33):
                raise
            last_error = exc
            time.sleep(0.25 * (attempt + 1))
    assert last_error is not None
    raise last_error


def _replace_file_retry(src: Path, dst: Path, *, attempts: int = 12) -> None:
    import time

    last_error: OSError | None = None
    for attempt in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError as exc:
            last_error = exc
            time.sleep(0.25 * (attempt + 1))
        except OSError as exc:
            if getattr(exc, "winerror", None) not in (5, 32, 33):
                raise
            last_error = exc
            time.sleep(0.25 * (attempt + 1))
    assert last_error is not None
    raise last_error


def _swap_files_fallback(generated_dir: Path, staging_dir: Path, backup: Path | None) -> None:
    """File-level publish fallback for Windows directory-rename denials.

    All previous files must already be in ``backup`` (or not exist when
    ``backup is None``). New staged files are moved into place one by one. A
    failure removes newly installed files and restores every old file from the
    still-intact backup; on success the backup is deleted, so removed/stale
    files from the previous tree do not survive.
    """
    generated_dir.mkdir(parents=True, exist_ok=True)
    installed: list[Path] = []
    try:
        for src in sorted(staging_dir.rglob("*")):
            if not src.is_file():
                continue
            rel = src.relative_to(staging_dir)
            dst = generated_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            _replace_file_retry(src, dst)
            installed.append(dst)
        shutil.rmtree(staging_dir, ignore_errors=True)
        if backup is not None and backup.exists():
            shutil.rmtree(backup, ignore_errors=True)
    except BaseException:
        for path in reversed(installed):
            try:
                path.unlink()
            except OSError:
                pass
        if backup is not None and backup.exists():
            for old in sorted(backup.rglob("*")):
                if not old.is_file():
                    continue
                rel = old.relative_to(backup)
                target = generated_dir / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    _replace_file_retry(old, target)
                except OSError:
                    pass
        raise


def _swap_generated_dir(generated_dir: Path, staging_dir: Path) -> None:
    parent = generated_dir.parent
    backup = parent / f".{generated_dir.name}.backup-{os.getpid()}-{os.urandom(6).hex()}"
    had_old = generated_dir.exists() or generated_dir.is_symlink()
    if had_old:
        try:
            _rename_dir_retry(generated_dir, backup)
        except (PermissionError, OSError):
            backup.mkdir(parents=True, exist_ok=True)
            moved_old: list[tuple[Path, Path]] = []
            try:
                for old in sorted(generated_dir.rglob("*")):
                    if not old.is_file():
                        continue
                    rel = old.relative_to(generated_dir)
                    dst = backup / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    _rename_dir_retry(old, dst)
                    moved_old.append((old, dst))
                shutil.rmtree(generated_dir, ignore_errors=True)
            except BaseException:
                for old, dst in reversed(moved_old):
                    try:
                        old.parent.mkdir(parents=True, exist_ok=True)
                        _rename_dir_retry(dst, old)
                    except OSError:
                        pass
                raise
    try:
        _rename_dir_retry(staging_dir, generated_dir)
    except (PermissionError, OSError):
        # Windows may deny directory rename while scan/index handles are open;
        # fall back to a rollback-safe file-level publish.
        _swap_files_fallback(generated_dir, staging_dir, backup if had_old else None)
        return
    if had_old:
        shutil.rmtree(backup, ignore_errors=True)

def build_index(cfg: Config, *, write_sqlite: bool = True, rebuild_schema: bool = False) -> dict[str, Any]:
    """Run the full deterministic index pipeline and atomically publish it.

    All artifacts are written into a private staging directory next to the
    generated directory, validated (JSON round-trip, record shapes, hashes,
    counts, SQLite consistency), and only then swapped into place. Any failure
    leaves the previously published index completely untouched and removes the
    staging directory.

    ``write_sqlite=False`` omits ``index.sqlite`` from the published index
    (removing any previously published cache on a successful swap). The cache
    is derived and never authoritative.
    """
    modules = _stage_modules()

    discovery = discovery_mod.discover(cfg)
    generated_dir = cfg.generated_dir
    parent = generated_dir.parent
    parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{generated_dir.name}.staging-", dir=str(parent)))
    try:
        migration_records, operations, catalog = _run_parse_pipeline(
            cfg,
            discovery,
            modules,
            staging,
            rebuild_schema=rebuild_schema,
        )

        dependencies_mod = modules["dependencies"]
        deps_result = dependencies_mod.build_dependencies(operations, catalog, cfg)
        if not isinstance(deps_result, dict):
            raise StorageError("dependencies.build_dependencies returned a non-dict result")
        dependency_rows = list(deps_result.get("dependencies") or [])
        dep_diagnostics = list(deps_result.get("diagnostics") or [])

        def _call_optional_compact(func: Any, *args: Any) -> Any:
            try:
                return func(*args, compact=True)
            except TypeError as exc:
                if "compact" in str(exc):
                    return func(*args)
                raise

        lineage_mod = modules["lineage"]
        lineage = _call_optional_compact(
            lineage_mod.build_lineage, operations, dependency_rows, cfg
        )
        if not isinstance(lineage, dict):
            raise StorageError("lineage.build_lineage returned a non-dict result")
        lineage_entries = list(lineage.get("entries") or [])
        overrides = list(lineage.get("overrides") or [])
        final_assignments = list(lineage.get("final_assignments") or [])
        lineage_diagnostics = list(lineage.get("diagnostics") or [])

        conflicts_mod = modules["conflicts"]
        findings_raw = _call_optional_compact(
            conflicts_mod.build_findings, operations, lineage, dependency_rows, cfg
        )
        conflict_diagnostics: list[Any] = []
        if isinstance(findings_raw, dict) and "findings" in findings_raw:
            finding_rows = list(findings_raw.get("findings") or [])
            conflict_diagnostics = list(findings_raw.get("diagnostics") or [])
        elif isinstance(findings_raw, list):
            finding_rows = list(findings_raw)
        else:
            raise StorageError("conflicts.build_findings returned an unsupported result")

        consolidation_mod = modules["consolidation"]
        audit_result = _call_optional_compact(
            consolidation_mod.audit_candidates,
            operations, lineage, dependency_rows, finding_rows, cfg,
        )
        consolidation_diagnostics: list[Any] = []
        if isinstance(audit_result, dict):
            candidate_rows = list(audit_result.get("candidates") or [])
            report_obj = audit_result.get("report")
            if isinstance(report_obj, dict):
                report = dict(report_obj)
            else:
                report = {k: v for k, v in audit_result.items() if k != "candidates"}
            consolidation_diagnostics = list(audit_result.get("diagnostics") or [])
        elif isinstance(audit_result, list):
            candidate_rows = list(audit_result)
            report = {}
        else:
            raise StorageError("consolidation.audit_candidates returned an unsupported result")
        report.setdefault("candidate_count", len(candidate_rows))

        coverage = _build_coverage(
            cfg,
            discovery,
            migration_records,
            operations,
            dependency_rows,
            finding_rows,
            lineage,
            overrides,
            final_assignments,
            candidate_rows,
            catalog,
            {
                "discovery": discovery.diagnostics,
                "dependencies": dep_diagnostics,
                "lineage": lineage_diagnostics,
                "conflicts": conflict_diagnostics,
                "consolidation": consolidation_diagnostics,
            },
        )

        artifacts: dict[str, dict[str, Any]] = {}
        artifacts["schema_catalog.json"] = _write_json_artifact(staging / "schema_catalog.json", catalog)
        artifacts["migrations.jsonl"] = _write_jsonl_artifact(staging / "migrations.jsonl", migration_records)
        artifacts["operations.jsonl"] = _write_jsonl_artifact(staging / "operations.jsonl", operations)
        artifacts["dependencies.jsonl"] = _write_jsonl_artifact(staging / "dependencies.jsonl", dependency_rows)
        artifacts["findings.jsonl"] = _write_jsonl_artifact(staging / "findings.jsonl", finding_rows)
        artifacts["lineage.jsonl"] = _write_jsonl_artifact(staging / "lineage.jsonl", lineage_entries)
        artifacts["overrides.jsonl"] = _write_jsonl_artifact(staging / "overrides.jsonl", overrides)
        artifacts["final_assignments.jsonl"] = _write_jsonl_artifact(
            staging / "final_assignments.jsonl", final_assignments
        )
        artifacts["consolidation_candidates.jsonl"] = _write_jsonl_artifact(
            staging / "consolidation_candidates.jsonl", candidate_rows
        )
        artifacts["consolidation_report.json"] = _write_json_artifact(
            staging / "consolidation_report.json", report
        )
        artifacts["coverage.json"] = _write_json_artifact(staging / "coverage.json", coverage)

        input_map = _sorted_input_map(discovery.migrations)
        effective_ops = sum(1 for op in operations if op.get("effective") is True)
        unresolved_ops = sum(1 for op in operations if op.get("parse_status") == "unresolved")

        stream_counts: dict[str, dict[str, Any]] = {}
        for stream in STREAMS:
            stream_migrations = [m for m in discovery.streams.get(stream, [])]
            stream_record_ids = {m.migration_id for m in stream_migrations}
            stream_ops = [op for op in operations if op.get("stream") == stream or op.get("database") == stream]
            stream_counts[stream] = {
                "files": len(stream_migrations),
                "bytes": sum(m.bytes for m in stream_migrations),
                "statements": sum(
                    r["statement_count"]
                    for r in migration_records
                    if r.get("stream") == stream
                ),
                "inner_statements": sum(
                    r["inner_statement_count"]
                    for r in migration_records
                    if r.get("stream") == stream
                ),
                "operations": len(stream_ops),
                "effective_operations": sum(1 for op in stream_ops if op.get("effective") is True),
                "unresolved_operations": sum(
                    1 for op in stream_ops if op.get("parse_status") == "unresolved"
                ),
                "native_ids": [m.native_id for m in stream_migrations],
            }
            if stream_record_ids:
                pass

        counts = {
            "files": len(migration_records),
            "bytes": sum(int(rec.get("bytes", 0) or 0) for rec in migration_records),
            "statements": sum(int(rec.get("statement_count", 0) or 0) for rec in migration_records),
            "inner_statements": sum(int(rec.get("inner_statement_count", 0) or 0) for rec in migration_records),
            "operations": len(operations),
            "effective_operations": effective_ops,
            "unresolved_operations": unresolved_ops,
            "dependencies": len(dependency_rows),
            "findings": len(finding_rows),
            "overrides": len(overrides),
            "lineage_entries": len(lineage_entries),
            "final_assignments": len(final_assignments),
            "consolidation_candidates": len(candidate_rows),
        }

        scope_obj = {
            "active_root": discovery.active_root,
            "diagnostics": discovery.diagnostics,
            "ineligible": discovery.ineligible,
            "ignored": discovery.ignored,
            "counts": {
                "eligible": len(discovery.migrations),
                "ineligible": len(discovery.ineligible),
                "ignored": len(discovery.ignored),
            },
        }

        manifest: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "tool_version": TOOL_VERSION,
            "parser_version": PARSER_VERSION,
            "ordering_policy": ORDERING_POLICY,
            "config_fingerprint": cfg.config_fingerprint,
            "corpus_digest": discovery.corpus_digest(),
            "input_fingerprint": _input_fingerprint(input_map),
            "inputs": input_map,
            "counts": counts,
            "streams": stream_counts,
            "scope": scope_obj,
            "artifacts": {name: {"sha256": info["sha256"], "bytes": info["bytes"]} for name, info in sorted(artifacts.items())},
            "schema_catalog_sha256": artifacts["schema_catalog.json"]["sha256"],
            "generated_by_tool": "migration_index",
        }

        if write_sqlite:
            _write_sqlite_db(
                staging / SQLITE_FILENAME,
                {
                    "migrations": migration_records,
                    "operations": operations,
                    "findings": finding_rows,
                    "overrides": overrides,
                    "dependencies": dependency_rows,
                    "lineage": lineage_entries,
                    "final_assignments": final_assignments,
                    "candidates": candidate_rows,
                },
                manifest,
            )

        manifest_info = _write_json_artifact(staging / MANIFEST_FILENAME, manifest)

        # Validate everything in staging before any swap touches published data.
        stage_errors, stage_warnings, _ = _check_manifest_and_artifacts(cfg, staging, manifest)
        if (staging / SQLITE_FILENAME).exists():
            stage_errors.extend(_validate_sqlite_cache(staging, manifest))
        if stage_errors:
            detail = "; ".join(str(e) for e in stage_errors[:5])
            raise StorageError(f"built index failed staging validation: {detail}")

        _swap_generated_dir(generated_dir, staging)
        staging = None  # type: ignore[assignment]

        return {
            "ok": True,
            "schema_version": SCHEMA_VERSION,
            "tool_version": TOOL_VERSION,
            "parser_version": PARSER_VERSION,
            "ordering_policy": ORDERING_POLICY,
            "generated_rel": cfg.generated_rel,
            "manifest_sha256": manifest_info["sha256"],
            "corpus_digest": manifest["corpus_digest"],
            "input_fingerprint": manifest["input_fingerprint"],
            "config_fingerprint": cfg.config_fingerprint,
            "schema_catalog_sha256": manifest["schema_catalog_sha256"],
            "counts": manifest["counts"],
            "streams": manifest["streams"],
            "artifacts": sorted(manifest["artifacts"].keys()),
            "artifact_count": len(manifest["artifacts"]),
            "sqlite": bool(write_sqlite),
            "write_sqlite": bool(write_sqlite),
            "warnings": [str(w) for w in stage_warnings],
        }
    finally:
        if staging is not None and staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


# ---------------------------------------------------------------------------
# SQLite derived cache
# ---------------------------------------------------------------------------


def _op_tables(op: Mapping[str, Any]) -> set[str]:
    tables: set[str] = set()
    values: list[Any] = [op.get("table")]
    selector = op.get("selector")
    if isinstance(selector, dict):
        values.append(selector.get("table"))
        for src in selector.get("source_tables") or []:
            values.append(src)
    for write in op.get("writes") or []:
        if isinstance(write, dict):
            values.append(write.get("table"))
    for read in op.get("reads") or []:
        if isinstance(read, dict):
            values.append(read.get("table"))
    for value in values:
        if isinstance(value, str) and value.strip():
            tables.add(value.strip().lower())
    return tables


def _op_columns(op: Mapping[str, Any]) -> set[str]:
    cols: set[str] = set()

    def add(col: Any) -> None:
        if isinstance(col, str) and col.strip():
            value = col.strip().lower()
            if value != "*":
                cols.add(value)

    for write in op.get("writes") or []:
        if isinstance(write, dict):
            for col in write.get("columns") or []:
                add(col)
    for read in op.get("reads") or []:
        if isinstance(read, dict):
            for col in read.get("columns") or []:
                add(col)
    for assignment in op.get("assignments") or []:
        if isinstance(assignment, dict):
            add(assignment.get("column"))
    insert = op.get("insert")
    if isinstance(insert, dict):
        for col in insert.get("columns") or []:
            add(col)
        for row in insert.get("rows") or []:
            if isinstance(row, dict):
                for col in row.keys():
                    add(col)
    selector = op.get("selector")
    if isinstance(selector, dict):
        for key in ("columns", "key_columns", "equality_columns"):
            for col in selector.get(key) or []:
                add(col)
    return cols


def _operation_table_entries(op: Mapping[str, Any]) -> list[tuple[str, str]]:
    """(database, lowercase table) pairs this operation touches."""
    op_db = str(op.get("database") or op.get("stream") or "").lower()
    target_db = op.get("target_database")
    dbs = []
    if op_db:
        dbs.append(op_db)
    if isinstance(target_db, str) and target_db.strip() and target_db.strip().lower() not in dbs:
        dbs.append(target_db.strip().lower())
    tables = _op_tables(op)
    entries: list[tuple[str, str]] = []
    for db in dbs:
        for table in tables:
            entries.append((db, table))
    return entries


def _op_touches_table(op: Mapping[str, Any], database: str, table: str) -> bool:
    db = database.lower()
    table_l = table.lower()
    op_db = str(op.get("database") or op.get("stream") or "").lower()
    target_db = str(op.get("target_database") or "").lower()
    if op_db != db and target_db != db:
        return False
    return table_l in _op_tables(op)


def _op_touches_column(op: Mapping[str, Any], column: str) -> bool:
    cols = _op_columns(op)
    if not cols:
        return True  # table-level operation
    return column.lower() in cols


def _create_sqlite_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE migrations (
            ordinal INTEGER PRIMARY KEY,
            id TEXT NOT NULL,
            native_id TEXT NOT NULL,
            database TEXT NOT NULL,
            stream TEXT NOT NULL,
            path TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            parse_status TEXT,
            payload TEXT NOT NULL
        );
        CREATE INDEX idx_migrations_id ON migrations(id);
        CREATE INDEX idx_migrations_db ON migrations(database, ordinal);
        CREATE TABLE operations (
            ordinal INTEGER PRIMARY KEY,
            id TEXT NOT NULL,
            migration_id TEXT NOT NULL,
            database TEXT NOT NULL,
            stream TEXT NOT NULL,
            stream_order INTEGER NOT NULL,
            migration_order INTEGER NOT NULL,
            statement_ordinal INTEGER NOT NULL,
            operation_ordinal INTEGER NOT NULL,
            table_name_lower TEXT,
            kind TEXT,
            role TEXT,
            effective INTEGER NOT NULL,
            parse_status TEXT,
            confidence TEXT,
            payload TEXT NOT NULL
        );
        CREATE INDEX idx_operations_id ON operations(id);
        CREATE INDEX idx_operations_migration ON operations(migration_id);
        CREATE INDEX idx_operations_db_table ON operations(database, table_name_lower);
        CREATE INDEX idx_operations_kind ON operations(kind);
        CREATE INDEX idx_operations_status ON operations(parse_status);
        CREATE TABLE operation_tables (
            operation_id TEXT NOT NULL,
            database TEXT NOT NULL,
            table_name_lower TEXT NOT NULL,
            PRIMARY KEY (operation_id, database, table_name_lower)
        );
        CREATE INDEX idx_op_tables_lookup ON operation_tables(database, table_name_lower);
        CREATE TABLE operation_columns (
            operation_id TEXT NOT NULL,
            database TEXT NOT NULL,
            column_name_lower TEXT NOT NULL,
            PRIMARY KEY (operation_id, database, column_name_lower)
        );
        CREATE INDEX idx_op_columns_lookup ON operation_columns(database, column_name_lower);
        CREATE TABLE findings (
            ordinal INTEGER PRIMARY KEY,
            id TEXT NOT NULL,
            category TEXT,
            severity TEXT,
            database TEXT,
            table_name_lower TEXT,
            suppressed INTEGER NOT NULL,
            payload TEXT NOT NULL
        );
        CREATE INDEX idx_findings_id ON findings(id);
        CREATE INDEX idx_findings_severity ON findings(severity, ordinal);
        CREATE INDEX idx_findings_db ON findings(database, ordinal);
        CREATE TABLE overrides (
            ordinal INTEGER PRIMARY KEY,
            id TEXT,
            database TEXT,
            table_name_lower TEXT,
            kind TEXT,
            payload TEXT NOT NULL
        );
        CREATE INDEX idx_overrides_db ON overrides(database, ordinal);
        CREATE TABLE dependencies (
            ordinal INTEGER PRIMARY KEY,
            id TEXT NOT NULL,
            type TEXT,
            from_operation TEXT,
            to_operation TEXT,
            from_migration TEXT,
            to_migration TEXT,
            database TEXT,
            table_name_lower TEXT,
            provenance TEXT,
            payload TEXT NOT NULL
        );
        CREATE INDEX idx_dependencies_id ON dependencies(id);
        CREATE INDEX idx_dependencies_from_mig ON dependencies(from_migration);
        CREATE INDEX idx_dependencies_to_mig ON dependencies(to_migration);
        CREATE INDEX idx_dependencies_from_op ON dependencies(from_operation);
        CREATE INDEX idx_dependencies_to_op ON dependencies(to_operation);
        CREATE INDEX idx_dependencies_type ON dependencies(type);
        CREATE TABLE lineage (
            ordinal INTEGER PRIMARY KEY,
            event_id TEXT,
            migration_id TEXT,
            operation_id TEXT,
            database TEXT,
            table_name_lower TEXT,
            column_name_lower TEXT,
            key_signature TEXT,
            sequence INTEGER,
            scope TEXT,
            payload TEXT NOT NULL
        );
        CREATE INDEX idx_lineage_record ON lineage(database, table_name_lower, key_signature, column_name_lower, ordinal);
        CREATE INDEX idx_lineage_op ON lineage(operation_id);
        CREATE INDEX idx_lineage_migration ON lineage(migration_id);
        CREATE TABLE final_assignments (
            ordinal INTEGER PRIMARY KEY,
            database TEXT,
            table_name_lower TEXT,
            column_name_lower TEXT,
            key_signature TEXT,
            payload TEXT NOT NULL
        );
        CREATE INDEX idx_final_record ON final_assignments(database, table_name_lower, key_signature, column_name_lower);
        CREATE TABLE candidates (
            ordinal INTEGER PRIMARY KEY,
            id TEXT NOT NULL,
            type TEXT,
            status TEXT,
            database TEXT,
            table_name_lower TEXT,
            payload TEXT NOT NULL
        );
        CREATE INDEX idx_candidates_id ON candidates(id);
        CREATE INDEX idx_candidates_type ON candidates(type, ordinal);
        CREATE INDEX idx_candidates_status ON candidates(status, ordinal);
        CREATE INDEX idx_candidates_db ON candidates(database, ordinal);
        """
    )


def _write_sqlite_db(db_path: Path, data: Mapping[str, Sequence[dict[str, Any]]], manifest: Mapping[str, Any]) -> None:
    if db_path.exists():
        db_path.unlink()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA journal_mode=OFF")
        conn.execute("PRAGMA synchronous=OFF")
        conn.execute("PRAGMA page_size=4096")
        conn.execute("PRAGMA temp_store=MEMORY")
        _create_sqlite_schema(conn)

        migrations = list(data.get("migrations") or [])
        migration_order_map = {
            str(rec.get("id") or ""): int(rec.get("runner_order", 0) or 0)
            for rec in migrations
        }
        conn.executemany(
            "INSERT INTO migrations(ordinal,id,native_id,database,stream,path,sha256,parse_status,payload) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (
                (
                    idx,
                    str(rec.get("id") or ""),
                    str(rec.get("native_id") or ""),
                    str(rec.get("database") or ""),
                    str(rec.get("stream") or ""),
                    str(rec.get("path") or ""),
                    str(rec.get("sha256") or ""),
                    str(rec.get("parse_status") or ""),
                    canonical_json(rec),
                )
                for idx, rec in enumerate(migrations)
            ),
        )

        operations = list(data.get("operations") or [])

        def _op_rows() -> Iterator[tuple[Any, ...]]:
            for idx, op in enumerate(operations):
                op_id = str(op.get("id") or "")
                db = str(op.get("database") or op.get("stream") or "")
                stream = str(op.get("stream") or db)
                table_values = _op_tables(op)
                table_lower = None
                op_table = op.get("table")
                if isinstance(op_table, str) and op_table.strip():
                    table_lower = op_table.strip().lower()
                elif table_values:
                    table_lower = sorted(table_values)[0]
                yield (
                    idx,
                    op_id,
                    str(op.get("migration_id") or ""),
                    db,
                    stream,
                    _STREAM_ORDER.get(stream, 99),
                    migration_order_map.get(str(op.get("migration_id") or ""), 0),
                    int(op.get("statement_ordinal", 0) or 0),
                    int(op.get("operation_ordinal", 0) or 0),
                    table_lower,
                    str(op.get("kind") or ""),
                    str(op.get("role") or ""),
                    1 if op.get("effective") is True else 0,
                    str(op.get("parse_status") or ""),
                    str(op.get("confidence") or ""),
                    canonical_json(op),
                )

        def _op_table_rows() -> Iterator[tuple[str, str, str]]:
            for op in operations:
                op_id = str(op.get("id") or "")
                seen_tables: set[tuple[str, str]] = set()
                for db_name, table_name in _operation_table_entries(op):
                    key = (db_name, table_name)
                    if key not in seen_tables:
                        seen_tables.add(key)
                        yield (op_id, db_name, table_name)

        def _op_column_rows() -> Iterator[tuple[str, str, str]]:
            for op in operations:
                op_id = str(op.get("id") or "")
                cols = _op_columns(op) or {"*"}
                db_name = str(op.get("database") or op.get("stream") or "").lower()
                if not db_name:
                    continue
                for col in sorted(cols):
                    yield (op_id, db_name, col)

        conn.executemany(
            "INSERT INTO operations(ordinal,id,migration_id,database,stream,stream_order,migration_order,"
            "statement_ordinal,operation_ordinal,table_name_lower,kind,role,effective,parse_status,confidence,payload) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            _op_rows(),
        )
        conn.executemany(
            "INSERT OR IGNORE INTO operation_tables(operation_id,database,table_name_lower) VALUES (?,?,?)",
            _op_table_rows(),
        )
        conn.executemany(
            "INSERT OR IGNORE INTO operation_columns(operation_id,database,column_name_lower) VALUES (?,?,?)",
            _op_column_rows(),
        )

        for idx, finding in enumerate(data.get("findings") or []):
            conn.execute(
                "INSERT INTO findings(ordinal,id,category,severity,database,table_name_lower,suppressed,payload) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (
                    idx,
                    str(finding.get("id") or ""),
                    str(finding.get("category") or ""),
                    str(finding.get("severity") or ""),
                    _record_database(finding) or "",
                    str(finding.get("table") or "").lower(),
                    1 if finding.get("suppressed") else 0,
                    canonical_json(finding),
                ),
            )

        for idx, override in enumerate(data.get("overrides") or []):
            conn.execute(
                "INSERT INTO overrides(ordinal,id,database,table_name_lower,kind,payload) VALUES (?,?,?,?,?,?)",
                (
                    idx,
                    str(override.get("id") or "") if isinstance(override, dict) else "",
                    (_record_database(override) or "") if isinstance(override, dict) else "",
                    str(override.get("table") or "").lower() if isinstance(override, dict) else "",
                    str(override.get("kind") or override.get("type") or "") if isinstance(override, dict) else "",
                    canonical_json(override),
                ),
            )

        for idx, dep in enumerate(data.get("dependencies") or []):
            conn.execute(
                "INSERT INTO dependencies(ordinal,id,type,from_operation,to_operation,from_migration,to_migration,"
                "database,table_name_lower,provenance,payload) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    idx,
                    str(dep.get("id") or ""),
                    str(dep.get("type") or ""),
                    str(dep.get("from_operation") or ""),
                    str(dep.get("to_operation") or ""),
                    str(dep.get("from_migration") or ""),
                    str(dep.get("to_migration") or ""),
                    str(dep.get("database") or ""),
                    str(dep.get("table") or "").lower(),
                    str(dep.get("provenance") or ""),
                    canonical_json(dep),
                ),
            )

        for idx, entry in enumerate(data.get("lineage") or []):
            if not isinstance(entry, dict):
                conn.execute(
                    "INSERT INTO lineage(ordinal,payload) VALUES (?,?)", (idx, canonical_json(entry))
                )
                continue
            conn.execute(
                "INSERT INTO lineage(ordinal,event_id,migration_id,operation_id,database,table_name_lower,"
                "column_name_lower,key_signature,sequence,scope,payload) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    idx,
                    str(entry.get("id") or entry.get("event_id") or ""),
                    str(entry.get("migration_id") or ""),
                    str(entry.get("operation_id") or ""),
                    str(entry.get("database") or ""),
                    str(entry.get("table") or "").lower(),
                    str(entry.get("column") or "").lower(),
                    str(entry.get("key_signature") or ""),
                    int(entry.get("sequence", 0) or 0) if isinstance(entry.get("sequence", 0), int) else 0,
                    str(entry.get("scope") or ""),
                    canonical_json(entry),
                ),
            )

        for idx, fa in enumerate(data.get("final_assignments") or []):
            if not isinstance(fa, dict):
                conn.execute("INSERT INTO final_assignments(ordinal,payload) VALUES (?,?)", (idx, canonical_json(fa)))
                continue
            conn.execute(
                "INSERT INTO final_assignments(ordinal,database,table_name_lower,column_name_lower,key_signature,payload) "
                "VALUES (?,?,?,?,?,?)",
                (
                    idx,
                    str(fa.get("database") or ""),
                    str(fa.get("table") or "").lower(),
                    str(fa.get("column") or "").lower(),
                    str(fa.get("key_signature") or ""),
                    canonical_json(fa),
                ),
            )

        for idx, cand in enumerate(data.get("candidates") or []):
            conn.execute(
                "INSERT INTO candidates(ordinal,id,type,status,database,table_name_lower,payload) VALUES (?,?,?,?,?,?,?)",
                (
                    idx,
                    str(cand.get("id") or ""),
                    str(cand.get("type") or ""),
                    str(cand.get("status") or ""),
                    str(cand.get("database") or ""),
                    str(cand.get("table") or "").lower(),
                    canonical_json(cand),
                ),
            )

        meta = {
            "artifacts": canonical_json(manifest.get("artifacts") or {}),
            "cache_version": SQLITE_CACHE_VERSION,
            "config_fingerprint": str(manifest.get("config_fingerprint") or ""),
            "corpus_digest": str(manifest.get("corpus_digest") or ""),
            "input_fingerprint": str(manifest.get("input_fingerprint") or ""),
            "parser_version": str(manifest.get("parser_version") or ""),
            "schema_version": str(SCHEMA_VERSION),
            "tool_version": str(manifest.get("tool_version") or ""),
        }
        conn.executemany(
            "INSERT INTO meta(key,value) VALUES (?,?)",
            sorted(meta.items()),
        )
        conn.commit()
    finally:
        conn.close()


def _sqlite_tables(conn: sqlite3.Connection) -> set[str]:
    try:
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    except sqlite3.Error:
        return set()
    return {str(row[0]) for row in rows}


def _validate_sqlite_cache(gen_dir: Path, manifest: Mapping[str, Any]) -> list[_Issue]:
    errors: list[_Issue] = []
    path = gen_dir / SQLITE_FILENAME
    if not path.is_file():
        return errors
    try:
        conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    except sqlite3.Error as exc:
        return [_Issue("sqlite_corrupt", f"cannot open derived sqlite cache: {exc}", artifact=SQLITE_FILENAME)]
    try:
        conn.execute("PRAGMA query_only=ON")
        tables = _sqlite_tables(conn)
        required_tables = {
            "meta",
            "migrations",
            "operations",
            "operation_tables",
            "operation_columns",
            "findings",
            "overrides",
            "dependencies",
            "lineage",
            "final_assignments",
            "candidates",
        }
        missing_tables = sorted(required_tables - tables)
        if missing_tables:
            errors.append(
                _Issue(
                    "sqlite_inconsistent",
                    f"sqlite cache is missing tables: {', '.join(missing_tables)}",
                    artifact=SQLITE_FILENAME,
                )
            )
            return errors
        meta = dict(conn.execute("SELECT key,value FROM meta").fetchall())
        if meta.get("cache_version") != SQLITE_CACHE_VERSION:
            errors.append(_Issue("sqlite_inconsistent", "sqlite cache_version mismatch", artifact=SQLITE_FILENAME))
        if meta.get("schema_version") != str(SCHEMA_VERSION):
            errors.append(_Issue("sqlite_inconsistent", "sqlite schema_version mismatch", artifact=SQLITE_FILENAME))
        for key in ("corpus_digest", "config_fingerprint", "input_fingerprint"):
            if meta.get(key) != str(manifest.get(key) or ""):
                errors.append(_Issue("sqlite_inconsistent", f"sqlite {key} mismatch", artifact=SQLITE_FILENAME))
        if meta.get("artifacts") != canonical_json(manifest.get("artifacts") or {}):
            errors.append(_Issue("sqlite_inconsistent", "sqlite artifacts binding mismatch", artifact=SQLITE_FILENAME))
        counts = manifest.get("counts") if isinstance(manifest.get("counts"), dict) else {}
        expected_rows = {
            "migrations": counts.get("files"),
            "operations": counts.get("operations"),
            "dependencies": counts.get("dependencies"),
            "findings": counts.get("findings"),
            "overrides": counts.get("overrides"),
            "lineage": counts.get("lineage_entries"),
            "final_assignments": counts.get("final_assignments"),
            "candidates": counts.get("consolidation_candidates"),
        }
        for table, expected in expected_rows.items():
            if expected is None:
                continue
            actual = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            if actual != expected:
                errors.append(
                    _Issue(
                        "sqlite_inconsistent",
                        f"sqlite table {table} has {actual} rows but manifest expects {expected}",
                        artifact=SQLITE_FILENAME,
                        table=table,
                    )
                )
    except sqlite3.DatabaseError as exc:
        errors.append(_Issue("sqlite_corrupt", f"sqlite cache is malformed: {exc}", artifact=SQLITE_FILENAME))
    except sqlite3.Error as exc:
        errors.append(_Issue("sqlite_corrupt", f"sqlite cache read failed: {exc}", artifact=SQLITE_FILENAME))
    finally:
        conn.close()
    return errors


def rebuild_sqlite(cfg: Config) -> dict[str, Any]:
    """Rebuild ``index.sqlite`` deterministically from canonical JSONL artifacts.

    The cache is derived; this function never changes the manifest or any
    canonical artifact. It writes atomically so a failed rebuild leaves any
    prior cache untouched.
    """
    manifest = _load_manifest(cfg)
    gen_dir = cfg.generated_dir
    data = {
        "migrations": list(_iter_artifact_jsonl(cfg, manifest, "migrations.jsonl")),
        "operations": list(_iter_artifact_jsonl(cfg, manifest, "operations.jsonl")),
        "findings": list(_iter_artifact_jsonl(cfg, manifest, "findings.jsonl")),
        "overrides": list(_iter_artifact_jsonl_optional(cfg, manifest, "overrides.jsonl")),
        "dependencies": list(_iter_artifact_jsonl(cfg, manifest, "dependencies.jsonl")),
        "lineage": list(_iter_artifact_jsonl_optional(cfg, manifest, "lineage.jsonl")),
        "final_assignments": list(_iter_artifact_jsonl_optional(cfg, manifest, "final_assignments.jsonl")),
        "candidates": list(
            _iter_artifact_jsonl_optional(cfg, manifest, "consolidation_candidates.jsonl")
        ),
    }
    gen_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".index.sqlite.", suffix=".tmp", dir=str(gen_dir))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        _write_sqlite_db(tmp_path, data, manifest)
        # Validate against the manifest before atomically replacing the cache.
        conn = sqlite3.connect(tmp_path)
        try:
            actual_meta = dict(conn.execute("SELECT key,value FROM meta").fetchall())
            actual_counts = {
                table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in (
                    "migrations",
                    "operations",
                    "dependencies",
                    "findings",
                    "overrides",
                    "lineage",
                    "final_assignments",
                    "candidates",
                )
            }
        finally:
            conn.close()
        if actual_meta.get("artifacts") != canonical_json(manifest.get("artifacts") or {}):
            raise StorageError("rebuilt sqlite cache is not bound to the manifest artifacts")
        counts = manifest.get("counts") if isinstance(manifest.get("counts"), dict) else {}
        expected_map = {
            "migrations": counts.get("files"),
            "operations": counts.get("operations"),
            "dependencies": counts.get("dependencies"),
            "findings": counts.get("findings"),
            "overrides": counts.get("overrides"),
            "lineage": counts.get("lineage_entries"),
            "final_assignments": counts.get("final_assignments"),
            "candidates": counts.get("consolidation_candidates"),
        }
        for table, expected in expected_map.items():
            if expected is not None and actual_counts[table] != expected:
                raise StorageError(
                    f"rebuilt sqlite cache row count mismatch for {table}: {actual_counts[table]} != {expected}"
                )
        final_bytes = tmp_path.read_bytes()
        atomic_write_bytes(gen_dir / SQLITE_FILENAME, final_bytes)
        return {
            "ok": True,
            "artifact": SQLITE_FILENAME,
            "bytes": len(final_bytes),
            "sha256": sha256_bytes(final_bytes),
            "regenerated": True,
        }
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


# ---------------------------------------------------------------------------
# Manifest and artifact reading helpers
# ---------------------------------------------------------------------------


def _load_manifest(cfg: Config) -> dict[str, Any]:
    path = cfg.generated_dir / MANIFEST_FILENAME
    if not path.is_file():
        raise IndexMissingError(f"index manifest not found: {cfg.generated_rel}/{MANIFEST_FILENAME}")
    try:
        manifest = read_json(path)
    except (OSError, ValueError) as exc:
        raise IndexInvalidError(f"cannot read index manifest: {exc}") from exc
    if not isinstance(manifest, dict):
        raise IndexInvalidError("index manifest must be a JSON object")
    errors = _manifest_structure_errors(manifest, cfg)
    if manifest.get("schema_version") != SCHEMA_VERSION:
        errors.append(
            _Issue(
                "schema_version_mismatch",
                f"manifest schema_version {manifest.get('schema_version')!r} != {SCHEMA_VERSION}",
            )
        )
    if errors:
        raise IndexInvalidError("; ".join(str(e) for e in errors[:5]))
    return manifest


def _iter_artifact_jsonl(cfg: Config, manifest: Mapping[str, Any], name: str) -> Iterator[Any]:
    artifacts = manifest.get("artifacts") if isinstance(manifest.get("artifacts"), dict) else {}
    if name not in artifacts:
        raise IndexMissingError(f"index artifact not listed in manifest: {name}")
    path = cfg.generated_dir / name
    if not path.is_file():
        raise IndexMissingError(f"index artifact missing: {cfg.generated_rel}/{name}")
    try:
        for row in iter_jsonl(path):
            yield row
    except ValueError as exc:
        raise IndexInvalidError(f"cannot parse {name}: {exc}") from exc
    except OSError as exc:
        raise IndexMissingError(f"cannot read {name}: {exc}") from exc


def _iter_artifact_jsonl_optional(cfg: Config, manifest: Mapping[str, Any], name: str) -> Iterator[Any]:
    artifacts = manifest.get("artifacts") if isinstance(manifest.get("artifacts"), dict) else {}
    if name not in artifacts:
        return
    path = cfg.generated_dir / name
    if not path.is_file():
        raise IndexMissingError(f"index artifact missing: {cfg.generated_rel}/{name}")
    yield from _iter_artifact_jsonl(cfg, manifest, name)


def _read_json_artifact(cfg: Config, manifest: Mapping[str, Any], name: str) -> Any:
    artifacts = manifest.get("artifacts") if isinstance(manifest.get("artifacts"), dict) else {}
    if name not in artifacts:
        raise IndexMissingError(f"index artifact not listed in manifest: {name}")
    path = cfg.generated_dir / name
    if not path.is_file():
        raise IndexMissingError(f"index artifact missing: {cfg.generated_rel}/{name}")
    try:
        return read_json(path)
    except ValueError as exc:
        raise IndexInvalidError(f"cannot parse {name}: {exc}") from exc
    except OSError as exc:
        raise IndexMissingError(f"cannot read {name}: {exc}") from exc


def _open_sqlite(cfg: Config, manifest: Mapping[str, Any]) -> sqlite3.Connection | None:
    path = cfg.generated_dir / SQLITE_FILENAME
    if not path.is_file():
        return None
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        conn.execute("PRAGMA query_only=ON")
        tables = _sqlite_tables(conn)
        required = {
            "meta",
            "migrations",
            "operations",
            "operation_tables",
            "operation_columns",
            "findings",
            "overrides",
            "dependencies",
            "lineage",
            "final_assignments",
            "candidates",
        }
        if not required.issubset(tables):
            conn.close()
            return None
        meta = dict(conn.execute("SELECT key,value FROM meta").fetchall())
        if meta.get("cache_version") != SQLITE_CACHE_VERSION:
            conn.close()
            return None
        if meta.get("schema_version") != str(SCHEMA_VERSION):
            conn.close()
            return None
        if meta.get("corpus_digest") != str(manifest.get("corpus_digest") or ""):
            conn.close()
            return None
        if meta.get("config_fingerprint") != str(manifest.get("config_fingerprint") or ""):
            conn.close()
            return None
        if meta.get("input_fingerprint") != str(manifest.get("input_fingerprint") or ""):
            conn.close()
            return None
        if meta.get("artifacts") != canonical_json(manifest.get("artifacts") or {}):
            conn.close()
            return None
        return conn
    except sqlite3.Error:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass
        return None


def _sqlite_payloads(conn: sqlite3.Connection, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
    return [json.loads(row[0]) for row in conn.execute(sql, params).fetchall()]


class _LazyJSONL:
    """Lazy JSONL reader returned by :func:`load_index`."""

    def __init__(self, path: Path, *, name: str, missing_ok: bool = False) -> None:
        self.path = path
        self.name = name
        self.missing_ok = missing_ok
        self._items: list[Any] | None = None

    def _load(self) -> list[Any]:
        if self._items is None:
            if not self.path.is_file():
                if self.missing_ok:
                    self._items = []
                else:
                    raise IndexMissingError(f"index artifact missing: {self.name}")
            else:
                try:
                    self._items = read_jsonl(self.path)
                except ValueError as exc:
                    raise IndexInvalidError(f"cannot parse {self.name}: {exc}") from exc
                except OSError as exc:
                    raise IndexMissingError(f"cannot read {self.name}: {exc}") from exc
        return self._items

    def __iter__(self) -> Iterator[Any]:
        return iter(self._load())

    def __len__(self) -> int:
        return len(self._load())

    def __getitem__(self, item: Any) -> Any:
        return self._load()[item]

    def __bool__(self) -> bool:
        return bool(self._load())

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        loaded = "loaded" if self._items is not None else "lazy"
        return f"<LazyJSONL {self.name} {loaded}>"


def load_index(cfg: Config) -> dict[str, Any]:
    """Validate the manifest and expose canonical artifacts.

    JSONL artifacts are returned as lazy iterables (materialized on first
    access); small JSON artifacts are loaded directly. Active-corpus staleness
    is not checked here (use :func:`check_index`).
    """
    manifest = _load_manifest(cfg)
    generated = cfg.generated_dir
    artifacts = manifest.get("artifacts") if isinstance(manifest.get("artifacts"), dict) else {}
    for name in REQUIRED_ARTIFACTS:
        if name not in artifacts:
            raise IndexInvalidError(f"manifest artifacts is missing required artifact {name!r}")
        if not (generated / name).is_file():
            raise IndexMissingError(f"index artifact missing: {cfg.generated_rel}/{name}")

    def lazy(name: str, *, required: bool = False) -> _LazyJSONL:
        path = generated / name
        if required and not path.is_file():
            raise IndexMissingError(f"index artifact missing: {cfg.generated_rel}/{name}")
        return _LazyJSONL(path, name=name, missing_ok=not required and name not in artifacts)

    def maybe_json(name: str, required: bool = True) -> Any:
        if name not in artifacts or not (generated / name).is_file():
            if required:
                raise IndexInvalidError(f"index artifact missing: {name}")
            return None
        return _read_json_artifact(cfg, manifest, name)

    result: dict[str, Any] = {
        "manifest": manifest,
        "generated_dir": str(generated),
        "artifacts": {name: generated / name for name in artifacts},
        "migrations": lazy("migrations.jsonl", required=True),
        "operations": lazy("operations.jsonl", required=True),
        "dependencies": lazy("dependencies.jsonl", required=True),
        "findings": lazy("findings.jsonl", required=True),
        "lineage": lazy("lineage.jsonl", required=False),
        "overrides": lazy("overrides.jsonl", required=False),
        "final_assignments": lazy("final_assignments.jsonl", required=False),
        "consolidation_candidates": lazy("consolidation_candidates.jsonl", required=False),
        "coverage": maybe_json("coverage.json", required=True),
        "consolidation_report": maybe_json("consolidation_report.json", required=False),
        "schema_catalog": maybe_json("schema_catalog.json", required=True),
    }
    result["candidates"] = result["consolidation_candidates"]
    return result


# ---------------------------------------------------------------------------
# Check / validation
# ---------------------------------------------------------------------------


def _check_artifact_record(name: str, obj: Any, index: int, stats: dict[str, Any], issues: list[_Issue], error_budget: list[int]) -> None:
    if not isinstance(obj, dict):
        if error_budget[0] > 0:
            issues.append(
                _Issue(
                    "artifact_shape_error",
                    f"{name}: record {index} must be a JSON object",
                    artifact=name,
                    record=index,
                )
            )
            error_budget[0] -= 1
        return
    required = RECORD_REQUIRED_KEYS.get(name)
    if required is None:
        return
    missing = [key for key in required if key not in obj]
    if missing:
        if error_budget[0] > 0:
            issues.append(
                _Issue(
                    "artifact_shape_error",
                    f"{name}: record {index} is missing required fields: {', '.join(missing)}",
                    artifact=name,
                    record=index,
                    missing=missing,
                )
            )
            error_budget[0] -= 1
        return

    if name == "migrations.jsonl":
        valid = True
        if obj.get("database") not in STREAMS or obj.get("stream") not in STREAMS:
            valid = False
        if obj.get("parse_status") not in ("parsed", "partial", "unresolved"):
            valid = False
        if not isinstance(obj.get("sha256"), str) or not _HEX64.fullmatch(obj["sha256"]):
            valid = False
        if not valid and error_budget[0] > 0:
            issues.append(
                _Issue(
                    "artifact_shape_error",
                    f"{name}: record {index} has invalid enum/field values",
                    artifact=name,
                    record=index,
                )
            )
            error_budget[0] -= 1
        rec_id = str(obj.get("id") or "")
        if rec_id in stats["seen_migration_ids"] and error_budget[0] > 0:
            issues.append(
                _Issue(
                    "duplicate_record_id",
                    f"{name}: duplicate migration id {rec_id!r}",
                    artifact=name,
                )
            )
            error_budget[0] -= 1
        stats["seen_migration_ids"].add(rec_id)
        stats["migrations"] += 1
        stats["migration_bytes"] += int(obj.get("bytes", 0) or 0)
        for key in ("statement_count", "inner_statement_count", "operation_count", "effective_operation_count", "unresolved_count"):
            value = obj.get(key)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                if error_budget[0] > 0:
                    issues.append(
                        _Issue(
                            "artifact_shape_error",
                            f"{name}: record {index} field {key} must be a non-negative integer",
                            artifact=name,
                            record=index,
                        )
                    )
                    error_budget[0] -= 1
                value = 0
            if key == "statement_count":
                stats["statements"] += value
            elif key == "inner_statement_count":
                stats["inner_statements"] += value
            elif key == "operation_count":
                stats["migration_operation_sum"] += value
            elif key == "effective_operation_count":
                stats["migration_effective_sum"] += value
            elif key == "unresolved_count":
                stats["migration_unresolved_sum"] += value
        stats["migration_records"].append(
            {
                "id": rec_id,
                "native_id": str(obj.get("native_id") or ""),
                "database": str(obj.get("database") or ""),
                "stream": str(obj.get("stream") or ""),
                "path": str(obj.get("path") or ""),
                "sha256": str(obj.get("sha256") or ""),
                "bytes": int(obj.get("bytes", 0) or 0),
                "runner_order": int(obj.get("runner_order", 0) or 0)
                if isinstance(obj.get("runner_order", 0), int)
                else 0,
                "statement_count": int(obj.get("statement_count", 0) or 0),
                "inner_statement_count": int(obj.get("inner_statement_count", 0) or 0),
                "operation_count": int(obj.get("operation_count", 0) or 0),
                "effective_operation_count": int(obj.get("effective_operation_count", 0) or 0),
                "unresolved_count": int(obj.get("unresolved_count", 0) or 0),
                "parse_status": str(obj.get("parse_status") or ""),
                "encoding": str(obj.get("encoding") or "utf-8"),
                "line_ending": str(obj.get("line_ending") or ""),
                "has_bom": bool(obj.get("has_bom")),
            }
        )
    elif name == "operations.jsonl":
        stats["operations"] += 1
        if obj.get("effective") is True:
            stats["effective_operations"] += 1
        if obj.get("parse_status") == "unresolved":
            stats["unresolved_operations"] += 1
        op_stream = str(obj.get("stream") or obj.get("database") or "")
        if op_stream in stats["ops_by_stream"]:
            bucket = stats["ops_by_stream"][op_stream]
            bucket["operations"] += 1
            if obj.get("effective") is True:
                bucket["effective_operations"] += 1
            if obj.get("parse_status") == "unresolved":
                bucket["unresolved_operations"] += 1
        op_id = str(obj.get("id") or "")
        if op_id in stats["seen_operation_ids"] and error_budget[0] > 0:
            issues.append(
                _Issue("duplicate_record_id", f"{name}: duplicate operation id {op_id!r}", artifact=name)
            )
            error_budget[0] -= 1
        stats["seen_operation_ids"].add(op_id)
        valid = True
        if obj.get("database") not in STREAMS or obj.get("stream") not in STREAMS:
            valid = False
        if obj.get("parse_status") not in ("parsed", "partial", "unresolved"):
            valid = False
        if obj.get("confidence") not in model.EVIDENCE_LEVELS:
            valid = False
        if not isinstance(obj.get("effective"), bool):
            valid = False
        selector = obj.get("selector")
        if not isinstance(selector, dict) or not isinstance(selector.get("type"), str):
            valid = False
        source = obj.get("source")
        if not isinstance(source, dict) or not all(
            key in source
            for key in ("start_line", "end_line", "start_offset", "end_offset", "statement_sha256")
        ):
            valid = False
        if not isinstance(obj.get("writes"), list) or not isinstance(obj.get("reads"), list):
            valid = False
        if not valid and error_budget[0] > 0:
            issues.append(
                _Issue(
                    "artifact_shape_error",
                    f"{name}: record {index} has invalid enum/field values",
                    artifact=name,
                    record=index,
                )
            )
            error_budget[0] -= 1
    elif name == "dependencies.jsonl":
        stats["dependencies"] += 1
        if not isinstance(obj.get("id"), str) or not obj.get("id"):
            if error_budget[0] > 0:
                issues.append(
                    _Issue("artifact_shape_error", f"{name}: record {index} missing dependency id", artifact=name)
                )
                error_budget[0] -= 1
    elif name == "findings.jsonl":
        stats["findings"] += 1
        severity = obj.get("severity")
        stats["findings_by_severity"][str(severity)] = stats["findings_by_severity"].get(str(severity), 0) + 1
        if obj.get("suppressed") is True:
            stats["findings_suppressed"] += 1
        valid = True
        if severity not in model.FINDING_SEVERITIES:
            valid = False
        if not isinstance(obj.get("suppressed"), bool):
            valid = False
        for key in ("involved_operations", "involved_migrations", "source_locations"):
            if not isinstance(obj.get(key), list):
                valid = False
        if not valid and error_budget[0] > 0:
            issues.append(
                _Issue(
                    "artifact_shape_error",
                    f"{name}: record {index} has invalid enum/field values",
                    artifact=name,
                    record=index,
                )
            )
            error_budget[0] -= 1
    elif name == "consolidation_candidates.jsonl":
        stats["consolidation_candidates"] += 1
        status = str(obj.get("status") or "")
        ctype = str(obj.get("type") or "")
        stats["candidates_by_status"][status] = stats["candidates_by_status"].get(status, 0) + 1
        stats["candidates_by_type"][ctype] = stats["candidates_by_type"].get(ctype, 0) + 1
        valid = True
        if obj.get("proof_status") not in ("proven", "unresolved", "blocked"):
            valid = False
        if obj.get("status") not in ("detected", "proven", "eligible", "blocked", "unresolved"):
            valid = False
        if obj.get("type") not in (
            "fully_superseded_file",
            "partially_superseded_file",
            "exact_duplicate",
            "same_value_rewrite",
            "merge_candidate",
            "correction_chain",
            "manual_review",
        ):
            valid = False
        if not valid and error_budget[0] > 0:
            issues.append(
                _Issue(
                    "artifact_shape_error",
                    f"{name}: record {index} has invalid enum/field values",
                    artifact=name,
                    record=index,
                )
            )
            error_budget[0] -= 1
    elif name == "lineage.jsonl":
        stats["lineage_entries"] += 1
    elif name == "overrides.jsonl":
        stats["overrides"] += 1
    elif name == "final_assignments.jsonl":
        stats["final_assignments"] += 1


def _scan_jsonl_artifact(
    path: Path,
    name: str,
    stats: dict[str, Any],
    issues: list[_Issue],
    error_budget: list[int],
) -> tuple[str, int, int]:
    hasher = hashlib.sha256()
    size = 0
    count = 0
    line_no = 0
    try:
        with path.open("rb") as handle:
            for raw in handle:
                line_no += 1
                size += len(raw)
                hasher.update(raw)
                if not raw.strip():
                    continue
                try:
                    text = raw.decode("utf-8")
                    obj = json.loads(text)
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    if error_budget[0] > 0:
                        issues.append(
                            _Issue(
                                "artifact_parse_error",
                                f"{name}:{line_no}: invalid JSONL: {exc}",
                                artifact=name,
                                line=line_no,
                            )
                        )
                        error_budget[0] -= 1
                    continue
                count += 1
                _check_artifact_record(name, obj, count, stats, issues, error_budget)
    except OSError as exc:
        issues.append(_Issue("artifact_read_error", f"cannot read {name}: {exc}", artifact=name))
    return hasher.hexdigest(), size, count


def _check_json_artifact(name: str, obj: Any, issues: list[_Issue], error_budget: list[int]) -> None:
    if name == "coverage.json":
        if not isinstance(obj, dict):
            if error_budget[0] > 0:
                issues.append(_Issue("artifact_shape_error", "coverage.json must be an object", artifact=name))
                error_budget[0] -= 1
            return
        required = ("schema_version", "files", "statements", "operations", "unresolved", "construct_counts", "limitations")
        missing = [key for key in required if key not in obj]
        if missing and error_budget[0] > 0:
            issues.append(
                _Issue(
                    "artifact_shape_error",
                    f"coverage.json is missing required fields: {', '.join(missing)}",
                    artifact=name,
                    missing=missing,
                )
            )
            error_budget[0] -= 1
        if obj.get("schema_version") != SCHEMA_VERSION and error_budget[0] > 0:
            issues.append(
                _Issue(
                    "artifact_shape_error",
                    f"coverage.json schema_version {obj.get('schema_version')!r} != {SCHEMA_VERSION}",
                    artifact=name,
                )
            )
            error_budget[0] -= 1
        for key in ("files", "statements", "operations", "unresolved", "construct_counts"):
            if key in obj and not isinstance(obj.get(key), dict) and error_budget[0] > 0:
                issues.append(
                    _Issue("artifact_shape_error", f"coverage.json field {key} must be an object", artifact=name)
                )
                error_budget[0] -= 1
        limitations = obj.get("limitations")
        if limitations is not None and (
            not isinstance(limitations, list) or not all(isinstance(x, dict) for x in limitations)
        ):
            if error_budget[0] > 0:
                issues.append(
                    _Issue(
                        "artifact_shape_error",
                        "coverage.json limitations must be a list of objects",
                        artifact=name,
                    )
                )
                error_budget[0] -= 1
    elif name in ("consolidation_report.json", "schema_catalog.json"):
        if not isinstance(obj, dict):
            if error_budget[0] > 0:
                issues.append(_Issue("artifact_shape_error", f"{name} must be a JSON object", artifact=name))
                error_budget[0] -= 1


def _check_manifest_and_artifacts(
    cfg: Config,
    gen_dir: Path,
    manifest: Mapping[str, Any],
) -> tuple[list[_Issue], list[_Issue], dict[str, Any]]:
    issues: list[_Issue] = []
    warnings: list[_Issue] = []

    issues.extend(_manifest_structure_errors(manifest, cfg))
    issues.extend(_manifest_version_errors(manifest))
    if manifest.get("config_fingerprint") != cfg.config_fingerprint:
        issues.append(
            _Issue(
                "config_fingerprint_mismatch",
                "manifest config_fingerprint does not match the active configuration",
                expected=cfg.config_fingerprint,
                actual=manifest.get("config_fingerprint"),
            )
        )
    artifacts = manifest.get("artifacts") if isinstance(manifest.get("artifacts"), dict) else {}

    for name in REQUIRED_ARTIFACTS:
        if name not in artifacts:
            issues.append(
                _Issue(
                    "manifest_missing_artifact_entry",
                    f"manifest artifacts does not list required artifact {name!r}",
                    artifact=name,
                )
            )

    stats: dict[str, Any] = {
        "migrations": 0,
        "migration_bytes": 0,
        "statements": 0,
        "inner_statements": 0,
        "migration_operation_sum": 0,
        "migration_effective_sum": 0,
        "migration_unresolved_sum": 0,
        "operations": 0,
        "effective_operations": 0,
        "unresolved_operations": 0,
        "dependencies": 0,
        "findings": 0,
        "findings_by_severity": {},
        "findings_suppressed": 0,
        "overrides": 0,
        "lineage_entries": 0,
        "final_assignments": 0,
        "consolidation_candidates": 0,
        "candidates_by_status": {},
        "candidates_by_type": {},
        "migration_records": [],
        "seen_migration_ids": set(),
        "seen_operation_ids": set(),
        "ops_by_stream": {
            stream: {"operations": 0, "effective_operations": 0, "unresolved_operations": 0}
            for stream in STREAMS
        },
    }
    error_budget = [100]

    for name in sorted(artifacts.keys(), key=lambda x: str(x)):
        info = artifacts.get(name)
        if not isinstance(name, str) or not isinstance(info, dict):
            continue
        if (
            "/" in name
            or "\\" in name
            or name in (".", "..")
            or name in (MANIFEST_FILENAME, SQLITE_FILENAME)
        ):
            continue
        path = gen_dir / name
        if not path.is_file():
            issues.append(
                _Issue("artifact_missing", f"canonical artifact is missing: {name}", artifact=name)
            )
            continue
        if name.endswith(".jsonl"):
            digest, size, _ = _scan_jsonl_artifact(path, name, stats, issues, error_budget)
        else:
            try:
                data = path.read_bytes()
            except OSError as exc:
                issues.append(_Issue("artifact_read_error", f"cannot read {name}: {exc}", artifact=name))
                continue
            digest = sha256_bytes(data)
            size = len(data)
            if name.endswith(".json"):
                try:
                    obj = json.loads(data.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    issues.append(
                        _Issue("artifact_parse_error", f"invalid JSON in {name}: {exc}", artifact=name)
                    )
                    obj = None
                if obj is not None:
                    _check_json_artifact(name, obj, issues, error_budget)
        expected_sha = info.get("sha256")
        expected_bytes = info.get("bytes")
        if expected_sha != digest:
            issues.append(
                _Issue(
                    "artifact_sha256_mismatch",
                    f"artifact {name} sha256 mismatch: manifest={expected_sha!r} actual={digest}",
                    artifact=name,
                    expected=expected_sha,
                    actual=digest,
                )
            )
        if expected_bytes != size:
            issues.append(
                _Issue(
                    "artifact_bytes_mismatch",
                    f"artifact {name} size mismatch: manifest={expected_bytes!r} actual={size}",
                    artifact=name,
                    expected=expected_bytes,
                    actual=size,
                )
            )

    # Warn about unlisted JSON/JSONL artifacts (excluding manifest/sqlite).
    listed = set(artifacts.keys()) | {MANIFEST_FILENAME}
    try:
        with os.scandir(gen_dir) as entries:
            for entry in sorted(entries, key=lambda e: e.name):
                fname = entry.name
                if not fname.endswith((".json", ".jsonl")):
                    continue
                if fname in listed:
                    continue
                if fname.startswith("."):
                    continue
                warnings.append(
                    _Issue(
                        "unlisted_artifact",
                        f"generated directory contains an artifact not listed in manifest: {fname}",
                        artifact=fname,
                    )
                )
    except OSError:
        pass

    # Schema catalog binding.
    schema_artifact = artifacts.get("schema_catalog.json")
    schema_sha = schema_artifact.get("sha256") if isinstance(schema_artifact, dict) else None
    if manifest.get("schema_catalog_sha256") != schema_sha:
        issues.append(
            _Issue(
                "schema_catalog_sha256_mismatch",
                "manifest schema_catalog_sha256 does not match artifacts['schema_catalog.json'].sha256",
                expected=manifest.get("schema_catalog_sha256"),
                actual=schema_sha,
            )
        )

    # Migration record identities, ordering, scope.
    migration_records: list[dict[str, Any]] = stats["migration_records"]
    derived_inputs: dict[str, str] = {}
    for rec in migration_records:
        path_value = rec["path"]
        try:
            normalized = validate_active_relpath(path_value, cfg.migrations_rel)
        except ScopeError as exc:
            issues.append(
                _Issue(
                    "scope_violation",
                    f"migration path is outside the active root: {exc}",
                    path=path_value,
                )
            )
            continue
        if normalized != path_value:
            issues.append(
                _Issue(
                    "scope_violation",
                    f"migration path is not canonical: {path_value!r}",
                    path=path_value,
                )
            )
        if path_value in derived_inputs:
            issues.append(
                _Issue("scope_violation", f"duplicate migration path in index: {path_value}", path=path_value)
            )
        derived_inputs[path_value] = rec["sha256"]

    # Artifact order must be stream order then native runner order.
    expected_order = sorted(
        migration_records,
        key=lambda r: (_STREAM_ORDER.get(r["stream"], 99), int(r["runner_order"] or 0)),
    )
    if [r["id"] for r in migration_records] != [r["id"] for r in expected_order]:
        issues.append(
            _Issue(
                "migration_order_mismatch",
                "migrations.jsonl is not ordered by stream then native runner order",
            )
        )
    seen_stream_native: set[tuple[str, int]] = set()
    for rec in migration_records:
        if rec["stream"] not in STREAMS or rec["database"] not in STREAMS:
            continue
        key = (rec["stream"], rec["runner_order"])
        if key in seen_stream_native:
            issues.append(
                _Issue(
                    "manifest_shape_error",
                    f"duplicate runner_order {rec['runner_order']} in stream {rec['stream']}",
                    stream=rec["stream"],
                )
            )
        seen_stream_native.add(key)

    inputs_raw = manifest.get("inputs")
    if isinstance(inputs_raw, dict):
        input_map = {str(k): str(v) for k, v in inputs_raw.items()}
        for relpath, digest in input_map.items():
            try:
                normalized = validate_active_relpath(relpath, cfg.migrations_rel)
            except ScopeError as exc:
                issues.append(
                    _Issue("scope_violation", f"manifest input path invalid: {exc}", path=relpath)
                )
                continue
            if normalized != relpath:
                issues.append(
                    _Issue("scope_violation", f"manifest input path is not canonical: {relpath!r}", path=relpath)
                )
            if not _HEX64.fullmatch(digest):
                issues.append(
                    _Issue("manifest_shape_error", f"manifest input digest invalid for {relpath}", path=relpath)
                )
        if input_map != derived_inputs:
            missing_from_inputs = sorted(set(derived_inputs) - set(input_map))
            extra_in_inputs = sorted(set(input_map) - set(derived_inputs))
            changed = sorted(
                path
                for path in set(input_map) & set(derived_inputs)
                if input_map[path] != derived_inputs[path]
            )
            issues.append(
                _Issue(
                    "manifest_inputs_mismatch",
                    "manifest.inputs does not match migrations.jsonl path/sha256 records",
                    missing_from_inputs=missing_from_inputs,
                    extra_in_inputs=extra_in_inputs,
                    changed=changed,
                )
            )
    else:
        input_map = derived_inputs

    expected_fp = _input_fingerprint(input_map)
    if manifest.get("input_fingerprint") != expected_fp:
        issues.append(
            _Issue(
                "input_fingerprint_mismatch",
                "manifest input_fingerprint does not match the canonical input map",
                expected=expected_fp,
                actual=manifest.get("input_fingerprint"),
            )
        )

    # Counts.
    counts = manifest.get("counts") if isinstance(manifest.get("counts"), dict) else {}
    required_count_actuals = {
        "files": stats["migrations"],
        "bytes": stats["migration_bytes"],
        "statements": stats["statements"],
        "inner_statements": stats["inner_statements"],
        "operations": stats["operations"],
        "effective_operations": stats["effective_operations"],
        "unresolved_operations": stats["unresolved_operations"],
        "dependencies": stats["dependencies"],
        "findings": stats["findings"],
    }
    optional_count_actuals = {
        "overrides": stats["overrides"],
        "lineage_entries": stats["lineage_entries"],
        "final_assignments": stats["final_assignments"],
        "consolidation_candidates": stats["consolidation_candidates"],
    }
    for key, actual in required_count_actuals.items():
        if key in counts and counts[key] != actual:
            issues.append(
                _Issue(
                    "count_mismatch",
                    f"manifest counts.{key}={counts[key]!r} but artifacts contain {actual}",
                    field=f"counts.{key}",
                    expected=counts[key],
                    actual=actual,
                )
            )
    for key, actual in optional_count_actuals.items():
        if key in counts and counts[key] != actual:
            issues.append(
                _Issue(
                    "count_mismatch",
                    f"manifest counts.{key}={counts[key]!r} but artifacts contain {actual}",
                    field=f"counts.{key}",
                    expected=counts[key],
                    actual=actual,
                )
            )
    if stats["migration_operation_sum"] != stats["operations"]:
        issues.append(
            _Issue(
                "count_mismatch",
                f"migrations.jsonl operation_count sum {stats['migration_operation_sum']} != operations.jsonl rows {stats['operations']}",
            )
        )
    if stats["migration_effective_sum"] != stats["effective_operations"]:
        issues.append(
            _Issue(
                "count_mismatch",
                f"migrations.jsonl effective_operation_count sum {stats['migration_effective_sum']} != effective operations {stats['effective_operations']}",
            )
        )
    if stats["migration_unresolved_sum"] != stats["unresolved_operations"]:
        issues.append(
            _Issue(
                "count_mismatch",
                f"migrations.jsonl unresolved_count sum {stats['migration_unresolved_sum']} != unresolved operations {stats['unresolved_operations']}",
            )
        )

    # Stream inventory consistency.
    manifest_streams = manifest.get("streams") if isinstance(manifest.get("streams"), dict) else {}
    for stream in STREAMS:
        stream_info = manifest_streams.get(stream)
        if not isinstance(stream_info, dict):
            continue
        recs = [r for r in migration_records if r.get("stream") == stream]
        actual_native = [r["native_id"] for r in sorted(recs, key=lambda r: int(r["runner_order"] or 0))]
        actual_files = len(recs)
        actual_bytes = sum(int(r["bytes"] or 0) for r in recs)
        if "files" in stream_info and stream_info["files"] != actual_files:
            issues.append(
                _Issue(
                    "runner_inventory_mismatch",
                    f"stream {stream}: manifest files={stream_info['files']!r} but migrations.jsonl has {actual_files}",
                    stream=stream,
                )
            )
        if "bytes" in stream_info and stream_info["bytes"] != actual_bytes:
            issues.append(
                _Issue(
                    "runner_inventory_mismatch",
                    f"stream {stream}: manifest bytes={stream_info['bytes']!r} but migrations.jsonl has {actual_bytes}",
                    stream=stream,
                )
            )
        if "native_ids" in stream_info and list(stream_info["native_ids"]) != actual_native:
            issues.append(
                _Issue(
                    "runner_inventory_mismatch",
                    f"stream {stream}: manifest native_ids differ from migrations.jsonl",
                    stream=stream,
                    expected=actual_native,
                    actual=stream_info["native_ids"],
                )
            )
        op_bucket = stats["ops_by_stream"][stream]
        for key in ("operations", "effective_operations", "unresolved_operations"):
            if key in stream_info and stream_info[key] != op_bucket[key]:
                issues.append(
                    _Issue(
                        "runner_inventory_mismatch",
                        f"stream {stream}: manifest {key}={stream_info[key]!r} but operations.jsonl has {op_bucket[key]}",
                        stream=stream,
                    )
                )
        for key, stat_key in (("statements", "statement_count"), ("inner_statements", "inner_statement_count")):
            if key in stream_info:
                actual = sum(int(r[stat_key] or 0) for r in recs)
                if stream_info[key] != actual:
                    issues.append(
                        _Issue(
                            "runner_inventory_mismatch",
                            f"stream {stream}: manifest {key}={stream_info[key]!r} but migrations.jsonl has {actual}",
                            stream=stream,
                        )
                    )

    # Scope inventory path validation.
    scope = manifest.get("scope") if isinstance(manifest.get("scope"), dict) else {}
    scope_paths: dict[str, set[str]] = {"diagnostics": set(), "ineligible": set(), "ignored": set()}
    for section in ("diagnostics", "ineligible", "ignored"):
        items = scope.get(section) if isinstance(scope.get(section), list) else []
        for item in items:
            if not isinstance(item, dict):
                continue
            if "path" not in item or item.get("path") is None:
                continue
            raw_path = item.get("path")
            try:
                normalized = _validate_scope_child_path(raw_path, cfg.migrations_rel)
            except ScopeError as exc:
                issues.append(
                    _Issue(
                        "scope_violation",
                        f"manifest scope.{section} path invalid: {exc}",
                        section=section,
                        path=str(raw_path),
                    )
                )
                continue
            scope_paths[section].add(normalized)
            if normalized in derived_inputs and section in ("ineligible", "ignored"):
                issues.append(
                    _Issue(
                        "scope_conflict",
                        f"path {normalized} is listed as both indexed and {section}",
                        section=section,
                        path=normalized,
                    )
                )

    context = {
        "migration_records": migration_records,
        "inputs": input_map,
        "scope_paths": scope_paths,
        "stats": stats,
    }
    return issues, warnings, context


def _run_fresh_discovery(cfg: Config) -> tuple[Any | None, list[_Issue]]:
    try:
        return discovery_mod.discover(cfg), []
    except Exception as exc:  # pragma: no cover - defensive
        return None, [_Issue("active_discovery_failed", f"active discovery failed: {exc}")]


def check_index(cfg: Config) -> dict[str, Any]:
    """Read-only validation of the published index against config and corpus.

    Never writes to disk. Returns ``{"ok": bool, "errors": [...],
    "warnings": [...], "stale": bool, "stale_reasons": [...]}``; issues are
    structured dicts (with ``code`` and ``message``) that also stringify to
    their message.
    """
    errors: list[_Issue] = []
    warnings: list[_Issue] = []
    gen_dir = cfg.generated_dir
    manifest_path = gen_dir / MANIFEST_FILENAME
    if not manifest_path.is_file():
        errors.append(
            _Issue(
                "stale_missing_manifest",
                f"index manifest is missing: {cfg.generated_rel}/{MANIFEST_FILENAME}",
            )
        )
        return _check_result(errors, warnings)
    try:
        manifest = read_json(manifest_path)
    except (OSError, ValueError) as exc:
        errors.append(_Issue("manifest_parse_error", f"cannot parse manifest.json: {exc}"))
        return _check_result(errors, warnings)
    if not isinstance(manifest, dict):
        errors.append(_Issue("manifest_shape_error", "manifest.json must contain a JSON object"))
        return _check_result(errors, warnings)

    manifest_errors, manifest_warnings, context = _check_manifest_and_artifacts(cfg, gen_dir, manifest)
    errors.extend(manifest_errors)
    warnings.extend(manifest_warnings)

    fresh, discovery_errors = _run_fresh_discovery(cfg)
    errors.extend(discovery_errors)
    if fresh is not None:
        fresh_map = {m.relpath: m.sha256 for m in sorted(fresh.migrations, key=lambda x: x.relpath)}
        manifest_map = context.get("inputs") if isinstance(context.get("inputs"), dict) else {}
        missing = sorted(set(manifest_map) - set(fresh_map))
        new = sorted(set(fresh_map) - set(manifest_map))
        changed = sorted(
            path
            for path in set(manifest_map) & set(fresh_map)
            if manifest_map[path] != fresh_map[path]
        )
        for path in missing:
            errors.append(
                _Issue(
                    "stale_missing_input",
                    f"active migration recorded in index is missing: {path}",
                    path=path,
                )
            )
        for path in new:
            errors.append(
                _Issue(
                    "stale_new_input",
                    f"active migration is not present in index: {path}",
                    path=path,
                )
            )
        for path in changed:
            errors.append(
                _Issue(
                    "stale_changed_input",
                    f"active migration changed since index build: {path}",
                    path=path,
                )
            )
        fresh_digest = fresh.corpus_digest()
        if manifest.get("corpus_digest") != fresh_digest:
            errors.append(
                _Issue(
                    "stale_corpus_digest",
                    "manifest corpus_digest does not match the active migration corpus",
                    expected=manifest.get("corpus_digest"),
                    actual=fresh_digest,
                )
            )
        fresh_fp = _input_fingerprint(fresh_map)
        if manifest.get("input_fingerprint") != fresh_fp:
            errors.append(
                _Issue(
                    "stale_input_fingerprint",
                    "manifest input_fingerprint does not match the active migration corpus",
                    expected=manifest.get("input_fingerprint"),
                    actual=fresh_fp,
                )
            )
        # Runner inventory: discovery streams vs manifest.
        manifest_streams = manifest.get("streams") if isinstance(manifest.get("streams"), dict) else {}
        for stream in STREAMS:
            fresh_items = list(fresh.streams.get(stream, []))
            fresh_native = [m.native_id for m in fresh_items]
            fresh_stream_map = {m.relpath: m for m in fresh_items}
            info = manifest_streams.get(stream) if isinstance(manifest_streams.get(stream), dict) else {}
            mismatches: list[str] = []
            if "native_ids" in info and list(info.get("native_ids") or []) != fresh_native:
                mismatches.append("native_ids")
            if "files" in info and info.get("files") != len(fresh_items):
                mismatches.append("files")
            if "bytes" in info and info.get("bytes") != sum(m.bytes for m in fresh_items):
                mismatches.append("bytes")
            if mismatches:
                errors.append(
                    _Issue(
                        "runner_inventory_mismatch",
                        f"stream {stream}: runner inventory differs from manifest ({', '.join(mismatches)})",
                        stream=stream,
                        fields=mismatches,
                        disk_native_ids=fresh_native,
                        manifest_native_ids=list(info.get("native_ids") or []),
                    )
                )
            _ = fresh_stream_map
        # Fresh discovery errors.
        for diag in fresh.diagnostics:
            if isinstance(diag, dict) and diag.get("severity") == "error":
                errors.append(
                    _Issue(
                        "active_discovery_error",
                        f"active discovery error: {diag.get('message') or diag.get('code')}",
                        path=diag.get("path"),
                    )
                )
        # Scope inventory comparison.
        fresh_scope = {
            "diagnostics": {
                _validate_scope_child_path(d.get("path"), cfg.migrations_rel)
                for d in fresh.diagnostics
                if isinstance(d, dict) and d.get("path")
            },
            "ineligible": {
                _validate_scope_child_path(d.get("path"), cfg.migrations_rel)
                for d in fresh.ineligible
                if isinstance(d, dict) and d.get("path")
            },
            "ignored": {
                _validate_scope_child_path(d.get("path"), cfg.migrations_rel)
                for d in fresh.ignored
                if isinstance(d, dict) and d.get("path")
            },
        }
        corner_errors = []
        manifest_scope_paths = context.get("scope_paths") or {}
        for section in ("ineligible", "ignored"):
            for path in sorted(manifest_scope_paths.get(section, set())):
                if path in fresh_map:
                    errors.append(
                        _Issue(
                            "scope_conflict",
                            f"manifest scope.{section} lists an active indexed file: {path}",
                            section=section,
                            path=path,
                        )
                    )
        for section in ("diagnostics", "ineligible", "ignored"):
            fresh_set = fresh_scope.get(section, set())
            manifest_set = set(manifest_scope_paths.get(section, set()))
            if fresh_set != manifest_set:
                warnings.append(
                    _Issue(
                        "scope_inventory_changed",
                        f"scope.{section} inventory differs from the active migration directory",
                        section=section,
                        added=sorted(fresh_set - manifest_set),
                        removed=sorted(manifest_set - fresh_set),
                    )
                )
        _ = corner_errors

    if (gen_dir / SQLITE_FILENAME).exists():
        errors.extend(_validate_sqlite_cache(gen_dir, manifest))

    return _check_result(errors, warnings)


def _check_result(errors: list[_Issue], warnings: list[_Issue]) -> dict[str, Any]:
    codes = [str(e.get("code")) for e in errors]
    stale_reasons = sorted({code for code in codes if code in STALE_CODES})
    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "error_messages": [str(e) for e in errors],
        "warning_messages": [str(w) for w in warnings],
        "stale": bool(stale_reasons),
        "stale_reasons": stale_reasons,
    }


# ---------------------------------------------------------------------------
# Read-side helpers and query API
# ---------------------------------------------------------------------------


def _norm_page(cfg: Config, limit: int | None, offset: int | None) -> tuple[int, int]:
    effective_limit = cfg.max_display_rows if limit is None else limit
    effective_offset = 0 if offset is None else offset
    if not isinstance(effective_limit, int) or isinstance(effective_limit, bool) or effective_limit < 0:
        raise ValueError("limit must be a non-negative integer")
    if not isinstance(effective_offset, int) or isinstance(effective_offset, bool) or effective_offset < 0:
        raise ValueError("offset must be a non-negative integer")
    return effective_limit, effective_offset


def _normalize_database_filter(database: str | None) -> str | None:
    if database is None:
        return None
    if not isinstance(database, str) or database.lower() not in STREAMS:
        raise ValueError(f"unknown database stream: {database!r}")
    return database.lower()


def _page_dict(
    records: list[Any],
    total: int,
    limit: int,
    offset: int,
    **extra: Any,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "total": total,
        "limit": limit,
        "offset": offset,
        "count": len(records),
        "has_more": (offset + len(records)) < total,
        "records": records,
    }
    result.update(extra)
    return result


def _record_database(item: Any) -> str | None:
    if not isinstance(item, dict):
        return None
    for key in ("database", "target_database"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip().lower()
    metadata = item.get("metadata")
    if isinstance(metadata, dict):
        value = metadata.get("database")
        if isinstance(value, str) and value.strip():
            return value.strip().lower()
    return None


def _value_strings(value: Any) -> list[str]:
    out: list[str] = []
    if isinstance(value, dict) and "kind" in value:
        kind = value.get("kind")
        for key in ("value", "raw", "ref"):
            if value.get(key) is not None:
                out.append(str(value.get(key)))
        if kind == "null":
            out.append("NULL")
        if kind == "default":
            out.append("DEFAULT")
    elif value is None:
        out.append("NULL")
    elif isinstance(value, bool):
        out.extend([str(value), "1" if value else "0"])
    elif isinstance(value, (dict, list)):
        out.append(canonical_json(value))
    else:
        out.append(str(value))
    return out


def _values_match(expected: Any, actual: Any) -> bool:
    exp = str(expected).strip()
    candidates = _value_strings(actual)
    for candidate in candidates:
        cs = str(candidate).strip()
        if exp == cs:
            return True
        if exp.strip("'\"") == cs.strip("'\""):
            return True
    if exp.upper() in ("NULL", "NONE") and any(c.strip().upper() == "NULL" for c in candidates):
        return True
    try:
        dec_exp = Decimal(exp.strip("'\""))
        for candidate in candidates:
            try:
                if Decimal(str(candidate).strip("'\"")) == dec_exp:
                    return True
            except InvalidOperation:
                continue
    except InvalidOperation:
        pass
    return False


def _normalize_key_pairs(key_pairs: Any) -> list[tuple[str, str]]:
    raw_pairs: list[tuple[Any, Any]] = []
    if isinstance(key_pairs, Mapping):
        raw_pairs = list(key_pairs.items())
    elif isinstance(key_pairs, (list, tuple)):
        for item in key_pairs:
            if isinstance(item, Mapping):
                raw_pairs.append((item.get("column", item.get("col")), item.get("value")))
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                raw_pairs.append((item[0], item[1]))
            elif isinstance(item, str) and "=" in item:
                col, value = item.split("=", 1)
                raw_pairs.append((col, value))
            else:
                raise ValueError(f"invalid key pair: {item!r}")
    else:
        raise ValueError("key_pairs must be a mapping or a list of (column, value) pairs")
    pairs: list[tuple[str, str]] = []
    for col, value in raw_pairs:
        if col is None or not str(col).strip():
            raise ValueError("key column must be a non-empty string")
        col_text = str(col).strip()
        value_text = "NULL" if value is None else str(value)
        pairs.append((col_text, value_text))
    if not pairs:
        raise ValueError("key_pairs must contain at least one column/value pair")
    return pairs


def _key_sets_match(pairs: Sequence[tuple[str, str]], cols: Any, vals: Any, *, require_equal: bool) -> bool:
    if not isinstance(cols, list) or not isinstance(vals, list) or len(cols) != len(vals):
        return False
    pair_cols = [str(col).lower() for col, _ in pairs]
    col_lower = [str(col).lower() for col in cols]
    if require_equal:
        if sorted(pair_cols) != sorted(col_lower):
            return False
    else:
        if any(col not in set(col_lower) for col in pair_cols):
            return False
    cmap = {col: val for col, val in zip(col_lower, vals)}
    for col, expected in pairs:
        if col.lower() not in cmap:
            return False
        if not _values_match(expected, cmap[col.lower()]):
            return False
    return True


def _signature_candidates(pairs: Sequence[tuple[str, str]]) -> set[str]:
    sorted_pairs = sorted((str(c), str(v)) for c, v in pairs)
    candidates: set[str] = set()
    candidates.add(canonical_json({c: v for c, v in sorted_pairs}))
    candidates.add(canonical_json([[c, v] for c, v in sorted_pairs]))
    candidates.add("&".join(f"{c}={v}" for c, v in sorted_pairs))
    candidates.add(";".join(f"{c}={v}" for c, v in sorted_pairs))
    candidates.add("|".join(f"{c}={v}" for c, v in sorted_pairs))
    candidates.add(",".join(f"{c}={v}" for c, v in sorted_pairs))
    return candidates


def _entry_matches_keys(entry: Mapping[str, Any], pairs: Sequence[tuple[str, str]]) -> bool:
    cols = entry.get("key_columns")
    vals = entry.get("key_values")
    if isinstance(cols, list) and isinstance(vals, list):
        return _key_sets_match(pairs, cols, vals, require_equal=True)
    signature = entry.get("key_signature")
    if isinstance(signature, str) and signature:
        return signature in _signature_candidates(pairs)
    return False


def _selector_relation(selector: Any, pairs: Sequence[tuple[str, str]]) -> str:
    if not isinstance(selector, dict):
        return "possible"
    stype = str(selector.get("type") or "unknown")
    if stype in ("exact_single_key", "exact_composite_key"):
        cols = selector.get("key_columns")
        vals = selector.get("key_values")
        if _key_sets_match(pairs, cols, vals, require_equal=True):
            return "exact"
        if isinstance(cols, list) and isinstance(vals, list) and len(cols) == len(vals) and cols:
            pair_cols = [c.lower() for c, _ in pairs]
            if all(str(c).lower() in pair_cols for c in cols):
                cmap = {c.lower(): v for c, v in pairs}
                changed = False
                mismatch = False
                for col, val in zip(cols, vals):
                    col_l = str(col).lower()
                    if col_l not in cmap:
                        changed = True
                        continue
                    if not _values_match(cmap[col_l], val):
                        mismatch = True
                if not changed and mismatch:
                    return "different"
        return "possible"
    if stype == "finite_key_set":
        cols = selector.get("key_columns")
        value_sets = selector.get("value_sets")
        if isinstance(cols, list) and isinstance(value_sets, list):
            pair_cols = [c.lower() for c, _ in pairs]
            col_lower = [str(c).lower() for c in cols]
            if all(c in col_lower for c in pair_cols):
                matched_any = False
                for value_set in value_sets:
                    if not isinstance(value_set, list) or len(value_set) != len(cols):
                        continue
                    cmap = {c: v for c, v in zip(col_lower, value_set)}
                    if all(_values_match(expected, cmap.get(col)) for col, expected in pairs):
                        matched_any = True
                        break
                if matched_any:
                    return "possible"
                if all(c in pair_cols for c in col_lower):
                    return "different"
            return "possible"
        return "possible"
    return "possible"


def _op_is_effective_write(op: Mapping[str, Any]) -> bool:
    if op.get("effective") is True:
        return True
    if op.get("writes"):
        return True
    kind = str(op.get("kind") or "")
    return kind in (
        "update",
        "insert",
        "insert_select",
        "replace",
        "delete",
        "create_table",
        "alter_table",
        "drop_table",
        "truncate",
        "create_index",
        "drop_index",
    )


def _op_affects_record(op: Mapping[str, Any], database: str, table: str) -> bool:
    db = database.lower()
    op_db = str(op.get("database") or op.get("stream") or "").lower()
    if op_db != db and str(op.get("target_database") or "").lower() != db:
        return False
    if not _op_is_effective_write(op):
        return False
    if _op_touches_table(op, database, table):
        return True
    op_table = op.get("table")
    if (op_table is None or not str(op_table).strip() or str(op_table).lower() == "unknown") and (
        op.get("parse_status") in ("unresolved", "partial")
        or op.get("kind") == "unresolved"
    ):
        return True
    if not _op_tables(op) and (
        op.get("parse_status") in ("unresolved", "partial") or op.get("kind") == "unresolved"
    ):
        return True
    return False


def _decode_value(value: Any) -> Any:
    if isinstance(value, dict) and "kind" in value:
        kind = value.get("kind")
        if kind in ("null", "default"):
            return None
        if value.get("value") is not None:
            try:
                if kind == "number" and isinstance(value.get("value"), str):
                    return value["value"]
            except Exception:
                pass
            return value.get("value")
        if value.get("raw") is not None:
            return value.get("raw")
        return value.get("ref")
    return value


def _evidence_label(record: Mapping[str, Any] | None) -> str | None:
    if not isinstance(record, Mapping):
        return None
    evidence = record.get("evidence")
    if isinstance(evidence, str) and evidence:
        return evidence
    if isinstance(evidence, dict):
        for key in ("label", "level", "type", "kind", "confidence"):
            if isinstance(evidence.get(key), str) and evidence.get(key):
                return str(evidence[key])
        return canonical_json(evidence)
    confidence = record.get("confidence")
    if isinstance(confidence, str) and confidence:
        return confidence
    if record.get("evidence_level"):
        return str(record.get("evidence_level"))
    return None


def _runtime_verified_value(record: Mapping[str, Any] | None, effective_value: Any) -> Any:
    if not isinstance(record, Mapping):
        return None
    if record.get("verified_effective_value") is not None:
        return record.get("verified_effective_value")
    runtime = False
    evidence = record.get("evidence")
    if isinstance(evidence, str) and evidence == "runtime_observed":
        runtime = True
    if isinstance(evidence, dict):
        if evidence.get("level") == "runtime_observed" or evidence.get("kind") == "runtime_observed":
            runtime = True
        if evidence.get("runtime") is True:
            runtime = True
    if record.get("evidence_level") == "runtime_observed":
        runtime = True
    if record.get("runtime_observed") is True or record.get("runtime_verified") is True:
        runtime = True
    if record.get("observed_value") is not None:
        runtime = True
    if not runtime:
        return None
    if record.get("observed_value") is not None:
        return record.get("observed_value")
    return effective_value


def _final_assignment_value(record: Mapping[str, Any]) -> Any:
    if "effective_value" in record:
        if record.get("effective_value_known") is False:
            return None
        return record.get("effective_value")
    if "value" in record:
        return _decode_value(record.get("value"))
    return None


def _lookup_schema_table(catalog: Any, database: str, table: str) -> dict[str, Any] | None:
    if not isinstance(catalog, dict):
        return None
    dbcat = catalog.get(database)
    if dbcat is None:
        for key, value in catalog.items():
            if str(key).lower() == database.lower():
                dbcat = value
                break
    if dbcat is None:
        return None
    tables: Any = None
    if isinstance(dbcat, dict):
        if "tables" in dbcat:
            tables = dbcat.get("tables")
        elif "name" in dbcat and "columns" in dbcat:
            tables = {str(dbcat.get("name")): dbcat}
        else:
            tables = dbcat
    elif isinstance(dbcat, list):
        tables = dbcat
    if isinstance(tables, dict):
        for key, value in tables.items():
            if str(key).lower() == table.lower():
                if isinstance(value, dict):
                    info = dict(value)
                    info.setdefault("name", str(key))
                    return info
                return None
            if isinstance(value, dict) and str(value.get("name") or "").lower() == table.lower():
                return dict(value)
    elif isinstance(tables, list):
        for value in tables:
            if isinstance(value, dict) and str(value.get("name") or "").lower() == table.lower():
                return dict(value)
    return None


def _table_coverage(
    cfg: Config,
    manifest: Mapping[str, Any],
    database: str,
    table: str,
    pairs: Sequence[tuple[str, str]],
    lineage_rows: list[dict[str, Any]],
    ops_rows: list[dict[str, Any]],
    exact_total: int,
    possible_total: int,
) -> tuple[bool, list[str], list[str]]:
    gap_codes: list[str] = []
    notes: list[str] = []

    def add_gap(code: str, message: str) -> None:
        if code not in gap_codes:
            gap_codes.append(code)
        note = f"{code}: {message}"
        if note not in notes and len(notes) < 30:
            notes.append(note)

    catalog: Any = None
    try:
        catalog = _read_json_artifact(cfg, manifest, "schema_catalog.json")
    except (StorageError, ValueError):
        catalog = None
        add_gap("schema_catalog_unavailable", "schema catalog artifact is unavailable")

    table_info = _lookup_schema_table(catalog, database, table)
    if table_info is None:
        add_gap(
            "schema_table_missing",
            f"schema catalog has no table {database}.{table}; record key identity cannot be proven",
        )
    else:
        pk = table_info.get("primary_key")
        unique_keys = table_info.get("unique_keys") or []
        key_sets: list[list[str]] = []
        if isinstance(pk, list) and pk:
            key_sets.append([str(c).lower() for c in pk])
        if isinstance(unique_keys, list):
            for uk in unique_keys:
                if isinstance(uk, dict) and isinstance(uk.get("columns"), list) and uk.get("columns"):
                    key_sets.append([str(c).lower() for c in uk["columns"]])
                elif isinstance(uk, list) and uk:
                    key_sets.append([str(c).lower() for c in uk])
        if not key_sets:
            add_gap(
                "schema_key_unavailable",
                f"table {database}.{table} has no primary or unique key in the schema catalog",
            )
        else:
            requested_cols = sorted(col.lower() for col, _ in pairs)
            if not any(sorted(keys) == requested_cols for keys in key_sets):
                add_gap(
                    "requested_key_not_unique",
                    f"requested key columns {requested_cols} do not match a schema primary/unique key",
                )

    # Unresolved/partial operations and truncation for this database/table.
    seen_unresolved: list[str] = []
    for op in ops_rows:
        if not isinstance(op, dict):
            continue
        op_db = str(op.get("database") or op.get("stream") or "").lower()
        if op_db != database.lower():
            continue
        touches = _op_touches_table(op, database, table)
        op_table = op.get("table")
        unknown_table = op_table is None or not str(op_table).strip() or str(op_table).lower() == "unknown"
        status = str(op.get("parse_status") or "parsed")
        kind = str(op.get("kind") or "")
        if status in ("unresolved", "partial") or kind == "unresolved":
            if touches or (unknown_table and (op.get("effective") is True or op.get("role") == "wrapper" or kind == "unresolved")):
                op_id = str(op.get("id") or "?")
                if op_id not in seen_unresolved:
                    seen_unresolved.append(op_id)
                if status == "partial":
                    add_gap(
                        "partial_operations",
                        f"operation {op_id} on {database}.{table} was parsed only partially",
                    )
                else:
                    add_gap(
                        "unresolved_operations",
                        f"operation {op_id} in {database} could affect {table} but was not fully parsed",
                    )
        if touches:
            insert = op.get("insert")
            selector = op.get("selector")
            truncated = False
            if isinstance(insert, dict) and insert.get("rows_truncated"):
                truncated = True
            if isinstance(selector, dict) and selector.get("truncated"):
                truncated = True
            for flag in op.get("flags") or []:
                if "truncat" in str(flag).lower():
                    truncated = True
            for diag in op.get("diagnostics") or []:
                if isinstance(diag, dict) and "truncat" in str(diag.get("code") or "").lower():
                    truncated = True
            if truncated:
                add_gap(
                    "truncated_operations",
                    f"operation {op.get('id')} on {database}.{table} hit configured row/value truncation bounds",
                )

    matched = bool(lineage_rows or exact_total or possible_total)
    if not matched:
        note = "no_indexed_match: no indexed operation or lineage write proves the requested record key"
        if note not in notes:
            notes.insert(0, note)
    elif not lineage_rows and not exact_total and possible_total:
        note = "possible_matches_only: only broad/unresolved operations may affect this record"
        if note not in notes:
            notes.insert(0, note)

    return not gap_codes, notes, gap_codes


def query_list(cfg: Config, database: str | None = None, limit: int = 100, offset: int = 0) -> dict[str, Any]:
    """List indexed migrations (bounded), optionally filtered by database."""
    manifest = _load_manifest(cfg)
    limit, offset = _norm_page(cfg, limit, offset)
    database = _normalize_database_filter(database)
    conn = _open_sqlite(cfg, manifest)
    if conn is not None:
        try:
            if database is None:
                total = conn.execute("SELECT COUNT(*) FROM migrations").fetchone()[0]
                rows = conn.execute(
                    "SELECT payload FROM migrations ORDER BY ordinal LIMIT ? OFFSET ?",
                    (limit, offset),
                ).fetchall()
            else:
                total = conn.execute(
                    "SELECT COUNT(*) FROM migrations WHERE database = ?", (database,)
                ).fetchone()[0]
                rows = conn.execute(
                    "SELECT payload FROM migrations WHERE database = ? ORDER BY ordinal LIMIT ? OFFSET ?",
                    (database, limit, offset),
                ).fetchall()
            records = [json.loads(row[0]) for row in rows]
            return _page_dict(records, total, limit, offset, database=database)
        except sqlite3.Error:
            pass
        finally:
            conn.close()
    rows = [
        rec
        for rec in _iter_artifact_jsonl(cfg, manifest, "migrations.jsonl")
        if database is None or str(rec.get("database") or rec.get("stream") or "").lower() == database
    ]
    total = len(rows)
    page = rows[offset : offset + limit]
    return _page_dict(page, total, limit, offset, database=database)


def query_table(
    cfg: Config, database: str, table: str, limit: int = 100, offset: int = 0
) -> dict[str, Any]:
    """List operations touching a table (bounded, deterministic order)."""
    manifest = _load_manifest(cfg)
    limit, offset = _norm_page(cfg, limit, offset)
    database = _normalize_database_filter(database)
    if not isinstance(table, str) or not table.strip():
        raise ValueError("table must be a non-empty string")
    table_name = table.strip()
    table_lower = table_name.lower()
    conn = _open_sqlite(cfg, manifest)
    if conn is not None:
        try:
            total = conn.execute(
                "SELECT COUNT(DISTINCT o.id) FROM operations o "
                "JOIN operation_tables t ON t.operation_id = o.id "
                "WHERE t.database = ? AND t.table_name_lower = ?",
                (database, table_lower),
            ).fetchone()[0]
            rows = conn.execute(
                "SELECT DISTINCT o.ordinal, o.payload FROM operations o "
                "JOIN operation_tables t ON t.operation_id = o.id "
                "WHERE t.database = ? AND t.table_name_lower = ? "
                "ORDER BY o.ordinal LIMIT ? OFFSET ?",
                (database, table_lower, limit, offset),
            ).fetchall()
            records = [json.loads(row[1]) for row in rows]
            return _page_dict(records, total, limit, offset, database=database, table=table_name)
        except sqlite3.Error:
            pass
        finally:
            conn.close()
    rows = [
        op
        for op in _iter_artifact_jsonl(cfg, manifest, "operations.jsonl")
        if _op_touches_table(op, database, table_lower)
    ]
    total = len(rows)
    page = rows[offset : offset + limit]
    return _page_dict(page, total, limit, offset, database=database, table=table_name)


def query_column(
    cfg: Config, database: str, table: str, column: str, limit: int = 100, offset: int = 0
) -> dict[str, Any]:
    """Chronological lineage writes for a column plus operations touching it."""
    manifest = _load_manifest(cfg)
    limit, offset = _norm_page(cfg, limit, offset)
    database = _normalize_database_filter(database)
    if not isinstance(table, str) or not table.strip():
        raise ValueError("table must be a non-empty string")
    if not isinstance(column, str) or not column.strip():
        raise ValueError("column must be a non-empty string")
    table_lower = table.strip().lower()
    column_lower = column.strip().lower()
    database_norm = database or ""

    lineage_rows: list[dict[str, Any]] = []
    operations_rows: list[dict[str, Any]] = []
    conn = _open_sqlite(cfg, manifest)
    if conn is not None:
        try:
            lineage_rows = _sqlite_payloads(
                conn,
                "SELECT payload FROM lineage WHERE database = ? AND table_name_lower = ? "
                "AND column_name_lower = ? ORDER BY ordinal",
                (database_norm, table_lower, column_lower),
            )
            operations_rows = _sqlite_payloads(
                conn,
                "SELECT DISTINCT o.payload FROM operations o "
                "JOIN operation_tables t ON t.operation_id = o.id "
                "JOIN operation_columns c ON c.operation_id = o.id "
                "WHERE t.database = ? AND t.table_name_lower = ? "
                "AND c.database = ? AND c.column_name_lower IN (?, '*') "
                "ORDER BY o.ordinal",
                (database_norm, table_lower, database_norm, column_lower),
            )
        except sqlite3.Error:
            lineage_rows = []
            operations_rows = []
            conn.close()
            conn = None
        finally:
            if conn is not None:
                conn.close()
    if conn is None:
        lineage_rows = [
            entry
            for entry in _iter_artifact_jsonl_optional(cfg, manifest, "lineage.jsonl")
            if isinstance(entry, dict)
            and str(entry.get("database") or "").lower() == database_norm
            and str(entry.get("table") or "").lower() == table_lower
            and str(entry.get("column") or "").lower() == column_lower
        ]
        operations_rows = [
            op
            for op in _iter_artifact_jsonl(cfg, manifest, "operations.jsonl")
            if _op_touches_table(op, database_norm, table_lower)
            and _op_touches_column(op, column_lower)
        ]
    total = len(lineage_rows)
    page = lineage_rows[offset : offset + limit]
    ops_page = operations_rows[offset : offset + limit]
    return _page_dict(
        page,
        total,
        limit,
        offset,
        database=database_norm,
        table=table.strip(),
        column=column.strip(),
        operations_total=len(operations_rows),
        operations=ops_page,
        operations_count=len(ops_page),
    )


def query_record(
    cfg: Config,
    database: str,
    table: str,
    key_pairs: Any,
    column: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    """Inspect indexed operations, lineage and coverage for one record key.

    ``exact_matches`` are operations whose selector proves the requested key
    (all key columns equal the requested values); ``possible_matches`` are
    operations that might affect the record (predicate/range/unresolved or a
    different unique key). ``lineage`` holds chronological writes for the
    record/column, paginated by ``limit``/``offset``. ``final_assignment`` and
    ``effective_value`` carry the latest known static write and its evidence
    label; ``verified_effective_value`` is populated only when runtime
    evidence exists (normally ``None``). ``coverage_complete``/``coverage_notes``
    distinguish "no indexed match" from incomplete coverage (missing schema
    table/key, requested key not unique, unresolved/partial operations, or
    truncation bounds touching the table).
    """
    manifest = _load_manifest(cfg)
    limit, offset = _norm_page(cfg, limit, offset)
    database = _normalize_database_filter(database)
    if not isinstance(table, str) or not table.strip():
        raise ValueError("table must be a non-empty string")
    if column is not None and (not isinstance(column, str) or not column.strip()):
        raise ValueError("column must be a non-empty string or None")
    pairs = _normalize_key_pairs(key_pairs)
    database_norm = database or ""
    table_lower = table.strip().lower()
    column_lower = column.strip().lower() if column is not None else None

    lineage_rows: list[dict[str, Any]] = []
    final_rows: list[dict[str, Any]] = []
    ops_rows: list[dict[str, Any]] = []
    conn = _open_sqlite(cfg, manifest)
    if conn is not None:
        try:
            if column_lower is None:
                lineage_rows = _sqlite_payloads(
                    conn,
                    "SELECT payload FROM lineage WHERE database = ? AND table_name_lower = ? ORDER BY ordinal",
                    (database_norm, table_lower),
                )
                final_rows = _sqlite_payloads(
                    conn,
                    "SELECT payload FROM final_assignments WHERE database = ? AND table_name_lower = ? ORDER BY ordinal",
                    (database_norm, table_lower),
                )
            else:
                lineage_rows = _sqlite_payloads(
                    conn,
                    "SELECT payload FROM lineage WHERE database = ? AND table_name_lower = ? "
                    "AND column_name_lower = ? ORDER BY ordinal",
                    (database_norm, table_lower, column_lower),
                )
                final_rows = _sqlite_payloads(
                    conn,
                    "SELECT payload FROM final_assignments WHERE database = ? AND table_name_lower = ? "
                    "AND column_name_lower = ? ORDER BY ordinal",
                    (database_norm, table_lower, column_lower),
                )
            ops_rows = _sqlite_payloads(
                conn,
                "SELECT DISTINCT o.payload FROM operations o WHERE o.database = ? AND ("
                "EXISTS (SELECT 1 FROM operation_tables t WHERE t.operation_id = o.id "
                "AND t.database = ? AND t.table_name_lower = ?) "
                "OR o.table_name_lower IS NULL OR o.parse_status IN ('unresolved', 'partial') "
                "OR o.kind = 'unresolved') ORDER BY o.ordinal",
                (database_norm, database_norm, table_lower),
            )
        except sqlite3.Error:
            lineage_rows = []
            final_rows = []
            ops_rows = []
            conn.close()
            conn = None
        finally:
            if conn is not None:
                conn.close()
    if conn is None:
        lineage_rows = [
            entry
            for entry in _iter_artifact_jsonl_optional(cfg, manifest, "lineage.jsonl")
            if isinstance(entry, dict)
            and str(entry.get("database") or "").lower() == database_norm
            and str(entry.get("table") or "").lower() == table_lower
            and (column_lower is None or str(entry.get("column") or "").lower() == column_lower)
        ]
        final_rows = [
            entry
            for entry in _iter_artifact_jsonl_optional(cfg, manifest, "final_assignments.jsonl")
            if isinstance(entry, dict)
            and str(entry.get("database") or "").lower() == database_norm
            and str(entry.get("table") or "").lower() == table_lower
            and (column_lower is None or str(entry.get("column") or "").lower() == column_lower)
        ]
        ops_rows = []
        for op in _iter_artifact_jsonl(cfg, manifest, "operations.jsonl"):
            op_db = str(op.get("database") or op.get("stream") or "").lower()
            if op_db != database_norm:
                continue
            touched = _op_touches_table(op, database_norm, table_lower)
            op_table = op.get("table")
            null_table = op_table is None or not str(op_table).strip()
            if (
                touched
                or null_table
                or op.get("parse_status") in ("unresolved", "partial")
                or op.get("kind") == "unresolved"
            ):
                ops_rows.append(op)

    # Lineage entries matching the requested key/column.
    matched_lineage = [
        entry for entry in lineage_rows if _entry_matches_keys(entry, pairs)
    ]
    if column_lower is not None:
        matched_lineage = [
            entry
            for entry in matched_lineage
            if str(entry.get("column") or "").lower() == column_lower
        ]

    # Operations: exact vs possible vs unrelated.
    exact_matches: list[dict[str, Any]] = []
    possible_matches: list[dict[str, Any]] = []
    for op in ops_rows:
        if not _op_affects_record(op, database_norm, table_lower):
            continue
        if column_lower is not None and not _op_touches_column(op, column_lower):
            continue
        relation = _selector_relation(op.get("selector"), pairs)
        if relation == "exact":
            exact_matches.append(op)
        elif relation == "possible":
            possible_matches.append(op)

    # Final assignments (use artifact records when present, else derive from lineage).
    matching_final = [
        entry
        for entry in final_rows
        if _entry_matches_keys(entry, pairs)
        and (column_lower is None or str(entry.get("column") or "").lower() == column_lower)
    ]
    if not matching_final and matched_lineage:
        grouped: dict[str, dict[str, Any]] = {}
        for entry in matched_lineage:
            col_key = str(entry.get("column") or "")
            grouped[col_key.lower()] = entry
        for col_key in sorted(grouped.keys()):
            entry = grouped[col_key]
            action = str(entry.get("action") or "")
            value = None if action == "delete" else entry.get("value")
            derived = dict(entry)
            derived["value"] = value
            derived.setdefault("evidence", entry.get("evidence") or entry.get("confidence") or "static_conditional")
            derived["derived_from_lineage"] = True
            matching_final.append(derived)

    def _assignment_summary(record: dict[str, Any]) -> tuple[Any, Any, Any]:
        effective = _final_assignment_value(record)
        evidence = _evidence_label(record)
        verified = _runtime_verified_value(record, effective)
        return effective, evidence, verified

    if column_lower is not None:
        final_record = matching_final[-1] if matching_final else None
        if final_record is not None:
            effective_value, evidence_label, verified_value = _assignment_summary(final_record)
        else:
            effective_value, evidence_label, verified_value = None, None, None
        final_assignment_out: Any = final_record
    else:
        final_list: list[dict[str, Any]] = []
        seen_cols: dict[str, int] = {}
        for record in matching_final:
            col_name = str(record.get("column") or "").lower()
            if col_name in seen_cols:
                final_list[seen_cols[col_name]] = record
            else:
                seen_cols[col_name] = len(final_list)
                final_list.append(record)
        final_list.sort(key=lambda r: str(r.get("column") or "").lower())
        final_assignment_out = final_list
        effective_map: dict[str, Any] = {}
        evidence_map: dict[str, str | None] = {}
        verified_map: dict[str, Any] = {}
        any_verified = False
        for record in final_list:
            col_name = str(record.get("column") or "")
            effective, evidence, verified = _assignment_summary(record)
            effective_map[col_name] = effective
            evidence_map[col_name] = evidence
            if verified is not None:
                any_verified = True
                verified_map[col_name] = verified
        effective_value = effective_map
        evidence_label = evidence_map
        verified_value = verified_map if any_verified else None

    total = len(matched_lineage)
    page = matched_lineage[offset : offset + limit]

    try:
        catalog = _read_json_artifact(cfg, manifest, "schema_catalog.json")
    except (StorageError, ValueError):
        catalog = None
    coverage_complete, coverage_notes, coverage_gap_codes = _table_coverage(
        cfg,
        manifest,
        database_norm,
        table_lower,
        pairs,
        matched_lineage,
        ops_rows,
        len(exact_matches),
        len(possible_matches),
    )

    result = _page_dict(
        page,
        total,
        limit,
        offset,
        database=database_norm,
        table=table.strip(),
        key_pairs=[[col, val] for col, val in pairs],
        column=column.strip() if column is not None else None,
        lineage=page,
        lineage_total=total,
        exact_matches=exact_matches[:limit],
        exact_total=len(exact_matches),
        possible_matches=possible_matches[:limit],
        possible_total=len(possible_matches),
        final_assignment=final_assignment_out,
        effective_value=effective_value,
        evidence=evidence_label,
        evidence_label=evidence_label,
        verified_effective_value=verified_value,
        coverage_complete=coverage_complete,
        coverage_notes=coverage_notes,
        coverage_gap_codes=coverage_gap_codes,
        matched=bool(matched_lineage or exact_matches or possible_matches),
    )
    return result


def query_explain(cfg: Config, operation_id: str) -> dict[str, Any]:
    """Return an operation plus its raw active source slice with span checks."""
    if not isinstance(operation_id, str) or not operation_id.strip():
        raise ValueError("operation_id must be a non-empty string")
    manifest = _load_manifest(cfg)
    op: dict[str, Any] | None = None
    conn = _open_sqlite(cfg, manifest)
    if conn is not None:
        try:
            row = conn.execute(
                "SELECT payload FROM operations WHERE id = ? ORDER BY ordinal LIMIT 1",
                (operation_id,),
            ).fetchone()
            if row is not None:
                op = json.loads(row[0])
        except sqlite3.Error:
            op = None
        finally:
            conn.close()
    if op is None:
        for candidate in _iter_artifact_jsonl(cfg, manifest, "operations.jsonl"):
            if isinstance(candidate, dict) and candidate.get("id") == operation_id:
                op = candidate
                break
    if op is None:
        raise KeyError(f"unknown operation id: {operation_id}")

    relpath = validate_active_relpath(str(op.get("path") or ""), cfg.migrations_rel)
    source_file = cfg.repo_root / relpath
    assert_no_symlink_components(source_file, cfg.repo_root)
    if not source_file.is_file():
        raise IndexMissingError(f"active source file for operation is missing: {relpath}")
    data = source_file.read_bytes()
    encoding = "utf-8"
    migration_id = op.get("migration_id")
    if migration_id:
        try:
            for rec in _iter_artifact_jsonl(cfg, manifest, "migrations.jsonl"):
                if rec.get("id") == migration_id:
                    enc = rec.get("encoding")
                    if isinstance(enc, str) and enc:
                        encoding = enc
                    break
        except StorageError:
            pass
    try:
        text = data.decode(encoding)
    except (LookupError, UnicodeDecodeError):
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            encoding = "utf-8-replace"
            text = data.decode("utf-8", errors="replace")

    source = op.get("source") if isinstance(op.get("source"), dict) else {}
    try:
        start = int(source.get("start_offset"))
        end = int(source.get("end_offset"))
        start_line = int(source.get("start_line"))
        end_line = int(source.get("end_line"))
    except (TypeError, ValueError) as exc:
        raise SpanError(f"operation {operation_id} has a malformed source span") from exc
    if start < 0 or end < start or end > len(text):
        raise SpanError(
            f"operation {operation_id} source offsets [{start},{end}] are outside {relpath} (length {len(text)})"
        )
    line_count = text.count("\n") + 1
    if start_line < 1 or end_line < start_line or end_line > line_count:
        raise SpanError(
            f"operation {operation_id} source lines [{start_line},{end_line}] are invalid for {relpath}"
        )
    raw_source = text[start:end]
    slice_sha = sha256_text(raw_source)
    statement_sha = source.get("statement_sha256")
    sha_match = bool(
        statement_sha
        and (
            slice_sha == statement_sha
            or sha256_text(raw_source.strip()) == statement_sha
        )
    )
    line_index = LineIndex(text)
    actual_start_line = line_index.line_at(start)
    actual_end_line = line_index.line_at(max(start, end - 1)) if end > start else actual_start_line
    line_numbers_valid = actual_start_line == start_line and actual_end_line == end_line
    current_file_sha = sha256_bytes(data)
    expected_sha = None
    inputs = manifest.get("inputs")
    if isinstance(inputs, dict):
        expected_sha = inputs.get(relpath)
    if expected_sha is None:
        try:
            for rec in _iter_artifact_jsonl(cfg, manifest, "migrations.jsonl"):
                if rec.get("path") == relpath:
                    expected_sha = rec.get("sha256")
                    break
        except StorageError:
            pass
    source_changed = bool(expected_sha and current_file_sha != expected_sha)
    return {
        "operation": op,
        "operation_id": operation_id,
        "migration_id": op.get("migration_id"),
        "path": relpath,
        "raw_source": raw_source,
        "raw_source_sha256": slice_sha,
        "source": source,
        "start_line": start_line,
        "end_line": end_line,
        "line_numbers_valid": line_numbers_valid,
        "statement_sha256_match": sha_match,
        "source_file_sha256": current_file_sha,
        "source_file_sha256_match": not source_changed if expected_sha else None,
        "source_changed": source_changed,
        "encoding": encoding,
    }


def query_overrides(
    cfg: Config, database: str | None = None, limit: int = 100, offset: int = 0
) -> dict[str, Any]:
    """List override edges, optionally filtered by database."""
    manifest = _load_manifest(cfg)
    limit, offset = _norm_page(cfg, limit, offset)
    database = _normalize_database_filter(database)
    conn = _open_sqlite(cfg, manifest)
    rows: list[dict[str, Any]] = []
    if conn is not None:
        try:
            if database is None:
                rows = _sqlite_payloads(conn, "SELECT payload FROM overrides ORDER BY ordinal")
            else:
                rows = _sqlite_payloads(
                    conn,
                    "SELECT payload FROM overrides WHERE database = ? ORDER BY ordinal",
                    (database,),
                )
        except sqlite3.Error:
            rows = []
            conn.close()
            conn = None
        finally:
            if conn is not None:
                conn.close()
    if conn is None:
        rows = []
        for row in _iter_artifact_jsonl_optional(cfg, manifest, "overrides.jsonl"):
            if database is not None and _record_database(row) != database:
                continue
            rows.append(row)
    total = len(rows)
    page = rows[offset : offset + limit]
    by_kind: dict[str, int] = {}
    for row in rows:
        if isinstance(row, dict):
            kind = str(row.get("kind") or row.get("type") or "unknown")
            by_kind[kind] = by_kind.get(kind, 0) + 1
    return _page_dict(
        page,
        total,
        limit,
        offset,
        database=database,
        summary={"total": total, "by_kind": by_kind},
    )


def query_dependencies(
    cfg: Config,
    migration_id: str | None = None,
    limit: int = 200,
    offset: int = 0,
) -> dict[str, Any]:
    """List dependency edges, optionally for a migration, with summary."""
    manifest = _load_manifest(cfg)
    limit, offset = _norm_page(cfg, limit, offset)
    targets: set[str] | None = None
    if migration_id is not None:
        if not isinstance(migration_id, str) or not migration_id.strip():
            raise ValueError("migration_id must be a non-empty string")
        targets = set()
        for rec in _iter_artifact_jsonl(cfg, manifest, "migrations.jsonl"):
            if rec.get("id") == migration_id or rec.get("native_id") == migration_id:
                targets.add(str(rec.get("id")))
        if not targets:
            raise KeyError(f"unknown migration id: {migration_id}")
    conn = _open_sqlite(cfg, manifest)
    rows: list[dict[str, Any]] = []
    if conn is not None:
        try:
            if targets is None:
                rows = _sqlite_payloads(conn, "SELECT payload FROM dependencies ORDER BY ordinal")
            else:
                placeholders = ",".join("?" for _ in targets)
                ordered_targets = sorted(targets)
                rows = _sqlite_payloads(
                    conn,
                    f"SELECT payload FROM dependencies WHERE from_migration IN ({placeholders}) "
                    f"OR to_migration IN ({placeholders}) ORDER BY ordinal",
                    tuple(ordered_targets) * 2,
                )
        except sqlite3.Error:
            rows = []
            conn.close()
            conn = None
        finally:
            if conn is not None:
                conn.close()
    if conn is None:
        rows = []
        for row in _iter_artifact_jsonl_optional(cfg, manifest, "dependencies.jsonl"):
            if targets is not None and not (
                row.get("from_migration") in targets or row.get("to_migration") in targets
            ):
                continue
            rows.append(row)
    total = len(rows)
    page = rows[offset : offset + limit]
    by_type: dict[str, int] = {}
    by_provenance: dict[str, int] = {}
    by_database: dict[str, int] = {}
    from_count = 0
    to_count = 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        dep_type = str(row.get("type") or "unknown")
        provenance = str(row.get("provenance") or "unknown")
        db = str(row.get("database") or "unknown")
        by_type[dep_type] = by_type.get(dep_type, 0) + 1
        by_provenance[provenance] = by_provenance.get(provenance, 0) + 1
        by_database[db] = by_database.get(db, 0) + 1
        if targets is not None:
            if row.get("from_migration") in targets:
                from_count += 1
            if row.get("to_migration") in targets:
                to_count += 1
    summary = {
        "total": total,
        "by_type": by_type,
        "by_provenance": by_provenance,
        "by_database": by_database,
        "from_count": from_count,
        "to_count": to_count,
    }
    return _page_dict(
        page,
        total,
        limit,
        offset,
        migration_id=migration_id,
        resolved_migration_ids=sorted(targets) if targets is not None else None,
        summary=summary,
    )


def query_conflicts(
    cfg: Config,
    severity: str | None = None,
    database: str | None = None,
    limit: int = 200,
    offset: int = 0,
) -> dict[str, Any]:
    """List findings (suppressed findings remain present and visible)."""
    manifest = _load_manifest(cfg)
    limit, offset = _norm_page(cfg, limit, offset)
    if severity is not None:
        if not isinstance(severity, str) or severity not in model.FINDING_SEVERITIES:
            raise ValueError(f"unknown severity: {severity!r}")
    database = _normalize_database_filter(database)
    conn = _open_sqlite(cfg, manifest)
    rows: list[dict[str, Any]] = []
    if conn is not None:
        try:
            clauses: list[str] = []
            params: list[Any] = []
            if severity is not None:
                clauses.append("severity = ?")
                params.append(severity)
            if database is not None:
                clauses.append("database = ?")
                params.append(database)
            where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
            rows = _sqlite_payloads(conn, f"SELECT payload FROM findings{where} ORDER BY ordinal", params)
        except sqlite3.Error:
            rows = []
            conn.close()
            conn = None
        finally:
            if conn is not None:
                conn.close()
    if conn is None:
        rows = []
        for row in _iter_artifact_jsonl(cfg, manifest, "findings.jsonl"):
            if severity is not None and row.get("severity") != severity:
                continue
            if database is not None and _record_database(row) != database:
                continue
            rows.append(row)
    total = len(rows)
    page = rows[offset : offset + limit]
    by_severity: dict[str, int] = {}
    by_category: dict[str, int] = {}
    suppressed_count = 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        sev = str(row.get("severity") or "unknown")
        cat = str(row.get("category") or "unknown")
        by_severity[sev] = by_severity.get(sev, 0) + 1
        by_category[cat] = by_category.get(cat, 0) + 1
        if row.get("suppressed") is True:
            suppressed_count += 1
    summary = {
        "total": total,
        "by_severity": by_severity,
        "by_category": by_category,
        "suppressed": suppressed_count,
        "active": total - suppressed_count,
        "include_suppressed": True,
    }
    return _page_dict(
        page,
        total,
        limit,
        offset,
        severity=severity,
        database=database,
        summary=summary,
    )


def coverage_report(cfg: Config) -> dict[str, Any]:
    """Return the canonical coverage report artifact."""
    manifest = _load_manifest(cfg)
    coverage = _read_json_artifact(cfg, manifest, "coverage.json")
    if not isinstance(coverage, dict):
        raise IndexInvalidError("coverage.json must be a JSON object")
    if coverage.get("schema_version") != SCHEMA_VERSION:
        raise IndexInvalidError("coverage.json schema_version mismatch")
    return coverage


def query_coverage(cfg: Config) -> dict[str, Any]:
    """Alias for :func:`coverage_report`."""
    return coverage_report(cfg)


def query_stats(cfg: Config) -> dict[str, Any]:
    """Compact summary of manifest counts, findings, candidates and coverage."""
    manifest = _load_manifest(cfg)
    counts = manifest.get("counts") if isinstance(manifest.get("counts"), dict) else {}
    findings_total = 0
    findings_by_severity: dict[str, int] = {}
    findings_suppressed = 0
    candidates_total = 0
    candidates_by_status: dict[str, int] = {}
    candidates_by_type: dict[str, int] = {}
    conn = _open_sqlite(cfg, manifest)
    if conn is not None:
        try:
            findings_total = conn.execute("SELECT COUNT(*) FROM findings").fetchone()[0]
            for sev, count in conn.execute("SELECT severity, COUNT(*) FROM findings GROUP BY severity"):
                findings_by_severity[str(sev)] = int(count)
            findings_suppressed = conn.execute(
                "SELECT COUNT(*) FROM findings WHERE suppressed = 1"
            ).fetchone()[0]
            candidates_total = conn.execute("SELECT COUNT(*) FROM candidates").fetchone()[0]
            for status, count in conn.execute("SELECT status, COUNT(*) FROM candidates GROUP BY status"):
                candidates_by_status[str(status)] = int(count)
            for ctype, count in conn.execute("SELECT type, COUNT(*) FROM candidates GROUP BY type"):
                candidates_by_type[str(ctype)] = int(count)
        except sqlite3.Error:
            conn.close()
            conn = None
        finally:
            if conn is not None:
                conn.close()
    if conn is None:
        for finding in _iter_artifact_jsonl(cfg, manifest, "findings.jsonl"):
            findings_total += 1
            sev = str(finding.get("severity") or "unknown")
            findings_by_severity[sev] = findings_by_severity.get(sev, 0) + 1
            if finding.get("suppressed") is True:
                findings_suppressed += 1
        for cand in _iter_artifact_jsonl_optional(cfg, manifest, "consolidation_candidates.jsonl"):
            candidates_total += 1
            status = str(cand.get("status") or "unknown")
            ctype = str(cand.get("type") or "unknown")
            candidates_by_status[status] = candidates_by_status.get(status, 0) + 1
            candidates_by_type[ctype] = candidates_by_type.get(ctype, 0) + 1

    coverage_summary: dict[str, Any] = {}
    try:
        coverage = _read_json_artifact(cfg, manifest, "coverage.json")
        if isinstance(coverage, dict):
            coverage_summary = {
                "files": coverage.get("files"),
                "statements": coverage.get("statements"),
                "operations": coverage.get("operations"),
                "unresolved": coverage.get("unresolved"),
                "limitations": len(coverage.get("limitations") or []),
            }
    except (StorageError, ValueError):
        coverage_summary = {"error": "coverage_unavailable"}

    consolidation_report: Any = None
    try:
        consolidation_report = _read_json_artifact(cfg, manifest, "consolidation_report.json")
    except (StorageError, ValueError):
        consolidation_report = None

    sqlite_present = (cfg.generated_dir / SQLITE_FILENAME).is_file()
    return {
        "schema_version": SCHEMA_VERSION,
        "tool_version": TOOL_VERSION,
        "parser_version": PARSER_VERSION,
        "ordering_policy": ORDERING_POLICY,
        "corpus_digest": manifest.get("corpus_digest"),
        "input_fingerprint": manifest.get("input_fingerprint"),
        "config_fingerprint": manifest.get("config_fingerprint"),
        "counts": counts,
        "streams": manifest.get("streams") or {},
        "findings": {
            "total": findings_total,
            "by_severity": findings_by_severity,
            "suppressed": findings_suppressed,
            "active": findings_total - findings_suppressed,
        },
        "candidates": {
            "total": candidates_total,
            "by_status": candidates_by_status,
            "by_type": candidates_by_type,
        },
        "coverage": coverage_summary,
        "consolidation_report": consolidation_report,
        "artifacts": len(manifest.get("artifacts") or {}),
        "sqlite": {"present": sqlite_present, "authoritative": False},
    }
