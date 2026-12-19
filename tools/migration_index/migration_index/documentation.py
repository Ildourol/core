"""Human-readable migration catalogue and report generator.

This module is a read-only consumer of the canonical migration index and the
permanent maintenance ledger.  It never parses SQL itself, never scans the
active migration directory directly, and never opens excluded historical
directories such as ``old_migrations``.  All generated files live under
``docs/database/migration-index/catalogue/`` and are published atomically after
ownership validation against ``generated_manifest.json``.
"""

from __future__ import annotations

from collections import Counter, defaultdict
import fnmatch
import hashlib
import json
import math
import os
from pathlib import Path
import posixpath
import re
import shutil
import sqlite3
import tempfile
from typing import Any, Iterable, Iterator, Mapping, Sequence

from . import SCHEMA_VERSION, TOOL_VERSION, reporting
from .config import Config
from .history import History
from .model import (
    EXIT_BLOCKED,
    EXIT_CHECK_FAILED,
    EXIT_INVALID,
    EXIT_OK,
    EXIT_STALE,
)
from .util import (
    ScopeError,
    assert_no_symlink_components,
    canonical_json,
    iter_jsonl,
    normalize_relpath,
    read_json,
    sha256_bytes,
    sha256_file,
    sha256_text,
    validate_active_relpath,
)

CATALOGUE_REL = "docs/database/migration-index/catalogue"
MANIFEST_FILENAME = "generated_manifest.json"
GENERATOR_NAME = "migration-index-docs"
GENERATOR_VERSION = "1"
CATEGORY_MAP_PATH = Path(__file__).resolve().parents[1] / "category_map.json"

STREAM_ORDER = {"world": 0, "characters": 1, "logon": 2, "logs": 3}
DDL_KINDS = frozenset({"alter_table", "create_table", "drop_table", "truncate"})
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2, "info": 3}
PAGE_LIMITS = {
    "statements": 300,
    "lineage": 400,
    "overrides": 250,
    "findings": 250,
    "candidates": 200,
    "dependencies": 250,
    "category_ops": 1000,
    "candidates_report": 1000,
    "superseded_details": 2000,
}


class DocumentationError(Exception):
    """Structured documentation failure with an actionable code."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        exit_code: int = EXIT_INVALID,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = exit_code
        self.details = details


# ---------------------------------------------------------------------------
# Category mapping
# ---------------------------------------------------------------------------

def load_category_map(path: Path | None = None) -> dict[str, Any]:
    map_path = Path(path) if path is not None else CATEGORY_MAP_PATH
    try:
        raw = read_json(map_path)
    except (OSError, ValueError) as exc:
        raise DocumentationError(
            "category_map_invalid",
            f"cannot load category mapping {map_path.name}: {exc}",
        ) from exc
    if not isinstance(raw, dict):
        raise DocumentationError("category_map_invalid", "category mapping must be an object")
    version = raw.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise DocumentationError("category_map_invalid", "category mapping needs a positive integer version")
    categories = raw.get("categories")
    if not isinstance(categories, list) or not categories:
        raise DocumentationError("category_map_invalid", "category mapping needs a non-empty categories list")
    ids: list[str] = []
    for item in categories:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            raise DocumentationError("category_map_invalid", "each category needs a string id")
        cid = item["id"]
        if not re.fullmatch(r"[a-z0-9_]+", cid):
            raise DocumentationError("category_map_invalid", f"invalid category id: {cid!r}")
        ids.append(cid)
    if len(set(ids)) != len(ids):
        raise DocumentationError("category_map_invalid", "duplicate category id")
    fallback = raw.get("uncategorized_fallback")
    if fallback not in ids:
        raise DocumentationError("category_map_invalid", "uncategorized_fallback must name a category")
    rules = raw.get("rules")
    if not isinstance(rules, list):
        raise DocumentationError("category_map_invalid", "category mapping rules must be a list")
    for rule in rules:
        if not isinstance(rule, dict) or not isinstance(rule.get("pattern"), str):
            raise DocumentationError("category_map_invalid", "each rule needs a string pattern")
        rule_cats = rule.get("categories")
        if not isinstance(rule_cats, list) or not rule_cats:
            raise DocumentationError("category_map_invalid", "each rule needs categories")
        for cat in rule_cats:
            if cat not in ids:
                raise DocumentationError("category_map_invalid", f"unknown category {cat!r} in rule")
    return raw


def category_map_sha256(path: Path | None = None) -> str:
    map_path = Path(path) if path is not None else CATEGORY_MAP_PATH
    return sha256_file(map_path)


def category_ids(cmap: Mapping[str, Any]) -> list[str]:
    return [str(item["id"]) for item in cmap["categories"]]


def category_titles(cmap: Mapping[str, Any]) -> dict[str, str]:
    return {str(item["id"]): str(item.get("title") or item["id"]) for item in cmap["categories"]}


def _ordered_categories(values: Iterable[str], cmap: Mapping[str, Any]) -> list[str]:
    wanted = set(values)
    return [cid for cid in category_ids(cmap) if cid in wanted]


def categorize_table(table: str, cmap: Mapping[str, Any]) -> tuple[list[str], bool]:
    """Return (ordered categories, uncategorized)."""
    name = str(table or "").strip()
    if not name:
        return [], True
    lower = name.lower()
    matched: list[str] = []
    for rule in cmap.get("rules", []):
        pattern = str(rule.get("pattern", "")).lower()
        if pattern and fnmatch.fnmatchcase(lower, pattern):
            matched.extend(str(c) for c in rule.get("categories", []))
    if not matched:
        return [], True
    return _ordered_categories(matched, cmap), False


def categorize_tables(tables: Iterable[str], cmap: Mapping[str, Any]) -> tuple[list[str], list[str]]:
    cats: list[str] = []
    uncategorized: set[str] = set()
    for table in tables:
        table_cats, is_unc = categorize_table(table, cmap)
        if is_unc:
            if str(table or "").strip():
                uncategorized.add(str(table).strip())
        else:
            cats.extend(table_cats)
    return _ordered_categories(cats, cmap), sorted(uncategorized, key=lambda s: s.lower())


def operation_tables(op: Mapping[str, Any]) -> list[str]:
    """Best-effort list of table names touched by an operation (display only)."""
    out: set[str] = set()

    def add(value: Any) -> None:
        if isinstance(value, str) and value.strip():
            out.add(value.strip())

    add(op.get("table"))
    if isinstance(op.get("insert"), Mapping):
        add(op["insert"].get("table"))
    if isinstance(op.get("ddl"), Mapping):
        add(op["ddl"].get("table"))
    for key in ("writes", "reads"):
        items = op.get(key)
        if isinstance(items, list):
            for item in items:
                if isinstance(item, Mapping):
                    for field in ("table", "table_name", "target_table"):
                        add(item.get(field))
    for key in ("assignments",):
        items = op.get(key)
        if isinstance(items, list):
            for item in items:
                if isinstance(item, Mapping):
                    for field in ("table", "table_name", "target_table"):
                        add(item.get(field))
    return sorted(out, key=lambda s: (s.lower(), s))


def operation_categories(op: Mapping[str, Any], cmap: Mapping[str, Any]) -> tuple[list[str], list[str], list[str]]:
    tables = operation_tables(op)
    cats, unc = categorize_tables(tables, cmap)
    if str(op.get("kind") or "") in DDL_KINDS:
        cats = _ordered_categories([*cats, "schema"], cmap)
    if not cats and op.get("effective"):
        cats = [str(cmap.get("uncategorized_fallback") or "other")]
    return cats, tables, unc


# ---------------------------------------------------------------------------
# Markdown and value rendering helpers
# ---------------------------------------------------------------------------

def _md_text(value: Any) -> str:
    text = "" if value is None else str(value)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = (
        text.replace("\\", "\\\\")
        .replace("|", "\\|")
        .replace("`", "\\`")
        .replace("*", "\\*")
        .replace("_", "\\_")
        .replace("[", "\\[")
        .replace("]", "\\]")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    return text.replace("\n", "<br>")


def _md_code(value: Any) -> str:
    text = "" if value is None else str(value)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("|", "\\|")
    if "\n" in text:
        text = text.replace("\n", " ")
    fence = "`"
    while fence in text:
        fence += "`"
    if fence != "`":
        return f"{fence} {text} {fence}"
    return f"`{text}`"


def _fence_code(text: str, language: str = "") -> str:
    longest = 0
    for match in re.finditer(r"`+", text):
        longest = max(longest, len(match.group(0)))
    fence = "`" * max(3, longest + 1)
    return f"{fence}{language}\n{text}\n{fence}"


def _fmt_val(value: Any) -> str:
    try:
        return reporting.format_value(value)
    except Exception:
        return "" if value is None else str(value)


def _key_text(columns: Any, values: Any, signature: Any = None, scope: Any = None) -> str:
    parts: list[str] = []
    cols = columns if isinstance(columns, (list, tuple)) else []
    vals = values if isinstance(values, (list, tuple)) else []
    for idx, val in enumerate(vals):
        col = str(cols[idx]) if idx < len(cols) else f"#{idx + 1}"
        parts.append(f"{col}={_fmt_val(val)}")
    if len(cols) > len(vals):
        for col in cols[len(vals):]:
            parts.append(str(col))
    if parts:
        return ", ".join(parts)
    if isinstance(signature, str) and signature:
        return signature
    if isinstance(scope, str) and scope:
        return f"scope={scope}"
    return "broad / unknown"


def _selector_summary(selector: Any) -> str:
    if not isinstance(selector, Mapping):
        return "not a table selector"
    typ = str(selector.get("type") or "unknown")
    if typ == "not_a_table_operation":
        return "not a table operation"
    key_cols = selector.get("key_columns")
    key_vals = selector.get("key_values")
    parts = [f"type={typ}"]
    if isinstance(key_cols, (list, tuple)) and key_cols:
        parts.append("keys=" + ",".join(str(c) for c in key_cols))
    if isinstance(key_vals, (list, tuple)) and key_vals:
        shown = key_vals[:6]
        vals = ", ".join(_fmt_val(v) for v in shown)
        if len(key_vals) > len(shown):
            vals += f", ... ({len(key_vals)} values total)"
        parts.append(f"values=[{vals}]")
    extra_keys = [
        k for k in ("predicate", "range", "raw", "where", "expression", "source", "reason", "truncated", "original_count")
        if k in selector and selector.get(k) not in (None, "", [], False)
    ]
    for key in extra_keys:
        value = selector.get(key)
        if isinstance(value, (Mapping, list, tuple)):
            text = canonical_json(value)
            if len(text) > 120:
                text = text[:117] + "... (see canonical selector)"
        else:
            text = str(value)
        parts.append(f"{key}={text}")
    return "; ".join(parts)


def _columns_text(op: Mapping[str, Any]) -> str:
    columns: set[str] = set()
    for key in ("writes", "assignments"):
        items = op.get(key)
        if isinstance(items, list):
            for item in items:
                if isinstance(item, Mapping):
                    for field in ("column", "column_name", "name"):
                        if isinstance(item.get(field), str) and item[field]:
                            columns.add(str(item[field]))
                    cols = item.get("columns")
                    if isinstance(cols, (list, tuple)):
                        columns.update(str(c) for c in cols if c is not None)
    insert = op.get("insert")
    if isinstance(insert, Mapping):
        cols = insert.get("columns")
        if isinstance(cols, (list, tuple)):
            columns.update(str(c) for c in cols if c is not None)
    selector = op.get("selector")
    if isinstance(selector, Mapping) and isinstance(selector.get("key_columns"), (list, tuple)):
        columns.update(str(c) for c in selector["key_columns"] if c is not None)
    return ", ".join(sorted(columns, key=lambda s: s.lower()))


def _op_explanation(op: Mapping[str, Any]) -> str:
    kind = str(op.get("kind") or "unknown")
    table = str(op.get("table") or "")
    role = str(op.get("role") or "")
    effective = "effective" if op.get("effective") else ("non-effective " + role if role else "non-effective")
    pieces: list[str] = []
    if kind in ("update", "delete", "replace", "insert", "insert_select"):
        verb = kind.upper().replace("_", " ")
        target = f" {table}" if table else ""
        cols = _columns_text(op)
        pieces.append(f"{verb}{target}")
        if cols:
            pieces.append(f"columns: {cols}")
        if isinstance(op.get("insert"), Mapping):
            insert = op["insert"]
            count = insert.get("row_count")
            if count is not None:
                pieces.append(f"rows={count}")
            if insert.get("rows_truncated"):
                pieces.append("insert expansion truncated")
        selector = _selector_summary(op.get("selector"))
        if selector and selector != "not a table selector":
            pieces.append(selector)
    elif kind in DDL_KINDS:
        ddl = op.get("ddl") if isinstance(op.get("ddl"), Mapping) else {}
        action = ddl.get("action") or kind
        pieces.append(f"DDL {action} on {table or 'schema object'}")
    else:
        excerpt = str(op.get("raw_excerpt") or "").strip().replace("\n", " ")
        if len(excerpt) > 120:
            excerpt = excerpt[:117] + "..."
        pieces.append(f"{kind}: {excerpt}" if excerpt else kind)
    pieces.append(f"[{effective}; status={op.get('parse_status')}; confidence={op.get('confidence')}]")
    return "; ".join(str(p) for p in pieces if p)


def _safe_meta(value: Any) -> Any:
    """Redact secret-like keys before rendering recorded approval metadata."""
    if isinstance(value, Mapping):
        out: dict[str, Any] = {}
        for key, child in sorted(value.items(), key=lambda kv: str(kv[0])):
            k = str(key)
            if any(word in k.lower() for word in ("password", "secret", "token", "credential")):
                out[k] = "<redacted>"
            else:
                out[k] = _safe_meta(child)
        return out
    if isinstance(value, list):
        return [_safe_meta(v) for v in value]
    return value


def _meta_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return canonical_json(_safe_meta(value))


# ---------------------------------------------------------------------------
# Generated file writer and ownership / atomic publication
# ---------------------------------------------------------------------------

class _Writer:
    def __init__(self, staging_dir: Path) -> None:
        self.staging_dir = staging_dir
        self.files: dict[str, dict[str, Any]] = {}

    def write_text(self, relpath: str, text: str, *, kind: str) -> None:
        rel = _validate_generated_relpath(relpath)
        if rel in self.files:
            raise DocumentationError("duplicate_generated_path", f"duplicate generated path: {rel}")
        target = self.staging_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        data = text.encode("utf-8")
        target.write_bytes(data)
        self.files[rel] = {"sha256": sha256_bytes(data), "bytes": len(data), "kind": kind}


def _validate_generated_relpath(relpath: str) -> str:
    raw = str(relpath)
    if "\\" in raw:
        raise DocumentationError("invalid_generated_path", f"generated path must use forward slashes: {relpath!r}")
    text = raw
    if not text or text.startswith("/") or re.match(r"^[A-Za-z]:", text):
        raise DocumentationError("invalid_generated_path", f"generated path must be relative: {relpath!r}")
    parts = text.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise DocumentationError("invalid_generated_path", f"unsafe generated path: {relpath!r}")
    if any(part.lower() in ("old_migrations", "migrations_old", "archive", "archives") for part in parts):
        raise DocumentationError("invalid_generated_path", f"excluded directory in generated path: {relpath!r}")
    if not (text.endswith(".md") or text == MANIFEST_FILENAME):
        raise DocumentationError("invalid_generated_path", f"unexpected generated file suffix: {relpath!r}")
    return text


def _validate_existing_catalogue_ownership(catalogue_dir: Path) -> None:
    if not catalogue_dir.exists():
        return
    if catalogue_dir.is_symlink() or not catalogue_dir.is_dir():
        raise DocumentationError(
            "unowned_generated_file",
            f"catalogue path exists but is not a plain directory: {CATALOGUE_REL}",
            exit_code=EXIT_BLOCKED,
        )
    entries = sorted(catalogue_dir.rglob("*"), key=lambda p: p.as_posix())
    files = [p for p in entries if p.is_file() or p.is_symlink()]
    if not files:
        return
    manifest_path = catalogue_dir / MANIFEST_FILENAME
    if not manifest_path.is_file() or manifest_path.is_symlink():
        sample = files[0].relative_to(catalogue_dir).as_posix()
        raise DocumentationError(
            "unowned_generated_file",
            f"existing catalogue has files without an ownership manifest (e.g. {sample}); "
            "refusing to replace/delete unowned documentation",
            exit_code=EXIT_BLOCKED,
        )
    try:
        old = read_json(manifest_path)
    except (OSError, ValueError) as exc:
        raise DocumentationError(
            "unowned_generated_file",
            f"existing catalogue ownership manifest is unreadable: {exc}",
            exit_code=EXIT_BLOCKED,
        ) from exc
    old_files = old.get("files") if isinstance(old, dict) else None
    if not isinstance(old_files, dict):
        raise DocumentationError(
            "unowned_generated_file",
            "existing catalogue ownership manifest has no files map",
            exit_code=EXIT_BLOCKED,
        )
    owned = {str(k).replace("\\", "/") for k in old_files.keys()}
    for item in files:
        rel = item.relative_to(catalogue_dir).as_posix()
        if rel == MANIFEST_FILENAME:
            continue
        if item.is_symlink():
            raise DocumentationError(
                "unowned_generated_file",
                f"generated catalogue contains symlink: {rel}",
                exit_code=EXIT_BLOCKED,
            )
        if rel not in owned:
            raise DocumentationError(
                "unowned_generated_file",
                f"unowned file in generated catalogue: {rel}; move it outside {CATALOGUE_REL}",
                exit_code=EXIT_BLOCKED,
            )
    for rel in sorted(owned):
        if rel == MANIFEST_FILENAME:
            continue
        if not (catalogue_dir / rel).is_file():
            # Missing previously generated files are fine: regeneration may
            # repair a stale/partial tree if ownership is proven.
            continue


def _publish_catalogue(catalogue_dir: Path, staging_dir: Path) -> None:
    from . import storage  # local import: reuse tested Windows-safe swap

    storage._swap_generated_dir(catalogue_dir, staging_dir)


# ---------------------------------------------------------------------------
# Link helpers
# ---------------------------------------------------------------------------

def _cat_rel(from_rel: str, target_rel: str, anchor: str | None = None) -> str:
    base = posixpath.dirname(from_rel) or "."
    rel = posixpath.relpath(target_rel, base)
    return rel + (f"#{anchor}" if anchor else "")


def _repo_rel_link(
    cfg: Config,
    from_rel: str,
    repo_relpath: str,
    anchor: str | None = None,
    *,
    must_exist: bool = True,
) -> str | None:
    text = str(repo_relpath).replace("\\", "/").strip()
    if not text or text.startswith("/") or re.match(r"^[A-Za-z]:", text):
        return None
    parts = text.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return None
    if any(part.lower() in ("old_migrations", "migrations_old", "archive", "archives") for part in parts):
        return None
    target = (cfg.repo_root / text)
    try:
        target.resolve().relative_to(cfg.repo_root.resolve())
    except ValueError:
        return None
    if must_exist and not target.is_file():
        return None
    base_abs = cfg.repo_root / CATALOGUE_REL / (posixpath.dirname(from_rel) or ".")
    try:
        rel = os.path.relpath(str(target), str(base_abs)).replace("\\", "/")
    except ValueError:
        return None
    return rel + (f"#{anchor}" if anchor else "")


def _source_link(cfg: Config, from_rel: str, path: str, source: Any) -> str | None:
    try:
        relpath = validate_active_relpath(path, cfg.migrations_rel)
    except ScopeError:
        return None
    target = cfg.repo_root / relpath
    if not target.is_file():
        return None
    anchor = None
    if isinstance(source, Mapping):
        start = source.get("start_line")
        end = source.get("end_line")
        if isinstance(start, int) and not isinstance(start, bool) and start > 0:
            if isinstance(end, int) and not isinstance(end, bool) and end > start:
                anchor = f"L{start}-L{end}"
            else:
                anchor = f"L{start}"
    rel = _repo_rel_link(cfg, from_rel, relpath, anchor)
    if rel is None:
        return None
    label = _md_code(relpath)
    if isinstance(source, Mapping) and source.get("start_line") is not None:
        start_line = source.get("start_line")
        end_line = source.get("end_line")
        if end_line not in (None, start_line):
            label += f" lines {start_line}-{end_line}"
        else:
            label += f" line {start_line}"
    return f"[{label}]({rel})"


# ---------------------------------------------------------------------------
# Inputs loaded from canonical artifacts and ledger
# ---------------------------------------------------------------------------

def _compact_finding(row: Mapping[str, Any]) -> dict[str, Any]:
    meta = row.get("metadata") if isinstance(row.get("metadata"), Mapping) else {}
    keep_meta = {
        "key_columns": meta.get("key_columns"),
        "key_values": meta.get("key_values"),
        "key_signature": meta.get("key_signature"),
        "proof_status": meta.get("proof_status"),
        "scope": meta.get("scope"),
    }
    return {
        "id": row.get("id"),
        "category": row.get("category"),
        "severity": row.get("severity"),
        "confidence": row.get("confidence"),
        "database": row.get("database"),
        "table": row.get("table"),
        "columns": list(row.get("columns") or []),
        "title": row.get("title"),
        "explanation": row.get("explanation"),
        "suggested_review": row.get("suggested_review"),
        "involved_migrations": list(row.get("involved_migrations") or []),
        "involved_operations": list(row.get("involved_operations") or []),
        "source_locations": row.get("source_locations") or [],
        "suppressed": bool(row.get("suppressed")),
        "suppression": row.get("suppression"),
        "metadata": keep_meta,
    }


def _compact_override(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "id": row.get("id"),
        "kind": row.get("kind") or row.get("type"),
        "type": row.get("type"),
        "proven": bool(row.get("proven")),
        "scope": row.get("scope"),
        "database": row.get("database"),
        "table": row.get("table"),
        "column": row.get("column"),
        "key_columns": row.get("key_columns"),
        "key_values": row.get("key_values"),
        "key_signature": row.get("key_signature"),
        "earlier_action": row.get("earlier_action"),
        "earlier_entry_id": row.get("earlier_entry_id"),
        "earlier_migration_id": row.get("earlier_migration_id"),
        "earlier_operation_id": row.get("earlier_operation_id"),
        "earlier_scope": row.get("earlier_scope"),
        "earlier_sequence": row.get("earlier_sequence"),
        "earlier_value": row.get("earlier_value"),
        "later_action": row.get("later_action"),
        "later_entry_id": row.get("later_entry_id"),
        "later_migration_id": row.get("later_migration_id"),
        "later_operation_id": row.get("later_operation_id"),
        "later_scope": row.get("later_scope"),
        "later_sequence": row.get("later_sequence"),
        "later_value": row.get("later_value"),
        "intervening_read": bool(row.get("intervening_read")),
        "intervening_read_ops": list(row.get("intervening_read_ops") or []),
        "reason": row.get("reason"),
        "values_evidence": row.get("values_evidence"),
    }


def _path_text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, Mapping):
        for key in ("path", "file", "relpath"):
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
    return ""


def _compact_candidate(row: Mapping[str, Any], path_to_mid: Mapping[str, str]) -> dict[str, Any]:
    files: list[str] = []
    for item in row.get("files") or []:
        path_text = _path_text(item)
        if path_text:
            files.append(path_text)
    elig = row.get("eligibility") if isinstance(row.get("eligibility"), Mapping) else {}
    elig_summary: dict[str, Any] = {}
    for path, item in sorted(elig.items(), key=lambda kv: str(kv[0])):
        if isinstance(item, Mapping):
            elig_summary[str(path)] = {
                "eligible": bool(item.get("eligible")),
                "status": item.get("status"),
                "reasons": list(item.get("reasons") or []),
            }
    proposed = row.get("proposed_edit") if isinstance(row.get("proposed_edit"), Mapping) else {}
    migration_ids: set[str] = set()
    for file_path in files:
        found = path_to_mid.get(normalize_relpath(file_path))
        if isinstance(found, Mapping) and found.get("id") is not None:
            migration_ids.add(str(found["id"]))
        elif isinstance(found, str):
            migration_ids.add(found)
    spans = []
    for span in row.get("source_spans") or []:
        if isinstance(span, Mapping):
            spans.append(
                {
                    "operation_id": span.get("operation_id"),
                    "path": _path_text(span.get("path")) or span.get("path"),
                    "source": span.get("source"),
                    "operation_ordinal": span.get("operation_ordinal"),
                }
            )
    return {
        "id": row.get("id"),
        "type": row.get("type"),
        "classification": row.get("classification"),
        "status": row.get("status"),
        "proof_status": row.get("proof_status"),
        "confidence": row.get("confidence"),
        "database": row.get("database"),
        "table": row.get("table"),
        "columns": list(row.get("columns") or []),
        "key_columns": row.get("key_columns"),
        "key_values": row.get("key_values"),
        "files": files,
        "migration_ids": sorted(migration_ids),
        "involved_operations": list(row.get("involved_operations") or []),
        "proposed_edit": {
            "strategy": proposed.get("strategy"),
            "edit_count": len(proposed.get("edits") or []) if isinstance(proposed.get("edits"), list) else 0,
        },
        "recommendation": row.get("recommendation"),
        "reason": row.get("reason"),
        "estimated_reduction": row.get("estimated_reduction") or {},
        "risks": list(row.get("risks") or []),
        "required_verification": list(row.get("required_verification") or []),
        "blockers": list(row.get("blockers") or []),
        "eligibility": elig_summary,
        "source_spans": spans,
    }


def _compact_final(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "action": row.get("action"),
        "row_deleted": bool(row.get("row_deleted")),
        "effective_value": row.get("effective_value"),
        "effective_value_known": bool(row.get("effective_value_known")),
        "effective_value_kind": row.get("effective_value_kind"),
        "effective_value_type": row.get("effective_value_type"),
        "initial_state": row.get("initial_state"),
        "initial_value": row.get("initial_value"),
        "initial_value_known": bool(row.get("initial_value_known")),
        "evidence": row.get("evidence"),
        "status": row.get("status"),
        "baseline_rows_indexed": bool(row.get("baseline_rows_indexed")),
        "write_count": row.get("write_count"),
        "prior_write_count": row.get("prior_write_count"),
        "latest_entry_id": row.get("latest_entry_id"),
        "latest_migration_id": row.get("latest_migration_id"),
        "latest_operation_id": row.get("latest_operation_id"),
        "latest_sequence": row.get("latest_sequence"),
        "reason": row.get("reason"),
    }


def _final_key(database: Any, table: Any, signature: Any, column: Any) -> tuple[str, str, str, str]:
    return (
        str(database or "").lower(),
        str(table or "").lower(),
        "" if signature is None else str(signature),
        str(column or "").lower(),
    )


def _scan_state(cfg: Config) -> tuple[dict[str, Any], str]:
    plans: dict[str, dict[str, Any]] = {}
    verified_digests: dict[str, str] = {}
    plan_files: list[dict[str, Any]] = []
    verification_files: list[dict[str, Any]] = []
    plans_dir = cfg.state_dir / "plans"
    ver_dir = cfg.state_dir / "verifications"
    for path in sorted(plans_dir.glob("*.json")) if plans_dir.is_dir() else []:
        if not path.is_file() or path.is_symlink():
            continue
        try:
            obj = read_json(path)
        except (OSError, ValueError):
            obj = None
        entry: dict[str, Any] = {"path": path.name, "sha256": sha256_file(path)}
        if isinstance(obj, dict):
            plan_id = str(obj.get("plan_id") or path.stem)
            digest = obj.get("plan_digest")
            candidates = [str(c) for c in (obj.get("candidate_ids") or []) if isinstance(c, str)]
            plans[plan_id] = {
                "plan_id": plan_id,
                "plan_kind": obj.get("plan_kind"),
                "strategy": obj.get("strategy"),
                "plan_digest": digest if isinstance(digest, str) else None,
                "candidate_ids": candidates,
                "affected_paths": list(obj.get("affected_paths") or []),
                "owner_reason": obj.get("owner_reason") or obj.get("reason"),
                "file_sha256": entry["sha256"],
            }
            entry.update({"plan_id": plan_id, "candidate_ids": candidates, "plan_digest": plans[plan_id]["plan_digest"]})
        plan_files.append(entry)
    for path in sorted(ver_dir.glob("*.json")) if ver_dir.is_dir() else []:
        if not path.is_file() or path.is_symlink():
            continue
        try:
            obj = read_json(path)
        except (OSError, ValueError):
            obj = None
        sha = sha256_file(path)
        entry = {"path": path.name, "sha256": sha}
        if isinstance(obj, dict):
            pdig = obj.get("plan_digest")
            if isinstance(pdig, str) and pdig and obj.get("verified") is not False:
                verified_digests[pdig] = path.name
            entry.update({"plan_digest": pdig if isinstance(pdig, str) else None, "verified": obj.get("verified")})
        verification_files.append(entry)
    for plan in plans.values():
        if plan.get("plan_digest") and plan["plan_digest"] in verified_digests:
            plan["verified"] = True
            plan["verification_file"] = verified_digests[plan["plan_digest"]]
        else:
            plan["verified"] = False
            plan["verification_file"] = None
    digest_payload = {"plans": plan_files, "verifications": verification_files}
    digest = sha256_text(canonical_json(digest_payload))
    info = {
        "sha256": digest,
        "plans": plans,
        "plan_files": plan_files,
        "verification_files": verification_files,
        "verified_digests": verified_digests,
    }
    return info, digest


class _DocInputs:
    def __init__(
        self,
        cfg: Config,
        manifest: Mapping[str, Any],
        cmap: Mapping[str, Any],
        *,
        lightweight: bool = False,
    ) -> None:
        self.cfg = cfg
        self.manifest = manifest
        self.cmap = cmap
        self.generated_dir = cfg.generated_dir
        self._sqlite = None
        if not lightweight:
            try:
                from . import storage

                self._sqlite = storage._open_sqlite(cfg, manifest)
            except Exception:
                self._sqlite = None
        try:
            self.migrations = self._load_migrations()
            self.migrations.sort(
                key=lambda m: (
                    STREAM_ORDER.get(str(m.get("stream") or m.get("database") or "world"), 99),
                    int(m.get("runner_order") or 0),
                    str(m.get("native_id") or ""),
                    str(m.get("path") or ""),
                )
            )
            self.by_id = {str(m["id"]): m for m in self.migrations if m.get("id") is not None}
            self.by_path = {normalize_relpath(str(m.get("path") or "")): m for m in self.migrations}
            self.by_native: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for m in self.migrations:
                if m.get("native_id") is not None:
                    self.by_native[str(m["native_id"])].append(m)
            self.coverage = self._load_json_artifact("coverage.json", {})
            self.schema_catalog = self._load_json_artifact("schema_catalog.json", {})
            self.history_obj = History(cfg)
            self.history_journal_exists = self.history_obj.journal_path.is_file()
            self.history_verify: dict[str, Any] = {}
            self.history_events: list[dict[str, Any]] = []
            self.history_transactions: dict[str, dict[str, Any]] = {}
            if self.history_journal_exists:
                self.history_verify = self.history_obj.verify()
                if not self.history_verify.get("ok"):
                    raise DocumentationError(
                        "invalid_ledger",
                        "maintenance history journal failed verification; refusing to generate documentation from a corrupt ledger",
                        exit_code=EXIT_STALE,
                        details={"errors": self.history_verify.get("errors") or []},
                    )
                self.history_events = list(self.history_obj.events())
                self.history_transactions = self.history_obj.transactions()
            self.history_sha256 = sha256_file(self.history_obj.journal_path) if self.history_journal_exists else None
            self.state_info, self.state_digest = _scan_state(cfg)
            if lightweight:
                # Verification needs only index/ledger/state inputs and the
                # migration list for reconciliation; skip loading large
                # findings/overrides/candidates/final-assignment maps.
                self.final_map = {}
                self.findings = []
                self.findings_by_mig = defaultdict(list)
                self.overrides = []
                self.overrides_by_mig = defaultdict(list)
                self.override_by_later_entry = defaultdict(list)
                self.override_by_earlier_entry = defaultdict(list)
                self.superseded_entry_ids_by_mig = defaultdict(set)
                self.candidates = []
                self.candidates_by_id = {}
                self.candidates_by_mig = defaultdict(list)
                self.lineage_count_by_mid = {}
                self.ops_cache = {}
                self.lineage_cache = {}
                self.deps_cache = {}
                self.history_by_path = defaultdict(set)
                self.history_by_mid = defaultdict(set)
                self.plan_by_candidate = defaultdict(list)
                self.applied_tx_by_candidate = defaultdict(list)
                self.tx_by_plan_digest = defaultdict(list)
                self.candidate_pages = {}
                return
            self.final_map = self._load_final_map()
            self.findings: list[dict[str, Any]] = []
            self.findings_by_mig: dict[str, list[dict[str, Any]]] = defaultdict(list)
            self._load_findings()
            self.overrides: list[dict[str, Any]] = []
            self.overrides_by_mig: dict[str, list[dict[str, Any]]] = defaultdict(list)
            self.override_by_later_entry: dict[str, list[dict[str, Any]]] = defaultdict(list)
            self.override_by_earlier_entry: dict[str, list[dict[str, Any]]] = defaultdict(list)
            self.superseded_entry_ids_by_mig: dict[str, set[str]] = defaultdict(set)
            self._load_overrides()
            self.candidates: list[dict[str, Any]] = []
            self.candidates_by_id: dict[str, dict[str, Any]] = {}
            self.candidates_by_mig: dict[str, list[dict[str, Any]]] = defaultdict(list)
            self._load_candidates()
            self.lineage_count_by_mid = self._load_lineage_counts()
            self.ops_cache: dict[str, list[dict[str, Any]]] | None = None
            self.lineage_cache: dict[str, list[dict[str, Any]]] | None = None
            self.deps_cache: dict[str, list[dict[str, Any]]] | None = None
            self.history_by_path: dict[str, set[str]] = defaultdict(set)
            self.history_by_mid: dict[str, set[str]] = defaultdict(set)
            self._load_history_indexes()
            self.plan_by_candidate: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for plan in self.state_info["plans"].values():
                for cid in plan.get("candidate_ids") or []:
                    self.plan_by_candidate[cid].append(plan)
            self.applied_tx_by_candidate: dict[str, list[str]] = defaultdict(list)
            self.tx_by_plan_digest: dict[str, list[str]] = defaultdict(list)
            for tx_id, tx in self.history_transactions.items():
                plan_digest = tx.get("plan_digest")
                if isinstance(plan_digest, str):
                    self.tx_by_plan_digest[plan_digest].append(tx_id)
                for cid in tx.get("candidate_ids") or []:
                    self.applied_tx_by_candidate[str(cid)].append(tx_id)
            self.candidate_pages: dict[str, tuple[str, str]] = {}
            self._assign_candidate_pages()

        except BaseException:
            self.close()
            raise
    # -- generic artifact access ------------------------------------------
    def _read_jsonl_artifact(self, name: str) -> Iterator[Any]:
        path = self.generated_dir / name
        if not path.is_file():
            return iter(())
        try:
            return iter_jsonl(path)
        except OSError as exc:
            raise DocumentationError("missing_artifact", f"cannot read {name}: {exc}", exit_code=EXIT_STALE) from exc

    def _load_json_artifact(self, name: str, default: Any) -> Any:
        path = self.generated_dir / name
        if not path.is_file():
            return default
        try:
            return read_json(path)
        except (OSError, ValueError) as exc:
            raise DocumentationError("invalid_artifact", f"cannot parse {name}: {exc}", exit_code=EXIT_STALE) from exc

    def _artifact_rows(self, table: str, artifact: str) -> Iterator[Mapping[str, Any]]:
        if self._sqlite is not None:
            try:
                cursor = self._sqlite.execute(f"SELECT payload FROM {table} ORDER BY ordinal")
                for (payload,) in cursor:
                    value = json.loads(payload)
                    if isinstance(value, Mapping):
                        yield value
                return
            except (sqlite3.Error, ValueError):
                # Fall through to canonical JSONL if the derived cache failed.
                pass
        path = self.generated_dir / artifact
        if not path.is_file():
            return
        for value in iter_jsonl(path):
            if isinstance(value, Mapping):
                yield value

    def _load_migrations(self) -> list[dict[str, Any]]:
        path = self.generated_dir / "migrations.jsonl"
        if not path.is_file():
            raise DocumentationError(
                "stale_index",
                "migrations.jsonl is missing; run `mi.py build` before `docs generate`",
                exit_code=EXIT_STALE,
            )
        rows: list[dict[str, Any]] = []
        for value in iter_jsonl(path):
            if isinstance(value, Mapping):
                rows.append(dict(value))
        return rows

    def _load_final_map(self) -> dict[tuple[str, str, str, str], dict[str, Any]]:
        result: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        for row in self._artifact_rows("final_assignments", "final_assignments.jsonl"):
            key = _final_key(row.get("database"), row.get("table"), row.get("key_signature"), row.get("column"))
            result[key] = _compact_final(row)
        return result

    def _load_findings(self) -> None:
        for row in self._artifact_rows("findings", "findings.jsonl"):
            item = _compact_finding(row)
            self.findings.append(item)
            migs = item.get("involved_migrations") or []
            if not migs:
                mid = row.get("migration_id")
                if isinstance(mid, str):
                    migs = [mid]
            for mid in migs:
                if isinstance(mid, str):
                    self.findings_by_mig[mid].append(item)
        self.findings.sort(key=lambda f: (SEVERITY_ORDER.get(str(f.get("severity")), 9), str(f.get("category") or ""), str(f.get("id") or "")))

    def _load_overrides(self) -> None:
        for row in self._artifact_rows("overrides", "overrides.jsonl"):
            item = _compact_override(row)
            self.overrides.append(item)
            if item.get("later_entry_id"):
                self.override_by_later_entry[str(item["later_entry_id"])].append(item)
            if item.get("earlier_entry_id"):
                self.override_by_earlier_entry[str(item["earlier_entry_id"])].append(item)
            for key in ("earlier_migration_id", "later_migration_id"):
                mid = item.get(key)
                if isinstance(mid, str):
                    self.overrides_by_mig[mid].append(item)
            em = item.get("earlier_migration_id")
            eid = item.get("earlier_entry_id")
            if isinstance(em, str) and isinstance(eid, str):
                self.superseded_entry_ids_by_mig[em].add(eid)
        self.overrides.sort(key=lambda o: (str(o.get("table") or ""), str(o.get("column") or ""), str(o.get("kind") or ""), str(o.get("id") or "")))

    def _load_candidates(self) -> None:
        row_index = 0
        for row in self._artifact_rows("candidates", "consolidation_candidates.jsonl"):
            item = _compact_candidate(row, self.by_path)
            cid = str(item.get("id") or "")
            if not cid:
                continue
            item["_row_index"] = row_index
            row_index += 1
            self.candidates.append(item)
            self.candidates_by_id.setdefault(cid, item)
            for mid in item.get("migration_ids") or []:
                self.candidates_by_mig[str(mid)].append(item)
        self.candidates = self.sorted_candidates()

    def sorted_candidates(self) -> list[dict[str, Any]]:
        """Deterministic row order preserving every duplicate candidate ID."""
        return sorted(
            self.candidates,
            key=lambda c: (str(c.get("id") or ""), int(c.get("_row_index", 0))),
        )

    def _assign_candidate_pages(self) -> None:
        ordered = self.sorted_candidates()
        page_size = PAGE_LIMITS["candidates_report"]
        self.candidate_pages = {}
        for idx, cand in enumerate(ordered):
            cid = str(cand.get("id") or "")
            row_index = int(cand.get("_row_index", idx))
            page_num = idx // page_size + 1
            page_rel = f"consolidation/candidates-{page_num:03d}.md"
            anchor = f"cand-{cid}-r{row_index}"
            cand["_page_rel"] = page_rel
            cand["_page_anchor"] = anchor
            cand["_page_num"] = page_num
            # Backward-compatible id lookup points to the first row; row-level
            # links must use each candidate object's assigned page/anchor.
            self.candidate_pages.setdefault(cid, (page_rel, anchor))

    def candidate_location(self, cand: Mapping[str, Any]) -> tuple[str, str]:
        cid = str(cand.get("id") or "")
        page_rel = cand.get("_page_rel")
        anchor = cand.get("_page_anchor")
        if isinstance(page_rel, str) and isinstance(anchor, str):
            return page_rel, anchor
        fallback = self.candidate_pages.get(cid)
        if fallback is not None:
            return fallback
        return "CONSOLIDATION_CANDIDATES.md", f"cand-{cid}"

    def _load_lineage_counts(self) -> dict[str, int]:
        counts: dict[str, int] = Counter()
        if self._sqlite is not None:
            try:
                for mid, count in self._sqlite.execute("SELECT migration_id, COUNT(*) FROM lineage GROUP BY migration_id"):
                    if isinstance(mid, str):
                        counts[mid] = int(count)
                return counts
            except sqlite3.Error:
                pass
        for row in self._read_jsonl_artifact("lineage.jsonl"):
            if isinstance(row, Mapping) and isinstance(row.get("migration_id"), str):
                counts[str(row["migration_id"])] += 1
        return counts

    def _load_history_indexes(self) -> None:
        for tx_id, tx in self.history_transactions.items():
            for event in tx.get("events") or []:
                if not isinstance(event, Mapping):
                    continue
                for path in event.get("affected_paths") or []:
                    if isinstance(path, str):
                        self.history_by_path[normalize_relpath(path)].add(str(tx_id))
                for key in ("original_migration_ids", "new_migration_ids"):
                    for mid in event.get(key) or []:
                        if isinstance(mid, str):
                            self.history_by_mid[mid].add(str(tx_id))

    # -- per-migration queries --------------------------------------------
    def ops_for_migration(self, mid: str) -> list[dict[str, Any]]:
        if self._sqlite is not None:
            try:
                rows = self._sqlite.execute(
                    "SELECT payload FROM operations WHERE migration_id = ? ORDER BY ordinal", (mid,)
                ).fetchall()
                return [json.loads(row[0]) for row in rows if isinstance(json.loads(row[0]), Mapping)]
            except sqlite3.Error:
                pass
        if self.ops_cache is None:
            self.ops_cache = defaultdict(list)
            for row in self._read_jsonl_artifact("operations.jsonl"):
                if isinstance(row, Mapping) and isinstance(row.get("migration_id"), str):
                    self.ops_cache[str(row["migration_id"])].append(dict(row))
        return list(self.ops_cache.get(mid, []))

    def lineage_for_migration(self, mid: str) -> list[dict[str, Any]]:
        if self._sqlite is not None:
            try:
                rows = self._sqlite.execute(
                    "SELECT payload FROM lineage WHERE migration_id = ? ORDER BY ordinal", (mid,)
                ).fetchall()
                return [json.loads(row[0]) for row in rows if isinstance(json.loads(row[0]), Mapping)]
            except sqlite3.Error:
                pass
        if self.lineage_cache is None:
            self.lineage_cache = defaultdict(list)
            for row in self._read_jsonl_artifact("lineage.jsonl"):
                if isinstance(row, Mapping) and isinstance(row.get("migration_id"), str):
                    self.lineage_cache[str(row["migration_id"])].append(dict(row))
        return list(self.lineage_cache.get(mid, []))

    def deps_for_migration(self, mid: str) -> list[dict[str, Any]]:
        if self._sqlite is not None:
            try:
                rows = self._sqlite.execute(
                    "SELECT payload FROM dependencies WHERE from_migration = ? OR to_migration = ? ORDER BY ordinal",
                    (mid, mid),
                ).fetchall()
                return [json.loads(row[0]) for row in rows if isinstance(json.loads(row[0]), Mapping)]
            except sqlite3.Error:
                pass
        if self.deps_cache is None:
            self.deps_cache = defaultdict(list)
            for row in self._read_jsonl_artifact("dependencies.jsonl"):
                if not isinstance(row, Mapping):
                    continue
                for key in ("from_migration", "to_migration"):
                    mid_val = row.get(key)
                    if isinstance(mid_val, str):
                        self.deps_cache[mid_val].append(dict(row))
        return list(self.deps_cache.get(mid, []))

    # -- plan / verification status --------------------------------------
    def candidate_state_label(self, candidate: Mapping[str, Any]) -> str:
        status = str(candidate.get("status") or "")
        proof = str(candidate.get("proof_status") or "")
        if status == "blocked":
            return "blocked"
        if status in ("candidate", "eligible", "proven", "detected") or proof == "proven":
            return "candidate"
        if status == "unresolved" or proof == "unresolved":
            return "unverified"
        return status or "unverified"

    def plan_status_for_candidate(self, cid: str) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        applied = sorted(set(self.applied_tx_by_candidate.get(cid, [])))
        for plan in sorted(self.plan_by_candidate.get(cid, []), key=lambda p: str(p.get("plan_id"))):
            plan_id = str(plan.get("plan_id"))
            digest = plan.get("plan_digest")
            tx_ids = sorted(set(self.tx_by_plan_digest.get(str(digest), []))) if digest else []
            applied_txs = sorted(set(applied) | set(tx_ids))
            if applied_txs:
                label = "applied"
            elif plan.get("verified"):
                label = "verified"
            else:
                label = "draft"
            entries.append(
                {
                    "plan_id": plan_id,
                    "plan_kind": plan.get("plan_kind"),
                    "plan_digest": digest,
                    "verified": bool(plan.get("verified")),
                    "verification_file": plan.get("verification_file"),
                    "applied_transactions": applied_txs,
                    "label": label,
                }
            )
        return entries

    def plan_summary_for_candidate(self, cid: str) -> str:
        plans = self.plan_status_for_candidate(cid)
        if not plans:
            return "no plan"
        labels: list[str] = []
        for plan in plans:
            pid = plan["plan_id"]
            if plan["label"] == "applied":
                txs = ", ".join(plan["applied_transactions"][:3])
                labels.append(f"applied plan `{pid}` (tx {txs})")
            elif plan["label"] == "verified":
                labels.append(f"verified plan `{pid}` (not applied)")
            else:
                labels.append(f"draft plan `{pid}` (unverified)")
        return "; ".join(labels)

    def history_for_migration(self, mid: str, path: str) -> list[str]:
        tx_ids = set(self.history_by_mid.get(mid, set()))
        tx_ids.update(self.history_by_path.get(normalize_relpath(path), set()))
        return sorted(tx_ids, key=lambda t: (self._tx_first_seq(t), t))

    def _tx_first_seq(self, tx_id: str) -> int:
        tx = self.history_transactions.get(tx_id) or {}
        value = tx.get("first_seq")
        return int(value) if isinstance(value, int) and not isinstance(value, bool) else 0

    def close(self) -> None:
        if self._sqlite is not None:
            try:
                self._sqlite.close()
            except sqlite3.Error:
                pass
            self._sqlite = None


# ---------------------------------------------------------------------------
# Validation and manifest inputs
# ---------------------------------------------------------------------------

def _index_info(manifest: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "corpus_digest": str(manifest.get("corpus_digest") or ""),
        "config_fingerprint": str(manifest.get("config_fingerprint") or ""),
        "input_fingerprint": str(manifest.get("input_fingerprint") or ""),
        "parser_version": str(manifest.get("parser_version") or ""),
        "tool_version": str(manifest.get("tool_version") or ""),
        "schema_version": manifest.get("schema_version"),
        "ordering_policy": str(manifest.get("ordering_policy") or ""),
    }


def _history_info(inputs: _DocInputs) -> dict[str, Any]:
    return {
        "present": bool(inputs.history_journal_exists),
        "sha256": inputs.history_sha256,
        "event_count": len(inputs.history_events),
        "transaction_count": len(inputs.history_transactions),
    }


def _docs_inputs_payload(inputs: _DocInputs, cmap: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "generator": GENERATOR_NAME,
        "generator_version": GENERATOR_VERSION,
        "category_map_version": cmap.get("version"),
        "category_map_sha256": category_map_sha256(),
        "index": _index_info(inputs.manifest),
        "history": _history_info(inputs),
        "state": {
            "sha256": inputs.state_digest,
            "plan_count": len(inputs.state_info.get("plans") or {}),
            "verification_count": len(inputs.state_info.get("verification_files") or []),
        },
    }


def _docs_input_fingerprint(inputs: _DocInputs, cmap: Mapping[str, Any]) -> str:
    return sha256_text(canonical_json(_docs_inputs_payload(inputs, cmap)))


def _validate_index(cfg: Config, *, verify_index: bool) -> dict[str, Any]:
    if verify_index:
        from . import storage

        result = storage.check_index(cfg)
        if not isinstance(result, Mapping):
            result = {"ok": bool(result), "errors": []}
        if not result.get("ok"):
            raise DocumentationError(
                "stale_index",
                "canonical index is missing or stale; run `mi.py build` (or review the check errors) before generating documentation",
                exit_code=EXIT_STALE,
                details={"errors": (result.get("errors") or [])[:20], "warnings": (result.get("warnings") or [])[:20]},
            )
    manifest_path = cfg.generated_dir / "manifest.json"
    if not manifest_path.is_file():
        raise DocumentationError(
            "stale_index",
            "generated index manifest is missing; run `mi.py build` first",
            exit_code=EXIT_STALE,
        )
    try:
        manifest = read_json(manifest_path)
    except (OSError, ValueError) as exc:
        raise DocumentationError("invalid_index", f"cannot read index manifest: {exc}", exit_code=EXIT_STALE) from exc
    if not isinstance(manifest, dict) or manifest.get("schema_version") != SCHEMA_VERSION:
        raise DocumentationError("invalid_index", "index manifest has an unexpected schema", exit_code=EXIT_STALE)
    if not (cfg.generated_dir / "migrations.jsonl").is_file():
        raise DocumentationError("stale_index", "migrations.jsonl is missing", exit_code=EXIT_STALE)
    return manifest


def _history_digest_now(cfg: Config) -> tuple[bool, str | None, int]:
    journal = cfg.history_dir / "history.jsonl"
    if not journal.is_file():
        return False, None, 0
    events = 0
    try:
        with journal.open("r", encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    events += 1
    except OSError as exc:
        raise DocumentationError("invalid_ledger", f"cannot read history journal: {exc}", exit_code=EXIT_STALE) from exc
    return True, sha256_file(journal), events


def _index_manifest_digest(cfg: Config) -> str | None:
    path = cfg.generated_dir / "manifest.json"
    if not path.is_file():
        return None
    return sha256_file(path)


# ---------------------------------------------------------------------------
# Reporting renderer
# ---------------------------------------------------------------------------

class _ReportRenderer:
    def __init__(
        self,
        cfg: Config,
        inputs: _DocInputs,
        writer: _Writer,
        cmap: Mapping[str, Any],
    ) -> None:
        self.cfg = cfg
        self.inputs = inputs
        self.writer = writer
        self.cmap = cmap
        self.cat_order = category_ids(cmap)
        self.cat_titles = category_titles(cmap)
        self.metas: list[dict[str, Any]] = []
        self.meta_by_id: dict[str, dict[str, Any]] = {}
        self.uncategorized_tables: set[str] = set()
        self.category_migration_rows: dict[str, list[str]] = defaultdict(list)
        self.category_table_sets: dict[str, set[str]] = defaultdict(set)
        self.category_op_counts: Counter[str] = Counter()
        self.category_ops: dict[str, list[list[str]]] = defaultdict(list)
        self.category_pages: dict[str, list[str]] = defaultdict(list)
        self.category_sinks: dict[str, _CategoryOpSink] = {}
        self.tx_pages: dict[str, str] = {
            str(tx_id): f"by-transaction/{_safe_tx_slug(str(tx_id))}.md"
            for tx_id in inputs.history_transactions
        }
        self._plan_tx_by_candidate = inputs.applied_tx_by_candidate
        headers = [
            "Execution order",
            "Migration",
            "Operation",
            "Source",
            "Kind / role",
            "Tables",
            "Key / predicate",
            "Affected columns",
            "Value lineage (assigned -> final)",
            "Supersession / findings",
            "Dependencies",
        ]
        for cat in self.cat_order:
            self.category_sinks[cat] = _CategoryOpSink(self, cat, headers)

    # -- small helpers ----------------------------------------------------
    def cat_link(self, from_rel: str, cat: str) -> str:
        return f"[{self.cat_titles.get(cat, cat)}]({_cat_rel(from_rel, f'by-category/{cat.upper()}.md')})"

    def migration_link(self, from_rel: str, mid: str, text: str | None = None) -> str:
        meta = self.meta_by_id.get(mid)
        if meta:
            label = text or mid
            return f"[{_md_text(label)}]({_cat_rel(from_rel, meta['report_rel'])})"
        return _md_code(mid)

    def report_link(self, from_rel: str, target_rel: str, anchor: str | None = None, label: str | None = None) -> str:
        return f"[{_md_text(label or target_rel)}]({_cat_rel(from_rel, target_rel, anchor)})"

    def source_link(self, from_rel: str, path: str, source: Any) -> str:
        link = _source_link(self.cfg, from_rel, path, source)
        return link if link else _md_text(path)

    def manual_doc_link(self, from_rel: str, filename: str, label: str | None = None) -> str:
        repo_rel = f"docs/database/migration-index/{filename}"
        link = _repo_rel_link(self.cfg, from_rel, repo_rel)
        text = _md_text(label or filename)
        if link:
            return f"[{text}]({link})"
        return _md_code(repo_rel)

    def _write(self, rel: str, lines: list[str], kind: str) -> None:
        text = "\n".join(lines).rstrip() + "\n"
        self.writer.write_text(rel, text, kind=kind)

    def _table(self, headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> list[str]:
        out = ["| " + " | ".join(str(h) for h in headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
        for row in rows:
            out.append("| " + " | ".join("" if c is None else str(c) for c in row) + " |")
        return out

    def _write_paginated_rows(
        self,
        main_rel: str,
        page_dir: str,
        prefix: str,
        section_title: str,
        headers: Sequence[str],
        rows: list[list[str]],
        *,
        page_size: int,
        kind: str,
        page_kind: str,
    ) -> list[str]:
        if not rows:
            return ["No records.", ""]
        if len(rows) <= page_size:
            return [f"Showing all {len(rows)} record(s).", ""] + self._table(headers, rows) + [""]
        pages = math.ceil(len(rows) / page_size)
        links: list[str] = []
        for idx in range(pages):
            chunk = rows[idx * page_size : (idx + 1) * page_size]
            page_rel = f"{page_dir}/{prefix}-{idx + 1:02d}.md"
            page_lines = [
                f"# {section_title} — page {idx + 1} of {pages}",
                "",
                "> **Generated document.** Do not edit by hand; regenerate with `mi.py docs generate`.",
                "",
                f"[Back to report]({_cat_rel(page_rel, main_rel)})",
                "",
                f"Showing rows {idx * page_size + 1}–{idx * page_size + len(chunk)} of {len(rows)} (complete; no rows omitted).",
                "",
            ]
            page_lines.extend(self._table(headers, chunk))
            self._write(page_rel, page_lines, page_kind)
            links.append(f"- [{_md_text(section_title)} page {idx + 1}]({_cat_rel(main_rel, page_rel)})")
        return [
            f"All {len(rows)} record(s) are listed across {pages} linked page(s) (nothing omitted):",
            "",
            *links,
            "",
        ]

    # -- metadata computation --------------------------------------------
    def _migration_meta(self, rec: Mapping[str, Any], ops: list[dict[str, Any]], lineage: list[dict[str, Any]], deps: list[dict[str, Any]]) -> dict[str, Any]:
        mid = str(rec.get("id"))
        tables: set[str] = set()
        cats: list[str] = []
        unc_tables: set[str] = set()
        effective_kinds: Counter[str] = Counter()
        all_kinds: Counter[str] = Counter()
        dynamic_sql = False
        bad_parse = False
        effective_ops = []
        for op in ops:
            all_kinds[str(op.get("kind") or "unknown")] += 1
            op_cats, op_tables, op_unc = operation_categories(op, self.cmap)
            tables.update(op_tables)
            unc_tables.update(op_unc)
            cats.extend(op_cats)
            if op.get("effective"):
                effective_ops.append(op)
                effective_kinds[str(op.get("kind") or "unknown")] += 1
                flags = op.get("flags")
                if isinstance(flags, list) and any(str(f).lower() == "dynamic_sql" for f in flags):
                    dynamic_sql = True
                elif isinstance(flags, Mapping) and any(str(k).lower() == "dynamic_sql" and v for k, v in flags.items()):
                    dynamic_sql = True
            if op.get("parse_status") not in (None, "parsed"):
                bad_parse = True
            if op.get("confidence") == "unresolved":
                bad_parse = True
        if not cats:
            cats = [str(self.cmap.get("uncategorized_fallback") or "other")]
        ordered_cats = _ordered_categories(cats, self.cmap)
        if not ordered_cats:
            ordered_cats = [str(self.cmap.get("uncategorized_fallback") or "other")]
            unc_tables.update(f for f in tables if f)
        self.uncategorized_tables.update(unc_tables)
        proven_keys: set[tuple[str, str, str]] = set()
        broad_entries = 0
        for entry in lineage:
            if entry.get("scope") == "proven_record" and entry.get("key_signature") is not None:
                proven_keys.add(
                    (
                        str(entry.get("database") or "").lower(),
                        str(entry.get("table") or "").lower(),
                        str(entry.get("key_signature")),
                    )
                )
            else:
                broad_entries += 1
        findings = self.inputs.findings_by_mig.get(mid, [])
        overrides = self.inputs.overrides_by_mig.get(mid, [])
        candidates = self.inputs.candidates_by_mig.get(mid, [])
        total_lineage = int(self.inputs.lineage_count_by_mid.get(mid, len(lineage)))
        superseded_ids = self.inputs.superseded_entry_ids_by_mig.get(mid, set())
        superseded_count = len(superseded_ids)
        fully_superseded = total_lineage > 0 and superseded_count >= total_lineage
        partially_superseded = superseded_count > 0 and not fully_superseded
        finding_categories = Counter(str(f.get("category") or "unknown") for f in findings)
        severity_counts = Counter(str(f.get("severity") or "unknown") for f in findings)
        conflicting = bool(finding_categories.get("delete_update_conflict") or finding_categories.get("duplicate_insert"))
        duplicate_candidate = any(str(c.get("type") or "") == "exact_duplicate" for c in candidates)
        dep_other = any(
            (
                str(d.get("from_migration") or "") == mid
                and str(d.get("to_migration") or "") not in ("", mid)
            )
            or (
                str(d.get("to_migration") or "") == mid
                and str(d.get("from_migration") or "") not in ("", mid)
            )
            for d in deps
        )
        cand_states = Counter(self.inputs.candidate_state_label(c) for c in candidates)
        plan_labels: set[str] = set()
        for cand in candidates:
            plans = self.inputs.plan_status_for_candidate(str(cand.get("id") or ""))
            if not plans:
                plan_labels.add("none")
            for plan in plans:
                if plan["label"] == "applied":
                    plan_labels.add("applied")
                elif plan["label"] == "verified":
                    plan_labels.add("verified")
                else:
                    plan_labels.add("draft")
        if not plan_labels:
            plan_labels.add("none")
        flags: list[str] = []
        if int(rec.get("effective_operation_count") or 0) > 0:
            flags.append("effective")
        else:
            flags.append("no effective operations")
        if fully_superseded:
            flags.append("fully superseded")
        elif partially_superseded:
            flags.append(f"partially superseded ({min(superseded_count, total_lineage)}/{total_lineage})")
        if duplicate_candidate:
            flags.append("duplicate candidate")
        if conflicting:
            flags.append("conflicting")
        if dep_other:
            flags.append("dependency-sensitive")
        unresolved = int(rec.get("unresolved_count") or 0) > 0 or str(rec.get("parse_status") or "parsed") != "parsed" or bad_parse
        if unresolved:
            flags.append("unresolved/partial")
        if dynamic_sql:
            flags.append("dynamic SQL")
        limitations: list[str] = []
        if str(rec.get("parse_status") or "parsed") != "parsed":
            limitations.append(f"Migration parse status is {rec.get('parse_status')!r}.")
        if int(rec.get("unresolved_count") or 0) > 0:
            limitations.append(f"{rec.get('unresolved_count')} unresolved operation(s) recorded.")
        if dynamic_sql:
            limitations.append("Dynamic SQL is present; runtime targets/values may be unresolved.")
        if bad_parse:
            limitations.append("One or more operations are partial/unresolved or have unresolved confidence.")
        if broad_entries:
            limitations.append(f"{broad_entries} lineage entry/entries use broad or unkeyed scope; affected records are unknown.")
        if total_lineage and not lineage:
            limitations.append("Lineage artifact may be incomplete for this migration.")
        if unc_tables:
            limitations.append("Tables without an explicit category mapping: " + ", ".join(sorted(unc_tables, key=str.lower)))
        if any(str(op.get("insert", {}).get("rows_truncated")) == "True" for op in ops if isinstance(op.get("insert"), Mapping)):
            limitations.append("Insert row expansion was truncated by configured bounds; see coverage.json.")
        if any(str(op.get("selector", {}).get("truncated")) == "True" for op in ops if isinstance(op.get("selector"), Mapping)):
            limitations.append("Selector IN-list capture was truncated by configured bounds; see coverage.json.")
        for diag in rec.get("diagnostics") or []:
            if isinstance(diag, Mapping):
                code = diag.get("code") or "diagnostic"
                msg = diag.get("message")
                limitations.append(f"Migration diagnostic [{code}]" + (f": {msg}" if msg else ""))
        for op in ops:
            for diag in op.get("diagnostics") or []:
                if isinstance(diag, Mapping):
                    code = diag.get("code") or "diagnostic"
                    msg = diag.get("message")
                    limitations.append(f"Operation diagnostic [{code}]" + (f": {msg}" if msg else ""))
        # Deduplicate limitations while preserving deterministic order.
        seen_lim: set[str] = set()
        unique_lim: list[str] = []
        for item in limitations:
            if item not in seen_lim:
                seen_lim.add(item)
                unique_lim.append(item)
        slug = _stable_report_slug(mid)
        report_rel = f"by-migration/{slug}.md"
        meta: dict[str, Any] = {
            "id": mid,
            "native_id": rec.get("native_id"),
            "path": str(rec.get("path") or ""),
            "database": str(rec.get("database") or rec.get("stream") or ""),
            "stream": str(rec.get("stream") or rec.get("database") or ""),
            "runner_order": int(rec.get("runner_order") or 0),
            "report_rel": report_rel,
            "slug": slug,
            "tables": sorted(tables, key=lambda s: (s.lower(), s)),
            "categories": ordered_cats,
            "uncategorized_tables": sorted(unc_tables, key=lambda s: (s.lower(), s)),
            "effective_kinds": dict(sorted(effective_kinds.items())),
            "all_kinds": dict(sorted(all_kinds.items())),
            "operations_count": len(ops),
            "findings_count": len(findings),
            "overrides_count": len(overrides),
            "candidates_count": len(candidates),
            "deps_count": len(deps),
            "proven_record_count": len(proven_keys),
            "broad_lineage_count": broad_entries,
            "total_lineage": total_lineage,
            "superseded_count": superseded_count,
            "fully_superseded": fully_superseded,
            "partially_superseded": partially_superseded,
            "finding_categories": dict(sorted(finding_categories.items())),
            "finding_severities": dict(sorted(severity_counts.items())),
            "cand_states": dict(sorted(cand_states.items())),
            "plan_labels": sorted(plan_labels),
            "flags": flags,
            "limitations": unique_lim,
            "status": rec.get("parse_status"),
            "effective_operations": int(rec.get("effective_operation_count") or 0),
            "unresolved_count": int(rec.get("unresolved_count") or 0),
        }
        return meta

    # -- generated manifest / report rendering ----------------------------
    def render_all(self) -> dict[str, Any]:
        # First pass: compute per-migration metadata in native order.
        for rec in self.inputs.migrations:
            mid = str(rec.get("id"))
            ops = self.inputs.ops_for_migration(mid)
            lineage = self.inputs.lineage_for_migration(mid)
            deps = self.inputs.deps_for_migration(mid)
            meta = self._migration_meta(rec, ops, lineage, deps)
            self.metas.append(meta)
            self.meta_by_id[mid] = meta
        # Write per-migration reports and feed category sinks/rows.  Heavy
        # per-migration artifacts are reloaded here and released immediately
        # so the whole corpus is never duplicated in memory.
        for meta in self.metas:
            mid = meta["id"]
            ops = self.inputs.ops_for_migration(mid)
            lineage = self.inputs.lineage_for_migration(mid)
            deps = self.inputs.deps_for_migration(mid)
            findings = self.inputs.findings_by_mig.get(mid, [])
            overrides = self.inputs.overrides_by_mig.get(mid, [])
            candidates = self.inputs.candidates_by_mig.get(mid, [])
            self._write_migration_report(meta, ops, lineage, deps, findings, overrides, candidates)
            self._feed_categories(meta, ops, lineage, deps, findings)
            del ops, lineage, deps, findings, overrides, candidates
        # Flush category detail pages.
        for cat in self.cat_order:
            sink = self.category_sinks[cat]
            pages = sink.finish()
            self.category_pages[cat] = pages
        # Write category main pages.
        for cat in self.cat_order:
            self._write_category_report(cat)
        # Write cross-migration reports and history reports.
        self._write_master_catalogue()
        self._write_history_reports()
        self._write_superseded_report()
        self._write_duplicate_report()
        self._write_conflict_report()
        self._write_candidates_report()
        self._write_transaction_pages()
        self._write_readme()
        return {
            "metas": self.metas,
            "category_pages": self.category_pages,
        }

    def _write_migration_report(
        self,
        meta: dict[str, Any],
        ops: list[dict[str, Any]],
        lineage: list[dict[str, Any]],
        deps: list[dict[str, Any]],
        findings: list[dict[str, Any]],
        overrides: list[dict[str, Any]],
        candidates: list[dict[str, Any]],
    ) -> None:
        main_rel = meta["report_rel"]
        mid = meta["id"]
        rec = self.inputs.by_id[mid]
        slug = meta["slug"]
        lines: list[str] = [
            f"# Migration report: {_md_code(mid)}",
            "",
            "> **Generated document.** This report is generated from the canonical migration index and permanent maintenance ledger. Do not edit by hand; regenerate with `mi.py docs generate`. Static analysis only unless runtime evidence is explicitly recorded; it does not claim the migration was applied to a live server.",
            "",
            f"[Back to catalogue](../MIGRATION_CATALOGUE.md) · [Documentation index](../README.md) · [Migration history](../MIGRATION_HISTORY.md)",
            "",
            "## Identity",
            "",
        ]
        source_cell = self.source_link(main_rel, meta["path"], None)
        identity_rows = [
            ["Stable index ID", _md_code(mid)],
            ["Source path", f"{_md_code(meta['path'])} ({source_cell})" if source_cell != _md_text(meta["path"]) else _md_code(meta["path"])],
            ["Native migration ID", _md_code(meta["native_id"])],
            ["Target database / stream", _md_text(meta["database"])],
            ["Native execution position", f"{meta['stream']} order {meta['runner_order']}"],
            ["SHA-256", _md_code(rec.get("sha256"))],
            ["Bytes", _md_text(rec.get("bytes"))],
            ["Encoding / line ending", f"{_md_text(rec.get('encoding'))} / {_md_text(rec.get('line_ending'))}" + (" (BOM)" if rec.get("has_bom") else "")],
            ["Guard form", _md_text(rec.get("guard_form"))],
            ["Markers", ", ".join(_md_text(m) for m in (rec.get("markers") or [])) or "none recorded"],
            ["Native ledger IDs", ", ".join(_md_text(x) for x in (rec.get("ledger_ids") or [])) or "none"],
            ["Analysis status", f"{_md_text(rec.get('parse_status'))}; statements={rec.get('statement_count')}; operations={rec.get('operation_count')}; effective={rec.get('effective_operation_count')}; unresolved={rec.get('unresolved_count')}"],
            ["Status flags", ", ".join(_md_text(f) for f in meta["flags"])],
            ["Source commit / provenance", "Not recorded in the canonical index; see repository Git history. This report does not invent provenance."],
        ]
        lines.extend(self._table(["Field", "Value"], identity_rows))
        lines.extend(["", "## Summary", ""])
        motivation = self._leading_comments(meta["path"])
        if motivation:
            lines.append("**Documented motivation (observed leading SQL comments):**")
            lines.append("")
            lines.append(_fence_code(motivation, "text"))
        else:
            lines.append("**Documented motivation:** No leading SQL comment was detected in the active source file; no motivation is invented here.")
        lines.append("")
        kind_bits = ", ".join(f"{k}={v}" for k, v in sorted(meta["effective_kinds"].items())) or "none"
        lines.append(
            f"**Inferred purpose (from parsed operations only):** This migration contains {len(ops)} parsed operation(s) "
            f"({meta['effective_operations']} effective), has {rec.get('statement_count')} native statement(s), and touches "
            f"{len(meta['tables'])} table(s). Effective operation types: {kind_bits}. "
            f"Gameplay categories: {', '.join(meta['categories'])}."
        )
        if meta["tables"]:
            lines.append("")
            lines.append("**Tables touched:** " + ", ".join(_md_code(t) for t in meta["tables"]))
        lines.extend(["", "## Categories and affected tables", ""])
        cat_links = ", ".join(self.cat_link(main_rel, cat) for cat in meta["categories"])
        lines.append("- Dashboard/category reports: " + cat_links)
        if meta["uncategorized_tables"]:
            lines.append("- Uncategorized tables (also listed under Other): " + ", ".join(_md_code(t) for t in meta["uncategorized_tables"]))
        if meta["tables"]:
            lines.append("- Tables: " + ", ".join(_md_code(t) for t in meta["tables"]))
        lines.extend(["", "### Operation counts and known record coverage", ""])
        cov_rows = [
            ["Operations (all roles)", str(len(ops))],
            ["Effective operations", str(meta["effective_operations"])],
            ["Statements", str(rec.get("statement_count"))],
            ["Known proven record keys in lineage", str(meta["proven_record_count"])],
            ["Broad / unkeyed lineage entries (records unknown)", str(meta["broad_lineage_count"])],
            ["Total lineage entries", str(meta["total_lineage"])],
            ["All operation kinds", ", ".join(f"{k}={v}" for k, v in sorted(meta["all_kinds"].items())) or "none"],
            ["Findings involving this migration", ", ".join(f"{k}={v}" for k, v in sorted(meta["finding_categories"].items())) or "none"],
            ["Overrides involving this migration", str(len(overrides))],
            ["Dependency edges involving this migration", str(len(deps))],
        ]
        lines.extend(self._table(["Metric", "Value"], cov_rows))
        # Statement inventory.
        lines.extend(["", "## Statement inventory", ""])
        lines.append("Every indexed operation is listed below or on linked page(s); wrapper/guard/control rows are included and marked by role.")
        lines.append("")
        headers = ["Operation", "Source", "Type / role", "Table", "Key / predicate", "Columns", "Explanation", "Diagnostics"]
        rows = []
        for op in ops:
            op_id = str(op.get("id") or "")
            src = self.source_link(main_rel, meta["path"], op.get("source"))
            diags = "; ".join(
                f"{d.get('code')}: {d.get('message')}" for d in (op.get("diagnostics") or []) if isinstance(d, Mapping)
            )
            flags = op.get("flags")
            if isinstance(flags, list) and flags:
                diags = (diags + "; " if diags else "") + "flags=" + ",".join(str(f) for f in flags)
            explanation = _op_explanation(op)
            table_text = str(op.get("table") or "") or (", ".join(operation_tables(op)))
            row = [
                f'<a id="op-{op_id}"></a>{_md_code(op_id)}',
                src,
                f"{_md_text(op.get('kind'))} / {_md_text(op.get('role'))} / {'effective' if op.get('effective') else 'non-effective'} / {_md_text(op.get('parse_status'))} / {_md_text(op.get('confidence'))}",
                _md_code(table_text) if table_text else "—",
                _md_code(_selector_summary(op.get("selector"))),
                _md_code(_columns_text(op)) if _columns_text(op) else "—",
                _md_text(explanation),
                _md_text(diags) if diags else "—",
            ]
            rows.append(row)
        pages = self._write_paginated_rows(
            main_rel,
            "by-migration",
            f"{slug}.statements",
            "Statement inventory",
            headers,
            rows,
            page_size=PAGE_LIMITS["statements"],
            kind="migration-report",
            page_kind="migration-report-page",
        )
        lines.extend(pages)
        # Value lineage.
        lines.extend(["", "## Value lineage", ""])
        lines.append("Values are labelled static evidence; runtime observation is not claimed unless a runtime evidence value exists in the index. `Previous` uses indexed override earlier values when present; otherwise it is unknown/not indexed.")
        lines.append("")
        lheaders = ["Operation", "Table", "Column", "Record / scope", "Action", "Previous", "Assigned", "Final effective", "Evidence", "Baseline / observed", "Source"]
        lrows: list[list[str]] = []
        for entry in lineage:
            eid = str(entry.get("id") or "")
            op_id = str(entry.get("operation_id") or "")
            prevs: list[str] = []
            for ov in self.inputs.override_by_later_entry.get(eid, []):
                val = _fmt_val(ov.get("earlier_value"))
                if val not in prevs:
                    prevs.append(val)
            prev_text = " | ".join(prevs) if prevs else "unknown / not indexed"
            assigned = _fmt_val(entry.get("action") == "delete" and None or entry.get("value"))
            action = str(entry.get("action") or entry.get("event") or "")
            if action == "delete":
                assigned = "DELETE"
            fkey = _final_key(entry.get("database"), entry.get("table"), entry.get("key_signature"), entry.get("column"))
            final = self.inputs.final_map.get(fkey)
            if final:
                if final.get("row_deleted"):
                    final_text = "row deleted"
                elif final.get("effective_value_known"):
                    final_text = _fmt_val(final.get("effective_value"))
                else:
                    final_text = "unknown"
                if final.get("initial_state") == "deleted":
                    init_text = "initial row deleted/absent"
                elif final.get("initial_value_known"):
                    init_text = "initial " + _fmt_val(final.get("initial_value"))
                else:
                    init_text = f"initial {final.get('initial_state') or 'unknown'}"
                evidence = str(final.get("evidence") or entry.get("evidence") or "unknown")
            else:
                final_text = "not indexed"
                init_text = "initial unknown"
                evidence = str(entry.get("evidence") or "unknown")
            observed = "runtime observed" if evidence == "runtime_observed" else "not observed (static index)"
            src = self.source_link(main_rel, meta["path"], entry.get("source"))
            lrows.append(
                [
                    _md_code(op_id),
                    _md_code(entry.get("table") or "—"),
                    _md_code(entry.get("column") or "—"),
                    _md_text(_key_text(entry.get("key_columns"), entry.get("key_values"), entry.get("key_signature"), entry.get("scope"))),
                    _md_text(action),
                    _md_code(prev_text) if prev_text != "unknown / not indexed" else _md_text(prev_text),
                    _md_code(assigned),
                    _md_code(final_text),
                    _md_text(evidence),
                    _md_text(init_text + "; " + observed),
                    src,
                ]
            )
        if not lrows:
            lines.append("No value lineage entries recorded for this migration (see limitations for unsupported/unresolved SQL).")
            lines.append("")
        else:
            lines.extend(
                self._write_paginated_rows(
                    main_rel,
                    "by-migration",
                    f"{slug}.lineage",
                    "Value lineage",
                    lheaders,
                    lrows,
                    page_size=PAGE_LIMITS["lineage"],
                    kind="migration-report",
                    page_kind="migration-report-page",
                )
            )
        # Supersession / overrides.
        lines.extend(["", "## Supersession", ""])
        lines.append(
            f"Fully superseded: **{'yes' if meta['fully_superseded'] else 'no'}**; partially superseded: **{'yes' if meta['partially_superseded'] else 'no'}**; "
            f"superseded lineage entry references: {meta['superseded_count']} of {meta['total_lineage']} indexed lineage entries. Overwrites are not treated as automatically safe deletions."
        )
        lines.append("")
        oheaders = ["Kind", "Proven / possible", "Table", "Column", "Key", "Earlier operation / migration / value", "Later operation / migration / value", "Intervening read", "Reason"]
        orows: list[list[str]] = []
        for ov in overrides:
            def _mig_link(other_id: Any, other_op: Any, label_prefix: str) -> str:
                text = _md_text(f"{label_prefix} {other_op or ''}".strip())
                if isinstance(other_id, str):
                    return f"{text} ({self.migration_link(main_rel, other_id, other_id)})"
                return text
            earlier = f"{_mig_link(ov.get('earlier_migration_id'), ov.get('earlier_operation_id'), 'op')}: {_md_code(_fmt_val(ov.get('earlier_value')))}"
            later = f"{_mig_link(ov.get('later_migration_id'), ov.get('later_operation_id'), 'op')}: {_md_code(_fmt_val(ov.get('later_value')))}"
            orows.append(
                [
                    _md_text(ov.get("kind")),
                    "proven" if ov.get("proven") else "possible",
                    _md_code(ov.get("table") or "—"),
                    _md_code(ov.get("column") or "—"),
                    _md_text(_key_text(ov.get("key_columns"), ov.get("key_values"), ov.get("key_signature"), ov.get("scope"))),
                    earlier,
                    later,
                    "yes" if ov.get("intervening_read") else "no",
                    _md_text(ov.get("reason") or ""),
                ]
            )
        if not orows:
            lines.append("No override edges recorded for this migration.")
            lines.append("")
        else:
            lines.extend(
                self._write_paginated_rows(
                    main_rel,
                    "by-migration",
                    f"{slug}.overrides",
                    "Supersession overrides",
                    oheaders,
                    orows,
                    page_size=PAGE_LIMITS["overrides"],
                    kind="migration-report",
                    page_kind="migration-report-page",
                )
            )
        # Dependencies.
        lines.extend(["", "## Dependencies", ""])
        lines.append("Dependency edges are grouped from the canonical index by direction, type, provenance, other migration, table, columns and reason; counts cover every recorded edge. Full per-edge records remain in the canonical index (`dependencies.jsonl` / SQLite) and can be queried with `mi.py dependencies --migration <id>`.")
        lines.append("")
        grouped: dict[tuple[Any, ...], list[str]] = defaultdict(list)
        for dep in deps:
            direction = "incoming" if str(dep.get("to_migration") or "") == mid and str(dep.get("from_migration") or "") != mid else ("self" if str(dep.get("from_migration") or "") == mid and str(dep.get("to_migration") or "") == mid else "outgoing")
            other = str(dep.get("from_migration") or "") if direction == "incoming" else str(dep.get("to_migration") or "")
            cols = tuple(sorted(str(c) for c in (dep.get("columns") or [])))
            key = (
                direction,
                str(dep.get("type") or ""),
                str(dep.get("provenance") or ""),
                other,
                str(dep.get("table") or ""),
                cols,
                str(dep.get("reason") or ""),
            )
            grouped[key].append(f"{dep.get('from_operation')} -> {dep.get('to_operation')}")
        drows: list[list[str]] = []
        for key in sorted(grouped):
            direction, dtype, provenance, other, table, cols, reason = key
            ops_pairs = grouped[key]
            other_link = self.migration_link(main_rel, other, other) if other in self.meta_by_id else _md_text(other)
            drows.append(
                [
                    _md_text(direction),
                    _md_text(dtype),
                    _md_text(provenance),
                    other_link,
                    _md_code(table or "—"),
                    ", ".join(_md_code(c) for c in cols) if cols else "—",
                    str(len(ops_pairs)),
                    _md_text(", ".join(sorted(set(ops_pairs)))),
                    _md_text(reason),
                ]
            )
        dheaders = ["Direction", "Type", "Provenance", "Other migration", "Table", "Columns", "Edges", "Operation pairs", "Reason"]
        if not drows:
            lines.append("No dependency edges recorded for this migration.")
            lines.append("")
        else:
            lines.extend(
                self._write_paginated_rows(
                    main_rel,
                    "by-migration",
                    f"{slug}.dependencies",
                    "Dependencies",
                    dheaders,
                    drows,
                    page_size=PAGE_LIMITS["dependencies"],
                    kind="migration-report",
                    page_kind="migration-report-page",
                )
            )
        # Findings.
        lines.extend(["", "## Findings", ""])
        fheaders = ["Finding", "Category", "Severity", "Confidence", "Table", "Title / explanation", "Involved migrations / operations", "Source"]
        frows: list[list[str]] = []
        for finding in sorted(findings, key=lambda f: (SEVERITY_ORDER.get(str(f.get("severity")), 9), str(f.get("category") or ""), str(f.get("id") or ""))):
            locs = finding.get("source_locations") or []
            src_text = "—"
            if isinstance(locs, list) and locs and isinstance(locs[0], Mapping):
                loc = locs[0]
                src_text = self.source_link(main_rel, str(loc.get("path") or meta["path"]), loc)
            elif isinstance(locs, Mapping):
                src_text = self.source_link(main_rel, str(locs.get("path") or meta["path"]), locs)
            inv_migs = ", ".join(self.migration_link(main_rel, str(x), str(x)) if str(x) in self.meta_by_id else _md_code(x) for x in (finding.get("involved_migrations") or []))
            inv_ops = ", ".join(_md_code(x) for x in (finding.get("involved_operations") or []))
            frows.append(
                [
                    f'<a id="finding-{finding.get("id")}"></a>{_md_code(finding.get("id"))}',
                    _md_text(finding.get("category")),
                    _md_text(finding.get("severity")),
                    _md_text(finding.get("confidence")),
                    _md_code(finding.get("table") or "—"),
                    f"**{_md_text(finding.get('title') or '')}** — {_md_text(finding.get('explanation') or '')}" + (" *(suppressed)*" if finding.get("suppressed") else ""),
                    f"migrations: {inv_migs or '—'}; operations: {inv_ops or '—'}",
                    src_text,
                ]
            )
        if not frows:
            lines.append("No findings involve this migration.")
            lines.append("")
        else:
            lines.extend(
                self._write_paginated_rows(
                    main_rel,
                    "by-migration",
                    f"{slug}.findings",
                    "Findings",
                    fheaders,
                    frows,
                    page_size=PAGE_LIMITS["findings"],
                    kind="migration-report",
                    page_kind="migration-report-page",
                )
            )
        # Consolidation assessment.
        lines.extend(["", "## Consolidation assessment", ""])
        if not candidates:
            lines.append("No consolidation candidates detected for this migration. Absence of a candidate is not approval to edit or delete SQL.")
        else:
            lines.append(
                f"Candidate status counts: {', '.join(f'{k}={v}' for k, v in sorted(meta['cand_states'].items()))}. "
                "Candidate status (candidate/blocked/unverified) is separate from plan status (no plan/draft/verified/applied). "
                "All consolidation/editing requires the V2 eligibility, verification and owner approval gates."
            )
            lines.append("")
        cheaders = ["Candidate", "Type", "Status", "Proof", "Proposed action", "Table / column", "Files / operations", "Eligibility", "Blockers", "Plan status"]
        crows: list[list[str]] = []
        for cand in sorted(candidates, key=lambda c: str(c.get("id") or "")):
            cid = str(cand.get("id") or "")
            page_rel, anchor = self.inputs.candidate_location(cand)
            clink = self.report_link(main_rel, page_rel, anchor, cid)
            elig = cand.get("eligibility") or {}
            elig_text = "; ".join(
                f"{p}: {'eligible' if e.get('eligible') else 'blocked'}" + (f" ({','.join(e.get('reasons') or [])})" if e.get("reasons") else "")
                for p, e in sorted(elig.items())
            ) or "not assessed"
            blockers = list(cand.get("blockers") or [])
            blocker_text = str(len(blockers)) + (" — " + "; ".join(blockers[:3]) + (f"; +{len(blockers)-3} more (see candidate page)" if len(blockers) > 3 else "") if blockers else "")
            files_text = ", ".join(f for f in cand.get("files") or [])
            ops_text = ", ".join(str(x) for x in (cand.get("involved_operations") or [])[:3])
            if len(cand.get("involved_operations") or []) > 3:
                ops_text += f" (+{len(cand.get('involved_operations') or []) - 3} more)"
            crows.append(
                [
                    clink,
                    _md_text(cand.get("type")),
                    _md_text(cand.get("status")),
                    _md_text(cand.get("proof_status")),
                    _md_text((cand.get("proposed_edit") or {}).get("strategy") or ""),
                    _md_code((cand.get("table") or "") + (f".{cand.get('column')}" if cand.get("column") else "")),
                    _md_text(files_text + ("; ops: " + ops_text if ops_text else "")),
                    _md_text(elig_text),
                    _md_text(blocker_text),
                    _md_text(self.inputs.plan_summary_for_candidate(cid)),
                ]
            )
        if crows:
            lines.extend(
                self._write_paginated_rows(
                    main_rel,
                    "by-migration",
                    f"{slug}.candidates",
                    "Consolidation candidates",
                    cheaders,
                    crows,
                    page_size=PAGE_LIMITS["candidates"],
                    kind="migration-report",
                    page_kind="migration-report-page",
                )
            )
        else:
            lines.append("No candidate details to show.")
            lines.append("")
        # Maintenance history.
        lines.extend(["", "## Maintenance history", ""])
        txs = self.inputs.history_for_migration(mid, meta["path"])
        if txs:
            lines.append("Recorded maintenance transactions referencing this migration identity/path (newest ledger events are linked; see transaction pages for evidence):")
            lines.append("")
            trows = []
            for tx_id in txs:
                tx = self.inputs.history_transactions.get(tx_id) or {}
                page_rel = self.tx_pages.get(tx_id) or f"by-transaction/{_safe_tx_slug(tx_id)}.md"
                trows.append([f"[{_md_text(tx_id)}]({_cat_rel(main_rel, page_rel)})", _md_text(tx.get("status")), ", ".join(_md_text(e) for e in (tx.get("event_types") or []))])
            lines.extend(self._table(["Transaction", "Status", "Event types"], trows))
        else:
            lines.append("No maintenance transactions recorded for this migration identity/path.")
        lines.append("")
        # Limitations.
        lines.extend(["", "## Limitations", ""])
        lim = [
            "Static analysis of active SQL only; no database state or live-server deployment is observed by this report.",
            "Runtime effective values are not claimed unless runtime evidence is explicitly recorded in the index.",
        ]
        lim.extend(meta["limitations"])
        seen: set[str] = set()
        for item in lim:
            if item not in seen:
                seen.add(item)
                lines.append(f"- {_md_text(item)}")
        if self.inputs.coverage.get("limitations"):
            lines.append(
                "- Global coverage limitations apply; see [coverage report](../README.md#coverage-limitations) "
                "and the canonical `coverage.json`."
            )
        self._write(main_rel, lines, "migration-report")

    def _leading_comments(self, relpath: str) -> str:
        try:
            rel = validate_active_relpath(relpath, self.cfg.migrations_rel)
        except ScopeError:
            return ""
        path = self.cfg.repo_root / rel
        if not path.is_file():
            return ""
        try:
            with path.open("r", encoding="utf-8-sig", errors="replace") as handle:
                head = handle.read(65536)
        except OSError:
            return ""
        lines = head.replace("\r\n", "\n").replace("\r", "\n").split("\n")

        def collect_from(start: int, *, allow_blank: bool) -> list[str]:
            comments: list[str] = []
            blanks: list[str] = []
            for raw in lines[start:]:
                stripped = raw.strip()
                if not stripped:
                    if comments or allow_blank:
                        blanks.append("")
                    continue
                if stripped.startswith("--"):
                    comments.extend(blanks)
                    blanks = []
                    comments.append(stripped)
                    if len(comments) >= 25:
                        comments.append("-- ... (additional leading comments are in the source file)")
                        break
                    continue
                break
            while comments and not comments[-1].strip():
                comments.pop()
            return comments

        # Wrapper bodies often carry their factual motivation right after the
        # marker comment; prefer that human-authored block over the generic
        # wrapper banner comment.
        for idx, raw in enumerate(lines):
            if "add your quer" in raw.lower() and raw.lstrip().startswith("--"):
                block = collect_from(idx + 1, allow_blank=True)
                if any(line.strip() not in ("", "--") for line in block):
                    return "\n".join(block).strip()
        block = collect_from(0, allow_blank=False)
        return "\n".join(block).strip()

    def _feed_categories(
        self,
        meta: dict[str, Any],
        ops: list[dict[str, Any]],
        lineage: list[dict[str, Any]],
        deps: list[dict[str, Any]],
        findings: list[dict[str, Any]],
    ) -> None:
        mid = meta["id"]
        main_rel = meta["report_rel"]
        op_by_id = {str(op.get("id")): op for op in ops}
        lineage_by_op: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for entry in lineage:
            lineage_by_op[str(entry.get("operation_id") or "")].append(entry)
        findings_by_op: Counter[str] = Counter()
        for finding in findings:
            for op_id in finding.get("involved_operations") or []:
                findings_by_op[str(op_id)] += 1
        deps_by_op: Counter[str] = Counter()
        for dep in deps:
            if str(dep.get("from_migration") or "") == mid:
                deps_by_op[str(dep.get("from_operation") or "")] += 1
            if str(dep.get("to_migration") or "") == mid:
                deps_by_op[str(dep.get("to_operation") or "")] += 1
        superseded_ids = self.inputs.superseded_entry_ids_by_mig.get(mid, set())
        for op in ops:
            if not op.get("effective"):
                continue
            op_cats, op_tables, _ = operation_categories(op, self.cmap)
            if not op_cats:
                continue
            op_id = str(op.get("id") or "")
            l_entries = lineage_by_op.get(op_id, [])
            lineage_bits: list[str] = []
            for entry in l_entries[:20]:
                col = entry.get("column") or "?"
                assigned = "DELETE" if entry.get("action") == "delete" else _fmt_val(entry.get("value"))
                fkey = _final_key(entry.get("database"), entry.get("table"), entry.get("key_signature"), entry.get("column"))
                final = self.inputs.final_map.get(fkey)
                final_txt = (
                    "row deleted" if final and final.get("row_deleted")
                    else (_fmt_val(final.get("effective_value")) if final and final.get("effective_value_known") else ("unknown" if final else "not indexed"))
                )
                lineage_bits.append(f"{col}: {assigned} -> {final_txt}")
            if len(l_entries) > 20:
                lineage_bits.append(f"+{len(l_entries) - 20} more lineage entries (see migration report)")
            sup_count = sum(1 for e in l_entries if str(e.get("id")) in superseded_ids)
            sup_text = f"{sup_count}/{len(l_entries)} superseded" if l_entries else "—"
            if findings_by_op.get(op_id):
                sup_text += f"; findings={findings_by_op[op_id]}"
            table_text = ", ".join(_md_code(t) for t in op_tables) if op_tables else _md_text(_operation_table_fallback(op))
            for cat in op_cats:
                cat_main = f"by-category/{cat.upper()}.md"
                src = self.source_link(cat_main, meta["path"], op.get("source"))
                row_for_cat = [
                    f"{meta['stream']} order {meta['runner_order']} / op {op.get('operation_ordinal')}",
                    self.migration_link(cat_main, mid, mid),
                    _md_code(op_id),
                    src,
                    f"{_md_text(op.get('kind'))} / {_md_text(op.get('role'))}",
                    table_text,
                    _md_code(_selector_summary(op.get("selector"))),
                    _md_code(_columns_text(op)) if _columns_text(op) else "—",
                    _md_text("; ".join(lineage_bits)) if lineage_bits else "—",
                    _md_text(sup_text),
                    str(deps_by_op.get(op_id, 0)),
                ]
                self.category_sinks[cat].add_row(row_for_cat)
                self.category_op_counts[cat] += 1
        for cat in meta["categories"]:
            cat_tables = []
            for table in meta["tables"]:
                tc, unc = categorize_table(table, self.cmap)
                if cat in tc:
                    cat_tables.append(table)
                elif unc and cat == str(self.cmap.get("uncategorized_fallback") or "other"):
                    cat_tables.append(table)
            if cat == "schema":
                schema_tables = set()
                for op in ops:
                    if str(op.get("kind")) in DDL_KINDS and op.get("effective"):
                        schema_tables.update(operation_tables(op))
                if schema_tables:
                    cat_tables = sorted(schema_tables)
            if cat == str(self.cmap.get("uncategorized_fallback") or "other") and not cat_tables and meta["uncategorized_tables"]:
                cat_tables = list(meta["uncategorized_tables"])
            self.category_table_sets[cat].update(cat_tables)
            relevant_ops = 0
            cols: set[str] = set()
            key_cols: set[str] = set()
            for op in ops:
                if not op.get("effective"):
                    continue
                op_cats, _, _ = operation_categories(op, self.cmap)
                if cat not in op_cats:
                    continue
                relevant_ops += 1
                col_text = _columns_text(op)
                if col_text:
                    cols.update(c.strip() for c in col_text.split(",") if c.strip())
                if isinstance(op.get("selector"), Mapping):
                    kc = op["selector"].get("key_columns")
                    if isinstance(kc, (list, tuple)):
                        key_cols.update(str(k) for k in kc if k)
            cat_main = f"by-category/{cat.upper()}.md"
            tables_text = ", ".join(_md_code(t) for t in cat_tables) if cat_tables else "—"
            cols_text = ", ".join(_md_code(c) for c in sorted(cols, key=str.lower)) if cols else "—"
            keys_text = ", ".join(_md_code(c) for c in sorted(key_cols, key=str.lower)) if key_cols else "—"
            lineage_count = sum(1 for e in lineage if str(e.get("table") or "").lower() in {t.lower() for t in cat_tables}) if cat_tables else 0
            lineage_text = f"{lineage_count} lineage entries; see migration report value lineage" if lineage_count else "see migration report"
            sup_text = "fully superseded" if meta["fully_superseded"] else (f"partially superseded ({meta['superseded_count']}/{meta['total_lineage']})" if meta["partially_superseded"] else "not superseded")
            dep_count = sum(1 for d in deps if str(d.get("table") or "").lower() in {t.lower() for t in cat_tables}) if cat_tables else 0
            dep_text = f"{dep_count} dependency edges" + (" (dependency-sensitive)" if meta["flags"] and "dependency-sensitive" in meta["flags"] else "")
            report_link = f"[report]({_cat_rel(cat_main, meta['report_rel'])})"
            source_sql = self.source_link(cat_main, meta["path"], None)
            row = [
                f"{meta['stream']} order {meta['runner_order']}",
                f"[{_md_text(mid)}]({_cat_rel(cat_main, meta['report_rel'])})",
                source_sql,
                tables_text,
                str(relevant_ops),
                f"keys: {keys_text}; columns: {cols_text}",
                lineage_text,
                sup_text,
                dep_text,
                report_link,
            ]
            self.category_migration_rows[cat].append("| " + " | ".join(row) + " |")

    def _write_category_report(self, cat: str) -> None:
        rel = f"by-category/{cat.upper()}.md"
        title = self.cat_titles.get(cat, cat)
        lines = [
            f"# {title} migrations",
            "",
            "> **Generated document.** Do not edit by hand; regenerate with `mi.py docs generate`. Categories may overlap: one migration or operation can appear in multiple category reports. Totals across categories therefore may exceed corpus totals. Only effective operations are listed in category operation pages; wrapper/guard/control rows are in each migration report's full statement inventory.",
            "",
            f"[Catalogue](../MIGRATION_CATALOGUE.md) · [Catalogue index](../README.md) · [Category index](#category-navigation)",
            "",
            "## Summary",
            "",
        ]
        description = next((str(item.get("description") or "") for item in self.cmap["categories"] if item["id"] == cat), "")
        if description:
            lines.extend([_md_text(description), ""])
        mig_count = len(self.category_migration_rows.get(cat, []))
        ops_count = self.category_op_counts.get(cat, 0)
        table_count = len(self.category_table_sets.get(cat, set()))
        summary_rows = [
            ["Relevant migrations", str(mig_count)],
            ["Relevant effective operations", str(ops_count)],
            ["Tables in category", str(table_count)],
            ["Operation detail pages", str(len(self.category_pages.get(cat, [])))],
        ]
        lines.extend(self._table(["Metric", "Value"], summary_rows))
        if self.category_table_sets.get(cat):
            lines.extend(["", "## Tables observed in this category", ""])
            lines.append(", ".join(_md_code(t) for t in sorted(self.category_table_sets[cat], key=str.lower)))
        if cat == str(self.cmap.get("uncategorized_fallback") or "other"):
            lines.extend(["", "## Uncategorized tables", ""])
            if self.uncategorized_tables:
                lines.append("The following tables have no explicit mapping rule in the versioned category map and are listed here rather than disappearing:")
                lines.append("")
                for table in sorted(self.uncategorized_tables, key=str.lower):
                    lines.append(f"- {_md_code(table)}")
            else:
                lines.append("No uncategorized tables were observed in the active index.")
        lines.extend(["", "## Migrations in native execution order", ""])
        headers = ["Execution order", "Migration", "Source SQL", "Tables in category", "Operations", "Keys / columns", "Value lineage", "Supersession", "Dependencies", "Report"]
        lines.append("| " + " | ".join(headers) + " |")
        lines.append("| " + " | ".join("---" for _ in headers) + " |")
        rows = self.category_migration_rows.get(cat, [])
        if rows:
            lines.extend(rows)
        else:
            lines.append("| — | No indexed migrations touch this category. | — | — | 0 | — | — | — | — | — |")
        lines.extend(["", "## Operation detail pages", ""])
        pages = self.category_pages.get(cat, [])
        if pages:
            lines.append(f"All {ops_count} relevant effective operation record(s) are listed in execution order across {len(pages)} linked page(s) (nothing omitted):")
            lines.append("")
            for idx, page_rel in enumerate(pages, 1):
                lines.append(f"- [Operation page {idx}]({_cat_rel(rel, page_rel)})")
        else:
            lines.append("No effective operations are recorded in this category.")
        lines.extend(["", "## Category navigation", ""])
        for other in self.cat_order:
            title_other = self.cat_titles.get(other, other)
            if other == cat:
                lines.append(f"- **{_md_text(title_other)}** (this report)")
            else:
                lines.append(f"- [{_md_text(title_other)}]({_cat_rel(rel, f'by-category/{other.upper()}.md')})")
        lines.append("")
        self._write(rel, lines, "category-report")

    def _write_master_catalogue(self) -> None:
        rel = "MIGRATION_CATALOGUE.md"
        manifest = self.inputs.manifest
        counts = manifest.get("counts") if isinstance(manifest.get("counts"), Mapping) else {}
        lines = [
            "# Master migration catalogue",
            "",
            "> **Generated document.** Generated deterministically from the canonical migration index. Do not edit by hand; regenerate with `python -B tools/migration_index/mi.py docs generate`. Counts reconcile with `tools/migration_index/generated/manifest.json`. Static analysis only; deployment/applied status to a live server is not claimed unless maintenance evidence records it.",
            "",
            f"[Catalogue navigation](README.md) · [Migration history](MIGRATION_HISTORY.md) · [Superseded](SUPERSEDED_MIGRATIONS.md) · [Duplicates](DUPLICATE_MIGRATIONS.md) · [Conflicts](CONFLICTING_MIGRATIONS.md) · [Consolidation candidates](CONSOLIDATION_CANDIDATES.md)",
            "",
            "## Totals and reconciliation",
            "",
        ]
        total_rows = [
            ["Active migrations", str(counts.get("files"))],
            ["Active SQL bytes", str(counts.get("bytes"))],
            ["Native statements", str(counts.get("statements"))],
            ["Inner statements", str(counts.get("inner_statements"))],
            ["Operations", str(counts.get("operations"))],
            ["Effective operations", str(counts.get("effective_operations"))],
            ["Unresolved operations", str(counts.get("unresolved_operations"))],
            ["Findings", str(counts.get("findings"))],
            ["Overrides", str(counts.get("overrides"))],
            ["Dependencies", str(counts.get("dependencies"))],
            ["Lineage entries", str(counts.get("lineage_entries"))],
            ["Final assignments", str(counts.get("final_assignments"))],
            ["Consolidation candidates", str(counts.get("consolidation_candidates"))],
            ["Reports generated", f"{len(self.metas)} migration report(s)"],
        ]
        lines.extend(self._table(["Metric", "Value"], total_rows))
        if len(self.metas) != int(counts.get("files") or 0):
            lines.append(f"\n**Reconciliation warning:** generated reports ({len(self.metas)}) do not equal manifest files ({counts.get('files')}).")
        lines.extend(["", "## Category navigation", ""])
        lines.append("Categories may overlap, so category totals can exceed corpus totals.")
        lines.append("")
        for cat in self.cat_order:
            lines.append(f"- [{_md_text(self.cat_titles.get(cat, cat))}](by-category/{cat.upper()}.md) — {len(self.category_migration_rows.get(cat, []))} migration(s), {self.category_op_counts.get(cat, 0)} effective operation(s)")
        lines.extend(["", "## Coverage gaps and limitations", ""])
        cov = self.inputs.coverage
        limitations = cov.get("limitations") if isinstance(cov.get("limitations"), list) else []
        if limitations:
            for item in limitations:
                if isinstance(item, Mapping):
                    lines.append(f"- **{_md_text(item.get('code'))}** ({_md_text(item.get('severity'))}): {_md_text(item.get('description'))}")
                else:
                    lines.append(f"- {_md_text(item)}")
        else:
            lines.append("- No coverage limitations recorded in coverage.json.")
        trunc = cov.get("truncation") if isinstance(cov.get("truncation"), Mapping) else {}
        if trunc:
            lines.append("- Truncation counters: " + ", ".join(f"{k}={v}" for k, v in sorted(trunc.items())))
        files_info = cov.get("files") if isinstance(cov.get("files"), Mapping) else {}
        if files_info:
            lines.append("- File coverage: " + ", ".join(f"{k}={v}" for k, v in sorted(files_info.items())))
        ops_info = cov.get("operations") if isinstance(cov.get("operations"), Mapping) else {}
        if ops_info.get("confidence"):
            lines.append("- Operation confidence labels: " + ", ".join(f"{k}={v}" for k, v in sorted(ops_info["confidence"].items())))
        # Per-stream tables.
        for stream in sorted({m["stream"] for m in self.metas} | set(STREAM_ORDER), key=lambda s: STREAM_ORDER.get(s, 99)):
            metas = [m for m in self.metas if m["stream"] == stream]
            if not metas and stream not in {str(m.get("stream")) for m in self.inputs.migrations}:
                continue
            lines.extend(["", f"## {stream} stream (native lexicographic execution order)", ""])
            lines.append(f"{len(metas)} active migration(s) in this stream. Native execution position is the runner order within this independent database stream; it is not Git chronology or cross-stream order.")
            lines.append("")
            headers = [
                "#",
                "Migration",
                "Source SQL",
                "Description / categories",
                "Tables",
                "Statements",
                "Ops (effective)",
                "Known records",
                "Operation types",
                "Coverage",
                "Status flags",
                "Consolidation eligibility",
                "Plan status",
                "Related",
            ]
            lines.append("| " + " | ".join(headers) + " |")
            lines.append("| " + " | ".join("---" for _ in headers) + " |")
            for meta in metas:
                mid = meta["id"]
                rec = self.inputs.by_id[mid]
                report_link = f"[{meta['native_id']}]({meta['report_rel']})"
                source_link = self.source_link(rel, meta["path"], None)
                desc = (
                    f"Categories: {', '.join(meta['categories'])}. "
                    f"Statements: {rec.get('statement_count')}. "
                    f"Findings: {meta['findings_count']}; overrides: {meta['overrides_count']}; dependencies: {meta['deps_count']}."
                )
                tables = ", ".join(_md_code(t) for t in meta["tables"][:20])
                if len(meta["tables"]) > 20:
                    tables += f" (+{len(meta['tables']) - 20} more in report)"
                if not tables:
                    tables = "—"
                known = str(meta["proven_record_count"])
                if meta["broad_lineage_count"]:
                    known += f" (+{meta['broad_lineage_count']} broad/unknown entries)"
                types = ", ".join(f"{k}={v}" for k, v in sorted(meta["effective_kinds"].items())) or "none"
                coverage = str(rec.get("parse_status") or "parsed")
                if meta["unresolved_count"]:
                    coverage += f"; unresolved={meta['unresolved_count']}"
                if meta["limitations"]:
                    coverage += f"; limitations={len(meta['limitations'])} (see report)"
                flags = ", ".join(meta["flags"]) or "—"
                cand_counts = ", ".join(f"{k}={v}" for k, v in sorted(meta["cand_states"].items())) or "none detected"
                plan_status = ", ".join(sorted(meta["plan_labels"]))
                related_parts: list[str] = []
                if meta["overrides_count"]:
                    related_parts.append(f"[supersession {meta['overrides_count']}]({meta['report_rel']}#supersession)")
                if meta["findings_count"]:
                    related_parts.append(f"[findings {meta['findings_count']}]({meta['report_rel']}#findings)")
                if meta["deps_count"]:
                    related_parts.append(f"[dependencies {meta['deps_count']}]({meta['report_rel']}#dependencies)")
                related = " · ".join(related_parts) if related_parts else f"[report]({meta['report_rel']})"
                row = [
                    str(meta["runner_order"]),
                    report_link,
                    source_link,
                    _md_text(desc),
                    tables,
                    str(rec.get("statement_count")),
                    f"{rec.get('effective_operation_count')} / {rec.get('operation_count')}",
                    _md_text(known),
                    _md_text(types),
                    _md_text(coverage),
                    _md_text(flags),
                    _md_text(cand_counts),
                    _md_text(plan_status),
                    related,
                ]
                lines.append("| " + " | ".join(row) + " |")
        lines.extend(["", "## Report ownership", ""])
        lines.append(f"Generated files are listed in [`{MANIFEST_FILENAME}`]({MANIFEST_FILENAME}). Manual guides under `docs/database/migration-index/` are outside this generated catalogue directory and are never deleted by regeneration.")
        lines.append("")
        self._write(rel, lines, "catalogue")

    def _write_history_reports(self) -> None:
        hist_rel = "MIGRATION_HISTORY.md"
        lines = [
            "# Migration history chronology",
            "",
            "> **Generated document.** Human-readable chronology derived from the canonical active index and permanent maintenance ledger. Do not edit by hand; regenerate with `mi.py docs generate`.",
            "",
            "Three distinct orders are shown/related here and must not be conflated: (1) **execution order** is the native lexicographic order within each database stream and comes from the index; (2) **Git chronology** is not used or inferred; (3) **maintenance transaction order** comes from the append-only hash-chained ledger and is reported in [CONSOLIDATION_HISTORY.md](CONSOLIDATION_HISTORY.md) and [ROLLBACK_HISTORY.md](ROLLBACK_HISTORY.md).",
            "",
            f"[Catalogue](MIGRATION_CATALOGUE.md) · [Catalogue index](README.md) · [Superseded](SUPERSEDED_MIGRATIONS.md) · [Consolidation history](CONSOLIDATION_HISTORY.md) · [Rollback history](ROLLBACK_HISTORY.md)",
            "",
            "## Active execution chronology",
            "",
        ]
        headers = ["Execution order", "Migration", "Source SQL", "Operations", "Effective", "Categories", "Tables", "Superseded entries", "Findings", "Overrides", "Dependencies", "Report"]
        lines.append("| " + " | ".join(headers) + " |")
        lines.append("| " + " | ".join("---" for _ in headers) + " |")
        for stream in sorted({m["stream"] for m in self.metas}, key=lambda s: STREAM_ORDER.get(s, 99)):
            for meta in [m for m in self.metas if m["stream"] == stream]:
                rec = self.inputs.by_id[meta["id"]]
                src = self.source_link(hist_rel, meta["path"], None)
                row = [
                    f"{meta['stream']} #{meta['runner_order']}",
                    f"[{_md_text(meta['id'])}]({meta['report_rel']})",
                    src,
                    str(rec.get("operation_count")),
                    str(rec.get("effective_operation_count")),
                    _md_text(", ".join(meta["categories"])),
                    _md_text(", ".join(meta["tables"][:12]) + (f" (+{len(meta['tables']) - 12} more)" if len(meta["tables"]) > 12 else "")),
                    str(meta["superseded_count"]),
                    str(meta["findings_count"]),
                    str(meta["overrides_count"]),
                    str(meta["deps_count"]),
                    f"[report]({meta['report_rel']})",
                ]
                lines.append("| " + " | ".join(row) + " |")
        lines.extend(["", "## Corrections and value-lineage links", ""])
        if self.inputs.overrides:
            lines.append(
                f"{len(self.inputs.overrides)} override edge(s) link earlier changes to subsequent corrections. "
                "Full earlier/later operation IDs, values and reasons are listed in [SUPERSEDED_MIGRATIONS.md](SUPERSEDED_MIGRATIONS.md) and in each migration report's Supersession section. "
                "This is static lineage evidence, not proof of runtime execution."
            )
        else:
            lines.append("No override edges are recorded in the canonical index.")
        lines.extend(["", "## Maintenance transaction chronology", ""])
        if self.inputs.history_transactions:
            lines.append(f"{len(self.inputs.history_transactions)} maintenance transaction(s) are recorded in the permanent ledger; see [CONSOLIDATION_HISTORY.md](CONSOLIDATION_HISTORY.md) for the transaction table and links to per-transaction evidence pages.")
        elif self.inputs.history_journal_exists:
            lines.append("The permanent ledger exists but contains no maintenance transactions yet; see [CONSOLIDATION_HISTORY.md](CONSOLIDATION_HISTORY.md).")
        else:
            lines.append("No permanent maintenance ledger journal exists yet; no maintenance transaction history is claimed.")
        lines.append("")
        self._write(hist_rel, lines, "history-report")

        # Consolidation history.
        c_rel = "CONSOLIDATION_HISTORY.md"
        clines = [
            "# Consolidation and maintenance transaction history",
            "",
            "> **Generated document.** Derived from the permanent V2 maintenance ledger (`maintenance_history/history.jsonl`), content-addressed blobs/manifests and recorded transaction metadata. Do not edit by hand; regenerate with `mi.py docs generate`. The ledger and preserved blobs remain the source of truth; this Markdown can be deleted and regenerated without affecting rollback capability.",
            "",
            "This report describes **source-file** maintenance transactions recorded in the ledger. It does not claim live database application, live rollback, or deployment unless such evidence is explicitly recorded in the ledger. A rollback is a new linked transaction and never erases the original transaction.",
            "",
            f"[Migration history](MIGRATION_HISTORY.md) · [Rollback history](ROLLBACK_HISTORY.md) · [Catalogue](MIGRATION_CATALOGUE.md) · [Catalogue index](README.md)",
            "",
            "## Ledger summary",
            "",
        ]
        if self.inputs.history_journal_exists:
            verify = self.inputs.history_verify
            summary_rows = [
                ["Journal present", "yes"],
                ["Journal SHA-256", _md_code(self.inputs.history_sha256)],
                ["Verification", "ok" if verify.get("ok") else "failed"],
                ["Events", str(len(self.inputs.history_events))],
                ["Transactions", str(len(self.inputs.history_transactions))],
                ["Blob references checked", str(verify.get("blob_references", "not reported"))],
            ]
        else:
            summary_rows = [["Journal present", "no"], ["Transactions", "0"], ["Events", "0"]]
        clines.extend(self._table(["Field", "Value"], summary_rows))
        # Initial snapshot if any.
        snapshot_events = [e for e in self.inputs.history_events if e.get("event_type") == "initial_snapshot"]
        if snapshot_events:
            clines.extend(["", "## Initial snapshot events", ""])
            for ev in snapshot_events[:20]:
                mref = ev.get("manifest")
                mtext = "—"
                if isinstance(mref, Mapping) and isinstance(mref.get("path"), str):
                    link = _repo_rel_link(
                        self.cfg,
                        c_rel,
                        f"{self.cfg.history_rel}/{'manifests/' + Path(mref['path']).name if not str(mref['path']).startswith('manifests/') else mref['path']}",
                        must_exist=False,
                    )
                    mtext = f"`{mref.get('path')}` (sha256 `{mref.get('sha256')}`)"
                clines.append(
                    f"- Event `{_md_text(ev.get('event_id'))}` seq {ev.get('seq')} at {_md_text(ev.get('timestamp'))} by `{_md_text(ev.get('actor_label'))}`; manifest {mtext}"
                )
        clines.extend(["", "## Transactions", ""])
        if self.inputs.history_transactions:
            txs = sorted(
                self.inputs.history_transactions.items(),
                key=lambda kv: (self.inputs._tx_first_seq(kv[0]), kv[0]),
            )
            headers = ["Transaction", "Status", "Plan / digest", "Action / reason", "Actor", "Affected paths", "Before / after corpus digest", "Approval evidence", "Verification digest", "Rollback availability / link"]
            clines.append("| " + " | ".join(headers) + " |")
            clines.append("| " + " | ".join("---" for _ in headers) + " |")
            rollback_by_original: dict[str, list[str]] = defaultdict(list)
            for tx_id, tx in txs:
                ro = tx.get("rollback_of")
                if isinstance(ro, str):
                    rollback_by_original[ro].append(tx_id)
            for tx_id, tx in txs:
                page_rel = self.tx_pages.get(tx_id) or f"by-transaction/{_safe_tx_slug(tx_id)}.md"
                affected = list(tx.get("affected_paths") or [])
                blobs_before = tx.get("before_blobs") or {}
                before_avail = True
                if isinstance(blobs_before, Mapping):
                    for p, sha in blobs_before.items():
                        if sha and not self.inputs.history_obj.has_blob(str(sha)):
                            before_avail = False
                elif isinstance(blobs_before, list):
                    for item in blobs_before:
                        if isinstance(item, Mapping) and item.get("sha256") and not self.inputs.history_obj.has_blob(str(item["sha256"])):
                            before_avail = False
                rb_links = rollback_by_original.get(tx_id, [])
                rb_text = ("rolled back by " + ", ".join(f"[{x}](by-transaction/{_safe_tx_slug(x)}.md)" for x in rb_links)) if rb_links else "no rollback transaction recorded"
                if tx.get("status") == "committed":
                    rb_text += "; preimage blobs " + ("present" if before_avail else "missing") + "; run `rollback plan " + _md_text(tx_id) + "` to evaluate rollback"
                elif tx.get("rollback_of"):
                    rb_text += f"; rollback of [{_md_text(tx.get('rollback_of'))}](by-transaction/{_safe_tx_slug(str(tx.get('rollback_of')))}.md)"
                plan_text = _md_code(tx.get("plan_digest") or "—")
                reason_text = _md_text(tx.get("reason") or tx.get("event_types") and ", ".join(str(e) for e in tx.get("event_types") or []) or "")
                approval_text = _md_text(_meta_text(tx.get("approval")))[:300] if tx.get("approval") is not None else "—"
                row = [
                    f"[{_md_text(tx_id)}]({page_rel})",
                    _md_text(tx.get("status")),
                    plan_text,
                    reason_text,
                    _md_text(tx.get("actor_label")),
                    ", ".join(_md_code(p) for p in affected) if affected else "—",
                    f"{_md_text(tx.get('before_corpus_digest') or '—')} / {_md_text(tx.get('after_corpus_digest') or '—')}",
                    approval_text,
                    _md_code(tx.get("verification_digest") or "—"),
                    rb_text,
                ]
                clines.append("| " + " | ".join(row) + " |")
        else:
            clines.append("No maintenance transactions are recorded in the permanent ledger. No consolidation, edit, removal, combine or rollback transaction history is claimed.")
        clines.extend(["", "## Transaction pages", ""])
        if self.tx_pages:
            for tx_id in sorted(self.tx_pages, key=lambda t: (self.inputs._tx_first_seq(t), t)):
                clines.append(f"- [{_md_text(tx_id)}]({self.tx_pages[tx_id]})")
        else:
            clines.append("No per-transaction pages exist because no maintenance transactions are recorded.")
        clines.append("")
        self._write(c_rel, clines, "history-report")

        # Rollback history.
        r_rel = "ROLLBACK_HISTORY.md"
        rlines = [
            "# Rollback history",
            "",
            "> **Generated document.** Derived from the permanent maintenance ledger. Do not edit by hand; regenerate with `mi.py docs generate`.",
            "",
            "A rollback is a **new linked transaction** (`rollback_of` the original); the original transaction and its preserved blobs are never erased. This report covers **source-file transactions** recorded in the ledger; it does not execute or claim live database rollback. Source-file rollback restores exact file bytes; live database rollback/equivalence requires the separate disposable MariaDB verification and deployment process.",
            "",
            f"[Consolidation history](CONSOLIDATION_HISTORY.md) · [Migration history](MIGRATION_HISTORY.md) · [Catalogue](MIGRATION_CATALOGUE.md) · [Catalogue index](README.md)",
            "",
            "## Recorded rollback transactions",
            "",
        ]
        rollback_txs = [
            (tx_id, tx)
            for tx_id, tx in self.inputs.history_transactions.items()
            if str(tx.get("plan_kind") or "") == "rollback"
            or tx.get("rollback_of") is not None
            or "rolled_back" in (tx.get("event_types") or [])
        ]
        rollback_txs.sort(key=lambda kv: (self.inputs._tx_first_seq(kv[0]), kv[0]))
        if rollback_txs:
            rheaders = ["Rollback transaction", "Status", "Rolls back", "Actor / reason", "Restored paths", "Rollback evidence", "Page"]
            rlines.append("| " + " | ".join(rheaders) + " |")
            rlines.append("| " + " | ".join("---" for _ in rheaders) + " |")
            for tx_id, tx in rollback_txs:
                page_rel = self.tx_pages.get(tx_id) or f"by-transaction/{_safe_tx_slug(tx_id)}.md"
                orig = tx.get("rollback_of")
                orig_text = f"[{_md_text(orig)}](by-transaction/{_safe_tx_slug(str(orig))}.md)" if isinstance(orig, str) and orig in self.tx_pages else _md_text(orig or "—")
                evidence = tx.get("rollback_evidence")
                ev_text = _md_text(_meta_text(evidence)) if evidence is not None else "—"
                row = [
                    f"[{_md_text(tx_id)}]({page_rel})",
                    _md_text(tx.get("status")),
                    orig_text,
                    _md_text(f"{tx.get('actor_label') or ''} / {tx.get('reason') or ''}"),
                    ", ".join(_md_code(p) for p in (tx.get("affected_paths") or [])) or "—",
                    ev_text,
                    f"[page]({page_rel})",
                ]
                rlines.append("| " + " | ".join(row) + " |")
        else:
            rlines.append("No rollback transactions are recorded in the permanent ledger.")
        rlines.extend(["", "## Rollback availability notes", ""])
        if self.inputs.history_transactions:
            for tx_id, tx in sorted(self.inputs.history_transactions.items(), key=lambda kv: (self.inputs._tx_first_seq(kv[0]), kv[0])):
                if tx.get("status") != "committed":
                    continue
                before = tx.get("before_blobs") or {}
                missing: list[str] = []
                if isinstance(before, Mapping):
                    for path, sha in before.items():
                        if sha and not self.inputs.history_obj.has_blob(str(sha)):
                            missing.append(str(path))
                elif isinstance(before, list):
                    for item in before:
                        if isinstance(item, Mapping) and item.get("sha256") and not self.inputs.history_obj.has_blob(str(item["sha256"])):
                            missing.append(str(item.get("path")))
                rollback_links = [
                    rid for rid, rtx in rollback_txs if rtx.get("rollback_of") == tx_id
                ]
                status_text = "preimage blobs present" if not missing else "missing preimages: " + ", ".join(missing)
                link_text = ("covered by rollback transaction(s): " + ", ".join(f"[{x}](by-transaction/{_safe_tx_slug(x)}.md)" for x in rollback_links)) if rollback_links else "no recorded rollback transaction"
                rlines.append(f"- `{_md_text(tx_id)}`: {status_text}; {link_text}. Rollback eligibility is not evaluated by this generator; use `rollback plan {_md_text(tx_id)}` and the approval workflow.")
        else:
            rlines.append("No committed transactions are recorded, so there are no rollback candidates in the ledger.")
        rlines.append("")
        self._write(r_rel, rlines, "history-report")

    def _override_page_map(self, page_size: int, prefix: str) -> tuple[list[str], dict[str, tuple[str, str]]]:
        ordered = sorted(self.inputs.overrides, key=lambda o: str(o.get("id") or ""))
        pages = max(1, math.ceil(len(ordered) / page_size)) if ordered else 0
        page_rels = [f"reports/{prefix}-{i + 1:03d}.md" for i in range(pages)]
        mapping: dict[str, tuple[str, str]] = {}
        for idx, ov in enumerate(ordered):
            oid = str(ov.get("id") or f"override-{idx}")
            rel = page_rels[idx // page_size]
            mapping[oid] = (rel, f"override-{oid}")
        return page_rels, mapping

    def _write_superseded_report(self) -> None:
        rel = "SUPERSEDED_MIGRATIONS.md"
        lines = [
            "# Superseded migrations and override edges",
            "",
            "> **Generated document.** Read-only audit from the canonical lineage/override artifacts. Do not edit by hand; regenerate with `mi.py docs generate`. Overwritten values are not proof of safe deletion; consolidation/editing still requires V2 eligibility, verification and owner approval.",
            "",
            f"[Catalogue](MIGRATION_CATALOGUE.md) · [Catalogue index](README.md) · [Migration history](MIGRATION_HISTORY.md)",
            "",
            "## Full and partial supersession summary",
            "",
        ]
        full = [m for m in self.metas if m["fully_superseded"]]
        partial = [m for m in self.metas if m["partially_superseded"]]
        lines.append(f"Full supersession: {len(full)} migration(s); partial supersession: {len(partial)} migration(s). Classification compares distinct earlier lineage entry IDs referenced by override edges with indexed lineage entry counts; it describes static override coverage, not safe deletion or live DB state.")
        lines.append("")
        if full or partial:
            headers = ["Migration", "Stream / order", "Status", "Lineage entries", "Superseded entries", "Remaining effective fixes", "Dependency edges", "Report"]
            lines.append("| " + " | ".join(headers) + " |")
            lines.append("| " + " | ".join("---" for _ in headers) + " |")
            for meta in full + partial:
                status = "fully superseded" if meta["fully_superseded"] else "partially superseded"
                remaining = max(0, meta["total_lineage"] - meta["superseded_count"])
                row = [
                    _md_text(meta["id"]),
                    f"{meta['stream']} #{meta['runner_order']}",
                    status,
                    str(meta["total_lineage"]),
                    str(meta["superseded_count"]),
                    str(remaining),
                    str(meta["deps_count"]),
                    f"[report]({meta['report_rel']}#supersession)",
                ]
                lines.append("| " + " | ".join(row) + " |")
        else:
            lines.append("No fully or partially superseded migrations were detected.")
        lines.extend(["", "## Exact override edges (all recorded edges)", ""])
        page_rels, page_map = self._override_page_map(PAGE_LIMITS["superseded_details"], "superseded")
        if not self.inputs.overrides:
            lines.append("No override edges are recorded.")
        else:
            lines.append(
                f"All {len(self.inputs.overrides)} override edge(s) are listed across {len(page_rels)} linked page(s) (nothing omitted), with exact operation references, earlier/later values, intervening reads and reasons. Dependency blockers are visible via each migration's Dependencies section and status flags."
            )
            lines.append("")
            headers = ["Override", "Kind", "Proven", "Table / column", "Key", "Earlier operation / value", "Later operation / value", "Intervening read", "Reason"]
            page_size = PAGE_LIMITS["superseded_details"]
            ordered = sorted(self.inputs.overrides, key=lambda o: str(o.get("id") or ""))
            for idx, page_rel in enumerate(page_rels):
                chunk = ordered[idx * page_size : (idx + 1) * page_size]
                page_lines = [
                    f"# Superseded override edges — page {idx + 1} of {len(page_rels)}",
                    "",
                    "> **Generated document.** Do not edit by hand; regenerate with `mi.py docs generate`.",
                    "",
                    f"[Back to superseded summary]({_cat_rel(page_rel, rel)})",
                    "",
                    f"Rows {idx * page_size + 1}–{idx * page_size + len(chunk)} of {len(ordered)} (complete).",
                    "",
                    "| " + " | ".join(headers) + " |",
                    "| " + " | ".join("---" for _ in headers) + " |",
                ]
                for ov in chunk:
                    oid = str(ov.get("id") or "")
                    earlier_m = self.migration_link(page_rel, str(ov.get("earlier_migration_id") or ""), str(ov.get("earlier_migration_id") or "")) if ov.get("earlier_migration_id") in self.meta_by_id else _md_text(ov.get("earlier_migration_id") or "—")
                    later_m = self.migration_link(page_rel, str(ov.get("later_migration_id") or ""), str(ov.get("later_migration_id") or "")) if ov.get("later_migration_id") in self.meta_by_id else _md_text(ov.get("later_migration_id") or "—")
                    row = [
                        f'<a id="override-{oid}"></a>{_md_code(oid)}',
                        _md_text(ov.get("kind")),
                        "proven" if ov.get("proven") else "possible",
                        f"{_md_code(ov.get('table') or '—')}.{_md_code(ov.get('column') or '—')}",
                        _md_text(_key_text(ov.get("key_columns"), ov.get("key_values"), ov.get("key_signature"), ov.get("scope"))),
                        f"{earlier_m} op `{_md_text(ov.get('earlier_operation_id') or '—')}` = {_md_code(_fmt_val(ov.get('earlier_value')))}",
                        f"{later_m} op `{_md_text(ov.get('later_operation_id') or '—')}` = {_md_code(_fmt_val(ov.get('later_value')))}",
                        "yes" if ov.get("intervening_read") else "no",
                        _md_text(ov.get("reason") or ""),
                    ]
                    page_lines.append("| " + " | ".join(row) + " |")
                self._write(page_rel, page_lines, "report-detail")
                lines.append(f"- [Superseded override edges page {idx + 1}]({page_rel})")
        lines.append("")
        self._write(rel, lines, "history-report")

    def _write_duplicate_report(self) -> None:
        rel = "DUPLICATE_MIGRATIONS.md"
        lines = [
            "# Duplicate migrations",
            "",
            "> **Generated document.** Distinguishes textual file duplicates (identical SHA-256) from semantic redundancy candidates and row-level duplicate inserts. Do not edit by hand; regenerate with `mi.py docs generate`.",
            "",
            f"[Catalogue](MIGRATION_CATALOGUE.md) · [Catalogue index](README.md) · [Consolidation candidates](CONSOLIDATION_CANDIDATES.md)",
            "",
            "## Textual duplicates (identical SHA-256)",
            "",
        ]
        by_sha: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for m in self.inputs.migrations:
            sha = str(m.get("sha256") or "")
            if sha:
                by_sha[sha].append(m)
        textual_groups = [items for sha, items in sorted(by_sha.items()) if len(items) > 1]
        if textual_groups:
            for items in textual_groups:
                lines.append(f"- SHA-256 `{items[0].get('sha256')}`: " + ", ".join(f"[{m.get('id')}]({self.meta_by_id[str(m.get('id'))]['report_rel']})" for m in items))
        else:
            lines.append("No two active migration files have identical SHA-256 content in the indexed corpus.")
        lines.extend(["", "## Semantic redundancy candidates (`exact_duplicate`)", ""])
        exact_dups = [c for c in self.inputs.candidates if str(c.get("type") or "") == "exact_duplicate"]
        lines.append(f"{len(exact_dups)} `exact_duplicate` consolidation candidate(s) recorded. These are candidate recommendations with blockers/proof status from consolidation audit; none is approved. Textual identity is not required for semantic duplicate candidates.")
        lines.append("")
        if exact_dups:
            headers = ["Candidate", "Status", "Proof", "Database / table", "Files", "Operations", "Blockers", "Recommendation"]
            lines.append("| " + " | ".join(headers) + " |")
            lines.append("| " + " | ".join("---" for _ in headers) + " |")
            for cand in sorted(exact_dups, key=lambda c: str(c.get("id") or "")):
                cid = str(cand.get("id") or "")
                page_rel, anchor = self.inputs.candidate_location(cand)
                blockers = list(cand.get("blockers") or [])
                blocker_text = str(len(blockers)) + (" — " + "; ".join(blockers[:3]) + (f"; +{len(blockers)-3} more (see candidate page)" if len(blockers) > 3 else "") if blockers else "")
                row = [
                    f"[{_md_text(cid)}]({page_rel}#{anchor})",
                    _md_text(cand.get("status")),
                    _md_text(cand.get("proof_status")),
                    f"{_md_code(cand.get('database') or '—')}.{_md_code(cand.get('table') or '—')}",
                    ", ".join(_md_code(f) for f in (cand.get("files") or [])),
                    ", ".join(_md_code(x) for x in (cand.get("involved_operations") or [])),
                    _md_text(blocker_text),
                    _md_text(cand.get("recommendation") or ""),
                ]
                lines.append("| " + " | ".join(row) + " |")
        else:
            lines.append("No `exact_duplicate` consolidation candidates were recorded.")
        lines.extend(["", "## Row-level duplicate insert findings", ""])
        dup_findings = [f for f in self.inputs.findings if str(f.get("category") or "") == "duplicate_insert"]
        if dup_findings:
            lines.append(f"{len(dup_findings)} `duplicate_insert` finding(s) involve record-key inserts; these are row-level findings, not proof of duplicate whole migration files. See each finding and migration report for exact keys/operations.")
            lines.append("")
            headers = ["Finding", "Severity", "Database / table", "Columns", "Involved migrations", "Explanation"]
            lines.append("| " + " | ".join(headers) + " |")
            lines.append("| " + " | ".join("---" for _ in headers) + " |")
            for f in sorted(dup_findings, key=lambda x: str(x.get("id") or "")):
                migs = ", ".join(f"[{m}]({self.meta_by_id[m]['report_rel']})" if m in self.meta_by_id else _md_text(m) for m in (f.get("involved_migrations") or []))
                row = [
                    _md_code(f.get("id")),
                    _md_text(f.get("severity")),
                    f"{_md_code(f.get('database') or '—')}.{_md_code(f.get('table') or '—')}",
                    ", ".join(_md_code(c) for c in (f.get("columns") or [])),
                    migs or "—",
                    _md_text(f.get("explanation") or ""),
                ]
                lines.append("| " + " | ".join(row) + " |")
        else:
            lines.append("No `duplicate_insert` findings were recorded.")
        lines.append("")
        self._write(rel, lines, "history-report")

    def _write_conflict_report(self) -> None:
        rel = "CONFLICTING_MIGRATIONS.md"
        lines = [
            "# Conflicting and overlapping migrations",
            "",
            "> **Generated document.** Distinguishes intentional corrections/overrides, potential conflicts/overlaps and confirmed incompatible/hazard findings from the canonical index. Do not edit by hand; regenerate with `mi.py docs generate`. Findings are static evidence labels, not runtime failures.",
            "",
            f"[Catalogue](MIGRATION_CATALOGUE.md) · [Catalogue index](README.md) · [Superseded migrations](SUPERSEDED_MIGRATIONS.md)",
            "",
            "## Summary by finding category",
            "",
        ]
        by_cat = Counter(str(f.get("category") or "unknown") for f in self.inputs.findings)
        by_sev = Counter(str(f.get("severity") or "unknown") for f in self.inputs.findings)
        lines.append("Findings by severity: " + (", ".join(f"{k}={v}" for k, v in sorted(by_sev.items())) or "none"))
        lines.append("")
        lines.append("| Category | Count | Classification |")
        lines.append("| --- | ---: | --- |")
        classes = {
            "delete_update_conflict": "confirmed incompatible/hazard",
            "duplicate_insert": "confirmed incompatible/hazard",
            "repeated_assignment": "confirmed incompatible/hazard",
            "potential_overlap": "potential conflict/overlap",
            "broad_selector_uncertain": "uncertain/broad overlap (informational; see per-migration reports)",
            "sequential_override": "intentional correction/override (see superseded report)",
            "same_value_rewrite": "same-value rewrite / correction candidate",
            "delete_reinsert": "delete/reinsert correction candidate",
            "coverage_gap": "coverage gap",
        }
        for cat, count in sorted(by_cat.items()):
            lines.append(f"| {_md_text(cat)} | {count} | {_md_text(classes.get(cat, 'unclassified finding'))} |")
        lines.extend(["", "## Intentional corrections and overrides", ""])
        lines.append(f"{len(self.inputs.overrides)} override edge(s) are recorded; see [SUPERSEDED_MIGRATIONS.md](SUPERSEDED_MIGRATIONS.md) for full exact operation/value detail. Sequential overrides and same-value rewrites are informational/correction evidence, not automatically fatal conflicts.")
        confirmed_cats = {"delete_update_conflict", "duplicate_insert", "repeated_assignment"}
        confirmed = [f for f in self.inputs.findings if str(f.get("category") or "") in confirmed_cats]
        lines.extend(["", "## Confirmed incompatible or hazard findings", ""])
        if confirmed:
            lines.append(f"{len(confirmed)} finding(s) of categories {', '.join(sorted(confirmed_cats))} are listed below (all rows, complete):")
            lines.append("")
            headers = ["Finding", "Category", "Severity", "Database / table", "Involved migrations", "Involved operations", "Explanation"]
            lines.append("| " + " | ".join(headers) + " |")
            lines.append("| " + " | ".join("---" for _ in headers) + " |")
            for f in sorted(confirmed, key=lambda x: (SEVERITY_ORDER.get(str(x.get("severity")), 9), str(x.get("category")), str(x.get("id")))):
                migs = ", ".join(f"[{m}]({self.meta_by_id[m]['report_rel']})" if m in self.meta_by_id else _md_text(m) for m in (f.get("involved_migrations") or []))
                row = [
                    _md_code(f.get("id")),
                    _md_text(f.get("category")),
                    _md_text(f.get("severity")),
                    f"{_md_code(f.get('database') or '—')}.{_md_code(f.get('table') or '—')}",
                    migs or "—",
                    ", ".join(_md_code(x) for x in (f.get("involved_operations") or [])),
                    _md_text(f.get("explanation") or ""),
                ]
                lines.append("| " + " | ".join(row) + " |")
        else:
            lines.append("No confirmed incompatible/hazard findings were recorded.")
        potential = [f for f in self.inputs.findings if str(f.get("category") or "") == "potential_overlap"]
        lines.extend(["", "## Potential conflicts / overlaps", ""])
        if potential:
            lines.append(f"{len(potential)} `potential_overlap` finding(s) are recorded; they are uncertain static overlap evidence, not confirmed incompatibilities.")
            lines.append("")
            headers = ["Finding", "Severity", "Database / table", "Involved migrations", "Explanation"]
            lines.append("| " + " | ".join(headers) + " |")
            lines.append("| " + " | ".join("---" for _ in headers) + " |")
            for f in sorted(potential, key=lambda x: str(x.get("id") or "")):
                migs = ", ".join(f"[{m}]({self.meta_by_id[m]['report_rel']})" if m in self.meta_by_id else _md_text(m) for m in (f.get("involved_migrations") or []))
                row = [
                    _md_code(f.get("id")),
                    _md_text(f.get("severity")),
                    f"{_md_code(f.get('database') or '—')}.{_md_code(f.get('table') or '—')}",
                    migs or "—",
                    _md_text(f.get("explanation") or ""),
                ]
                lines.append("| " + " | ".join(row) + " |")
        else:
            lines.append("No `potential_overlap` findings were recorded.")
        broad_count = by_cat.get("broad_selector_uncertain", 0)
        lines.extend(["", "## Broad/uncertain coverage", ""])
        if broad_count:
            lines.append(f"{broad_count} `broad_selector_uncertain` finding(s) are informational/low-severity broad-selector coverage notes. They are listed completely in each migration report's Findings section and in the canonical findings artifact; they are not expanded into a single huge table here to keep this report readable.")
        else:
            lines.append("No `broad_selector_uncertain` findings were recorded.")
        lines.append("")
        self._write(rel, lines, "history-report")

    def _write_candidates_report(self) -> None:
        rel = "CONSOLIDATION_CANDIDATES.md"
        report = self.inputs._load_json_artifact("consolidation_report.json", {})
        summary = report.get("summary") if isinstance(report, Mapping) else {}
        lines = [
            "# Consolidation candidates",
            "",
            "> **Generated document.** Read-only recommendations from the canonical consolidation audit. Do not edit by hand; regenerate with `mi.py docs generate`. No candidate is approved; actual consolidation/editing requires a digest-bound plan, fresh fail-closed eligibility, bound verification (disposable MariaDB for real repositories) and owner exact-digest approval.",
            "",
            f"[Catalogue](MIGRATION_CATALOGUE.md) · [Catalogue index](README.md) · [Superseded](SUPERSEDED_MIGRATIONS.md) · [Conflicts](CONFLICTING_MIGRATIONS.md)",
            "",
            "## Summary",
            "",
        ]
        summary_rows = [
            ["Candidates", str(len(self.inputs.candidates))],
            ["Audit report candidate_count", str(summary.get("candidates_total", "n/a")) if isinstance(summary, Mapping) else "n/a"],
            ["Report summary", _meta_text(summary) if summary else "not available"],
        ]
        lines.extend(self._table(["Metric", "Value"], summary_rows))
        by_type = Counter(str(c.get("type") or "unknown") for c in self.inputs.candidates)
        by_state = Counter(self.inputs.candidate_state_label(c) for c in self.inputs.candidates)
        by_status = Counter(str(c.get("status") or "unknown") for c in self.inputs.candidates)
        by_proof = Counter(str(c.get("proof_status") or "unknown") for c in self.inputs.candidates)
        lines.extend(["", "## Breakdown", ""])
        lines.append("- Candidate types: " + (", ".join(f"{k}={v}" for k, v in sorted(by_type.items())) or "none"))
        lines.append("- Candidate status: " + (", ".join(f"{k}={v}" for k, v in sorted(by_status.items())) or "none"))
        lines.append("- Derived state (candidate / blocked / unverified): " + (", ".join(f"{k}={v}" for k, v in sorted(by_state.items())) or "none"))
        lines.append("- Proof status: " + (", ".join(f"{k}={v}" for k, v in sorted(by_proof.items())) or "none"))
        active_plans = len(self.inputs.state_info.get("plans") or {})
        verified_plans = sum(1 for p in (self.inputs.state_info.get("plans") or {}).values() if p.get("verified"))
        lines.append(f"- Saved plan artifacts: {active_plans} (verified evidence recorded for {verified_plans}); ledger-applied candidate references: {sum(len(v) for v in self.inputs.applied_tx_by_candidate.values())}")
        lines.extend(["", "## Candidate detail pages", ""])
        if self.inputs.candidates:
            page_size = PAGE_LIMITS["candidates_report"]
            page_count = math.ceil(len(self.inputs.candidates) / page_size)
            lines.append(f"All {len(self.inputs.candidates)} candidate row(s) are listed by stable candidate ID + row order across {page_count} linked page(s) (nothing omitted; duplicate IDs are preserved as separate rows and anchored uniquely).")
            lines.append("")
            for page_num in range(1, page_count + 1):
                page_rel = f"consolidation/candidates-{page_num:03d}.md"
                lines.append(f"- [Candidate page {page_num}]({page_rel})")
        else:
            lines.append("No consolidation candidates were recorded.")
        lines.extend(["", "## Plan tooling", ""])
        lines.append("Use `mi.py consolidation show <candidate_id>`, `mi.py consolidation plan --candidate <id> --strategy ...`, `mi.py plan verify <plan_id> --profile <profile>`, and (only with owner exact-digest approval) `mi.py plan apply <plan_id> --approve-digest <digest> --actor <label>`. See " + ", ".join([
            self.manual_doc_link(rel, "consolidation.md", "consolidation"),
            self.manual_doc_link(rel, "editing.md", "editing"),
            self.manual_doc_link(rel, "deployment-safety.md", "deployment safety"),
            self.manual_doc_link(rel, "owner-runbook.md", "owner runbook"),
        ]) + ".")
        lines.append("")
        self._write(rel, lines, "history-report")
        # Candidate detail pages.
        if not self.inputs.candidates:
            return
        ordered = self.inputs.sorted_candidates()
        page_size = PAGE_LIMITS["candidates_report"]
        pages = math.ceil(len(ordered) / page_size)
        headers = ["Candidate", "Type / classification", "Status / proof / confidence", "Database / table / key / columns", "Proposed action / recommendation", "Files / migrations / operations", "Eligibility", "Blockers / risks", "Required verification", "Plan status"]
        for page_num in range(1, pages + 1):
            chunk = ordered[(page_num - 1) * page_size : page_num * page_size]
            page_rel = f"consolidation/candidates-{page_num:03d}.md"
            plines = [
                f"# Consolidation candidates — page {page_num} of {pages}",
                "",
                "> **Generated document.** Read-only candidate recommendations; not approval. Do not edit by hand; regenerate with `mi.py docs generate`.",
                "",
                f"[Back to candidate summary]({_cat_rel(page_rel, rel)})",
                "",
                f"Rows {(page_num - 1) * page_size + 1}–{(page_num - 1) * page_size + len(chunk)} of {len(ordered)} (complete).",
                "",
                "| " + " | ".join(headers) + " |",
                "| " + " | ".join("---" for _ in headers) + " |",
            ]
            for cand in chunk:
                cid = str(cand.get("id") or "")
                mig_links = []
                for mid in cand.get("migration_ids") or []:
                    meta = self.meta_by_id.get(mid)
                    if meta:
                        mig_links.append(f"[{_md_text(mid)}]({_cat_rel(page_rel, meta['report_rel'])})")
                file_bits = ", ".join(_md_code(f) for f in (cand.get("files") or [])) or "—"
                elig = cand.get("eligibility") or {}
                elig_text = "; ".join(
                    f"{p}: {'eligible' if e.get('eligible') else 'blocked'}" + (f" ({','.join(e.get('reasons') or [])})" if e.get("reasons") else "")
                    for p, e in sorted(elig.items())
                ) or "not assessed"
                blockers = list(cand.get("blockers") or [])
                risks = list(cand.get("risks") or [])
                block_text = "; ".join(blockers) if blockers else "—"
                risk_text = "; ".join(risks) if risks else "—"
                anchor = str(cand.get("_page_anchor") or f"cand-{cid}-r{int(cand.get('_row_index', 0))}")
                row = [
                    f'<a id="{anchor}"></a>{_md_code(cid)}',
                    f"{_md_text(cand.get('type'))} / {_md_text(cand.get('classification'))}",
                    f"{_md_text(cand.get('status'))} / {_md_text(cand.get('proof_status'))} / {_md_text(cand.get('confidence'))}",
                    f"{_md_code(cand.get('database') or '—')}.{_md_code(cand.get('table') or '—')}; key: {_md_text(_key_text(cand.get('key_columns'), cand.get('key_values'), None, None))}; columns: {', '.join(_md_code(c) for c in (cand.get('columns') or [])) or '—'}",
                    f"strategy={_md_text((cand.get('proposed_edit') or {}).get('strategy'))} edits={(cand.get('proposed_edit') or {}).get('edit_count')}; {_md_text(cand.get('recommendation') or '')}",
                    f"{file_bits}; migrations: {', '.join(mig_links) or '—'}; operations: {', '.join(_md_code(x) for x in (cand.get('involved_operations') or [])) or '—'}",
                    _md_text(elig_text),
                    f"blockers={len(blockers)}: {_md_text(block_text)}; risks: {_md_text(risk_text)}",
                    ", ".join(_md_text(x) for x in (cand.get("required_verification") or [])) or "—",
                    _md_text(self.inputs.plan_summary_for_candidate(cid)),
                ]
                plines.append("| " + " | ".join(row) + " |")
            self._write(page_rel, plines, "candidate-report-page")

    def _write_transaction_pages(self) -> None:
        # Assign stable page names first so reports can link to them.
        for tx_id in self.inputs.history_transactions:
            self.tx_pages[tx_id] = f"by-transaction/{_safe_tx_slug(tx_id)}.md"
        for tx_id in sorted(self.inputs.history_transactions, key=lambda t: (self.inputs._tx_first_seq(t), t)):
            tx = self.inputs.history_transactions[tx_id]
            rel = self.tx_pages[tx_id]
            lines = [
                f"# Maintenance transaction: {_md_code(tx_id)}",
                "",
                "> **Generated document.** Derived from the permanent maintenance ledger and content-addressed history. Do not edit by hand; regenerate with `mi.py docs generate`. This is a source-file maintenance record; it does not execute or claim live database rollback.",
                "",
                f"[Consolidation history](../CONSOLIDATION_HISTORY.md) · [Rollback history](../ROLLBACK_HISTORY.md) · [Migration history](../MIGRATION_HISTORY.md) · [Catalogue index](../README.md)",
                "",
                "## Identity and outcome",
                "",
            ]
            plan = self.inputs.state_info["plans"].get(tx.get("plan_id")) if isinstance(tx.get("plan_id"), str) else None
            if plan is None:
                for p in self.inputs.state_info["plans"].values():
                    if p.get("plan_digest") and p.get("plan_digest") == tx.get("plan_digest"):
                        plan = p
                        break
            rb_of = tx.get("rollback_of")
            rb_link = f"[{_md_text(rb_of)}]({_safe_tx_slug(str(rb_of))}.md)" if isinstance(rb_of, str) and rb_of in self.tx_pages else _md_text(rb_of or "—")
            id_rows = [
                ["Transaction ID", _md_code(tx_id)],
                ["Status", _md_text(tx.get("status"))],
                ["Event types", ", ".join(_md_text(e) for e in (tx.get("event_types") or []))],
                ["Plan ID", _md_code(plan.get("plan_id")) if plan else "—"],
                ["Plan kind", _md_text(plan.get("plan_kind") if plan else "—")],
                ["Plan strategy", _md_text(plan.get("strategy") if plan else "—")],
                ["Plan digest", _md_code(tx.get("plan_digest") or "—")],
                ["Actor", _md_text(tx.get("actor_label"))],
                ["Reason", _md_text(tx.get("reason") or "—")],
                ["Source head", _md_code(tx.get("source_head") or "—")],
                ["Before corpus digest", _md_code(tx.get("before_corpus_digest") or "—")],
                ["After corpus digest", _md_code(tx.get("after_corpus_digest") or "—")],
                ["Verification digest", _md_code(tx.get("verification_digest") or "—")],
                ["Approval evidence (sanitized)", _md_text(_meta_text(tx.get("approval"))) if tx.get("approval") is not None else "—"],
                ["Rollback of", rb_link],
                ["Rollback evidence", _md_text(_meta_text(tx.get("rollback_evidence"))) if tx.get("rollback_evidence") is not None else "—"],
                ["Candidate IDs", ", ".join(_md_code(c) for c in (tx.get("candidate_ids") or [])) or "—"],
                ["Original migration IDs", ", ".join(_md_code(c) for c in (tx.get("original_migration_ids") or [])) or "—"],
                ["New migration IDs", ", ".join(_md_code(c) for c in (tx.get("new_migration_ids") or [])) or "—"],
                ["Extension / order", _md_text(_meta_text(tx.get("order"))) if tx.get("order") is not None else "—"],
            ]
            lines.extend(self._table(["Field", "Value"], id_rows))
            lines.extend(["", "## Journal events", ""])
            eheaders = ["Seq", "Event ID", "Event type", "Recorded timestamp", "Actor", "Reason", "Plan digest"]
            erows = []
            for ev in tx.get("events") or []:
                if not isinstance(ev, Mapping):
                    continue
                erows.append(
                    [
                        _md_text(ev.get("seq")),
                        _md_code(ev.get("event_id") or "—"),
                        _md_text(ev.get("event_type")),
                        _md_text(ev.get("timestamp")),
                        _md_text(ev.get("actor_label")),
                        _md_text(ev.get("reason") or "—"),
                        _md_code(ev.get("plan_digest") or "—"),
                    ]
                )
            lines.extend(self._table(eheaders, erows))
            lines.extend(["", "## Affected files and preserved blobs", ""])
            before_map: dict[str, Any] = {}
            after_map: dict[str, Any] = {}
            for label, attr, target in (("before", "before_blobs", before_map), ("after", "after_blobs", after_map)):
                value = tx.get(attr)
                if isinstance(value, Mapping):
                    for path, sha in value.items():
                        if isinstance(path, str):
                            target[path] = sha
                elif isinstance(value, list):
                    for item in value:
                        if isinstance(item, Mapping) and isinstance(item.get("path"), str):
                            target[item["path"]] = item.get("sha256")
            paths = sorted(set(before_map) | set(after_map) | {str(p) for p in (tx.get("affected_paths") or [])})
            if paths:
                fheaders = ["Path", "Before SHA-256", "After SHA-256", "Before blob", "After blob", "Active source"]
                frows = []
                for path in paths:
                    before_sha = before_map.get(path)
                    after_sha = after_map.get(path)
                    def blob_link(sha: Any, label: str) -> str:
                        if not isinstance(sha, str) or not sha:
                            return "—"
                        repo_rel = f"{self.cfg.history_rel}/blobs/sha256/{sha}"
                        link = _repo_rel_link(self.cfg, rel, repo_rel)
                        if link:
                            return f"[{label} blob `{sha[:12]}…`]({link})"
                        return f"`{sha}` (blob missing)"
                    active_link = "historical path (not currently active)"
                    try:
                        active = validate_active_relpath(path, self.cfg.migrations_rel)
                    except ScopeError:
                        active = None
                    if active and (self.cfg.repo_root / active).is_file():
                        link = _repo_rel_link(self.cfg, rel, active)
                        active_link = f"[source]({link})" if link else _md_code(active)
                    frows.append(
                        [
                            _md_code(path),
                            _md_code(before_sha or "—"),
                            _md_code(after_sha or "—"),
                            blob_link(before_sha, "before"),
                            blob_link(after_sha, "after"),
                            active_link,
                        ]
                    )
                lines.extend(self._table(fheaders, frows))
                lines.append("")
                lines.append("Full preserved before/after blobs and manifests are content-addressed under the permanent history directory (`maintenance_history/blobs/sha256/` and `maintenance_history/manifests/`); the hashes above link to those immutable references by value. Missing preimage blobs are reported as missing by `mi.py history verify`/`rollback plan`.")
            else:
                lines.append("No affected paths or blob references are recorded for this transaction.")
            if tx.get("before_manifest") or tx.get("after_manifest"):
                lines.extend(["", "### Manifests", ""])
                for label, key in (("Before manifest", "before_manifest"), ("After manifest", "after_manifest")):
                    ref = tx.get(key)
                    if isinstance(ref, Mapping):
                        manifest_sha = ref.get("sha256")
                        manifest_rel = str(ref.get("path") or (f"manifests/{manifest_sha}.json" if manifest_sha else ""))
                        link = (
                            _repo_rel_link(self.cfg, rel, f"{self.cfg.history_rel}/{manifest_rel}")
                            if manifest_rel
                            else None
                        )
                        manifest_link = f"[`{_md_text(manifest_rel)}`]({link})" if link else _md_code(manifest_rel or "—")
                        lines.append(f"- **{label}:** path {manifest_link}, SHA-256 `{_md_text(ref.get('sha256') or '—')}`, corpus digest `{_md_text(ref.get('corpus_digest') or '—')}`, files={ref.get('file_count')}, bytes={ref.get('total_bytes')}")
            lines.extend(["", "## Notes and limitations", ""])
            lines.append("- This page is generated from the permanent ledger; regenerating documentation never mutates the ledger, blobs, manifests or active SQL.")
            lines.append("- Rollback is a new linked transaction; see [ROLLBACK_HISTORY.md](../ROLLBACK_HISTORY.md). Source-file rollback does not imply live database rollback.")
            if tx.get("status") != "committed":
                lines.append(f"- Transaction status is `{_md_text(tx.get('status'))}`; do not interpret this record as a successful committed source edit.")
            lines.append("")
            self._write(rel, lines, "transaction-report")

    def _write_readme(self) -> None:
        rel = "README.md"
        counts = self.inputs.manifest.get("counts") if isinstance(self.inputs.manifest.get("counts"), Mapping) else {}
        lines = [
            "# Migration catalogue",
            "",
            "> **Generated document collection.** Do not edit generated files by hand; regenerate with `python -B tools/migration_index/mi.py docs generate` and verify with `docs verify`. Ownership is tracked by [`generated_manifest.json`](generated_manifest.json). Manual guides remain in the parent `docs/database/migration-index/` directory and are never modified or deleted by this generator.",
            "",
            "## Start here",
            "",
            f"- [Master migration catalogue](MIGRATION_CATALOGUE.md) — all {counts.get('files', len(self.metas))} active migration(s) in native per-stream execution order with categories, tables, status flags, consolidation eligibility and links.",
            "- [Migration history](MIGRATION_HISTORY.md) — execution-order chronology and correction/value-lineage links.",
            "- [Superseded migrations](SUPERSEDED_MIGRATIONS.md) — full/partial supersession and exact override edges.",
            "- [Duplicate migrations](DUPLICATE_MIGRATIONS.md) — textual duplicates, semantic redundancy candidates and row-level duplicate inserts.",
            "- [Conflicting migrations](CONFLICTING_MIGRATIONS.md) — confirmed incompatible/hazard findings and potential overlaps.",
            "- [Consolidation candidates](CONSOLIDATION_CANDIDATES.md) — read-only candidate recommendations and links to plan tooling.",
            "- [Consolidation history](CONSOLIDATION_HISTORY.md) — permanent ledger transaction history and per-transaction pages.",
            "- [Rollback history](ROLLBACK_HISTORY.md) — recorded rollback transactions and source-file rollback availability notes.",
            "- Manual guides: "
            + ", ".join(
                [
                    self.manual_doc_link(rel, "usage.md", "usage"),
                    self.manual_doc_link(rel, "catalogue-runbook.md", "catalogue runbook"),
                    self.manual_doc_link(rel, "maintenance.md", "maintenance"),
                    self.manual_doc_link(rel, "testing.md", "testing"),
                    self.manual_doc_link(rel, "security-performance.md", "security/performance"),
                ]
            )
            + ".",
            "",
            "## Categories",
            "",
            "Categories may overlap; totals across categories can exceed corpus totals. Unknown tables appear under the Other report's Uncategorized tables section.",
            "",
        ]
        for cat in self.cat_order:
            lines.append(
                f"- [{self.cat_titles.get(cat, cat)}](by-category/{cat.upper()}.md) — "
                f"{len(self.category_migration_rows.get(cat, []))} migration(s), {self.category_op_counts.get(cat, 0)} effective operation(s)"
            )
        lines.extend(
            [
                "",
                "## Coverage limitations",
                "",
                "This catalogue is generated from static index analysis. It does not execute SQL or observe a live database. Unresolved/dynamic SQL, broad predicates, missing baseline key evidence and bounded insert/IN-list expansion remain limitations; see the master catalogue limitations and parent "
                + self.manual_doc_link(rel, "limitations.md", "limitations")
                + ". Runtime verification requires the separate disposable MariaDB workflow.",
                "",
                "## Navigation files",
                "",
                f"- Per-migration reports: `by-migration/<stable-id>.md` (all {len(self.metas)} indexed migrations, including migrations with unsupported or unresolved SQL).",
                "- Category operation detail pages: `by-category/<CATEGORY>.operations-*.md`.",
                "- Candidate detail pages: `consolidation/candidates-*.md`.",
                "- Transaction pages: `by-transaction/<transaction-id>.md` (present when the permanent ledger records transactions).",
                f"- Ownership and input fingerprint: [`{MANIFEST_FILENAME}`]({MANIFEST_FILENAME}).",
                "",
                "## Regenerate and verify",
                "",
                "```sh",
                "python -B tools/migration_index/mi.py build            # refreshes index + generated catalogue",
                "python -B tools/migration_index/mi.py docs generate    # regenerate from a current index/ledger",
                "python -B tools/migration_index/mi.py docs verify      # read-only freshness/ownership/link check",
                "python -B tools/migration_index/mi.py docs migration <migration-id-or-path>",
                "python -B tools/migration_index/mi.py docs category <category>",
                "python -B tools/migration_index/mi.py docs history",
                "```",
                "",
                "Generated Markdown may be deleted and regenerated; the permanent ledger and blobs remain the source of truth for transactions and rollback.",
                "",
            ]
        )
        self._write(rel, lines, "readme")


def _operation_table_fallback(op: Mapping[str, Any]) -> str:
    table = op.get("table")
    if isinstance(table, str) and table:
        return table
    return "—"


class _CategoryOpSink:
    def __init__(self, renderer: _ReportRenderer, cat: str, headers: Sequence[str]) -> None:
        self.renderer = renderer
        self.cat = cat
        self.headers = list(headers)
        self.rows: list[list[str]] = []
        self.pages: list[str] = []
        self.finished = False

    def add_row(self, row: list[str]) -> None:
        if self.finished:
            raise RuntimeError("category operation sink already finished")
        self.rows.append(row)
        if len(self.rows) >= PAGE_LIMITS["category_ops"]:
            self._flush()

    def _flush(self) -> None:
        if not self.rows:
            return
        page_num = len(self.pages) + 1
        page_rel = f"by-category/{self.cat.upper()}.operations-{page_num:03d}.md"
        title = self.renderer.cat_titles.get(self.cat, self.cat)
        lines = [
            f"# {title} operations — page {page_num}",
            "",
            "> **Generated document.** Effective operations in native execution order. Do not edit by hand; regenerate with `mi.py docs generate`.",
            "",
            f"[Back to { _md_text(title) } category report]({_cat_rel(page_rel, f'by-category/{self.cat.upper()}.md')})",
            "",
            "| " + " | ".join(self.headers) + " |",
            "| " + " | ".join("---" for _ in self.headers) + " |",
        ]
        for row in self.rows:
            lines.append("| " + " | ".join(row) + " |")
        lines.append("")
        self.renderer._write(page_rel, lines, "category-operation-page")
        self.pages.append(page_rel)
        self.rows = []

    def finish(self) -> list[str]:
        if not self.finished:
            self._flush()
            self.finished = True
        return list(self.pages)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def _stable_report_slug(mid: str) -> str:
    text = str(mid)
    excluded = ("old_migrations", "migrations_old", "archive", "archives")
    if (
        re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,180}", text)
        and ".." not in text
        and not any(token in text.lower() for token in excluded)
    ):
        return text
    return f"migration-{sha256_text(text)[:16]}"


def _safe_tx_slug(tx_id: str) -> str:
    text = str(tx_id)
    excluded = ("old_migrations", "migrations_old", "archive", "archives")
    if (
        re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,180}", text)
        and ".." not in text
        and not any(token in text.lower() for token in excluded)
    ):
        return text
    return f"transaction-{sha256_text(text)[:16]}"


def _history_csv(cfg: Config) -> None:
    """Reserved hook for future ledger export; intentionally no-op."""
    return None


def generate_docs(
    cfg: Config,
    *,
    verify_index: bool = True,
    category_map_path: Path | None = None,
) -> dict[str, Any]:
    """Generate the complete Markdown catalogue and publish it atomically."""
    cmap = load_category_map(category_map_path)
    manifest = _validate_index(cfg, verify_index=verify_index)
    index_manifest_before = _index_manifest_digest(cfg)
    inputs = _DocInputs(cfg, manifest, cmap)
    try:
        existing = cfg.repo_root / CATALOGUE_REL
        _validate_existing_catalogue_ownership(existing)
        parent = existing.parent
        parent.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=".catalogue.staging-", dir=str(parent)))
        writer = _Writer(staging)
        try:
            # Verify ledger state is unchanged from inputs before rendering.
            exists_now, sha_now, events_now = _history_digest_now(cfg)
            if exists_now != inputs.history_journal_exists or sha_now != inputs.history_sha256 or events_now != len(inputs.history_events):
                raise DocumentationError(
                    "stale_docs_input",
                    "maintenance ledger changed while preparing documentation; rerun docs generate",
                    exit_code=EXIT_STALE,
                )
            renderer = _ReportRenderer(cfg, inputs, writer, cmap)
            rendered = renderer.render_all()
            # Also generate the full candidate report pages (links were
            # reserved before per-migration/candidate pages were written).
            # _write_candidates_report already wrote them above.
            inputs_payload = _docs_inputs_payload(inputs, cmap)
            input_fingerprint = sha256_text(canonical_json(inputs_payload))
            migration_reports = {
                meta["id"]: {
                    "report": meta["report_rel"],
                    "path": meta["path"],
                    "native_id": meta["native_id"],
                    "database": meta["database"],
                    "stream": meta["stream"],
                    "order": meta["runner_order"],
                    "slug": meta["slug"],
                }
                for meta in renderer.metas
            }
            category_reports = {cat: f"by-category/{cat.upper()}.md" for cat in renderer.cat_order}
            transaction_reports = dict(renderer.tx_pages)
            history_reports = {
                "migration_history": "MIGRATION_HISTORY.md",
                "superseded": "SUPERSEDED_MIGRATIONS.md",
                "duplicates": "DUPLICATE_MIGRATIONS.md",
                "conflicts": "CONFLICTING_MIGRATIONS.md",
                "consolidation_candidates": "CONSOLIDATION_CANDIDATES.md",
                "consolidation_history": "CONSOLIDATION_HISTORY.md",
                "rollback_history": "ROLLBACK_HISTORY.md",
                "readme": "README.md",
                "catalogue": "MIGRATION_CATALOGUE.md",
            }
            manifest_obj: dict[str, Any] = {
                "schema_version": SCHEMA_VERSION,
                "generator": GENERATOR_NAME,
                "generator_version": GENERATOR_VERSION,
                "category_map_version": cmap.get("version"),
                "category_map_sha256": category_map_sha256(category_map_path),
                "input_fingerprint": input_fingerprint,
                "inputs": inputs_payload,
                "counts": {
                    "migrations": len(renderer.metas),
                    "operations": inputs.manifest.get("counts", {}).get("operations") if isinstance(inputs.manifest.get("counts"), Mapping) else None,
                    "categories": len(renderer.cat_order),
                    "transactions": len(renderer.tx_pages),
                    "generated_files": len(writer.files),
                    "migration_reports": len(migration_reports),
                },
                "migration_reports": migration_reports,
                "category_reports": category_reports,
                "transaction_reports": transaction_reports,
                "history_reports": history_reports,
                "files": {k: writer.files[k] for k in sorted(writer.files)},
            }
            manifest_bytes = (canonical_json(manifest_obj) + "\n").encode("utf-8")
            (staging / MANIFEST_FILENAME).write_bytes(manifest_bytes)
            # Recheck inputs after rendering to prevent publishing stale docs
            # if the index/ledger/state changed concurrently.
            index_manifest_after = _index_manifest_digest(cfg)
            exists_after, sha_after, events_after = _history_digest_now(cfg)
            state_after, _ = _scan_state(cfg)
            if (
                index_manifest_after != index_manifest_before
                or exists_after != inputs.history_journal_exists
                or sha_after != inputs.history_sha256
                or events_after != len(inputs.history_events)
                or state_after.get("sha256") != inputs.state_digest
            ):
                raise DocumentationError(
                    "stale_docs_input",
                    "index, ledger or plan/verification state changed during documentation generation; refusing to publish stale documents",
                    exit_code=EXIT_STALE,
                )
            _publish_catalogue(existing, staging)
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        return {
            "ok": True,
            "status": "generated",
            "docs_dir": CATALOGUE_REL,
            "manifest": f"{CATALOGUE_REL}/{MANIFEST_FILENAME}",
            "input_fingerprint": input_fingerprint,
            "counts": manifest_obj["counts"],
            "files": len(writer.files),
            "migrations": len(renderer.metas),
            "categories": len(renderer.cat_order),
            "transactions": len(renderer.tx_pages),
        }
    finally:
        inputs.close()


# ---------------------------------------------------------------------------
# Verification and generated-document queries
# ---------------------------------------------------------------------------

def _load_docs_manifest(cfg: Config) -> dict[str, Any]:
    catalogue_dir = cfg.repo_root / CATALOGUE_REL
    path = catalogue_dir / MANIFEST_FILENAME
    if not path.is_file() or path.is_symlink():
        raise DocumentationError(
            "docs_missing",
            f"generated catalogue manifest missing: {CATALOGUE_REL}/{MANIFEST_FILENAME}; run `mi.py docs generate`",
            exit_code=EXIT_STALE,
        )
    try:
        manifest = read_json(path)
    except (OSError, ValueError) as exc:
        raise DocumentationError("docs_invalid", f"generated catalogue manifest unreadable: {exc}", exit_code=EXIT_STALE) from exc
    if not isinstance(manifest, dict) or manifest.get("generator") != GENERATOR_NAME:
        raise DocumentationError("docs_invalid", "generated catalogue manifest has an unexpected format", exit_code=EXIT_STALE)
    if not isinstance(manifest.get("files"), dict):
        raise DocumentationError("docs_invalid", "generated catalogue manifest has no files map", exit_code=EXIT_STALE)
    return manifest


def _validate_generated_links(cfg: Config, catalogue_dir: Path, files: Mapping[str, Any]) -> list[str]:
    errors: list[str] = []
    link_re = re.compile(r"!?\[[^\]]*\]\(\s*(?:<([^>]*)>|([^\s)]+))(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)")
    anchor_or_heading_re = re.compile(r'<a\s+id="([^"]+)"\s*></a>|^(#{1,6})\s+(.+?)\s*$', re.MULTILINE)
    root_resolved = cfg.repo_root.resolve()
    catalogue_resolved = catalogue_dir.resolve()
    target_cache: dict[tuple[str, str], tuple[str | None, Path | None]] = {}
    anchor_cache: dict[str, set[str]] = {}

    def slugify_heading(text: str) -> str:
        value = text.strip()
        value = re.sub(r"\\", "", value)
        value = value.replace("`", "").replace("*", "")
        value = value.lower()
        value = re.sub(r"[^a-z0-9 _-]", "", value)
        return value.replace(" ", "-")

    def anchors_for(path: Path) -> set[str]:
        key = str(path)
        if key not in anchor_cache:
            try:
                text = path.read_text(encoding="utf-8-sig", errors="replace")
            except OSError:
                anchor_cache[key] = set()
            else:
                anchors: set[str] = set()
                counts: dict[str, int] = {}
                for match in anchor_or_heading_re.finditer(text):
                    explicit = match.group(1)
                    if explicit is not None:
                        anchors.add(explicit)
                        continue
                    heading = match.group(3)
                    base = slugify_heading(heading)
                    if base:
                        n = counts.get(base, 0)
                        anchors.add(base if n == 0 else f"{base}-{n}")
                        counts[base] = n + 1
                    raw_base = re.sub(r"[^a-z0-9_-]", "", heading.strip().lower().replace(" ", "-"))
                    if raw_base:
                        anchors.add(raw_base)
                anchor_cache[key] = anchors
        return anchor_cache[key]

    for rel in sorted(files):
        if not rel.endswith(".md"):
            continue
        path = catalogue_dir / rel
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        base_key = str(path.parent)
        for match in link_re.finditer(text):
            target = match.group(1) if match.group(1) is not None else match.group(2)
            if not target:
                continue
            value = target.strip()
            if value.startswith(("http://", "https://", "mailto:", "file://")):
                continue
            fragment: str | None = None
            if value.startswith("#"):
                fragment = value[1:]
                if not fragment:
                    continue
                resolved_for_anchor = path.resolve()
            else:
                if "#" in value:
                    file_part, fragment = value.split("#", 1)
                else:
                    file_part, fragment = value, None
                if not file_part:
                    continue
                cache_key = (base_key, file_part)
                if cache_key not in target_cache:
                    problem: str | None = None
                    resolved: Path | None = None
                    if file_part.startswith("/") or re.match(r"^[A-Za-z]:", file_part):
                        problem = f"absolute/path-unsafe link '{value}'"
                    elif any(part.lower() in ("old_migrations", "migrations_old", "archive", "archives") for part in Path(file_part).parts):
                        problem = f"link targets excluded directory '{value}'"
                    else:
                        candidate = (path.parent / file_part).resolve()
                        try:
                            candidate.relative_to(root_resolved)
                        except ValueError:
                            problem = f"link escapes repository '{value}'"
                        else:
                            if not candidate.exists():
                                problem = f"broken relative link '{value}'"
                            else:
                                resolved = candidate
                    target_cache[cache_key] = (problem, resolved)
                problem, resolved_for_anchor = target_cache[cache_key]
                if problem:
                    errors.append(f"{rel}: {problem}")
                    continue
                assert resolved_for_anchor is not None
            if fragment:
                try:
                    within_catalogue = resolved_for_anchor.is_relative_to(catalogue_resolved)
                except AttributeError:  # pragma: no cover - Python <3.9 fallback
                    try:
                        resolved_for_anchor.relative_to(catalogue_resolved)
                        within_catalogue = True
                    except ValueError:
                        within_catalogue = False
                if within_catalogue and resolved_for_anchor.suffix == ".md" and resolved_for_anchor.is_file():
                    anchors = anchors_for(resolved_for_anchor)
                    if fragment not in anchors:
                        errors.append(f"{rel}: missing anchor '#{fragment}' in {resolved_for_anchor.name}")
    return errors
def verify_docs(cfg: Config, *, category_map_path: Path | None = None) -> dict[str, Any]:
    """Read-only verification of generated documentation freshness and integrity."""
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    def add(code: str, message: str, **extra: Any) -> None:
        errors.append({"code": code, "message": message, **extra})

    from . import storage

    try:
        index_result = storage.check_index(cfg)
        if not isinstance(index_result, Mapping) or not index_result.get("ok"):
            add("stale_index", "canonical index is missing, stale or invalid; run `mi.py build` then `mi.py docs generate`", details=(index_result.get("errors") if isinstance(index_result, Mapping) else None))
            return {"ok": False, "status": "failed", "errors": errors, "warnings": warnings}
        manifest = _validate_index(cfg, verify_index=False)
    except DocumentationError as exc:
        add(exc.code, exc.message, details=exc.details)
        return {"ok": False, "status": "failed", "errors": errors, "warnings": warnings}
    except Exception as exc:
        add("index_check_failed", f"cannot validate canonical index: {exc}")
        return {"ok": False, "status": "failed", "errors": errors, "warnings": warnings}
    try:
        cmap = load_category_map(category_map_path)
        docs_manifest = _load_docs_manifest(cfg)
    except DocumentationError as exc:
        add(exc.code, exc.message, details=exc.details)
        return {"ok": False, "status": "failed", "errors": errors, "warnings": warnings}
    except Exception as exc:
        add("docs_invalid", f"cannot load generated catalogue metadata: {exc}")
        return {"ok": False, "status": "failed", "errors": errors, "warnings": warnings}
    try:
        inputs = _DocInputs(cfg, manifest, cmap, lightweight=True)
    except DocumentationError as exc:
        add(exc.code, exc.message, details=exc.details)
        return {"ok": False, "status": "failed", "errors": errors, "warnings": warnings}
    except Exception as exc:
        add("docs_input_failed", f"cannot load canonical inputs/ledger: {exc}")
        return {"ok": False, "status": "failed", "errors": errors, "warnings": warnings}
    try:
        expected_payload = _docs_inputs_payload(inputs, cmap)
        expected_fp = sha256_text(canonical_json(expected_payload))
        if docs_manifest.get("input_fingerprint") != expected_fp:
            add(
                "stale_docs",
                "generated documentation input fingerprint does not match the current index/ledger/state/category map; run `mi.py docs generate`",
                expected=expected_fp,
                actual=docs_manifest.get("input_fingerprint"),
            )
        if docs_manifest.get("inputs") != expected_payload:
            add("stale_docs_inputs", "generated documentation inputs do not match current index/ledger/state")
        catalogue_dir = cfg.repo_root / CATALOGUE_REL
        files = docs_manifest.get("files") if isinstance(docs_manifest.get("files"), Mapping) else {}
        if not files:
            add("docs_invalid", "generated manifest lists no files")
        for rel, meta in sorted(files.items()):
            if not isinstance(meta, Mapping):
                add("docs_invalid", f"manifest entry for {rel} is malformed")
                continue
            if not isinstance(rel, str) or rel == MANIFEST_FILENAME or rel.startswith("/") or ".." in rel.split("/"):
                add("docs_invalid", f"manifest contains unsafe path {rel!r}")
                continue
            path = catalogue_dir / rel
            if path.is_symlink() or not path.is_file():
                add("missing_generated_doc", f"generated file missing: {rel}")
                continue
            try:
                data = path.read_bytes()
            except OSError as exc:
                add("missing_generated_doc", f"cannot read generated file {rel}: {exc}")
                continue
            if sha256_bytes(data) != meta.get("sha256") or len(data) != meta.get("bytes"):
                add("modified_generated_doc", f"generated file hash/size mismatch: {rel}")
        # Ownership: detect unexpected files.
        if catalogue_dir.is_dir():
            for path in sorted(catalogue_dir.rglob("*"), key=lambda p: p.as_posix()):
                if not (path.is_file() or path.is_symlink()):
                    continue
                rel = path.relative_to(catalogue_dir).as_posix()
                if rel == MANIFEST_FILENAME:
                    continue
                if path.is_symlink():
                    add("unexpected_generated_doc", f"unexpected symlink in generated catalogue: {rel}")
                elif rel not in files:
                    add("unexpected_generated_doc", f"unexpected/unowned file in generated catalogue: {rel}")
        # Reconciliation with current index.
        migration_reports = docs_manifest.get("migration_reports") if isinstance(docs_manifest.get("migration_reports"), Mapping) else {}
        current_ids = {str(m.get("id")) for m in inputs.migrations}
        if set(migration_reports) != current_ids:
            missing = sorted(current_ids - set(migration_reports))
            extra = sorted(set(migration_reports) - current_ids)
            add(
                "catalogue_migration_mismatch",
                "per-migration report set does not reconcile with the active index",
                missing=missing[:20],
                extra=extra[:20],
            )
        for mid, info in sorted(migration_reports.items()):
            if not isinstance(info, Mapping):
                add("docs_invalid", f"migration report entry malformed for {mid}")
                continue
            rel = info.get("report")
            if not isinstance(rel, str) or rel not in files:
                add("missing_migration_report", f"migration report missing from manifest/files: {mid} -> {rel}")
            elif not (catalogue_dir / rel).is_file():
                add("missing_migration_report", f"migration report file missing: {rel}")
            current = inputs.by_id.get(mid)
            if current and str(info.get("path") or "") != str(current.get("path") or ""):
                add("catalogue_migration_mismatch", f"migration path mismatch for {mid}")
        categories = docs_manifest.get("category_reports") if isinstance(docs_manifest.get("category_reports"), Mapping) else {}
        expected_cats = set(category_ids(cmap))
        if set(categories) != expected_cats:
            add("category_report_mismatch", "category report set does not match versioned category map")
        for cat, rel in sorted(categories.items()):
            if not isinstance(rel, str) or rel not in files or not (catalogue_dir / rel).is_file():
                add("missing_category_report", f"category report missing: {cat} -> {rel}")
        history_reports = docs_manifest.get("history_reports") if isinstance(docs_manifest.get("history_reports"), Mapping) else {}
        expected_history = {
            "migration_history",
            "superseded",
            "duplicates",
            "conflicts",
            "consolidation_candidates",
            "consolidation_history",
            "rollback_history",
            "readme",
            "catalogue",
        }
        if not expected_history.issubset(history_reports):
            add("missing_history_report", f"history report map missing keys: {sorted(expected_history - set(history_reports))}")
        for key, rel in sorted(history_reports.items()):
            if not isinstance(rel, str) or rel not in files or not (catalogue_dir / rel).is_file():
                add("missing_history_report", f"report missing: {key} -> {rel}")
        tx_reports = docs_manifest.get("transaction_reports") if isinstance(docs_manifest.get("transaction_reports"), Mapping) else {}
        if set(tx_reports) != set(inputs.history_transactions):
            add(
                "transaction_report_mismatch",
                "transaction report set does not match the permanent ledger transactions",
                missing=sorted(set(inputs.history_transactions) - set(tx_reports))[:20],
                extra=sorted(set(tx_reports) - set(inputs.history_transactions))[:20],
            )
        for tx_id, rel in sorted(tx_reports.items()):
            if not isinstance(rel, str) or rel not in files or not (catalogue_dir / rel).is_file():
                add("missing_transaction_report", f"transaction report missing: {tx_id} -> {rel}")
        # Required generated layout files.
        for required in (
            "README.md",
            "MIGRATION_CATALOGUE.md",
            "MIGRATION_HISTORY.md",
            "SUPERSEDED_MIGRATIONS.md",
            "DUPLICATE_MIGRATIONS.md",
            "CONFLICTING_MIGRATIONS.md",
            "CONSOLIDATION_CANDIDATES.md",
            "CONSOLIDATION_HISTORY.md",
            "ROLLBACK_HISTORY.md",
        ):
            if required not in files:
                add("missing_generated_doc", f"required generated file not listed: {required}")
        # Link checks only when basic inventory is intact enough; check all anyway.
        try:
            for msg in _validate_generated_links(cfg, catalogue_dir, files):
                add("broken_generated_link", msg)
        except Exception as exc:
            add("link_check_failed", f"generated link check failed: {exc}")
        ok = not errors
        return {
            "ok": ok,
            "status": "ok" if ok else "failed",
            "docs_dir": CATALOGUE_REL,
            "manifest": f"{CATALOGUE_REL}/{MANIFEST_FILENAME}",
            "input_fingerprint": expected_fp,
            "errors": errors,
            "warnings": warnings,
            "counts": {
                "files": len(files),
                "migrations": len(migration_reports),
                "categories": len(categories),
                "transactions": len(tx_reports),
            },
        }
    finally:
        inputs.close()


def _read_generated_doc(cfg: Config, manifest: Mapping[str, Any], rel: str) -> tuple[str, str]:
    rel = _validate_generated_relpath(rel)
    files = manifest.get("files") if isinstance(manifest.get("files"), Mapping) else {}
    if rel not in files:
        raise DocumentationError("docs_invalid", f"generated file is not owned by manifest: {rel}", exit_code=EXIT_STALE)
    path = cfg.repo_root / CATALOGUE_REL / rel
    if path.is_symlink() or not path.is_file():
        raise DocumentationError("docs_missing", f"generated file missing: {rel}; run `mi.py docs generate`", exit_code=EXIT_STALE)
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise DocumentationError("docs_missing", f"cannot read generated file {rel}: {exc}", exit_code=EXIT_STALE) from exc
    meta = files[rel]
    if not isinstance(meta, Mapping) or sha256_bytes(data) != meta.get("sha256"):
        raise DocumentationError("docs_modified", f"generated file differs from manifest: {rel}; run `mi.py docs verify`", exit_code=EXIT_STALE)
    return rel, data.decode("utf-8")


def query_docs_migration(cfg: Config, query: str) -> dict[str, Any]:
    manifest = _load_docs_manifest(cfg)
    text = str(query or "").strip()
    if not text:
        raise DocumentationError("invalid_argument", "migration id or path must not be empty")
    if "\x00" in text or ".." in text.replace("\\", "/").split("/") or text.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", text):
        raise DocumentationError("invalid_argument", f"invalid migration identifier: {query!r}")
    reports = manifest.get("migration_reports") if isinstance(manifest.get("migration_reports"), Mapping) else {}
    normalized = text.replace("\\", "/").strip()
    if normalized.startswith("./"):
        normalized = normalized[2:]
    matches: list[tuple[str, Mapping[str, Any]]] = []
    for mid, info in reports.items():
        if not isinstance(info, Mapping):
            continue
        candidates = {
            str(mid),
            str(info.get("path") or ""),
            str(info.get("native_id") or ""),
            Path(str(info.get("path") or "")).name,
            str(info.get("report") or ""),
            Path(str(info.get("report") or "")).name,
            str(info.get("slug") or ""),
        }
        if normalized in candidates:
            matches.append((str(mid), info))
    if not matches:
        # Check native IDs that may be ambiguous across streams.
        native_matches = [
            (str(mid), info)
            for mid, info in reports.items()
            if isinstance(info, Mapping) and str(info.get("native_id") or "") == normalized
        ]
        matches = native_matches
    unique = {mid: info for mid, info in matches}
    if not unique:
        raise DocumentationError("unknown_migration", f"unknown migration identifier: {query!r}; use a stable index id (<native_id>_<database>), SQL relative path, or filename", exit_code=EXIT_INVALID)
    if len(unique) > 1:
        choices = "; ".join(f"{mid} -> {info.get('path')}" for mid, info in sorted(unique.items()))
        raise DocumentationError(
            "ambiguous_migration",
            f"migration identifier {query!r} is ambiguous across streams; choose one: {choices}",
            exit_code=EXIT_INVALID,
            details={"matches": [{"id": mid, "path": info.get("path"), "report": info.get("report")} for mid, info in sorted(unique.items())]},
        )
    mid, info = next(iter(unique.items()))
    rel = str(info.get("report") or "")
    rel, content = _read_generated_doc(cfg, manifest, rel)
    return {
        "migration_id": mid,
        "native_id": info.get("native_id"),
        "path": info.get("path"),
        "database": info.get("database"),
        "stream": info.get("stream"),
        "order": info.get("order"),
        "report": f"{CATALOGUE_REL}/{rel}",
        "report_relative": rel,
        "sha256": (manifest.get("files") or {}).get(rel, {}).get("sha256"),
        "markdown": content,
    }


def query_docs_category(cfg: Config, category: str) -> dict[str, Any]:
    manifest = _load_docs_manifest(cfg)
    cmap = load_category_map()
    titles = category_titles(cmap)
    text = str(category or "").strip()
    if not text:
        raise DocumentationError("invalid_argument", "category must not be empty")
    lower = text.lower()
    match = None
    for cid in category_ids(cmap):
        if lower in (cid, titles.get(cid, "").lower(), f"{cid}.md"):
            match = cid
            break
    if match is None:
        raise DocumentationError(
            "unknown_category",
            f"unknown category: {category!r}; valid categories: {', '.join(category_ids(cmap))}",
            exit_code=EXIT_INVALID,
        )
    reports = manifest.get("category_reports") if isinstance(manifest.get("category_reports"), Mapping) else {}
    rel = reports.get(match)
    if not isinstance(rel, str):
        raise DocumentationError("missing_category_report", f"category report missing for {match}; run `mi.py docs generate`", exit_code=EXIT_STALE)
    rel, content = _read_generated_doc(cfg, manifest, rel)
    return {
        "category": match,
        "title": titles.get(match, match),
        "report": f"{CATALOGUE_REL}/{rel}",
        "report_relative": rel,
        "sha256": (manifest.get("files") or {}).get(rel, {}).get("sha256"),
        "markdown": content,
    }


def query_docs_history(cfg: Config) -> dict[str, Any]:
    manifest = _load_docs_manifest(cfg)
    reports = manifest.get("history_reports") if isinstance(manifest.get("history_reports"), Mapping) else {}
    tx_reports = manifest.get("transaction_reports") if isinstance(manifest.get("transaction_reports"), Mapping) else {}
    paths = {key: f"{CATALOGUE_REL}/{rel}" for key, rel in sorted(reports.items()) if isinstance(rel, str)}
    for key in (
        "migration_history",
        "consolidation_history",
        "rollback_history",
        "superseded",
        "duplicates",
        "conflicts",
        "consolidation_candidates",
        "catalogue",
        "readme",
    ):
        if key not in paths:
            raise DocumentationError("missing_history_report", f"generated history report missing: {key}; run `mi.py docs generate`", exit_code=EXIT_STALE)
    # Ensure the three primary history documents are readable and intact.
    excerpts: dict[str, str] = {}
    for key in ("migration_history", "consolidation_history", "rollback_history"):
        rel, content = _read_generated_doc(cfg, manifest, paths[key][len(CATALOGUE_REL) + 1 :])
        excerpts[key] = content[:4000]
    return {
        "docs_dir": CATALOGUE_REL,
        "reports": paths,
        "transactions": {tx: f"{CATALOGUE_REL}/{rel}" for tx, rel in sorted(tx_reports.items())},
        "transaction_count": len(tx_reports),
        "excerpts": excerpts,
    }
