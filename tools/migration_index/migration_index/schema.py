"""DDL schema catalog, per-database schema state and key/selector refinement.

This module parses baseline schema dumps and migration DDL into a canonical
catalog keyed by database, then evolves that catalog in native migration order
while attaching schema key evidence to DML operations.

Identifier lookup policy
------------------------
Identifiers are preserved with the spelling in which they were declared (or
written in a DML selector).  Lookup first tries an exact match; when there is
no exact match it accepts an unambiguous case-insensitive match.  An ambiguous
case-insensitive match is treated as unresolved rather than guessing.  Schema
keys (primary/unique) are always ordered according to the schema declaration;
selector ``key_columns`` use the declared schema spelling and ``key_values``
are ordered to match.  Original raw predicate spelling remains in ``raw`` and
in the diagnostic/evidence fields.

Baseline extraction never indexes data rows.  The world baseline is read as a
read-only tar stream (``tar -xOf``) and only CREATE TABLE blocks are retained.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
import glob as globlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
from typing import Any, Iterable

from . import SCHEMA_VERSION
from .config import Config
from .sqlsplit import split_native
from .util import canonical_json, is_within, read_json, sha256_text, write_json_atomic

DATABASES = ("world", "characters", "logon", "logs")
DEFAULT_MAX_IN_VALUES = 256
DEFAULT_MAX_INSERT_ROWS = 256

_DDL_KINDS = frozenset(
    {"create_table", "alter_table", "drop_table", "truncate", "create_index", "drop_index"}
)
_DML_SELECTOR_KINDS = frozenset({"update", "delete", "insert", "insert_select", "replace"})


# ---------------------------------------------------------------------------
# Small identifier/value helpers
# ---------------------------------------------------------------------------


@dataclass
class _Tok:
    kind: str  # ident | word | number | string | punct
    value: str
    raw: str


def _clean_identifier(raw: Any) -> str:
    if raw is None:
        return ""
    text = str(raw).strip()
    if len(text) >= 2 and text[0] == "`" and text[-1] == "`":
        text = text[1:-1].replace("``", "`")
    return text


def _norm_database(database: Any) -> str:
    if database is None:
        return ""
    return _clean_identifier(database).strip().lower()


def _split_qualified_ident(raw: Any) -> list[str]:
    """Split a (possibly backticked) qualified identifier ``db.table``."""
    if raw is None:
        return []
    text = str(raw).strip()
    parts: list[str] = []
    cur: list[str] = []
    i = 0
    in_bt = False
    while i < len(text):
        ch = text[i]
        if ch == "`":
            if in_bt and i + 1 < len(text) and text[i + 1] == "`":
                cur.append("`")
                i += 2
                continue
            in_bt = not in_bt
            i += 1
            continue
        if ch == "." and not in_bt:
            piece = "".join(cur).strip()
            if piece:
                parts.append(piece)
            cur = []
            i += 1
            continue
        cur.append(ch)
        i += 1
    piece = "".join(cur).strip()
    if piece:
        parts.append(piece)
    return parts


def _unbacktick_table(raw: Any) -> str:
    parts = _split_qualified_ident(raw)
    if not parts:
        return ""
    return parts[-1]


# ---------------------------------------------------------------------------
# SQL tokenizer (comments, strings, backticks, multi-character operators)
# ---------------------------------------------------------------------------


def _decode_string_body(text: str, start: int) -> tuple[str, str, int]:
    """Decode a MariaDB single/double quoted string starting at ``start``."""
    quote = text[start]
    i = start + 1
    n = len(text)
    out: list[str] = []
    escapes = {
        "0": "\0",
        "'": "'",
        '"': '"',
        "b": "\b",
        "n": "\n",
        "r": "\r",
        "t": "\t",
        "Z": "\x1a",
        "\\": "\\",
    }
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            esc = text[i + 1]
            out.append(escapes.get(esc, esc))
            i += 2
            continue
        if ch == quote:
            if i + 1 < n and text[i + 1] == quote:
                out.append(quote)
                i += 2
                continue
            i += 1
            break
        out.append(ch)
        i += 1
    return "".join(out), text[start:i], i


def _tokenize(text: str) -> list[_Tok]:
    toks: list[_Tok] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if ch.isspace():
            i += 1
            continue
        if ch == "-" and nxt == "-" and (i + 2 >= n or text[i + 2] in (" ", "\t", "\r", "\n")):
            j = text.find("\n", i + 2)
            i = n if j == -1 else j + 1
            continue
        if ch == "#":
            j = text.find("\n", i + 1)
            i = n if j == -1 else j + 1
            continue
        if ch == "/" and nxt == "*":
            j = text.find("*/", i + 2)
            i = n if j == -1 else j + 2
            continue
        if ch in ("'", '"'):
            value, raw, i = _decode_string_body(text, i)
            toks.append(_Tok("string", value, raw))
            continue
        if ch == "`":
            start = i
            i += 1
            out: list[str] = []
            while i < n:
                if text[i] == "`":
                    if i + 1 < n and text[i + 1] == "`":
                        out.append("`")
                        i += 2
                        continue
                    i += 1
                    break
                out.append(text[i])
                i += 1
            raw = text[start:i]
            toks.append(_Tok("ident", "".join(out), raw))
            continue
        if ch in ("b", "B", "x", "X") and nxt in ("'", '"'):
            prefix = ch
            value, raw_body, i = _decode_string_body(text, i + 1)
            toks.append(_Tok("string", value, prefix + raw_body))
            continue
        if ch.isalpha() or ch in ("_", "$") or ord(ch) > 127:
            start = i
            i += 1
            while i < n and (text[i].isalnum() or text[i] in ("_", "$") or ord(text[i]) > 127):
                i += 1
            raw = text[start:i]
            toks.append(_Tok("word", raw, raw))
            continue
        if ch.isdigit() or (ch == "." and nxt.isdigit()):
            start = i
            if ch == "0" and nxt in ("x", "X", "b", "B"):
                i += 2
                while i < n and (text[i].isalnum() or text[i] == "_"):
                    i += 1
            else:
                i += 1
                while i < n and (text[i].isalnum() or text[i] in (".", "_")):
                    i += 1
                if i < n and text[i] in ("e", "E"):
                    j = i + 1
                    if j < n and text[j] in ("+", "-"):
                        j += 1
                    if j < n and text[j].isdigit():
                        i = j
                        while i < n and text[i].isdigit():
                            i += 1
            raw = text[start:i]
            toks.append(_Tok("number", raw, raw))
            continue
        three = text[i : i + 3]
        if three in ("<=>",):
            toks.append(_Tok("punct", three, three))
            i += 3
            continue
        two = text[i : i + 2]
        if two in ("<=", ">=", "<>", "!=", "||", "&&", ":=", "->"):
            toks.append(_Tok("punct", two, two))
            i += 2
            continue
        toks.append(_Tok("punct", ch, ch))
        i += 1
    return toks


def _is_kw(tok: _Tok | None, *words: str) -> bool:
    if tok is None or tok.kind != "word":
        return False
    return tok.value.upper() in words


def _render_tokens(tokens: list[_Tok]) -> str:
    out = ""
    for i, tok in enumerate(tokens):
        raw = tok.raw
        if i == 0:
            out = raw
            continue
        prev = tokens[i - 1].raw
        if raw in (",", ")", "(", ".") or prev in ("(", ".", ",", "-", "+"):
            out += raw
        else:
            out += " " + raw
    return out


# ---------------------------------------------------------------------------
# CREATE TABLE parser
# ---------------------------------------------------------------------------

_ATTR_KEYWORDS = frozenset(
    {
        "NOT",
        "NULL",
        "DEFAULT",
        "AUTO_INCREMENT",
        "PRIMARY",
        "UNIQUE",
        "COMMENT",
        "COLLATE",
        "CHARACTER",
        "CHARSET",
        "GENERATED",
        "AS",
        "ON",
        "REFERENCES",
        "CHECK",
        "INVISIBLE",
        "VISIBLE",
        "COLUMN_FORMAT",
        "STORAGE",
        "SRID",
        "CONSTRAINT",
    }
)


def _is_attr_start(tokens: list[_Tok], i: int) -> bool:
    tok = tokens[i]
    if tok.kind != "word":
        return False
    up = tok.value.upper()
    if up not in _ATTR_KEYWORDS:
        return False
    if up == "CHARACTER":
        nxt = tokens[i + 1] if i + 1 < len(tokens) else None
        return _is_kw(nxt, "SET")
    return True


def _matching_paren(tokens: list[_Tok], open_idx: int) -> int | None:
    if open_idx >= len(tokens) or tokens[open_idx].raw != "(":
        return None
    depth = 0
    for k in range(open_idx, len(tokens)):
        raw = tokens[k].raw
        if raw == "(":
            depth += 1
        elif raw == ")":
            depth -= 1
            if depth == 0:
                return k
    return None


def _split_top_level(tokens: list[_Tok], sep: str = ",") -> list[list[_Tok]]:
    parts: list[list[_Tok]] = []
    cur: list[_Tok] = []
    depth = 0
    for tok in tokens:
        raw = tok.raw
        if raw == "(":
            depth += 1
        elif raw == ")":
            depth = max(0, depth - 1)
        if raw == sep and depth == 0:
            if cur:
                parts.append(cur)
            cur = []
            continue
        cur.append(tok)
    if cur:
        parts.append(cur)
    return parts


def _consume_expr(tokens: list[_Tok], i: int) -> tuple[list[_Tok], int]:
    start = i
    if i < len(tokens) and tokens[i].raw in ("+", "-"):
        i += 1
    if i >= len(tokens):
        return tokens[start:i], i
    tok = tokens[i]
    if tok.raw == "(":
        close = _matching_paren(tokens, i)
        i = len(tokens) if close is None else close + 1
        return tokens[start:i], i
    i += 1
    if i < len(tokens) and tokens[i].raw == "(":
        close = _matching_paren(tokens, i)
        i = len(tokens) if close is None else close + 1
    return tokens[start:i], i


def _parse_ident_token(tokens: list[_Tok], i: int) -> tuple[str | None, int]:
    if i >= len(tokens):
        return None, i
    tok = tokens[i]
    if tok.kind in ("ident", "word"):
        return tok.value, i + 1
    return None, i


def _parse_qualified_name(tokens: list[_Tok], i: int) -> tuple[list[str], int]:
    parts: list[str] = []
    name, i = _parse_ident_token(tokens, i)
    if name is None:
        return parts, i
    parts.append(name)
    while i + 1 < len(tokens) and tokens[i].raw == ".":
        nxt_name, j = _parse_ident_token(tokens, i + 1)
        if nxt_name is None:
            break
        parts.append(nxt_name)
        i = j
    return parts, i


def _parse_column_ref(tokens: list[_Tok], i: int) -> tuple[str | None, int]:
    parts: list[str] = []
    name, i = _parse_ident_token(tokens, i)
    if name is None:
        return None, i
    parts.append(name)
    while i + 1 < len(tokens) and tokens[i].raw == ".":
        nxt_name, j = _parse_ident_token(tokens, i + 1)
        if nxt_name is None:
            break
        parts.append(nxt_name)
        i = j
    return (parts[-1] if parts else None), i


def _parse_column_list(tokens: list[_Tok], i: int) -> tuple[list[str], int]:
    cols: list[str] = []
    if i >= len(tokens) or tokens[i].raw != "(":
        return cols, i
    close = _matching_paren(tokens, i)
    if close is None:
        return cols, len(tokens)
    inner = tokens[i + 1 : close]
    for part in _split_top_level(inner):
        if not part:
            continue
        col, _ = _parse_column_ref(part, 0)
        if col:
            cols.append(col)
    return cols, close + 1


def _parse_index_columns(tokens: list[_Tok], i: int) -> tuple[list[str], int]:
    """Find the first top-level column list ``(...)`` at/after i."""
    while i < len(tokens):
        if tokens[i].raw == "(":
            return _parse_column_list(tokens, i)
        i += 1
    return [], i


def _canonicalize_col_ref(columns: list[str], raw_col: str) -> str | None:
    if raw_col in columns:
        return raw_col
    low = raw_col.lower()
    matches = [c for c in columns if c.lower() == low]
    if len(matches) == 1:
        return matches[0]
    return None


def _canonicalize_refs(columns: list[str], refs: list[str]) -> tuple[list[str], list[str]]:
    out: list[str] = []
    unknown: list[str] = []
    for ref in refs:
        canon = _canonicalize_col_ref(columns, ref)
        if canon is None:
            unknown.append(ref)
            out.append(ref)
        else:
            out.append(canon)
    return out, unknown


def _normalize_column(col: Any) -> dict[str, Any] | None:
    if not isinstance(col, dict):
        return None
    raw_name = (
        col.get("name")
        if col.get("name") is not None
        else col.get("column")
        if col.get("column") is not None
        else col.get("column_name")
    )
    name = _clean_identifier(raw_name)
    if not name:
        return None
    col_type = col.get("type")
    if col_type is None:
        col_type = col.get("data_type")
    type_text = re.sub(r"\s+", " ", str(col_type).strip()) if col_type is not None else ""
    nullable = col.get("nullable")
    if nullable is None:
        if "null" in col:
            nullable = bool(col.get("null"))
        elif "not_null" in col:
            nullable = not bool(col.get("not_null"))
        else:
            nullable = True
    default = col.get("default")
    if isinstance(default, dict):
        if default.get("raw") is not None:
            default = default.get("raw")
        elif default.get("value") is not None:
            default = default.get("value")
        else:
            default = None
    elif default is not None and not isinstance(default, str):
        default = str(default)
    auto = col.get("auto_increment")
    if auto is None:
        auto = col.get("autoincrement", False)
    return {
        "name": name,
        "type": type_text,
        "nullable": bool(nullable),
        "default": default,
        "auto_increment": bool(auto),
    }


def _normalize_columns(raw_columns: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    columns: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []
    if not isinstance(raw_columns, list):
        if raw_columns is not None:
            diagnostics.append(
                {
                    "code": "invalid_columns_definition",
                    "severity": "warning",
                    "message": "column definition is not a list",
                }
            )
        return columns, diagnostics
    for item in raw_columns:
        col = _normalize_column(item)
        if col is None:
            diagnostics.append(
                {
                    "code": "invalid_column_definition",
                    "severity": "warning",
                    "message": "column definition is missing a name",
                }
            )
            continue
        columns.append(col)
    return columns, diagnostics


def _normalize_columns_list(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        parts = _split_qualified_ident(raw) if "," not in raw else [p.strip() for p in raw.split(",")]
        return [_clean_identifier(p) for p in parts if _clean_identifier(p)]
    if not isinstance(raw, (list, tuple)):
        return []
    result: list[str] = []
    for item in raw:
        if isinstance(item, dict):
            val = (
                item.get("name")
                if item.get("name") is not None
                else item.get("column")
                if item.get("column") is not None
                else item.get("col")
            )
            cleaned = _clean_identifier(val)
        else:
            cleaned = _clean_identifier(item)
        if cleaned:
            result.append(cleaned)
    return result


def _normalize_index_entries(raw: Any) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    if raw is None:
        return result
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        return result
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        cols = _normalize_columns_list(
            entry.get("columns")
            if entry.get("columns") is not None
            else entry.get("cols")
            if entry.get("cols") is not None
            else entry.get("key_columns")
        )
        if not cols:
            continue
        name = entry.get("name")
        if name is None:
            name = entry.get("index_name")
        if name is None:
            name = entry.get("key_name")
        name = _clean_identifier(name) if name is not None else None
        result.append({"name": name if name else None, "columns": cols})
    return result


def _normalize_foreign_keys(raw: Any) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    if raw is None:
        return result
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        return result
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        cols = _normalize_columns_list(
            entry.get("columns") if entry.get("columns") is not None else entry.get("cols")
        )
        ref_table_raw = entry.get("ref_table")
        if ref_table_raw is None:
            ref_table_raw = entry.get("referenced_table")
        ref_table = _unbacktick_table(ref_table_raw) if ref_table_raw is not None else None
        ref_cols = _normalize_columns_list(
            entry.get("ref_columns")
            if entry.get("ref_columns") is not None
            else entry.get("referenced_columns")
        )
        name = entry.get("name")
        if name is None:
            name = entry.get("constraint")
        if name is None:
            name = entry.get("constraint_name")
        name = _clean_identifier(name) if name is not None else None
        result.append(
            {
                "name": name if name else None,
                "columns": cols,
                "ref_table": ref_table,
                "ref_columns": ref_cols,
            }
        )
    return result


def _normalize_table_definition(
    name: str,
    create_def: dict[str, Any],
    *,
    source: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    diagnostics: list[dict[str, Any]] = []
    columns, col_diags = _normalize_columns(create_def.get("columns"))
    diagnostics.extend(col_diags)
    col_names = [c["name"] for c in columns]

    raw_pk = _normalize_columns_list(
        create_def.get("primary_key")
        if create_def.get("primary_key") is not None
        else create_def.get("primary")
    )
    primary_key, unknown = _canonicalize_refs(col_names, raw_pk)
    for col in unknown:
        diagnostics.append(
            {
                "code": "unknown_primary_key_column",
                "severity": "warning",
                "message": f"primary key references unknown column {col!r} in table {name!r}",
            }
        )

    unique_keys: list[dict[str, Any]] = []
    for entry in _normalize_index_entries(create_def.get("unique_keys")):
        cols, unknown = _canonicalize_refs(col_names, entry["columns"])
        for col in unknown:
            diagnostics.append(
                {
                    "code": "unknown_unique_key_column",
                    "severity": "warning",
                    "message": f"unique key references unknown column {col!r} in table {name!r}",
                }
            )
        key_name = entry.get("name")
        if not key_name and cols:
            key_name = cols[0]
        unique_keys.append({"name": key_name, "columns": cols})

    keys: list[dict[str, Any]] = []
    for entry in _normalize_index_entries(create_def.get("keys")):
        cols, unknown = _canonicalize_refs(col_names, entry["columns"])
        for col in unknown:
            diagnostics.append(
                {
                    "code": "unknown_key_column",
                    "severity": "warning",
                    "message": f"index references unknown column {col!r} in table {name!r}",
                }
            )
        key_name = entry.get("name")
        if not key_name and cols:
            key_name = cols[0]
        keys.append({"name": key_name, "columns": cols})

    foreign_keys: list[dict[str, Any]] = []
    for entry in _normalize_foreign_keys(create_def.get("foreign_keys")):
        cols, unknown = _canonicalize_refs(col_names, entry["columns"])
        for col in unknown:
            diagnostics.append(
                {
                    "code": "unknown_foreign_key_column",
                    "severity": "warning",
                    "message": f"foreign key references unknown column {col!r} in table {name!r}",
                }
            )
        ref_cols = entry.get("ref_columns") or []
        foreign_keys.append(
            {
                "name": entry.get("name"),
                "columns": cols,
                "ref_table": entry.get("ref_table"),
                "ref_columns": ref_cols,
            }
        )

    pk_set = set(primary_key)
    for col in columns:
        if col["name"] in pk_set:
            col["nullable"] = False

    table = {
        "name": name,
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": unique_keys,
        "keys": keys,
        "foreign_keys": foreign_keys,
        "source": source,
    }
    return table, diagnostics


def _parse_column_definition(tokens: list[_Tok]) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Parse one column definition segment from a CREATE TABLE body."""
    extras: dict[str, Any] = {
        "primary": False,
        "unique_keys": [],
        "foreign_keys": [],
    }
    name, i = _parse_ident_token(tokens, 0)
    if name is None:
        return None, extras
    type_start = i
    depth = 0
    while i < len(tokens):
        raw = tokens[i].raw
        if raw == "(":
            depth += 1
        elif raw == ")":
            depth = max(0, depth - 1)
        if depth == 0 and i > type_start and _is_attr_start(tokens, i):
            break
        i += 1
    type_tokens = tokens[type_start:i]
    type_text = re.sub(r"\s+", " ", _render_tokens(type_tokens).strip())
    nullable = True
    default: str | None = None
    auto_increment = False

    while i < len(tokens):
        tok = tokens[i]
        if tok.kind != "word":
            i += 1
            continue
        up = tok.value.upper()
        if up == "NOT" and _is_kw(tokens[i + 1] if i + 1 < len(tokens) else None, "NULL"):
            nullable = False
            i += 2
        elif up == "NULL":
            nullable = True
            i += 1
        elif up == "DEFAULT":
            expr_tokens, i = _consume_expr(tokens, i + 1)
            default = _render_tokens(expr_tokens)
        elif up == "AUTO_INCREMENT":
            auto_increment = True
            i += 1
        elif up == "PRIMARY":
            if _is_kw(tokens[i + 1] if i + 1 < len(tokens) else None, "KEY"):
                i += 2
            else:
                i += 1
            extras["primary"] = True
        elif up == "UNIQUE":
            i += 1
            if _is_kw(tokens[i] if i < len(tokens) else None, "KEY", "INDEX"):
                i += 1
            extras["unique_keys"].append({"name": name, "columns": [name]})
        elif up == "COMMENT":
            if i + 1 < len(tokens) and tokens[i + 1].kind == "string":
                i += 2
            else:
                i += 1
        elif up == "COLLATE":
            i += 1
            if i < len(tokens) and tokens[i].raw == "=":
                i += 1
            if i < len(tokens):
                i += 1
        elif up == "CHARACTER":
            if _is_kw(tokens[i + 1] if i + 1 < len(tokens) else None, "SET"):
                i += 3
            else:
                i += 1
        elif up in ("CHARSET", "COLUMN_FORMAT", "STORAGE", "SRID"):
            i += 2
        elif up == "ON":
            if _is_kw(tokens[i + 1] if i + 1 < len(tokens) else None, "UPDATE"):
                _, i = _consume_expr(tokens, i + 2)
            else:
                i += 1
        elif up == "REFERENCES":
            ref_parts, i = _parse_qualified_name(tokens, i + 1)
            ref_cols: list[str] = []
            if i < len(tokens) and tokens[i].raw == "(":
                ref_cols, i = _parse_column_list(tokens, i)
            if ref_parts:
                extras["foreign_keys"].append(
                    {
                        "name": None,
                        "columns": [name],
                        "ref_table": ref_parts[-1],
                        "ref_columns": ref_cols,
                    }
                )
        elif up == "CHECK":
            i += 1
            if i < len(tokens) and tokens[i].raw == "(":
                close = _matching_paren(tokens, i)
                i = len(tokens) if close is None else close + 1
        elif up in ("GENERATED", "AS"):
            i += 1
            if _is_kw(tokens[i] if i < len(tokens) else None, "ALWAYS"):
                i += 1
            if i < len(tokens) and tokens[i].raw == "(":
                close = _matching_paren(tokens, i)
                i = len(tokens) if close is None else close + 1
            if i < len(tokens) and _is_kw(tokens[i], "STORED", "VIRTUAL"):
                i += 1
        elif up == "CONSTRAINT":
            i += 1
            if i < len(tokens) and not _is_kw(tokens[i], "CHECK"):
                i += 1
            if i < len(tokens) and _is_kw(tokens[i], "CHECK"):
                i += 1
                if i < len(tokens) and tokens[i].raw == "(":
                    close = _matching_paren(tokens, i)
                    i = len(tokens) if close is None else close + 1
        elif up in ("INVISIBLE", "VISIBLE"):
            i += 1
        else:
            i += 1

    col = {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": default,
        "auto_increment": auto_increment,
    }
    return col, extras


def _parse_constraint_segment(
    tokens: list[_Tok],
    constraint_name: str | None,
) -> tuple[str | None, dict[str, Any]]:
    """Parse a constraint/index segment. Returns (kind, payload)."""
    if not tokens:
        return None, {}
    first = tokens[0]
    up = first.value.upper() if first.kind == "word" else ""
    if up == "PRIMARY":
        i = 1
        if _is_kw(tokens[i] if i < len(tokens) else None, "KEY"):
            i += 1
        if i < len(tokens) and _is_kw(tokens[i], "USING"):
            i += 2
        cols, _ = _parse_index_columns(tokens, i)
        return "primary", {"columns": cols}
    if up == "UNIQUE":
        i = 1
        if _is_kw(tokens[i] if i < len(tokens) else None, "KEY", "INDEX"):
            i += 1
        name: str | None = constraint_name
        if i < len(tokens) and tokens[i].raw != "(" and not _is_kw(tokens[i], "USING"):
            name = tokens[i].value
            i += 1
        if i < len(tokens) and _is_kw(tokens[i], "USING"):
            i += 2
        cols, _ = _parse_index_columns(tokens, i)
        return "unique", {"name": name, "columns": cols}
    if up in ("KEY", "INDEX"):
        i = 1
        name = constraint_name
        if i < len(tokens) and tokens[i].raw != "(" and not _is_kw(tokens[i], "USING"):
            name = tokens[i].value
            i += 1
        if i < len(tokens) and _is_kw(tokens[i], "USING"):
            i += 2
        cols, _ = _parse_index_columns(tokens, i)
        return "key", {"name": name, "columns": cols}
    if up in ("FULLTEXT", "SPATIAL"):
        i = 1
        if _is_kw(tokens[i] if i < len(tokens) else None, "KEY", "INDEX"):
            i += 1
        name = constraint_name
        if i < len(tokens) and tokens[i].raw != "(" and not _is_kw(tokens[i], "USING"):
            name = tokens[i].value
            i += 1
        if i < len(tokens) and _is_kw(tokens[i], "USING"):
            i += 2
        cols, _ = _parse_index_columns(tokens, i)
        return "key", {"name": name, "columns": cols}
    if up == "FOREIGN":
        i = 1
        if _is_kw(tokens[i] if i < len(tokens) else None, "KEY"):
            i += 1
        name = constraint_name
        if i < len(tokens) and tokens[i].raw != "(":
            if name is None:
                name = tokens[i].value
            i += 1
        cols: list[str] = []
        if i < len(tokens) and tokens[i].raw == "(":
            cols, i = _parse_column_list(tokens, i)
        ref_table: str | None = None
        ref_cols: list[str] = []
        if i < len(tokens) and _is_kw(tokens[i], "REFERENCES"):
            parts, i = _parse_qualified_name(tokens, i + 1)
            if parts:
                ref_table = parts[-1]
            if i < len(tokens) and tokens[i].raw == "(":
                ref_cols, i = _parse_column_list(tokens, i)
        return "foreign", {
            "name": name,
            "columns": cols,
            "ref_table": ref_table,
            "ref_columns": ref_cols,
        }
    if up == "CHECK":
        return "check", {}
    return None, {}


def _parse_create_table(sql: str, *, source: str = "migration") -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Parse one CREATE TABLE statement into a catalog table entry."""
    diagnostics: list[dict[str, Any]] = []
    tokens = _tokenize(sql)
    i = 0
    if not _is_kw(tokens[i] if i < len(tokens) else None, "CREATE"):
        return None, diagnostics
    i += 1
    temporary = False
    if _is_kw(tokens[i] if i < len(tokens) else None, "TEMPORARY"):
        temporary = True
        i += 1
    if not _is_kw(tokens[i] if i < len(tokens) else None, "TABLE"):
        return None, diagnostics
    i += 1
    if_not_exists = False
    if (
        _is_kw(tokens[i] if i < len(tokens) else None, "IF")
        and _is_kw(tokens[i + 1] if i + 1 < len(tokens) else None, "NOT")
        and _is_kw(tokens[i + 2] if i + 2 < len(tokens) else None, "EXISTS")
    ):
        if_not_exists = True
        i += 3
    name_parts, i = _parse_qualified_name(tokens, i)
    if not name_parts:
        diagnostics.append(
            {
                "code": "create_table_parse_error",
                "severity": "warning",
                "message": "CREATE TABLE statement has no table name",
            }
        )
        return None, diagnostics
    table_name = name_parts[-1]
    if i >= len(tokens) or tokens[i].raw != "(":
        diagnostics.append(
            {
                "code": "create_table_unsupported",
                "severity": "warning",
                "message": f"CREATE TABLE {table_name!r} has no column definition list",
            }
        )
        return None, diagnostics
    close = _matching_paren(tokens, i)
    if close is None:
        diagnostics.append(
            {
                "code": "create_table_parse_error",
                "severity": "warning",
                "message": f"unbalanced parentheses in CREATE TABLE {table_name!r}",
            }
        )
        return None, diagnostics
    inner = tokens[i + 1 : close]

    columns: list[dict[str, Any]] = []
    raw_primary: list[str] = []
    raw_unique: list[dict[str, Any]] = []
    raw_keys: list[dict[str, Any]] = []
    raw_foreign: list[dict[str, Any]] = []

    for segment in _split_top_level(inner):
        if not segment:
            continue
        first = segment[0]
        up = first.value.upper() if first.kind == "word" else ""
        constraint_name: str | None = None
        body = segment
        if up == "CONSTRAINT":
            j = 1
            if j < len(segment) and not _is_kw(
                segment[j], "PRIMARY", "UNIQUE", "FOREIGN", "CHECK"
            ):
                constraint_name = segment[j].value
                j += 1
            body = segment[j:]
            if not body:
                continue
            up = body[0].value.upper() if body[0].kind == "word" else ""
        if up in ("PRIMARY", "UNIQUE", "KEY", "INDEX", "FULLTEXT", "SPATIAL", "FOREIGN", "CHECK"):
            kind_parsed, payload = _parse_constraint_segment(body, constraint_name)
            if kind_parsed == "primary":
                raw_primary = payload.get("columns", [])
            elif kind_parsed == "unique":
                raw_unique.append(payload)
            elif kind_parsed == "key":
                raw_keys.append(payload)
            elif kind_parsed == "foreign":
                raw_foreign.append(payload)
            continue

        col, extras = _parse_column_definition(segment)
        if col is None:
            diagnostics.append(
                {
                    "code": "column_parse_error",
                    "severity": "warning",
                    "message": f"cannot parse column definition in table {table_name!r}",
                }
            )
            continue
        columns.append(col)
        if extras.get("primary"):
            raw_primary = [col["name"]]
        for entry in extras.get("unique_keys", []):
            raw_unique.append(entry)
        for entry in extras.get("foreign_keys", []):
            raw_foreign.append(entry)

    create_def = {
        "columns": columns,
        "primary_key": raw_primary,
        "unique_keys": raw_unique,
        "keys": raw_keys,
        "foreign_keys": raw_foreign,
    }
    table, norm_diags = _normalize_table_definition(table_name, create_def, source=source)
    diagnostics.extend(norm_diags)
    # Keep IF NOT EXISTS visibility outside the table object; not part of the
    # frozen catalog table fields.
    _ = temporary, if_not_exists
    return table, diagnostics


def _statement_looks_like_create_table(text: str) -> bool:
    toks = _tokenize(text)
    i = 0
    if not _is_kw(toks[i] if i < len(toks) else None, "CREATE"):
        return False
    i += 1
    if _is_kw(toks[i] if i < len(toks) else None, "TEMPORARY"):
        i += 1
    return _is_kw(toks[i] if i < len(toks) else None, "TABLE")


def _extract_create_tables_from_text(
    text: str, *, source: str = "baseline"
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    tables: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []
    for stmt in split_native(text):
        if not _statement_looks_like_create_table(stmt.text):
            continue
        table, diags = _parse_create_table(stmt.text, source=source)
        diagnostics.extend(diags)
        if table is not None:
            tables.append(table)
    return tables, diagnostics


# ---------------------------------------------------------------------------
# Baseline catalog extraction
# ---------------------------------------------------------------------------


def _diag_record(cfg: Config, code: str, message: str, **extra: Any) -> None:
    entry: dict[str, Any] = {"code": code, "severity": extra.pop("severity", "warning"), "message": message}
    entry.update(extra)
    cfg.warnings.append(f"schema_catalog:{code}: {message}")


def _iter_stream_create_table_statements(stream: Any) -> Iterable[str]:
    """Yield only CREATE TABLE statement blocks from a dump text stream.

    Non-CREATE statements (including large INSERT row blocks) are discarded
    without being accumulated or retained anywhere in the index.
    """
    collecting = False
    buf: list[str] = []
    quote = ""
    in_block_comment = False
    in_line_comment = False
    escape = False

    start_re = re.compile(r"^\s*create\s+(?:temporary\s+)?table\b", re.IGNORECASE)

    def scan_terminator(line: str) -> bool:
        nonlocal quote, in_block_comment, in_line_comment, escape
        i = 0
        n = len(line)
        while i < n:
            ch = line[i]
            nxt = line[i + 1] if i + 1 < n else ""
            if in_line_comment:
                break
            if in_block_comment:
                if ch == "*" and nxt == "/":
                    in_block_comment = False
                    i += 2
                else:
                    i += 1
                continue
            if quote:
                if escape:
                    escape = False
                    i += 1
                    continue
                if ch == "\\" and quote != "`":
                    escape = True
                    i += 1
                    continue
                if ch == quote:
                    if nxt == quote:
                        i += 2
                        continue
                    quote = ""
                i += 1
                continue
            if ch == "-" and nxt == "-" and (i + 2 >= n or line[i + 2] in (" ", "\t", "\r", "\n")):
                in_line_comment = True
                break
            if ch == "#":
                in_line_comment = True
                break
            if ch == "/" and nxt == "*":
                in_block_comment = True
                i += 2
                continue
            if ch in ("'", '"', "`"):
                quote = ch
                i += 1
                continue
            if ch == ";":
                return True
            i += 1
        return False

    for line in stream:
        if isinstance(line, bytes):
            line_text = line.decode("utf-8", errors="replace")
        else:
            line_text = line
        if not collecting:
            if not start_re.match(line_text):
                continue
            collecting = True
            buf = [line_text]
            quote = ""
            in_block_comment = False
            in_line_comment = False
            escape = False
            if scan_terminator(line_text):
                yield "".join(buf)
                collecting = False
                buf = []
            continue
        buf.append(line_text)
        if scan_terminator(line_text):
            yield "".join(buf)
            collecting = False
            buf = []
        # line comments reset at each line naturally; block/quote states persist
        in_line_comment = False
    if collecting and buf:
        # Unterminated block is still handed to the parser which will report a
        # diagnostic instead of silently dropping it.
        yield "".join(buf)


def _extract_world_tables(
    cfg: Config, archive_path: Path
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    diagnostics: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    tar_exe = shutil.which("bsdtar") or shutil.which("tar")
    if not tar_exe:
        diagnostics.append(
            {
                "code": "tar_unavailable",
                "severity": "warning",
                "message": "tar executable not found; world baseline schema not extracted",
            }
        )
        return tables, diagnostics
    if not is_within(archive_path, cfg.repo_root):
        diagnostics.append(
            {
                "code": "world_archive_outside_repo",
                "severity": "warning",
                "message": f"world schema archive is outside repository root: {archive_path.name}",
            }
        )
        return tables, diagnostics

    # List members first (metadata only) and select the SQL dump member.
    try:
        listing = subprocess.run(
            [tar_exe, "-tf", str(archive_path.resolve())],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=120,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        diagnostics.append(
            {
                "code": "world_archive_list_failed",
                "severity": "warning",
                "message": f"cannot list world schema archive: {exc}",
            }
        )
        return tables, diagnostics
    if listing.returncode != 0:
        stderr = listing.stderr.decode("utf-8", errors="replace").strip()
        diagnostics.append(
            {
                "code": "world_archive_list_failed",
                "severity": "warning",
                "message": f"tar -tf failed for world schema archive (exit {listing.returncode}): {stderr[:300]}",
            }
        )
        return tables, diagnostics
    members = [
        line.strip()
        for line in listing.stdout.decode("utf-8", errors="replace").splitlines()
        if line.strip()
    ]
    sql_members = [m for m in members if m.lower().endswith(".sql")]
    if not sql_members:
        diagnostics.append(
            {
                "code": "world_archive_no_sql_member",
                "severity": "warning",
                "message": "world schema archive contains no .sql member",
            }
        )
        return tables, diagnostics
    member = sorted(sql_members)[0]
    if member.startswith("-") or ".." in member.replace("\\", "/").split("/"):
        diagnostics.append(
            {
                "code": "world_archive_unsafe_member",
                "severity": "error",
                "message": "archive member name is unsafe and was rejected",
            }
        )
        return tables, diagnostics

    stderr_chunks: list[bytes] = []
    try:
        proc = subprocess.Popen(
            [tar_exe, "-xOf", str(archive_path.resolve()), member],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except OSError as exc:
        diagnostics.append(
            {
                "code": "world_archive_extract_failed",
                "severity": "warning",
                "message": f"cannot stream world schema archive: {exc}",
            }
        )
        return tables, diagnostics

    def _drain_stderr(pipe: Any) -> None:
        try:
            while True:
                chunk = pipe.read(65536)
                if not chunk:
                    break
                if sum(len(c) for c in stderr_chunks) < 20000:
                    stderr_chunks.append(chunk)
        except OSError:
            pass
        finally:
            try:
                pipe.close()
            except OSError:
                pass

    drainer = threading.Thread(target=_drain_stderr, args=(proc.stderr,), daemon=True)
    drainer.start()
    try:
        assert proc.stdout is not None
        for block in _iter_stream_create_table_statements(proc.stdout):
            table, diags = _parse_create_table(block, source="baseline")
            diagnostics.extend(diags)
            if table is not None:
                tables.append(table)
    finally:
        if proc.stdout is not None:
            try:
                proc.stdout.close()
            except OSError:
                pass
        returncode = proc.wait()
        drainer.join(timeout=5)
    if returncode != 0:
        stderr = b"".join(stderr_chunks).decode("utf-8", errors="replace").strip()
        diagnostics.append(
            {
                "code": "world_archive_extract_failed",
                "severity": "warning",
                "message": f"tar -xOf failed for world schema archive (exit {returncode}): {stderr[:300]}",
            }
        )
    return tables, diagnostics


def build_schema_catalog(cfg: Config) -> dict[str, dict[str, Any]]:
    """Build the canonical baseline schema catalog without writing files."""
    catalog: dict[str, dict[str, Any]] = {db: {} for db in DATABASES}

    for database, relpath in cfg.baseline_schema_files.items():
        db_key = _norm_database(database)
        if db_key not in catalog:
            catalog[db_key] = {}
        path = Path(relpath)
        if not path.is_absolute():
            path = cfg.repo_root / relpath
        if not path.is_file():
            _diag_record(
                cfg,
                "baseline_schema_missing",
                f"baseline schema file missing for {db_key}: {relpath}",
                database=db_key,
            )
            continue
        if not is_within(path, cfg.repo_root):
            _diag_record(
                cfg,
                "baseline_schema_outside_repo",
                f"baseline schema file outside repository root for {db_key}: {relpath}",
                database=db_key,
            )
            continue
        try:
            raw = path.read_bytes()
        except OSError as exc:
            _diag_record(
                cfg,
                "baseline_schema_unreadable",
                f"cannot read baseline schema for {db_key}: {exc}",
                database=db_key,
            )
            continue
        text = raw.decode("utf-8-sig", errors="replace")
        try:
            tables, diags = _extract_create_tables_from_text(text, source="baseline")
        except Exception as exc:  # defensive: one bad baseline is diagnostic only
            _diag_record(
                cfg,
                "baseline_schema_parse_failed",
                f"cannot parse baseline schema for {db_key}: {exc}",
                database=db_key,
            )
            continue
        for diag in diags:
            _diag_record(
                cfg,
                str(diag.get("code", "baseline_schema_parse_warning")),
                f"{db_key}: {diag.get('message', 'schema warning')}",
                database=db_key,
            )
        table_map = catalog[db_key]
        for table in tables:
            name = table["name"]
            if name in table_map:
                _diag_record(
                    cfg,
                    "duplicate_baseline_table",
                    f"duplicate baseline table definition for {db_key}.{name}; keeping first",
                    database=db_key,
                )
                continue
            table_map[name] = table

    # World baseline: single SQL dump inside the configured .7z archive.
    pattern = cfg.world_schema_archive_glob
    if pattern:
        try:
            pattern_path = Path(pattern)
            if not pattern_path.is_absolute():
                pattern_path = cfg.repo_root / pattern
            matches = sorted(globlib.glob(str(pattern_path)))
        except (OSError, ValueError) as exc:
            matches = []
            _diag_record(
                cfg,
                "world_archive_glob_failed",
                f"cannot resolve world schema archive glob: {exc}",
                database="world",
            )
        if not matches:
            _diag_record(
                cfg,
                "world_schema_archive_missing",
                f"world schema archive not found: {pattern}",
                database="world",
            )
        else:
            if len(matches) > 1:
                _diag_record(
                    cfg,
                    "multiple_world_schema_archives",
                    f"multiple world schema archives match {pattern}; using {Path(matches[-1]).name}",
                    database="world",
                )
            archive_path = Path(matches[-1])
            if not archive_path.is_file() or archive_path.is_symlink():
                _diag_record(
                    cfg,
                    "world_schema_archive_invalid",
                    f"world schema archive is not a regular file: {archive_path.name}",
                    database="world",
                )
            else:
                tables, diags = _extract_world_tables(cfg, archive_path)
                for diag in diags:
                    _diag_record(
                        cfg,
                        str(diag.get("code", "world_schema_parse_warning")),
                        str(diag.get("message", "world schema warning")),
                        database="world",
                    )
                table_map = catalog["world"]
                for table in tables:
                    name = table["name"]
                    if name in table_map:
                        _diag_record(
                            cfg,
                            "duplicate_baseline_table",
                            f"duplicate baseline table definition for world.{name}; keeping first",
                            database="world",
                        )
                        continue
                    table_map[name] = table

    # Canonical ordering by database and table name (JSON object keys are
    # sorted on serialization, deterministic insertion order helps snapshots).
    return {db: dict(sorted(catalog[db].items())) for db in sorted(catalog)}


def load_schema_catalog(cfg: Config, *, rebuild: bool = False) -> dict[str, dict[str, Any]]:
    """Load the schema catalog, rebuilding and atomically writing if asked."""
    path = cfg.schema_catalog_path
    if rebuild or not path.is_file():
        catalog = build_schema_catalog(cfg)
        write_json_atomic(path, catalog, pretty=False)
        return catalog
    catalog = read_json(path)
    if not isinstance(catalog, dict):
        raise ValueError(f"schema catalog at {path} is not a JSON object")
    return catalog


# ---------------------------------------------------------------------------
# Value and WHERE AST helpers for selector refinement
# ---------------------------------------------------------------------------


def _unwrap_ast_value(value: Any) -> Any:
    """Unwrap parser AST value wrappers to the inner Value object."""
    if (
        isinstance(value, dict)
        and "kind" not in value
        and isinstance(value.get("value"), dict)
        and "kind" in value["value"]
        and str(value.get("type", "value")).lower() in ("value", "literal", "null", "default", "variable", "expression")
    ):
        inner = dict(value["value"])
        if not inner.get("raw") and value.get("raw") is not None:
            inner["raw"] = value.get("raw")
        return inner
    return value


def _norm_value(value: Any) -> dict[str, Any]:
    value = _unwrap_ast_value(value)
    if isinstance(value, dict) and "kind" in value:
        kind = str(value.get("kind"))
        value_type = value.get("value_type")
        val = value.get("value")
        if val is not None and not isinstance(val, str):
            val = str(val)
        raw = value.get("raw")
        ref = value.get("ref")
        return {
            "kind": kind,
            "value_type": value_type,
            "value": val,
            "raw": raw,
            "ref": ref,
        }
    if value is None:
        return {
            "kind": "null",
            "value_type": "null",
            "value": None,
            "raw": "NULL",
            "ref": None,
        }
    if isinstance(value, bool):
        text = "true" if value else "false"
        return {
            "kind": "literal",
            "value_type": "boolean",
            "value": text,
            "raw": text,
            "ref": None,
        }
    if isinstance(value, (int, float)):
        text = str(value)
        return {
            "kind": "literal",
            "value_type": "number",
            "value": text,
            "raw": text,
            "ref": None,
        }
    if isinstance(value, str):
        raw = value
        value_type = "string"
        val = value
        if len(value) >= 2 and value[0] == "'" and value[-1] == "'":
            val, raw, _ = _decode_string_body(value, 0)
        return {
            "kind": "literal",
            "value_type": value_type,
            "value": val,
            "raw": raw,
            "ref": None,
        }
    return {
        "kind": "unknown",
        "value_type": "other",
        "value": None,
        "raw": str(value),
        "ref": None,
    }


def _is_literal_value(value: dict[str, Any]) -> bool:
    return value.get("kind") == "literal" and value.get("value") is not None


def _is_null_value(value: dict[str, Any]) -> bool:
    return value.get("kind") == "null"


def _value_key(value: dict[str, Any]) -> str:
    return canonical_json(value)


def _parse_literal_token(tokens: list[_Tok], i: int) -> tuple[dict[str, Any] | None, int]:
    if i >= len(tokens):
        return None, i
    tok = tokens[i]
    if tok.kind == "string":
        raw = tok.raw
        vtype = "string"
        if raw[:1].lower() == "x":
            vtype = "hex"
        elif raw[:1].lower() == "b":
            vtype = "other"
        return {
            "kind": "literal",
            "value_type": vtype,
            "value": tok.value,
            "raw": raw,
            "ref": None,
        }, i + 1
    if tok.kind == "number":
        vtype = "hex" if tok.raw.lower().startswith("0x") else "number"
        return {
            "kind": "literal",
            "value_type": vtype,
            "value": tok.raw,
            "raw": tok.raw,
            "ref": None,
        }, i + 1
    if tok.kind == "punct" and tok.raw in ("+", "-") and i + 1 < len(tokens) and tokens[i + 1].kind == "number":
        text = tok.raw + tokens[i + 1].raw
        return {
            "kind": "literal",
            "value_type": "number",
            "value": text,
            "raw": text,
            "ref": None,
        }, i + 2
    if tok.kind == "word":
        up = tok.value.upper()
        if up == "NULL":
            return {
                "kind": "null",
                "value_type": "null",
                "value": None,
                "raw": tok.raw,
                "ref": None,
            }, i + 1
        if up in ("TRUE", "FALSE"):
            text = "true" if up == "TRUE" else "false"
            return {
                "kind": "literal",
                "value_type": "boolean",
                "value": text,
                "raw": tok.raw,
                "ref": None,
            }, i + 1
        # function call or variable/symbolic expression
        if i + 1 < len(tokens) and tokens[i + 1].raw == "(":
            close = _matching_paren(tokens, i + 1)
            end = len(tokens) if close is None else close + 1
            raw = _render_tokens(tokens[i:end])
            return {
                "kind": "expression",
                "value_type": None,
                "value": None,
                "raw": raw,
                "ref": tok.value,
            }, end
        if tok.raw.startswith("@"):
            return {
                "kind": "variable",
                "value_type": None,
                "value": None,
                "raw": tok.raw,
                "ref": tok.value,
            }, i + 1
        return {
            "kind": "literal",
            "value_type": "other",
            "value": tok.value,
            "raw": tok.raw,
            "ref": None,
        }, i + 1
    if tok.kind == "ident":
        return {
            "kind": "literal",
            "value_type": "other",
            "value": tok.value,
            "raw": tok.raw,
            "ref": None,
        }, i + 1
    return None, i


# A tiny WHERE-clause parser producing the same kind of AST the main parser
# may already provide.  Used as a defensive fallback when only a raw predicate
# string is available.
class _WhereSqlParser:
    def __init__(self, tokens: list[_Tok], original: str) -> None:
        self.toks = tokens
        self.i = 0
        self.original = original

    def peek(self) -> _Tok | None:
        return self.toks[self.i] if self.i < len(self.toks) else None

    def take(self) -> _Tok | None:
        tok = self.peek()
        if tok is not None:
            self.i += 1
        return tok

    def match_kw(self, *words: str) -> str | None:
        tok = self.peek()
        if _is_kw(tok, *words):
            self.i += 1
            return tok.value.upper()
        return None

    def match_raw(self, *raws: str) -> str | None:
        tok = self.peek()
        if tok is not None and tok.raw in raws:
            self.i += 1
            return tok.raw
        return None

    def parse(self) -> dict[str, Any] | None:
        if not self.toks:
            return None
        node = self.parse_or()
        if node is None or self.i < len(self.toks):
            return None
        return node

    def parse_or(self) -> dict[str, Any] | None:
        first = self.parse_and()
        if first is None:
            return None
        items = [first]
        while True:
            tok = self.peek()
            if _is_kw(tok, "OR") or (tok is not None and tok.raw == "||"):
                self.i += 1
                nxt = self.parse_and()
                if nxt is None:
                    return None
                items.append(nxt)
            else:
                break
        if len(items) == 1:
            return first
        return {"type": "or", "items": items}

    def parse_and(self) -> dict[str, Any] | None:
        first = self.parse_not()
        if first is None:
            return None
        items = [first]
        while True:
            tok = self.peek()
            if _is_kw(tok, "AND") or (tok is not None and tok.raw == "&&"):
                self.i += 1
                nxt = self.parse_not()
                if nxt is None:
                    return None
                items.append(nxt)
            else:
                break
        if len(items) == 1:
            return first
        return {"type": "and", "items": items}

    def parse_not(self) -> dict[str, Any] | None:
        tok = self.peek()
        if _is_kw(tok, "NOT") or (tok is not None and tok.raw == "!"):
            self.i += 1
            child = self.parse_not()
            if child is None:
                return None
            return {"type": "not", "item": child}
        return self.parse_primary()

    def parse_primary(self) -> dict[str, Any] | None:
        tok = self.peek()
        if tok is None:
            return None
        if tok.raw == "(":
            save = self.i
            self.i += 1
            # subquery parenthesized expression
            inner_tok = self.peek()
            if _is_kw(inner_tok, "SELECT"):
                depth = 1
                while self.peek() is not None:
                    t = self.take()
                    if t is None:
                        break
                    if t.raw == "(":
                        depth += 1
                    elif t.raw == ")":
                        depth -= 1
                        if depth == 0:
                            break
                return {"type": "subquery", "raw": self.original}
            node = self.parse_or()
            if node is not None and self.match_raw(")") is not None:
                return node
            self.i = save
            # tuple/expression left side; fall through to predicate parse
        return self.parse_predicate()

    def parse_column_expr(self) -> Any:
        tok = self.peek()
        if tok is None:
            return None
        if tok.raw == "(":
            save = self.i
            self.i += 1
            cols: list[str] = []
            while True:
                col = self.parse_column_expr()
                if col is None:
                    self.i = save
                    return None
                cols.append(col)
                if self.match_raw(",") is not None:
                    continue
                break
            if self.match_raw(")") is None:
                self.i = save
                return None
            return cols
        if tok.kind in ("ident", "word"):
            if _is_kw(tok, "SELECT"):
                return None
            parts = [tok.value]
            self.i += 1
            while self.peek() is not None and self.peek().raw == ".":
                self.i += 1
                nxt = self.take()
                if nxt is None:
                    return None
                parts.append(nxt.value)
            if self.peek() is not None and self.peek().raw == "(":
                # function expression, not a plain column
                save = self.i
                close = _matching_paren(self.toks, save)
                if close is not None:
                    self.i = close + 1
                return None
            return parts[-1]
        return None

    def parse_value_or_tuple(self) -> Any:
        tok = self.peek()
        if tok is None:
            return None
        if tok.raw == "(":
            save = self.i
            self.i += 1
            inner_tok = self.peek()
            if _is_kw(inner_tok, "SELECT"):
                depth = 1
                while self.peek() is not None:
                    t = self.take()
                    if t is None:
                        break
                    if t.raw == "(":
                        depth += 1
                    elif t.raw == ")":
                        depth -= 1
                        if depth == 0:
                            break
                return {"subquery": True, "raw": self.original}
            vals: list[Any] = []
            while True:
                v, nxt = _parse_literal_token(self.toks, self.i)
                if v is None:
                    self.i = save
                    return None
                vals.append(v)
                self.i = nxt
                if self.match_raw(",") is not None:
                    continue
                break
            if self.match_raw(")") is None:
                self.i = save
                return None
            return vals
        v, nxt = _parse_literal_token(self.toks, self.i)
        if v is None:
            return None
        self.i = nxt
        return v

    def parse_predicate(self) -> dict[str, Any] | None:
        col = self.parse_column_expr()
        if col is None:
            return None
        tok = self.peek()
        if tok is None:
            return None
        # NOT IN / NOT BETWEEN / NOT LIKE
        negated = False
        save = self.i
        if _is_kw(tok, "NOT"):
            self.i += 1
            negated = True
            tok = self.peek()
            if tok is None:
                self.i = save
                return None
        if _is_kw(tok, "IN"):
            self.i += 1
            if self.match_raw("(") is None:
                return None
            inner = self.peek()
            if _is_kw(inner, "SELECT"):
                depth = 1
                while self.peek() is not None:
                    t = self.take()
                    if t is None:
                        break
                    if t.raw == "(":
                        depth += 1
                    elif t.raw == ")":
                        depth -= 1
                        if depth == 0:
                            break
                return {
                    "type": "not_in" if negated else "in",
                    "column": col,
                    "values": {"subquery": True, "raw": self.original},
                }
            values: list[Any] = []
            while True:
                value = self.parse_value_or_tuple()
                if value is None:
                    return None
                values.append(value)
                if self.match_raw(",") is not None:
                    continue
                break
            if self.match_raw(")") is None:
                return None
            return {
                "type": "not_in" if negated else "in",
                "column": col,
                "values": values,
            }
        if _is_kw(tok, "IS"):
            self.i += 1
            is_not = False
            if _is_kw(self.peek(), "NOT"):
                self.i += 1
                is_not = True
            if _is_kw(self.peek(), "NULL"):
                self.i += 1
                return {
                    "type": "is_not_null" if is_not else "is_null",
                    "column": col,
                }
            val = self.parse_value_or_tuple()
            return {
                "type": "not" if is_not else "is",
                "column": col,
                "value": val,
            }
        if _is_kw(tok, "BETWEEN"):
            self.i += 1
            low = self.parse_value_or_tuple()
            if not _is_kw(self.peek(), "AND"):
                return None
            self.i += 1
            high = self.parse_value_or_tuple()
            return {
                "type": "not_between" if negated else "between",
                "column": col,
                "low": low,
                "high": high,
            }
        if _is_kw(tok, "LIKE", "REGEXP", "RLIKE", "SOUNDS"):
            self.i += 1
            val = self.parse_value_or_tuple()
            return {
                "type": "not_like" if negated else "like",
                "column": col,
                "operator": tok.value.upper(),
                "value": val,
            }
        if negated:
            self.i = save
        op_tok = self.take()
        if op_tok is None:
            return None
        op = op_tok.raw.upper()
        if op not in ("=", "==", "<=>", "<>", "!=", "<", "<=", ">", ">="):
            return None
        rhs_tok = self.peek()
        if rhs_tok is not None and rhs_tok.raw == "(":
            save_i = self.i
            self.i += 1
            if _is_kw(self.peek(), "SELECT"):
                depth = 1
                while self.peek() is not None:
                    t = self.take()
                    if t is None:
                        break
                    if t.raw == "(":
                        depth += 1
                    elif t.raw == ")":
                        depth -= 1
                        if depth == 0:
                            break
                return {
                    "type": "comparison",
                    "column": col,
                    "operator": op,
                    "value": {"subquery": True, "raw": self.original},
                }
            self.i = save_i
            val = self.parse_value_or_tuple()
        else:
            val, self.i = _parse_literal_token(self.toks, self.i)
        if val is None:
            return None
        return {"type": "comparison", "column": col, "operator": op, "value": val}


def _parse_where_sql(text: str) -> dict[str, Any] | None:
    if not text or not isinstance(text, str):
        return None
    stripped = text.strip()
    if not stripped:
        return None
    # Strip an optional leading WHERE keyword.
    m = re.match(r"(?is)^where\b", stripped)
    if m:
        stripped = stripped[m.end() :].strip()
    if not stripped:
        return None
    toks = _tokenize(stripped)
    if not toks:
        return None
    return _WhereSqlParser(toks, text).parse()


# --- AST analysis ---------------------------------------------------------


class _ConditionAnalysis:
    def __init__(self) -> None:
        self.has_where = False
        self.has_or = False
        self.has_subquery = False
        self.has_join = False
        self.equalities: list[tuple[str, dict[str, Any]]] = []
        self.in_predicates: list[dict[str, Any]] = []
        self.ranges: list[dict[str, Any]] = []
        self.null_predicates: list[str] = []
        self.columns: list[str] = []
        self.recognized = False
        self.has_extra_predicate = False

    def add_column(self, col: str | None) -> None:
        if col and col not in self.columns:
            self.columns.append(col)


def _node_type(node: dict[str, Any]) -> str:
    for key in ("type", "kind", "node", "tag"):
        val = node.get(key)
        if isinstance(val, str) and val:
            return val.strip().lower()
    op = node.get("operator") if node.get("operator") is not None else node.get("op")
    if isinstance(op, str):
        return op.strip().lower()
    return ""


def _extract_column_ref(node: Any) -> str | None:
    if isinstance(node, str):
        text = node.strip()
        if not text:
            return None
        if any(ch in text for ch in (" ", "(", ")", "+", "-", "*", "/", ",", "'")):
            return None
        parts = _split_qualified_ident(text)
        return parts[-1] if parts else None
    if isinstance(node, dict):
        for key in ("column", "col", "field", "name", "identifier"):
            val = node.get(key)
            if isinstance(val, str) and val.strip():
                return _extract_column_ref(val)
        if _node_type(node) in ("column", "colref", "identifier", "field", "column_ref"):
            for key in ("value", "name", "raw"):
                val = node.get(key)
                if isinstance(val, str) and val.strip():
                    return _extract_column_ref(val)
        if "left" in node and "operator" not in node and "op" not in node:
            return _extract_column_ref(node.get("left"))
    return None


def _ast_operands(node: dict[str, Any]) -> list[Any]:
    for key in ("items", "children", "operands", "clauses", "conditions", "args", "parts"):
        val = node.get(key)
        if isinstance(val, list):
            return val
    if "left" in node and "right" in node:
        return [node.get("left"), node.get("right")]
    if "operand" in node:
        return [node.get("operand")]
    return []


def _analyze_node(node: Any, analysis: _ConditionAnalysis, *, negated: bool = False) -> None:
    if node is None:
        return
    if isinstance(node, list):
        for item in node:
            _analyze_node(item, analysis, negated=negated)
        return
    if not isinstance(node, dict):
        return
    analysis.has_where = True
    ntype = _node_type(node)
    raw_type = str(node.get("type") or node.get("kind") or "").strip().lower()
    operator = node.get("operator") if node.get("operator") is not None else node.get("op")
    op_str = str(operator).strip().upper() if isinstance(operator, str) else ""

    # Subquery/join markers anywhere.
    if "subquery" in node or "select" in node and ("type" in node and ntype in ("select", "subquery")):
        analysis.has_subquery = True
    if ntype in ("subquery", "exists", "select", "subselect", "in_subquery") or "join" in ntype:
        if "join" in ntype:
            analysis.has_join = True
        else:
            analysis.has_subquery = True
        return
    if isinstance(node.get("subquery"), dict) or isinstance(node.get("select"), dict):
        analysis.has_subquery = True
        return
    if "join" in raw_type or "join" in str(node.get("type", "")).lower():
        analysis.has_join = True

    if ntype in ("and", "&&", "conjunction", "conjunct", "all") or op_str in ("AND", "&&"):
        operands = _ast_operands(node)
        if operands:
            analysis.recognized = True
        for item in operands:
            _analyze_node(item, analysis, negated=negated)
        return
    if ntype in ("or", "||", "disjunction", "any") or op_str in ("OR", "||"):
        analysis.has_or = True
        operands = _ast_operands(node)
        if operands:
            analysis.recognized = True
        # Still collect columns for predicate metadata, but no exact conditions.
        for item in operands:
            _collect_columns(item, analysis)
        return
    if ntype in ("not", "!", "negation") or op_str == "NOT":
        operands = _ast_operands(node)
        if not operands and isinstance(node.get("item"), dict):
            operands = [node.get("item")]
        if not operands and isinstance(node.get("expr"), dict):
            operands = [node.get("expr")]
        for item in operands:
            _analyze_node(item, analysis, negated=not negated)
        return

    # IN predicate
    if ntype in ("in", "not_in", "in_list", "in_values", "in_subquery") or op_str in ("IN", "NOT IN"):
        col_raw = _extract_column_ref(
            node.get("column")
            if node.get("column") is not None
            else node.get("left")
            if node.get("left") is not None
            else node.get("lhs")
            if node.get("lhs") is not None
            else node.get("field")
        )
        if col_raw is None and isinstance(node.get("column"), (list, tuple)):
            col_raw = None
        column_ref: Any = col_raw
        if isinstance(node.get("column"), (list, tuple)):
            column_ref = [_extract_column_ref(c) for c in node.get("column")]  # type: ignore[union-attr]
        raw_values = None
        for key in ("values", "tuple_values", "list", "items", "rhs", "right", "args"):
            if key in node:
                raw_values = node.get(key)
                break
        neg = negated or ntype == "not_in" or op_str == "NOT IN" or bool(node.get("negated"))
        if isinstance(raw_values, dict):
            if raw_values.get("subquery") or raw_values.get("kind") in ("subquery", "select"):
                analysis.has_subquery = True
                return
            # A single Value dict is not a list.
            if raw_values.get("kind") in ("literal", "null", "default", "expression", "variable", "unknown"):
                raw_values = [raw_values]
            else:
                raw_values = list(raw_values.get("items", [])) if isinstance(raw_values.get("items"), list) else None
        if not isinstance(raw_values, (list, tuple)):
            if raw_values is None:
                return
            raw_values = [raw_values]
        values: list[Any] = []
        tuple_values: list[list[Any]] = []
        is_tuple = False
        for item in raw_values:
            if isinstance(item, dict) and item.get("subquery"):
                analysis.has_subquery = True
                return
            if isinstance(item, (list, tuple)):
                is_tuple = True
                tuple_values.append([_norm_value(v) for v in item])
            elif isinstance(item, dict) and isinstance(item.get("values"), (list, tuple)):
                is_tuple = True
                tuple_values.append([_norm_value(v) for v in item["values"]])
            else:
                values.append(_norm_value(item))
        analysis.recognized = True
        if isinstance(column_ref, list):
            analysis.add_column(None)
            for c in column_ref:
                analysis.add_column(c)
        else:
            analysis.add_column(column_ref)
        analysis.in_predicates.append(
            {
                "column": column_ref,
                "values": values if not is_tuple else [],
                "tuple_values": tuple_values if is_tuple else [],
                "negated": neg,
                "truncated": bool(node.get("truncated")),
                "original_count": node.get("original_count"),
            }
        )
        return

    # BETWEEN predicate
    if ntype in ("between", "not_between", "range") or op_str in ("BETWEEN", "NOT BETWEEN"):
        col_raw = _extract_column_ref(
            node.get("column")
            if node.get("column") is not None
            else node.get("left")
            if node.get("left") is not None
            else node.get("lhs")
        )
        low = node.get("low")
        high = node.get("high")
        if low is None and isinstance(node.get("values"), (list, tuple)) and len(node["values"]) == 2:
            low, high = node["values"][0], node["values"][1]
        if low is not None or high is not None:
            if isinstance(low, dict) and low.get("subquery") or isinstance(high, dict) and high.get("subquery"):
                analysis.has_subquery = True
                return
            if negated or ntype == "not_between" or op_str == "NOT BETWEEN":
                analysis.add_column(col_raw)
                analysis.has_extra_predicate = True
                return
            analysis.add_column(col_raw)
            analysis.recognized = True
            analysis.ranges.append(
                {
                    "column": col_raw,
                    "operator": "BETWEEN",
                    "low": _norm_value(low) if low is not None else None,
                    "high": _norm_value(high) if high is not None else None,
                }
            )
            return

    # IS NULL / IS NOT NULL
    if ntype in ("is_null", "is_not_null", "null_check") or op_str in ("IS NULL", "IS NOT NULL"):
        col_raw = _extract_column_ref(
            node.get("column") if node.get("column") is not None else node.get("left") or node.get("lhs")
            or node.get("field")
        )
        analysis.add_column(col_raw)
        analysis.recognized = True
        if col_raw:
            analysis.null_predicates.append(col_raw)
        return

    # Comparison predicates
    col_keys = ("column", "left", "lhs", "field")
    value_keys = ("value", "right", "rhs", "values")
    cmp_ops = {"=", "==", "<=>", "<>", "!=", "<", "<=", ">", ">="}
    mapped_op = op_str
    if not mapped_op:
        if ntype in ("eq", "equal", "equals", "equality"):
            mapped_op = "="
        elif ntype in ("neq", "ne", "not_equal"):
            mapped_op = "!="
        elif ntype in ("gt", "greater_than"):
            mapped_op = ">"
        elif ntype in ("gte", "ge", "greater_or_equal"):
            mapped_op = ">="
        elif ntype in ("lt", "less_than"):
            mapped_op = "<"
        elif ntype in ("lte", "le", "less_or_equal"):
            mapped_op = "<="
        elif ntype in cmp_ops:
            mapped_op = ntype
    node_is_cmp = ntype in (
        "comparison",
        "compare",
        "binary",
        "predicate",
        "condition",
        "eq",
        "equal",
        "equals",
        "equality",
        "neq",
        "ne",
        "not_equal",
        "gt",
        "greater_than",
        "gte",
        "ge",
        "greater_or_equal",
        "lt",
        "less_than",
        "lte",
        "le",
        "less_or_equal",
    ) or mapped_op in cmp_ops
    if not node_is_cmp:
        # Unknown node; collect any nested columns for metadata and mark that
        # an unmodeled predicate exists (prevents exact key classification).
        operands = _ast_operands(node)
        if operands and ntype in ("group", "paren", "parentheses", "grouping", "expression", "expr"):
            for item in operands:
                _analyze_node(item, analysis, negated=negated)
            return
        analysis.has_extra_predicate = True
        analysis.recognized = True
        _collect_columns(node, analysis)
        return
    raw_col = None
    raw_val = None
    for key in col_keys:
        if key in node and node.get(key) is not None and not (
            key == "column" and isinstance(node.get(key), (list, tuple))
        ):
            raw_col = _extract_column_ref(node.get(key))
            if raw_col is not None:
                break
    for key in value_keys:
        if key in node and node.get(key) is not None:
            raw_val = _unwrap_ast_value(node.get(key))
            break
    # Reversed literal = column
    if raw_col is None:
        alt_col = _extract_column_ref(node.get("right") if "right" in node else node.get("rhs"))
        if alt_col is not None:
            raw_col = alt_col
            raw_val = node.get("left") if "left" in node else node.get("lhs")
            raw_val = _unwrap_ast_value(raw_val)
    if raw_col is None:
        _collect_columns(node, analysis)
        return
    analysis.add_column(raw_col)
    analysis.recognized = True
    if isinstance(raw_val, dict):
        if raw_val.get("subquery") or raw_val.get("kind") in ("subquery", "select") or raw_val.get("type") in ("select", "subquery"):
            analysis.has_subquery = True
            return
        if "kind" not in raw_val and _node_type(raw_val) in ("column", "colref", "identifier"):
            # column-to-column comparison
            return
    if isinstance(raw_val, list):
        raw_val = [_unwrap_ast_value(v) for v in raw_val]
        # Some parsers emit equality list as values; treat like IN.
        analysis.in_predicates.append(
            {
                "column": raw_col,
                "values": [_norm_value(v) for v in raw_val],
                "tuple_values": [],
                "negated": negated,
                "truncated": False,
                "original_count": None,
            }
        )
        return
    value = _norm_value(raw_val)
    if negated or mapped_op not in ("=", "==", "<=>", "<", "<=", ">", ">="):
        analysis.has_extra_predicate = True
        return
    if mapped_op in ("=", "==", "<=>"):
        analysis.equalities.append((raw_col, value))
    elif mapped_op in ("<", "<=", ">", ">="):
        analysis.ranges.append({"column": raw_col, "operator": mapped_op, "value": value})


def _collect_columns(node: Any, analysis: _ConditionAnalysis) -> None:
    if node is None:
        return
    if isinstance(node, list):
        for item in node:
            _collect_columns(item, analysis)
        return
    if not isinstance(node, dict):
        return
    if "subquery" in node or _node_type(node) in ("subquery", "select"):
        analysis.has_subquery = True
    ntype = _node_type(node)
    if ntype in ("and", "or", "&&", "||") or "items" in node or "children" in node:
        for item in _ast_operands(node):
            _collect_columns(item, analysis)
    for key in ("column", "left", "lhs", "field"):
        if key in node:
            col = _extract_column_ref(node.get(key))
            if col:
                analysis.add_column(col)
    if "right" in node and not isinstance(node.get("right"), (dict, list)):
        pass


def _analyze_ast(where: Any) -> _ConditionAnalysis:
    analysis = _ConditionAnalysis()
    if where is None:
        return analysis
    if isinstance(where, str):
        parsed = _parse_where_sql(where)
        if parsed is None:
            analysis.has_where = bool(where.strip())
            return analysis
        where = parsed
    _analyze_node(where, analysis)
    analysis.has_where = True
    analysis.columns = list(dict.fromkeys(analysis.columns))
    return analysis


# ---------------------------------------------------------------------------
# SchemaState
# ---------------------------------------------------------------------------


class SchemaState:
    """Per-database evolving schema state with selector key refinement."""

    def __init__(
        self,
        databases: dict[str, dict[str, dict[str, Any]]],
        versions: dict[str, int] | None = None,
        *,
        scoped_database: str | None = None,
        max_in_values: int = DEFAULT_MAX_IN_VALUES,
        diagnostics: list[dict[str, Any]] | None = None,
    ) -> None:
        self._databases = databases
        if versions is None:
            versions = {db: 0 for db in databases}
        self._versions = versions
        self._scoped_database = _norm_database(scoped_database) if scoped_database else None
        self._max_in_values = max(1, int(max_in_values))
        self._digest_cache: dict[tuple[str, int], str] = {}
        self._snapshot_cache: dict[tuple[Any, ...], str] = {}
        self.diagnostics = diagnostics if diagnostics is not None else []
        for db in self._databases:
            self._versions.setdefault(db, 0)

    @classmethod
    def from_catalog(
        cls,
        catalog: dict[str, Any],
        *,
        max_in_values: int = DEFAULT_MAX_IN_VALUES,
    ) -> "SchemaState":
        databases: dict[str, dict[str, dict[str, Any]]] = {db: {} for db in DATABASES}
        if isinstance(catalog, dict):
            for raw_db, tables in catalog.items():
                if not isinstance(tables, dict):
                    continue
                db_key = _norm_database(raw_db)
                db_tables = databases.setdefault(db_key, {})
                for raw_table_key, table in sorted(
                    ((k, v) for k, v in tables.items() if isinstance(v, dict)), key=lambda kv: str(kv[0])
                ):
                    name = _clean_identifier(table.get("name", raw_table_key))
                    if not name:
                        continue
                    create_def = {
                        "columns": table.get("columns", []),
                        "primary_key": table.get("primary_key", []),
                        "unique_keys": table.get("unique_keys", []),
                        "keys": table.get("keys", []),
                        "foreign_keys": table.get("foreign_keys", []),
                    }
                    source = str(table.get("source") or "baseline")
                    norm_table, _ = _normalize_table_definition(name, create_def, source=source)
                    db_tables[name] = norm_table
        return cls(databases, {db: 0 for db in databases}, max_in_values=max_in_values)

    def for_database(self, database: str) -> "SchemaState":
        """Return a live view of the same state scoped to one database.

        The returned state shares the mutable database tables with this state,
        so DDL applied through the view is visible to the parent.  Its
        ``snapshot_digest()`` covers only the requested database.
        """
        db_key = _norm_database(database)
        if db_key not in self._databases:
            self._databases[db_key] = {}
            self._versions.setdefault(db_key, 0)
        return SchemaState(
            self._databases,
            self._versions,
            scoped_database=db_key,
            max_in_values=self._max_in_values,
            diagnostics=self.diagnostics,
        )

    # -- lookup helpers ---------------------------------------------------

    def _effective_database(self, op: dict[str, Any]) -> str:
        target = op.get("target_database")
        if target is None or (isinstance(target, str) and not target.strip()):
            target = op.get("database") or op.get("stream") or ""
        db = _norm_database(target)
        if not db and self._scoped_database:
            db = self._scoped_database
        if db and db not in self._databases:
            self._databases[db] = {}
            self._versions.setdefault(db, 0)
        return db

    def _find_table_entry(self, database: str, table: Any) -> tuple[str, dict[str, Any]] | None:
        db_key = _norm_database(database)
        if not db_key and self._scoped_database:
            db_key = self._scoped_database
        tables = self._databases.get(db_key)
        if not tables or table is None:
            return None
        raw = str(table).strip()
        if not raw:
            return None
        parts = _split_qualified_ident(raw)
        name = parts[-1] if parts else raw
        if name in tables:
            return name, tables[name]
        low = name.lower()
        matches = [(k, v) for k, v in tables.items() if k.lower() == low or str(v.get("name", "")).lower() == low]
        if len(matches) == 1:
            return matches[0]
        return None

    def _find_column(self, table: dict[str, Any], raw_col: Any) -> str | None:
        col = _clean_identifier(raw_col)
        if not col:
            return None
        names = [c["name"] for c in table.get("columns", [])]
        if col in names:
            return col
        low = col.lower()
        matches = [n for n in names if n.lower() == low]
        if len(matches) == 1:
            return matches[0]
        return None

    def _key_candidates(self, table: dict[str, Any]) -> list[dict[str, Any]]:
        candidates: list[dict[str, Any]] = []
        pk = [str(c) for c in table.get("primary_key", []) if str(c)]
        if pk:
            candidates.append(
                {
                    "key_kind": "primary",
                    "name": "PRIMARY",
                    "columns": self._resolve_key_column_names(table, pk),
                }
            )
        for entry in table.get("unique_keys", []):
            if not isinstance(entry, dict):
                continue
            cols = [str(c) for c in entry.get("columns", []) if str(c)]
            if cols:
                candidates.append(
                    {
                        "key_kind": "unique",
                        "name": entry.get("name"),
                        "columns": self._resolve_key_column_names(table, cols),
                    }
                )
        return [c for c in candidates if c["columns"]]

    def _resolve_key_column_names(self, table: dict[str, Any], cols: list[str]) -> list[str]:
        resolved: list[str] = []
        for col in cols:
            canon = self._find_column(table, col)
            resolved.append(canon if canon is not None else col)
        return resolved

    def _resolve_key_any(self, database: str, table: str) -> dict[str, Any] | None:
        found = self._find_table_entry(database, table)
        if found is None:
            return None
        _canon_key, entry = found
        candidates = self._key_candidates(entry)
        if not candidates:
            return None
        chosen = next((c for c in candidates if c["key_kind"] == "primary"), candidates[0])
        cols = list(chosen["columns"])
        return {
            "database": _norm_database(database) or self._scoped_database,
            "table": entry["name"],
            "key_kind": chosen["key_kind"],
            "kind": chosen["key_kind"],
            "name": chosen["name"],
            "columns": cols,
            "key_columns": list(cols),
            "source": entry.get("source"),
        }

    def resolve_key(self, database: str, table: str) -> dict[str, Any] | None:
        """Return the primary (or first unique) schema key for a table.

        Table lookup prefers an exact declared-name match and otherwise accepts
        a single unambiguous case-insensitive match.  Returns ``None`` when the
        database/table/key is unknown or ambiguous.
        """
        return self._resolve_key_any(database, table)

    # -- diagnostics ------------------------------------------------------

    def _schema_meta(self, op: dict[str, Any]) -> dict[str, Any]:
        meta = op.get("schema")
        if not isinstance(meta, dict):
            meta = {}
            op["schema"] = meta
        if not isinstance(meta.get("diagnostics"), list):
            meta["diagnostics"] = []
        return meta

    def _add_diagnostic(
        self,
        op: dict[str, Any],
        code: str,
        message: str,
        *,
        severity: str = "warning",
        **extra: Any,
    ) -> None:
        diag: dict[str, Any] = {"code": code, "severity": severity, "message": message}
        diag.update(extra)
        op_diags = op.get("diagnostics")
        if not isinstance(op_diags, list):
            op_diags = []
            op["diagnostics"] = op_diags
        if not any(
            isinstance(d, dict) and d.get("code") == code and d.get("message") == message
            for d in op_diags
        ):
            op_diags.append(diag)
        meta = self._schema_meta(op)
        meta_diags = meta["diagnostics"]
        if not any(
            isinstance(d, dict) and d.get("code") == code and d.get("message") == message
            for d in meta_diags
        ):
            meta_diags.append(dict(diag))
        self.diagnostics.append(dict(diag))

    # -- selectors --------------------------------------------------------

    def refine_operation(self, op: dict[str, Any]) -> None:
        """Attach schema key evidence/selectors to a DML operation in place."""
        if not isinstance(op, dict):
            return
        kind = str(op.get("kind") or "")
        if kind not in _DML_SELECTOR_KINDS:
            op.setdefault("schema_key_evidence", op.get("schema_key_evidence"))
            return
        if kind in ("insert", "insert_select", "replace"):
            self._refine_insert(op, kind)
        else:
            self._refine_update_delete(op, kind)
        # Refine source read selectors (for example INSERT ... SELECT reads) so
        # dependency evidence can prove record/column relationships.
        reads = op.get("reads")
        if isinstance(reads, list):
            for read in reads:
                if not isinstance(read, dict):
                    continue
                rsel = read.get("selector")
                rtable = read.get("table")
                if not isinstance(rsel, dict) or not isinstance(rtable, str) or not rtable:
                    continue
                try:
                    proxy = {
                        "kind": "delete",
                        "database": op.get("database"),
                        "stream": op.get("stream"),
                        "target_database": read.get("database") or op.get("target_database"),
                        "table": rtable,
                        "selector": dict(rsel),
                    }
                    self._refine_update_delete(proxy, "delete")
                    read["selector"] = proxy.get("selector", rsel)
                    if proxy.get("schema_key_evidence") is not None:
                        read["schema_key_evidence"] = proxy.get("schema_key_evidence")
                except Exception:
                    # Keep the raw selector and let dependency analysis treat
                    # the read conservatively rather than losing it.
                    continue

    def _base_evidence(
        self,
        database: str,
        raw_table: Any,
        entry: dict[str, Any] | None,
        key: dict[str, Any] | None,
        status: str,
        reason: str | None = None,
    ) -> dict[str, Any]:
        return {
            "database": database,
            "table": raw_table,
            "resolved_table": entry["name"] if entry else None,
            "table_exists": entry is not None,
            "resolved": entry is not None,
            "key_kind": key["key_kind"] if key else None,
            "key_name": key["name"] if key else None,
            "key_columns": list(key["columns"]) if key else [],
            "source": entry.get("source") if entry else None,
            "evidence": "schema" if key else "where",
            "status": status,
            "reason": reason,
        }

    def _table_context(
        self, op: dict[str, Any], db: str, raw_table: Any
    ) -> tuple[str, dict[str, Any] | None, list[dict[str, Any]], list[dict[str, Any]]]:
        found = self._find_table_entry(db, raw_table)
        if found is None:
            return "", None, [], []
        key_name, entry = found
        return key_name, entry, self._key_candidates(entry), []

    # -- INSERT / REPLACE refinement -------------------------------------

    def _is_insert_select(self, op: dict[str, Any], kind: str, insert: dict[str, Any] | None) -> bool:
        if kind == "insert_select":
            return True
        flags = op.get("flags")
        if isinstance(flags, list) and "insert_select" in flags:
            return True
        if isinstance(insert, dict):
            select_raw = insert.get("select_raw")
            if select_raw:
                return True
            mode = str(insert.get("mode") or "").lower()
            if "select" in mode:
                return True
        return False

    def _refine_insert(self, op: dict[str, Any], kind: str) -> None:
        raw_table = op.get("table")
        selector = op.get("selector") if isinstance(op.get("selector"), dict) else {}
        if raw_table is None and selector:
            raw_table = selector.get("table")
        catalog_db = _norm_database(op.get("database") or op.get("stream"))
        target_db = op.get("target_database")
        effective_db = _norm_database(target_db) if target_db is not None and str(target_db).strip() else catalog_db
        if not effective_db:
            effective_db = self._scoped_database or ""
        raw = selector.get("raw") if isinstance(selector.get("raw"), str) else op.get("raw_excerpt")
        found = self._find_table_entry(effective_db, raw_table)
        entry = found[1] if found else None
        key_name = found[0] if found else ""
        insert = op.get("insert") if isinstance(op.get("insert"), dict) else None
        if insert is None:
            insert = {}
            if kind in ("insert", "replace"):
                op["insert"] = insert
        keys = self._key_candidates(entry) if entry else []
        chosen_key = next((k for k in keys if k["key_kind"] == "primary"), keys[0] if keys else None)

        # INSERT ... SELECT is never a finite static key set.
        if self._is_insert_select(op, kind, insert):
            source_tables: list[str] = []
            for read in op.get("reads") or []:
                if isinstance(read, dict) and read.get("table"):
                    source_tables.append(str(read.get("table")))
            for t in insert.get("source_tables") or []:
                if isinstance(t, str) and t not in source_tables:
                    source_tables.append(t)
            select_raw = insert.get("select_raw") or raw or selector.get("raw")
            new_selector: dict[str, Any] = {
                "type": "subquery_derived",
                "table": raw_table,
                "raw": select_raw,
                "evidence": "schema" if entry else "where",
            }
            if source_tables:
                new_selector["source_tables"] = source_tables
            if insert.get("columns") is not None:
                new_selector["columns"] = list(insert.get("columns") or [])
            op["selector"] = new_selector
            op["row_keys"] = []
            if chosen_key is not None:
                insert["key_columns"] = list(chosen_key["columns"])
            else:
                insert["key_columns"] = []
            op["schema_key_evidence"] = self._base_evidence(
                effective_db,
                raw_table,
                entry,
                chosen_key,
                "subquery_derived",
                "insert_select",
            )
            if entry is None:
                self._add_diagnostic(
                    op,
                    "schema_table_missing",
                    f"schema table missing for {effective_db}.{raw_table}",
                    database=effective_db,
                    table=raw_table,
                )
            return

        if entry is None:
            reason = "schema_table_missing"
            op["selector"] = {
                "type": "unknown",
                "table": raw_table,
                "raw": raw,
                "reason": reason,
            }
            op["row_keys"] = []
            insert["key_columns"] = []
            op["schema_key_evidence"] = self._base_evidence(
                effective_db, raw_table, None, None, "unknown", reason
            )
            self._add_diagnostic(
                op,
                "schema_table_missing",
                f"schema table missing for {effective_db}.{raw_table}",
                database=effective_db,
                table=raw_table,
            )
            return

        if chosen_key is None:
            reason = "schema_no_key"
            op["selector"] = {
                "type": "unknown",
                "table": raw_table,
                "raw": raw,
                "reason": reason,
            }
            op["row_keys"] = []
            insert["key_columns"] = []
            op["schema_key_evidence"] = self._base_evidence(
                effective_db, raw_table, entry, None, "unknown", reason
            )
            self._add_diagnostic(
                op,
                "schema_no_key",
                f"table {effective_db}.{entry['name']} has no primary or unique key",
                database=effective_db,
                table=entry["name"],
            )
            return

        key_columns = list(chosen_key["columns"])
        insert["key_columns"] = key_columns
        columns_raw = insert.get("columns")
        rows = insert.get("rows")
        row_count = insert.get("row_count")
        rows_truncated = bool(insert.get("rows_truncated"))

        def fail_unknown(reason: str, message: str, *, diag_code: str) -> None:
            op["selector"] = {
                "type": "unknown",
                "table": raw_table,
                "raw": raw,
                "reason": reason,
            }
            op["row_keys"] = []
            ev = self._base_evidence(effective_db, raw_table, entry, chosen_key, "unknown", reason)
            ev["insert_key_columns"] = key_columns
            op["schema_key_evidence"] = ev
            self._add_diagnostic(
                op, diag_code, message, database=effective_db, table=entry["name"]
            )

        if rows_truncated or (isinstance(row_count, int) and isinstance(rows, list) and row_count > len(rows)):
            fail_unknown(
                "insert_rows_truncated",
                f"insert into {effective_db}.{entry['name']} has truncated rows; row keys not derived",
                diag_code="insert_rows_truncated",
            )
            return
        if not isinstance(columns_raw, list) or not columns_raw:
            fail_unknown(
                "insert_columns_missing",
                f"insert into {effective_db}.{entry['name']} has no explicit column list; key columns unknown",
                diag_code="insert_key_columns_missing",
            )
            return
        if not isinstance(rows, list):
            fail_unknown(
                "insert_rows_missing",
                f"insert into {effective_db}.{entry['name']} has no parsed row values",
                diag_code="insert_rows_missing",
            )
            return

        # Resolve insert columns to schema key columns (exact then unambiguous CI).
        cleaned_columns = [_clean_identifier(c) for c in columns_raw]
        key_indices: list[int] = []
        missing_cols: list[str] = []
        for key_col in key_columns:
            exact = [idx for idx, c in enumerate(cleaned_columns) if c == key_col]
            if len(exact) == 1:
                key_indices.append(exact[0])
                continue
            if len(exact) > 1:
                missing_cols.append(key_col)
                continue
            low = key_col.lower()
            ci = [idx for idx, c in enumerate(cleaned_columns) if c.lower() == low]
            if len(ci) == 1:
                key_indices.append(ci[0])
            else:
                missing_cols.append(key_col)
        if missing_cols:
            fail_unknown(
                "insert_key_columns_missing",
                f"insert into {effective_db}.{entry['name']} omits key column(s) {', '.join(missing_cols)}",
                diag_code="insert_key_columns_missing",
            )
            return

        row_keys: list[list[dict[str, Any]]] = []
        for row_ord, row in enumerate(rows, 1):
            values: list[dict[str, Any]] = []
            if isinstance(row, dict):
                lower_map: dict[str, list[Any]] = {}
                for k, v in row.items():
                    lower_map.setdefault(_clean_identifier(k).lower(), []).append(v)
                for key_col, idx in zip(key_columns, key_indices):
                    raw_col = cleaned_columns[idx]
                    if raw_col in row:
                        raw_val = row[raw_col]
                    else:
                        candidates = lower_map.get(key_col.lower(), [])
                        raw_val = candidates[0] if len(candidates) == 1 else None
                    if raw_val is None and key_col not in row and not lower_map.get(key_col.lower()):
                        fail_unknown(
                            "insert_row_missing_key_value",
                            f"insert row {row_ord} into {effective_db}.{entry['name']} misses key column {key_col}",
                            diag_code="insert_row_missing_key_value",
                        )
                        return
                    values.append(_norm_value(raw_val))
            elif isinstance(row, (list, tuple)):
                for key_col, idx in zip(key_columns, key_indices):
                    if len(row) <= idx:
                        fail_unknown(
                            "insert_row_missing_key_value",
                            f"insert row {row_ord} into {effective_db}.{entry['name']} misses value for key column {key_col}",
                            diag_code="insert_row_missing_key_value",
                        )
                        return
                    values.append(_norm_value(row[idx]))
            else:
                fail_unknown(
                    "insert_row_missing_key_value",
                    f"insert row {row_ord} into {effective_db}.{entry['name']} is malformed",
                    diag_code="insert_row_missing_key_value",
                )
                return
            for key_col, value in zip(key_columns, values):
                if not _is_literal_value(value):
                    fail_unknown(
                        "insert_key_value_not_literal",
                        f"insert row {row_ord} into {effective_db}.{entry['name']} has non-literal key value for {key_col}",
                        diag_code="insert_key_value_not_literal",
                    )
                    return
            row_keys.append(values)

        truncated = False
        original_count = row_count if isinstance(row_count, int) else len(row_keys)
        bounded = row_keys
        if len(bounded) > self._max_in_values:
            bounded = bounded[: self._max_in_values]
            truncated = True
        value_sets = [list(vals) for vals in bounded]
        op["row_keys"] = [list(vals) for vals in bounded]
        if len(bounded) == 1:
            sel_type = "exact_single_key" if len(key_columns) == 1 else "exact_composite_key"
            selector_out = {
                "type": sel_type,
                "table": raw_table,
                "key_columns": key_columns,
                "key_values": list(bounded[0]),
                "evidence": "schema",
                "key_kind": chosen_key["key_kind"],
                "raw": raw,
            }
        else:
            selector_out = {
                "type": "finite_key_set",
                "table": raw_table,
                "key_columns": key_columns,
                "value_sets": value_sets,
                "truncated": truncated,
                "original_count": original_count,
                "evidence": "schema",
                "key_kind": chosen_key["key_kind"],
                "raw": raw,
            }
        op["selector"] = selector_out
        ev = self._base_evidence(
            effective_db,
            raw_table,
            entry,
            chosen_key,
            selector_out["type"],
            "insert_rows_truncated" if truncated else None,
        )
        ev["insert_key_columns"] = key_columns
        ev["row_key_count"] = len(bounded)
        op["schema_key_evidence"] = ev

    # -- UPDATE / DELETE refinement --------------------------------------

    def _refine_update_delete(self, op: dict[str, Any], kind: str) -> None:
        raw_table = op.get("table")
        selector = op.get("selector") if isinstance(op.get("selector"), dict) else {}
        if raw_table is None and selector:
            raw_table = selector.get("table")
        catalog_db = _norm_database(op.get("database") or op.get("stream"))
        target_db = op.get("target_database")
        effective_db = _norm_database(target_db) if target_db is not None and str(target_db).strip() else catalog_db
        if not effective_db:
            effective_db = self._scoped_database or ""
        stype = str(selector.get("type") or "")
        raw = selector.get("raw") if isinstance(selector.get("raw"), str) else None
        raw_predicate = selector.get("predicate_raw") if isinstance(selector.get("predicate_raw"), str) else raw

        # Idempotence: selectors already refined from schema are preserved.
        if stype in ("exact_single_key", "exact_composite_key", "finite_key_set") and selector.get(
            "evidence"
        ) == "schema":
            if op.get("schema_key_evidence") is None:
                found = self._find_table_entry(effective_db, raw_table)
                entry = found[1] if found else None
                key = self._resolve_key_any(effective_db, raw_table) if entry else None
                op["schema_key_evidence"] = self._base_evidence(
                    effective_db, raw_table, entry, key, stype, None
                )
            return
        if stype == "range" and selector.get("evidence") == "schema":
            if op.get("schema_key_evidence") is None:
                found = self._find_table_entry(effective_db, raw_table)
                entry = found[1] if found else None
                key = self._resolve_key_any(effective_db, raw_table) if entry else None
                op["schema_key_evidence"] = self._base_evidence(
                    effective_db, raw_table, entry, key, stype, None
                )
            return

        found = self._find_table_entry(effective_db, raw_table)
        if found is None:
            entry = None
            keys: list[dict[str, Any]] = []
        else:
            entry = found[1]
            keys = self._key_candidates(entry)
        chosen_key = next((k for k in keys if k["key_kind"] == "primary"), keys[0] if keys else None)

        if entry is None:
            self._add_diagnostic(
                op,
                "schema_table_missing",
                f"schema table missing for {effective_db}.{raw_table}",
                database=effective_db,
                table=raw_table,
            )

        flags = op.get("flags") if isinstance(op.get("flags"), list) else []
        flag_set = {str(f).lower() for f in flags}

        # Derived selectors from parser / flags.
        if stype == "join_derived" or "multi_table" in flag_set or any("join" in f for f in flag_set):
            columns = list(selector.get("columns") or [])
            out = {
                "type": "join_derived",
                "table": raw_table,
                "raw": raw,
                "evidence": "where",
            }
            if columns:
                out["columns"] = columns
            if selector.get("source_tables") is not None:
                out["source_tables"] = selector.get("source_tables")
            op["selector"] = out
            op["schema_key_evidence"] = self._base_evidence(
                effective_db, raw_table, entry, chosen_key, "join_derived", "join"
            )
            return
        if stype == "subquery_derived" or any("subquery" in f for f in flag_set):
            columns = list(selector.get("columns") or [])
            out = {
                "type": "subquery_derived",
                "table": raw_table,
                "raw": raw,
                "evidence": "where",
            }
            if columns:
                out["columns"] = columns
            if selector.get("source_tables") is not None:
                out["source_tables"] = selector.get("source_tables")
            op["selector"] = out
            op["schema_key_evidence"] = self._base_evidence(
                effective_db, raw_table, entry, chosen_key, "subquery_derived", "subquery"
            )
            return

        where_raw = selector.get("where")
        analysis = _ConditionAnalysis()
        ast_present = False
        if where_raw is not None:
            ast_present = True
            analysis = _analyze_ast(where_raw)
        else:
            raw_sql = None
            for key in ("where_sql", "where_raw"):
                val = selector.get(key)
                if isinstance(val, str) and val.strip():
                    raw_sql = val
                    break
            if raw_sql is None and isinstance(raw, str) and stype == "predicate":
                low = raw.strip().lower()
                if low and not re.match(r"^(update|delete|insert|replace|select|with)\b", low):
                    if any(sym in raw for sym in ("=", "<", ">", "in ", "is ", "between", " like ")):
                        raw_sql = raw
            if raw_sql is not None:
                parsed = _parse_where_sql(raw_sql)
                if parsed is not None:
                    analysis = _analyze_ast(parsed)
                    ast_present = True

        # Structured fallback fields from parser.
        structured_used = False
        if not ast_present or not analysis.recognized:
            eq_field = selector.get("equality_columns")
            eq_values_field = (
                selector.get("equality_values")
                if selector.get("equality_values") is not None
                else selector.get("equalities")
            )
            if isinstance(eq_field, dict):
                for col, val in eq_field.items():
                    col_ref = _extract_column_ref(col)
                    if col_ref:
                        analysis.add_column(col_ref)
                        analysis.equalities.append((col_ref, _norm_value(val)))
                        analysis.recognized = True
                        structured_used = True
            elif isinstance(eq_field, list):
                for item in eq_field:
                    if isinstance(item, dict):
                        col_ref = _extract_column_ref(item)
                        if col_ref:
                            analysis.add_column(col_ref)
                            val = item.get("value")
                            if val is not None:
                                analysis.equalities.append((col_ref, _norm_value(val)))
                                analysis.recognized = True
                            structured_used = True
                    elif isinstance(item, str):
                        col_ref = _extract_column_ref(item)
                        if col_ref:
                            analysis.add_column(col_ref)
                            if isinstance(eq_values_field, dict) and item in eq_values_field:
                                analysis.equalities.append((col_ref, _norm_value(eq_values_field[item])))
                                analysis.recognized = True
                            elif isinstance(eq_values_field, list):
                                for ev in eq_values_field:
                                    if isinstance(ev, dict) and _extract_column_ref(ev) == col_ref and ev.get("value") is not None:
                                        analysis.equalities.append((col_ref, _norm_value(ev.get("value"))))
                                        analysis.recognized = True
                            structured_used = True
            in_field = selector.get("in_values")
            if isinstance(in_field, dict):
                for col, vals in in_field.items():
                    col_ref = _extract_column_ref(col)
                    if col_ref and isinstance(vals, (list, tuple)):
                        analysis.add_column(col_ref)
                        analysis.in_predicates.append(
                            {
                                "column": col_ref,
                                "values": [_norm_value(v) for v in vals],
                                "tuple_values": [],
                                "negated": False,
                                "truncated": bool(selector.get("truncated")),
                                "original_count": selector.get("original_count"),
                            }
                        )
                        analysis.recognized = True
                        structured_used = True
                    elif col_ref and not isinstance(vals, (list, tuple)):
                        analysis.add_column(col_ref)
                        analysis.in_predicates.append(
                            {
                                "column": col_ref,
                                "values": [_norm_value(vals)],
                                "tuple_values": [],
                                "negated": False,
                                "truncated": False,
                                "original_count": None,
                            }
                        )
                        analysis.recognized = True
                        structured_used = True
            elif isinstance(in_field, list):
                for item in in_field:
                    if isinstance(item, dict):
                        col_ref = _extract_column_ref(item)
                        vals = item.get("values")
                        if col_ref and isinstance(vals, (list, tuple)):
                            analysis.add_column(col_ref)
                            analysis.in_predicates.append(
                                {
                                    "column": col_ref,
                                    "values": [_norm_value(v) for v in vals],
                                    "tuple_values": [],
                                    "negated": bool(item.get("negated")),
                                    "truncated": bool(item.get("truncated")),
                                    "original_count": item.get("original_count"),
                                }
                            )
                            analysis.recognized = True
                            structured_used = True
            existing_columns = selector.get("columns")
            if isinstance(existing_columns, list):
                for c in existing_columns:
                    analysis.add_column(_extract_column_ref(c))

        if ast_present:
            analysis.has_where = True

        if analysis.has_subquery:
            out = {
                "type": "subquery_derived",
                "table": raw_table,
                "raw": raw,
                "evidence": "where",
            }
            if analysis.columns or selector.get("columns"):
                out["columns"] = list(analysis.columns) or list(selector.get("columns") or [])
            op["selector"] = out
            op["schema_key_evidence"] = self._base_evidence(
                effective_db, raw_table, entry, chosen_key, "subquery_derived", "subquery"
            )
            return
        if analysis.has_join:
            out = {
                "type": "join_derived",
                "table": raw_table,
                "raw": raw,
                "evidence": "where",
            }
            if analysis.columns or selector.get("columns"):
                out["columns"] = list(analysis.columns) or list(selector.get("columns") or [])
            op["selector"] = out
            op["schema_key_evidence"] = self._base_evidence(
                effective_db, raw_table, entry, chosen_key, "join_derived", "join"
            )
            return

        has_condition = bool(
            analysis.recognized
            or analysis.equalities
            or analysis.in_predicates
            or analysis.ranges
            or analysis.null_predicates
            or analysis.has_where
            or raw_predicate
            or selector.get("equality_columns")
            or selector.get("in_values")
        )
        if not has_condition:
            if stype == "unknown":
                reason = str(selector.get("reason") or "selector_unresolved")
                op["selector"] = {
                    "type": "unknown",
                    "table": raw_table,
                    "raw": raw,
                    "reason": reason,
                }
                op["schema_key_evidence"] = self._base_evidence(
                    effective_db, raw_table, entry, chosen_key, "unknown", reason
                )
                return
            # No WHERE clause at all.
            out = {"type": "all_rows", "table": raw_table, "raw": raw, "evidence": "where"}
            op["selector"] = out
            op["schema_key_evidence"] = self._base_evidence(
                effective_db, raw_table, entry, chosen_key, "all_rows", "no_where"
            )
            return

        if analysis.has_or:
            self._set_predicate(
                op,
                raw_table,
                raw_predicate or raw,
                where_raw if isinstance(where_raw, (dict, list)) else None,
                analysis,
                effective_db,
                entry,
                chosen_key,
                reason="or_predicate",
            )
            return

        equality_columns: list[str] = []
        equality_values: list[Any] = []
        conflicts = False
        for col_raw, value in analysis.equalities:
            if col_raw in equality_columns:
                idx = equality_columns.index(col_raw)
                if _value_key(equality_values[idx]) != _value_key(value):
                    conflicts = True
                continue
            equality_columns.append(col_raw)
            equality_values.append(value)

        # Extra null predicates prevent exact classification.
        null_pred_set = {c.lower() for c in analysis.null_predicates}

        def lookup_key_value(raw_col_name: str) -> str | None:
            if entry is None:
                return None
            return self._find_column(entry, raw_col_name)

        # Map equalities by canonical schema column (if schema is known).
        eq_by_canon: dict[str, dict[str, Any]] = {}
        eq_raw_by_canon: dict[str, str] = {}
        eq_conflict = conflicts
        if entry is not None:
            for raw_col, value in zip(equality_columns, equality_values):
                canon = lookup_key_value(raw_col)
                if canon is None:
                    continue
                if canon in eq_by_canon and _value_key(eq_by_canon[canon]) != _value_key(value):
                    eq_conflict = True
                    continue
                eq_by_canon[canon] = value
                eq_raw_by_canon[canon] = raw_col
        else:
            for raw_col, value in zip(equality_columns, equality_values):
                eq_by_canon[raw_col] = value
                eq_raw_by_canon[raw_col] = raw_col

        # 1. Exact single/composite key from complete AND equalities.
        if entry is not None and keys and not eq_conflict:
            for candidate in keys:
                key_cols = candidate["columns"]
                if not key_cols:
                    continue
                key_col_set = {str(kc).lower() for kc in key_cols}
                if not all(kc in eq_by_canon for kc in key_cols):
                    continue
                # Any duplicate raw null predicate on a key column? Already not equality.
                values = [eq_by_canon[kc] for kc in key_cols]
                if not all(_is_literal_value(v) for v in values):
                    continue
                if any(kc.lower() in null_pred_set for kc in key_cols):
                    continue
                # The complete key equality identifies at most one row; extra
                # predicates make the match conditional rather than an
                # unconditional exact selector (important for lineage proof).
                extra_condition = bool(
                    analysis.has_extra_predicate
                    or analysis.in_predicates
                    or analysis.ranges
                    or analysis.null_predicates
                    or any(
                        (lookup_key_value(c) is None)
                        or (str(lookup_key_value(c)).lower() not in key_col_set)
                        for c in equality_columns
                    )
                )
                sel_type = "exact_single_key" if len(key_cols) == 1 else "exact_composite_key"
                selector_out = {
                    "type": sel_type,
                    "table": raw_table,
                    "key_columns": list(key_cols),
                    "key_values": values,
                    "evidence": "schema",
                    "key_kind": candidate["key_kind"],
                    "raw": raw_predicate or raw,
                }
                if extra_condition:
                    selector_out["conditional"] = True
                    selector_out["extra_predicates"] = True
                op["selector"] = selector_out
                ev = self._base_evidence(
                    effective_db, raw_table, entry, candidate, sel_type, None
                )
                ev["raw_key_columns"] = [eq_raw_by_canon.get(kc, kc) for kc in key_cols]
                op["schema_key_evidence"] = ev
                return

        # 2. Finite key set from IN (single-column key, tuple IN, or cartesian IN).
        if (
            entry is not None
            and keys
            and not analysis.has_extra_predicate
            and not analysis.ranges
            and not analysis.null_predicates
            and not any(p.get("negated") for p in analysis.in_predicates)
        ):
            finite = self._derive_finite_in(entry, keys, analysis)
            if finite is not None:
                candidate, value_sets, truncated, original_count, reason = finite
                key_cols = list(candidate["columns"])
                key_col_set = {str(kc).lower() for kc in key_cols}
                extra_condition = bool(
                    analysis.has_extra_predicate
                    or analysis.ranges
                    or analysis.null_predicates
                    or any(
                        (lookup_key_value(c) is None)
                        or (str(lookup_key_value(c)).lower() not in key_col_set)
                        for c in equality_columns
                    )
                    or any(
                        isinstance(p.get("column"), str)
                        and (
                            lookup_key_value(str(p.get("column"))) is None
                            or str(lookup_key_value(str(p.get("column")))).lower() not in key_col_set
                        )
                        for p in analysis.in_predicates
                    )
                )
                bounded_sets = [list(v) for v in value_sets[: self._max_in_values]]
                if len(value_sets) > self._max_in_values:
                    truncated = True
                selector_out = {
                    "type": "finite_key_set",
                    "table": raw_table,
                    "key_columns": key_cols,
                    "value_sets": bounded_sets,
                    "truncated": bool(truncated),
                    "original_count": int(original_count)
                    if isinstance(original_count, int)
                    else len(value_sets),
                    "evidence": "schema",
                    "key_kind": candidate["key_kind"],
                    "raw": raw_predicate or raw,
                }
                if extra_condition:
                    selector_out["conditional"] = True
                    selector_out["extra_predicates"] = True
                op["selector"] = selector_out
                ev = self._base_evidence(
                    effective_db, raw_table, entry, candidate, "finite_key_set", reason
                )
                op["schema_key_evidence"] = ev
                return

        # 3. Key range.
        if entry is not None and keys and analysis.ranges:
            for candidate in keys:
                key_cols = candidate["columns"]
                if not key_cols:
                    continue
                range_cols = []
                for rng in analysis.ranges:
                    canon = lookup_key_value(str(rng.get("column") or ""))
                    if canon == key_cols[0]:
                        range_cols.append((rng, canon))
                if range_cols:
                    selector_out = {
                        "type": "range",
                        "table": raw_table,
                        "key_columns": list(key_cols),
                        "predicate_raw": raw_predicate or raw,
                        "evidence": "schema",
                        "key_kind": candidate["key_kind"],
                        "raw": raw,
                    }
                    op["selector"] = selector_out
                    op["schema_key_evidence"] = self._base_evidence(
                        effective_db, raw_table, entry, candidate, "range", None
                    )
                    return

        # 4. Partial-key or non-key predicate: never invent exactness.
        reason = "predicate"
        if entry is None:
            reason = "schema_table_missing"
        elif keys:
            partial = any(
                lookup_key_value(c) in {kc for kc in candidate["columns"]}
                for c in equality_columns
                for candidate in keys
            )
            if analysis.null_predicates or any(
                _is_null_value(v) for v in equality_values
            ):
                reason = "null_predicate_not_exact"
            elif partial:
                reason = "partial_or_incomplete_key"
            else:
                reason = "non_key_predicate"
        self._set_predicate(
            op,
            raw_table,
            raw_predicate or raw,
            where_raw if isinstance(where_raw, (dict, list)) else None,
            analysis,
            effective_db,
            entry,
            chosen_key,
            reason=reason,
            equality_columns_override=equality_columns,
            in_values_override=analysis.in_predicates,
        )
        if structured_used:
            ev = op.get("schema_key_evidence")
            if isinstance(ev, dict):
                ev["structured_selector_fields"] = True

    def _derive_finite_in(
        self,
        entry: dict[str, Any],
        keys: list[dict[str, Any]],
        analysis: _ConditionAnalysis,
    ) -> tuple[dict[str, Any], list[list[dict[str, Any]]], bool, int | None, str] | None:
        positive_ins = [p for p in analysis.in_predicates if not p.get("negated")]
        if not positive_ins:
            return None
        # Conflicting equality on key columns? Don't claim a finite set.
        eq_by_canon: dict[str, dict[str, Any]] = {}
        for raw_col, value in analysis.equalities:
            canon = self._find_column(entry, raw_col)
            if canon is None:
                continue
            if canon in eq_by_canon and _value_key(eq_by_canon[canon]) != _value_key(value):
                return None
            eq_by_canon[canon] = value

        def literal_set(values: list[Any]) -> list[dict[str, Any]] | None:
            if not values:
                return None
            out: list[dict[str, Any]] = []
            for v in values:
                if not isinstance(v, dict):
                    return None
                if not _is_literal_value(v):
                    return None
                out.append(v)
            return out

        def bounded(
            value_sets: list[list[dict[str, Any]]],
            truncated_in: bool,
            original_count: int | None,
        ) -> tuple[list[list[dict[str, Any]]], bool, int]:
            original = original_count if isinstance(original_count, int) else len(value_sets)
            truncated = bool(truncated_in) or (isinstance(original_count, int) and original_count > len(value_sets))
            if len(value_sets) > self._max_in_values:
                value_sets = value_sets[: self._max_in_values]
                truncated = True
            if original < len(value_sets):
                original = len(value_sets)
            return value_sets, truncated, original

        for candidate in keys:
            key_cols = candidate["columns"]
            if not key_cols:
                continue
            # Single-column key IN.
            if len(key_cols) == 1:
                kc = key_cols[0]
                for pred in positive_ins:
                    col = pred.get("column")
                    if not isinstance(col, str):
                        continue
                    canon = self._find_column(entry, col)
                    if canon != kc:
                        continue
                    if kc in eq_by_canon:
                        # equality + IN on the same key: let exact path handle it
                        continue
                    vals = literal_set(pred.get("values") or [])
                    if vals is None:
                        continue
                    value_sets = [[v] for v in vals]
                    value_sets, truncated, original = bounded(
                        value_sets,
                        bool(pred.get("truncated")),
                        pred.get("original_count") if isinstance(pred.get("original_count"), int) else None,
                    )
                    return candidate, value_sets, truncated, original, None
            # Composite key: tuple IN or cartesian per-column IN.
            if len(key_cols) > 1:
                tuple_sets: list[list[dict[str, Any]]] | None = None
                tuple_truncated = False
                tuple_original: int | None = None
                for pred in positive_ins:
                    col = pred.get("column")
                    tvals = pred.get("tuple_values") or []
                    if not isinstance(col, (list, tuple)) or not tvals:
                        continue
                    resolved_cols = [self._find_column(entry, c) for c in col if isinstance(c, str)]
                    # Map tuple positions to key order; accept only same set.
                    if any(c is None for c in resolved_cols) or set(resolved_cols) != set(key_cols):
                        continue
                    if len(resolved_cols) != len(key_cols):
                        continue
                    order = [resolved_cols.index(kc) for kc in key_cols]
                    built: list[list[dict[str, Any]]] = []
                    ok = True
                    for row_vals in tvals:
                        if not isinstance(row_vals, list) or len(row_vals) != len(key_cols):
                            ok = False
                            break
                        vals = [_norm_value(row_vals[pos]) for pos in order]
                        if not all(_is_literal_value(v) for v in vals):
                            ok = False
                            break
                        built.append(vals)
                    if not ok:
                        continue
                    tuple_sets, tuple_truncated, tuple_original = bounded(
                        built,
                        bool(pred.get("truncated")),
                        pred.get("original_count")
                        if isinstance(pred.get("original_count"), int)
                        else None,
                    )
                    break
                if tuple_sets is not None:
                    return candidate, tuple_sets, tuple_truncated, tuple_original, None
                # Each key column has its own IN list: bounded cartesian product.
                per_col: dict[str, list[dict[str, Any]]] = {}
                per_col_truncated = False
                for kc in key_cols:
                    for pred in positive_ins:
                        col = pred.get("column")
                        if not isinstance(col, str):
                            continue
                        if self._find_column(entry, col) != kc:
                            continue
                        vals = literal_set(pred.get("values") or [])
                        if vals is None:
                            per_col = {}
                            break
                        if pred.get("truncated"):
                            per_col_truncated = True
                        per_col[kc] = vals
                        break
                if len(per_col) == len(key_cols):
                    original = 1
                    for kc in key_cols:
                        original *= len(per_col[kc])
                    sets: list[list[dict[str, Any]]] = [[]]
                    truncated = per_col_truncated
                    for kc in key_cols:
                        next_sets: list[list[dict[str, Any]]] = []
                        for prefix in sets:
                            for v in per_col[kc]:
                                if len(next_sets) >= self._max_in_values:
                                    truncated = True
                                    break
                                next_sets.append(prefix + [v])
                            if truncated:
                                break
                        sets = next_sets
                        if truncated:
                            break
                    # Bound is applied by caller too; preserve original count.
                    return candidate, sets, truncated, original, None
        return None

    def _set_predicate(
        self,
        op: dict[str, Any],
        raw_table: Any,
        raw: Any,
        where: Any,
        analysis: _ConditionAnalysis,
        effective_db: str,
        entry: dict[str, Any] | None,
        chosen_key: dict[str, Any] | None,
        *,
        reason: str,
        equality_columns_override: list[str] | None = None,
        in_values_override: list[dict[str, Any]] | None = None,
    ) -> None:
        eq_cols = list(equality_columns_override if equality_columns_override is not None else [c for c, _ in analysis.equalities])
        if equality_columns_override is None:
            # include any parser-provided equality_columns without conflicting values
            pass
        in_values_map: dict[str, list[dict[str, Any]]] = {}
        source_ins = in_values_override if in_values_override is not None else analysis.in_predicates
        for pred in source_ins:
            col = pred.get("column")
            vals = pred.get("values") or []
            if isinstance(col, str):
                in_values_map.setdefault(col, []).extend(vals)
        columns = list(analysis.columns)
        for col in eq_cols:
            if col not in columns:
                columns.append(col)
        for col in in_values_map:
            if col not in columns:
                columns.append(col)
        selector_out = {
            "type": "predicate",
            "table": raw_table,
            "where": where,
            "columns": columns,
            "raw": raw,
            "equality_columns": eq_cols,
            "in_values": in_values_map,
            "evidence": "where",
        }
        op["selector"] = selector_out
        op["schema_key_evidence"] = self._base_evidence(
            effective_db, raw_table, entry, chosen_key, "predicate", reason
        )

    # -- DDL application --------------------------------------------------

    def _table_name_and_db(
        self, ddl: dict[str, Any] | None, op: dict[str, Any], default_db: str
    ) -> tuple[str, str]:
        db = default_db
        raw_table: Any = None
        if isinstance(ddl, dict):
            raw_table = ddl.get("table")
        if raw_table is None:
            raw_table = op.get("table")
        if raw_table is None:
            return db, ""
        raw_text = str(raw_table).strip()
        parts = _split_qualified_ident(raw_text)
        if len(parts) >= 2:
            qualified_db = _norm_database(parts[-2])
            if qualified_db:
                db = qualified_db
                if db not in self._databases:
                    self._databases[db] = {}
                    self._versions.setdefault(db, 0)
        name = parts[-1] if parts else _unbacktick_table(raw_text)
        return db, name

    def _database_digest(self, database: str) -> str:
        db = _norm_database(database)
        version = self._versions.get(db, 0)
        key = (db, version)
        cached = self._digest_cache.get(key)
        if cached is not None:
            return cached
        payload = {
            "database": db,
            "tables": self._databases.get(db, {}),
            "version": version,
        }
        digest = sha256_text(canonical_json(payload))
        self._digest_cache[key] = digest
        return digest

    def snapshot_digest(self) -> str:
        """Deterministic digest of the current schema state (cached per version)."""
        if self._scoped_database:
            return self._database_digest(self._scoped_database)
        version_key = tuple(
            (db, self._versions.get(db, 0)) for db in sorted(self._databases)
        )
        cached = self._snapshot_cache.get(version_key)
        if cached is not None:
            return cached
        payload = {
            db: {"tables": self._databases.get(db, {}), "version": self._versions.get(db, 0)}
            for db in sorted(self._databases)
        }
        digest = sha256_text(canonical_json(payload))
        self._snapshot_cache[version_key] = digest
        return digest

    def apply_operation(self, op: dict[str, Any]) -> None:
        """Evolve schema state from a DDL operation and record schema metadata."""
        if not isinstance(op, dict):
            return
        kind = str(op.get("kind") or "")
        ddl = op.get("ddl") if isinstance(op.get("ddl"), dict) else None
        effective_db = self._effective_database(op)
        meta = self._schema_meta(op)
        meta["database"] = effective_db

        if kind in _DML_SELECTOR_KINDS and op.get("selector") is not None and op.get("schema_key_evidence") is None:
            self.refine_operation(op)
            meta = self._schema_meta(op)
            meta["database"] = effective_db
        elif kind in _DML_SELECTOR_KINDS:
            op.setdefault("schema_key_evidence", None)

        changed = False
        action = kind if kind in _DDL_KINDS else (str(ddl.get("action") or "") if ddl else "")
        target_db = effective_db
        if action in ("create_table", "alter_table", "drop_table", "truncate", "create_index", "drop_index"):
            if ddl and ddl.get("table") is not None:
                parts = _split_qualified_ident(ddl.get("table"))
                if len(parts) >= 2 and _norm_database(parts[-2]):
                    target_db = _norm_database(parts[-2])
                    if target_db not in self._databases:
                        self._databases[target_db] = {}
                        self._versions.setdefault(target_db, 0)
            changed = self._apply_ddl(op, action, ddl, effective_db)
        meta["schema_version"] = SCHEMA_VERSION
        meta["database"] = target_db
        meta["version"] = self._versions.get(target_db, 0)
        meta["digest"] = self._database_digest(target_db)
        meta["snapshot_digest"] = self.snapshot_digest()
        meta["changed"] = bool(changed)
        table_raw = None
        if ddl and ddl.get("table") is not None:
            table_raw = ddl.get("table")
        if table_raw is None:
            table_raw = op.get("table")
        entry_found = self._find_table_entry(target_db, table_raw) if table_raw else None
        meta["table_exists"] = entry_found is not None
        op.setdefault("schema_key_evidence", None)

    def _apply_ddl(
        self,
        op: dict[str, Any],
        action: str,
        ddl: dict[str, Any] | None,
        default_db: str,
    ) -> bool:
        if ddl is None:
            self._add_diagnostic(
                op,
                "ddl_missing",
                f"{action} operation has no parsed ddl object",
                database=default_db,
            )
            return False
        if action == "create_table":
            return self._apply_create_table(op, ddl, default_db)
        if action == "drop_table":
            return self._apply_drop_table(op, ddl, default_db)
        if action == "alter_table":
            return self._apply_alter_table(op, ddl, default_db)
        if action == "truncate":
            # TRUNCATE removes rows only; key/schema structure is unchanged.
            return False
        if action == "create_index":
            return self._apply_create_index(op, ddl, default_db)
        if action == "drop_index":
            return self._apply_drop_index(op, ddl, default_db)
        return False

    def _mark_changed(self, db: str) -> None:
        if db not in self._databases:
            self._databases[db] = {}
        self._versions[db] = self._versions.get(db, 0) + 1

    def _apply_create_table(self, op: dict[str, Any], ddl: dict[str, Any], default_db: str) -> bool:
        db, table_name = self._table_name_and_db(ddl, op, default_db)
        if not table_name:
            self._add_diagnostic(
                op, "create_table_parse_error", "CREATE TABLE ddl has no table name", database=db
            )
            return False
        existing = self._find_table_entry(db, table_name)
        if existing is not None:
            if not ddl.get("if_not_exists"):
                self._add_diagnostic(
                    op,
                    "create_table_exists",
                    f"table {db}.{existing[1]['name']} already exists; CREATE TABLE ignored",
                    database=db,
                    table=existing[1]["name"],
                )
            return False
        create_def = ddl.get("create_table")
        if not isinstance(create_def, dict):
            self._add_diagnostic(
                op,
                "create_table_definition_missing",
                f"CREATE TABLE {table_name!r} has no create_table definition",
                database=db,
                table=table_name,
            )
            return False
        table, diags = _normalize_table_definition(table_name, create_def, source="migration")
        for diag in diags:
            self._add_diagnostic(
                op,
                str(diag.get("code", "create_table_warning")),
                str(diag.get("message", "create table warning")),
                severity=str(diag.get("severity", "warning")),
                database=db,
                table=table_name,
            )
        self._databases.setdefault(db, {})[table_name] = table
        self._mark_changed(db)
        return True

    def _apply_drop_table(self, op: dict[str, Any], ddl: dict[str, Any], default_db: str) -> bool:
        db, main_name = self._table_name_and_db(ddl, op, default_db)
        names: list[str] = []
        raw_tables = ddl.get("tables")
        if isinstance(raw_tables, list):
            for item in raw_tables:
                parts = _split_qualified_ident(item)
                if parts:
                    names.append(parts[-1])
        elif isinstance(raw_tables, str):
            parts = _split_qualified_ident(raw_tables)
            if parts:
                names.append(parts[-1])
        if main_name:
            names.append(main_name)
        if not names:
            self._add_diagnostic(
                op, "drop_table_parse_error", "DROP TABLE ddl has no table name", database=db
            )
            return False
        changed = False
        seen: set[str] = set()
        for name in names:
            key = name.lower()
            if key in seen:
                continue
            seen.add(key)
            found = self._find_table_entry(db, name)
            if found is None:
                if not ddl.get("if_exists"):
                    self._add_diagnostic(
                        op,
                        "drop_table_missing",
                        f"DROP TABLE target {db}.{name} does not exist",
                        database=db,
                        table=name,
                    )
                continue
            key_name, _entry = found
            self._databases[db].pop(key_name, None)
            changed = True
        if changed:
            self._mark_changed(db)
        return changed

    def _apply_alter_table(self, op: dict[str, Any], ddl: dict[str, Any], default_db: str) -> bool:
        db, table_name = self._table_name_and_db(ddl, op, default_db)
        found = self._find_table_entry(db, table_name)
        if found is None:
            self._add_diagnostic(
                op,
                "alter_table_missing",
                f"ALTER TABLE target {db}.{table_name} does not exist",
                database=db,
                table=table_name,
            )
            return False
        table_key, table = found
        specs = ddl.get("alter_specs")
        if specs is None:
            specs = ddl.get("specs")
        if specs is None:
            specs = []
        if not isinstance(specs, list):
            self._add_diagnostic(
                op,
                "unsupported_alter_specs_format",
                f"ALTER TABLE {db}.{table['name']} alter_specs is not a list",
                database=db,
                table=table["name"],
            )
            return False
        changed_any = False
        renamed_to: str | None = None
        for spec in specs:
            changed, rename_to = self._apply_alter_spec(table, spec, db, op)
            changed_any = changed_any or changed
            if rename_to:
                # Rename table mapping immediately so subsequent specs/bookkeeping
                # address the new name; update referencing foreign keys in db.
                old_name = table["name"]
                new_name = rename_to
                self._databases[db].pop(table_key, None)
                table["name"] = new_name
                self._databases[db][new_name] = table
                table_key = new_name
                renamed_to = new_name
                self._rename_foreign_key_refs(db, old_name, new_name)
        if changed_any:
            # Keep PK columns NOT NULL as MariaDB semantics require.
            pk = set(table.get("primary_key", []))
            for col in table.get("columns", []):
                if col.get("name") in pk:
                    col["nullable"] = False
            self._mark_changed(db)
        _ = renamed_to
        return changed_any

    def _rename_foreign_key_refs(self, db: str, old_name: str, new_name: str) -> None:
        tables = self._databases.get(db, {})
        for tbl in tables.values():
            for fk in tbl.get("foreign_keys", []):
                ref = fk.get("ref_table")
                if isinstance(ref, str):
                    parts = _split_qualified_ident(ref)
                    short = parts[-1] if parts else ref
                    if short == old_name:
                        fk["ref_table"] = new_name
                    elif short.lower() == old_name.lower():
                        # only replace case-insensitive exact match if unique
                        fk["ref_table"] = new_name

    def _spec_action(self, spec: dict[str, Any]) -> tuple[str, str | None]:
        raw_action = None
        for key in ("action", "op", "kind", "type", "spec", "operation"):
            val = spec.get(key)
            if isinstance(val, str) and val.strip():
                raw_action = val.strip().lower().replace("-", "_").replace(" ", "_")
                break
        sub_kind = spec.get("kind") if isinstance(spec.get("kind"), str) else None
        if raw_action is None:
            return "", sub_kind
        # Handle generic add/drop with sub-kind.
        if raw_action in ("add", "drop") and sub_kind:
            sk = str(sub_kind).strip().lower().replace("-", "_").replace(" ", "_")
            raw_action = f"{raw_action}_{sk}"
        aliases = {
            "add_column": "add_column",
            "add_col": "add_column",
            "column_add": "add_column",
            "drop_column": "drop_column",
            "drop_col": "drop_column",
            "column_drop": "drop_column",
            "modify_column": "modify_column",
            "modify_col": "modify_column",
            "column_modify": "modify_column",
            "change_type": "modify_column",
            "change_column": "change_column",
            "change_col": "change_column",
            "column_change": "change_column",
            "rename_column": "rename_column",
            "rename_col": "rename_column",
            "column_rename": "rename_column",
            "add_primary_key": "add_primary_key",
            "add_primary": "add_primary_key",
            "primary_key_add": "add_primary_key",
            "add_pk": "add_primary_key",
            "drop_primary_key": "drop_primary_key",
            "drop_primary": "drop_primary_key",
            "primary_key_drop": "drop_primary_key",
            "drop_pk": "drop_primary_key",
            "add_unique_key": "add_unique_key",
            "add_unique": "add_unique_key",
            "add_unique_index": "add_unique_key",
            "unique_key_add": "add_unique_key",
            "add_key": "add_key",
            "add_index": "add_key",
            "key_add": "add_key",
            "index_add": "add_key",
            "drop_key": "drop_index",
            "drop_index": "drop_index",
            "key_drop": "drop_index",
            "index_drop": "drop_index",
            "drop_unique_key": "drop_unique_key",
            "drop_unique": "drop_index",
            "add_foreign_key": "add_foreign_key",
            "add_fk": "add_foreign_key",
            "foreign_key_add": "add_foreign_key",
            "add_constraint": "add_foreign_key",
            "drop_foreign_key": "drop_foreign_key",
            "drop_fk": "drop_foreign_key",
            "foreign_key_drop": "drop_foreign_key",
            "rename_table": "rename_table",
            "table_rename": "rename_table",
            "rename": "rename_table",
            "option": "noop_option",
            "options": "noop_option",
            "table_option": "noop_option",
            "engine": "noop_option",
            "charset": "noop_option",
            "character_set": "noop_option",
            "collate": "noop_option",
            "comment": "noop_option",
            "auto_increment": "noop_option",
            "convert_charset": "noop_option",
            "default_charset": "noop_option",
            "row_format": "noop_option",
            "algorithm": "noop_option",
            "lock": "noop_option",
            "enable_keys": "noop_option",
            "disable_keys": "noop_option",
            "force": "noop_option",
            "order_by": "noop_option",
            "noop": "noop_option",
            "none": "noop_option",
        }
        mapped = aliases.get(raw_action)
        if mapped is not None:
            return mapped, None
        # Common parser variants: "add_column" etc with prefix/suffix forms.
        if "foreign" in raw_action and raw_action.startswith("add"):
            return "add_foreign_key", None
        if "foreign" in raw_action and raw_action.startswith("drop"):
            return "drop_foreign_key", None
        if "primary" in raw_action and raw_action.startswith("add"):
            return "add_primary_key", None
        if "primary" in raw_action and raw_action.startswith("drop"):
            return "drop_primary_key", None
        if "unique" in raw_action and raw_action.startswith("add"):
            return "add_unique_key", None
        if ("index" in raw_action or "key" in raw_action) and raw_action.startswith("add"):
            return "add_key", None
        if ("index" in raw_action or "key" in raw_action) and raw_action.startswith("drop"):
            return "drop_index", None
        if "column" in raw_action and raw_action.startswith("add"):
            return "add_column", None
        if "column" in raw_action and raw_action.startswith("drop"):
            return "drop_column", None
        if "column" in raw_action and (raw_action.startswith("modify") or raw_action.startswith("alter")):
            return "modify_column", None
        if "column" in raw_action and raw_action.startswith("change"):
            return "change_column", None
        if "column" in raw_action and raw_action.startswith("rename"):
            return "rename_column", None
        if raw_action.startswith("rename") and "table" in raw_action:
            return "rename_table", None
        if raw_action in ("table_options", "set_option", "set_table_option", "modify_option"):
            return "noop_option", None
        return raw_action, None

    def _extract_column_def(self, spec: dict[str, Any], *, name_hint: str | None = None) -> dict[str, Any] | None:
        for key in ("column", "definition", "column_definition", "new_column"):
            val = spec.get(key)
            if isinstance(val, dict):
                candidate = dict(val)
                if name_hint and not any(
                    candidate.get(k) for k in ("name", "column", "column_name")
                ):
                    candidate["name"] = name_hint
                col = _normalize_column(candidate)
                if col is not None:
                    return col
            if isinstance(val, str) and name_hint:
                # e.g. column name only is insufficient for add/modify
                continue
        # Build from spec fields itself.
        merged = dict(spec)
        if name_hint and not merged.get("name"):
            merged["name"] = name_hint
        return _normalize_column(merged)

    def _extract_col_name(self, value: Any) -> str | None:
        if isinstance(value, str):
            col = _extract_column_ref(value)
            return _clean_identifier(col) if col else None
        if isinstance(value, dict):
            for key in ("name", "column", "column_name", "old_name", "new_name"):
                if value.get(key) is not None:
                    return self._extract_col_name(value.get(key))
        return None

    def _apply_alter_spec(
        self,
        table: dict[str, Any],
        spec: Any,
        db: str,
        op: dict[str, Any],
    ) -> tuple[bool, str | None]:
        if isinstance(spec, str):
            # A few parser designs may emit raw spec strings; only trivial
            # option/comment strings are safe to ignore, others are diagnostic.
            low = spec.strip().lower()
            if low.startswith(("engine", "comment", "charset", "collate", "auto_increment")):
                return False, None
            self._add_diagnostic(
                op,
                "unsupported_alter_spec",
                f"unsupported ALTER TABLE spec string for {db}.{table['name']}: {spec[:120]}",
                database=db,
                table=table["name"],
            )
            return False, None
        if not isinstance(spec, dict):
            self._add_diagnostic(
                op,
                "unsupported_alter_spec",
                f"unsupported ALTER TABLE spec for {db}.{table['name']}",
                database=db,
                table=table["name"],
            )
            return False, None
        action, _sub = self._spec_action(spec)
        columns: list[dict[str, Any]] = table.setdefault("columns", [])

        if action == "noop_option":
            return False, None
        if action == "add_column":
            name_hint = None
            for key in ("name", "column_name", "new_name"):
                if isinstance(spec.get(key), str):
                    name_hint = _clean_identifier(spec.get(key))
                    break
            if not name_hint and isinstance(spec.get("column"), str):
                name_hint = _clean_identifier(spec.get("column"))
            col = self._extract_column_def(spec, name_hint=name_hint)
            if col is None or not col.get("name"):
                self._add_diagnostic(
                    op,
                    "unsupported_alter_spec",
                    f"cannot parse ADD COLUMN definition for {db}.{table['name']}",
                    database=db,
                    table=table["name"],
                )
                return False, None
            existing = self._find_column(table, col["name"])
            if existing is not None:
                if spec.get("if_not_exists"):
                    return False, None
                self._add_diagnostic(
                    op,
                    "alter_column_exists",
                    f"column {db}.{table['name']}.{col['name']} already exists",
                    database=db,
                    table=table["name"],
                )
                return False, None
            # Position handling (optional fields FIRST / AFTER).
            position = None
            for key in ("position", "after", "before", "first"):
                if key in spec:
                    position = key
                    break
            inserted = False
            if position == "first" or spec.get("first") is True:
                columns.insert(0, col)
                inserted = True
            else:
                after_raw = spec.get("after") if spec.get("after") is not None else (
                    spec.get("position") if isinstance(spec.get("position"), str) and position == "after" else None
                )
                if after_raw is not None:
                    after_col = self._find_column(table, self._extract_col_name(after_raw) or str(after_raw))
                    if after_col is not None:
                        idx = next(i for i, c in enumerate(columns) if c["name"] == after_col)
                        columns.insert(idx + 1, col)
                        inserted = True
            if not inserted:
                columns.append(col)
            return True, None

        if action in ("drop_column", "modify_column", "change_column", "rename_column"):
            old_raw = None
            for key in ("old_name", "old_column", "from", "name", "column", "column_name"):
                if key in spec and spec.get(key) is not None:
                    old_raw = spec.get(key)
                    break
            old_name = self._extract_col_name(old_raw)
            if action == "drop_column" and old_name is None:
                old_name = self._extract_col_name(spec)
            if old_name is None:
                self._add_diagnostic(
                    op,
                    "unsupported_alter_spec",
                    f"cannot parse {action} column name for {db}.{table['name']}",
                    database=db,
                    table=table["name"],
                )
                return False, None
            old_canon = self._find_column(table, old_name)
            if old_canon is None:
                if spec.get("if_exists"):
                    return False, None
                self._add_diagnostic(
                    op,
                    "alter_column_missing",
                    f"column {db}.{table['name']}.{old_name} does not exist",
                    database=db,
                    table=table["name"],
                )
                return False, None
            old_idx = next(i for i, c in enumerate(columns) if c["name"] == old_canon)
            if action == "drop_column":
                columns.pop(old_idx)
                self._remove_column_from_keys(table, old_canon)
                return True, None
            if action == "rename_column":
                new_raw = None
                for key in ("new_name", "new_column", "to", "rename_to"):
                    if spec.get(key) is not None:
                        new_raw = spec.get(key)
                        break
                new_name = self._extract_col_name(new_raw)
                if new_name is None:
                    self._add_diagnostic(
                        op,
                        "unsupported_alter_spec",
                        f"cannot parse RENAME COLUMN new name for {db}.{table['name']}",
                        database=db,
                        table=table["name"],
                    )
                    return False, None
                collision = self._find_column(table, new_name)
                if collision is not None and collision != old_canon:
                    self._add_diagnostic(
                        op,
                        "alter_column_exists",
                        f"column {db}.{table['name']}.{new_name} already exists",
                        database=db,
                        table=table["name"],
                    )
                    return False, None
                columns[old_idx]["name"] = new_name
                self._rename_column_in_keys(table, old_canon, new_name)
                self._rename_column_in_fk_refs(db, table["name"], old_canon, new_name)
                return True, None
            if action == "modify_column":
                new_def_raw = None
                for key in ("column", "definition", "column_definition", "new_column"):
                    if isinstance(spec.get(key), dict):
                        new_def_raw = spec.get(key)
                        break
                if new_def_raw is None:
                    new_def_raw = {k: v for k, v in spec.items() if k not in ("action", "op", "kind", "type", "spec")}
                new_col = _normalize_column(new_def_raw)
                if new_col is None:
                    # If only partial attrs present, merge with old column.
                    if isinstance(new_def_raw, dict):
                        merged = dict(columns[old_idx])
                        merged.update(new_def_raw)
                        merged["name"] = new_def_raw.get("name", old_canon)
                        new_col = _normalize_column(merged)
                if new_col is None:
                    self._add_diagnostic(
                        op,
                        "unsupported_alter_spec",
                        f"cannot parse MODIFY COLUMN definition for {db}.{table['name']}.{old_canon}",
                        database=db,
                        table=table["name"],
                    )
                    return False, None
                target_name = new_col["name"] or old_canon
                if target_name != old_canon:
                    collision = self._find_column(table, target_name)
                    if collision is not None and collision != old_canon:
                        self._add_diagnostic(
                            op,
                            "alter_column_exists",
                            f"column {db}.{table['name']}.{target_name} already exists",
                            database=db,
                            table=table["name"],
                        )
                        return False, None
                    self._rename_column_in_keys(table, old_canon, target_name)
                    self._rename_column_in_fk_refs(db, table["name"], old_canon, target_name)
                new_col["name"] = target_name
                columns[old_idx] = new_col
                return True, None
            # change_column
            new_raw = None
            for key in ("new_name", "new_column", "to"):
                if spec.get(key) is not None:
                    new_raw = spec.get(key)
                    break
            col_spec = None
            for key in ("column", "definition", "column_definition", "new_column"):
                if isinstance(spec.get(key), dict):
                    col_spec = spec.get(key)
                    break
            new_name = self._extract_col_name(new_raw)
            if new_name is None and col_spec is not None:
                new_name = self._extract_col_name(col_spec)
            if new_name is None:
                new_name = old_canon
            if col_spec is not None:
                merged = dict(col_spec)
                if not merged.get("name") and not merged.get("column"):
                    merged["name"] = new_name
                new_col = _normalize_column(merged)
            else:
                merged = {k: v for k, v in spec.items() if k not in ("action", "op", "kind", "type", "spec", "old_name", "old_column", "from", "new_name", "new_column", "to")}
                merged["name"] = new_name
                old_dict = dict(columns[old_idx])
                old_dict.update(merged)
                old_dict["name"] = new_name
                new_col = _normalize_column(old_dict)
            if new_col is None:
                self._add_diagnostic(
                    op,
                    "unsupported_alter_spec",
                    f"cannot parse CHANGE COLUMN definition for {db}.{table['name']}.{old_canon}",
                    database=db,
                    table=table["name"],
                )
                return False, None
            if new_name != old_canon:
                collision = self._find_column(table, new_name)
                if collision is not None and collision != old_canon:
                    self._add_diagnostic(
                        op,
                        "alter_column_exists",
                        f"column {db}.{table['name']}.{new_name} already exists",
                        database=db,
                        table=table["name"],
                    )
                    return False, None
                self._rename_column_in_keys(table, old_canon, new_name)
                self._rename_column_in_fk_refs(db, table["name"], old_canon, new_name)
            new_col["name"] = new_name
            columns[old_idx] = new_col
            return True, None

        if action == "add_primary_key":
            cols_raw = _normalize_columns_list(
                spec.get("columns")
                if spec.get("columns") is not None
                else spec.get("key_columns")
                if spec.get("key_columns") is not None
                else spec.get("cols")
                if spec.get("cols") is not None
                else spec.get("column")
            )
            if not cols_raw:
                self._add_diagnostic(
                    op,
                    "unsupported_alter_spec",
                    f"ADD PRIMARY KEY has no columns for {db}.{table['name']}",
                    database=db,
                    table=table["name"],
                )
                return False, None
            if table.get("primary_key"):
                self._add_diagnostic(
                    op,
                    "primary_key_exists",
                    f"table {db}.{table['name']} already has a primary key",
                    database=db,
                    table=table["name"],
                )
                return False, None
            canon_cols, unknown = _canonicalize_refs(
                [c["name"] for c in columns], cols_raw
            )
            if unknown:
                self._add_diagnostic(
                    op,
                    "alter_unknown_column",
                    f"ADD PRIMARY KEY references unknown column(s) {', '.join(unknown)} in {db}.{table['name']}",
                    database=db,
                    table=table["name"],
                )
                return False, None
            table["primary_key"] = canon_cols
            pk_set = set(canon_cols)
            for c in columns:
                if c["name"] in pk_set:
                    c["nullable"] = False
            return True, None

        if action == "drop_primary_key":
            if not table.get("primary_key"):
                return False, None
            table["primary_key"] = []
            return True, None

        if action in ("add_unique_key", "add_key"):
            cols_raw = _normalize_columns_list(
                spec.get("columns")
                if spec.get("columns") is not None
                else spec.get("key_columns")
                if spec.get("key_columns") is not None
                else spec.get("cols")
                if spec.get("cols") is not None
                else spec.get("column")
            )
            if not cols_raw:
                self._add_diagnostic(
                    op,
                    "unsupported_alter_spec",
                    f"ADD INDEX/KEY has no columns for {db}.{table['name']}",
                    database=db,
                    table=table["name"],
                )
                return False, None
            canon_cols, unknown = _canonicalize_refs([c["name"] for c in columns], cols_raw)
            if unknown:
                self._add_diagnostic(
                    op,
                    "alter_unknown_column",
                    f"ADD INDEX/KEY references unknown column(s) {', '.join(unknown)} in {db}.{table['name']}",
                    database=db,
                    table=table["name"],
                )
                return False, None
            name = None
            for key in ("name", "key_name", "index_name", "constraint_name"):
                val = spec.get(key)
                if isinstance(val, str) and val.strip():
                    name = _clean_identifier(val)
                    break
            if not name:
                name = canon_cols[0]
            is_unique = action == "add_unique_key" or bool(spec.get("unique") or spec.get("is_unique"))
            target_list_key = "unique_keys" if is_unique else "keys"
            entry_list = table.setdefault(target_list_key, [])
            if any(
                isinstance(e, dict)
                and isinstance(e.get("name"), str)
                and e["name"].lower() == name.lower()
                for e in entry_list
            ):
                self._add_diagnostic(
                    op,
                    "index_exists",
                    f"index {name!r} already exists on {db}.{table['name']}",
                    database=db,
                    table=table["name"],
                )
                return False, None
            entry_list.append({"name": name, "columns": canon_cols})
            return True, None

        if action in ("drop_index", "drop_unique_key"):
            name = None
            for key in ("name", "key_name", "index_name", "constraint_name"):
                val = spec.get(key)
                if isinstance(val, str) and val.strip():
                    name = _clean_identifier(val)
                    break
            if not name:
                self._add_diagnostic(
                    op,
                    "unsupported_alter_spec",
                    f"DROP INDEX has no index name for {db}.{table['name']}",
                    database=db,
                    table=table["name"],
                )
                return False, None
            removed = False
            for list_key in ("unique_keys", "keys"):
                entries = table.get(list_key, [])
                exact = [i for i, e in enumerate(entries) if isinstance(e, dict) and e.get("name") == name]
                target_indices = exact
                if not target_indices:
                    target_indices = [
                        i
                        for i, e in enumerate(entries)
                        if isinstance(e, dict)
                        and isinstance(e.get("name"), str)
                        and e["name"].lower() == name.lower()
                    ]
                if len(target_indices) > 1:
                    self._add_diagnostic(
                        op,
                        "index_ambiguous",
                        f"index name {name!r} is ambiguous on {db}.{table['name']}",
                        database=db,
                        table=table["name"],
                    )
                    continue
                if target_indices:
                    entries.pop(target_indices[0])
                    removed = True
            if not removed:
                if not spec.get("if_exists"):
                    self._add_diagnostic(
                        op,
                        "index_missing",
                        f"index {name!r} does not exist on {db}.{table['name']}",
                        database=db,
                        table=table["name"],
                    )
                return False, None
            return True, None

        if action == "add_foreign_key":
            fk_def = None
            for key in ("foreign_key", "constraint", "key"):
                val = spec.get(key)
                if isinstance(val, dict):
                    fk_def = dict(val)
                    break
            if fk_def is None:
                fk_def = {k: v for k, v in spec.items() if k not in ("action", "op", "kind", "type", "spec")}
            if fk_def.get("name") is None:
                for key in ("name", "constraint_name"):
                    if isinstance(spec.get(key), str) and spec.get(key):
                        fk_def["name"] = spec.get(key)
                        break
            normalized = _normalize_foreign_keys([fk_def])
            if not normalized or not normalized[0].get("columns") or not normalized[0].get("ref_table"):
                self._add_diagnostic(
                    op,
                    "unsupported_alter_spec",
                    f"ADD FOREIGN KEY definition is incomplete for {db}.{table['name']}",
                    database=db,
                    table=table["name"],
                )
                return False, None
            fk = normalized[0]
            canon_cols, unknown = _canonicalize_refs([c["name"] for c in columns], fk["columns"])
            if unknown:
                self._add_diagnostic(
                    op,
                    "alter_unknown_column",
                    f"ADD FOREIGN KEY references unknown column(s) {', '.join(unknown)} in {db}.{table['name']}",
                    database=db,
                    table=table["name"],
                )
                return False, None
            fk["columns"] = canon_cols
            table.setdefault("foreign_keys", []).append(fk)
            return True, None

        if action == "drop_foreign_key":
            name = None
            for key in ("name", "constraint_name", "foreign_key", "fk_name", "constraint"):
                val = spec.get(key)
                if isinstance(val, str) and val.strip():
                    name = _clean_identifier(val)
                    break
                if isinstance(val, dict) and isinstance(val.get("name"), str):
                    name = _clean_identifier(val.get("name"))
                    break
            if not name:
                self._add_diagnostic(
                    op,
                    "unsupported_alter_spec",
                    f"DROP FOREIGN KEY has no constraint name for {db}.{table['name']}",
                    database=db,
                    table=table["name"],
                )
                return False, None
            fks = table.get("foreign_keys", [])
            exact = [i for i, fk in enumerate(fks) if isinstance(fk, dict) and fk.get("name") == name]
            indices = exact or [
                i
                for i, fk in enumerate(fks)
                if isinstance(fk, dict)
                and isinstance(fk.get("name"), str)
                and fk["name"].lower() == name.lower()
            ]
            if len(indices) > 1:
                self._add_diagnostic(
                    op,
                    "constraint_ambiguous",
                    f"foreign key name {name!r} is ambiguous on {db}.{table['name']}",
                    database=db,
                    table=table["name"],
                )
                return False, None
            if not indices:
                self._add_diagnostic(
                    op,
                    "foreign_key_missing",
                    f"foreign key {name!r} does not exist on {db}.{table['name']}",
                    database=db,
                    table=table["name"],
                )
                return False, None
            fks.pop(indices[0])
            return True, None

        if action == "rename_table":
            new_raw = None
            for key in ("new_name", "new_table", "to", "rename_to", "name"):
                val = spec.get(key)
                if val is not None:
                    new_raw = val
                    break
            new_name = _unbacktick_table(new_raw) if new_raw is not None else ""
            if not new_name:
                self._add_diagnostic(
                    op,
                    "unsupported_alter_spec",
                    f"RENAME TABLE has no new table name for {db}.{table['name']}",
                    database=db,
                    table=table["name"],
                )
                return False, None
            existing = self._find_table_entry(db, new_name)
            if existing is not None and existing[0] != table["name"] and existing[1] is not table:
                self._add_diagnostic(
                    op,
                    "rename_table_exists",
                    f"table {db}.{new_name} already exists",
                    database=db,
                    table=table["name"],
                )
                return False, None
            old_name = table["name"]
            if new_name == old_name:
                return False, None
            return True, new_name

        if action in ("rename_key", "alter_index", "alter_key", "add_partition", "remove_partition", "analyze", "optimize", "repair", "check", "convert_to", "partition"):
            self._add_diagnostic(
                op,
                "unsupported_alter_spec",
                f"unsupported ALTER TABLE spec {action!r} for {db}.{table['name']}",
                database=db,
                table=table["name"],
            )
            return False, None
        self._add_diagnostic(
            op,
            "unsupported_alter_spec",
            f"unsupported ALTER TABLE spec {action or '<unknown>'!r} for {db}.{table['name']}",
            database=db,
            table=table["name"],
        )
        return False, None

    def _remove_column_from_keys(self, table: dict[str, Any], col_name: str) -> None:
        if table.get("primary_key"):
            table["primary_key"] = [c for c in table["primary_key"] if c != col_name]
        for list_key in ("unique_keys", "keys"):
            new_entries = []
            for entry in table.get(list_key, []):
                if not isinstance(entry, dict):
                    continue
                cols = [c for c in entry.get("columns", []) if c != col_name]
                if cols:
                    entry["columns"] = cols
                    new_entries.append(entry)
            table[list_key] = new_entries
        new_fks = []
        for fk in table.get("foreign_keys", []):
            if not isinstance(fk, dict):
                continue
            cols = [c for c in fk.get("columns", []) if c != col_name]
            if cols:
                fk["columns"] = cols
                new_fks.append(fk)
        table["foreign_keys"] = new_fks

    def _rename_column_in_keys(self, table: dict[str, Any], old_name: str, new_name: str) -> None:
        table["primary_key"] = [new_name if c == old_name else c for c in table.get("primary_key", [])]
        for list_key in ("unique_keys", "keys", "foreign_keys"):
            for entry in table.get(list_key, []):
                if isinstance(entry, dict):
                    entry["columns"] = [new_name if c == old_name else c for c in entry.get("columns", [])]

    def _rename_column_in_fk_refs(self, db: str, table_name: str, old_col: str, new_col: str) -> None:
        tables = self._databases.get(db, {})
        for tbl in tables.values():
            for fk in tbl.get("foreign_keys", []):
                if not isinstance(fk, dict):
                    continue
                ref = fk.get("ref_table")
                if not isinstance(ref, str):
                    continue
                parts = _split_qualified_ident(ref)
                short = parts[-1] if parts else ref
                if short == table_name or short.lower() == table_name.lower():
                    fk["ref_columns"] = [new_col if c == old_col else c for c in fk.get("ref_columns", [])]

    def _apply_create_index(self, op: dict[str, Any], ddl: dict[str, Any], default_db: str) -> bool:
        db, table_name = self._table_name_and_db(ddl, op, default_db)
        found = self._find_table_entry(db, table_name)
        if found is None:
            self._add_diagnostic(
                op,
                "create_index_table_missing",
                f"CREATE INDEX table {db}.{table_name} does not exist",
                database=db,
                table=table_name,
            )
            return False
        _key_name, table = found
        index_def = ddl.get("index") if isinstance(ddl.get("index"), dict) else {}
        name = index_def.get("name")
        if name is None:
            for source in (ddl, op):
                for key in ("name", "index_name", "key_name"):
                    if isinstance(source.get(key), str) and source.get(key):
                        name = source.get(key)
                        break
                if name is not None:
                    break
        columns_raw = None
        for source in (index_def, ddl, op):
            for key in ("columns", "index_columns", "key_columns", "cols"):
                if isinstance(source, dict) and source.get(key) is not None:
                    columns_raw = source.get(key)
                    break
            if columns_raw is not None:
                break
        if columns_raw is None:
            for write in op.get("writes") or []:
                if isinstance(write, dict) and write.get("columns"):
                    columns_raw = write.get("columns")
                    break
        cols = _normalize_columns_list(columns_raw)
        if not cols:
            self._add_diagnostic(
                op,
                "unsupported_ddl",
                f"CREATE INDEX on {db}.{table['name']} has no parsed columns",
                database=db,
                table=table["name"],
            )
            return False
        canon_cols, unknown = _canonicalize_refs([c["name"] for c in table.get("columns", [])], cols)
        if unknown:
            self._add_diagnostic(
                op,
                "create_index_unknown_column",
                f"CREATE INDEX references unknown column(s) {', '.join(unknown)} in {db}.{table['name']}",
                database=db,
                table=table["name"],
            )
            return False
        unique = False
        for source in (index_def, ddl, op):
            if isinstance(source, dict):
                for key in ("unique", "is_unique"):
                    if key in source:
                        unique = bool(source.get(key))
                        break
                if unique:
                    break
        if isinstance(index_def.get("kind"), str) and index_def["kind"].lower() == "unique":
            unique = True
        clean_name = _clean_identifier(name) if name is not None else ""
        if not clean_name:
            clean_name = canon_cols[0]
        target_key = "unique_keys" if unique else "keys"
        entries = table.setdefault(target_key, [])
        if any(
            isinstance(e, dict) and isinstance(e.get("name"), str) and e["name"].lower() == clean_name.lower()
            for e in entries
        ):
            self._add_diagnostic(
                op,
                "index_exists",
                f"index {clean_name!r} already exists on {db}.{table['name']}",
                database=db,
                table=table["name"],
            )
            return False
        entries.append({"name": clean_name, "columns": canon_cols})
        self._mark_changed(db)
        return True

    def _apply_drop_index(self, op: dict[str, Any], ddl: dict[str, Any], default_db: str) -> bool:
        db, table_name = self._table_name_and_db(ddl, op, default_db)
        found = self._find_table_entry(db, table_name)
        if found is None:
            self._add_diagnostic(
                op,
                "drop_index_table_missing",
                f"DROP INDEX table {db}.{table_name} does not exist",
                database=db,
                table=table_name,
            )
            return False
        _key_name, table = found
        index_def = ddl.get("index") if isinstance(ddl.get("index"), dict) else {}
        name = None
        for source in (index_def, ddl, op):
            if not isinstance(source, dict):
                continue
            for key in ("name", "index_name", "key_name"):
                val = source.get(key)
                if isinstance(val, str) and val.strip():
                    name = _clean_identifier(val)
                    break
            if name:
                break
        if not name:
            self._add_diagnostic(
                op,
                "unsupported_ddl",
                f"DROP INDEX on {db}.{table['name']} has no parsed index name",
                database=db,
                table=table["name"],
            )
            return False
        removed = False
        for list_key in ("unique_keys", "keys"):
            entries = table.get(list_key, [])
            exact = [i for i, e in enumerate(entries) if isinstance(e, dict) and e.get("name") == name]
            indices = exact or [
                i
                for i, e in enumerate(entries)
                if isinstance(e, dict) and isinstance(e.get("name"), str) and e["name"].lower() == name.lower()
            ]
            if len(indices) > 1:
                self._add_diagnostic(
                    op,
                    "index_ambiguous",
                    f"index name {name!r} is ambiguous on {db}.{table['name']}",
                    database=db,
                    table=table["name"],
                )
                continue
            if indices:
                entries.pop(indices[0])
                removed = True
        if not removed:
            if not ddl.get("if_exists"):
                self._add_diagnostic(
                    op,
                    "index_missing",
                    f"index {name!r} does not exist on {db}.{table['name']}",
                    database=db,
                    table=table["name"],
                )
            return False
        self._mark_changed(db)
        return True


__all__ = [
    "DATABASES",
    "SchemaState",
    "build_schema_catalog",
    "load_schema_catalog",
]
