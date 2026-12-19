"""Shared constants helpers and stable IDs for the migration index.

Canonical model fields (kept in sync with schemas/*.schema.json):
- manifest.json: schema_version, tool_version, parser_version, ordering_policy,
  config_fingerprint, input_fingerprint, corpus_digest, counts, scope, artifacts.
- migrations.jsonl: id, native_id, database, stream, path, sha256, bytes,
  line_ending, encoding, has_bom, runner_discovered, runner_order, guard_form,
  ledger_ids, markers, statement_count, inner_statement_count,
  operation_count, effective_operation_count, unresolved_count, parse_status,
  diagnostics.
- operations.jsonl: id, migration_id, path, database, stream, statement_ordinal,
  operation_ordinal, role (wrapper|guard|effective), effective, kind, table,
  target_database, writes, reads, selector, assignment_values, values,
  condition, parse_status, confidence, evidence, raw_excerpt, source
  {start_line,end_line,start_offset,end_offset,statement_sha256}, flags,
  diagnostics, ddl.
- dependencies.jsonl: id, from_operation, to_operation, type, database, table,
  columns, selector, from_migration, to_migration, provenance, confidence,
  reason.
- findings.jsonl: id, category, severity, confidence, title, explanation,
  involved_operations, involved_migrations, source_locations, suggested_review,
  suppressed, suppression, database, table, columns, metadata.
- coverage.json: schema_version, file denominator/numerator, statement
  denominators, operation counts, unresolved counts, construct counts,
  limitations list.
"""

from __future__ import annotations

from typing import Any

from . import ORDERING_POLICY, PARSER_VERSION, SCHEMA_VERSION, TOOL_VERSION
from .util import canonical_json, sha256_text, stable_id

EVIDENCE_LEVELS = (
    "static_exact",
    "static_conditional",
    "static_symbolic",
    "runtime_observed",
    "unresolved",
)

FINDING_SEVERITIES = ("info", "low", "medium", "high")

EXIT_OK = 0
EXIT_CHECK_FAILED = 1
EXIT_INVALID = 2
EXIT_STALE = 3
EXIT_BLOCKED = 4
EXIT_UNAVAILABLE = 5


def migration_id(native_id: str, database: str) -> str:
    """Stable migration record ID (native 14-digit ID + execution stream)."""
    return f"{native_id}_{database}"


def operation_id(
    path: str,
    statement_ordinal: int,
    operation_ordinal: int,
    kind: str,
) -> str:
    return stable_id("op", path, statement_ordinal, operation_ordinal, kind)


def finding_id(category: str, *parts: Any) -> str:
    return stable_id("find", category, *parts)


def candidate_id(kind: str, *parts: Any) -> str:
    return stable_id("cand", kind, *parts)


def dependency_id(dep_type: str, from_op: str, to_op: str, *parts: Any) -> str:
    return stable_id("dep", dep_type, from_op, to_op, *parts)


def digest_object(obj: Any) -> str:
    """SHA-256 of canonical JSON (used for plan digests and fingerprints)."""
    return sha256_text(canonical_json(obj))


def schema_fingerprint() -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "tool_version": TOOL_VERSION,
        "parser_version": PARSER_VERSION,
        "ordering_policy": ORDERING_POLICY,
    }
