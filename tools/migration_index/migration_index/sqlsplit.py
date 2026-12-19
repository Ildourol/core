"""Native-compatible SQL statement splitting with exact source spans.

``split_native`` mirrors ``SplitSqlStatements`` in ``src/mangosd/Master.cpp``
(comments, quotes, bucktick/backslash escapes, BOM, DELIMITER lines, trailing
statement, whitespace trimming). ``split_inner_statements`` splits the body of
a stored-procedure wrapper at top-level semicolons while preserving offsets.
No attempt is made here to interpret SQL; that is the parser's job.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass


@dataclass(frozen=True)
class Statement:
    ordinal: int
    text: str
    start_offset: int
    end_offset: int
    start_line: int
    end_line: int


class LineIndex:
    def __init__(self, text: str) -> None:
        starts = [0]
        pos = text.find("\n")
        while pos != -1:
            starts.append(pos + 1)
            pos = text.find("\n", pos + 1)
        self._starts = starts

    def line_at(self, offset: int) -> int:
        if offset < 0:
            offset = 0
        return bisect_right(self._starts, offset)


def split_native(text: str, *, start_offset: int = 0, base_line_index: LineIndex | None = None) -> list[Statement]:
    """Faithful string-result port of the native SQL splitter.

    ``text`` is the file content (BOM allowed). Offsets are relative to
    ``text``; if ``start_offset`` is provided it is added to reported offsets
    (line numbers use ``base_line_index`` or a new index of ``text``).
    """
    line_index = base_line_index or LineIndex(text)
    statements: list[Statement] = []
    cur: list[str] = []
    cur_has_nonspace = False
    first_off: int | None = None
    last_end: int | None = None
    delimiter = ";"
    i = 0
    n = len(text)
    if n >= 3 and text[0] == "\ufeff":
        i = 1
        # Python decoded BOM is one char, C++ checks 3 UTF-8 bytes. Skip it so
        # statement text is identical (native i=3 bytes == char offset 1).
    in_line_comment = False
    in_block_comment = False
    in_conditional_comment = False
    quote = ""

    def push_char(ch: str, off: int) -> None:
        nonlocal cur_has_nonspace, first_off, last_end
        cur.append(ch)
        if not ch.isspace():
            cur_has_nonspace = True
            if first_off is None:
                first_off = off
            last_end = off + len(ch)

    def finish_statement(end_pos: int) -> None:
        nonlocal cur, cur_has_nonspace, first_off, last_end
        stmt = "".join(cur).strip()
        if stmt:
            start = first_off if first_off is not None else end_pos
            end = last_end if last_end is not None else start
            if end < start:
                end = start
            statements.append(
                Statement(
                    ordinal=len(statements) + 1,
                    text=stmt,
                    start_offset=start + start_offset,
                    end_offset=end + start_offset,
                    start_line=line_index.line_at(start),
                    end_line=line_index.line_at(max(start, end - 1)),
                )
            )
        cur = []
        cur_has_nonspace = False
        first_off = None
        last_end = None

    while i < n:
        c = text[i]
        nxt = text[i + 1] if i + 1 < n else ""

        if in_line_comment:
            if c == "\n":
                in_line_comment = False
                push_char(c, i)
            i += 1
            continue

        if in_block_comment or in_conditional_comment:
            if in_conditional_comment:
                push_char(c, i)
            if in_block_comment and c == "*" and nxt == "/":
                in_block_comment = False
                i += 2
            elif in_conditional_comment and c == "*" and nxt == "/":
                push_char(nxt, i + 1)
                in_conditional_comment = False
                i += 2
            else:
                i += 1
            continue

        if quote:
            push_char(c, i)
            if c == "\\" and quote != "`" and i + 1 < n:
                push_char(nxt, i + 1)
                i += 2
                continue
            if c == quote:
                if nxt == quote:
                    push_char(nxt, i + 1)
                    i += 2
                    continue
                quote = ""
            i += 1
            continue

        # DELIMITER directive at line start with no pending non-whitespace SQL.
        if (
            (c == "d" or c == "D")
            and not cur_has_nonspace
            and text[i : i + 9].lower() == "delimiter"
        ):
            line_start = text.rfind("\n", 0, i) + 1
            whitespace_prefix = True
            for ch in text[line_start:i]:
                if not ch.isspace():
                    whitespace_prefix = False
                    break
            after_keyword = i + 9
            if (
                whitespace_prefix
                and after_keyword < n
                and text[after_keyword] in (" ", "\t")
            ):
                line_end = n
                for k in range(after_keyword, n):
                    if text[k] in ("\r", "\n"):
                        line_end = k
                        break
                directive = text[after_keyword:line_end].strip()
                token_end = len(directive)
                for k, ch in enumerate(directive):
                    if ch in (" ", "\t"):
                        token_end = k
                        break
                directive = directive[:token_end]
                if directive:
                    delimiter = directive
                # Native clears current (it was whitespace-only) and skips line.
                cur = []
                cur_has_nonspace = False
                first_off = None
                last_end = None
                i = line_end
                if i < n and text[i] == "\r":
                    i += 1
                if i < n and text[i] == "\n":
                    i += 1
                continue

        if c == "-" and nxt == "-" and (
            i + 2 >= n or text[i + 2] in (" ", "\t", "\r", "\n")
        ):
            in_line_comment = True
            i += 2
            continue

        if c == "#":
            in_line_comment = True
            i += 1
            continue

        if c == "/" and nxt == "*":
            if i + 2 < n and text[i + 2] == "!":
                in_conditional_comment = True
                push_char(c, i)
                push_char(nxt, i + 1)
            else:
                in_block_comment = True
                push_char(" ", i + 1)
            i += 2
            continue

        if c in ("'", '"', "`"):
            quote = c
            push_char(c, i)
            i += 1
            continue

        if delimiter and text.startswith(delimiter, i):
            finish_statement(i)
            i += len(delimiter)
            continue

        push_char(c, i)
        i += 1

    finish_statement(n)
    return statements


def split_inner_statements(
    text: str,
    start: int,
    end: int,
    *,
    base_line_index: LineIndex | None = None,
) -> list[Statement]:
    """Split ``text[start:end]`` on semicolons outside strings/comments.

    Comments are retained in spans/text; callers mask or skip them. Used for
    the stored-procedure body where the native splitter only sees DELIMITER
    ``??`` around the whole CREATE PROCEDURE statement.
    """
    line_index = base_line_index or LineIndex(text)
    statements: list[Statement] = []
    chunk_start = start
    i = start
    quote = ""
    in_line = False
    in_block = False
    in_cond = False

    def emit(raw_start: int, raw_end: int) -> None:
        # Trim only whitespace, preserving comments and internal text.
        a, b = raw_start, raw_end
        while a < b and text[a].isspace():
            a += 1
        while b > a and text[b - 1].isspace():
            b -= 1
        if a >= b:
            return
        stmt = text[a:b]
        statements.append(
            Statement(
                ordinal=len(statements) + 1,
                text=stmt,
                start_offset=a,
                end_offset=b,
                start_line=line_index.line_at(a),
                end_line=line_index.line_at(max(a, b - 1)),
            )
        )

    while i < end:
        c = text[i]
        nxt = text[i + 1] if i + 1 < end else ""
        if in_line:
            if c == "\n":
                in_line = False
            i += 1
            continue
        if in_block or in_cond:
            if c == "*" and nxt == "/":
                in_block = False
                in_cond = False
                i += 2
            else:
                i += 1
            continue
        if quote:
            if c == "\\" and quote != "`" and i + 1 < end:
                i += 2
                continue
            if c == quote:
                if nxt == quote:
                    i += 2
                    continue
                quote = ""
            i += 1
            continue
        if c == "-" and nxt == "-" and (i + 2 >= end or text[i + 2] in (" ", "\t", "\r", "\n")):
            in_line = True
            i += 2
            continue
        if c == "#":
            in_line = True
            i += 1
            continue
        if c == "/" and nxt == "*":
            if i + 2 < end and text[i + 2] == "!":
                in_cond = True
            else:
                in_block = True
            i += 2
            continue
        if c in ("'", '"', "`"):
            quote = c
            i += 1
            continue
        if c == ";":
            emit(chunk_start, i)
            chunk_start = i + 1
            i += 1
            continue
        i += 1
    emit(chunk_start, end)
    return statements


def mask_sql_comments(text: str) -> str:
    """Replace ordinary SQL comments with spaces, preserving length/offsets.

    String literals, quoted identifiers and executable ``/*! ... */`` comments
    are preserved (executable comments are flagged by the parser instead).
    Newlines inside block comments are preserved so line mapping remains exact.
    """
    out = list(text)
    i = 0
    n = len(text)
    quote = ""
    while i < n:
        c = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if quote:
            if c == "\\" and quote != "`" and i + 1 < n:
                i += 2
                continue
            if c == quote:
                if nxt == quote:
                    i += 2
                    continue
                quote = ""
            i += 1
            continue
        if c in ("'", '"', "`"):
            quote = c
            i += 1
            continue
        if c == "-" and nxt == "-" and (i + 2 >= n or text[i + 2] in (" ", "\t", "\r", "\n")):
            j = i
            while j < n and text[j] not in ("\r", "\n"):
                out[j] = " "
                j += 1
            i = j
            continue
        if c == "#":
            j = i
            while j < n and text[j] not in ("\r", "\n"):
                out[j] = " "
                j += 1
            i = j
            continue
        if c == "/" and nxt == "*":
            if i + 2 < n and text[i + 2] == "!":
                # Executable conditional comment: preserve verbatim.
                j = text.find("*/", i + 3)
                i = n if j == -1 else j + 2
                continue
            j = i
            while j < n:
                if text[j] == "*" and j + 1 < n and text[j + 1] == "/":
                    out[j] = " "
                    out[j + 1] = " "
                    j += 2
                    break
                if text[j] not in ("\r", "\n"):
                    out[j] = " "
                j += 1
            i = j
            continue
        i += 1
    return "".join(out)
