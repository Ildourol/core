"""Human-readable reporting and stable JSON envelope helpers for the CLI.

Standard library only. No function in this module performs I/O against the
repository or executes SQL; callers pass plain dictionaries/lists.
"""

from __future__ import annotations

import json
from typing import Any, Iterable, Mapping, Sequence

from . import SCHEMA_VERSION
from .util import canonical_json, pretty_json


SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2, "info": 3}


def json_envelope(
    command: str | None,
    data: Any = None,
    *,
    ok: bool = True,
    error: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the schema_version 1 JSON envelope used by ``--json``."""
    envelope: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "command": command,
        "ok": bool(ok),
    }
    if error is not None:
        envelope["error"] = {
            "code": str(error.get("code", "error")),
            "message": str(error.get("message", "")),
        }
        if "exit_code" in error and error["exit_code"] is not None:
            envelope["error"]["exit_code"] = int(error["exit_code"])
        if error.get("details") is not None:
            envelope["error"]["details"] = error["details"]
    else:
        envelope["data"] = data
    return envelope


def render_json(obj: Any) -> str:
    """Deterministic pretty JSON with sorted keys (UTF-8 text)."""
    return pretty_json(obj)


def render_compact(obj: Any) -> str:
    return canonical_json(obj)


def format_duration(seconds: float | int | None) -> str:
    """Format seconds as a compact human duration (e.g. ``1.2s``, ``2m 05s``)."""
    if seconds is None:
        return "-"
    try:
        value = float(seconds)
    except (TypeError, ValueError):
        return str(seconds)
    if value < 0:
        value = 0.0
    if value < 0.001:
        return f"{value * 1000:.2f}ms"
    if value < 1.0:
        return f"{value * 1000:.0f}ms"
    if value < 60.0:
        return f"{value:.2f}s" if value < 10 else f"{value:.1f}s"
    total = int(round(value))
    minutes, secs = divmod(total, 60)
    if minutes < 60:
        return f"{minutes}m {secs:02d}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02d}m {secs:02d}s"


def format_bytes(count: int | None) -> str:
    if count is None:
        return "-"
    try:
        value = int(count)
    except (TypeError, ValueError):
        return str(count)
    if value < 1024:
        return f"{value} B"
    units = ["KiB", "MiB", "GiB", "TiB"]
    amount = float(value)
    for unit in units:
        amount /= 1024.0
        if amount < 1024.0 or unit == units[-1]:
            return f"{amount:.1f} {unit}"
    return f"{value} B"


def truncate_text(text: str, max_chars: int = 240, *, suffix: str = "...") -> str:
    if text is None:
        return ""
    text = str(text)
    if max_chars is None or max_chars <= 0 or len(text) <= max_chars:
        return text
    if max_chars <= len(suffix):
        return text[:max_chars]
    return text[: max_chars - len(suffix)] + suffix


def _cell(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (dict, list, tuple)):
        text = canonical_json(value)
    else:
        text = str(value)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", " ")
    return text


def format_table(
    headers: Sequence[str],
    rows: Iterable[Sequence[Any]],
    *,
    max_col_width: int | None = None,
) -> str:
    """Render an ASCII table with deterministic column widths."""
    header_cells = [_cell(h) for h in headers]
    body: list[list[str]] = []
    for row in rows:
        cells = [_cell(v) for v in row]
        if len(cells) < len(header_cells):
            cells.extend(["-"] * (len(header_cells) - len(cells)))
        body.append(cells[: len(header_cells)])
    widths = [len(h) for h in header_cells]
    for cells in body:
        for idx, text in enumerate(cells):
            widths[idx] = max(widths[idx], len(text))
    if max_col_width is not None and max_col_width > 0:
        widths = [min(w, max_col_width) for w in widths]

    def clip(text: str, width: int) -> str:
        if max_col_width is not None and max_col_width > 0 and len(text) > width:
            if width <= 3:
                return text[:width]
            return text[: width - 3] + "..."
        return text

    lines = [" | ".join(clip(header_cells[i], widths[i]).ljust(widths[i]) for i in range(len(header_cells)))]
    lines.append("-+-".join("-" * w for w in widths))
    for cells in body:
        lines.append(" | ".join(clip(cells[i], widths[i]).ljust(widths[i]) for i in range(len(header_cells))))
    return "\n".join(line.rstrip() for line in lines)


def _kv_value(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (dict, list, tuple)):
        return canonical_json(value)
    return str(value).replace("\r", "").replace("\n", " ")


def format_kv(obj: Mapping[str, Any] | Sequence[tuple[str, Any]], *, indent: int = 0) -> str:
    """Format key/value lines, aligned."""
    items = list(obj.items()) if isinstance(obj, Mapping) else list(obj)
    if not items:
        return ""
    width = max(len(str(k)) for k, _ in items)
    prefix = " " * indent
    return "\n".join(f"{prefix}{str(k).ljust(width)} : {_kv_value(v)}" for k, v in items)


def format_value(value: Any) -> str:
    """Readable representation of a canonical Value object or primitive."""
    if value is None:
        return "NULL"
    if isinstance(value, Mapping):
        kind = value.get("kind")
        if kind == "null":
            return "NULL"
        if kind == "default":
            return "<default>"
        raw = value.get("raw")
        val = value.get("value")
        ref = value.get("ref")
        if kind == "expression":
            text = raw if raw is not None else (ref if ref is not None else "<expression>")
            return str(text)
        if kind == "variable":
            return f"@{ref}" if ref is not None else (str(raw) if raw is not None else "<variable>")
        if kind == "unknown":
            return str(raw) if raw is not None else "<unknown>"
        if val is not None:
            if raw is not None and str(raw) != str(val):
                return f"{val} (raw: {raw})"
            return str(val)
        if raw is not None:
            return str(raw)
        if ref is not None:
            return str(ref)
        return canonical_json(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def format_span(source: Mapping[str, Any] | None, *, fallback_path: str | None = None) -> str:
    """Format source span as ``path:start-end (offsets a-b)``."""
    if not isinstance(source, Mapping):
        if fallback_path:
            return fallback_path
        return "span unknown"
    path = source.get("path") or fallback_path or "?"
    start_line = source.get("start_line")
    end_line = source.get("end_line")
    start_offset = source.get("start_offset")
    end_offset = source.get("end_offset")
    span = str(path)
    if start_line is not None:
        if end_line is not None and end_line != start_line:
            span += f":{start_line}-{end_line}"
        else:
            span += f":{start_line}"
    if start_offset is not None and end_offset is not None:
        span += f" (offsets {start_offset}-{end_offset})"
    return span


def format_source_locations(locations: Any) -> list[str]:
    if not locations:
        return []
    if isinstance(locations, Mapping):
        locations = [locations]
    lines: list[str] = []
    for loc in locations:
        if isinstance(loc, Mapping):
            line = format_span(loc)
            if loc.get("operation_id"):
                line += f" op={loc['operation_id']}"
            if loc.get("migration_id"):
                line += f" migration={loc['migration_id']}"
            lines.append(line)
        else:
            lines.append(str(loc))
    return lines


def paginate(items: Sequence[Any], *, limit: int | None, offset: int = 0) -> dict[str, Any]:
    """Stable pagination wrapper used by all list-like CLI views."""
    total = len(items)
    start = max(0, int(offset or 0))
    end = total if limit is None else min(total, start + int(limit))
    page = list(items[start:end]) if start < total else []
    truncated = end < total
    return {
        "items": page,
        "total": total,
        "offset": start,
        "limit": limit,
        "returned": len(page),
        "truncated": truncated,
        "next_offset": end if truncated else None,
    }


def format_pagination(info: Mapping[str, Any] | None) -> str:
    if not info:
        return ""
    total = info.get("total", 0)
    returned = info.get("returned", len(info.get("items", []) or []))
    offset = info.get("offset", 0)
    if total == 0:
        return "Showing 0 of 0"
    if returned == 0:
        return f"Showing 0 of {total} (offset {offset})"
    first = offset + 1
    last = offset + returned
    limit = info.get("limit")
    suffix = f", limit {limit}" if limit is not None else ""
    tail = " (truncated)" if info.get("truncated") else ""
    return f"Showing {first}-{last} of {total}{suffix}{tail}"


def format_coverage_gaps(gaps: Sequence[Mapping[str, Any]] | None) -> list[str]:
    if not gaps:
        return ["Coverage: complete"]
    lines = ["Coverage: INCOMPLETE"]
    for gap in gaps:
        if isinstance(gap, Mapping):
            code = gap.get("code", "gap")
            msg = gap.get("message", "")
            lines.append(f"  - [{code}] {msg}" if msg else f"  - [{code}]")
        else:
            lines.append(f"  - {gap}")
    return lines


def format_diff_preview(
    plan_or_files: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None,
    *,
    max_lines: int = 80,
    max_chars: int = 8000,
    max_line_length: int = 200,
) -> str:
    """Render a bounded unified-diff preview for a plan or file list."""
    if isinstance(plan_or_files, Mapping):
        files = plan_or_files.get("files") or []
    else:
        files = list(plan_or_files or [])
    if not files:
        return "No file changes."
    lines: list[str] = []
    emitted_chars = 0
    truncated = False
    total_lines = 0
    for entry in files:
        if not isinstance(entry, Mapping):
            continue
        path = entry.get("path", "?")
        action = entry.get("action", "modify")
        before = entry.get("before_sha256")
        after = entry.get("after_sha256")
        header = f"--- {path} [{action}]"
        if before or after:
            header += f" before={str(before)[:12] if before else '-'} after={str(after)[:12] if after else '-'}"
        lines.append(header)
        patch = entry.get("patch") or ""
        if patch:
            patch_lines = str(patch).splitlines()
            for raw in patch_lines:
                total_lines += 1
                if len(lines) >= max_lines + len(files) or emitted_chars >= max_chars:
                    truncated = True
                    break
                clipped = raw if len(raw) <= max_line_length else raw[: max_line_length - 3] + "..."
                lines.append("    " + clipped)
                emitted_chars += len(clipped) + 5
            if truncated:
                break
        else:
            edits = entry.get("edits") or []
            if edits:
                for edit in edits:
                    total_lines += 1
                    if len(lines) >= max_lines + len(files):
                        truncated = True
                        break
                    lines.append("    edit: " + truncate_text(canonical_json(edit), max_line_length))
                    emitted_chars += max_line_length
    if truncated:
        lines.append(f"... diff preview truncated (max {max_lines} lines / {max_chars} chars)")
    return "\n".join(lines)


def format_plan_preview(plan: Mapping[str, Any], *, max_diff_lines: int = 80) -> str:
    """Plan preview shown before approval/apply and by plan show commands."""
    lines: list[str] = []
    plan_id = plan.get("plan_id", "?")
    digest = plan.get("plan_digest", "")
    lines.append(f"Plan: {plan_id}")
    lines.append(f"Kind: {plan.get('plan_kind', '-')}  Strategy: {plan.get('strategy', '-')}")
    if plan.get("target"):
        lines.append(f"Target: {plan.get('target')}")
    if plan.get("created_by"):
        lines.append(f"Created by: {plan.get('created_by')}")
    if plan.get("owner_reason") is not None:
        lines.append(f"Reason: {plan.get('owner_reason') or '-'}")
    lines.append(f"Plan digest: {digest}")
    affected = plan.get("affected_paths") or []
    if not affected:
        affected = [f.get("path") for f in (plan.get("files") or []) if isinstance(f, Mapping) and f.get("path")]
    lines.append(f"Affected paths ({len(affected)}):")
    for path in affected:
        lines.append(f"  - {path}")
    candidate_ids = plan.get("candidate_ids") or []
    if candidate_ids:
        lines.append(f"Candidates: {', '.join(str(c) for c in candidate_ids)}")
    verification_required = plan.get("verification_required")
    if verification_required is not None:
        lines.append(f"Verification required: {'yes' if verification_required else 'no'}")
    requirements = plan.get("verification_requirements") or []
    if requirements:
        lines.append("Verification requirements:")
        for req in requirements:
            lines.append(f"  - {req}")
    before_hashes = plan.get("before_hashes")
    if isinstance(before_hashes, Mapping) and before_hashes:
        lines.append("Before hashes:")
        for path in sorted(before_hashes.keys()):
            value = before_hashes.get(path)
            lines.append(f"  - {path}: {value if value is not None else '(absent)'}")
    after_hashes = plan.get("after_hashes")
    if isinstance(after_hashes, Mapping) and after_hashes:
        lines.append("After hashes:")
        for path in sorted(after_hashes.keys()):
            value = after_hashes.get(path)
            lines.append(f"  - {path}: {value if value is not None else '(absent)'}")
    intended = plan.get("intended_effects") or []
    if intended:
        lines.append("Intended effects:")
        for effect in intended:
            lines.append("  - " + truncate_text(_kv_value(effect), 300))
    expected = plan.get("expected_differences") or []
    if expected:
        lines.append(f"Expected differences: {len(expected)}")
        for diff in expected[:20]:
            lines.append("  - " + truncate_text(_kv_value(diff), 300))
        if len(expected) > 20:
            lines.append(f"  ... {len(expected) - 20} more expected difference(s)")
    eligibility = plan.get("eligibility_evidence")
    if isinstance(eligibility, Mapping) and eligibility:
        lines.append("Eligibility evidence: " + truncate_text(canonical_json(eligibility), 500))
    dependency = plan.get("dependency_analysis")
    if isinstance(dependency, Mapping) and dependency:
        lines.append("Dependency analysis: " + truncate_text(canonical_json(dependency), 500))
    rollback = plan.get("rollback_feasibility")
    if isinstance(rollback, Mapping) and rollback:
        lines.append("Rollback feasibility: " + truncate_text(canonical_json(rollback), 300))
    blockers = plan.get("blockers")
    if blockers:
        lines.append("Blockers:")
        for blocker in blockers:
            lines.append(f"  - {_kv_value(blocker)}")
    lines.append("Diff preview:")
    lines.append(format_diff_preview(plan, max_lines=max_diff_lines))
    if digest:
        lines.append(
            "Approval: no automatic approval; applying requires "
            f"--approve-digest {digest} --actor <label>"
        )
    return "\n".join(lines)


def format_plan_paths(plan: Mapping[str, Any]) -> list[str]:
    paths = []
    for entry in plan.get("files") or []:
        if isinstance(entry, Mapping) and entry.get("path"):
            paths.append(f"{entry.get('action', 'modify')} {entry['path']}")
    return paths
