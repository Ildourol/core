"""Focused cases for repository documentation verification."""

from pathlib import Path
import tempfile
import unittest

from verify_docs import (
    AUDIT_TRACKER_HEADER,
    COMPLETED_PLANS_HEADER,
    PLAN_TRACKER_HEADER,
    PORT_CANDIDATES_HEADER,
    check_layout_lock,
    check_markdown_links,
    documented_markdown_files,
    extract_links,
    run_checks,
)


ROOT = Path(__file__).resolve().parents[2]


PLAN_SECTIONS = (
    "## Plan tracker\n\n"
    f"{PLAN_TRACKER_HEADER}\n"
    "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
    "| Test plan | Done | 100% | Local | Scope | — | Done. | Low |\n\n"
    "## Completed plans\n\n"
    f"{COMPLETED_PLANS_HEADER}\n"
    "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
    "| Finished plan | Done | 100% | Local | Scope | — | Evidence. | Low |\n"
)

AUDIT_SECTIONS = (
    "## Audit tracker\n\n"
    f"{AUDIT_TRACKER_HEADER}\n"
    "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
    "| Sample audit | 2026-12-17 | Complete | 100% | Local | Scope | — | Outcome. | Low |\n\n"
    "## Port Candidates\n\n"
    f"{PORT_CANDIDATES_HEADER}\n"
    "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
    "| Local | Core | abcdef0 | 2026-12-17 | Title | Candidate | Evidence | Unrated |\n"
)


def write_layout_repo(root: Path, plans=PLAN_SECTIONS, audits=AUDIT_SECTIONS):
    docs = root / "docs"
    docs.mkdir()
    (docs / "PLANS.md").write_text(plans, encoding="utf-8")
    (docs / "AUDITS.md").write_text(audits, encoding="utf-8")


class LinkParsingTests(unittest.TestCase):
    def test_extract_links_reads_targets_and_line_numbers(self):
        markdown = (
            "Intro [first](one.md) and ![image](img/pic.png).\n"
            "[second](<two words.md#part> \"title\")\n"
        )
        self.assertEqual(
            extract_links(markdown),
            [(1, "one.md"), (1, "img/pic.png"), (2, "two words.md#part")],
        )

    def test_relative_link_check_ignores_non_file_targets_and_fragments(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "exists.md").write_text("# Exists\n", encoding="utf-8")
            (root / "doc.md").write_text(
                "\n".join(
                    [
                        "[fragment](exists.md#section)",
                        "[anchor](#local)",
                        "[web](https://example.com/page)",
                        "[http](http://example.com/page)",
                        "[mail](mailto:test@example.com)",
                        "[file](file:///tmp/example)",
                    ]
                ),
                encoding="utf-8",
            )
            self.assertEqual(check_markdown_links(root, ["doc.md"]), [])

    def test_relative_link_check_reports_missing_target_after_fragment(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "doc.md").write_text(
                "[missing](missing.md#section)\n", encoding="utf-8"
            )
            errors = check_markdown_links(root, ["doc.md"])
            self.assertEqual(len(errors), 1)
            self.assertIn("doc.md:1", errors[0])
            self.assertIn("missing.md#section", errors[0])

    def test_documented_markdown_files_collects_new_docs_skills_and_agents(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for relative in (
                "docs/database/guide.md",
                "tools/migration_index/agents/reviewer.md",
                "tools/migration_index/skills/query/SKILL.md",
                ".claude/skills/port-tortoise/SKILL.md",
            ):
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("# Test\n", encoding="utf-8")
            files = documented_markdown_files(root)
            self.assertIn(".claude/skills/port-tortoise/SKILL.md", files)
            self.assertIn("docs/database/guide.md", files)
            self.assertIn("tools/migration_index/agents/reviewer.md", files)
            self.assertIn("tools/migration_index/skills/query/SKILL.md", files)

    def test_run_checks_catches_broken_links_in_nested_docs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_layout_repo(root)
            (root / "docs/database").mkdir(parents=True)
            (root / "docs/database/guide.md").write_text(
                "[broken](../missing.md)\n", encoding="utf-8"
            )
            errors = run_checks(root)
            self.assertTrue(
                any("docs/database/guide.md:1" in error for error in errors), errors
            )


class LayoutLockTests(unittest.TestCase):
    def test_accepts_required_headers_and_dash_linked_commits(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_layout_repo(root)
            self.assertEqual(check_layout_lock(root), [])

    def test_rejects_header_with_renamed_column(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bad_plans = PLAN_SECTIONS.replace("| Next step |", "| Next check |", 1)
            write_layout_repo(root, plans=bad_plans)
            errors = check_layout_lock(root)
            self.assertTrue(errors)
            self.assertTrue(
                any("table header in '## Plan tracker'" in error for error in errors),
                errors,
            )

    def test_rejects_out_of_range_progress(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bad_plans = PLAN_SECTIONS.replace("| Done | 100% |", "| Done | 101% |", 1)
            write_layout_repo(root, plans=bad_plans)
            errors = check_layout_lock(root)
            self.assertTrue(
                any("invalid Progress value '101%'" in error for error in errors),
                errors,
            )

    def test_rejects_unknown_linked_commit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bad_plans = PLAN_SECTIONS.replace(
                "| Scope | — | Done. |", "| Scope | `deadbeef` | Done. |", 1
            )
            write_layout_repo(root, plans=bad_plans)
            errors = check_layout_lock(root)
            self.assertTrue(
                any("Linked commit 'deadbeef'" in error for error in errors), errors
            )

    def test_rejects_missing_required_section(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_layout_repo(root, audits="# Audits\n")
            errors = check_layout_lock(root)
            self.assertTrue(
                any("missing required section '## Audit tracker'" in error for error in errors),
                errors,
            )


class LiveRepositoryTests(unittest.TestCase):
    def test_live_repository_docs_pass(self):
        errors = run_checks(ROOT)
        self.assertEqual(errors, [], "\n".join(errors))


if __name__ == "__main__":
    unittest.main()
