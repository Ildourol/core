"""Static SQL analyzer for active migration files (owner A06).

This module is deliberately self-contained (standard library only) and never
writes SQL or opens anything outside the single ``DiscoveredMigration`` it is
given.  Files are read as bytes and decoded without newline translation so
source offsets and line numbers match the native splitter exactly.

Tokenizer
---------
``tokenize_sql`` is a real hand-written lexer (not a regex splitter).  It
handles single/double quoted strings (backslash escapes and doubled quotes),
backtick-quoted identifiers, ``--``/``#``/``/* ... */`` comments, MariaDB
executable comments (``/*!50000 ... */``), numbers (kept as literal text),
variables (``@var``/``@@var``) and multi-character operators.  Ordinary
comments are skipped; executable comment contents are tokenized in-place and
flagged with ``executable_comment``.

Parser accounting
-----------------
``split_native`` yields the native top-level statements.  Each native
statement produces at least one non-effective wrapper/preamble/guard/control
operation or an effective/unresolved operation.  For a ``CREATE PROCEDURE``
wrapper the body range is located on the exact original file text and split
with ``split_inner_statements``.  ``migration.inner_statement_count`` counts
every inner chunk returned by ``split_inner_statements`` (including chunks
that contain only comments or whitespace); comment-only chunks produce no
operation, so ``operation_count`` can be smaller than
``statement_count + inner_statement_count`` (wrapper operations also add to
``operation_count``).  Every non-comment inner chunk either produces a guard/
control/ledger operation or an effective body operation carrying
``condition={"type":"ledger_guard","guard_form":..., "ledger_id":...}``, or an
unresolved operation with a diagnostic and preserved source span.

Values, selectors and flags
---------------------------
``Value`` uses the frozen JSON shape (``kind``, ``value_type``, ``value``,
``raw``, ``ref``).  Numbers are never converted to floats.  ``Selector`` is
the raw, pre-schema shape: ``predicate``/``all_rows``/``join_derived``/
``subquery_derived``/``unknown``.  Predicate-like selectors include
``where`` (AST), ``raw``, ``columns``, ``equality_columns`` (list of column
names in top-level equality comparisons against literals/NULL),
``in_values`` (mapping column -> capped list of ``Value`` objects for simple
top-level ``col IN (...)`` predicates) and ``evidence="where"``.  IN list
nodes in the AST carry ``truncated``/``original_count`` and set the
``in_list_truncated`` operation flag; INSERT rows are capped by
``cfg.max_insert_rows`` with ``rows_truncated``/``row_count`` preserved.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any

from .config import Config
from .discovery import DiscoveredMigration
from .model import operation_id
from .sqlsplit import LineIndex, Statement, split_inner_statements, split_native
from .util import ScopeError, assert_no_symlink_components, sha256_text, validate_active_relpath

# ---------------------------------------------------------------------------
# Tokenizer
# ---------------------------------------------------------------------------

_ESCAPE_MAP = {
    "0": "\x00",
    "b": "\b",
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "Z": "\x1a",
    "\\": "\\",
    "'": "'",
    '"': '"',
    "%": "\\%",
    "_": "\\_",
}

_THREE_CHAR_OPS = ("<=>", "->>")
_TWO_CHAR_OPS = ("!=", "<>", "<=", ">=", "||", "&&", "<<", ">>", "->", ":=")

_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")


@dataclass(slots=True)
class Token:
    kind: str  # word | identifier | string | number | hex | variable | punct
    value: str  # decoded identifier/string or raw literal text
    raw: str
    start: int
    end: int


@dataclass(slots=True)
class TokenizeResult:
    tokens: list[Token]
    diagnostics: list[dict[str, Any]]
    flags: list[str]


def _is_word_start(ch: str) -> bool:
    return ch.isalpha() or ch == "_" or ch == "$" or ord(ch) >= 128


def _is_word_cont(ch: str) -> bool:
    return ch.isalnum() or ch == "_" or ch == "$" or ord(ch) >= 128


def tokenize_sql(text: str) -> TokenizeResult:
    """Tokenize ``text`` into non-comment tokens plus diagnostics/flags."""
    tokens: list[Token] = []
    diagnostics: list[dict[str, Any]] = []
    flags: list[str] = []
    n = len(text)

    def add_diag(code: str, message: str, start: int, end: int) -> None:
        diagnostics.append(
            {
                "code": code,
                "severity": "error",
                "message": message,
                "start_offset": start,
                "end_offset": end,
            }
        )

    def scan(lo: int, hi: int) -> None:
        i = lo
        while i < hi:
            c = text[i]
            if c.isspace():
                i += 1
                continue
            nxt = text[i + 1] if i + 1 < hi else ""

            # Comments -----------------------------------------------------
            if c == "-" and nxt == "-" and (
                i + 2 >= hi or text[i + 2] in " \t\r\n\f\v"
            ):
                i += 2
                while i < hi and text[i] not in "\r\n":
                    i += 1
                continue
            if c == "#":
                i += 1
                while i < hi and text[i] not in "\r\n":
                    i += 1
                continue
            if c == "/" and nxt == "*":
                if i + 2 < hi and text[i + 2] == "!":
                    if "executable_comment" not in flags:
                        flags.append("executable_comment")
                    j = text.find("*/", i + 3, hi)
                    inner_start = i + 3
                    # Optional MariaDB version number (up to 6 digits) directly
                    # after /*! is not part of the SQL text.
                    k = inner_start
                    while k < hi and text[k].isdigit() and k - inner_start < 6:
                        k += 1
                    if k > inner_start:
                        inner_start = k
                    inner_end = j if j != -1 else hi
                    if j == -1:
                        add_diag(
                            "unterminated_executable_comment",
                            "executable comment is missing closing */",
                            i,
                            hi,
                        )
                    scan(inner_start, inner_end)
                    i = j + 2 if j != -1 else hi
                    continue
                j = text.find("*/", i + 2, hi)
                if j == -1:
                    add_diag(
                        "unterminated_block_comment",
                        "block comment is missing closing */",
                        i,
                        hi,
                    )
                    i = hi
                else:
                    i = j + 2
                continue

            # Strings / backtick identifiers ---------------------------------
            if c in ("'", '"', "`"):
                quote = c
                start = i
                i += 1
                content_start = i
                parts: list[str] | None = None
                seg_start = content_start
                closed = False
                while i < hi:
                    ch = text[i]
                    if ch == "\\" and quote != "`":
                        if i + 1 < hi:
                            if parts is None:
                                parts = []
                            parts.append(text[seg_start:i])
                            esc = text[i + 1]
                            parts.append(_ESCAPE_MAP.get(esc, esc))
                            i += 2
                            seg_start = i
                            continue
                        # trailing backslash before EOF
                        if parts is None:
                            parts = []
                        parts.append(text[seg_start:i])
                        i += 1
                        seg_start = i
                        break
                    if ch == quote:
                        if i + 1 < hi and text[i + 1] == quote:
                            if parts is None:
                                parts = []
                            parts.append(text[seg_start:i])
                            parts.append(quote)
                            i += 2
                            seg_start = i
                            continue
                        if parts is None:
                            value = text[content_start:i]
                        else:
                            parts.append(text[seg_start:i])
                            value = "".join(parts)
                        raw = text[start : i + 1]
                        kind = "identifier" if quote == "`" else "string"
                        tokens.append(Token(kind, value, raw, start, i + 1))
                        i += 1
                        closed = True
                        break
                    i += 1
                if not closed:
                    if parts is None:
                        value = text[content_start:hi]
                    else:
                        parts.append(text[seg_start:hi])
                        value = "".join(parts)
                    raw = text[start:hi]
                    kind = "identifier" if quote == "`" else "string"
                    tokens.append(Token(kind, value, raw, start, hi))
                    code = "unterminated_identifier" if quote == "`" else "unterminated_string"
                    add_diag(code, f"unterminated {kind} starting at offset {start}", start, hi)
                    i = hi
                continue

            # Variables ------------------------------------------------------
            if c == "@":
                start = i
                i += 1
                if i < hi and text[i] == "@":
                    i += 1
                if i < hi and text[i] in ("'", '"', "`"):
                    q = text[i]
                    i += 1
                    while i < hi:
                        if text[i] == "\\" and q != "`" and i + 1 < hi:
                            i += 2
                            continue
                        if text[i] == q:
                            if i + 1 < hi and text[i + 1] == q:
                                i += 2
                                continue
                            i += 1
                            break
                        i += 1
                else:
                    while i < hi and (text[i].isalnum() or text[i] in "_.$" or ord(text[i]) >= 128):
                        i += 1
                raw = text[start:i]
                tokens.append(Token("variable", raw, raw, start, i))
                continue

            # Numbers --------------------------------------------------------
            if c.isdigit() or (c == "." and nxt.isdigit()):
                start = i
                if c == "0" and nxt in ("x", "X") and i + 2 < hi and text[i + 2] in _HEX_DIGITS:
                    i += 2
                    while i < hi and text[i] in _HEX_DIGITS:
                        i += 1
                    raw = text[start:i]
                    tokens.append(Token("hex", raw, raw, start, i))
                    continue
                while i < hi and text[i].isdigit():
                    i += 1
                if i < hi and text[i] == ".":
                    i += 1
                    while i < hi and text[i].isdigit():
                        i += 1
                if i < hi and text[i] in ("e", "E"):
                    j = i + 1
                    if j < hi and text[j] in ("+", "-"):
                        j += 1
                    if j < hi and text[j].isdigit():
                        i = j
                        while i < hi and text[i].isdigit():
                            i += 1
                raw = text[start:i]
                tokens.append(Token("number", raw, raw, start, i))
                continue

            # Words ----------------------------------------------------------
            if _is_word_start(c):
                start = i
                i += 1
                while i < hi and _is_word_cont(text[i]):
                    i += 1
                raw = text[start:i]
                tokens.append(Token("word", raw, raw, start, i))
                continue

            # Operators / punctuation ---------------------------------------
            if i + 3 <= hi and text[i : i + 3] in _THREE_CHAR_OPS:
                raw = text[i : i + 3]
                tokens.append(Token("punct", raw, raw, i, i + 3))
                i += 3
                continue
            if i + 2 <= hi and text[i : i + 2] in _TWO_CHAR_OPS:
                raw = text[i : i + 2]
                tokens.append(Token("punct", raw, raw, i, i + 2))
                i += 2
                continue
            tokens.append(Token("punct", c, c, i, i + 1))
            i += 1

    scan(0, n)
    return TokenizeResult(tokens=tokens, diagnostics=diagnostics, flags=flags)


# ---------------------------------------------------------------------------
# Token/expression helpers
# ---------------------------------------------------------------------------


def _is_ident(tok: Token | None) -> bool:
    return tok is not None and tok.kind in ("word", "identifier")


def _is_kw(tok: Token | None, *words: str) -> bool:
    return tok is not None and tok.kind == "word" and tok.value.upper() in words


def _kw(tok: Token | None) -> str:
    if tok is None or tok.kind != "word":
        return ""
    return tok.value.upper()


def _is_punct(tok: Token | None, *values: str) -> bool:
    return tok is not None and tok.kind == "punct" and tok.value in values


def _match_paren(tokens: list[Token], open_idx: int, end: int | None = None) -> int | None:
    if open_idx >= len(tokens) or not _is_punct(tokens[open_idx], "("):
        return None
    if end is None or end > len(tokens):
        end = len(tokens)
    depth = 0
    i = open_idx
    while i < end:
        t = tokens[i]
        if t.kind == "punct":
            if t.value == "(":
                depth += 1
            elif t.value == ")":
                depth -= 1
                if depth == 0:
                    return i
        i += 1
    return None


def _split_top_level(
    tokens: list[Token], start: int, end: int, sep: str = ","
) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    depth = 0
    seg = start
    i = start
    while i < end:
        t = tokens[i]
        if t.kind == "punct":
            if t.value == "(":
                depth += 1
            elif t.value == ")":
                if depth > 0:
                    depth -= 1
            elif t.value == sep and depth == 0:
                if seg < i:
                    ranges.append((seg, i))
                seg = i + 1
        i += 1
    if seg < end:
        ranges.append((seg, end))
    return ranges


def _raw_slice(text: str, tokens: list[Token], start: int, end: int) -> str:
    if start >= end or start >= len(tokens) or end > len(tokens):
        return ""
    return text[tokens[start].start : tokens[end - 1].end]


def _clause_positions(tokens: list[Token], start: int, end: int) -> dict[str, int]:
    """Find top-level clause keyword positions in a statement token slice."""
    positions: dict[str, int] = {}
    depth = 0
    i = start
    while i < end:
        t = tokens[i]
        if t.kind == "punct":
            if t.value == "(":
                depth += 1
            elif t.value == ")" and depth > 0:
                depth -= 1
        elif depth == 0 and t.kind == "word":
            u = t.value.upper()
            if u == "WHERE" and "where" not in positions:
                positions["where"] = i
            elif (
                u == "ORDER"
                and i + 1 < end
                and _is_kw(tokens[i + 1], "BY")
                and "order" not in positions
            ):
                positions["order"] = i
            elif u == "LIMIT" and "limit" not in positions:
                positions["limit"] = i
            elif (
                u == "GROUP"
                and i + 1 < end
                and _is_kw(tokens[i + 1], "BY")
                and "group" not in positions
            ):
                positions["group"] = i
            elif u == "HAVING" and "having" not in positions:
                positions["having"] = i
            elif u == "UNION" and "union" not in positions:
                positions["union"] = i
            elif u == "USING" and "using" not in positions:
                positions["using"] = i
            elif (
                u == "ON"
                and i + 4 < end
                and _is_kw(tokens[i + 1], "DUPLICATE")
                and _is_kw(tokens[i + 2], "KEY")
                and _is_kw(tokens[i + 3], "UPDATE")
                and "on_duplicate" not in positions
            ):
                positions["on_duplicate"] = i
        i += 1
    return positions


def _normalize_ws(value: str) -> str:
    return " ".join(value.split())


def _normalize_excerpt(text: str, tokens: list[Token] | None = None) -> str:
    if tokens:
        start = tokens[0].start
        end = min(tokens[-1].end, start + 800)
        seg = text[start:end]
    else:
        seg = text[:800]
    excerpt = " ".join(seg[:400].split())
    if len(excerpt) > 240:
        excerpt = excerpt[:240]
    return excerpt


# ---------------------------------------------------------------------------
# Value objects
# ---------------------------------------------------------------------------


def _make_value(
    kind: str,
    value_type: str | None = None,
    value: str | None = None,
    raw: str | None = None,
    ref: str | None = None,
) -> dict[str, Any]:
    return {
        "kind": kind,
        "value_type": value_type,
        "value": value,
        "raw": raw,
        "ref": ref,
    }


_SQL_KEYWORDS = frozenset(
    {
        "ALL",
        "ALTER",
        "AND",
        "AS",
        "ASC",
        "BETWEEN",
        "BY",
        "CASE",
        "COLLATE",
        "CURRENT_DATE",
        "CURRENT_TIME",
        "CURRENT_TIMESTAMP",
        "CURRENT_USER",
        "DEFAULT",
        "DELETE",
        "DESC",
        "DISTINCT",
        "DIV",
        "ELSE",
        "END",
        "ESCAPE",
        "EXISTS",
        "FALSE",
        "FOR",
        "FROM",
        "GROUP",
        "HAVING",
        "IF",
        "IN",
        "INSERT",
        "INTERVAL",
        "IS",
        "JOIN",
        "LIKE",
        "LIMIT",
        "LOCALTIME",
        "LOCALTIMESTAMP",
        "MOD",
        "NOT",
        "NULL",
        "ON",
        "OR",
        "ORDER",
        "REGEXP",
        "RLIKE",
        "SELECT",
        "SET",
        "THEN",
        "TRUE",
        "UNION",
        "UPDATE",
        "USING",
        "UTC_TIMESTAMP",
        "VALUES",
        "WHEN",
        "WHERE",
        "XOR",
    }
)

_NILADIC_FUNCTIONS = frozenset(
    {
        "CURRENT_TIMESTAMP",
        "CURRENT_DATE",
        "CURRENT_TIME",
        "CURRENT_USER",
        "LOCALTIME",
        "LOCALTIMESTAMP",
        "UTC_TIMESTAMP",
    }
)


def _first_symbolic_ref(toks: list[Token]) -> str | None:
    idx = 0
    n = len(toks)
    while idx < n:
        tok = toks[idx]
        if tok.kind in ("variable", "identifier"):
            # Consume a qualified name (alias.column) and return the column part.
            while idx + 2 < n and _is_punct(toks[idx + 1], ".") and _is_ident(toks[idx + 2]):
                idx += 2
            return toks[idx].value
        if tok.kind == "word":
            u = tok.value.upper()
            if idx + 1 < n and _is_punct(toks[idx + 1], "("):
                idx += 1
                continue
            if u in _SQL_KEYWORDS:
                idx += 1
                continue
            while idx + 2 < n and _is_punct(toks[idx + 1], ".") and _is_ident(toks[idx + 2]):
                idx += 2
            return toks[idx].value
        idx += 1
    return None


def parse_value_tokens(toks: list[Token], text: str) -> dict[str, Any]:
    """Build a frozen ``Value`` object from an expression token range."""
    if not toks:
        return _make_value("default")
    if len(toks) == 1:
        tok = toks[0]
        if tok.kind == "string":
            return _make_value("literal", "string", tok.value, tok.raw)
        if tok.kind == "number":
            return _make_value("literal", "number", tok.value, tok.raw)
        if tok.kind == "hex":
            return _make_value("literal", "hex", tok.value, tok.raw)
        if tok.kind == "variable":
            return _make_value("variable", None, None, tok.raw, tok.value)
        if tok.kind == "identifier":
            return _make_value("variable", None, None, tok.raw, tok.value)
        if tok.kind == "word":
            u = tok.value.upper()
            if u == "NULL":
                return _make_value("null", None, None, tok.raw)
            if u == "DEFAULT":
                return _make_value("default", None, None, tok.raw)
            if u in ("TRUE", "FALSE"):
                return _make_value(
                    "literal", "boolean", "1" if u == "TRUE" else "0", tok.raw
                )
            if u in _NILADIC_FUNCTIONS:
                return _make_value("expression", None, None, tok.raw, u)
            return _make_value("variable", None, None, tok.raw, tok.value)
        if tok.kind == "punct" and tok.value == "*":
            return _make_value("expression", None, None, tok.raw, "*")
    if len(toks) == 2:
        t0, t1 = toks
        if t0.kind == "punct" and t0.value in ("+", "-") and t1.kind == "number":
            raw = text[t0.start : t1.end]
            value = ("-" + t1.value) if t0.value == "-" else t1.value
            return _make_value("literal", "number", value, raw)
        if t0.kind == "word" and t1.kind == "string" and t0.end == t1.start:
            u = t0.value.upper()
            raw = text[t0.start : t1.end]
            if t0.value.startswith("_") or u == "N":
                return _make_value("literal", "string", t1.value, raw)
            if u == "X":
                return _make_value("literal", "hex", t1.value, raw)
            if u == "B":
                return _make_value("literal", "other", t1.value, raw)
    raw = text[toks[0].start : toks[-1].end]
    return _make_value("expression", None, None, raw, _first_symbolic_ref(toks))


# ---------------------------------------------------------------------------
# WHERE AST parser
# ---------------------------------------------------------------------------

_STOP_PRIMARY_WORDS = frozenset(
    {
        "AND",
        "OR",
        "XOR",
        "THEN",
        "ELSE",
        "ELSEIF",
        "END",
        "WHEN",
        "ON",
        "USING",
        "ORDER",
        "BY",
        "LIMIT",
        "ASC",
        "DESC",
        "SEPARATOR",
    }
)


def _ast_column_name(node: Any) -> str | None:
    if isinstance(node, dict):
        ntype = node.get("type")
        if ntype == "column":
            name = node.get("name")
            return name if isinstance(name, str) and name else None
        if ntype == "paren":
            return _ast_column_name(node.get("item"))
    return None


def _ast_value_payload(node: Any) -> Any:
    if isinstance(node, dict) and node.get("type") == "value" and "value" in node:
        return node["value"]
    return node


def _make_comparison_node(
    op: str, left: dict[str, Any], right: dict[str, Any], raw: str
) -> dict[str, Any]:
    node: dict[str, Any] = {
        "type": "comparison",
        "op": op,
        "operator": op,
        "left": left,
        "right": right,
        "raw": raw,
    }
    lname = _ast_column_name(left)
    rname = _ast_column_name(right)
    if lname:
        node["column"] = lname
        node["value"] = _ast_value_payload(right)
    elif rname and isinstance(right, dict) and right.get("type") == "column":
        # Reversed literal = column comparison.
        if isinstance(left, dict) and left.get("type") == "value":
            node["column"] = rname
            node["value"] = left.get("value")
        else:
            node["column"] = rname
            node["value"] = _ast_value_payload(left)
    return node


class _WhereParser:
    """Tolerant recursive-descent parser for SQL boolean expressions."""

    def __init__(
        self,
        tokens: list[Token],
        text: str,
        start: int,
        end: int,
        cfg: Config,
    ) -> None:
        self.tokens = tokens
        self.text = text
        self.start = start
        self.end = end
        self.pos = start
        self.cfg = cfg
        self.subqueries: list[tuple[int, int]] = []
        self.failed = False
        self.in_list_truncated = False

    def _cur(self, k: int = 0) -> Token | None:
        idx = self.pos + k
        return self.tokens[idx] if idx < self.end else None

    def _raw(self, start: int, end: int) -> str:
        return _raw_slice(self.text, self.tokens, start, end)

    def _scan_subqueries(self, start: int, end: int) -> None:
        i = start
        while i < end:
            t = self.tokens[i]
            if _is_punct(t, "(") and i + 1 < end and _is_kw(self.tokens[i + 1], "SELECT", "WITH"):
                close = _match_paren(self.tokens, i, end)
                if close is None:
                    close = end
                self.subqueries.append((i + 1, close))
                i = close + 1
                continue
            i += 1

    def parse(self) -> tuple[dict[str, Any] | None, bool, list[tuple[int, int]]]:
        if self.start >= self.end:
            return None, False, []
        ast = self._parse_or()
        if self.pos < self.end or self.failed:
            self._scan_subqueries(self.start, self.end)
            return {"type": "raw", "raw": self._raw(self.start, self.end)}, True, self.subqueries
        return ast, False, self.subqueries

    def _parse_or(self) -> dict[str, Any]:
        start = self.pos
        items = [self._parse_and()]
        op = ""
        while self.pos < self.end:
            tok = self._cur()
            if _is_kw(tok, "OR"):
                op = "OR"
            elif _is_punct(tok, "||"):
                op = "OR"
            elif _is_kw(tok, "XOR"):
                op = "XOR"
            else:
                break
            self.pos += 1
            items.append(self._parse_and())
        if len(items) == 1:
            return items[0]
        return {"type": "logical", "op": op, "items": items, "raw": self._raw(start, self.pos)}

    def _parse_and(self) -> dict[str, Any]:
        start = self.pos
        items = [self._parse_not()]
        while self.pos < self.end:
            tok = self._cur()
            if _is_kw(tok, "AND") or _is_punct(tok, "&&"):
                self.pos += 1
                items.append(self._parse_not())
            else:
                break
        if len(items) == 1:
            return items[0]
        return {"type": "logical", "op": "AND", "items": items, "raw": self._raw(start, self.pos)}

    def _parse_not(self) -> dict[str, Any]:
        start = self.pos
        tok = self._cur()
        if _is_kw(tok, "NOT") or _is_punct(tok, "!"):
            self.pos += 1
            item = self._parse_not()
            return {"type": "not", "item": item, "raw": self._raw(start, self.pos)}
        return self._parse_comparison()

    def _parse_comparison(self) -> dict[str, Any]:
        start = self.pos
        left = self._parse_additive()
        if self.pos >= self.end:
            return left
        tok = self._cur()
        not_ = False
        if _is_kw(tok, "NOT"):
            nxt = self._cur(1)
            if _is_kw(nxt, "IN", "LIKE", "REGEXP", "RLIKE", "BETWEEN"):
                self.pos += 1
                not_ = True
                tok = self._cur()
        if _is_kw(tok, "IS"):
            self.pos += 1
            is_not = False
            if _is_kw(self._cur(), "NOT"):
                is_not = True
                self.pos += 1
            target = _kw(self._cur())
            col_name = _ast_column_name(left)
            if target == "NULL":
                self.pos += 1
                node: dict[str, Any] = {
                    "type": "is_not_null" if is_not else "is_null",
                    "expr": left,
                    "not": is_not,
                    "raw": self._raw(start, self.pos),
                }
                if col_name:
                    node["column"] = col_name
                return node
            if target in ("TRUE", "FALSE", "UNKNOWN"):
                self.pos += 1
                node = {
                    "type": "is",
                    "expr": left,
                    "target": target,
                    "not": is_not,
                    "raw": self._raw(start, self.pos),
                }
                if col_name:
                    node["column"] = col_name
                return node
            node = {
                "type": "is",
                "expr": left,
                "target": target or None,
                "not": is_not,
                "raw": self._raw(start, self.pos),
            }
            if col_name:
                node["column"] = col_name
            return node
        if _is_kw(tok, "IN"):
            self.pos += 1
            open_tok = self._cur()
            if not _is_punct(open_tok, "("):
                self.failed = True
                return {"type": "raw", "raw": self._raw(start, self.pos)}
            open_idx = self.pos
            close = _match_paren(self.tokens, open_idx, self.end)
            if close is None:
                self.failed = True
                self.pos = self.end
                return {"type": "raw", "raw": self._raw(start, self.pos)}
            first_inside = self.tokens[open_idx + 1] if open_idx + 1 < close else None
            self.pos = close + 1
            col_name = _ast_column_name(left)
            if first_inside is not None and _is_kw(first_inside, "SELECT", "WITH"):
                self.subqueries.append((open_idx + 1, close))
                sub_raw = self._raw(open_idx + 1, close)
                node = {
                    "type": "in",
                    "expr": left,
                    "values": [],
                    "subquery_raw": sub_raw,
                    "subquery": sub_raw,
                    "not": not_,
                    "negated": not_,
                    "operator": "NOT IN" if not_ else "IN",
                    "truncated": False,
                    "original_count": 0,
                    "raw": self._raw(start, self.pos),
                }
                if col_name:
                    node["column"] = col_name
                return node
            ranges = _split_top_level(self.tokens, open_idx + 1, close, ",")
            original_count = len(ranges)
            limit = int(self.cfg.max_in_values)
            parsed_values: list[dict[str, Any]] = []
            for rs, re_ in ranges[:limit]:
                parsed_values.append(parse_value_tokens(self.tokens[rs:re_], self.text))
            truncated = original_count > limit
            if truncated:
                self.in_list_truncated = True
            node = {
                "type": "in",
                "expr": left,
                "values": parsed_values,
                "subquery_raw": None,
                "not": not_,
                "negated": not_,
                "operator": "NOT IN" if not_ else "IN",
                "truncated": truncated,
                "original_count": original_count,
                "raw": self._raw(start, self.pos),
            }
            if col_name:
                node["column"] = col_name
            return node
        if _is_kw(tok, "BETWEEN"):
            self.pos += 1
            low = self._parse_additive()
            if _is_kw(self._cur(), "AND"):
                self.pos += 1
            else:
                self.failed = True
            high = self._parse_additive()
            node = {
                "type": "not_between" if not_ else "between",
                "operator": "NOT BETWEEN" if not_ else "BETWEEN",
                "expr": left,
                "low": _ast_value_payload(low),
                "high": _ast_value_payload(high),
                "not": not_,
                "negated": not_,
                "raw": self._raw(start, self.pos),
            }
            col_name = _ast_column_name(left)
            if col_name:
                node["column"] = col_name
            return node
        if _is_kw(tok, "LIKE", "REGEXP", "RLIKE"):
            op = _kw(tok)
            self.pos += 1
            right = self._parse_additive()
            if _is_kw(self._cur(), "ESCAPE"):
                self.pos += 1
                self._parse_additive()
            full_op = ("NOT " + op) if not_ else op
            return _make_comparison_node(full_op, left, right, self._raw(start, self.pos))
        if tok is not None and tok.kind == "punct" and tok.value in (
            "=",
            "!=",
            "<>",
            "<",
            ">",
            "<=",
            ">=",
            "<=>",
        ):
            op = tok.value
            self.pos += 1
            if _is_kw(self._cur(), "ANY", "ALL", "SOME") and _is_punct(self._cur(1), "("):
                self.pos += 1
                open_idx = self.pos
                close = _match_paren(self.tokens, open_idx, self.end)
                if close is None:
                    self.failed = True
                    self.pos = self.end
                    right: dict[str, Any] = {"type": "raw", "raw": ""}
                else:
                    self.subqueries.append((open_idx + 1, close))
                    right = {
                        "type": "subquery",
                        "subquery_raw": self._raw(open_idx + 1, close),
                        "raw": self._raw(open_idx, close + 1),
                    }
                    self.pos = close + 1
            else:
                right = self._parse_additive()
            return _make_comparison_node(op, left, right, self._raw(start, self.pos))
        return left

    def _parse_additive(self) -> dict[str, Any]:
        start = self.pos
        left = self._parse_multiplicative()
        while self.pos < self.end:
            tok = self._cur()
            op = ""
            if tok is not None and tok.kind == "punct" and tok.value in (
                "+",
                "-",
                "|",
                "&",
                "^",
                "<<",
                ">>",
            ):
                op = tok.value
            if not op:
                break
            self.pos += 1
            right = self._parse_multiplicative()
            left = {
                "type": "binary",
                "op": op,
                "left": left,
                "right": right,
                "raw": self._raw(start, self.pos),
            }
        return left

    def _parse_multiplicative(self) -> dict[str, Any]:
        start = self.pos
        left = self._parse_unary()
        while self.pos < self.end:
            tok = self._cur()
            op = ""
            if tok is not None and tok.kind == "punct" and tok.value in ("*", "/", "%"):
                op = tok.value
            elif _is_kw(tok, "DIV", "MOD"):
                op = _kw(tok)
            if not op:
                break
            self.pos += 1
            right = self._parse_unary()
            left = {
                "type": "binary",
                "op": op,
                "left": left,
                "right": right,
                "raw": self._raw(start, self.pos),
            }
        return left

    def _parse_unary(self) -> dict[str, Any]:
        start = self.pos
        tok = self._cur()
        if tok is not None and tok.kind == "punct" and tok.value in ("+", "-", "~", "!"):
            op = tok.value
            nxt = self._cur(1)
            if op in ("+", "-") and nxt is not None and nxt.kind == "number":
                self.pos += 2
                val = parse_value_tokens(self.tokens[start : self.pos], self.text)
                return {
                    "type": "value",
                    "value": val,
                    "raw": self._raw(start, self.pos),
                }
            self.pos += 1
            operand = self._parse_unary()
            return {
                "type": "unary",
                "op": op,
                "operand": operand,
                "raw": self._raw(start, self.pos),
            }
        if _is_kw(tok, "BINARY"):
            self.pos += 1
            operand = self._parse_unary()
            return {
                "type": "unary",
                "op": "BINARY",
                "operand": operand,
                "raw": self._raw(start, self.pos),
            }
        return self._parse_primary()

    def _parse_primary(self) -> dict[str, Any]:
        start = self.pos
        if self.pos >= self.end:
            return {"type": "raw", "raw": ""}
        tok = self._cur()
        assert tok is not None

        if tok.kind == "punct" and tok.value == "(":
            close = _match_paren(self.tokens, self.pos, self.end)
            if close is None:
                self.failed = True
                self.pos = self.end
                return {"type": "raw", "raw": self._raw(start, self.pos)}
            first_inside = self.tokens[self.pos + 1] if self.pos + 1 < close else None
            if first_inside is not None and _is_kw(first_inside, "SELECT", "WITH"):
                self.subqueries.append((self.pos + 1, close))
                sub_raw = self._raw(self.pos + 1, close)
                self.pos = close + 1
                return {
                    "type": "subquery",
                    "subquery_raw": sub_raw,
                    "raw": self._raw(start, self.pos),
                }
            self.pos += 1
            if self.pos == close:
                self.pos = close + 1
                return {"type": "raw", "raw": self._raw(start, self.pos)}
            inner = self._parse_or()
            if self.pos == close:
                self.pos = close + 1
                return inner
            self._scan_subqueries(self.pos, close)
            self.pos = close + 1
            return {"type": "paren", "item": inner, "raw": self._raw(start, self.pos)}

        if _is_kw(tok, "EXISTS"):
            self.pos += 1
            if _is_punct(self._cur(), "("):
                open_idx = self.pos
                close = _match_paren(self.tokens, open_idx, self.end)
                if close is None:
                    self.failed = True
                    self.pos = self.end
                    return {"type": "raw", "raw": self._raw(start, self.pos)}
                if open_idx + 1 < close and _is_kw(
                    self.tokens[open_idx + 1], "SELECT", "WITH"
                ):
                    self.subqueries.append((open_idx + 1, close))
                self.pos = close + 1
                return {
                    "type": "exists",
                    "subquery_raw": self._raw(open_idx + 1, close),
                    "raw": self._raw(start, self.pos),
                }
            return {"type": "raw", "raw": self._raw(start, self.pos)}

        if _is_kw(tok, "CASE"):
            depth = 0
            i = self.pos
            found = False
            while i < self.end:
                t = self.tokens[i]
                if t.kind == "word":
                    u = t.value.upper()
                    if u == "CASE":
                        depth += 1
                    elif u == "END":
                        depth -= 1
                        if depth == 0:
                            i += 1
                            found = True
                            break
                i += 1
            if not found:
                self.failed = True
                i = self.end
            self.pos = i
            self._scan_subqueries(start, self.pos)
            return {"type": "raw", "raw": self._raw(start, self.pos)}

        if tok.kind in ("string", "number", "hex", "variable"):
            self.pos += 1
            val = parse_value_tokens([tok], self.text)
            return {"type": "value", "value": val, "raw": tok.raw}

        if tok.kind == "identifier":
            # Could be a qualified column reference.
            parts = [tok]
            self.pos += 1
            while (
                self.pos + 1 < self.end
                and _is_punct(self.tokens[self.pos], ".")
                and (
                    _is_ident(self.tokens[self.pos + 1])
                    or _is_punct(self.tokens[self.pos + 1], "*")
                )
            ):
                parts.append(self.tokens[self.pos])  # dot
                parts.append(self.tokens[self.pos + 1])
                self.pos += 2
            idents = [parts[0]] + [parts[i] for i in range(2, len(parts), 2)]
            name = idents[-1].value
            qualifier = idents[-2].value if len(idents) >= 2 else None
            database = idents[-3].value if len(idents) >= 3 else None
            node: dict[str, Any] = {
                "type": "column",
                "table": qualifier,
                "name": name,
                "raw": self._raw(start, self.pos),
            }
            if database is not None:
                node["database"] = database
            return node

        if tok.kind == "word":
            u = tok.value.upper()
            if u in ("NULL", "TRUE", "FALSE", "DEFAULT"):
                self.pos += 1
                val = parse_value_tokens([tok], self.text)
                return {"type": "value", "value": val, "raw": tok.raw}

            # Function call?
            if _is_punct(self._cur(1), "("):
                open_idx = self.pos + 1
                close = _match_paren(self.tokens, open_idx, self.end)
                if close is None:
                    self.failed = True
                    self.pos = self.end
                    return {"type": "raw", "raw": self._raw(start, self.pos)}
                name = tok.value
                self.pos = open_idx + 1
                if self.pos == close:
                    self.pos = close + 1
                    return {
                        "type": "call",
                        "name": name,
                        "args": [],
                        "raw": self._raw(start, self.pos),
                    }
                args: list[dict[str, Any]] = []
                ok = True
                while self.pos < close:
                    node = self._parse_or()
                    args.append(node)
                    if self.pos < close and _is_punct(self.tokens[self.pos], ","):
                        self.pos += 1
                        continue
                    if self.pos != close:
                        ok = False
                    break
                if not ok or self.pos != close:
                    self._scan_subqueries(start, close)
                    self.pos = close + 1
                    return {"type": "raw", "raw": self._raw(start, self.pos)}
                self.pos = close + 1
                return {
                    "type": "call",
                    "name": name,
                    "args": args,
                    "raw": self._raw(start, self.pos),
                }

            if u in _STOP_PRIMARY_WORDS:
                self.failed = True
                self.pos += 1
                return {"type": "raw", "raw": tok.raw}

            # Column reference (possibly qualified).
            parts = [tok]
            self.pos += 1
            while (
                self.pos + 1 < self.end
                and _is_punct(self.tokens[self.pos], ".")
                and (
                    _is_ident(self.tokens[self.pos + 1])
                    or _is_punct(self.tokens[self.pos + 1], "*")
                )
            ):
                parts.append(self.tokens[self.pos])
                parts.append(self.tokens[self.pos + 1])
                self.pos += 2
            idents = [parts[0]] + [parts[i] for i in range(2, len(parts), 2)]
            name = idents[-1].value
            qualifier = idents[-2].value if len(idents) >= 2 else None
            database = idents[-3].value if len(idents) >= 3 else None
            node = {
                "type": "column",
                "table": qualifier,
                "name": name,
                "raw": self._raw(start, self.pos),
            }
            if database is not None:
                node["database"] = database
            return node

        if tok.kind == "punct" and tok.value == "*":
            self.pos += 1
            return {"type": "star", "raw": "*"}

        # Unknown token: preserve it and continue (caller detects leftovers).
        self.pos += 1
        return {"type": "raw", "raw": tok.raw}


def _ast_children(node: dict[str, Any]) -> list[dict[str, Any]]:
    ntype = node.get("type")
    children: list[dict[str, Any]] = []
    if ntype == "logical":
        items = node.get("items")
        if isinstance(items, list):
            children.extend(x for x in items if isinstance(x, dict))
        return children
    if ntype in ("comparison", "binary"):
        for key in ("left", "right"):
            child = node.get(key)
            if isinstance(child, dict):
                children.append(child)
        return children
    if ntype in ("between", "not_between"):
        for key in ("expr", "low", "high"):
            child = node.get(key)
            if isinstance(child, dict):
                children.append(child)
        return children
    if ntype == "in":
        child = node.get("expr")
        if isinstance(child, dict):
            children.append(child)
        return children
    if ntype in ("not", "paren"):
        child = node.get("item")
        if isinstance(child, dict):
            children.append(child)
        return children
    if ntype in ("unary",):
        child = node.get("operand")
        if isinstance(child, dict):
            children.append(child)
        return children
    if ntype in ("is", "is_null", "is_not_null"):
        child = node.get("expr")
        if isinstance(child, dict):
            children.append(child)
        return children
    if ntype == "call":
        args = node.get("args")
        if isinstance(args, list):
            children.extend(x for x in args if isinstance(x, dict))
        return children
    return children


def _walk_ast(node: Any):
    if not isinstance(node, dict):
        return
    stack = [node]
    while stack:
        cur = stack.pop()
        if not isinstance(cur, dict):
            continue
        yield cur
        if "type" not in cur:
            # Value object; nothing further to walk.
            continue
        children = _ast_children(cur)
        for child in reversed(children):
            stack.append(child)


def _analyze_where_ast(
    ast: dict[str, Any] | None,
) -> tuple[
    list[str],
    list[str],
    dict[str, dict[str, Any]],
    dict[str, list[dict[str, Any]]],
    bool,
    bool,
    list[dict[str, Any]],
]:
    """Single AST walk: columns, equalities, IN lists, subquery/symbolic info."""
    columns: list[str] = []
    equality_columns: list[str] = []
    equality_values: dict[str, dict[str, Any]] = {}
    in_values: dict[str, list[dict[str, Any]]] = {}
    has_subquery = False
    symbolic = False
    column_nodes: list[dict[str, Any]] = []
    if ast is None:
        return (
            columns,
            equality_columns,
            equality_values,
            in_values,
            has_subquery,
            symbolic,
            column_nodes,
        )

    def add_col(name: str) -> None:
        if name and name != "*" and name not in columns:
            columns.append(name)

    for node in _walk_ast(ast):
        ntype = node.get("type")
        if ntype == "column":
            add_col(node.get("name", ""))
            column_nodes.append(node)
        elif ntype in ("subquery", "exists"):
            has_subquery = True
        elif ntype == "in":
            if node.get("subquery_raw") is not None:
                has_subquery = True
            else:
                expr = node.get("expr")
                if (
                    isinstance(expr, dict)
                    and expr.get("type") == "column"
                    and not node.get("not")
                ):
                    col = expr.get("name", "")
                    if col and col not in in_values:
                        in_values[col] = list(node.get("values", []))
        elif ntype == "comparison" and node.get("op") == "=":
            left = node.get("left")
            right = node.get("right")
            col_name = None
            val = None
            if isinstance(left, dict) and left.get("type") == "column" and isinstance(right, dict) and right.get("type") == "value":
                col_name = left.get("name")
                val = right.get("value")
            elif isinstance(right, dict) and right.get("type") == "column" and isinstance(left, dict) and left.get("type") == "value":
                col_name = right.get("name")
                val = left.get("value")
            if (
                col_name
                and isinstance(val, dict)
                and val.get("kind") in ("literal", "null")
            ):
                if col_name not in equality_columns:
                    equality_columns.append(col_name)
                if col_name not in equality_values:
                    equality_values[col_name] = val
        elif ntype == "value":
            val = node.get("value")
            if isinstance(val, dict) and val.get("kind") in ("variable", "expression", "unknown"):
                symbolic = True
    return (
        columns,
        equality_columns,
        equality_values,
        in_values,
        has_subquery,
        symbolic,
        column_nodes,
    )


def _collect_where_shape(ast: dict[str, Any] | None) -> tuple[list[str], list[str], dict[str, list[dict[str, Any]]], bool]:
    (
        columns,
        equality_columns,
        _equality_values,
        in_values,
        has_subquery,
        _sym,
        _nodes,
    ) = _analyze_where_ast(ast)
    return columns, equality_columns, in_values, has_subquery


def _ast_has_symbolic_values(ast: dict[str, Any] | None) -> bool:
    _cols, _eq, _eqv, _in, _sub, symbolic, _nodes = _analyze_where_ast(ast)
    return symbolic


# ---------------------------------------------------------------------------
# Token streaming / read/write collectors
# ---------------------------------------------------------------------------


class _Reads:
    def __init__(self) -> None:
        self._order: list[tuple[str, str]] = []
        self._map: dict[tuple[str, str], list[str]] = {}

    def add(self, table: str | None, source: str, columns: list[str] | None = None) -> None:
        if not table:
            return
        key = (table, source)
        if key not in self._map:
            self._map[key] = []
            self._order.append(key)
        cols = self._map[key]
        for col in columns or []:
            if col and col != "*" and col not in cols:
                cols.append(col)

    def to_list(self) -> list[dict[str, Any]]:
        return [
            {"table": table, "columns": list(self._map[(table, source)]), "source": source}
            for table, source in self._order
        ]


class _Writes:
    def __init__(self) -> None:
        self._order: list[tuple[str, str]] = []
        self._map: dict[tuple[str, str], list[str]] = {}

    def add(self, table: str | None, action: str, columns: list[str] | None = None) -> None:
        if not table:
            return
        key = (table, action)
        if key not in self._map:
            self._map[key] = []
            self._order.append(key)
        cols = self._map[key]
        for col in columns or []:
            if col and col not in cols:
                cols.append(col)

    def to_list(self) -> list[dict[str, Any]]:
        return [
            {"table": table, "columns": list(self._map[(table, action)]), "action": action}
            for table, action in self._order
        ]


# ---------------------------------------------------------------------------
# Table reference parsing helpers
# ---------------------------------------------------------------------------

_JOIN_COMPONENTS = frozenset(
    {
        "INNER",
        "LEFT",
        "RIGHT",
        "FULL",
        "OUTER",
        "CROSS",
        "NATURAL",
        "JOIN",
        "STRAIGHT_JOIN",
    }
)
_JOIN_START_WORDS = frozenset(
    {
        "JOIN",
        "INNER",
        "LEFT",
        "RIGHT",
        "FULL",
        "CROSS",
        "NATURAL",
        "STRAIGHT_JOIN",
    }
)
_ALIAS_STOP_WORDS = frozenset(
    {
        "WHERE",
        "SET",
        "ORDER",
        "LIMIT",
        "GROUP",
        "HAVING",
        "USING",
        "ON",
        "JOIN",
        "INNER",
        "LEFT",
        "RIGHT",
        "FULL",
        "CROSS",
        "NATURAL",
        "STRAIGHT_JOIN",
        "FOR",
        "LOCK",
        "UNION",
        "RETURNING",
        "VALUES",
        "PARTITION",
        "USE",
        "IGNORE",
        "FORCE",
        "AS",
    }
)
_ATTR_WORDS = frozenset(
    {
        "NOT",
        "NULL",
        "DEFAULT",
        "AUTO_INCREMENT",
        "PRIMARY",
        "UNIQUE",
        "KEY",
        "COMMENT",
        "COLLATE",
        "CHARACTER",
        "CHARSET",
        "REFERENCES",
        "CHECK",
        "ON",
        "GENERATED",
        "AS",
        "VIRTUAL",
        "STORED",
        "PERSISTENT",
        "COLUMN_FORMAT",
        "STORAGE",
        "SRID",
        "VISIBLE",
        "INVISIBLE",
        "FIRST",
        "AFTER",
        "AUTOINCREMENT",
    }
)


def _parse_qualified_name(
    tokens: list[Token], pos: int, end: int
) -> tuple[str | None, str | None, int]:
    if pos >= end or not _is_ident(tokens[pos]):
        return None, None, pos
    first = tokens[pos].value
    pos += 1
    if (
        pos + 1 < end
        and _is_punct(tokens[pos], ".")
        and _is_ident(tokens[pos + 1])
    ):
        second = tokens[pos + 1].value
        return first, second, pos + 2
    return None, first, pos


def _skip_index_hints(tokens: list[Token], pos: int, end: int) -> int:
    while pos < end:
        if (
            _is_kw(tokens[pos], "USE", "IGNORE", "FORCE")
            and pos + 1 < end
            and _is_kw(tokens[pos + 1], "INDEX", "KEY")
        ):
            pos += 2
            if pos < end and _is_punct(tokens[pos], "("):
                close = _match_paren(tokens, pos, end)
                pos = (close + 1) if close is not None else end
            continue
        if _is_kw(tokens[pos], "PARTITION") and pos + 1 < end and _is_punct(tokens[pos + 1], "("):
            close = _match_paren(tokens, pos + 1, end)
            pos = (close + 1) if close is not None else end
            continue
        break
    return pos


def _parse_table_refs(
    tokens: list[Token], start: int, end: int, text: str
) -> tuple[list[dict[str, Any]], dict[str, bool], int]:
    """Parse a FROM/UPDATE table-reference list into table descriptors."""
    tables: list[dict[str, Any]] = []
    has_join = False
    has_comma = False
    ok = True
    i = start
    current_join = "from"
    joined_table: dict[str, Any] | None = None

    while i < end:
        t = tokens[i]
        # Comma-separated table factor.
        if _is_punct(t, ","):
            if not tables:
                ok = False
                break
            has_comma = True
            current_join = "comma"
            i += 1
            joined_table = None
            continue

        # JOIN prefix.
        if _is_kw(t, *_JOIN_START_WORDS):
            j = i
            parts: list[str] = []
            while j < end and tokens[j].kind == "word" and tokens[j].value.upper() in _JOIN_COMPONENTS:
                parts.append(tokens[j].value.upper())
                j += 1
                if parts[-1] in ("JOIN", "STRAIGHT_JOIN"):
                    break
            if parts and parts[-1] in ("JOIN", "STRAIGHT_JOIN"):
                has_join = True
                current_join = " ".join(parts)
                i = j
                joined_table = None
            else:
                ok = False
                break

        if i >= end:
            ok = False
            break
        if not tables and current_join != "from":
            ok = False
            break

        # A parenthesised derived table / grouped join: only simple derived
        # subqueries are represented; nested joins are marked partial.
        if _is_punct(tokens[i], "("):
            close = _match_paren(tokens, i, end)
            if close is None:
                ok = False
                break
            inner_first = tokens[i + 1] if i + 1 < close else None
            derived = inner_first is not None and _is_kw(inner_first, "SELECT", "WITH")
            p = close + 1
            alias = None
            if p < end and _is_kw(tokens[p], "AS"):
                p += 1
                if p < end and _is_ident(tokens[p]):
                    alias = tokens[p].value
                    p += 1
            elif p < end and _is_ident(tokens[p]) and _kw(tokens[p]) not in _ALIAS_STOP_WORDS:
                alias = tokens[p].value
                p += 1
            factor: dict[str, Any] = {
                "database": None,
                "table": None,
                "alias": alias,
                "join_type": current_join,
                "derived": True,
                "subquery_range": (i + 1, close) if derived else None,
            }
            if not derived:
                ok = False
            p = _skip_index_hints(tokens, p, end)
            tables.append(factor)
            joined_table = factor
            i = p
            continue

        db, tbl, pos = _parse_qualified_name(tokens, i, end)
        if tbl is None:
            ok = False
            break
        alias = None
        if pos < end and _is_kw(tokens[pos], "AS"):
            pos += 1
            if pos < end and _is_ident(tokens[pos]):
                alias = tokens[pos].value
                pos += 1
        elif pos < end and _is_ident(tokens[pos]):
            t_alias = tokens[pos]
            if t_alias.kind == "identifier" or _kw(t_alias) not in _ALIAS_STOP_WORDS:
                alias = t_alias.value
                pos += 1
        pos = _skip_index_hints(tokens, pos, end)
        factor = {
            "database": db,
            "table": tbl,
            "alias": alias,
            "join_type": current_join,
            "derived": False,
        }
        tables.append(factor)
        joined_table = factor
        i = pos

        # ON / USING clause following a joined factor.
        if i < end and _is_kw(tokens[i], "ON"):
            i += 1
            on_start = i
            depth = 0
            while i < end:
                tt = tokens[i]
                if tt.kind == "punct":
                    if tt.value == "(":
                        depth += 1
                    elif tt.value == ")" and depth > 0:
                        depth -= 1
                    elif tt.value == "," and depth == 0:
                        break
                elif depth == 0 and tt.kind == "word":
                    u = tt.value.upper()
                    if u in _ALIAS_STOP_WORDS or u in _JOIN_START_WORDS or u in ("WHERE", "SET", "ORDER", "LIMIT", "GROUP", "HAVING", "USING", "ON"):
                        break
                i += 1
            if joined_table is not None:
                joined_table["on_range"] = (on_start, i)
        elif i < end and _is_kw(tokens[i], "USING"):
            i += 1
            if i < end and _is_punct(tokens[i], "("):
                close = _match_paren(tokens, i, end)
                if close is None:
                    ok = False
                    break
                cols: list[str] = []
                for s, e in _split_top_level(tokens, i + 1, close, ","):
                    col = _first_column_name(tokens, s, e)
                    if col:
                        cols.append(col)
                if joined_table is not None:
                    joined_table["using_columns"] = cols
                i = close + 1

        if i < end:
            nt = tokens[i]
            if _is_punct(nt, ",") or _is_kw(nt, *_JOIN_START_WORDS):
                continue
            # Anything else is unexpected (or the table list ended early).
            ok = False
            break

    if not tables:
        ok = False
    return tables, {"has_join": has_join, "has_comma": has_comma, "ok": ok}, i


def _first_column_name(tokens: list[Token], start: int, end: int) -> str | None:
    if start >= end:
        return None
    tok = tokens[start]
    if _is_ident(tok):
        return tok.value
    return None


def _key_columns_inside(tokens: list[Token], open_idx: int, end: int) -> tuple[list[str], int]:
    """Parse ``(col[(len)] [ASC|DESC], ...)`` starting at ``open_idx``."""
    close = _match_paren(tokens, open_idx, end)
    if close is None:
        return [], end
    cols: list[str] = []
    for s, e in _split_top_level(tokens, open_idx + 1, close, ","):
        if s < e and _is_ident(tokens[s]):
            cols.append(tokens[s].value)
    return cols, close + 1


def _extract_select_tables(
    tokens: list[Token], start: int, end: int, text: str
) -> list[str]:
    """Best-effort table extraction from a SELECT/subquery token range."""
    tables: list[str] = []

    def add(tbl: str | None) -> None:
        if tbl and tbl.lower() != "dual" and tbl not in tables:
            tables.append(tbl)

    i = start
    while i < end:
        tok = tokens[i]
        if _is_kw(tok, "FROM"):
            p = i + 1
            while p < end:
                if _is_punct(tokens[p], "("):
                    break
                if not _is_ident(tokens[p]):
                    break
                if _is_kw(tokens[p], "SELECT", "WITH", "LATERAL"):
                    break
                _db, tbl, p2 = _parse_qualified_name(tokens, p, end)
                if tbl is None:
                    break
                add(tbl)
                p = p2
                # optional alias
                if p < end and _is_kw(tokens[p], "AS"):
                    p += 1
                    if p < end and _is_ident(tokens[p]):
                        p += 1
                elif p < end and _is_ident(tokens[p]) and _kw(tokens[p]) not in _ALIAS_STOP_WORDS:
                    p += 1
                p = _skip_index_hints(tokens, p, end)
                if p < end and _is_punct(tokens[p], ","):
                    p += 1
                    continue
                break
        elif _is_kw(tok, "JOIN", "STRAIGHT_JOIN"):
            p = i + 1
            if p < end and _is_ident(tokens[p]) and not _is_kw(tokens[p], "SELECT", "WITH"):
                _db, tbl, _p2 = _parse_qualified_name(tokens, p, end)
                add(tbl)
        i += 1
    return tables


def _subquery_ranges(tokens: list[Token], start: int, end: int) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    i = start
    while i < end:
        if _is_punct(tokens[i], "(") and i + 1 < end and _is_kw(tokens[i + 1], "SELECT", "WITH"):
            close = _match_paren(tokens, i, end)
            if close is None:
                close = end
            ranges.append((i + 1, close))
            i = close + 1
            continue
        i += 1
    return ranges


# ---------------------------------------------------------------------------
# Statement parser result helper
# ---------------------------------------------------------------------------


def _result(
    kind: str,
    *,
    table: str | None = None,
    database: str | None = None,
    alias: str | None = None,
    writes: list[dict[str, Any]] | None = None,
    reads: list[dict[str, Any]] | None = None,
    assignments: list[dict[str, Any]] | None = None,
    insert: dict[str, Any] | None = None,
    selector: dict[str, Any] | None = None,
    symbolic: bool = False,
    flags: list[str] | None = None,
    diagnostics: list[dict[str, Any]] | None = None,
    parse_status: str = "parsed",
    ddl: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if selector is None:
        selector = {
            "type": "unknown",
            "table": table,
            "reason": "not_a_table_operation",
        }
    return {
        "kind": kind,
        "table": table,
        "database": database,
        "alias": alias,
        "writes": writes or [],
        "reads": reads or [],
        "assignments": assignments or [],
        "insert": insert,
        "selector": selector,
        "symbolic": symbolic,
        "flags": flags or [],
        "diagnostics": diagnostics or [],
        "parse_status": parse_status,
        "ddl": ddl,
    }


def _unresolved_result(
    code: str,
    message: str,
    *,
    flags: list[str] | None = None,
    severity: str = "error",
    table: str | None = None,
) -> dict[str, Any]:
    return _result(
        "unresolved",
        table=table,
        selector={
            "type": "unknown",
            "table": table,
            "reason": "unresolved_statement",
        },
        symbolic=True,
        flags=flags or [],
        diagnostics=[
            {"code": code, "severity": severity, "message": message},
        ],
        parse_status="unresolved",
    )


# ---------------------------------------------------------------------------
# Migration parser
# ---------------------------------------------------------------------------

_MARKER_RE = re.compile(r"(?im)^\s*--\s*(turtle-dump:\s*[^\r\n]+?)\s*$")


class _MigrationParser:
    def __init__(self, migration: DiscoveredMigration, cfg: Config) -> None:
        self.migration = migration
        self.cfg = cfg
        self.text = ""
        self.line_index: LineIndex | None = None
        self.ops: list[dict[str, Any]] = []
        self.file_diagnostics: list[dict[str, Any]] = []
        self.inner_statement_count = 0
        self.ledger_ids: list[str] = []
        self.guard_forms: list[str] = []

    # -- small utilities ---------------------------------------------------
    def _add_ledger_id(self, value: str) -> None:
        if value and value not in self.ledger_ids:
            self.ledger_ids.append(value)

    def _record_guard_form(self, form: str | None) -> None:
        if form and form not in self.guard_forms:
            self.guard_forms.append(form)

    def _resolve_table_ref(self, ref: str | None, tables: list[dict[str, Any]]) -> dict[str, Any] | None:
        if not ref:
            return None
        low = ref.lower()
        for table in tables:
            alias = table.get("alias")
            name = table.get("table")
            db = table.get("database")
            if alias and alias.lower() == low:
                return table
            if name and name.lower() == low:
                return table
            if db and name and f"{db}.{name}".lower() == low:
                return table
        return None

    def _add_subquery_reads(
        self,
        reads: _Reads,
        tokens: list[Token],
        ranges: list[tuple[int, int]],
        text: str,
        source: str,
    ) -> list[str]:
        found: list[str] = []
        for s, e in ranges:
            for tbl in _extract_select_tables(tokens, s, e, text):
                reads.add(tbl, source, [])
                if tbl not in found:
                    found.append(tbl)
        return found

    def _add_ast_column_reads(
        self,
        reads: _Reads,
        ast: dict[str, Any] | None,
        tables: list[dict[str, Any]],
        source: str,
    ) -> None:
        if ast is None:
            return
        nodes = [n for n in _walk_ast(ast) if n.get("type") == "column"]
        self._add_column_nodes_reads(reads, nodes, tables, source)

    def _add_column_nodes_reads(
        self,
        reads: _Reads,
        column_nodes: list[dict[str, Any]],
        tables: list[dict[str, Any]],
        source: str,
    ) -> None:
        for node in column_nodes:
            name = node.get("name") or ""
            if not name or name == "*":
                continue
            qual = node.get("table")
            if qual:
                target = self._resolve_table_ref(qual, tables)
                if target is not None and target.get("table"):
                    reads.add(target["table"], source, [name])
            elif tables and tables[0].get("table"):
                reads.add(tables[0]["table"], source, [name])

    def _add_join_reads(
        self,
        reads: _Reads,
        tokens: list[Token],
        tables: list[dict[str, Any]],
        text: str,
        subquery_ranges: list[tuple[int, int]] | None = None,
    ) -> None:
        for table in tables:
            on_range = table.get("on_range")
            if on_range:
                s, e = on_range
                cols = self._simple_columns(tokens, s, e)
                for qual, col in cols:
                    target = self._resolve_table_ref(qual, tables) if qual else table
                    if target is None:
                        target = table
                    if target.get("table"):
                        reads.add(target["table"], "join", [col])
                for sub_s, sub_e in _subquery_ranges(tokens, s, e):
                    for tbl in _extract_select_tables(tokens, sub_s, sub_e, text):
                        reads.add(tbl, "subquery", [])
            using_cols = table.get("using_columns")
            if using_cols:
                if table.get("table"):
                    reads.add(table["table"], "join", list(using_cols))
                if len(tables) >= 2 and tables[0].get("table"):
                    reads.add(tables[0]["table"], "join", list(using_cols))

    def _simple_columns(self, tokens: list[Token], start: int, end: int) -> list[tuple[str | None, str]]:
        """Rough column reference extraction used only for JOIN ON and SET."""
        result: list[tuple[str | None, str]] = []
        i = start
        while i < end:
            tok = tokens[i]
            if tok.kind == "identifier" or (
                tok.kind == "word"
                and tok.value.upper() not in _SQL_KEYWORDS
                and not (i + 1 < end and _is_punct(tokens[i + 1], "("))
            ):
                # Skip function argument keywords / literals; collect qualified or bare.
                if i + 1 < end and _is_punct(tokens[i + 1], ".") and i + 2 < end and _is_ident(tokens[i + 2]):
                    result.append((tok.value, tokens[i + 2].value))
                    i += 3
                    continue
                # Ignore alias qualifiers immediately followed by dot (handled above).
                if i > start and _is_punct(tokens[i - 1], "."):
                    i += 1
                    continue
                if tok.kind == "identifier" or tok.value.upper() not in _SQL_KEYWORDS:
                    result.append((None, tok.value))
            i += 1
        return result

    # -- operation emission -------------------------------------------------
    def _emit(
        self,
        stmt_ordinal: int,
        operation_ordinal: int,
        role: str,
        effective: bool,
        parsed: dict[str, Any],
        *,
        condition: dict[str, Any] | None,
        source_text: str,
        source: dict[str, Any],
        tokens: list[Token] | None,
        base_flags: list[str] | None = None,
        base_diags: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        kind = parsed.get("kind", "unresolved")
        status = parsed.get("parse_status", "parsed")
        flags: list[str] = []
        for f in (base_flags or []) + list(parsed.get("flags", [])):
            if f and f not in flags:
                flags.append(f)
        diags: list[dict[str, Any]] = []
        for d in (base_diags or []) + list(parsed.get("diagnostics", [])):
            if d:
                diags.append(d)
        if status == "unresolved":
            confidence = "unresolved"
        elif parsed.get("symbolic"):
            confidence = "static_symbolic"
        elif role == "effective" and condition is not None:
            confidence = "static_conditional"
        else:
            confidence = "static_exact"
        database = parsed.get("database") or self.migration.database
        target_database = parsed.get("database") or self.migration.database
        selector = parsed.get("selector")
        if not isinstance(selector, dict):
            selector = {"type": "unknown", "table": parsed.get("table"), "reason": "not_a_table_operation"}
        op = {
            "id": operation_id(
                self.migration.relpath,
                stmt_ordinal,
                operation_ordinal,
                kind,
            ),
            "migration_id": self.migration.migration_id,
            "path": self.migration.relpath,
            "database": database,
            "stream": self.migration.stream,
            "statement_ordinal": stmt_ordinal,
            "operation_ordinal": operation_ordinal,
            "role": role,
            "effective": bool(effective),
            "kind": kind,
            "table": parsed.get("table"),
            "target_database": target_database,
            "alias": parsed.get("alias"),
            "writes": parsed.get("writes") or [],
            "reads": parsed.get("reads") or [],
            "assignments": parsed.get("assignments") or [],
            "insert": parsed.get("insert"),
            "selector": selector,
            "condition": condition,
            "parse_status": status,
            "confidence": confidence,
            "raw_excerpt": _normalize_excerpt(source_text, tokens),
            "source": source,
            "flags": flags,
            "diagnostics": diags,
            "ddl": parsed.get("ddl"),
            "schema_key_evidence": None,
        }
        self.ops.append(op)
        return op

    def _base_diags_with_offset(
        self, diags: list[dict[str, Any]], base_offset: int
    ) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for d in diags:
            nd = dict(d)
            if isinstance(nd.get("start_offset"), int):
                nd["start_offset"] += base_offset
            if isinstance(nd.get("end_offset"), int):
                nd["end_offset"] += base_offset
            out.append(nd)
        return out

    def _guard_condition(
        self, guard_form: str | None, ledger_id: str | None
    ) -> dict[str, Any] | None:
        if guard_form is None:
            return None
        return {
            "type": "ledger_guard",
            "guard_form": guard_form,
            "ledger_id": ledger_id,
        }

    # -- top-level parse ----------------------------------------------------
    def parse_loaded(self, text: str) -> dict[str, Any]:
        self.text = text
        self.line_index = LineIndex(text)
        statements = split_native(text)
        return self._build_result(statements)

    def _build_result(self, statements: list[Statement]) -> dict[str, Any]:
        assert self.line_index is not None
        for st in statements:
            raw = self.text[st.start_offset : st.end_offset]
            self._process_native_statement(st, raw)
        unresolved_count = sum(1 for op in self.ops if op["parse_status"] == "unresolved")
        effective_count = sum(1 for op in self.ops if op["effective"])
        if unresolved_count == 0:
            overall = "partial" if any(op["parse_status"] == "partial" for op in self.ops) else "parsed"
        else:
            if any(op["parse_status"] != "unresolved" for op in self.ops):
                overall = "partial"
            else:
                overall = "unresolved"
        if not self.ops:
            overall = "parsed" if not self.file_diagnostics else "unresolved"

        if not self.guard_forms:
            guard_form = "none"
        elif len(self.guard_forms) == 1:
            guard_form = self.guard_forms[0]
        else:
            guard_form = "other"

        migration_diags: list[dict[str, Any]] = list(self.file_diagnostics)
        for op in self.ops:
            for diag in op.get("diagnostics", []):
                nd = dict(diag)
                nd.setdefault("operation_id", op["id"])
                nd.setdefault("statement_ordinal", op["statement_ordinal"])
                migration_diags.append(nd)

        if unresolved_count == 0 and not self.file_diagnostics:
            parse_status = overall
        elif unresolved_count > 0:
            parse_status = overall
        else:
            parse_status = "partial" if self.ops else "unresolved"

        return {
            "migration": {
                "guard_form": guard_form,
                "ledger_ids": list(self.ledger_ids),
                "markers": self.markers,
                "encoding": self.encoding,
                "has_bom": self.has_bom,
                "line_ending": self.line_ending,
                "statement_count": len(statements),
                "inner_statement_count": self.inner_statement_count,
                "operation_count": len(self.ops),
                "effective_operation_count": effective_count,
                "unresolved_count": unresolved_count,
                "parse_status": parse_status,
                "diagnostics": migration_diags,
            },
            "operations": self.ops,
            "diagnostics": migration_diags,
        }

    # -- native statement dispatch -----------------------------------------
    def _process_native_statement(self, st: Statement, raw: str) -> None:
        assert self.line_index is not None
        tok_res = tokenize_sql(raw)
        tokens = tok_res.tokens
        base_diags = self._base_diags_with_offset(tok_res.diagnostics, st.start_offset)
        base_flags = list(tok_res.flags)
        source = {
            "start_line": st.start_line,
            "end_line": st.end_line,
            "start_offset": st.start_offset,
            "end_offset": st.end_offset,
            "statement_sha256": sha256_text(raw),
        }
        stmt_ord = st.ordinal
        if not tokens:
            parsed = _unresolved_result(
                "empty_statement",
                "native statement contains no SQL tokens",
                flags=base_flags,
                severity="warning",
            )
            self._emit(
                stmt_ord,
                1,
                "wrapper",
                False,
                parsed,
                condition=None,
                source_text=raw,
                source=source,
                tokens=None,
                base_flags=base_flags,
                base_diags=base_diags,
            )
            return

        first = _kw(tokens[0])
        # Preamble SET statements at top level.
        if first == "SET":
            parsed = self._parse_set(tokens, raw)
            self._emit(
                stmt_ord,
                1,
                "preamble",
                False,
                parsed,
                condition=None,
                source_text=raw,
                source=source,
                tokens=tokens,
                base_flags=base_flags,
                base_diags=base_diags,
            )
            return
        # Wrapper DROP PROCEDURE / DROP FUNCTION.
        if first == "DROP" and len(tokens) >= 2 and _is_kw(tokens[1], "PROCEDURE", "FUNCTION"):
            parsed = self._parse_drop_procedure(tokens, raw)
            self._emit(
                stmt_ord,
                1,
                "wrapper",
                False,
                parsed,
                condition=None,
                source_text=raw,
                source=source,
                tokens=tokens,
                base_flags=base_flags,
                base_diags=base_diags,
            )
            return
        # CREATE PROCEDURE wrapper with body.
        if first == "CREATE" and self._is_create_procedure(tokens):
            self._process_create_procedure(
                st, stmt_ord, raw, tokens, source, base_flags, base_diags
            )
            return
        # Top-level CALL add_migration() is a wrapper invocation.
        if first == "CALL":
            call_target = self._call_target(tokens)
            if call_target and call_target.lower() == "add_migration":
                parsed = _result(
                    "call",
                    flags=base_flags or [],
                    parse_status="parsed",
                )
                self._emit(
                    stmt_ord,
                    1,
                    "wrapper",
                    False,
                    parsed,
                    condition=None,
                    source_text=raw,
                    source=source,
                    tokens=tokens,
                    base_flags=base_flags,
                    base_diags=base_diags,
                )
                return

        parsed = self._parse_statement_tokens(tokens, raw)
        if base_diags or tok_res.flags:
            if base_diags:
                parsed["diagnostics"] = list(parsed.get("diagnostics", [])) + base_diags
                if parsed.get("parse_status") == "parsed":
                    parsed["parse_status"] = "partial"
            for f in base_flags:
                if f not in parsed.setdefault("flags", []):
                    parsed["flags"].append(f)
        self._emit(
            stmt_ord,
            1,
            "effective",
            True,
            parsed,
            condition=None,
            source_text=raw,
            source=source,
            tokens=tokens,
            base_flags=[],
            base_diags=[],
        )

    # -- wrapper helpers ----------------------------------------------------
    def _is_create_procedure(self, tokens: list[Token]) -> bool:
        i = 0
        if _is_kw(tokens[0], "CREATE"):
            i = 1
        else:
            return False
        if i + 2 < len(tokens) and _is_kw(tokens[i], "OR") and _is_kw(tokens[i + 1], "REPLACE"):
            i += 2
        if i < len(tokens) and _is_kw(tokens[i], "DEFINER"):
            i += 1
            if i < len(tokens) and _is_punct(tokens[i], "="):
                i += 1
            if i < len(tokens):
                # definer user/host can be tokens with @, ., strings
                i += 1
                while i < len(tokens) and not _is_kw(tokens[i], "PROCEDURE", "FUNCTION"):
                    i += 1
        return i < len(tokens) and _is_kw(tokens[i], "PROCEDURE", "FUNCTION")

    def _parse_drop_procedure(self, tokens: list[Token], raw: str) -> dict[str, Any]:
        pos = 1
        if pos < len(tokens) and _is_kw(tokens[pos], "IF"):
            pos += 1
            if pos < len(tokens) and _is_kw(tokens[pos], "EXISTS"):
                pos += 1
        if pos < len(tokens) and _is_ident(tokens[pos]):
            return _result("drop_procedure", selector={
                "type": "unknown",
                "table": None,
                "reason": "not_a_table_operation",
            })
        return _result(
            "drop_procedure",
            parse_status="partial",
            diagnostics=[
                {
                    "code": "drop_procedure_missing_name",
                    "severity": "warning",
                    "message": "DROP PROCEDURE has no procedure name",
                }
            ],
        )

    def _call_target(self, tokens: list[Token]) -> str | None:
        if len(tokens) >= 2 and _is_ident(tokens[1]):
            return tokens[1].value
        return None

    def _process_create_procedure(
        self,
        st: Statement,
        stmt_ord: int,
        raw: str,
        tokens: list[Token],
        source: dict[str, Any],
        base_flags: list[str],
        base_diags: list[dict[str, Any]],
    ) -> None:
        assert self.line_index is not None
        wrapper_parsed = _result("create_procedure", flags=base_flags)
        # Locate body BEGIN at top level after PROCEDURE keyword.
        proc_idx = None
        for i, tok in enumerate(tokens):
            if _is_kw(tok, "PROCEDURE", "FUNCTION"):
                proc_idx = i
                break
        begin_idx = None
        if proc_idx is not None:
            depth = 0
            for i in range(proc_idx + 1, len(tokens)):
                tok = tokens[i]
                if tok.kind == "punct":
                    if tok.value == "(":
                        depth += 1
                    elif tok.value == ")" and depth > 0:
                        depth -= 1
                elif depth == 0 and _is_kw(tok, "BEGIN"):
                    begin_idx = i
                    break
        outer_end_idx = None
        if begin_idx is not None:
            for i in range(len(tokens) - 1, begin_idx, -1):
                tok = tokens[i]
                if _is_kw(tok, "END"):
                    nxt = tokens[i + 1] if i + 1 < len(tokens) else None
                    if _is_kw(nxt, "IF", "LOOP", "WHILE", "REPEAT", "CASE"):
                        continue
                    outer_end_idx = i
                    break
        if (
            begin_idx is None
            or outer_end_idx is None
            or tokens[begin_idx].end > tokens[outer_end_idx].start
        ):
            wrapper_parsed = _result(
                "create_procedure",
                flags=base_flags,
                parse_status="unresolved",
                diagnostics=[
                    {
                        "code": "procedure_body_unparseable",
                        "severity": "error",
                        "message": "CREATE PROCEDURE body BEGIN/END could not be located",
                    }
                ],
            )
            self._emit(
                stmt_ord,
                1,
                "wrapper",
                False,
                wrapper_parsed,
                condition=None,
                source_text=raw,
                source=source,
                tokens=tokens,
                base_flags=base_flags,
                base_diags=base_diags,
            )
            return

        # Emit the wrapper op first (ordinal 1).
        self._emit(
            stmt_ord,
            1,
            "wrapper",
            False,
            wrapper_parsed,
            condition=None,
            source_text=raw,
            source=source,
            tokens=tokens,
            base_flags=base_flags,
            base_diags=base_diags,
        )

        body_start_abs = st.start_offset + tokens[begin_idx].end
        body_end_abs = st.start_offset + tokens[outer_end_idx].start
        chunks = split_inner_statements(
            self.text,
            body_start_abs,
            body_end_abs,
            base_line_index=self.line_index,
        )
        self.inner_statement_count += len(chunks)
        op_ord = 2
        wrapper_guard_form: str | None = None
        wrapper_ledger_id: str | None = None
        wrapper_op_start = len(self.ops)

        for chunk in chunks:
            chunk_text = chunk.text
            tok_res = tokenize_sql(chunk_text)
            ctokens = tok_res.tokens
            cdiags = self._base_diags_with_offset(tok_res.diagnostics, chunk.start_offset)
            cflags = list(tok_res.flags)
            if not ctokens:
                # Comment-only (or whitespace-only) chunk: counted above but no
                # operation is emitted.
                continue
            # A guard line such as ``IF ... THEN`` has no semicolon of its own,
            # so split_inner_statements keeps the first body statement in the
            # same chunk.  Queue segments so the guard prefix is emitted as a
            # non-effective guard op and the remainder is handled normally.
            queue: list[list[Token]] = [ctokens]
            while queue:
                seg_tokens = queue.pop(0)
                if not seg_tokens:
                    continue
                local_start = seg_tokens[0].start
                local_end = seg_tokens[-1].end
                seg_raw = chunk_text[local_start:local_end]
                abs_start = chunk.start_offset + local_start
                abs_end = chunk.start_offset + local_end
                csource = {
                    "start_line": self.line_index.line_at(abs_start),
                    "end_line": self.line_index.line_at(max(abs_start, abs_end - 1)),
                    "start_offset": abs_start,
                    "end_offset": abs_end,
                    "statement_sha256": sha256_text(seg_raw),
                }
                guard = self._classify_guard_chunk(seg_tokens, chunk_text)
                if guard is not None:
                    gform = guard.get("guard_form")
                    if gform:
                        wrapper_guard_form = gform
                        self._record_guard_form(gform)
                    for lid in guard.get("ledger_ids", []):
                        self._add_ledger_id(lid)
                        if wrapper_ledger_id is None:
                            wrapper_ledger_id = lid
                    prefix_len = guard.get("prefix_end", len(seg_tokens))
                    prefix_tokens = seg_tokens[:prefix_len]
                    if prefix_tokens:
                        p_start = prefix_tokens[0].start
                        p_end = prefix_tokens[-1].end
                        p_abs_start = chunk.start_offset + p_start
                        p_abs_end = chunk.start_offset + p_end
                        psource = {
                            "start_line": self.line_index.line_at(p_abs_start),
                            "end_line": self.line_index.line_at(max(p_abs_start, p_abs_end - 1)),
                            "start_offset": p_abs_start,
                            "end_offset": p_abs_end,
                            "statement_sha256": sha256_text(chunk_text[p_start:p_end]),
                        }
                    else:
                        psource = csource
                    parsed = guard["parsed"]
                    if cdiags:
                        parsed.setdefault("diagnostics", []).extend(cdiags)
                        if parsed.get("parse_status") == "parsed":
                            parsed["parse_status"] = "partial"
                    for f in cflags:
                        if f not in parsed.setdefault("flags", []):
                            parsed["flags"].append(f)
                    self._emit(
                        stmt_ord,
                        op_ord,
                        "guard",
                        False,
                        parsed,
                        condition=None,
                        source_text=chunk_text,
                        source=psource,
                        tokens=prefix_tokens or seg_tokens,
                        base_flags=[],
                        base_diags=[],
                    )
                    op_ord += 1
                    rem_idx = guard.get("remainder_start")
                    if rem_idx is not None and rem_idx < len(seg_tokens):
                        queue.insert(0, seg_tokens[rem_idx:])
                    continue

                parsed = self._parse_statement_tokens(seg_tokens, chunk_text)
                if cdiags:
                    parsed["diagnostics"] = list(parsed.get("diagnostics", [])) + cdiags
                    if parsed.get("parse_status") == "parsed":
                        parsed["parse_status"] = "partial"
                for f in cflags:
                    if f not in parsed.setdefault("flags", []):
                        parsed["flags"].append(f)
                cond = self._guard_condition(wrapper_guard_form, wrapper_ledger_id)
                self._emit(
                    stmt_ord,
                    op_ord,
                    "effective",
                    True,
                    parsed,
                    condition=cond,
                    source_text=chunk_text,
                    source=csource,
                    tokens=seg_tokens,
                    base_flags=[],
                    base_diags=[],
                )
                op_ord += 1

        # If guard chunks appeared after body SQL (unusual ordering), patch the
        # effective operations so they still carry the ledger guard condition.
        if wrapper_guard_form is not None:
            for op in self.ops[wrapper_op_start:]:
                if op["role"] == "effective" and op["condition"] is None:
                    op["condition"] = self._guard_condition(wrapper_guard_form, wrapper_ledger_id)
                    if op["confidence"] == "static_exact":
                        op["confidence"] = "static_conditional"

    # -- guard classification ----------------------------------------------
    def _looks_like_count_select(self, tokens: list[Token]) -> bool:
        if not _is_kw(tokens[0], "SET"):
            return False
        if len(tokens) < 2 or tokens[1].kind == "variable":
            return False
        has_select = False
        has_count = False
        has_migrations = False
        for tok in tokens:
            if _is_kw(tok, "SELECT"):
                has_select = True
            elif _is_kw(tok, "COUNT"):
                has_count = True
            elif _is_ident(tok) and tok.value.lower() == "migrations":
                has_migrations = True
        return has_select and has_migrations and (has_count or True)

    def _extract_guard_ids(self, tokens: list[Token], text: str) -> list[str]:
        ids: list[str] = []
        native = self.migration.native_id
        for i, tok in enumerate(tokens):
            if _is_ident(tok) and tok.value.lower() == "id":
                j = i + 1
                if j < len(tokens) and _is_punct(tokens[j], "="):
                    j += 1
                    if j < len(tokens) and tokens[j].kind == "string":
                        if tokens[j].value not in ids:
                            ids.append(tokens[j].value)
                elif j < len(tokens) and _is_kw(tokens[j], "IN"):
                    j += 1
                    if j < len(tokens) and _is_punct(tokens[j], "("):
                        close = _match_paren(tokens, j, len(tokens))
                        if close is not None:
                            for s, e in _split_top_level(tokens, j + 1, close, ","):
                                if s < e and tokens[s].kind == "string":
                                    if tokens[s].value not in ids:
                                        ids.append(tokens[s].value)
        if not ids:
            for tok in tokens:
                if tok.kind == "string" and (
                    tok.value == native or re.fullmatch(r"\d{14}", tok.value)
                ):
                    if tok.value not in ids:
                        ids.append(tok.value)
        if not ids and tokens and _is_kw(tokens[0], "INSERT", "REPLACE"):
            for tok in tokens:
                if tok.kind == "string" and tok.value not in ids:
                    ids.append(tok.value)
        return ids

    def _classify_guard_chunk(self, tokens: list[Token], text: str) -> dict[str, Any] | None:
        first = _kw(tokens[0])
        if first == "DECLARE":
            parsed = _result(
                "control",
                selector={"type": "unknown", "table": None, "reason": "ledger_guard_machinery"},
                flags=["guard_declare"],
            )
            return {"parsed": parsed, "ledger_ids": [], "guard_form": None}
        if first == "END":
            parsed = _result(
                "control",
                selector={"type": "unknown", "table": None, "reason": "ledger_guard_machinery"},
                flags=["guard_end"],
            )
            return {"parsed": parsed, "ledger_ids": [], "guard_form": None}
        if first in ("ELSE", "ELSEIF"):
            parsed = _result(
                "control",
                selector={"type": "unknown", "table": None, "reason": "ledger_guard_machinery"},
                flags=["guard_else"],
            )
            return {"parsed": parsed, "ledger_ids": [], "guard_form": "other" if first == "ELSEIF" else None}
        if first == "SET" and self._looks_like_count_select(tokens):
            ids = self._extract_guard_ids(tokens, text)
            reads = _Reads()
            reads.add("migrations", "ledger", ["id"])
            parsed = _result(
                "ledger_select",
                table="migrations",
                reads=reads.to_list(),
                selector={
                    "type": "unknown",
                    "table": "migrations",
                    "reason": "ledger_guard",
                },
                flags=["ledger_select"],
            )
            return {
                "parsed": parsed,
                "ledger_ids": ids,
                "guard_form": "count_if_v0",
            }
        if first == "IF":
            depth = 0
            then_idx = None
            for idx, tok in enumerate(tokens):
                if tok.kind == "punct":
                    if tok.value == "(":
                        depth += 1
                    elif tok.value == ")" and depth > 0:
                        depth -= 1
                elif depth == 0 and _is_kw(tok, "THEN"):
                    then_idx = idx
                    break
            if then_idx is not None:
                prefix = tokens[: then_idx + 1]
                remainder_start = then_idx + 1 if then_idx + 1 < len(tokens) else None
            else:
                prefix = tokens
                remainder_start = None
            ids = self._extract_guard_ids(prefix, text)
            has_select = any(_is_kw(t, "SELECT") for t in prefix)
            has_not_exists = False
            for i in range(len(prefix) - 1):
                if _is_kw(prefix[i], "NOT") and _is_kw(prefix[i + 1], "EXISTS"):
                    has_not_exists = True
                    break
            has_migrations = any(_is_ident(t) and t.value.lower() == "migrations" for t in prefix)
            has_v_zero = False
            for i in range(len(prefix) - 3):
                if (
                    _is_ident(prefix[i])
                    and prefix[i].value.lower() == "v"
                    and _is_punct(prefix[i + 1], "=")
                    and prefix[i + 2].kind == "number"
                    and prefix[i + 2].value == "0"
                ):
                    has_v_zero = True
                    break
            if has_not_exists and has_select and has_migrations:
                gform = "if_not_exists"
            elif has_v_zero:
                gform = "count_if_v0"
            else:
                gform = "other"
            reads = _Reads()
            reads.add("migrations", "ledger", ["id"])
            parsed = _result(
                "ledger_guard",
                table="migrations",
                reads=reads.to_list(),
                selector={
                    "type": "unknown",
                    "table": "migrations",
                    "reason": "ledger_guard",
                },
                flags=["ledger_guard"],
            )
            return {
                "parsed": parsed,
                "ledger_ids": ids,
                "guard_form": gform,
                "prefix_end": len(prefix),
                "remainder_start": remainder_start,
            }
        if first in ("INSERT", "REPLACE"):
            # Detect INSERT [IGNORE] INTO migrations ...
            i = 1
            if i < len(tokens) and _is_kw(tokens[i], "IGNORE", "LOW_PRIORITY", "DELAYED", "HIGH_PRIORITY"):
                i += 1
            if i < len(tokens) and _is_kw(tokens[i], "INTO"):
                i += 1
            db, tbl, _ = _parse_qualified_name(tokens, i, len(tokens))
            if tbl and tbl.lower() == "migrations":
                ids = self._extract_guard_ids(tokens, text)
                writes = _Writes()
                writes.add("migrations", "insert", ["id"])
                parsed = _result(
                    "ledger_insert",
                    table="migrations",
                    writes=writes.to_list(),
                    selector={
                        "type": "unknown",
                        "table": "migrations",
                        "reason": "ledger_guard",
                    },
                    flags=["ledger_insert"],
                )
                return {"parsed": parsed, "ledger_ids": ids, "guard_form": None}
        return None

    # -- effective statement dispatch --------------------------------------
    def _parse_statement_tokens(self, tokens: list[Token], text: str) -> dict[str, Any]:
        first = _kw(tokens[0])
        try:
            if first == "UPDATE":
                return self._parse_update(tokens, text)
            if first == "DELETE":
                return self._parse_delete(tokens, text)
            if first == "INSERT" or first == "REPLACE":
                return self._parse_insert(tokens, text)
            if first == "CREATE":
                return self._parse_create(tokens, text)
            if first == "ALTER":
                return self._parse_alter(tokens, text)
            if first == "DROP":
                return self._parse_drop(tokens, text)
            if first == "TRUNCATE":
                return self._parse_truncate(tokens, text)
            if first == "SET":
                return self._parse_set(tokens, text)
            if first == "PREPARE":
                return self._parse_prepare(tokens, text)
            if first == "EXECUTE":
                return self._parse_execute(tokens, text)
            if first == "DEALLOCATE":
                return self._parse_deallocate(tokens, text)
            if first in ("START", "BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE"):
                return self._parse_transaction(tokens, text)
            if first == "CALL":
                return self._parse_call(tokens, text)
            if first == "DO":
                return _result(
                    "other",
                    selector={"type": "unknown", "table": None, "reason": "do_statement"},
                    flags=["do_statement"],
                    symbolic=True,
                )
            if first == "SELECT":
                return self._parse_select_other(tokens, text)
            if first == "USE":
                return _result(
                    "other",
                    selector={"type": "unknown", "table": None, "reason": "use_statement"},
                    flags=["use_statement"],
                )
        except Exception as exc:  # never drop a statement because of a parser bug
            return _unresolved_result(
                "parser_internal_error",
                f"parser failed on statement: {exc}",
            )
        return _unresolved_result(
            "unsupported_statement",
            f"unsupported or malformed statement starting with {tokens[0].raw!r}",
            severity="warning",
        )

    # -- assignment parsing -------------------------------------------------
    def _parse_assignment_list(
        self,
        tokens: list[Token],
        start: int,
        end: int,
        text: str,
        tables: list[dict[str, Any]],
        *,
        start_ordinal: int = 1,
        flags: list[str] | None = None,
        diagnostics: list[dict[str, Any]] | None = None,
    ) -> tuple[list[dict[str, Any]], bool, bool, int]:
        assignments: list[dict[str, Any]] = []
        symbolic = False
        ok = True
        ordinal = start_ordinal
        seen: dict[tuple[str, str], int] = {}
        ranges = _split_top_level(tokens, start, end, ",")
        if not ranges:
            return [], False, False, ordinal
        for s, e in ranges:
            if s >= e:
                ok = False
                continue
            # Locate top-level '=' or ':='.
            depth = 0
            op_idx = None
            i = s
            while i < e:
                t = tokens[i]
                if t.kind == "punct":
                    if t.value == "(":
                        depth += 1
                    elif t.value == ")" and depth > 0:
                        depth -= 1
                    elif depth == 0 and t.value in ("=", ":="):
                        op_idx = i
                        break
                i += 1
            if op_idx is None or op_idx == s or op_idx + 1 >= e:
                ok = False
                if diagnostics is not None:
                    diagnostics.append(
                        {
                            "code": "malformed_assignment",
                            "severity": "error",
                            "message": "assignment is missing '=' or value",
                        }
                    )
                continue
            # Parse lvalue identifiers separated by dots.
            lparts: list[Token] = []
            valid_lhs = True
            j = s
            expect_ident = True
            while j < op_idx:
                t = tokens[j]
                if expect_ident:
                    if not _is_ident(t):
                        valid_lhs = False
                        break
                    lparts.append(t)
                    expect_ident = False
                else:
                    if not _is_punct(t, "."):
                        valid_lhs = False
                        break
                    expect_ident = True
                j += 1
            if not valid_lhs or expect_ident or not lparts:
                ok = False
                if diagnostics is not None:
                    diagnostics.append(
                        {
                            "code": "malformed_assignment_target",
                            "severity": "error",
                            "message": "assignment target is not a column reference",
                        }
                    )
                continue
            col = lparts[-1].value
            qualifier = lparts[-2].value if len(lparts) >= 2 else None
            target = None
            if qualifier:
                target = self._resolve_table_ref(qualifier, tables)
                if target is None and len(tables) == 1:
                    target = tables[0]
                if target is None:
                    ok = False
                    if diagnostics is not None:
                        diagnostics.append(
                            {
                                "code": "unresolved_assignment_target",
                                "severity": "warning",
                                "message": f"assignment qualifier {qualifier!r} does not match a table alias",
                                "column": col,
                            }
                        )
                    if tables:
                        target = tables[0]
                    else:
                        continue
            else:
                if tables:
                    target = tables[0]
                else:
                    continue
            target_table = target.get("table") if target else None
            if not target_table:
                ok = False
                continue
            val = parse_value_tokens(tokens[op_idx + 1 : e], text)
            if val["kind"] in ("variable", "expression", "unknown"):
                symbolic = True
            key = (target_table.lower(), col.lower())
            if key in seen:
                if flags is not None and "repeated_assignment" not in flags:
                    flags.append("repeated_assignment")
                if diagnostics is not None:
                    diagnostics.append(
                        {
                            "code": "repeated_assignment",
                            "severity": "warning",
                            "message": f"column {target_table}.{col} is assigned more than once in one statement",
                            "table": target_table,
                            "column": col,
                        }
                    )
            else:
                seen[key] = ordinal
            assignments.append(
                {
                    "column": col,
                    "value": val,
                    "target_table": target_table,
                    "ordinal": ordinal,
                }
            )
            ordinal += 1
        return assignments, symbolic, ok, ordinal

    def _writes_from_assignments(self, assignments: list[dict[str, Any]], action: str) -> _Writes:
        writes = _Writes()
        for a in assignments:
            writes.add(a["target_table"], action, [a["column"]])
        return writes

    # -- UPDATE -------------------------------------------------------------
    def _parse_update(self, tokens: list[Token], text: str) -> dict[str, Any]:
        flags: list[str] = []
        diagnostics: list[dict[str, Any]] = []
        partial = False
        i = 1
        if i < len(tokens) and _is_kw(tokens[i], "LOW_PRIORITY"):
            i += 1
        if i < len(tokens) and _is_kw(tokens[i], "IGNORE"):
            flags.append("update_ignore")
            i += 1
        # Find top-level SET.
        set_idx = None
        depth = 0
        for j in range(i, len(tokens)):
            t = tokens[j]
            if t.kind == "punct":
                if t.value == "(":
                    depth += 1
                elif t.value == ")" and depth > 0:
                    depth -= 1
            elif depth == 0 and _is_kw(t, "SET"):
                set_idx = j
                break
        if set_idx is None:
            return _unresolved_result("malformed_update", "UPDATE has no top-level SET clause")
        tables, join_info, ref_end = _parse_table_refs(tokens, i, set_idx, text)
        if not tables or not ref_end or any(t.get("table") is None for t in tables):
            return _unresolved_result("malformed_update", "UPDATE target table cannot be parsed")
        if ref_end != set_idx:
            # Trailing tokens before SET (unrecognised hints etc.) -> partial.
            partial = True
            diagnostics.append(
                {
                    "code": "update_table_reference_partial",
                    "severity": "warning",
                    "message": "some tokens before SET were not parsed as table references",
                }
            )
            flags.append("partial_table_reference")
        multi_table = bool(join_info["has_join"] or join_info["has_comma"])
        if multi_table:
            flags.append("multi_table")
        if join_info["has_join"]:
            flags.append("join")

        after_set = set_idx + 1
        clauses = _clause_positions(tokens, after_set, len(tokens))
        boundary_positions = [p for p in clauses.values() if p >= after_set]
        assign_end = min(boundary_positions) if boundary_positions else len(tokens)
        if assign_end <= after_set:
            return _unresolved_result("malformed_update", "UPDATE SET clause has no assignments")
        assignments, symbolic, ok, _next_ord = self._parse_assignment_list(
            tokens,
            after_set,
            assign_end,
            text,
            tables,
            flags=flags,
            diagnostics=diagnostics,
        )
        if not assignments:
            return _unresolved_result("malformed_update", "UPDATE SET clause has no valid assignments")
        if not ok:
            partial = True
            diagnostics.append(
                {
                    "code": "update_assignment_partial",
                    "severity": "warning",
                    "message": "some UPDATE assignments could not be fully parsed",
                }
            )
        writes = self._writes_from_assignments(assignments, "update")
        reads = _Reads()

        # Reads from SET RHS symbolic references (column/expression).
        for a in assignments:
            val = a["value"]
            if val.get("kind") in ("variable", "expression"):
                ref = val.get("ref")
                if ref and not str(ref).startswith("@") and ref != "*":
                    # Only treat simple symbolic refs as columns; function names
                    # (e.g. IF) were filtered by _first_symbolic_ref.
                    if not (isinstance(ref, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", ref) and val.get("kind") == "expression" and val.get("raw", "").strip().upper().startswith(ref.upper() + "(")):
                        reads.add(a["target_table"], "set", [ref])

        where_ast = None
        where_raw = None
        where_columns: list[str] = []
        equality_columns: list[str] = []
        equality_values: dict[str, dict[str, Any]] = {}
        in_values: dict[str, list[dict[str, Any]]] = {}
        has_subquery = False
        subquery_ranges: list[tuple[int, int]] = []
        subquery_tables: list[str] = []
        any_in_truncated = False
        if "where" in clauses and clauses["where"] >= after_set:
            w_start = clauses["where"] + 1
            # WHERE ends at the earliest later clause.
            later = [p for k, p in clauses.items() if k != "where" and p > clauses["where"]]
            w_end = min(later) if later else len(tokens)
            if w_start < w_end:
                raw_where = _raw_slice(text, tokens, w_start, w_end).strip()
                wp = _WhereParser(tokens, text, w_start, w_end, self.cfg)
                where_ast, failed, subquery_ranges = wp.parse()
                where_raw = raw_where
                any_in_truncated = wp.in_list_truncated
                if any_in_truncated and "in_list_truncated" not in flags:
                    flags.append("in_list_truncated")
                if failed:
                    partial = True
                    diagnostics.append(
                        {
                            "code": "where_expression_unparsed",
                            "severity": "warning",
                            "message": "WHERE expression uses syntax the AST parser preserved as raw",
                        }
                    )
                (
                    where_columns,
                    equality_columns,
                    equality_values,
                    in_values,
                    ast_subquery,
                    ast_symbolic,
                    column_nodes,
                ) = _analyze_where_ast(where_ast)
                has_subquery = has_subquery or ast_subquery
                if ast_symbolic:
                    symbolic = True
                if subquery_ranges:
                    found = self._add_subquery_reads(reads, tokens, subquery_ranges, text, "subquery")
                    if found:
                        has_subquery = True
                        for tbl in found:
                            if tbl not in subquery_tables:
                                subquery_tables.append(tbl)
                self._add_column_nodes_reads(reads, column_nodes, tables, "where")

        if "order" in clauses:
            flags.append("order_by")
        if "limit" in clauses:
            flags.append("limit")
        self._add_join_reads(reads, tokens, tables, text)
        # Subqueries in assignment RHS.
        for s, e in _subquery_ranges(tokens, after_set, assign_end):
            found = self._add_subquery_reads(reads, tokens, [(s, e)], text, "subquery")
            if found:
                has_subquery = True
                for tbl in found:
                    if tbl not in subquery_tables:
                        subquery_tables.append(tbl)
        if has_subquery and "subquery" not in flags:
            flags.append("subquery")

        primary = tables[0]
        all_tables = [t["table"] for t in tables if t.get("table") and t["table"].lower() != "dual"]
        if multi_table or join_info["has_join"]:
            selector: dict[str, Any] = {
                "type": "join_derived",
                "table": primary["table"],
                "raw": where_raw,
                "where": where_ast,
                "columns": where_columns,
                "equality_columns": equality_columns,
                "equality_values": equality_values,
                "in_values": in_values,
                "truncated": any_in_truncated,
                "source_tables": all_tables,
                "evidence": "where",
            }
        elif has_subquery:
            source_tables = list(all_tables)
            for tbl in subquery_tables:
                if tbl not in source_tables:
                    source_tables.append(tbl)
            selector = {
                "type": "subquery_derived",
                "table": primary["table"],
                "raw": where_raw,
                "where": where_ast,
                "columns": where_columns,
                "equality_columns": equality_columns,
                "equality_values": equality_values,
                "in_values": in_values,
                "truncated": any_in_truncated,
                "source_tables": source_tables,
                "evidence": "where",
            }
        elif where_ast is None:
            selector = {
                "type": "all_rows",
                "table": primary["table"],
                "raw": None,
                "where": None,
                "columns": [],
                "equality_columns": [],
                "equality_values": {},
                "in_values": {},
                "truncated": False,
                "evidence": "where",
            }
        else:
            selector = {
                "type": "predicate",
                "table": primary["table"],
                "where": where_ast,
                "columns": where_columns,
                "raw": where_raw,
                "equality_columns": equality_columns,
                "equality_values": equality_values,
                "in_values": in_values,
                "truncated": any_in_truncated,
                "evidence": "where",
            }
        status = "partial" if partial else "parsed"
        return _result(
            "update",
            table=primary["table"],
            database=primary.get("database"),
            alias=primary.get("alias"),
            writes=writes.to_list(),
            reads=reads.to_list(),
            assignments=assignments,
            selector=selector,
            symbolic=symbolic,
            flags=flags,
            diagnostics=diagnostics,
            parse_status=status,
        )

    # -- DELETE -------------------------------------------------------------
    def _target_names_from_list(
        self, tokens: list[Token], start: int, end: int
    ) -> list[str]:
        targets: list[str] = []
        for s, e in _split_top_level(tokens, start, end, ","):
            if s >= e:
                continue
            # Accept [db.]tbl[.*|alias]
            parts: list[str] = []
            j = s
            while j < e:
                t = tokens[j]
                if _is_ident(t):
                    parts.append(t.value)
                    j += 1
                elif _is_punct(t, "."):
                    j += 1
                elif _is_punct(t, "*"):
                    j += 1
                else:
                    break
            if parts:
                targets.append(parts[-1])
        return targets

    def _parse_delete(self, tokens: list[Token], text: str) -> dict[str, Any]:
        flags: list[str] = []
        diagnostics: list[dict[str, Any]] = []
        partial = False
        i = 1
        while i < len(tokens) and _is_kw(tokens[i], "LOW_PRIORITY", "QUICK", "IGNORE"):
            if _is_kw(tokens[i], "IGNORE"):
                flags.append("delete_ignore")
            i += 1
        explicit_targets: list[str] | None = None
        multi_syntax = False
        using_idx = None
        from_idx = None

        if i < len(tokens) and _is_kw(tokens[i], "FROM"):
            from_idx = i
            i += 1
            clauses_after = _clause_positions(tokens, i, len(tokens))
            if "using" in clauses_after:
                using_idx = clauses_after["using"]
                explicit_targets = self._target_names_from_list(tokens, i, using_idx)
                ref_start = using_idx + 1
                multi_syntax = True
            else:
                ref_start = i
        else:
            # Multi-table form: DELETE t1[, t2] FROM table_refs ...
            depth = 0
            for j in range(i, len(tokens)):
                t = tokens[j]
                if t.kind == "punct":
                    if t.value == "(":
                        depth += 1
                    elif t.value == ")" and depth > 0:
                        depth -= 1
                elif depth == 0 and _is_kw(t, "FROM"):
                    from_idx = j
                    break
            if from_idx is None:
                return _unresolved_result("malformed_delete", "DELETE has no top-level FROM clause")
            explicit_targets = self._target_names_from_list(tokens, i, from_idx)
            ref_start = from_idx + 1
            multi_syntax = True

        clauses = _clause_positions(tokens, ref_start, len(tokens))
        ref_end = len(tokens)
        for key in ("where", "order", "limit", "using"):
            if key in clauses and clauses[key] >= ref_start:
                ref_end = min(ref_end, clauses[key])
        tables, join_info, parsed_end = _parse_table_refs(tokens, ref_start, ref_end, text)
        if not tables or any(t.get("table") is None for t in tables):
            return _unresolved_result("malformed_delete", "DELETE table reference cannot be parsed")
        if parsed_end != ref_end:
            partial = True
            diagnostics.append(
                {
                    "code": "delete_table_reference_partial",
                    "severity": "warning",
                    "message": "some tokens in DELETE table reference were not parsed",
                }
            )
        has_join = join_info["has_join"]
        multi_table = bool(
            multi_syntax
            or has_join
            or join_info["has_comma"]
            or (explicit_targets is not None and len(explicit_targets) > 1)
        )
        if multi_table:
            flags.append("multi_table")
        if has_join:
            flags.append("join")

        # Resolve delete target tables.
        target_entries: list[dict[str, Any]] = []
        if explicit_targets is not None:
            for name in explicit_targets:
                entry = self._resolve_table_ref(name, tables)
                if entry is None:
                    # Try matching by table name directly.
                    for t in tables:
                        if t.get("table") and t["table"].lower() == name.lower():
                            entry = t
                            break
                if entry is None:
                    entry = {"table": name, "database": None, "alias": None}
                if all(
                    (e.get("table") or "").lower() != (entry.get("table") or "").lower()
                    for e in target_entries
                ):
                    target_entries.append(entry)
        else:
            target_entries = [tables[0]]
        if not target_entries:
            target_entries = [tables[0]]

        writes = _Writes()
        for entry in target_entries:
            writes.add(entry.get("table"), "delete", [])

        reads = _Reads()
        where_ast = None
        where_raw = None
        where_columns: list[str] = []
        equality_columns: list[str] = []
        equality_values: dict[str, dict[str, Any]] = {}
        in_values: dict[str, list[dict[str, Any]]] = {}
        has_subquery = False
        subquery_ranges: list[tuple[int, int]] = []
        subquery_tables: list[str] = []
        any_in_truncated = False
        ast_symbolic = False
        if "where" in clauses and clauses["where"] >= ref_start:
            w_start = clauses["where"] + 1
            later = [
                p
                for k, p in clauses.items()
                if k not in ("where",) and p > clauses["where"]
            ]
            w_end = min(later) if later else len(tokens)
            if w_start < w_end:
                where_raw = _raw_slice(text, tokens, w_start, w_end).strip()
                wp = _WhereParser(tokens, text, w_start, w_end, self.cfg)
                where_ast, failed, subquery_ranges = wp.parse()
                any_in_truncated = wp.in_list_truncated
                if any_in_truncated and "in_list_truncated" not in flags:
                    flags.append("in_list_truncated")
                if failed:
                    partial = True
                    diagnostics.append(
                        {
                            "code": "where_expression_unparsed",
                            "severity": "warning",
                            "message": "WHERE expression uses syntax the AST parser preserved as raw",
                        }
                    )
                (
                    where_columns,
                    equality_columns,
                    equality_values,
                    in_values,
                    ast_subquery,
                    ast_symbolic,
                    column_nodes,
                ) = _analyze_where_ast(where_ast)
                has_subquery = has_subquery or ast_subquery
                if subquery_ranges:
                    found = self._add_subquery_reads(reads, tokens, subquery_ranges, text, "subquery")
                    if found:
                        has_subquery = True
                        for tbl in found:
                            if tbl not in subquery_tables:
                                subquery_tables.append(tbl)
                self._add_column_nodes_reads(reads, column_nodes, tables, "where")
        if "order" in clauses:
            flags.append("order_by")
        if "limit" in clauses:
            flags.append("limit")
        self._add_join_reads(reads, tokens, tables, text)
        if has_subquery and "subquery" not in flags:
            flags.append("subquery")

        primary = target_entries[0]
        all_tables = [t["table"] for t in tables if t.get("table") and t["table"].lower() != "dual"]
        if multi_table or has_join:
            selector: dict[str, Any] = {
                "type": "join_derived",
                "table": primary.get("table"),
                "raw": where_raw,
                "where": where_ast,
                "columns": where_columns,
                "equality_columns": equality_columns,
                "equality_values": equality_values,
                "in_values": in_values,
                "truncated": any_in_truncated,
                "source_tables": all_tables,
                "evidence": "where",
            }
        elif has_subquery:
            source_tables = list(all_tables)
            for tbl in subquery_tables:
                if tbl not in source_tables:
                    source_tables.append(tbl)
            selector = {
                "type": "subquery_derived",
                "table": primary.get("table"),
                "raw": where_raw,
                "where": where_ast,
                "columns": where_columns,
                "equality_columns": equality_columns,
                "equality_values": equality_values,
                "in_values": in_values,
                "truncated": any_in_truncated,
                "source_tables": source_tables,
                "evidence": "where",
            }
        elif where_ast is None:
            selector = {
                "type": "all_rows",
                "table": primary.get("table"),
                "raw": None,
                "where": None,
                "columns": [],
                "equality_columns": [],
                "equality_values": {},
                "in_values": {},
                "truncated": False,
                "evidence": "where",
            }
        else:
            selector = {
                "type": "predicate",
                "table": primary.get("table"),
                "where": where_ast,
                "columns": where_columns,
                "raw": where_raw,
                "equality_columns": equality_columns,
                "equality_values": equality_values,
                "in_values": in_values,
                "truncated": any_in_truncated,
                "evidence": "where",
            }
        status = "partial" if partial else "parsed"
        return _result(
            "delete",
            table=primary.get("table"),
            database=primary.get("database"),
            alias=primary.get("alias"),
            writes=writes.to_list(),
            reads=reads.to_list(),
            selector=selector,
            symbolic=ast_symbolic,
            flags=flags,
            diagnostics=diagnostics,
            parse_status=status,
        )

    # -- INSERT / REPLACE ---------------------------------------------------
    def _parse_select_reads(
        self,
        tokens: list[Token],
        start: int,
        end: int,
        text: str,
        source: str = "select",
    ) -> list[dict[str, Any]]:
        """Extract simple SELECT source read metadata (tables, columns, WHERE).

        Used by INSERT ... SELECT so dependency analysis can relate source row
        reads to earlier writes. Complex joins/subqueries remain conservative
        (table-level reads with their raw selector preserved).
        """
        s, e = start, end
        while s < e and _is_punct(tokens[s], "("):
            close = _match_paren(tokens, s, e)
            if close == e - 1:
                s += 1
                e -= 1
            else:
                break
        select_idx = None
        from_idx = None
        depth = 0
        for idx in range(s, e):
            tok = tokens[idx]
            if _is_punct(tok, "("):
                depth += 1
            elif _is_punct(tok, ")") and depth > 0:
                depth -= 1
            elif depth == 0 and _is_kw(tok, "SELECT") and select_idx is None:
                select_idx = idx
            elif depth == 0 and _is_kw(tok, "FROM") and select_idx is not None:
                from_idx = idx
                break
        tables = _extract_select_tables(tokens, from_idx if from_idx is not None else s, e, text)
        if not tables:
            return []
        cols: list[str] = []
        if select_idx is not None and from_idx is not None and select_idx + 1 < from_idx:
            for rs, re_ in _split_top_level(tokens, select_idx + 1, from_idx, ","):
                j = rs
                while j < re_ and _is_kw(tokens[j], "DISTINCT", "ALL", "SQL_CALC_FOUND_ROWS"):
                    j += 1
                idents = [
                    tokens[k].value
                    for k in range(j, re_)
                    if _is_ident(tokens[k])
                    and not _is_kw(tokens[k], "AS", "CASE", "WHEN", "THEN", "ELSE", "END", "NULL", "IF", "CAST")
                ]
                if idents:
                    cols.append(idents[-1])
        if any(c == "*" for c in cols):
            cols = []
        where_ast = None
        where_raw = None
        where_columns: list[str] = []
        equality_columns: list[str] = []
        equality_values: dict[str, dict[str, Any]] = {}
        in_values: dict[str, list[dict[str, Any]]] = {}
        has_subquery = False
        if from_idx is not None:
            clauses = _clause_positions(tokens, from_idx, e)
            if "where" in clauses:
                w_start = clauses["where"] + 1
                later = [p for k, p in clauses.items() if k != "where" and p > clauses["where"]]
                w_end = min(later) if later else e
                if w_start < w_end:
                    where_raw = _raw_slice(text, tokens, w_start, w_end).strip()
                    wp = _WhereParser(tokens, text, w_start, w_end, self.cfg)
                    where_ast, _failed, sub_ranges = wp.parse()
                    (
                        where_columns,
                        equality_columns,
                        equality_values,
                        in_values,
                        ast_subquery,
                        _ast_symbolic,
                        _column_nodes,
                    ) = _analyze_where_ast(where_ast)
                    has_subquery = ast_subquery or bool(sub_ranges)
        reads_out: list[dict[str, Any]] = []
        primary = tables[0]
        for idx, tbl in enumerate(tables):
            if where_ast is not None and not has_subquery:
                sel: dict[str, Any] = {
                    "type": "predicate",
                    "table": tbl,
                    "raw": where_raw,
                    "where": where_ast,
                    "columns": list(where_columns),
                    "equality_columns": list(equality_columns),
                    "equality_values": dict(equality_values),
                    "in_values": {k: list(v) for k, v in in_values.items()},
                    "truncated": False,
                    "evidence": "where",
                }
            elif where_ast is not None and has_subquery:
                sel = {
                    "type": "subquery_derived",
                    "table": tbl,
                    "raw": where_raw,
                    "where": where_ast,
                    "columns": list(where_columns),
                    "equality_columns": list(equality_columns),
                    "equality_values": dict(equality_values),
                    "in_values": {k: list(v) for k, v in in_values.items()},
                    "truncated": False,
                    "evidence": "where",
                }
            else:
                sel = {
                    "type": "all_rows",
                    "table": tbl,
                    "raw": None,
                    "where": None,
                    "columns": [],
                    "evidence": "where",
                }
            reads_out.append(
                {
                    "table": tbl,
                    "columns": list(cols) if idx == 0 else [],
                    "source": source,
                    "selector": sel,
                }
            )
        return reads_out

    def _parse_insert(self, tokens: list[Token], text: str) -> dict[str, Any]:
        flags: list[str] = []
        diagnostics: list[dict[str, Any]] = []
        partial = False
        select_reads_list: list[dict[str, Any]] = []
        replace = _is_kw(tokens[0], "REPLACE")
        i = 1
        ignore = False
        while i < len(tokens) and _is_kw(
            tokens[i], "LOW_PRIORITY", "DELAYED", "HIGH_PRIORITY", "IGNORE"
        ):
            if _is_kw(tokens[i], "IGNORE"):
                ignore = True
                flags.append("insert_ignore")
            i += 1
        if i < len(tokens) and _is_kw(tokens[i], "INTO"):
            i += 1
        db, table, i = _parse_qualified_name(tokens, i, len(tokens))
        if table is None:
            return _unresolved_result("malformed_insert", "INSERT/REPLACE target table is missing")
        alias = None
        if i < len(tokens) and _is_kw(tokens[i], "AS"):
            i += 1
            if i < len(tokens) and _is_ident(tokens[i]):
                alias = tokens[i].value
                i += 1
        entry = {"database": db, "table": table, "alias": alias, "derived": False}
        tables = [entry]

        columns: list[str] = []
        columns_explicit = False
        if i < len(tokens) and _is_punct(tokens[i], "("):
            close = _match_paren(tokens, i, len(tokens))
            if close is None:
                return _unresolved_result("malformed_insert", "INSERT column list has unbalanced parentheses")
            first_inside = tokens[i + 1] if i + 1 < close else None
            if first_inside is not None and _is_kw(first_inside, "SELECT", "WITH"):
                # Parenthesised SELECT; handled by select mode below.
                pass
            else:
                ranges = _split_top_level(tokens, i + 1, close, ",")
                col_list: list[str] = []
                valid = True
                for s, e in ranges:
                    if s < e and e - s == 1 and _is_ident(tokens[s]):
                        col_list.append(tokens[s].value)
                    else:
                        valid = False
                        break
                if valid and col_list:
                    columns = col_list
                    columns_explicit = True
                    i = close + 1
                elif not ranges and i + 1 == close:
                    # INSERT INTO t () VALUES ()
                    columns = []
                    columns_explicit = True
                    i = close + 1
                else:
                    return _unresolved_result("malformed_insert", "INSERT column list is invalid")

        clauses = _clause_positions(tokens, i, len(tokens))
        on_dup_idx = clauses.get("on_duplicate")
        body_end = on_dup_idx if on_dup_idx is not None else len(tokens)

        mode = "values"
        rows: list[list[dict[str, Any]]] = []
        row_count = 0
        rows_truncated = False
        select_raw: str | None = None
        symbolic = False
        assignments: list[dict[str, Any]] = []
        next_ordinal = 1

        first_body = _kw(tokens[i]) if i < len(tokens) else ""
        if first_body in ("VALUES", "VALUE"):
            i += 1
            mode = "values"
            max_rows = int(self.cfg.max_insert_rows)
            j = i
            while j < body_end:
                if _is_punct(tokens[j], ","):
                    j += 1
                    continue
                if not _is_punct(tokens[j], "("):
                    partial = True
                    diagnostics.append(
                        {
                            "code": "insert_values_syntax",
                            "severity": "error",
                            "message": "expected '(' starting an INSERT values row",
                        }
                    )
                    break
                close = _match_paren(tokens, j, body_end)
                if close is None:
                    partial = True
                    diagnostics.append(
                        {
                            "code": "insert_values_unbalanced",
                            "severity": "error",
                            "message": "INSERT values row has unbalanced parentheses",
                        }
                    )
                    break
                row_count += 1
                if len(rows) < max_rows:
                    row: list[dict[str, Any]] = []
                    for rs, re_ in _split_top_level(tokens, j + 1, close, ","):
                        val = parse_value_tokens(tokens[rs:re_], text)
                        if val["kind"] in ("variable", "expression", "unknown"):
                            symbolic = True
                        row.append(val)
                    rows.append(row)
                else:
                    rows_truncated = True
                j = close + 1
            if row_count == 0:
                return _unresolved_result("malformed_insert", "INSERT VALUES has no value rows")
            if row_count > max_rows:
                rows_truncated = True
                flags.append("rows_truncated")
            if diagnostics:
                flags.append("insert_values_partial")
        elif first_body in ("SELECT", "WITH"):
            mode = "select"
            select_raw = _raw_slice(text, tokens, i, body_end).strip()
            reads_tmp = _Reads()
            detailed = self._parse_select_reads(tokens, i, body_end, text, "select")
            if detailed:
                for item in detailed:
                    reads_tmp.add(item["table"], "select", [])
            else:
                for tbl in _extract_select_tables(tokens, i, body_end, text):
                    reads_tmp.add(tbl, "select", [])
            for s, e in _subquery_ranges(tokens, i, body_end):
                for tbl in _extract_select_tables(tokens, s, e, text):
                    reads_tmp.add(tbl, "subquery", [])
            select_reads_list = reads_tmp.to_list()
            if detailed:
                # Preserve one detailed entry per source table (including
                # source selector for dependency/lineage evidence).
                for item in detailed:
                    for existing in select_reads_list:
                        if existing.get("table") == item.get("table") and existing.get("source") == "select":
                            existing.update(item)
                            break
                for extra in select_reads_list:
                    if extra.get("source") == "subquery":
                        for item in detailed:
                            item.setdefault("subquery_tables", [])
                            if extra.get("table") and extra["table"] not in item["subquery_tables"]:
                                item["subquery_tables"].append(extra["table"])
                select_reads_list = detailed + [
                    r for r in select_reads_list if r.get("source") == "subquery"
                ]
            symbolic = True
        elif first_body == "SET":
            mode = "set"
            assignment_start = i + 1
            if assignment_start >= body_end:
                return _unresolved_result("malformed_insert", "INSERT SET has no assignments")
            assignments, sym, ok, next_ordinal = self._parse_assignment_list(
                tokens,
                assignment_start,
                body_end,
                text,
                tables,
                start_ordinal=1,
                flags=flags,
                diagnostics=diagnostics,
            )
            if not assignments:
                return _unresolved_result("malformed_insert", "INSERT SET has no valid assignments")
            symbolic = symbolic or sym
            columns = [a["column"] for a in assignments]
            columns_explicit = True
            rows = [[a["value"] for a in assignments]]
            row_count = 1
            if not ok:
                partial = True
                flags.append("insert_assignment_partial")
        elif i < body_end and _is_punct(tokens[i], "("):
            # INSERT INTO t (SELECT ...) or (VALUES ...)? Treat SELECT only.
            close = _match_paren(tokens, i, body_end)
            first_inside = tokens[i + 1] if close is not None and i + 1 < close else None
            if first_inside is not None and _is_kw(first_inside, "SELECT", "WITH"):
                mode = "select"
                select_raw = _raw_slice(text, tokens, i, body_end).strip()
                reads_tmp = _Reads()
                detailed = self._parse_select_reads(tokens, i, body_end, text, "select")
                if detailed:
                    for item in detailed:
                        reads_tmp.add(item["table"], "select", [])
                else:
                    for tbl in _extract_select_tables(tokens, i, body_end, text):
                        reads_tmp.add(tbl, "select", [])
                for s, e in _subquery_ranges(tokens, i, body_end):
                    for tbl in _extract_select_tables(tokens, s, e, text):
                        reads_tmp.add(tbl, "subquery", [])
                select_reads_list = reads_tmp.to_list()
                if detailed:
                    for extra in select_reads_list:
                        if extra.get("source") == "subquery":
                            for item in detailed:
                                item.setdefault("subquery_tables", [])
                                if extra.get("table") and extra["table"] not in item["subquery_tables"]:
                                    item["subquery_tables"].append(extra["table"])
                    select_reads_list = detailed + [
                        r for r in select_reads_list if r.get("source") == "subquery"
                    ]
                symbolic = True
            else:
                return _unresolved_result("malformed_insert", "INSERT statement has no VALUES, SET or SELECT")
        else:
            return _unresolved_result("malformed_insert", "INSERT statement has no VALUES, SET or SELECT")

        on_dup_list: list[dict[str, Any]] | None = None
        if on_dup_idx is not None:
            flags.append("on_duplicate_key_update")
            # Find UPDATE keyword after ON DUPLICATE KEY.
            upd_idx = on_dup_idx + 3
            if upd_idx < len(tokens) and _is_kw(tokens[upd_idx], "UPDATE"):
                upd_start = upd_idx + 1
                if upd_start < len(tokens):
                    dup_assignments, dup_sym, dup_ok, next_ordinal = self._parse_assignment_list(
                        tokens,
                        upd_start,
                        len(tokens),
                        text,
                        tables,
                        start_ordinal=next_ordinal,
                        flags=flags,
                        diagnostics=diagnostics,
                    )
                    if dup_assignments:
                        on_dup_list = dup_assignments
                        assignments = assignments + dup_assignments
                        symbolic = symbolic or dup_sym
                    if not dup_ok:
                        partial = True
                        flags.append("on_duplicate_partial")
                else:
                    partial = True
                    diagnostics.append(
                        {
                            "code": "on_duplicate_missing_assignments",
                            "severity": "warning",
                            "message": "ON DUPLICATE KEY UPDATE has no assignments",
                        }
                    )
            else:
                partial = True
                diagnostics.append(
                    {
                        "code": "on_duplicate_malformed",
                        "severity": "warning",
                        "message": "ON DUPLICATE KEY UPDATE is malformed",
                    }
                )

        insert_obj: dict[str, Any] = {
            "columns": list(columns),
            "rows": rows,
            "row_count": row_count,
            "rows_truncated": rows_truncated,
            "mode": mode,
            "ignore": ignore,
            "replace": replace,
            "on_duplicate_key_update": on_dup_list,
            "select_raw": select_raw,
        }
        writes = _Writes()
        write_action = "replace" if replace else "insert"
        writes.add(table, write_action, columns)
        reads: list[dict[str, Any]] = []
        source_tables: list[str] = []
        if mode == "select":
            reads = select_reads_list
            for r in reads:
                tbl = r.get("table")
                if tbl and tbl not in source_tables:
                    source_tables.append(tbl)
        selector: dict[str, Any] = {
            "type": "unknown",
            "table": table,
            "reason": "insert_payload",
            "columns": list(columns),
        }
        if source_tables:
            selector["source_tables"] = source_tables
        if replace:
            flags.append("replace")
        if mode == "select":
            flags.append("insert_select")
        if rows_truncated and "rows_truncated" not in flags:
            flags.append("rows_truncated")
        if first_body == "VALUES" and columns_explicit and columns:
            # Optional mild check for value count mismatch.
            for row in rows:
                if len(row) != len(columns):
                    diagnostics.append(
                        {
                            "code": "insert_column_count_mismatch",
                            "severity": "warning",
                            "message": "INSERT row value count does not match column list count",
                        }
                    )
                    break
        kind = "replace" if replace else ("insert_select" if mode == "select" else "insert")
        status = "partial" if partial else "parsed"
        return _result(
            kind,
            table=table,
            database=db,
            alias=alias,
            writes=writes.to_list(),
            reads=reads,
            assignments=assignments,
            insert=insert_obj,
            selector=selector,
            symbolic=symbolic,
            flags=flags,
            diagnostics=diagnostics,
            parse_status=status,
        )

    # -- DDL ----------------------------------------------------------------
    def _parse_create(self, tokens: list[Token], text: str) -> dict[str, Any]:
        i = 1
        if i + 1 < len(tokens) and _is_kw(tokens[i], "OR") and _is_kw(tokens[i + 1], "REPLACE"):
            i += 2
        temporary = False
        if i < len(tokens) and _is_kw(tokens[i], "TEMPORARY"):
            temporary = True
            i += 1
        if i < len(tokens) and _is_kw(tokens[i], "TABLE"):
            return self._parse_create_table(tokens, i + 1, text, temporary=temporary)
        # CREATE [UNIQUE|FULLTEXT|SPATIAL] INDEX
        unique = False
        index_kind = ""
        j = i
        if j < len(tokens) and _is_kw(tokens[j], "UNIQUE"):
            unique = True
            index_kind = "UNIQUE"
            j += 1
        elif j < len(tokens) and _is_kw(tokens[j], "FULLTEXT", "SPATIAL"):
            index_kind = _kw(tokens[j])
            j += 1
        if j < len(tokens) and _is_kw(tokens[j], "INDEX"):
            return self._parse_create_index(tokens, j + 1, text, unique=unique, index_kind=index_kind)
        return _unresolved_result(
            "unsupported_create",
            "unsupported or malformed CREATE statement",
            severity="warning",
        )

    def _parse_column_def(
        self, tokens: list[Token], start: int, end: int, text: str
    ) -> dict[str, Any] | None:
        if start >= end or not _is_ident(tokens[start]):
            return None
        name = tokens[start].value
        i = start + 1
        type_start = i
        depth = 0
        while i < end:
            t = tokens[i]
            if t.kind == "punct":
                if t.value == "(":
                    depth += 1
                elif t.value == ")" and depth > 0:
                    depth -= 1
            elif depth == 0 and t.kind == "word" and t.value.upper() in _ATTR_WORDS:
                break
            i += 1
        type_end = i
        if type_end > type_start:
            type_raw = text[tokens[type_start].start : tokens[type_end - 1].end]
            type_str = _normalize_ws(type_raw)
        else:
            type_str = ""
        nullable = True
        default: dict[str, Any] | None = None
        auto_increment = False
        primary_inline = False
        unique_inline = False
        references: dict[str, Any] | None = None
        position: dict[str, Any] | None = None
        j = type_end
        while j < end:
            t = tokens[j]
            if t.kind == "word":
                u = t.value.upper()
                if u == "NOT" and j + 1 < end and _is_kw(tokens[j + 1], "NULL"):
                    nullable = False
                    j += 2
                    continue
                if u == "NULL":
                    nullable = True
                    j += 1
                    continue
                if u == "DEFAULT":
                    j += 1
                    ds = j
                    d = 0
                    while j < end:
                        tt = tokens[j]
                        if tt.kind == "punct":
                            if tt.value == "(":
                                d += 1
                            elif tt.value == ")" and d > 0:
                                d -= 1
                        elif d == 0 and tt.kind == "word" and tt.value.upper() in _ATTR_WORDS:
                            break
                        j += 1
                    default = parse_value_tokens(tokens[ds:j], text)
                    continue
                if u == "AUTO_INCREMENT":
                    auto_increment = True
                    j += 1
                    continue
                if u == "PRIMARY":
                    if j + 1 < end and _is_kw(tokens[j + 1], "KEY"):
                        primary_inline = True
                        nullable = False
                        j += 2
                    else:
                        j += 1
                    continue
                if u == "UNIQUE":
                    unique_inline = True
                    j += 1
                    if j < end and _is_kw(tokens[j], "KEY"):
                        j += 1
                    continue
                if u == "KEY":
                    primary_inline = True
                    nullable = False
                    j += 1
                    continue
                if u == "COMMENT":
                    j += 1
                    if j < end and tokens[j].kind == "string":
                        j += 1
                    continue
                if u == "COLLATE":
                    j += 1
                    if j < end:
                        j += 1
                    continue
                if u in ("CHARACTER", "CHARSET"):
                    j += 1
                    if u == "CHARACTER" and j < end and _is_kw(tokens[j], "SET"):
                        j += 1
                    if j < end:
                        j += 1
                    continue
                if u == "ON":
                    j += 1
                    if j < end and _is_kw(tokens[j], "UPDATE"):
                        j += 1
                    d = 0
                    while j < end:
                        tt = tokens[j]
                        if tt.kind == "punct":
                            if tt.value == "(":
                                d += 1
                            elif tt.value == ")" and d > 0:
                                d -= 1
                        elif d == 0 and tt.kind == "word" and tt.value.upper() in _ATTR_WORDS:
                            break
                        j += 1
                    continue
                if u == "REFERENCES":
                    j += 1
                    _rdb, rtbl, j = _parse_qualified_name(tokens, j, end)
                    ref_cols: list[str] = []
                    if j < end and _is_punct(tokens[j], "("):
                        ref_cols, j = _key_columns_inside(tokens, j, end)
                    references = {"ref_table": rtbl, "ref_columns": ref_cols}
                    continue
                if u == "FIRST":
                    position = {"first": True}
                    j += 1
                    continue
                if u == "AFTER":
                    j += 1
                    if j < end and _is_ident(tokens[j]):
                        position = {"after": tokens[j].value}
                        j += 1
                    continue
                if u == "CHECK":
                    j += 1
                    if j < end and _is_punct(tokens[j], "("):
                        close = _match_paren(tokens, j, end)
                        j = (close + 1) if close is not None else end
                    continue
                if u == "AS":
                    j += 1
                    if j < end and _is_punct(tokens[j], "("):
                        close = _match_paren(tokens, j, end)
                        j = (close + 1) if close is not None else end
                    continue
                j += 1
                continue
            j += 1
        return {
            "column": {
                "name": name,
                "type": type_str,
                "nullable": nullable,
                "default": default,
                "auto_increment": auto_increment,
            },
            "primary_inline": primary_inline,
            "unique_inline": unique_inline,
            "references": references,
            "position": position,
        }

    def _parse_table_constraint(
        self, tokens: list[Token], pos: int, end: int, text: str
    ) -> dict[str, Any] | None:
        name: str | None = None
        if pos < end and _is_kw(tokens[pos], "CONSTRAINT"):
            pos += 1
            if pos < end and _is_ident(tokens[pos]) and not _is_kw(
                tokens[pos], "PRIMARY", "UNIQUE", "FOREIGN", "CHECK"
            ):
                name = tokens[pos].value
                pos += 1
        if pos >= end:
            return None
        if _is_kw(tokens[pos], "PRIMARY"):
            pos += 1
            if pos < end and _is_kw(tokens[pos], "KEY"):
                pos += 1
            if pos < end and _is_ident(tokens[pos]) and not _is_punct(tokens[pos], "("):
                # optional key name before '('
                if not (pos + 1 < end and _is_punct(tokens[pos + 1], "(")):
                    pos += 1
            if pos < end and _is_punct(tokens[pos], "("):
                cols, _ = _key_columns_inside(tokens, pos, end)
                return {"action": "primary_key", "columns": cols}
            return None
        if _is_kw(tokens[pos], "UNIQUE"):
            pos += 1
            if pos < end and _is_kw(tokens[pos], "KEY", "INDEX"):
                pos += 1
            if name is None and pos < end and _is_ident(tokens[pos]) and not _is_punct(tokens[pos], "("):
                name = tokens[pos].value
                pos += 1
            while pos < end and not _is_punct(tokens[pos], "("):
                pos += 1
            if pos < end and _is_punct(tokens[pos], "("):
                cols, _ = _key_columns_inside(tokens, pos, end)
                return {"action": "unique_key", "name": name, "columns": cols}
            return None
        if _is_kw(tokens[pos], "FOREIGN"):
            pos += 1
            if pos < end and _is_kw(tokens[pos], "KEY"):
                pos += 1
            if name is None and pos < end and _is_ident(tokens[pos]) and not _is_punct(tokens[pos], "("):
                name = tokens[pos].value
                pos += 1
            while pos < end and not _is_punct(tokens[pos], "("):
                pos += 1
            if pos >= end:
                return None
            cols, pos = _key_columns_inside(tokens, pos, end)
            while pos < end and not _is_kw(tokens[pos], "REFERENCES"):
                pos += 1
            ref_table = None
            ref_cols: list[str] = []
            if pos < end and _is_kw(tokens[pos], "REFERENCES"):
                pos += 1
                _db, ref_table, pos = _parse_qualified_name(tokens, pos, end)
                if pos < end and _is_punct(tokens[pos], "("):
                    ref_cols, pos = _key_columns_inside(tokens, pos, end)
            return {
                "action": "foreign_key",
                "name": name,
                "columns": cols,
                "ref_table": ref_table,
                "ref_columns": ref_cols,
            }
        if _is_kw(tokens[pos], "KEY", "INDEX", "FULLTEXT", "SPATIAL"):
            while pos < end and _is_kw(tokens[pos], "FULLTEXT", "SPATIAL", "KEY", "INDEX"):
                pos += 1
            if name is None and pos < end and _is_ident(tokens[pos]) and not _is_punct(tokens[pos], "("):
                name = tokens[pos].value
                pos += 1
            while pos < end and not _is_punct(tokens[pos], "("):
                pos += 1
            if pos < end and _is_punct(tokens[pos], "("):
                cols, _ = _key_columns_inside(tokens, pos, end)
                return {"action": "key", "name": name, "columns": cols}
            return None
        return None

    def _parse_create_table(
        self, tokens: list[Token], pos: int, text: str, *, temporary: bool
    ) -> dict[str, Any]:
        flags: list[str] = []
        diagnostics: list[dict[str, Any]] = []
        if temporary:
            flags.append("temporary")
        if_not_exists = False
        if (
            pos + 2 < len(tokens)
            and _is_kw(tokens[pos], "IF")
            and _is_kw(tokens[pos + 1], "NOT")
            and _is_kw(tokens[pos + 2], "EXISTS")
        ):
            if_not_exists = True
            flags.append("if_not_exists")
            pos += 3
        db, table, pos = _parse_qualified_name(tokens, pos, len(tokens))
        if table is None:
            return _unresolved_result("malformed_create_table", "CREATE TABLE target table is missing")
        columns: list[dict[str, Any]] = []
        primary_key: list[str] = []
        unique_keys: list[dict[str, Any]] = []
        keys: list[dict[str, Any]] = []
        foreign_keys: list[dict[str, Any]] = []
        if pos < len(tokens) and _is_kw(tokens[pos], "LIKE"):
            # CREATE TABLE ... LIKE ... -> no column list available.
            pass
        elif pos < len(tokens) and _is_punct(tokens[pos], "("):
            close = _match_paren(tokens, pos, len(tokens))
            if close is None:
                return _unresolved_result("malformed_create_table", "CREATE TABLE has unbalanced parentheses")
            for s, e in _split_top_level(tokens, pos + 1, close, ","):
                if s >= e:
                    continue
                first = _kw(tokens[s])
                if first in ("CONSTRAINT", "PRIMARY", "UNIQUE", "KEY", "INDEX", "FULLTEXT", "SPATIAL", "FOREIGN"):
                    c = self._parse_table_constraint(tokens, s, e, text)
                    if c is None:
                        continue
                    action = c["action"]
                    if action == "primary_key":
                        primary_key = list(c.get("columns", []))
                    elif action == "unique_key":
                        unique_keys.append({"name": c.get("name"), "columns": list(c.get("columns", []))})
                    elif action == "key":
                        keys.append({"name": c.get("name"), "columns": list(c.get("columns", []))})
                    elif action == "foreign_key":
                        foreign_keys.append(
                            {
                                "name": c.get("name"),
                                "columns": list(c.get("columns", [])),
                                "ref_table": c.get("ref_table"),
                                "ref_columns": list(c.get("ref_columns", [])),
                            }
                        )
                    continue
                if first == "CHECK":
                    continue
                parsed_col = self._parse_column_def(tokens, s, e, text)
                if parsed_col is None:
                    diagnostics.append(
                        {
                            "code": "create_table_column_partial",
                            "severity": "warning",
                            "message": "CREATE TABLE column definition could not be parsed",
                        }
                    )
                    continue
                col = parsed_col["column"]
                columns.append(col)
                if parsed_col["primary_inline"] and col["name"] not in primary_key:
                    primary_key.append(col["name"])
                if parsed_col["unique_inline"]:
                    unique_keys.append({"name": None, "columns": [col["name"]]})
                if parsed_col["references"]:
                    ref = parsed_col["references"]
                    foreign_keys.append(
                        {
                            "name": None,
                            "columns": [col["name"]],
                            "ref_table": ref.get("ref_table"),
                            "ref_columns": list(ref.get("ref_columns", [])),
                        }
                    )
            pos = close + 1
            # Primary key columns are implicitly NOT NULL.
            pk_lower = {c.lower() for c in primary_key}
            for col in columns:
                if col["name"].lower() in pk_lower:
                    col["nullable"] = False
        else:
            # CREATE TABLE ... AS SELECT or malformed without column list.
            pass

        create_table = {
            "columns": columns,
            "primary_key": primary_key,
            "unique_keys": unique_keys,
            "keys": keys,
            "foreign_keys": foreign_keys,
        }
        ddl = {
            "action": "create_table",
            "table": table,
            "temporary": temporary,
            "if_exists": False,
            "if_not_exists": if_not_exists,
            "create_table": create_table,
            "alter_specs": [],
        }
        writes = _Writes()
        writes.add(table, "create", [c["name"] for c in columns])
        status = "partial" if diagnostics else "parsed"
        return _result(
            "create_table",
            table=table,
            database=db,
            writes=writes.to_list(),
            selector={"type": "all_rows", "table": table, "raw": None, "reason": "ddl"},
            flags=flags,
            diagnostics=diagnostics,
            parse_status=status,
            ddl=ddl,
        )

    def _parse_constraint_alter_spec(
        self, tokens: list[Token], s: int, e: int, text: str, raw: str
    ) -> dict[str, Any] | None:
        c = self._parse_table_constraint(tokens, s, e, text)
        if c is None:
            return None
        action = c["action"]
        spec: dict[str, Any]
        if action == "primary_key":
            spec = {"action": "add_primary_key", "columns": list(c.get("columns", [])), "raw": raw}
        elif action == "unique_key":
            spec = {
                "action": "add_unique_key",
                "name": c.get("name"),
                "columns": list(c.get("columns", [])),
                "raw": raw,
            }
        elif action == "key":
            spec = {
                "action": "add_key",
                "name": c.get("name"),
                "columns": list(c.get("columns", [])),
                "raw": raw,
            }
        else:
            spec = {
                "action": "add_foreign_key",
                "name": c.get("name"),
                "columns": list(c.get("columns", [])),
                "ref_table": c.get("ref_table"),
                "ref_columns": list(c.get("ref_columns", [])),
                "raw": raw,
            }
        return spec

    def _parse_alter_spec(self, tokens: list[Token], s: int, e: int, text: str) -> dict[str, Any]:
        raw = _normalize_ws(_raw_slice(text, tokens, s, e))
        first = _kw(tokens[s])
        if first == "ADD":
            p = s + 1
            if p < e and _is_kw(tokens[p], "COLUMN"):
                p += 1
                parsed_col = self._parse_column_def(tokens, p, e, text)
                if parsed_col is not None:
                    spec: dict[str, Any] = {
                        "action": "add_column",
                        "column": parsed_col["column"]["name"],
                        "definition": parsed_col["column"],
                        "raw": raw,
                    }
                    if parsed_col.get("position"):
                        spec["position"] = parsed_col["position"]
                    if parsed_col.get("primary_inline"):
                        spec["primary_key"] = True
                    if parsed_col.get("unique_inline"):
                        spec["unique"] = True
                    if parsed_col.get("references"):
                        spec["foreign_key"] = parsed_col["references"]
                    return spec
            if p < e and _is_kw(
                tokens[p],
                "CONSTRAINT",
                "PRIMARY",
                "UNIQUE",
                "KEY",
                "INDEX",
                "FULLTEXT",
                "SPATIAL",
                "FOREIGN",
            ):
                spec = self._parse_constraint_alter_spec(tokens, p, e, text, raw)
                if spec is not None:
                    return spec
            # ADD coldef without COLUMN keyword.
            parsed_col = self._parse_column_def(tokens, p, e, text)
            if parsed_col is not None:
                spec = {
                    "action": "add_column",
                    "column": parsed_col["column"]["name"],
                    "definition": parsed_col["column"],
                    "raw": raw,
                }
                if parsed_col.get("position"):
                    spec["position"] = parsed_col["position"]
                return spec
            return {"action": "table_option", "raw": raw}
        if first == "DROP":
            p = s + 1
            if p < e and _is_kw(tokens[p], "PRIMARY") and p + 1 < e and _is_kw(tokens[p + 1], "KEY"):
                return {"action": "drop_primary_key", "raw": raw}
            if p < e and _is_kw(tokens[p], "FOREIGN") and p + 1 < e and _is_kw(tokens[p + 1], "KEY"):
                p += 2
                name = tokens[p].value if p < e and _is_ident(tokens[p]) else None
                return {"action": "drop_foreign_key", "name": name, "raw": raw}
            if p < e and _is_kw(tokens[p], "KEY", "INDEX"):
                p += 1
                name = tokens[p].value if p < e and _is_ident(tokens[p]) else None
                return {"action": "drop_key", "name": name, "raw": raw}
            if p < e and _is_kw(tokens[p], "CONSTRAINT"):
                p += 1
                name = tokens[p].value if p < e and _is_ident(tokens[p]) else None
                return {"action": "drop_constraint", "name": name, "raw": raw}
            if p < e and _is_kw(tokens[p], "COLUMN"):
                p += 1
            name = tokens[p].value if p < e and _is_ident(tokens[p]) else None
            if name:
                return {"action": "drop_column", "column": name, "raw": raw}
            return {"action": "table_option", "raw": raw}
        if first == "MODIFY":
            p = s + 1
            if p < e and _is_kw(tokens[p], "COLUMN"):
                p += 1
            parsed_col = self._parse_column_def(tokens, p, e, text)
            if parsed_col is not None:
                spec = {
                    "action": "modify_column",
                    "column": parsed_col["column"]["name"],
                    "definition": parsed_col["column"],
                    "raw": raw,
                }
                if parsed_col.get("position"):
                    spec["position"] = parsed_col["position"]
                return spec
            return {"action": "table_option", "raw": raw}
        if first == "CHANGE":
            p = s + 1
            if p < e and _is_kw(tokens[p], "COLUMN"):
                p += 1
            old_name = tokens[p].value if p < e and _is_ident(tokens[p]) else None
            if old_name:
                p += 1
            parsed_col = self._parse_column_def(tokens, p, e, text)
            if old_name and parsed_col is not None:
                spec = {
                    "action": "change_column",
                    "old_name": old_name,
                    "column": parsed_col["column"]["name"],
                    "definition": parsed_col["column"],
                    "raw": raw,
                }
                if parsed_col.get("position"):
                    spec["position"] = parsed_col["position"]
                return spec
            return {"action": "table_option", "raw": raw}
        if first == "ALTER":
            p = s + 1
            if p < e and _is_kw(tokens[p], "COLUMN"):
                p += 1
            if p >= e or not _is_ident(tokens[p]):
                return {"action": "table_option", "raw": raw}
            column = tokens[p].value
            p += 1
            if p + 1 < e and _is_kw(tokens[p], "SET") and _is_kw(tokens[p + 1], "DEFAULT"):
                val = parse_value_tokens(tokens[p + 2 : e], text)
                return {
                    "action": "alter_column",
                    "column": column,
                    "operation": "set_default",
                    "default": val,
                    "raw": raw,
                }
            if p + 1 < e and _is_kw(tokens[p], "DROP") and _is_kw(tokens[p + 1], "DEFAULT"):
                return {
                    "action": "alter_column",
                    "column": column,
                    "operation": "drop_default",
                    "raw": raw,
                }
            if p + 1 < e and _is_kw(tokens[p], "SET") and _is_kw(tokens[p + 1], "NOT"):
                return {
                    "action": "alter_column",
                    "column": column,
                    "operation": "set_not_null",
                    "raw": raw,
                }
            if p + 1 < e and _is_kw(tokens[p], "DROP") and _is_kw(tokens[p + 1], "NOT"):
                return {
                    "action": "alter_column",
                    "column": column,
                    "operation": "drop_not_null",
                    "raw": raw,
                }
            return {"action": "alter_column", "column": column, "operation": "other", "raw": raw}
        if first == "RENAME":
            p = s + 1
            if p < e and _is_kw(tokens[p], "TO", "AS"):
                p += 1
            db2, new_name, _ = _parse_qualified_name(tokens, p, e)
            return {
                "action": "rename_table",
                "new_name": new_name,
                "new_database": db2,
                "raw": raw,
            }
        return {"action": "table_option", "raw": raw}

    def _parse_alter(self, tokens: list[Token], text: str) -> dict[str, Any]:
        i = 1
        while i < len(tokens) and _is_kw(tokens[i], "ONLINE", "OFFLINE", "IGNORE"):
            i += 1
        if i >= len(tokens) or not _is_kw(tokens[i], "TABLE"):
            return _unresolved_result("malformed_alter", "ALTER statement is not ALTER TABLE")
        i += 1
        if_exists = False
        if i + 1 < len(tokens) and _is_kw(tokens[i], "IF") and _is_kw(tokens[i + 1], "EXISTS"):
            if_exists = True
            i += 2
        db, table, i = _parse_qualified_name(tokens, i, len(tokens))
        if table is None:
            return _unresolved_result("malformed_alter", "ALTER TABLE has no table name")
        flags: list[str] = []
        if if_exists:
            flags.append("if_exists")
        specs: list[dict[str, Any]] = []
        for s, e in _split_top_level(tokens, i, len(tokens), ","):
            if s < e:
                specs.append(self._parse_alter_spec(tokens, s, e, text))
        affected_columns: list[str] = []
        for spec in specs:
            if spec["action"] in ("add_column", "drop_column", "modify_column", "change_column"):
                for key in ("column", "old_name"):
                    val = spec.get(key)
                    if val and val not in affected_columns:
                        affected_columns.append(val)
            if spec.get("columns"):
                for col in spec["columns"]:
                    if col not in affected_columns:
                        affected_columns.append(col)
        ddl = {
            "action": "alter_table",
            "table": table,
            "temporary": False,
            "if_exists": if_exists,
            "if_not_exists": False,
            "create_table": None,
            "alter_specs": specs,
        }
        writes = _Writes()
        writes.add(table, "alter", affected_columns)
        return _result(
            "alter_table",
            table=table,
            database=db,
            writes=writes.to_list(),
            selector={"type": "all_rows", "table": table, "raw": None, "reason": "ddl"},
            flags=flags,
            ddl=ddl,
        )

    def _parse_drop(self, tokens: list[Token], text: str) -> dict[str, Any]:
        i = 1
        temporary = False
        if i < len(tokens) and _is_kw(tokens[i], "TEMPORARY"):
            temporary = True
            i += 1
        if i < len(tokens) and _is_kw(tokens[i], "TABLE"):
            i += 1
            if_exists = False
            if i + 1 < len(tokens) and _is_kw(tokens[i], "IF") and _is_kw(tokens[i + 1], "EXISTS"):
                if_exists = True
                i += 2
            tables = self._parse_table_list(tokens, i, text)
            if not tables:
                return _unresolved_result("malformed_drop_table", "DROP TABLE has no table name")
            primary_db, primary_tbl = tables[0]
            table_names = [tbl for _db, tbl in tables]
            ddl = {
                "action": "drop_table",
                "table": primary_tbl,
                "temporary": temporary,
                "if_exists": if_exists,
                "if_not_exists": False,
                "create_table": None,
                "alter_specs": [],
                "tables": table_names,
            }
            writes = _Writes()
            for _db, tbl in tables:
                writes.add(tbl, "drop", [])
            flags: list[str] = []
            if temporary:
                flags.append("temporary")
            if if_exists:
                flags.append("if_exists")
            return _result(
                "drop_table",
                table=primary_tbl,
                database=primary_db,
                writes=writes.to_list(),
                selector={"type": "all_rows", "table": primary_tbl, "raw": None, "reason": "ddl"},
                flags=flags,
                ddl=ddl,
            )
        if i < len(tokens) and _is_kw(tokens[i], "INDEX"):
            i += 1
            index_name = tokens[i].value if i < len(tokens) and _is_ident(tokens[i]) else None
            if index_name:
                i += 1
            if i < len(tokens) and _is_kw(tokens[i], "ON"):
                i += 1
            db, table, _ = _parse_qualified_name(tokens, i, len(tokens))
            if table is None:
                return _unresolved_result("malformed_drop_index", "DROP INDEX has no target table")
            ddl = {
                "action": "drop_index",
                "table": table,
                "temporary": False,
                "if_exists": False,
                "if_not_exists": False,
                "create_table": None,
                "alter_specs": [],
                "index_name": index_name,
            }
            writes = _Writes()
            writes.add(table, "drop_index", [])
            return _result(
                "drop_index",
                table=table,
                database=db,
                writes=writes.to_list(),
                selector={"type": "all_rows", "table": table, "raw": None, "reason": "ddl"},
                ddl=ddl,
            )
        return _unresolved_result(
            "unsupported_drop",
            "unsupported or malformed DROP statement",
            severity="warning",
        )

    def _parse_table_list(
        self, tokens: list[Token], start: int, text: str
    ) -> list[tuple[str | None, str]]:
        tables: list[tuple[str | None, str]] = []
        i = start
        while i < len(tokens):
            db, tbl, i = _parse_qualified_name(tokens, i, len(tokens))
            if tbl is None:
                break
            tables.append((db, tbl))
            if i < len(tokens) and _is_punct(tokens[i], ","):
                i += 1
                continue
            break
        return tables

    def _parse_truncate(self, tokens: list[Token], text: str) -> dict[str, Any]:
        i = 1
        if i < len(tokens) and _is_kw(tokens[i], "TABLE"):
            i += 1
        db, table, _ = _parse_qualified_name(tokens, i, len(tokens))
        if table is None:
            return _unresolved_result("malformed_truncate", "TRUNCATE has no table name")
        ddl = {
            "action": "truncate",
            "table": table,
            "temporary": False,
            "if_exists": False,
            "if_not_exists": False,
            "create_table": None,
            "alter_specs": [],
        }
        writes = _Writes()
        writes.add(table, "truncate", [])
        return _result(
            "truncate",
            table=table,
            database=db,
            writes=writes.to_list(),
            selector={"type": "all_rows", "table": table, "raw": None, "reason": "ddl"},
            ddl=ddl,
        )

    def _parse_create_index(
        self,
        tokens: list[Token],
        pos: int,
        text: str,
        *,
        unique: bool,
        index_kind: str,
    ) -> dict[str, Any]:
        index_name = tokens[pos].value if pos < len(tokens) and _is_ident(tokens[pos]) else None
        if index_name:
            pos += 1
        # Optional USING BTREE/HASH before ON.
        if pos + 1 < len(tokens) and _is_kw(tokens[pos], "USING"):
            pos += 2
        if pos < len(tokens) and _is_kw(tokens[pos], "ON"):
            pos += 1
        db, table, pos = _parse_qualified_name(tokens, pos, len(tokens))
        if table is None:
            return _unresolved_result("malformed_create_index", "CREATE INDEX has no target table")
        cols: list[str] = []
        if pos < len(tokens) and _is_punct(tokens[pos], "("):
            cols, pos = _key_columns_inside(tokens, pos, len(tokens))
        flags: list[str] = []
        if unique:
            flags.append("unique")
        if index_kind and index_kind not in ("UNIQUE",):
            flags.append(index_kind.lower())
        ddl = {
            "action": "create_index",
            "table": table,
            "temporary": False,
            "if_exists": False,
            "if_not_exists": False,
            "create_table": None,
            "alter_specs": [],
            "index_name": index_name,
            "index_columns": cols,
            "unique": unique,
        }
        writes = _Writes()
        writes.add(table, "create_index", cols)
        return _result(
            "create_index",
            table=table,
            database=db,
            writes=writes.to_list(),
            selector={"type": "all_rows", "table": table, "raw": None, "reason": "ddl"},
            flags=flags,
            ddl=ddl,
        )

    # -- SET / dynamic SQL / transactions / CALL / SELECT -------------------
    def _parse_set(self, tokens: list[Token], text: str) -> dict[str, Any]:
        has_assignment = False
        user_variable = False
        if len(tokens) >= 2 and (
            _is_kw(tokens[1], "NAMES", "CHARSET", "CHARACTER", "TRANSACTION")
            or (
                _is_kw(tokens[1], "SESSION", "GLOBAL", "LOCAL")
                and len(tokens) >= 3
                and _is_kw(tokens[2], "TRANSACTION")
            )
        ):
            return _result(
                "session_setting",
                selector={"type": "unknown", "table": None, "reason": "session_setting"},
                flags=["set_names" if _is_kw(tokens[1], "NAMES", "CHARSET", "CHARACTER") else "set_session"],
            )
        assignments: list[dict[str, Any]] = []
        flags: list[str] = []
        symbolic = False
        diagnostics: list[dict[str, Any]] = []
        ordinal = 1
        for s, e in _split_top_level(tokens, 1, len(tokens), ","):
            if s >= e:
                continue
            depth = 0
            op_idx = None
            for j in range(s, e):
                t = tokens[j]
                if t.kind == "punct":
                    if t.value == "(":
                        depth += 1
                    elif t.value == ")" and depth > 0:
                        depth -= 1
                    elif depth == 0 and t.value in ("=", ":="):
                        op_idx = j
                        break
            if op_idx is None or op_idx == s:
                diagnostics.append(
                    {
                        "code": "malformed_set",
                        "severity": "warning",
                        "message": "SET item has no assignment operator",
                    }
                )
                continue
            lhs_tokens = tokens[s:op_idx]
            lhs_raw = _normalize_ws(_raw_slice(text, tokens, s, op_idx))
            if lhs_tokens and lhs_tokens[0].kind == "variable":
                user_variable = True
            if any(t.kind == "variable" for t in lhs_tokens):
                user_variable = True
            val = parse_value_tokens(tokens[op_idx + 1 : e], text)
            if val["kind"] in ("variable", "expression", "unknown"):
                symbolic = True
            assignments.append(
                {
                    "column": lhs_raw,
                    "value": val,
                    "target_table": None,
                    "ordinal": ordinal,
                }
            )
            ordinal += 1
            has_assignment = True
        if not has_assignment:
            return _unresolved_result("malformed_set", "SET statement has no valid assignment")
        kind = "set_variable" if user_variable else "session_setting"
        status = "partial" if diagnostics else "parsed"
        return _result(
            kind,
            assignments=assignments,
            selector={"type": "unknown", "table": None, "reason": "session_setting"},
            symbolic=symbolic,
            flags=flags,
            diagnostics=diagnostics,
            parse_status=status,
        )

    def _parse_prepare(self, tokens: list[Token], text: str) -> dict[str, Any]:
        flags = ["dynamic_sql"]
        if len(tokens) < 2 or not _is_ident(tokens[1]):
            return _unresolved_result("malformed_prepare", "PREPARE has no statement name", flags=flags)
        if len(tokens) >= 3 and _is_kw(tokens[2], "FROM"):
            if len(tokens) > 3:
                src = parse_value_tokens(tokens[3:], text)
                if src.get("kind") == "literal":
                    flags.append("dynamic_sql_literal")
                return _result(
                    "prepare",
                    selector={"type": "unknown", "table": None, "reason": "dynamic_sql"},
                    symbolic=True,
                    flags=flags,
                )
        return _result(
            "prepare",
            selector={"type": "unknown", "table": None, "reason": "dynamic_sql"},
            symbolic=True,
            flags=flags,
            parse_status="partial",
            diagnostics=[
                {
                    "code": "malformed_prepare",
                    "severity": "warning",
                    "message": "PREPARE source expression is missing",
                }
            ],
        )

    def _parse_execute(self, tokens: list[Token], text: str) -> dict[str, Any]:
        flags = ["dynamic_sql"]
        if len(tokens) < 2 or not _is_ident(tokens[1]):
            return _unresolved_result("malformed_execute", "EXECUTE has no statement name", flags=flags)
        return _result(
            "execute",
            selector={"type": "unknown", "table": None, "reason": "dynamic_sql"},
            symbolic=True,
            flags=flags,
        )

    def _parse_deallocate(self, tokens: list[Token], text: str) -> dict[str, Any]:
        flags = ["dynamic_sql"]
        if len(tokens) < 2 or not _is_ident(tokens[1]):
            return _unresolved_result("malformed_deallocate", "DEALLOCATE has no statement name", flags=flags)
        return _result(
            "deallocate",
            selector={"type": "unknown", "table": None, "reason": "dynamic_sql"},
            symbolic=True,
            flags=flags,
        )

    def _parse_transaction(self, tokens: list[Token], text: str) -> dict[str, Any]:
        first = _kw(tokens[0])
        if first == "START" and not (len(tokens) >= 2 and _is_kw(tokens[1], "TRANSACTION")):
            return _unresolved_result("malformed_transaction", "START is not START TRANSACTION")
        if first == "RELEASE" and not (len(tokens) >= 2 and _is_kw(tokens[1], "SAVEPOINT")):
            return _unresolved_result("malformed_transaction", "RELEASE is not RELEASE SAVEPOINT")
        return _result(
            "transaction",
            selector={"type": "unknown", "table": None, "reason": "transaction"},
            flags=["transaction"],
        )

    def _parse_call(self, tokens: list[Token], text: str) -> dict[str, Any]:
        if len(tokens) < 2 or not _is_ident(tokens[1]):
            return _unresolved_result("malformed_call", "CALL has no procedure name")
        return _result(
            "call",
            selector={"type": "unknown", "table": None, "reason": "call"},
            flags=["opaque_call"],
            symbolic=True,
        )

    def _parse_select_other(self, tokens: list[Token], text: str) -> dict[str, Any]:
        reads = _Reads()
        tables: list[tuple[str | None, str]] = []
        i = 1
        while i < len(tokens):
            tok = tokens[i]
            if _is_kw(tok, "FROM"):
                p = i + 1
                while p < len(tokens):
                    if _is_punct(tokens[p], "("):
                        break
                    db, tbl, p2 = _parse_qualified_name(tokens, p, len(tokens))
                    if tbl is None:
                        break
                    tables.append((db, tbl))
                    reads.add(tbl, "from", [])
                    p = p2
                    if p < len(tokens) and _is_punct(tokens[p], ","):
                        p += 1
                        continue
                    break
            i += 1
        clauses = _clause_positions(tokens, 1, len(tokens))
        primary_table = tables[0][1] if tables else None
        primary_db = tables[0][0] if tables else None
        selector: dict[str, Any]
        if primary_table and "where" in clauses:
            w_start = clauses["where"] + 1
            later = [p for p in clauses.values() if p > clauses["where"]]
            w_end = min(later) if later else len(tokens)
            wp = _WhereParser(tokens, text, w_start, w_end, self.cfg)
            ast, _failed, sub_ranges = wp.parse()
            cols, eq, in_vals, _has_sub = _collect_where_shape(ast)
            for s, e in sub_ranges:
                for tbl in _extract_select_tables(tokens, s, e, text):
                    reads.add(tbl, "subquery", [])
            selector = {
                "type": "predicate",
                "table": primary_table,
                "where": ast,
                "columns": cols,
                "raw": _raw_slice(text, tokens, w_start, w_end).strip(),
                "equality_columns": eq,
                "in_values": in_vals,
                "evidence": "where",
            }
        elif primary_table:
            selector = {
                "type": "all_rows",
                "table": primary_table,
                "raw": None,
                "where": None,
                "columns": [],
                "equality_columns": [],
                "in_values": {},
                "evidence": "where",
            }
        else:
            selector = {"type": "unknown", "table": None, "reason": "select_without_table"}
        return _result(
            "other",
            table=primary_table,
            database=primary_db,
            reads=reads.to_list(),
            selector=selector,
            flags=["select_statement"],
        )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def _extract_markers(text: str) -> list[str]:
    markers: list[str] = []
    for match in _MARKER_RE.finditer(text):
        value = _normalize_ws(match.group(1))
        if value and value not in markers:
            markers.append(value)
    return markers


def _line_ending(data: bytes) -> str:
    crlf = data.count(b"\r\n")
    lf = data.count(b"\n") - crlf
    cr = data.count(b"\r") - crlf
    if crlf == 0 and lf == 0 and cr == 0:
        return "none"
    if crlf and not lf and not cr:
        return "crlf"
    if lf and not crlf and not cr:
        return "lf"
    if cr and not crlf and not lf:
        return "other"
    return "mixed"


def _decode_file(data: bytes) -> tuple[str, str, bool, list[dict[str, Any]]]:
    has_bom = data.startswith(b"\xef\xbb\xbf")
    diagnostics: list[dict[str, Any]] = []
    try:
        if has_bom:
            text = "\ufeff" + data[3:].decode("utf-8")
        else:
            text = data.decode("utf-8")
        return text, "utf-8", has_bom, diagnostics
    except UnicodeDecodeError as exc:
        diagnostics.append(
            {
                "code": "non_utf8_encoding",
                "severity": "warning",
                "message": f"file is not valid UTF-8 ({exc}); decoded as latin-1",
            }
        )
        if has_bom:
            text = "\ufeff" + data[3:].decode("latin-1")
        else:
            text = data.decode("latin-1")
        return text, "latin-1", has_bom, diagnostics


def _empty_migration_record(diagnostics: list[dict[str, Any]], *, line_ending: str = "none") -> dict[str, Any]:
    return {
        "migration": {
            "guard_form": "none",
            "ledger_ids": [],
            "markers": [],
            "encoding": "unknown",
            "has_bom": False,
            "line_ending": line_ending,
            "statement_count": 0,
            "inner_statement_count": 0,
            "operation_count": 0,
            "effective_operation_count": 0,
            "unresolved_count": 0,
            "parse_status": "unresolved",
            "diagnostics": diagnostics,
        },
        "operations": [],
        "diagnostics": diagnostics,
    }


def parse_migration(
    migration: DiscoveredMigration,
    cfg: Config,
    schema: Any = None,
) -> dict[str, Any]:
    """Parse one active migration file into index operations and metadata.

    ``schema`` is accepted for the frozen interface signature; raw selectors
    are later refined by ``schema.py``.
    """
    # Scope validation: only a direct child of the active migrations root may
    # be opened, and symlink components are rejected.
    rel = validate_active_relpath(migration.relpath, cfg.migrations_rel)
    path = Path(migration.path)
    if not path.is_absolute():
        path = cfg.repo_root / path
    active_root = Path(cfg.migrations_dir).resolve()
    try:
        resolved_parent = path.resolve(strict=False).parent
    except OSError as exc:
        raise ScopeError(f"cannot resolve migration path: {exc}") from exc
    if path.name != Path(rel).name or resolved_parent != active_root:
        raise ScopeError(
            f"migration path is not the active file {rel!r}: {migration.path!r}"
        )
    assert_no_symlink_components(path, cfg.repo_root)

    try:
        data = path.read_bytes()
    except OSError as exc:
        diag = [
            {
                "code": "unreadable_migration",
                "severity": "error",
                "message": f"cannot read {migration.relpath}: {exc}",
            }
        ]
        return _empty_migration_record(diag)

    text, encoding, has_bom, decode_diags = _decode_file(data)
    line_ending = _line_ending(data)
    parser = _MigrationParser(migration, cfg)
    parser.encoding = encoding
    parser.has_bom = has_bom
    parser.line_ending = line_ending
    parser.markers = _extract_markers(text)
    parser.file_diagnostics.extend(decode_diags)
    result = parser.parse_loaded(text)
    return result
