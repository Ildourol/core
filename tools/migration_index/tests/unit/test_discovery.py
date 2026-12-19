"""Unit tests for migration_index.discovery (active-root scope and hashing)."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest

_TESTS_DIR = Path(__file__).resolve().parents[1]
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))

import support  # noqa: E402

support.ensure_tool_path()
from migration_index.config import load_config  # noqa: E402
from migration_index.discovery import STREAMS, discover, inventory_arrays  # noqa: E402
from migration_index.util import sha256_text  # noqa: E402


def _cfg(repo: support.FixtureRepo):
    return load_config(repo.root, repo.config_path)


def _symlink_supported() -> bool:
    import tempfile

    try:
        with tempfile.TemporaryDirectory(prefix="mi-symlink-probe-") as tmp:
            root = Path(tmp)
            target = root / "target.txt"
            target.write_text("x", encoding="utf-8")
            link = root / "link.txt"
            os.symlink(target, link)
            return link.is_symlink()
    except (OSError, NotImplementedError):
        return False


class DiscoveryEmptyAndMissingTests(unittest.TestCase):
    def test_empty_corpus(self) -> None:
        with support.FixtureRepo(schema=False) as repo:
            result = discover(_cfg(repo))
            self.assertEqual(result.migrations, [])
            self.assertEqual(result.file_count, 0)
            self.assertEqual(result.total_bytes, 0)
            self.assertEqual(list(result.streams), ["world", "characters", "logon", "logs"])
            self.assertEqual(result.streams, {s: [] for s in STREAMS})
            self.assertEqual(result.diagnostics, [])
            self.assertEqual(result.ineligible, [])
            self.assertEqual(result.ignored, [])
            self.assertEqual(result.corpus_digest(), sha256_text(""))
            self.assertEqual(result.active_root, "sql/migrations")

    def test_missing_active_directory_is_a_diagnostic_not_a_crash(self) -> None:
        with support.FixtureRepo(schema=False, create_dirs=False) as repo:
            self.assertFalse((repo.root / "sql" / "migrations").exists())
            result = discover(_cfg(repo))
            self.assertEqual(result.file_count, 0)
            codes = [d["code"] for d in result.diagnostics]
            self.assertIn("migrations_directory_missing", codes)
            diag = next(d for d in result.diagnostics if d["code"] == "migrations_directory_missing")
            self.assertEqual(diag["severity"], "error")

    def test_non_sql_files_are_ignored_and_never_opened(self) -> None:
        with support.FixtureRepo(schema=False) as repo:
            repo.write_active_file("README.md", "not sql content")
            repo.write_active_file("script.py", "print('not sql')\n")
            with support.AuditMonitor() as monitor:
                result = discover(_cfg(repo))
            self.assertEqual(result.file_count, 0)
            reasons = {Path(item["path"]).name: item["reason"] for item in result.ignored}
            self.assertEqual(reasons.get("README.md"), "non_sql_file")
            self.assertEqual(reasons.get("script.py"), "non_sql_file")
            self.assertFalse(monitor.path_was_opened("README.md"))
            self.assertFalse(monitor.path_was_opened("script.py"))

    def test_generated_db_updates_merge_file_is_excluded_without_open(self) -> None:
        with support.FixtureRepo(schema=False) as repo:
            repo.write_active_file(
                "20260101000000_world_db_updates.sql",
                "UPDATE `creature_template` SET `level` = 1 WHERE `entry` = 1;\n",
            )
            repo.write_active_file("all_db_updates.sql", "SELECT 1;\n")
            with support.AuditMonitor() as monitor:
                result = discover(_cfg(repo))
            self.assertEqual(result.file_count, 0)
            reasons = {Path(item["path"]).name: item["reason"] for item in result.ignored}
            self.assertEqual(reasons.get("20260101000000_world_db_updates.sql"), "generated_merge_file_excluded")
            self.assertEqual(reasons.get("all_db_updates.sql"), "generated_merge_file_excluded")
            self.assertFalse(monitor.path_was_opened("db_updates.sql"))


class DiscoveryScopeTests(unittest.TestCase):
    def test_nested_dirs_and_old_migrations_are_never_traversed_or_opened(self) -> None:
        with support.FixtureRepo(schema=False) as repo:
            good = "20260101000000_world.sql"
            repo.write_migration("20260101000000", "world", "SELECT 1;")
            # Excluded layouts created only inside this disposable temp fixture.
            repo.write_file("sql/migrations/nested/20260101000001_world.sql", "SELECT 2;\n")
            repo.write_file("sql/migrations/nested/deeper/20260101000002_world.sql", "SELECT 3;\n")
            repo.write_file("sql/migrations/old_migrations/20260101000003_world.sql", "SELECT 4;\n")
            repo.write_file("sql/old_migrations/20260101000004_world.sql", "SELECT 5;\n")
            repo.write_file("sql/migrations/archive/20260101000005_world.sql", "SELECT 6;\n")
            with support.AuditMonitor() as monitor:
                result = discover(_cfg(repo))
            self.assertEqual([m.filename for m in result.migrations], [good])
            self.assertEqual(result.file_count, 1)
            ignored_reasons = {
                Path(item["path"]).name if item["path"].endswith(".sql") else item["path"]: item["reason"]
                for item in result.ignored
            }
            self.assertIn("directory_not_traversed", ignored_reasons.values())
            self.assertFalse(monitor.any_touched("old_migrations"), monitor.events)
            self.assertFalse(monitor.any_touched("nested"), monitor.events)
            self.assertFalse(monitor.any_touched("archive"), monitor.events)
            self.assertFalse(monitor.path_was_opened("20260101000001_world.sql"))
            self.assertFalse(monitor.path_was_opened("20260101000005_world.sql"))
            # Only the active root itself is scanned.
            self.assertTrue(monitor.path_was_scanned("sql/migrations"))
            codes = [d["code"] for d in result.diagnostics]
            self.assertIn("excluded_directory_present", codes)

    def test_old_migrations_sibling_outside_active_root_untouched(self) -> None:
        with support.FixtureRepo(schema=False) as repo:
            repo.write_migration("20260101000000", "world", "SELECT 1;")
            repo.write_file("sql/old_migrations/20260101000001_world.sql", "SELECT 2;\n")
            repo.write_file("sql/migrations_old/20260101000002_world.sql", "SELECT 3;\n")
            with support.AuditMonitor() as monitor:
                result = discover(_cfg(repo))
            self.assertEqual(result.file_count, 1)
            self.assertFalse(monitor.any_touched("old_migrations"))
            self.assertFalse(monitor.any_touched("migrations_old"))

    @unittest.skipUnless(_symlink_supported(), "platform cannot create symlinks")
    def test_symlink_file_is_rejected_without_reading_target(self) -> None:
        with support.FixtureRepo(schema=False) as repo:
            target = repo.root / "outside_target.sql"
            target.write_text("SELECT 'secret';\n", encoding="utf-8")
            link = repo.migrations_dir / "20260101000000_world.sql"
            os.symlink(target, link)
            with support.AuditMonitor() as monitor:
                result = discover(_cfg(repo))
            self.assertEqual(result.file_count, 0)
            reasons = {Path(item["path"]).name: item for item in result.ineligible}
            self.assertIn("20260101000000_world.sql", reasons)
            self.assertEqual(reasons["20260101000000_world.sql"]["reason"], "symlink_rejected")
            self.assertFalse(monitor.path_was_opened("outside_target.sql"), monitor.opened)
            self.assertFalse(monitor.path_was_opened("20260101000000_world.sql"), monitor.opened)
            self.assertFalse(monitor.any_touched("outside_target.sql"), monitor.events)
            codes = [d["code"] for d in result.diagnostics]
            self.assertIn("symlink_rejected", codes)

    @unittest.skipUnless(_symlink_supported(), "platform cannot create symlinks")
    def test_symlink_directory_is_rejected_without_traversal(self) -> None:
        with support.FixtureRepo(schema=False) as repo:
            outside = repo.root / "outside_dir"
            outside.mkdir()
            (outside / "20260101000000_world.sql").write_text("SELECT 1;\n", encoding="utf-8")
            link = repo.migrations_dir / "linked_dir"
            os.symlink(outside, link, target_is_directory=True)
            with support.AuditMonitor() as monitor:
                result = discover(_cfg(repo))
            self.assertEqual(result.file_count, 0)
            self.assertFalse(monitor.any_touched("linked_dir"))
            self.assertFalse(monitor.any_touched("outside_dir"))
            self.assertFalse(monitor.path_was_opened("20260101000000_world.sql"))
            reasons = {item.get("reason") for item in result.ignored}
            self.assertIn("symlink", reasons)

    def test_non_sql_symlink_ignored_if_supported(self) -> None:
        if not _symlink_supported():
            self.skipTest("platform cannot create symlinks")
        with support.FixtureRepo(schema=False) as repo:
            target = repo.root / "target.txt"
            target.write_text("x", encoding="utf-8")
            link = repo.migrations_dir / "link.txt"
            os.symlink(target, link)
            with support.AuditMonitor() as monitor:
                result = discover(_cfg(repo))
            self.assertEqual(result.file_count, 0)
            self.assertFalse(monitor.path_was_opened("target.txt"))
            self.assertIn("symlink", {item.get("reason") for item in result.ignored})


class DiscoveryEligibilityAndNamingTests(unittest.TestCase):
    def test_runner_ineligible_files_are_reported_and_not_opened(self) -> None:
        # One variant per fresh fixture: Windows/macOS filesystems are
        # case-insensitive, so case-variant probe names must not collide.
        names = [
            "bad.sql",
            "20260101000000_world.sql.bak",
            "20260101000000_WORLD.sql",
            "20260101000000_World.sql",
            "20260101000000_world.SQL",
            "20260101000000_other.sql",
        ]
        for name in names:
            with self.subTest(name=name), support.FixtureRepo(schema=False) as repo:
                repo.write_active_file(name, "SELECT 'never opened';\n")
                with support.AuditMonitor() as monitor:
                    result = discover(_cfg(repo))
                self.assertEqual(result.file_count, 0)
                if name.endswith(".sql.bak"):
                    # Not ending in .sql at all: ignored as a non-SQL file.
                    self.assertEqual(result.ineligible, [])
                    self.assertIn("non_sql_file", {item["reason"] for item in result.ignored})
                else:
                    ineligible_names = {Path(item["path"]).name for item in result.ineligible}
                    self.assertEqual(ineligible_names, {name})
                    for item in result.ineligible:
                        self.assertEqual(item["reason"], "runner_ineligible_filename")
                    diags = [d for d in result.diagnostics if d["code"] == "runner_ineligible_sql"]
                    self.assertEqual(len(diags), 1)
                    self.assertEqual(diags[0]["severity"], "warning")
                self.assertFalse(monitor.path_was_opened(name), (name, monitor.opened))

    def test_non_14_digit_id_flagged_but_still_runner_included(self) -> None:
        with support.FixtureRepo(schema=False) as repo:
            repo.write_migration("abc123", "world", "SELECT 1;")
            repo.write_migration("2026010100000", "world", "SELECT 2;")  # 13 digits
            result = discover(_cfg(repo))
            self.assertEqual(result.file_count, 2)
            by_name = {m.filename: m for m in result.migrations}
            short = by_name["2026010100000_world.sql"]
            self.assertFalse(short.strict_filename)
            self.assertIn("nonstandard_migration_id", short.flags)
            self.assertEqual(short.migration_id, "2026010100000_world")
            irregular = by_name["abc123_world.sql"]
            self.assertFalse(irregular.strict_filename)
            self.assertIn("nonstandard_migration_id", irregular.flags)
            diags = [d for d in result.diagnostics if d["code"] == "nonstandard_migration_id"]
            self.assertEqual(len(diags), 2)
            self.assertTrue(all(d["severity"] == "warning" for d in diags))
            self.assertEqual(inventory_arrays(result)["WORLD"], ["2026010100000", "abc123"])

    def test_standard_14_digit_id_has_no_flags_and_strict_true(self) -> None:
        with support.FixtureRepo(schema=False) as repo:
            repo.write_migration("20260101000000", "world", "SELECT 1;")
            result = discover(_cfg(repo))
            migration = result.migrations[0]
            self.assertTrue(migration.strict_filename)
            self.assertEqual(migration.flags, ())
            self.assertEqual(migration.migration_id, "20260101000000_world")
            self.assertEqual(migration.database, "world")
            self.assertEqual(migration.stream, "world")
            self.assertEqual(migration.relpath, "sql/migrations/20260101000000_world.sql")

    def test_hash_and_byte_count_exact(self) -> None:
        with support.FixtureRepo(schema=False) as repo:
            payloads = {
                "20260101000001_world.sql": b"\xef\xbb\xbfSELECT 1;\r\n",
                "20260101000002_characters.sql": b"SELECT 2;\n",
            }
            for name, payload in payloads.items():
                repo.write_active_file(name, payload)
            result = discover(_cfg(repo))
            by_name = {m.filename: m for m in result.migrations}
            for name, payload in payloads.items():
                migration = by_name[name]
                self.assertEqual(migration.sha256, support.sha256_bytes(payload))
                self.assertEqual(migration.bytes, len(payload))
                self.assertEqual(Path(migration.path).read_bytes(), payload)
            self.assertEqual(result.total_bytes, sum(len(p) for p in payloads.values()))

    def test_case_variants_and_malformed_fixture_copy(self) -> None:
        with support.FixtureRepo(schema=False) as repo:
            repo.write_active_file("20261001000002_WORLD.sql", "-- uppercase stream\nSELECT 1;\n")
            repo.write_active_file("20261001000001_world.sql", "-- non-utf8 fixture\nSELECT 1;\n")
            result = discover(_cfg(repo))
            self.assertEqual(result.file_count, 1)
            self.assertEqual(result.migrations[0].filename, "20261001000001_world.sql")
            self.assertEqual(
                [Path(item["path"]).name for item in result.ineligible],
                ["20261001000002_WORLD.sql"],
            )


class DiscoveryOrderingTests(unittest.TestCase):
    def test_stream_order_and_order_index_stable_per_stream(self) -> None:
        with support.FixtureRepo(schema=False) as repo:
            files = [
                ("20260101000003_world.sql", "world", "3"),
                ("20260101000001_characters.sql", "characters", "c1"),
                ("20260101000002_world.sql", "world", "2"),
                ("20260101000002_logon.sql", "logon", "l2"),
                ("20260101000001_world.sql", "world", "1"),
                ("20260101000001_logon.sql", "logon", "l1"),
                ("20260101000001_logs.sql", "logs", "g1"),
                ("20260101000001_characters.sql", "characters", "c1b"),
            ]
            for name, _stream, _content in files:
                repo.write_active_file(name, f"SELECT '{name}';\n")
            result = discover(_cfg(repo))
            self.assertEqual([m.stream for m in result.migrations], [s for s in STREAMS for _ in result.streams[s]])
            self.assertEqual(
                [m.filename for m in result.streams["world"]],
                ["20260101000001_world.sql", "20260101000002_world.sql", "20260101000003_world.sql"],
            )
            self.assertEqual(
                [m.filename for m in result.streams["characters"]],
                ["20260101000001_characters.sql"],
            )
            self.assertEqual(
                [m.filename for m in result.streams["logon"]],
                ["20260101000001_logon.sql", "20260101000002_logon.sql"],
            )
            self.assertEqual([m.filename for m in result.streams["logs"]], ["20260101000001_logs.sql"])
            for stream, items in result.streams.items():
                self.assertEqual([m.order_index for m in items], list(range(1, len(items) + 1)), stream)
            # Flat list is stream order then order_index.
            expected_flat = []
            for stream in STREAMS:
                expected_flat.extend(m.filename for m in result.streams[stream])
            self.assertEqual([m.filename for m in result.migrations], expected_flat)
            # Deterministic on a second run.
            second = discover(_cfg(repo))
            self.assertEqual(
                [(m.filename, m.order_index, m.sha256) for m in result.migrations],
                [(m.filename, m.order_index, m.sha256) for m in second.migrations],
            )
            self.assertEqual(result.corpus_digest(), second.corpus_digest())

    def test_duplicate_native_id_across_streams_reported_as_info(self) -> None:
        with support.FixtureRepo(schema=False) as repo:
            repo.write_migration("20260101000000", "world", "SELECT 1;")
            repo.write_migration("20260101000000", "characters", "SELECT 2;")
            result = discover(_cfg(repo))
            self.assertEqual(result.file_count, 2)
            ids = {m.migration_id for m in result.migrations}
            self.assertEqual(ids, {"20260101000000_world", "20260101000000_characters"})
            dupes = [d for d in result.diagnostics if d["code"] == "duplicate_id_across_streams"]
            self.assertEqual(len(dupes), 1)
            self.assertEqual(dupes[0]["severity"], "info")
            self.assertIn("characters", dupes[0]["message"])
            self.assertIn("world", dupes[0]["message"])

    def test_corpus_digest_changes_with_path_or_bytes(self) -> None:
        with support.FixtureRepo(schema=False) as repo:
            repo.write_migration("20260101000001", "world", "SELECT 1;")
            first = discover(_cfg(repo)).corpus_digest()
            repo.write_migration("20260101000001", "world", "SELECT 2;")
            second = discover(_cfg(repo)).corpus_digest()
            self.assertNotEqual(first, second)
            repo.write_migration("20260101000000", "world", "SELECT 2;")
            third = discover(_cfg(repo)).corpus_digest()
            self.assertNotEqual(second, third)

    def test_inventory_arrays_shape(self) -> None:
        with support.FixtureRepo(schema=False) as repo:
            repo.write_migration("20260101000001", "world", "SELECT 1;")
            repo.write_migration("20260101000001", "characters", "SELECT 2;")
            repo.write_migration("20260101000001", "logon", "SELECT 3;")
            repo.write_migration("20260101000001", "logs", "SELECT 4;")
            arrays = inventory_arrays(discover(_cfg(repo)))
            self.assertEqual(set(arrays), {"CHARACTERS", "WORLD", "LOGON", "LOGS"})
            for stream_key in arrays:
                self.assertEqual(arrays[stream_key], ["20260101000001"])


if __name__ == "__main__":
    unittest.main()
