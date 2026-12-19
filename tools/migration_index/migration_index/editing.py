"""Lossless, byte-preserving edit helpers for maintenance plans.

Everything in this module is deterministic and standard-library only.  Patches
are git-style unified diffs with repository-relative ``a/``/``b/`` paths.  They
are generated from the exact pre/post bytes and applied with strict exact
context matching at the declared line numbers (no fuzz, no offset guessing).

Editing helpers never touch excluded directories and never write to the real
migration tree; plans are materialized in memory from caller-supplied current
bytes and callers decide where (and whether) to commit them.
"""

from __future__ import annotations

from difflib import SequenceMatcher
import hashlib
from pathlib import Path
import re
from typing import Any, Callable

from .util import (
    ScopeError,
    assert_no_symlink_components,
    normalize_relpath,
    sha256_bytes,
    validate_active_relpath,
)


class EditError(ValueError):
    """Raised when a patch/edit is malformed, stale, or not exactly appliable."""


# ---------------------------------------------------------------------------
# Byte/text helpers
# ---------------------------------------------------------------------------


def _decode_data(data: bytes) -> tuple[str, str]:
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return data.decode("latin-1"), "latin-1"


def _encode_text(text: str, encoding: str) -> bytes:
    if encoding == "latin-1":
        try:
            return text.encode("latin-1")
        except UnicodeEncodeError as exc:
            raise EditError(f"cannot losslessly encode text as latin-1: {exc}") from exc
    return text.encode("utf-8")


def _split_lines(text: str) -> list[str]:
    """Split text into lines, each keeping its exact line ending."""
    if not text:
        return []
    parts = text.split("\n")
    lines = [part + "\n" for part in parts[:-1]]
    if parts[-1]:
        lines.append(parts[-1])
    return lines


def _join_lines(lines: list[str]) -> str:
    return "".join(lines)


def _line_needs_no_newline_marker(line: str) -> bool:
    return not line.endswith("\n")


# ---------------------------------------------------------------------------
# Patch generation
# ---------------------------------------------------------------------------


def _normalized_patch_path(path: str) -> str:
    rel = normalize_relpath(path)
    if not rel or rel.startswith("/") or (len(rel) > 1 and rel[1] == ":"):
        raise ScopeError(f"patch path must be repository-relative: {path!r}")
    if any(part in ("", ".", "..") for part in rel.split("/")):
        raise ScopeError(f"patch path contains traversal or empty segment: {path!r}")
    return rel


def build_file_patch(path: str, before: bytes | None, after: bytes | None) -> str:
    """Return a deterministic git-style unified diff ``before`` -> ``after``.

    ``before`` is ``None`` for a created file and ``after`` is ``None`` for a
    deleted file.  The returned string uses LF for patch metadata and preserves
    every byte of content (including BOM, CRLF and missing final newlines).
    """
    rel = _normalized_patch_path(path)
    if before is None and after is None:
        raise EditError("cannot build a patch with both before and after missing")
    if before == after:
        return ""

    before_text = "" if before is None else _decode_data(before)[0]
    after_text = "" if after is None else _decode_data(after)[0]
    before_lines = _split_lines(before_text)
    after_lines = _split_lines(after_text)

    out: list[str] = []
    out.append(f"diff --git a/{rel} b/{rel}\n")
    if before is None:
        out.append("new file mode 100644\n")
    elif after is None:
        out.append("deleted file mode 100644\n")
    else:
        out.append(f"index {sha256_bytes(before)}..{sha256_bytes(after)} 100644\n")
    out.append("--- /dev/null\n" if before is None else f"--- a/{rel}\n")
    out.append("+++ /dev/null\n" if after is None else f"+++ b/{rel}\n")

    matcher = SequenceMatcher(None, before_lines, after_lines, autojunk=False)
    groups = matcher.get_grouped_opcodes(3)
    if not groups:
        # Identical text (should normally be caught by before == after), or
        # create/delete of an empty file.  Headers alone are still a valid diff.
        return "".join(out)

    for group in groups:
        old_start = group[0][1]
        old_end = group[-1][2]
        new_start = group[0][3]
        new_end = group[-1][4]
        old_count = old_end - old_start
        new_count = new_end - new_start
        old_display = old_start if old_count == 0 else old_start + 1
        new_display = new_start if new_count == 0 else new_start + 1
        out.append(f"@@ -{old_display},{old_count} +{new_display},{new_count} @@\n")
        for tag, i1, i2, j1, j2 in group:
            if tag == "equal":
                for line in before_lines[i1:i2]:
                    out.append(" " + line)
                    if _line_needs_no_newline_marker(line):
                        out.append("\n\\ No newline at end of file\n")
            elif tag == "delete":
                for line in before_lines[i1:i2]:
                    out.append("-" + line)
                    if _line_needs_no_newline_marker(line):
                        out.append("\n\\ No newline at end of file\n")
            elif tag == "insert":
                for line in after_lines[j1:j2]:
                    out.append("+" + line)
                    if _line_needs_no_newline_marker(line):
                        out.append("\n\\ No newline at end of file\n")
            elif tag == "replace":
                for line in before_lines[i1:i2]:
                    out.append("-" + line)
                    if _line_needs_no_newline_marker(line):
                        out.append("\n\\ No newline at end of file\n")
                for line in after_lines[j1:j2]:
                    out.append("+" + line)
                    if _line_needs_no_newline_marker(line):
                        out.append("\n\\ No newline at end of file\n")
    return "".join(out)


# ---------------------------------------------------------------------------
# Patch parsing and strict application
# ---------------------------------------------------------------------------


_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def _strip_metadata_eol(line: str) -> str:
    return line.rstrip("\r\n")


def _clean_header_path(raw: str, *, prefix: str) -> str:
    token = raw.strip()
    if "\t" in token:
        token = token.split("\t", 1)[0].strip()
    if token.startswith('"') and token.endswith('"') and len(token) >= 2:
        token = token[1:-1]
    if token == "/dev/null":
        return "/dev/null"
    if token.startswith(prefix):
        token = token[len(prefix) :]
    return normalize_relpath(token)


def _inspect_patch(path: str, patch_text: str) -> dict[str, Any]:
    """Parse a single-file unified patch and validate its headers/target."""
    rel = _normalized_patch_path(path)
    lines = _split_lines(patch_text)
    info: dict[str, Any] = {
        "path": rel,
        "old_path": None,
        "new_path": None,
        "git_old": None,
        "git_new": None,
        "is_create": False,
        "is_delete": False,
        "index_old": None,
        "index_new": None,
        "hunks": [],
        "line_count": len(lines),
    }
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = _strip_metadata_eol(line)
        if stripped == "":
            i += 1
            continue
        if stripped.startswith("diff --git "):
            parts = stripped.split()
            if len(parts) != 4:
                raise EditError(f"invalid diff --git header: {stripped!r}")
            git_old = _clean_header_path(parts[2], prefix="a/")
            git_new = _clean_header_path(parts[3], prefix="b/")
            if git_old == "/dev/null" or git_new == "/dev/null":
                raise EditError("diff --git header cannot reference /dev/null")
            if git_old != rel or git_new != rel:
                raise EditError(
                    f"patch targets {git_old!r}/{git_new!r}, expected {rel!r}"
                )
            info["git_old"] = git_old
            info["git_new"] = git_new
            i += 1
            continue
        if stripped.startswith("new file mode "):
            info["is_create"] = True
            i += 1
            continue
        if stripped.startswith("deleted file mode "):
            info["is_delete"] = True
            i += 1
            continue
        if stripped.startswith("index "):
            # Our generated patches use full 64-hex content SHA-256 values,
            # which can be verified against exact pre/post bytes. Standard
            # Git's abbreviated object hashes are different hashes and are
            # accepted as advisory metadata only.
            tokens = stripped.split()
            if len(tokens) >= 2 and ".." in tokens[1]:
                old_hex, new_hex = tokens[1].split("..", 1)
                if re.fullmatch(r"[0-9a-fA-F]{64}", old_hex):
                    info["index_old"] = old_hex.lower()
                if re.fullmatch(r"[0-9a-fA-F]{64}", new_hex):
                    info["index_new"] = new_hex.lower()
            i += 1
            continue
        if stripped.startswith(("old mode ", "new mode ", "similarity index ")):
            i += 1
            continue
        if stripped.startswith("Binary files ") or stripped.startswith("GIT binary patch"):
            raise EditError("binary patches are not supported for SQL migrations")
        if line.startswith("--- "):
            old = _clean_header_path(line[4:], prefix="a/")
            if old == "/dev/null":
                info["is_create"] = True
            elif old != rel:
                raise EditError(f"patch --- path {old!r} does not match {rel!r}")
            info["old_path"] = old
            i += 1
            continue
        if line.startswith("+++ "):
            new = _clean_header_path(line[4:], prefix="b/")
            if new == "/dev/null":
                info["is_delete"] = True
            elif new != rel:
                raise EditError(f"patch +++ path {new!r} does not match {rel!r}")
            info["new_path"] = new
            i += 1
            continue
        if line.startswith("@@ "):
            match = _HUNK_RE.match(stripped)
            if not match:
                raise EditError(f"malformed hunk header: {stripped!r}")
            old_start = int(match.group(1))
            old_count = int(match.group(2)) if match.group(2) is not None else 1
            new_start = int(match.group(3))
            new_count = int(match.group(4)) if match.group(4) is not None else 1
            i += 1
            hunk_lines: list[dict[str, Any]] = []
            old_seen = 0
            new_seen = 0
            while i < len(lines):
                hline = lines[i]
                if hline.startswith("\\"):
                    if not hunk_lines:
                        raise EditError("no-newline marker without a preceding hunk line")
                    prev = hunk_lines[-1]
                    if prev["content"].endswith("\n"):
                        prev["content"] = prev["content"][:-1]
                    else:
                        raise EditError("no-newline marker after a line without newline")
                    i += 1
                    continue
                if old_seen == old_count and new_seen == new_count:
                    break
                if hline.startswith("@@ "):
                    break
                if not hline:
                    raise EditError("unexpected empty line inside hunk")
                tag = hline[0]
                content = hline[1:]
                if tag == " ":
                    hunk_lines.append({"op": " ", "content": content})
                    old_seen += 1
                    new_seen += 1
                elif tag == "-":
                    hunk_lines.append({"op": "-", "content": content})
                    old_seen += 1
                elif tag == "+":
                    hunk_lines.append({"op": "+", "content": content})
                    new_seen += 1
                else:
                    raise EditError(f"invalid hunk line prefix: {hline[:20]!r}")
                i += 1
            # A no-newline marker immediately following the final counted line.
            while i < len(lines) and lines[i].startswith("\\"):
                if not hunk_lines:
                    raise EditError("no-newline marker without hunk line")
                prev = hunk_lines[-1]
                if prev["content"].endswith("\n"):
                    prev["content"] = prev["content"][:-1]
                i += 1
            if old_seen != old_count or new_seen != new_count:
                raise EditError(
                    f"hunk line count mismatch: expected -{old_count}/+{new_count}, "
                    f"got -{old_seen}/+{new_seen}"
                )
            info["hunks"].append(
                {
                    "old_start": old_start,
                    "old_count": old_count,
                    "new_start": new_start,
                    "new_count": new_count,
                    "lines": hunk_lines,
                }
            )
            continue
        raise EditError(f"unsupported patch line: {stripped[:60]!r}")
    if info["is_create"] and info["is_delete"]:
        raise EditError("patch cannot both create and delete a file")
    if info["old_path"] is None and info["new_path"] is None:
        raise EditError("patch has no ---/+++ file headers")
    if info["old_path"] is None or info["new_path"] is None:
        raise EditError("patch must have both --- and +++ headers")
    if info["is_create"] and info["old_path"] != "/dev/null":
        raise EditError("create patch must use --- /dev/null")
    if info["is_delete"] and info["new_path"] != "/dev/null":
        raise EditError("delete patch must use +++ /dev/null")
    if info["is_delete"] and not info["hunks"]:
        # Deleting an empty file has no hunks; still valid.
        pass
    return info


def patch_effect(path: str, patch_text: str) -> str:
    """Return ``create``, ``delete`` or ``modify`` for a single-file patch."""
    info = _inspect_patch(path, patch_text)
    if info["is_create"]:
        return "create"
    if info["is_delete"]:
        return "delete"
    return "modify"


def apply_unified_patch(path: str, before: bytes, patch_text: str) -> bytes:
    """Apply a single-file unified patch with strict exact context (no fuzz).

    For creation patches ``before`` should be ``b""``.  Deletion patches return
    ``b""``; use :func:`patch_effect` when the distinction matters.
    """
    if not isinstance(before, (bytes, bytearray)):
        raise EditError("before must be bytes")
    before_bytes = bytes(before)
    info = _inspect_patch(path, patch_text)
    if patch_text == "":
        return before_bytes
    if info.get("index_old") and not info["is_create"]:
        if sha256_bytes(before_bytes) != info["index_old"]:
            raise EditError(
                "patch preimage SHA-256 does not match before bytes (stale patch)"
            )
    if info["is_create"]:
        if before_bytes != b"":
            raise EditError("create patch requires an absent/empty before file")
        encoding = "utf-8"
        old_text = ""
    else:
        old_text, encoding = _decode_data(before_bytes)
    if info["is_delete"] and info["old_path"] == "/dev/null":
        raise EditError("invalid delete patch")
    old_lines = _split_lines(old_text)
    out: list[str] = []
    cursor = 0

    for hunk_index, hunk in enumerate(info["hunks"], 1):
        old_count = hunk["old_count"]
        new_count = hunk["new_count"]
        # Unified diff convention: for an empty range the reported line is the
        # line *before* the insertion point (0 means insert at start); for a
        # non-empty range it is the 1-based first old line.
        old_index = hunk["old_start"] if old_count == 0 else hunk["old_start"] - 1
        expected_new_len = hunk["new_start"] if new_count == 0 else hunk["new_start"] - 1
        if old_index < cursor:
            raise EditError(f"hunk {hunk_index} overlaps previous hunk or current position")
        if old_index > len(old_lines):
            raise EditError(
                f"hunk {hunk_index} starts past end of file: old line {hunk['old_start']}"
            )
        # Context-limited unified diffs legitimately skip unchanged lines
        # between hunks; copy the untouched prefix exactly.
        if old_index > cursor:
            out.extend(old_lines[cursor:old_index])
            cursor = old_index
        if len(out) != expected_new_len:
            raise EditError(
                f"hunk {hunk_index} new line position mismatch: "
                f"expected {expected_new_len}, current output has {len(out)}"
            )
        for item in hunk["lines"]:
            op = item["op"]
            content = item["content"]
            if op in (" ", "-"):
                if cursor >= len(old_lines):
                    raise EditError(f"hunk {hunk_index} context/removal past end of file")
                if old_lines[cursor] != content:
                    raise EditError(
                        f"strict context mismatch at line {cursor + 1} (hunk {hunk_index})"
                    )
                if op == " ":
                    out.append(content)
                cursor += 1
            elif op == "+":
                out.append(content)
        # Counts are validated by the parser; cursor advanced exactly old_count.
    if cursor < len(old_lines):
        out.extend(old_lines[cursor:])
    if info["is_delete"]:
        if any(line != "" for line in out):
            raise EditError("delete patch left content behind")
        return b""
    result_text = _join_lines(out)
    result_bytes = _encode_text(result_text, encoding)
    if info.get("index_new") and not info["is_delete"]:
        if sha256_bytes(result_bytes) != info["index_new"]:
            raise EditError(
                "patched result SHA-256 does not match patch postimage (stale patch)"
            )
    return result_bytes


# ---------------------------------------------------------------------------
# Plan validation and materialization
# ---------------------------------------------------------------------------


def _active_rel_from_plan(plan: dict[str, Any]) -> str:
    # Never trust a plan-supplied active root: only the canonical repository
    # active migrations root is accepted by standalone editing helpers.
    return "sql/migrations"


def _read_current_file(cfg: Any, relpath: str) -> bytes | None:
    root = Path(cfg.repo_root)
    target = root / relpath
    assert_no_symlink_components(target, root)
    if not target.exists():
        return None
    if not target.is_file():
        raise ScopeError(f"active path is not a regular file: {relpath}")
    return target.read_bytes()


def validate_plan_files(plan: dict[str, Any], cfg: Any) -> list[dict[str, Any]]:
    """Validate plan paths, symlinks, current hashes and patch application.

    Returns a list of problem objects (``{"path","code","message"}``); an empty
    list means every file entry is in scope, fresh and exactly appliable.
    """
    problems: list[dict[str, Any]] = []
    if not isinstance(plan, dict):
        return [{"path": None, "code": "invalid_plan", "message": "plan must be an object"}]

    files = plan.get("files")
    if not isinstance(files, list):
        return [{"path": None, "code": "invalid_files", "message": "plan.files must be a list"}]

    if "plan_digest" in plan:
        try:
            expected = plan_digest_local(plan)
        except Exception as exc:  # pragma: no cover - defensive
            expected = None
            problems.append(
                {"path": None, "code": "invalid_plan", "message": f"cannot compute plan digest: {exc}"}
            )
        if expected is not None and plan.get("plan_digest") != expected:
            problems.append(
                {
                    "path": None,
                    "code": "plan_digest_mismatch",
                    "message": "plan_digest does not match canonical plan content",
                }
            )

    seen_paths: set[str] = set()
    seen_paths_folded: dict[str, str] = {}
    migrations_rel = getattr(cfg, "migrations_rel", "sql/migrations")
    root = Path(cfg.repo_root)

    for entry in files:
        if not isinstance(entry, dict):
            problems.append({"path": None, "code": "invalid_file_entry", "message": "file entry must be an object"})
            continue
        raw_path = entry.get("path")
        path_label = raw_path if isinstance(raw_path, str) else None
        try:
            if not isinstance(raw_path, str):
                raise ScopeError("file path must be a string")
            rel = validate_active_relpath(raw_path, migrations_rel)
            if rel != normalize_relpath(raw_path):
                raise ScopeError("path is not canonical")
            folded = rel.lower()
            if rel in seen_paths:
                problems.append({"path": rel, "code": "duplicate_path", "message": "duplicate path in plan.files"})
            elif folded in seen_paths_folded:
                problems.append(
                    {
                        "path": rel,
                        "code": "duplicate_path_case_collision",
                        "message": f"case-insensitive duplicate path in plan.files: {seen_paths_folded[folded]} vs {rel}",
                    }
                )
            seen_paths.add(rel)
            seen_paths_folded.setdefault(folded, rel)
            target = root / rel
            assert_no_symlink_components(target, root)
        except ScopeError as exc:
            problems.append({"path": path_label, "code": "scope_error", "message": str(exc)})
            continue

        action = entry.get("action")
        if action not in ("modify", "delete", "create"):
            problems.append({"path": rel, "code": "invalid_action", "message": f"invalid action {action!r}"})
            continue
        before_sha = entry.get("before_sha256")
        after_sha = entry.get("after_sha256")
        patch = entry.get("patch")
        if not isinstance(patch, str):
            problems.append({"path": rel, "code": "invalid_patch", "message": "patch must be a string"})
            continue
        edits = entry.get("edits")
        if not isinstance(edits, list):
            problems.append({"path": rel, "code": "invalid_edits", "message": "edits must be a list"})
            continue

        try:
            current = _read_current_file(cfg, rel)
        except (OSError, ScopeError) as exc:
            problems.append({"path": rel, "code": "io_error", "message": str(exc)})
            continue
        current_sha = None if current is None else sha256_bytes(current)

        if action == "create":
            if current is not None:
                problems.append({"path": rel, "code": "create_target_exists", "message": "create target already exists"})
                continue
            if before_sha is not None:
                problems.append({"path": rel, "code": "invalid_before_hash", "message": "create action requires before_sha256=null"})
            if after_sha is None:
                problems.append({"path": rel, "code": "invalid_after_hash", "message": "create action requires after_sha256"})
        elif action == "delete":
            if current is None:
                problems.append({"path": rel, "code": "delete_target_missing", "message": "delete target is missing"})
                continue
            if after_sha is not None:
                problems.append({"path": rel, "code": "invalid_after_hash", "message": "delete action requires after_sha256=null"})
            if before_sha is not None and current_sha != before_sha:
                problems.append(
                    {
                        "path": rel,
                        "code": "before_hash_mismatch",
                        "message": f"current {current_sha} != plan before {before_sha}",
                    }
                )
        else:  # modify
            if current is None:
                problems.append({"path": rel, "code": "modify_target_missing", "message": "modify target is missing"})
                continue
            if before_sha is None or after_sha is None:
                problems.append({"path": rel, "code": "invalid_hashes", "message": "modify requires before and after hashes"})
            if before_sha is not None and current_sha != before_sha:
                problems.append(
                    {
                        "path": rel,
                        "code": "before_hash_mismatch",
                        "message": f"current {current_sha} != plan before {before_sha}",
                    }
                )

        try:
            effect = patch_effect(rel, patch)
            if effect != action:
                problems.append(
                    {
                        "path": rel,
                        "code": "action_patch_mismatch",
                        "message": f"action {action!r} does not match patch effect {effect!r}",
                    }
                )
            result = apply_unified_patch(rel, b"" if current is None else current, patch)
        except (EditError, ScopeError) as exc:
            problems.append({"path": rel, "code": "patch_error", "message": str(exc)})
            continue
        result_sha = None if action == "delete" else sha256_bytes(result)
        # apply_unified_patch returns b"" for deletion; result_sha would be a
        # hash of empty bytes, so normalize to None for delete.
        if action == "delete":
            result_sha = None
        if after_sha is not None and result_sha != after_sha:
            problems.append(
                {
                    "path": rel,
                    "code": "after_hash_mismatch",
                    "message": f"patched {result_sha} != plan after {after_sha}",
                }
            )
        if action == "delete" and after_sha is None and result != b"":
            problems.append({"path": rel, "code": "delete_patch_residual", "message": "delete patch produced content"})

    # Affected paths / hash map consistency.
    file_paths = {
        normalize_relpath(str(e.get("path")))
        for e in files
        if isinstance(e, dict) and isinstance(e.get("path"), str)
    }
    affected = plan.get("affected_paths")
    if isinstance(affected, list):
        affected_set = {normalize_relpath(str(p)) for p in affected}
        if affected_set != file_paths:
            problems.append(
                {
                    "path": None,
                    "code": "affected_paths_mismatch",
                    "message": "affected_paths does not match plan.files paths",
                }
            )
    else:
        problems.append({"path": None, "code": "invalid_affected_paths", "message": "affected_paths must be a list"})

    for map_name in ("before_hashes", "after_hashes"):
        mapping = plan.get(map_name)
        if not isinstance(mapping, dict):
            problems.append({"path": None, "code": f"invalid_{map_name}", "message": f"{map_name} must be an object"})
            continue
        expected_map = {
            normalize_relpath(str(e.get("path"))): e.get(map_name.replace("_hashes", "_sha256"))
            for e in files
            if isinstance(e, dict) and isinstance(e.get("path"), str)
        }
        if mapping != expected_map:
            problems.append(
                {
                    "path": None,
                    "code": f"{map_name}_mismatch",
                    "message": f"{map_name} does not match plan.files entries",
                }
            )
    return problems


def plan_digest_local(plan: dict[str, Any]) -> str:
    from .model import digest_object

    payload = {k: v for k, v in plan.items() if k != "plan_digest"}
    return digest_object(payload)


def materialize_plan(
    plan: dict[str, Any],
    read_current: Callable[[str], bytes | None],
) -> dict[str, bytes | None]:
    """Compute the exact post-edit bytes for every file in ``plan``.

    Validates relative active paths, expected before hashes, strict patch
    application and after hashes.  Returns ``{path: bytes | None}`` where
    ``None`` represents a deleted file.  No filesystem is modified.
    """
    if not isinstance(plan, dict):
        raise EditError("plan must be an object")
    files = plan.get("files")
    if not isinstance(files, list):
        raise EditError("plan.files must be a list")
    migrations_rel = _active_rel_from_plan(plan)
    result: dict[str, bytes | None] = {}
    result_folded: dict[str, str] = {}
    for entry in files:
        if not isinstance(entry, dict):
            raise EditError("plan file entry must be an object")
        raw_path = entry.get("path")
        if not isinstance(raw_path, str):
            raise EditError("plan file path must be a string")
        try:
            rel = validate_active_relpath(raw_path, migrations_rel)
        except ScopeError as exc:
            raise EditError(f"plan contains out-of-scope path {raw_path!r}: {exc}") from exc
        if rel != normalize_relpath(raw_path):
            raise EditError(f"plan path is not canonical: {raw_path!r}")
        if rel in result:
            raise EditError(f"duplicate path in plan: {rel}")
        if rel.lower() in result_folded:
            raise EditError(
                f"case-insensitive duplicate path in plan: {result_folded[rel.lower()]} vs {rel}"
            )
        result_folded[rel.lower()] = rel
        action = entry.get("action")
        if action not in ("modify", "delete", "create"):
            raise EditError(f"invalid plan action for {rel}: {action!r}")
        before_sha = entry.get("before_sha256")
        after_sha = entry.get("after_sha256")
        patch = entry.get("patch")
        if not isinstance(patch, str):
            raise EditError(f"invalid patch for {rel}")
        current = read_current(rel)
        if current is not None and not isinstance(current, (bytes, bytearray)):
            raise EditError(f"read_current returned non-bytes for {rel}")
        current_bytes = None if current is None else bytes(current)
        current_sha = None if current_bytes is None else sha256_bytes(current_bytes)
        if current_sha != before_sha:
            raise EditError(
                f"before hash mismatch for {rel}: current {current_sha} != expected {before_sha}"
            )
        try:
            effect = patch_effect(rel, patch)
            if effect != action:
                raise EditError(f"patch effect {effect!r} does not match action {action!r} for {rel}")
            if action == "create" and current_bytes is not None:
                raise EditError(f"create target already exists: {rel}")
            if action != "create" and current_bytes is None:
                raise EditError(f"{action} target does not exist: {rel}")
            patched = apply_unified_patch(rel, b"" if current_bytes is None else current_bytes, patch)
        except EditError:
            raise
        except ScopeError as exc:
            raise EditError(str(exc)) from exc
        if action == "delete":
            if patched != b"":
                raise EditError(f"delete patch for {rel} produced residual bytes")
            new_bytes: bytes | None = None
            new_sha = None
        else:
            new_bytes = patched
            new_sha = sha256_bytes(patched)
        if new_sha != after_sha:
            raise EditError(
                f"after hash mismatch for {rel}: produced {new_sha} != expected {after_sha}"
            )
        result[rel] = new_bytes
    return result


# ---------------------------------------------------------------------------
# SQL statement / assignment pruning helpers
# ---------------------------------------------------------------------------


def _decode_sql(sql_bytes: bytes) -> tuple[str, str]:
    try:
        return sql_bytes.decode("utf-8"), "utf-8"
    except UnicodeDecodeError as exc:
        raise EditError(f"SQL file is not valid UTF-8; cannot edit losslessly: {exc}") from exc


def _encode_sql(text: str) -> bytes:
    return text.encode("utf-8")


def _source_offsets(operation_source: dict[str, Any]) -> tuple[int, int]:
    if not isinstance(operation_source, dict):
        raise EditError("operation_source must be an object")
    try:
        start = int(operation_source["start_offset"])
        end = int(operation_source["end_offset"])
    except (KeyError, TypeError, ValueError) as exc:
        raise EditError(f"invalid operation_source offsets: {operation_source!r}") from exc
    if start < 0 or end <= start:
        raise EditError(f"invalid operation_source span: {start}..{end}")
    return start, end


def _is_ident_char(ch: str) -> bool:
    return ch.isalnum() or ch in ("_", "$")


def _scan_sql_structure(
    text: str,
    start: int,
    end: int,
) -> dict[str, Any]:
    """Scan SQL text range for keywords, comments, commas and paren depth.

    Returns keyword positions at paren depth 0, comma positions at depth 0,
    and comment spans (ordinary comments + line terminating newline).
    """
    keywords: list[tuple[str, int, int]] = []
    commas: list[int] = []
    comments: list[tuple[int, int, str]] = []
    executable_comments: list[tuple[int, int]] = []
    depth = 0
    i = start
    while i < end:
        c = text[i]
        nxt = text[i + 1] if i + 1 < end else ""
        if c == "-" and nxt == "-" and (i + 2 >= end or text[i + 2] in " \t\r\n"):
            j = i
            while j < end and text[j] not in "\r\n":
                j += 1
            # Include the line terminator so preserving the comment preserves
            # the end of the comment for following SQL.
            if j < end:
                if text[j] == "\r" and j + 1 < end and text[j + 1] == "\n":
                    j += 2
                else:
                    j += 1
            comments.append((i, j, "line"))
            i = j
            continue
        if c == "#":
            j = i
            while j < end and text[j] not in "\r\n":
                j += 1
            if j < end:
                if text[j] == "\r" and j + 1 < end and text[j + 1] == "\n":
                    j += 2
                else:
                    j += 1
            comments.append((i, j, "line"))
            i = j
            continue
        if c == "/" and nxt == "*":
            if i + 2 < end and text[i + 2] == "!":
                j = text.find("*/", i + 3, end)
                if j == -1:
                    executable_comments.append((i, end))
                    i = end
                else:
                    executable_comments.append((i, j + 2))
                    i = j + 2
                continue
            j = text.find("*/", i + 2, end)
            if j == -1:
                raise EditError("unterminated block comment in SQL statement")
            comments.append((i, j + 2, "block"))
            i = j + 2
            continue
        if c in ("'", '"', "`"):
            quote = c
            i += 1
            while i < end:
                ch = text[i]
                if ch == "\\" and quote != "`" and i + 1 < end:
                    i += 2
                    continue
                if ch == quote:
                    if i + 1 < end and text[i + 1] == quote:
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            continue
        if c == "(":
            depth += 1
            i += 1
            continue
        if c == ")":
            depth = max(0, depth - 1)
            i += 1
            continue
        if depth == 0 and c == ",":
            commas.append(i)
            i += 1
            continue
        if depth == 0 and (_is_ident_char(c) or c == "@"):
            j = i + 1
            while j < end and (_is_ident_char(text[j]) or text[j] == "@"):
                j += 1
            word = text[i:j]
            keyword = word.upper()
            keywords.append((keyword, i, j))
            i = j
            continue
        i += 1
    return {
        "keywords": keywords,
        "commas": commas,
        "comments": comments,
        "executable_comments": executable_comments,
    }


def _skip_ws_and_comments(text: str, pos: int, end: int, comments: list[tuple[int, int, str]]) -> int:
    comment_ranges = [(a, b) for a, b, _ in comments]
    while pos < end:
        if text[pos].isspace():
            pos += 1
            continue
        matched = False
        for a, b in comment_ranges:
            if a == pos:
                pos = b
                matched = True
                break
        if matched:
            continue
        break
    return pos


def _trim_code_span(
    text: str,
    seg_start: int,
    seg_end: int,
    comments: list[tuple[int, int, str]],
) -> tuple[int, int]:
    """Return [start,end) of actual SQL code in a segment, excluding edge comments/ws."""
    comment_ranges = [(a, b) for a, b, _ in comments]
    pos = seg_start
    while pos < seg_end:
        if text[pos].isspace():
            pos += 1
            continue
        if any(a == pos for a, _ in comment_ranges):
            for a, b in comment_ranges:
                if a == pos:
                    pos = b
                    break
            continue
        break
    code_start = pos
    pos = seg_end
    while pos > code_start:
        if text[pos - 1].isspace():
            pos -= 1
            continue
        # If pos is immediately after a comment that ends at pos, skip it.
        skipped = False
        for a, b in comment_ranges:
            if b == pos and a >= code_start:
                pos = a
                skipped = True
                break
        if skipped:
            continue
        break
    return code_start, max(code_start, pos)


def _locate_update_assignment_segments(
    text: str,
    span_start: int,
    span_end: int,
) -> dict[str, Any]:
    structure = _scan_sql_structure(text, span_start, span_end)
    keywords = structure["keywords"]
    comments = structure["comments"]
    if structure["executable_comments"]:
        raise EditError(
            "executable conditional comments inside the edited UPDATE statement are not supported"
        )
    # Find top-level UPDATE then SET.
    update_idx = None
    for idx, (word, a, b) in enumerate(keywords):
        if word == "UPDATE":
            update_idx = idx
            break
    if update_idx is None:
        raise EditError("statement span does not contain a top-level UPDATE")
    set_idx = None
    for idx in range(update_idx + 1, len(keywords)):
        if keywords[idx][0] == "SET":
            set_idx = idx
            break
    if set_idx is None:
        raise EditError("UPDATE statement has no top-level SET clause")
    set_end = keywords[set_idx][2]
    assign_end = span_end
    for idx in range(set_idx + 1, len(keywords)):
        word, a, b = keywords[idx]
        if word in ("WHERE", "ORDER", "LIMIT", "RETURNING"):
            assign_end = a
            break
    # Trim trailing semicolon if the span included one.
    while assign_end > set_end and text[assign_end - 1].isspace():
        assign_end -= 1
    if assign_end > set_end and text[assign_end - 1] == ";":
        assign_end -= 1
        while assign_end > set_end and text[assign_end - 1].isspace():
            assign_end -= 1
    if assign_end <= set_end:
        raise EditError("UPDATE SET clause is empty")

    # Commas within set_end..assign_end need rescanning relative to that range
    # so commas in the WHERE/table part do not count.
    assign_structure = _scan_sql_structure(text, set_end, assign_end)
    # Keep comment metadata from the full statement scan so comments outside the
    # assignment list remain known as well.
    commas = [c for c in structure["commas"] if set_end <= c < assign_end]
    if assign_structure["commas"] != commas:
        commas = assign_structure["commas"]
    # Structure keywords are not needed further.

    boundaries: list[tuple[int, int]] = []
    prev = set_end
    for comma in commas:
        boundaries.append((prev, comma))
        prev = comma + 1
    boundaries.append((prev, assign_end))
    segments: list[dict[str, Any]] = []
    for seg_start, seg_end in boundaries:
        code_start, code_end = _trim_code_span(text, seg_start, seg_end, comments)
        if code_start == code_end:
            raise EditError("empty or comment-only SET assignment segment")
        segments.append(
            {
                "seg_start": seg_start,
                "seg_end": seg_end,
                "code_start": code_start,
                "code_end": code_end,
            }
        )
    return {
        "segments": segments,
        "comments": comments,
        "commas": commas,
        "set_end": set_end,
        "assign_end": assign_end,
        "keywords": keywords,
    }


def prune_assignment_text(
    sql_bytes: bytes,
    operation_source: dict[str, Any],
    assignment_ordinals: list[int],
) -> bytes:
    """Remove only selected SET assignments from an UPDATE statement.

    Preserves BOM, line endings, all unrelated statements, other assignments
    and comments not belonging to the removed assignment code.  Removing all
    assignments is deliberately refused: use an explicit ``remove_statement``
    edit (or remove-file) instead.
    """
    if not isinstance(assignment_ordinals, list) or not assignment_ordinals:
        raise EditError("assignment_ordinals must be a non-empty list")
    ordinals: list[int] = []
    for value in assignment_ordinals:
        if type(value) is not int or value < 1:
            raise EditError(f"assignment ordinal must be a positive integer: {value!r}")
        if value not in ordinals:
            ordinals.append(value)
    ordinals.sort()
    text, _ = _decode_sql(sql_bytes)
    start, end = _source_offsets(operation_source)
    if end > len(text) or start >= len(text):
        raise EditError(f"operation_source span {start}..{end} outside SQL file")
    located = _locate_update_assignment_segments(text, start, end)
    segments = located["segments"]
    comments = located["comments"]
    commas = located["commas"]
    count = len(segments)
    if any(o > count for o in ordinals):
        raise EditError(
            f"assignment ordinal out of range: requested {ordinals}, statement has {count} assignments"
        )
    if len(ordinals) == count:
        raise EditError(
            "cannot prune every SET assignment; use an explicit remove_statement edit or remove-file"
        )

    # Build base deletion intervals over character offsets, grouping
    # consecutive selected ordinals so each group keeps exactly one valid
    # comma structure.
    groups_indices: list[list[int]] = []
    for ordinal in ordinals:
        idx = ordinal - 1
        if groups_indices and idx == groups_indices[-1][-1] + 1:
            groups_indices[-1].append(idx)
        else:
            groups_indices.append([idx])
    intervals: list[list[int]] = []
    for group_indices in groups_indices:
        g0, g1 = group_indices[0], group_indices[-1]
        if g0 == 0:
            # Remove from the first assignment through the comma after the
            # group, extending over horizontal whitespace before the next.
            a = segments[0]["code_start"]
            b = commas[g1] + 1
            next_start = segments[g1 + 1]["code_start"]
            while b < next_start and text[b] in " \t":
                b += 1
            intervals.append([a, b])
        else:
            # Remove the comma before the group through the group's last code.
            a = commas[g0 - 1]
            b = segments[g1]["code_end"]
            prev_code_end = segments[g0 - 1]["code_end"]
            while a > prev_code_end and text[a - 1] in " \t":
                a -= 1
            intervals.append([a, b])

    intervals.sort()
    merged: list[list[int]] = []
    for a, b in intervals:
        if a >= b:
            continue
        if merged and a <= merged[-1][1]:
            if b > merged[-1][1]:
                merged[-1][1] = b
        else:
            merged.append([a, b])

    # Subtract preserved comments that sit outside removed assignment code.
    removed_code_spans = [(segments[o - 1]["code_start"], segments[o - 1]["code_end"]) for o in ordinals]
    preserved_comments: list[tuple[int, int]] = []
    for ca, cb, _kind in comments:
        inside_removed_code = any(a <= ca and cb <= b for a, b in removed_code_spans)
        if inside_removed_code:
            # Comment is part of the removed assignment expression itself.
            continue
        # Only preserve comments that overlap a deletion interval; comments
        # elsewhere are never touched anyway.
        if any(a < cb and ca < b for a, b in merged):
            preserved_comments.append((ca, cb))

    final_intervals: list[tuple[int, int]] = []
    for a, b in merged:
        pieces = [(a, b)]
        for ca, cb in preserved_comments:
            next_pieces: list[tuple[int, int]] = []
            for pa, pb in pieces:
                if cb <= pa or ca >= pb:
                    next_pieces.append((pa, pb))
                    continue
                if pa < ca:
                    next_pieces.append((pa, ca))
                if cb < pb:
                    next_pieces.append((cb, pb))
            pieces = next_pieces
        final_intervals.extend(pieces)
    final_intervals = sorted({(a, b) for a, b in final_intervals if a < b})
    if not final_intervals:
        raise EditError("pruning selected assignments produced no removable span")

    # Apply deletions from the end so earlier offsets remain valid.
    result = text
    for a, b in reversed(final_intervals):
        result = result[:a] + result[b:]
    return _encode_sql(result)


def remove_statement_text(sql_bytes: bytes, operation_source: dict[str, Any]) -> bytes:
    """Remove a whole SQL statement from a file while preserving other bytes.

    When the statement occupies its own physical line(s), the line(s) including
    their line ending are removed.  Otherwise only the statement span, trailing
    horizontal whitespace and its terminating semicolon are removed.  A UTF-8
    BOM at file start is always preserved.
    """
    text, _ = _decode_sql(sql_bytes)
    start, end = _source_offsets(operation_source)
    if end > len(text) or start >= len(text):
        raise EditError(f"operation_source span {start}..{end} outside SQL file")
    # Expand end over horizontal whitespace and optional semicolon.
    del_start = start
    del_end = end
    while del_end < len(text) and text[del_end] in " \t":
        del_end += 1
    if del_end < len(text) and text[del_end] == ";":
        del_end += 1
        while del_end < len(text) and text[del_end] in " \t":
            del_end += 1

    # Determine physical line boundaries around [del_start, del_end).
    line_start = text.rfind("\n", 0, del_start) + 1
    prefix_keep_start = line_start
    if line_start == 0 and text.startswith("\ufeff"):
        prefix_keep_start = 1
    prefix = text[prefix_keep_start:del_start]
    line_end_nl = text.find("\n", del_end)
    if line_end_nl == -1:
        line_end_nl = len(text)
    suffix_end = line_end_nl
    if suffix_end > del_end and text[suffix_end - 1] == "\r":
        suffix_end -= 1
    suffix = text[del_end:suffix_end]

    if all(ch in " \t" for ch in prefix) and all(ch in " \t" for ch in suffix):
        # Statement occupies its own line(s).  Remove from the start of its
        # first line through its final line ending (preserving BOM at file
        # start when it is on that line).
        remove_from = prefix_keep_start
        remove_to = line_end_nl
        if line_end_nl < len(text) and text[line_end_nl] == "\n":
            remove_to = line_end_nl + 1
        result = text[:remove_from] + text[remove_to:]
    else:
        result = text[:del_start] + text[del_end:]
    if result == text:
        raise EditError("statement removal made no change")
    return _encode_sql(result)


def delete_operation_text(sql_bytes: bytes, operation_source: dict[str, Any]) -> bytes:
    """Alias for :func:`remove_statement_text` for explicit statement removal."""
    return remove_statement_text(sql_bytes, operation_source)


# ---------------------------------------------------------------------------
# Combine/split raw buffer helpers
# ---------------------------------------------------------------------------


def detect_line_ending(data: bytes) -> bytes:
    crlf = data.count(b"\r\n")
    lf = data.count(b"\n") - crlf
    if crlf and crlf >= lf:
        return b"\r\n"
    return b"\n"


def combine_sql_buffers(
    target_bytes: bytes,
    sources: list[tuple[str, bytes]],
    *,
    provenance_comment: bool = True,
    target_after_sources: bool = True,
) -> bytes:
    """Concatenate raw migration buffers preserving every chunk's bytes.

    With ``target_after_sources=True`` (the normal case when combining earlier
    source migrations into a later target migration) the source buffers are
    placed first, in the supplied execution order, followed by the exact target
    buffer.  Otherwise the exact target buffer comes first and sources follow.
    Source/target headers, comments, trailers and line endings are preserved
    verbatim; a UTF-8 BOM is emitted at most once at the start of the combined
    file.  Missing line breaks between chunks are supplied as separators.
    """
    if not isinstance(target_bytes, (bytes, bytearray)):
        raise EditError("target_bytes must be bytes")
    target_raw = bytes(target_bytes)
    normalized_sources: list[tuple[str, bytes]] = []
    for item in sources:
        if not isinstance(item, (tuple, list)) or len(item) != 2:
            raise EditError("combine sources must be (relpath, bytes) pairs")
        relpath, data = item
        if not isinstance(relpath, str) or not isinstance(data, (bytes, bytearray)):
            raise EditError("invalid combine source entry")
        normalized_sources.append((normalize_relpath(relpath), bytes(data)))

    all_buffers = [data for _, data in normalized_sources] + [target_raw]
    has_bom = any(data.startswith(b"\xef\xbb\xbf") for data in all_buffers if data)
    eol = detect_line_ending(target_raw if target_raw else (normalized_sources[0][1] if normalized_sources else b""))

    def source_chunk(relpath: str, data: bytes, *, prepend_comment: bool) -> bytes:
        chunk = bytearray()
        if data.startswith(b"\xef\xbb\xbf"):
            data = data[3:]
        if prepend_comment and provenance_comment:
            chunk.extend(f"-- consolidated from {relpath}".encode("utf-8") + eol)
        chunk.extend(data)
        return bytes(chunk)

    out = bytearray()
    if has_bom:
        out.extend(b"\xef\xbb\xbf")

    if target_after_sources:
        ordered_chunks: list[bytes] = []
        for relpath, data in normalized_sources:
            ordered_chunks.append(source_chunk(relpath, data, prepend_comment=True))
        target_clean = target_raw[3:] if target_raw.startswith(b"\xef\xbb\xbf") else target_raw
        ordered_chunks.append(target_clean)
    else:
        target_clean = target_raw[3:] if target_raw.startswith(b"\xef\xbb\xbf") else target_raw
        ordered_chunks = [target_clean]
        for relpath, data in normalized_sources:
            ordered_chunks.append(source_chunk(relpath, data, prepend_comment=True))

    for chunk in ordered_chunks:
        if not chunk:
            continue
        if out and not out.endswith(b"\n"):
            out.extend(eol)
        out.extend(chunk)
    return bytes(out)


def split_sql_prefix_suffix(sql_bytes: bytes, char_offset: int) -> tuple[bytes, bytes]:
    """Split SQL bytes at a character offset (UTF-8) preserving exact bytes."""
    text, _ = _decode_sql(sql_bytes)
    if char_offset < 0 or char_offset > len(text):
        raise EditError(f"split offset {char_offset} outside text length {len(text)}")
    prefix = _encode_sql(text[:char_offset])
    suffix = _encode_sql(text[char_offset:])
    if prefix + suffix != sql_bytes:
        raise EditError("split did not preserve exact bytes")
    return prefix, suffix


def build_split_migration_bytes(
    source_bytes: bytes,
    char_offset: int,
    *,
    source_relpath: str,
    new_relpath: str,
) -> tuple[bytes, bytes]:
    """Split ``source_bytes`` at ``char_offset`` into modified source + new file.

    The suffix (moved statements) is preserved verbatim after an attribution
    header in the new migration file.  A UTF-8 BOM is retained at the start of
    the remaining source file and also written at the start of the new file.
    """
    text, _ = _decode_sql(source_bytes)
    if char_offset < 0 or char_offset > len(text):
        raise EditError(f"split offset {char_offset} outside text length {len(text)}")
    prefix_bytes = _encode_sql(text[:char_offset])
    suffix_bytes = _encode_sql(text[char_offset:])
    eol = detect_line_ending(source_bytes)
    bom = b"\xef\xbb\xbf"
    new_parts = bytearray()
    if source_bytes.startswith(bom):
        new_parts.extend(bom)
    header = (
        f"-- split from {normalize_relpath(source_relpath)} into "
        f"{normalize_relpath(new_relpath)}"
    ).encode("utf-8")
    new_parts.extend(header + eol)
    new_parts.extend(suffix_bytes)
    return prefix_bytes, bytes(new_parts)


def build_edit_plan(
    relpath: str,
    patch_text_or_path: Any,
    reason: str,
    cfg: Any,
    *,
    expected_differences: Any = None,
) -> dict[str, Any]:
    """Convenience delegate to :func:`consolidation.build_edit_plan`.

    Kept here as a thin lazy wrapper because some callers look up the manual
    edit planner on ``editing``; the canonical implementation and contract
    remain in :mod:`consolidation`.
    """
    from .consolidation import build_edit_plan as _build_edit_plan

    return _build_edit_plan(
        relpath,
        patch_text_or_path,
        reason,
        cfg,
        expected_differences=expected_differences,
    )


__all__ = [
    "EditError",
    "build_file_patch",
    "apply_unified_patch",
    "patch_effect",
    "materialize_plan",
    "validate_plan_files",
    "prune_assignment_text",
    "remove_statement_text",
    "delete_operation_text",
    "combine_sql_buffers",
    "split_sql_prefix_suffix",
    "build_split_migration_bytes",
    "detect_line_ending",
    "plan_digest_local",
    "build_edit_plan",
]
