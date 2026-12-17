#!/usr/bin/env python3
"""Fast compatibility checks for changed C++ and SQL migrations in core.

Scans staged/unstaged changes and untracked files (against origin/main when
that ref exists, otherwise HEAD; or an explicit --base REF), or --files:
  * C++14 rules for src/ (hard fail on std::clamp / std::optional; warnings
    for ambiguous C++17 patterns such as std::string_view and structured
    bindings).
  * sql/migrations/*.sql linting: spell_affect prohibition, forbidden
    progressive columns, balanced quotes, add_migration wrapper and
    idempotency guard, plus an in-memory SQLite syntax/registration sanity
    check on SQLite-compatible pure DDL/DML (MySQL-only wrappers are skipped).
"""

import argparse
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]
MANIFEST_PATH = Path(__file__).resolve().parent / "compatibility.json"
MIGRATION_FILE = re.compile(r"^([0-9]{14})_(world|characters|logon|logs)\.sql$")
CPP_EXTENSIONS = {
    ".h", ".hpp", ".hh", ".hxx", ".c", ".cc", ".cpp", ".cxx", ".inl",
}

DEFAULT_MANIFEST = {
    "cpp_standard": "C++14",
    "hard_fail_cpp17_tokens": ["std::clamp", "std::optional"],
    "warn_cpp17_tokens": [
        "std::string_view", "std::variant", "std::filesystem", "std::any",
    ],
    "spell_affect_prohibited": True,
    "forbidden_progressive_columns": ["patch_min", "patch_max"],
}


def load_manifest(path=None):
    path = Path(path) if path is not None else MANIFEST_PATH
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict):
            merged = dict(DEFAULT_MANIFEST)
            merged.update(data)
            return merged
    except (OSError, ValueError):
        pass
    return dict(DEFAULT_MANIFEST)


def normalize_path(value):
    return str(value).replace("\\", "/").lstrip("./")


def is_src_cpp_path(rel_path):
    path = normalize_path(rel_path)
    parts = [part for part in path.split("/") if part]
    return bool(parts) and parts[0] == "src" and Path(path).suffix.lower() in CPP_EXTENSIONS


def is_migration_path(rel_path):
    path = normalize_path(rel_path)
    parts = [part for part in path.split("/") if part]
    if not path.lower().endswith(".sql"):
        return False
    if len(parts) >= 2 and parts[-2] == "migrations" and "sql" in parts:
        return True
    return bool(MIGRATION_FILE.match(parts[-1])) and "sql" in parts


def strip_cpp_code(text):
    """Blank comments and string/char literals while preserving line numbers."""
    out = []
    i = 0
    n = len(text)
    state = "code"
    quote = ""
    raw_end = None

    def blank(ch):
        return "\n" if ch == "\n" else " "

    while i < n:
        ch = text[i]
        if state == "code":
            if ch == "/" and i + 1 < n and text[i + 1] == "/":
                out.append("  ")
                i += 2
                state = "line_comment"
                continue
            if ch == "/" and i + 1 < n and text[i + 1] == "*":
                out.append("  ")
                i += 2
                state = "block_comment"
                continue
            if ch == '"' and i > 0 and text[i - 1] in "Rr":
                # Raw string literal: R"delim(...)delim"
                j = i + 1
                delim_chars = []
                while j < n and text[j] != "(" and len(delim_chars) <= 16:
                    if text[j] in "\r\n":
                        break
                    delim_chars.append(text[j])
                    j += 1
                if j < n and text[j] == "(":
                    delim = "".join(delim_chars)
                    raw_end = ")" + delim + '"'
                    out.append(" ")
                    i = j + 1
                    state = "raw_string"
                    continue
            if ch in ('"', "'"):
                quote = ch
                out.append(" ")
                i += 1
                state = "string"
                continue
            out.append(ch)
            i += 1
            continue
        if state == "line_comment":
            out.append(blank(ch))
            i += 1
            if ch == "\n":
                state = "code"
            continue
        if state == "block_comment":
            if ch == "*" and i + 1 < n and text[i + 1] == "/":
                out.append("  ")
                i += 2
                state = "code"
                continue
            out.append(blank(ch))
            i += 1
            continue
        if state == "raw_string":
            if raw_end and text.startswith(raw_end, i):
                out.append(" " * len(raw_end))
                i += len(raw_end)
                state = "code"
                raw_end = None
                continue
            out.append(blank(ch))
            i += 1
            continue
        if state == "string":
            if ch == "\\" and i + 1 < n:
                out.append(blank(ch))
                out.append(blank(text[i + 1]))
                i += 2
                continue
            if ch == quote:
                out.append(" ")
                i += 1
                state = "code"
                continue
            out.append(blank(ch))
            i += 1
            continue
    return "".join(out)


def _cpp_patterns(manifest):
    hard = []
    for token in manifest.get("hard_fail_cpp17_tokens", []):
        hard.append((token, re.compile(r"\b" + re.escape(token) + r"\b")))
    warnings = []
    for token in manifest.get("warn_cpp17_tokens", []):
        warnings.append((token, re.compile(r"\b" + re.escape(token) + r"\b")))
    warnings.extend(
        [
            (
                "structured binding",
                re.compile(r"\bauto\s*(?:const\s+)?&{0,2}\s*\[[^\]]+\]\s*="),
            ),
            (
                "if with initializer",
                re.compile(r"\bif\s*\([^;()]*(?:\([^()]*\)[^;()]*)*;"),
            ),
            ("if constexpr", re.compile(r"\bif\s+constexpr\b")),
        ]
    )
    return hard, warnings


def lint_cpp_text(rel_path, text, added_lines=None, manifest=None):
    """Return (errors, warnings) for one C++ source text."""
    if not is_src_cpp_path(rel_path):
        return [], []
    manifest = manifest or load_manifest()
    hard, warnings = _cpp_patterns(manifest)
    stripped_lines = strip_cpp_code(text).splitlines()
    if added_lines is None:
        indices = range(1, len(stripped_lines) + 1)
    else:
        indices = sorted(n for n in added_lines if 1 <= n <= len(stripped_lines))
    errors = []
    warn_list = []
    for line_no in indices:
        line = stripped_lines[line_no - 1]
        for token, pattern in hard:
            if pattern.search(line):
                errors.append(
                    "%s:%d: forbidden C++17 token %s in C++14 core"
                    % (rel_path, line_no, token)
                )
        for name, pattern in warnings:
            if pattern.search(line):
                warn_list.append(
                    "%s:%d: possible C++17 pattern (%s); verify C++14 compatibility"
                    % (rel_path, line_no, name)
                )
    return errors, warn_list


def check_sql_quotes(text):
    """Return [(line, message)] for unbalanced SQL quotes/block comments."""
    errors = []
    i = 0
    n = len(text)
    line = 1
    while i < n:
        ch = text[i]
        if ch == "\n":
            line += 1
            i += 1
            continue
        if (ch == "-" and i + 1 < n and text[i + 1] == "-") or ch == "#":
            j = text.find("\n", i)
            if j == -1:
                break
            i = j
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            j = text.find("*/", i + 2)
            if j == -1:
                errors.append((line, "unterminated block comment"))
                break
            line += text.count("\n", i, j + 2)
            i = j + 2
            continue
        if ch in ("'", '"', "`"):
            quote = ch
            start_line = line
            i += 1
            closed = False
            while i < n:
                c = text[i]
                if c == "\n":
                    line += 1
                    i += 1
                    continue
                if c == "\\" and quote != "`" and i + 1 < n:
                    if text[i + 1] == "\n":
                        line += 1
                    i += 2
                    continue
                if c == quote:
                    if i + 1 < n and text[i + 1] == quote:
                        i += 2
                        continue
                    i += 1
                    closed = True
                    break
                i += 1
            if not closed:
                label = {"'": "single", '"': "double", "`": "backtick"}[quote]
                errors.append((start_line, "unbalanced %s quote" % label))
                break
            continue
        i += 1
    return errors


def strip_sql_comments_and_strings(sql, keep_backticks=True):
    """Blank SQL comments and string literals, preserving line numbers."""
    out = []
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch == "\n":
            out.append(ch)
            i += 1
            continue
        if (ch == "-" and i + 1 < n and sql[i + 1] == "-") or ch == "#":
            while i < n and sql[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if ch == "/" and i + 1 < n and sql[i + 1] == "*":
            out.append("  ")
            i += 2
            while i < n:
                if sql[i] == "\n":
                    out.append("\n")
                    i += 1
                elif sql[i] == "*" and i + 1 < n and sql[i + 1] == "/":
                    out.append("  ")
                    i += 2
                    break
                else:
                    out.append(" ")
                    i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            out.append(" ")
            i += 1
            while i < n:
                c = sql[i]
                if c == "\n":
                    out.append("\n")
                    i += 1
                    continue
                if c == "\\" and i + 1 < n:
                    out.append(" ")
                    out.append("\n" if sql[i + 1] == "\n" else " ")
                    i += 2
                    continue
                if c == quote:
                    if i + 1 < n and sql[i + 1] == quote:
                        out.append("  ")
                        i += 2
                        continue
                    out.append(" ")
                    i += 1
                    break
                out.append(" ")
                i += 1
            continue
        if ch == "`":
            if keep_backticks:
                out.append(ch)
                i += 1
                while i < n:
                    c = sql[i]
                    out.append(c)
                    if c == "\n":
                        i += 1
                        continue
                    if c == "`":
                        i += 1
                        break
                    i += 1
            else:
                out.append(" ")
                i += 1
                while i < n:
                    c = sql[i]
                    out.append("\n" if c == "\n" else " ")
                    i += 1
                    if c == "`":
                        break
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def extract_migration_body_lines(text):
    """Return [(line_no, line)] between the guard IF and END IF, or None."""
    lines = text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if re.match(r"^\s*IF\b.*\bTHEN\s*$", line, re.IGNORECASE):
            start = index + 1
            break
    if start is None:
        return None
    end = None
    for index in range(start, len(lines)):
        if re.match(r"^\s*END\s+IF\s*;?\s*$", lines[index], re.IGNORECASE):
            end = index
            break
    if end is None:
        for index in range(start, len(lines)):
            if re.match(r"^\s*END\s*(?:\?\?|;)?\s*$", lines[index], re.IGNORECASE):
                end = index
                break
    if end is None:
        return None
    return [(index + 1, lines[index]) for index in range(start, end)]


def split_sql_statements(numbered_lines):
    """Split body lines into [(start_line, statement)] outside quotes/comments."""
    if not numbered_lines:
        return []
    body = "\n".join(line for _, line in numbered_lines)
    first_line = numbered_lines[0][0]
    statements = []
    buf = []
    stmt_line = None
    line = first_line
    i = 0
    n = len(body)
    while i < n:
        ch = body[i]
        if ch == "\n":
            line += 1
            buf.append(ch)
            i += 1
            continue
        if (ch == "-" and i + 1 < n and body[i + 1] == "-") or ch == "#":
            j = body.find("\n", i)
            if j == -1:
                break
            i = j
            continue
        if ch == "/" and i + 1 < n and body[i + 1] == "*":
            j = body.find("*/", i + 2)
            if j == -1:
                break
            line += body.count("\n", i, j + 2)
            i = j + 2
            continue
        if ch in ("'", '"', "`"):
            if stmt_line is None and not ch.isspace():
                stmt_line = line
            quote = ch
            buf.append(ch)
            i += 1
            while i < n:
                c = body[i]
                if c == "\n":
                    line += 1
                    buf.append(c)
                    i += 1
                    continue
                if c == "\\" and quote != "`" and i + 1 < n:
                    buf.append(c)
                    buf.append(body[i + 1])
                    if body[i + 1] == "\n":
                        line += 1
                    i += 2
                    continue
                buf.append(c)
                i += 1
                if c == quote:
                    if i < n and body[i] == quote:
                        buf.append(body[i])
                        i += 1
                        continue
                    break
            continue
        if ch == ";":
            statement = "".join(buf).strip()
            if statement:
                statements.append((stmt_line if stmt_line is not None else line, statement))
            buf = []
            stmt_line = None
            i += 1
            continue
        if not ch.isspace() and stmt_line is None:
            stmt_line = line
        buf.append(ch)
        i += 1
    statement = "".join(buf).strip()
    if statement:
        statements.append((stmt_line if stmt_line is not None else line, statement))
    return statements


MYSQL_ONLY_PATTERNS = (
    (r"\bDELIMITER\b", "DELIMITER directive"),
    (r"\bCREATE\s+(?:DEFINER\s*=.*?\s+)?PROCEDURE\b", "CREATE PROCEDURE"),
    (r"\bDROP\s+PROCEDURE\b", "DROP PROCEDURE"),
    (r"\bCALL\b", "CALL"),
    (r"\bDECLARE\b", "DECLARE"),
    (r"^\s*SET\b", "SET statement"),
    (r"\bPREPARE\b", "PREPARE"),
    (r"\bEXECUTE\b", "EXECUTE"),
    (r"\bDEALLOCATE\b", "DEALLOCATE"),
    (r"\bSTART\s+TRANSACTION\b", "START TRANSACTION"),
    (r"\bLOCK\s+TABLES\b", "LOCK TABLES"),
    (r"\bUNLOCK\s+TABLES\b", "UNLOCK TABLES"),
    (r"\bINSERT\s+IGNORE\b", "INSERT IGNORE"),
    (r"\bINSERT\s+INTO\b.*\bSET\b", "INSERT SET"),
    (r"\bON\s+DUPLICATE\s+KEY\b", "ON DUPLICATE KEY"),
    (r"\bON\s+UPDATE\b", "ON UPDATE clause"),
    (r"\bLOW_PRIORITY\b", "LOW_PRIORITY"),
    (r"\bHIGH_PRIORITY\b", "HIGH_PRIORITY"),
    (r"\bDELAYED\b", "DELAYED"),
    (r"\bALTER\s+TABLE\b.*\b(?:MODIFY|CHANGE)\b", "ALTER TABLE MODIFY/CHANGE"),
    (r"\bALTER\s+TABLE\b.*\bAFTER\b", "ALTER TABLE AFTER"),
    (r"\bALTER\s+TABLE\b.*\bFIRST\b", "ALTER TABLE FIRST"),
    (r"\bALTER\s+TABLE\b.*\bDROP\s+PRIMARY\s+KEY\b", "ALTER TABLE DROP PRIMARY KEY"),
    (r"\bALTER\s+TABLE\b.*\bADD\s+(?:PRIMARY\s+KEY|UNIQUE|KEY|INDEX|CONSTRAINT|FOREIGN\s+KEY)\b", "ALTER TABLE ADD KEY/CONSTRAINT"),
    (r"\bCREATE\s+TABLE\b.*\bENGINE\s*=", "CREATE TABLE ENGINE="),
    (r"\bCREATE\s+TABLE\b.*\bLIKE\b", "CREATE TABLE LIKE"),
    (r"\bCREATE\s+TABLE\b.*,\s*(?:UNIQUE\s+|FULLTEXT\s+|SPATIAL\s+)?(?:KEY|INDEX)\b", "CREATE TABLE index KEY/INDEX"),
    (r"\bDROP\s+INDEX\b.*\bON\b", "DROP INDEX ON"),
    (r"\bDROP\s+TABLE\b.*,", "DROP TABLE multiple"),
    (r"\bAUTO_INCREMENT\b", "AUTO_INCREMENT"),
    (r"\bZEROFILL\b", "ZEROFILL"),
    (r"\bUNSIGNED\b", "UNSIGNED"),
    (r"\bCHARACTER\s+SET\b", "CHARACTER SET"),
    (r"\bCHARSET\b", "CHARSET"),
    (r"\bCOLLATE\b", "COLLATE"),
    (r"\bROW_FORMAT\b", "ROW_FORMAT"),
    (r"\bCOMMENT\b", "COMMENT clause"),
    (r"\bUSING\s+(?:BTREE|HASH)\b", "USING BTREE/HASH"),
    (r"\bUPDATE\b.*\bJOIN\b", "UPDATE JOIN"),
    (r"\bUPDATE\b.*\bLIMIT\b", "UPDATE LIMIT"),
    (r"\bDELETE\b.*\bJOIN\b", "DELETE JOIN"),
    (r"\bDELETE\b.*\bUSING\b", "DELETE USING"),
    (r"\bDELETE\b.*\bLIMIT\b", "DELETE LIMIT"),
    (r"\bFOR\s+UPDATE\b", "FOR UPDATE"),
    (r"\bLOCK\s+IN\s+SHARE\s+MODE\b", "LOCK IN SHARE MODE"),
    (r"\bIF\s*\(", "MySQL IF()"),
    (r"\bCONCAT\s*\(", "MySQL CONCAT()"),
    (r"\bNOW\s*\(", "MySQL NOW()"),
    (r"\bCURDATE\b", "MySQL CURDATE()"),
    (r"\bCURTIME\b", "MySQL CURTIME()"),
    (r"\bRAND\s*\(", "MySQL RAND()"),
    (r"\bDATE_ADD\b", "MySQL DATE_ADD"),
    (r"\bDATE_SUB\b", "MySQL DATE_SUB"),
    (r"\bDATE_FORMAT\b", "MySQL DATE_FORMAT"),
    (r"\bSTR_TO_DATE\b", "MySQL STR_TO_DATE"),
    (r"\bUNIX_TIMESTAMP\b", "MySQL UNIX_TIMESTAMP"),
    (r"\bFROM_UNIXTIME\b", "MySQL FROM_UNIXTIME"),
    (r"\bGROUP_CONCAT\b", "MySQL GROUP_CONCAT"),
    (r"\bSUBSTRING_INDEX\b", "MySQL SUBSTRING_INDEX"),
    (r"\bFIND_IN_SET\b", "MySQL FIND_IN_SET"),
    (r"\b(?:LPAD|RPAD)\b", "MySQL LPAD/RPAD"),
    (r"\b(?:MD5|SHA1|UUID)\b", "MySQL hash/uuid function"),
    (r"\bCONVERT\s*\(", "MySQL CONVERT()"),
    (r"\bLOAD_FILE\b", "MySQL LOAD_FILE()"),
    (r"\bINTO\s+(?:OUTFILE|DUMPFILE)\b", "MySQL INTO OUTFILE"),
    (r"\bREGEXP\b", "MySQL REGEXP"),
    (r"\bRLIKE\b", "MySQL RLIKE"),
    (r"\bBINARY\b", "MySQL BINARY operator"),
    (r"\bXOR\b", "MySQL XOR"),
    (r"<=>", "MySQL NULL-safe equality"),
    (r"@@", "MySQL system variable"),
    (r"\bDIV\b", "MySQL DIV"),
    (r"\bMOD\s*\(", "MySQL MOD()"),
    (r"(?:^|\s)@[A-Za-z_]", "MySQL user variable"),
    (r"\bTRUNCATE\s+TABLE\b", "TRUNCATE TABLE"),
    (r"\bRENAME\s+TABLE\b", "RENAME TABLE"),
    (r"\bCREATE\s+OR\s+REPLACE\b", "CREATE OR REPLACE"),
)


def is_mysql_only_statement(statement):
    masked = strip_sql_comments_and_strings(statement)
    collapsed = re.sub(r"\s+", " ", masked).strip().upper()
    for pattern, reason in MYSQL_ONLY_PATTERNS:
        if re.search(pattern, collapsed):
            return True, reason
    return False, ""


def _dummy_table_name(name):
    return '"' + name.replace('"', '""') + '"'


def mysql_to_sqlite_statement(statement):
    """Translate MySQL string escapes and boolean && for SQLite parsing.

    This is only for the syntax sanity check; it does not change semantics
    beyond keeping MySQL-quoted strings balanced for SQLite.
    """
    out = []
    i = 0
    n = len(statement)
    while i < n:
        ch = statement[i]
        if ch in ("'", '"'):
            quote = ch
            out.append(ch)
            i += 1
            while i < n:
                c = statement[i]
                if c == "\\" and i + 1 < n:
                    nxt = statement[i + 1]
                    if nxt == quote:
                        out.append(quote * 2)
                    elif nxt == "\\":
                        out.append("\\")
                    elif nxt == "n":
                        out.append("\n")
                    elif nxt == "r":
                        out.append("\r")
                    elif nxt == "t":
                        out.append("\t")
                    else:
                        out.append(nxt)
                    i += 2
                    continue
                if c == quote:
                    if i + 1 < n and statement[i + 1] == quote:
                        out.append(quote * 2)
                        i += 2
                        continue
                    out.append(c)
                    i += 1
                    break
                out.append(c)
                i += 1
            continue
        if ch == "`":
            out.append(ch)
            i += 1
            while i < n:
                c = statement[i]
                out.append(c)
                i += 1
                if c == "`":
                    if i < n and statement[i] == "`":
                        out.append("`")
                        i += 1
                        continue
                    break
            continue
        if ch == "&" and i + 1 < n and statement[i + 1] == "&":
            out.append(" AND ")
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def sqlite_sanity_check(text, migration_id=None):
    """Run a lightweight SQLite syntax/registration check on migration body."""
    errors = []
    body = extract_migration_body_lines(text)
    if body is None:
        return errors
    statements = split_sql_statements(body)
    if not statements:
        return errors
    conn = sqlite3.connect(":memory:")
    dummy_tables = set()
    try:
        conn.execute("CREATE TABLE migrations (id TEXT PRIMARY KEY)")

        def create_dummy(name):
            if name.lower() == "migrations":
                return False
            if name in dummy_tables:
                return False
            conn.execute(
                "CREATE TABLE IF NOT EXISTS %s (\"__dummy\" NUMERIC)"
                % _dummy_table_name(name)
            )
            dummy_tables.add(name)
            return True

        table_refs = set()
        create_tables = set()
        for _, statement in statements:
            masked = strip_sql_comments_and_strings(statement)
            for match in re.finditer(
                r"\b(?:FROM|JOIN|UPDATE|INTO|TABLE)\s+"
                r"(?:IF\s+(?:NOT\s+)?EXISTS\s+)?[`\"]?([A-Za-z_]\w*)[`\"]?",
                masked,
                re.IGNORECASE,
            ):
                name = match.group(1)
                if name.lower() not in {
                    "migrations", "select", "where", "set", "values", "exists",
                }:
                    table_refs.add(name)
            if re.match(r"^\s*CREATE\s+TABLE\b", masked, re.IGNORECASE):
                match = re.match(
                    r"^\s*CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?"
                    r"[`\"]?([A-Za-z_]\w*)",
                    masked,
                    re.IGNORECASE,
                )
                if match and not is_mysql_only_statement(statement)[0]:
                    create_tables.add(match.group(1))
        for name in sorted(table_refs - create_tables):
            create_dummy(name)

        for line, statement in statements:
            mysql_only, _ = is_mysql_only_statement(statement)
            if mysql_only:
                continue
            masked = strip_sql_comments_and_strings(statement)
            alter = re.match(
                r"^\s*ALTER\s+TABLE\s+[`\"]?([A-Za-z_]\w*)",
                masked,
                re.IGNORECASE,
            )
            if alter and alter.group(1).lower() != "migrations":
                exists = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                    (alter.group(1),),
                ).fetchone()
                if not exists:
                    create_dummy(alter.group(1))

            attempts = 0
            sqlite_statement = mysql_to_sqlite_statement(statement)
            while attempts < 64:
                attempts += 1
                try:
                    conn.execute(sqlite_statement)
                    break
                except sqlite3.Error as exc:
                    message = str(exc)
                    match = re.search(r"no such table: (\S+)", message)
                    if match:
                        name = match.group(1).strip('"')
                        if name.lower() == "migrations" or not create_dummy(name):
                            break
                        continue
                    match = re.search(r"no such column: (\S+)", message)
                    if match:
                        column = match.group(1).strip('"')
                        added = False
                        for table in list(dummy_tables):
                            columns = {
                                row[1].lower()
                                for row in conn.execute(
                                    "PRAGMA table_info(%s)" % _dummy_table_name(table)
                                )
                            }
                            if column.lower() not in columns:
                                conn.execute(
                                    "ALTER TABLE %s ADD COLUMN %s NUMERIC"
                                    % (
                                        _dummy_table_name(table),
                                        _dummy_table_name(column),
                                    )
                                )
                                added = True
                        if added:
                            continue
                        break
                    match = re.search(
                        r"table (\S+) has no column named (\S+)", message
                    )
                    if match:
                        table = match.group(1).strip('"')
                        column = match.group(2).strip('"')
                        if table in dummy_tables:
                            columns = {
                                row[1].lower()
                                for row in conn.execute(
                                    "PRAGMA table_info(%s)" % _dummy_table_name(table)
                                )
                            }
                            if column.lower() not in columns:
                                conn.execute(
                                    "ALTER TABLE %s ADD COLUMN %s NUMERIC"
                                    % (
                                        _dummy_table_name(table),
                                        _dummy_table_name(column),
                                    )
                                )
                            continue
                        break
                    if "no such function:" in message:
                        break
                    if (
                        "already exists" in message
                        or "duplicate column name" in message
                        or "cannot add a column" in message
                        or "has no column named" in message
                    ):
                        break
                    if (
                        "syntax error" in message
                        or "incomplete input" in message
                        or "unrecognized token" in message
                        or "constraint failed" in message
                    ):
                        errors.append(
                            (line, "SQLite sanity check: %s" % message)
                        )
                        break
                    # Other SQLite errors are schema/MySQL-semantic dependent;
                    # skip that statement without a false positive.
                    break

        if migration_id and not errors:
            has_insert = any(
                re.search(
                    r"\bINSERT\b.*\bINTO\b\s*`?migrations`?",
                    strip_sql_comments_and_strings(statement),
                    re.IGNORECASE | re.DOTALL,
                )
                for _, statement in statements
            )
            if has_insert:
                row = conn.execute(
                    "SELECT 1 FROM migrations WHERE id = ?", (migration_id,)
                ).fetchone()
                if not row:
                    errors.append(
                        (
                            body[0][0],
                            "SQLite sanity check: migration id %r was not "
                            "registered by the body" % migration_id,
                        )
                    )
                else:
                    count = conn.execute(
                        "SELECT COUNT(*) FROM migrations WHERE id = ?",
                        (migration_id,),
                    ).fetchone()[0]
                    if count != 1:
                        errors.append(
                            (
                                body[0][0],
                                "SQLite sanity check: migration id %r registered "
                                "%d times" % (migration_id, count),
                            )
                        )
    except sqlite3.Error as exc:
        errors.append((body[0][0] if body else 1, "SQLite sanity check: %s" % exc))
    finally:
        conn.close()
    return errors


def check_migration_wrapper(text, migration_id=None):
    errors = []
    if not re.search(r"DROP\s+PROCEDURE\s+IF\s+EXISTS\s+`?add_migration`?\s*;", text, re.IGNORECASE):
        errors.append("missing DROP PROCEDURE IF EXISTS add_migration")
    if not re.search(r"\bDELIMITER\b", text, re.IGNORECASE):
        errors.append("missing DELIMITER directive")
    if not re.search(r"CREATE\s+PROCEDURE\s+`?add_migration`?\s*\(\s*\)", text, re.IGNORECASE):
        errors.append("missing CREATE PROCEDURE add_migration")
    if not re.search(r"CALL\s+`?add_migration`?\s*\(\s*\)\s*;", text, re.IGNORECASE):
        errors.append("missing CALL add_migration();")
    if len(re.findall(r"DROP\s+PROCEDURE\s+IF\s+EXISTS\s+`?add_migration`?\s*;", text, re.IGNORECASE)) < 2:
        errors.append("missing trailing DROP PROCEDURE IF EXISTS add_migration")

    if migration_id:
        guard_patterns = (
            r"IF\s+NOT\s+EXISTS\s*\(\s*SELECT\s+1\s+FROM\s+`?migrations`?\s+WHERE\s+`?id`?\s*=\s*'"
            + re.escape(migration_id)
            + r"'\s*\)\s*THEN",
            r"SET\s+v\s*=\s*\(\s*SELECT\s+COUNT\(\*\)\s+FROM\s+`?migrations`?\s+WHERE\s+`?id`?\s*=\s*'"
            + re.escape(migration_id)
            + r"'\s*\)",
        )
        guarded = any(re.search(pattern, text, re.IGNORECASE | re.DOTALL) for pattern in guard_patterns)
        if not guarded:
            errors.append(
                "missing add_migration idempotency guard for migration id %s"
                % migration_id
            )
        insert_match = re.search(
            r"INSERT\s+(?:IGNORE\s+)?INTO\s+`?migrations`?(?:\s*\([^)]*\))?\s*VALUES\s*\(([^)]*)\)",
            text,
            re.IGNORECASE | re.DOTALL,
        )
        if not insert_match:
            errors.append("missing INSERT INTO `migrations` registration")
        elif ("'%s'" % migration_id) not in insert_match.group(1):
            errors.append(
                "migration registration does not insert id %s" % migration_id
            )
    else:
        if not re.search(r"\bIF\s+(?:NOT\s+EXISTS|v\s*=\s*0)\b", text, re.IGNORECASE):
            errors.append("missing add_migration idempotency guard")
        if not re.search(r"INSERT\s+(?:IGNORE\s+)?INTO\s+`?migrations`?", text, re.IGNORECASE):
            errors.append("missing INSERT INTO `migrations` registration")
    return errors


def lint_migration_text(rel_path, text, manifest=None):
    manifest = manifest or load_manifest()
    errors = []
    path = normalize_path(rel_path)
    name = Path(path).name
    match = MIGRATION_FILE.match(name)
    migration_id = match.group(1) if match else None
    if not migration_id:
        errors.append(
            "%s: migration filename must be YYYYmmddHHMMSS_<world|characters|logon|logs>.sql"
            % path
        )

    masked = strip_sql_comments_and_strings(text)
    if manifest.get("spell_affect_prohibited", True):
        for line_no, line in enumerate(masked.splitlines(), 1):
            if re.search(r"\bspell_affect\b", line, re.IGNORECASE):
                errors.append(
                    "%s:%d: forbidden spell_affect table; use "
                    "spell_template.effectItemTypeN instead"
                    % (path, line_no)
                )
    forbidden_columns = manifest.get("forbidden_progressive_columns", [])
    for line_no, line in enumerate(masked.splitlines(), 1):
        for column in forbidden_columns:
            if re.search(r"\b" + re.escape(column) + r"\b", line, re.IGNORECASE):
                errors.append(
                    "%s:%d: forbidden progressive column %s in migration"
                    % (path, line_no, column)
                )

    for line_no, message in check_sql_quotes(text):
        errors.append("%s:%d: %s" % (path, line_no, message))

    for message in check_migration_wrapper(text, migration_id):
        errors.append("%s: %s" % (path, message))

    for line_no, message in sqlite_sanity_check(text, migration_id):
        errors.append("%s:%d: %s" % (path, line_no, message))
    return errors


def run_git(repo_root, args):
    try:
        completed = subprocess.run(
            ["git", "-C", str(repo_root)] + args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
        )
        return completed.stdout
    except (OSError, subprocess.CalledProcessError):
        return None


def collect_changed_files(repo_root, base="HEAD"):
    tracked = run_git(
        repo_root, ["diff", "--name-only", "--diff-filter=ACMR", base]
    )
    if tracked is None:
        return None
    untracked = run_git(repo_root, ["ls-files", "--others", "--exclude-standard"])
    if untracked is None:
        untracked = ""
    files = []
    for line in (tracked + "\n" + untracked).splitlines():
        line = line.strip()
        if line and line not in files:
            files.append(normalize_path(line))
    return files


def added_lines_for_file(repo_root, base, rel_path, untracked):
    if untracked:
        return None
    output = run_git(
        repo_root,
        ["diff", "--unified=0", "--no-color", "--no-ext-diff", base, "--", rel_path],
    )
    if output is None:
        return None
    lines = set()
    current_new = None
    for line in output.splitlines():
        match = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", line)
        if match:
            current_new = int(match.group(1))
            continue
        if current_new is None:
            continue
        if line.startswith("+++") or line.startswith("---"):
            continue
        if line.startswith("+"):
            lines.add(current_new)
            current_new += 1
        elif line.startswith("-"):
            continue
        elif line.startswith(" "):
            current_new += 1
    return lines


def resolve_base(repo_root, base=None):
    if base:
        return base
    if run_git(repo_root, ["rev-parse", "--verify", "origin/main^{commit}"]) is not None:
        return "origin/main"
    return "HEAD"


def run_checks(repo_root, base=None, files=None, manifest=None):
    repo_root = Path(repo_root)
    base = resolve_base(repo_root, base)
    manifest = manifest or load_manifest()
    errors = []
    warnings = []
    explicit = files is not None
    untracked_set = set()
    if explicit:
        selected = [normalize_path(item) for item in files]
    else:
        changed = collect_changed_files(repo_root, base)
        if changed is None:
            raise RuntimeError(
                "unable to read git diff against %r in %s" % (base, repo_root)
            )
        selected = changed
        untracked_out = run_git(repo_root, ["ls-files", "--others", "--exclude-standard"])
        if untracked_out:
            untracked_set = {
                normalize_path(line.strip())
                for line in untracked_out.splitlines()
                if line.strip()
            }

    for rel_path in selected:
        path = Path(rel_path)
        if not path.is_absolute():
            full_path = repo_root / path
        else:
            full_path = path
            try:
                rel_path = normalize_path(full_path.relative_to(repo_root))
            except ValueError:
                rel_path = normalize_path(full_path)
        if not full_path.is_file():
            continue
        if is_src_cpp_path(rel_path):
            try:
                text = full_path.read_text(encoding="utf-8-sig", errors="replace")
            except OSError:
                continue
            added = None
            if not explicit:
                added = added_lines_for_file(
                    repo_root, base, rel_path, rel_path in untracked_set
                )
            file_errors, file_warnings = lint_cpp_text(
                rel_path, text, added_lines=added, manifest=manifest
            )
            errors.extend(file_errors)
            warnings.extend(file_warnings)
        elif is_migration_path(rel_path):
            try:
                text = full_path.read_text(encoding="utf-8-sig", errors="replace")
            except OSError:
                continue
            errors.extend(lint_migration_text(rel_path, text, manifest=manifest))
    return errors, warnings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repo-root", type=Path, default=ROOT, help="repository root"
    )
    parser.add_argument(
        "--base",
        default=None,
        help="git ref to compare the working tree against (default: origin/main "
        "when that ref exists, otherwise HEAD)",
    )
    parser.add_argument(
        "--files",
        nargs="+",
        default=None,
        help="explicit files to lint instead of scanning the git diff",
    )
    parser.add_argument(
        "paths",
        nargs="*",
        help="optional explicit files (same as --files)",
    )
    args = parser.parse_args(argv)
    files = args.files if args.files is not None else (args.paths or None)
    try:
        errors, warnings = run_checks(
            args.repo_root, base=args.base, files=files
        )
    except RuntimeError as exc:
        print("Error: %s" % exc, file=sys.stderr)
        return 2
    for warning in warnings:
        print("Warning: %s" % warning, file=sys.stderr)
    if errors:
        for error in errors:
            print("Error: %s" % error, file=sys.stderr)
        print(
            "Compatibility verification failed: %d error(s)" % len(errors),
            file=sys.stderr,
        )
        return 1
    print("Compatibility verification passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
