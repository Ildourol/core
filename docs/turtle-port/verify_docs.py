#!/usr/bin/env python3
"""Verify repository documentation links and the three-master Layout Lock."""

import argparse
from bisect import bisect_right
from pathlib import Path
import re
import subprocess
import sys


EM_DASH = "\u2014"

DOCUMENTED_FILES = (
    "AGENTS.md",
    "README.md",
    "docs/PLANS.md",
    "docs/AUDITS.md",
    "docs/CHANGELOG_HISTORY.md",
    "docs/turtle-port/verification.md",
    ".claude/skills/port-tortoise/SKILL.md",
    ".claude/skills/port-tortoise/references/audit-and-port-checklists.md",
    "tools/migration_index/README.md",
    "tools/migration_index/INTERFACES.md",
)


def documented_markdown_files(repo_root):
    """Return documented files plus in-repo docs, skills and agent definitions."""
    repo_root = Path(repo_root)
    files = list(DOCUMENTED_FILES)
    for pattern in (
        "docs/**/*.md",
        "tools/migration_index/agents/*.md",
        "tools/migration_index/skills/*/SKILL.md",
    ):
        for path in sorted(repo_root.glob(pattern)):
            if path.is_file():
                relative = path.relative_to(repo_root).as_posix()
                if relative not in files:
                    files.append(relative)
    return tuple(files)

PLAN_TRACKER_HEADER = (
    "| Plan | Status | Progress | Port / Source | Scope | Linked commits | Next step | Criticality |"
)
COMPLETED_PLANS_HEADER = (
    "| Plan | Status | Progress | Port / Source | Scope | Linked commits | Outcome / evidence | Criticality |"
)
AUDIT_TRACKER_HEADER = (
    "| Audit | Date | Status | Progress | Port / Source | Scope | Linked commits | Outcome | Criticality |"
)
PORT_CANDIDATES_HEADER = (
    "| Port / Source | Component | Donor SHA | Date | Title | Status | Target / Evidence | Criticality |"
)

REQUIRED_TABLES = (
    ("docs/PLANS.md", "## Plan tracker", PLAN_TRACKER_HEADER),
    ("docs/PLANS.md", "## Completed plans", COMPLETED_PLANS_HEADER),
    ("docs/AUDITS.md", "## Audit tracker", AUDIT_TRACKER_HEADER),
    ("docs/AUDITS.md", "## Port Candidates", PORT_CANDIDATES_HEADER),
)

TRACKER_TABLES = (
    ("docs/PLANS.md", "## Plan tracker", PLAN_TRACKER_HEADER),
    ("docs/PLANS.md", "## Completed plans", COMPLETED_PLANS_HEADER),
    ("docs/AUDITS.md", "## Audit tracker", AUDIT_TRACKER_HEADER),
)

IGNORED_LINK_PREFIXES = ("http://", "https://", "mailto:", "file://")

# Inline Markdown links and images, with optional <...> target and title.
MARKDOWN_LINK = re.compile(
    r"!?\[[^\]]*\]\(\s*(?:<([^>]*)>|([^\s)]+))"
    r"(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)"
)


def extract_links(markdown):
    """Return (line_number, target) for inline Markdown links and images."""
    newlines = [index for index, char in enumerate(markdown) if char == "\n"]
    links = []
    for match in MARKDOWN_LINK.finditer(markdown):
        target = match.group(1) if match.group(1) is not None else match.group(2)
        line = bisect_right(newlines, match.start()) + 1
        links.append((line, target))
    return links


def is_ignored_link(target):
    """Return whether target is external, a local anchor, or empty."""
    value = target.strip()
    if not value:
        return True
    if value.lower().startswith(IGNORED_LINK_PREFIXES):
        return True
    return value.startswith("#")


def check_markdown_links(repo_root, files=DOCUMENTED_FILES):
    """Check relative file links in the given Markdown files."""
    repo_root = Path(repo_root)
    root_resolved = repo_root.resolve()
    errors = []
    target_cache = {}

    for relative in files:
        path = repo_root / relative
        if not path.is_file():
            errors.append(f"{relative}: documented file is missing")
            continue
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        for line, target in extract_links(text):
            if is_ignored_link(target):
                continue
            file_part = target.strip().split("#", 1)[0]
            if not file_part:
                continue
            cache_key = (str(path.parent), file_part)
            if cache_key not in target_cache:
                resolved = (path.parent / file_part).resolve()
                try:
                    resolved.relative_to(root_resolved)
                except ValueError:
                    # Workspace-level links outside this checkout are not
                    # repository files and cannot be validated from a clone.
                    target_cache[cache_key] = "ignore"
                    continue
                target_cache[cache_key] = "" if resolved.exists() else f"(resolved to {resolved})"
            cached = target_cache[cache_key]
            if cached == "ignore":
                continue
            if cached:
                errors.append(
                    f"{relative}:{line}: broken relative link '{target}' "
                    f"{cached}"
                )
    return errors


def read_lines(path):
    return path.read_text(encoding="utf-8-sig", errors="replace").splitlines()


def find_section(lines, heading):
    """Return (line_number, text) pairs between heading and the next H2/H1."""
    start = None
    for index, line in enumerate(lines):
        if line.strip() == heading:
            start = index + 1
            break
    if start is None:
        return None
    section = []
    for index in range(start, len(lines)):
        line = lines[index]
        if line.startswith("## ") or line.startswith("# "):
            break
        section.append((index + 1, line))
    return section


def split_table_row(line):
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", stripped)]


def find_table(section):
    """Return contiguous table lines starting at the first table line."""
    first = None
    for index, (_, line) in enumerate(section):
        if line.strip().startswith("|"):
            first = index
            break
    if first is None:
        return []
    table = []
    for line_number, line in section[first:]:
        if not line.strip().startswith("|"):
            break
        table.append((line_number, line))
    return table


def valid_progress(value):
    match = re.fullmatch(r"([0-9]+)%", value.strip())
    return bool(match) and 0 <= int(match.group(1)) <= 100


def linked_commit_errors(repo_root, value, cache):
    value = value.strip()
    if value == EM_DASH:
        return []
    tokens = re.findall(r"`([^`]*)`", value)
    if not tokens:
        return ["Linked commits must be '—' or comma-separated backticked SHAs"]

    errors = []
    leftover = re.sub(r"`[^`]*`", "", value)
    leftover = leftover.replace(",", "").strip()
    if leftover:
        errors.append(f"malformed Linked commits value: {value}")

    for sha in tokens:
        if sha not in cache:
            result = subprocess.run(
                ["git", "rev-parse", "--verify", f"{sha}^{{commit}}"],
                cwd=repo_root,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            cache[sha] = result.returncode == 0
        if not cache[sha]:
            errors.append(
                f"Linked commit {sha!r} does not exist in core git history"
            )
    return errors


def check_directory_table(repo_root, relative, heading, expected_header, git_cache):
    errors = []
    path = Path(repo_root) / relative
    if not path.is_file():
        return [f"{relative}: file is missing"]
    table = find_table(find_section(read_lines(path), heading) or [])
    if not table:
        return [f"{relative}: section '{heading}' has no table"]

    header_line_number, header = table[0]
    if header.strip() != expected_header:
        errors.append(
            f"{relative}:{header_line_number}: table header in '{heading}' must be exactly: "
            f"{expected_header}"
        )
        return errors

    columns = split_table_row(expected_header)
    progress_index = columns.index("Progress") if "Progress" in columns else None
    commits_index = (
        columns.index("Linked commits") if "Linked commits" in columns else None
    )

    if len(table) < 2:
        errors.append(
            f"{relative}:{header_line_number}: table in '{heading}' has no separator row"
        )
        return errors

    for line_number, line in table[2:]:
        cells = split_table_row(line)
        if len(cells) != len(columns):
            errors.append(
                f"{relative}:{line_number}: expected {len(columns)} columns, "
                f"found {len(cells)}"
            )
            continue
        if progress_index is not None:
            progress = cells[progress_index]
            if not valid_progress(progress):
                errors.append(
                    f"{relative}:{line_number}: invalid Progress value {progress!r} "
                    "(expected an integer 0%-100%)"
                )
        if commits_index is not None:
            for message in linked_commit_errors(
                repo_root, cells[commits_index], git_cache
            ):
                errors.append(f"{relative}:{line_number}: {message}")
    return errors


def check_layout_lock(repo_root):
    """Validate required table headers, Progress values, and Linked commits."""
    errors = []
    git_cache = {}
    tracker_tables = {
        (relative, heading) for relative, heading, _ in TRACKER_TABLES
    }

    for relative, heading, expected_header in REQUIRED_TABLES:
        path = Path(repo_root) / relative
        if not path.is_file():
            errors.append(f"{relative}: file is missing")
            continue
        section = find_section(read_lines(path), heading)
        if section is None:
            errors.append(f"{relative}: missing required section '{heading}'")
            continue
        if (relative, heading) in tracker_tables:
            errors.extend(
                check_directory_table(
                    repo_root, relative, heading, expected_header, git_cache
                )
            )
            continue
        table = find_table(section)
        if not table:
            errors.append(f"{relative}: section '{heading}' has no table")
            continue
        header_line_number, header = table[0]
        if header.strip() != expected_header:
            errors.append(
                f"{relative}:{header_line_number}: table header in '{heading}' must be exactly: "
                f"{expected_header}"
            )
    return errors


def run_checks(repo_root):
    """Run all documentation checks and return a list of error strings."""
    errors = []
    errors.extend(check_markdown_links(repo_root, documented_markdown_files(repo_root)))
    errors.extend(check_layout_lock(repo_root))
    return errors


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repo-root", type=Path, default=Path(__file__).resolve().parents[2]
    )
    args = parser.parse_args(argv)

    errors = run_checks(args.repo_root)
    if errors:
        for error in errors:
            print(f"Error: {error}", file=sys.stderr)
        print(
            f"Documentation verification failed: {len(errors)} error(s)",
            file=sys.stderr,
        )
        return 1
    print("Documentation verification passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
