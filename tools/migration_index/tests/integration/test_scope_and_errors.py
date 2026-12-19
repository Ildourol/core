"""Scope, exit-code, coverage-empty/incomplete and pagination integration tests."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import unittest

_INTEGRATION_DIR = Path(__file__).resolve().parent
_TESTS_DIR = _INTEGRATION_DIR.parent
for _p in (_TESTS_DIR, _INTEGRATION_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import support  # noqa: E402
import common  # noqa: E402
from common import IntegrationCase, numbers_for_keys, read_json, read_jsonl  # noqa: E402

PIPELINE_READY = common.pipeline_ready()
CLI_READY = common.cli_ready()
CLI_TESTS_READY = PIPELINE_READY and CLI_READY


def _symlink_works() -> bool:
    import tempfile

    try:
        with tempfile.TemporaryDirectory(prefix="mi-sym-probe-") as tmp:
            root = Path(tmp)
            target = root / "t.txt"
            target.write_text("x", encoding="utf-8")
            link = root / "l.txt"
            os.symlink(target, link)
            return link.is_symlink()
    except (OSError, NotImplementedError):
        return False


def _record_list(data):
    """Find the first list of record dicts in a CLI JSON envelope."""
    for mapping in support.iter_dicts(data):
        for value in mapping.values():
            if isinstance(value, list) and value and all(isinstance(item, dict) for item in value):
                if any(
                    any(k in item for k in ("path", "migration_id", "id", "filename", "file"))
                    for item in value
                ):
                    return value
    return None


@unittest.skipUnless(PIPELINE_READY, "pipeline modules not available yet")
class ExcludedScopePipelineTests(IntegrationCase):
    def test_full_pipeline_never_opens_excluded_directories_or_sentinels(self) -> None:
        with support.FixtureRepo(schema=True) as repo:
            sentinel = (support.FIXTURES_DIR / "scope_excluded" / "old_migration_sentinel.sql").read_text(
                encoding="utf-8"
            )
            repo.write_migration("20260101000000", "world", "-- SYNTHETIC FIXTURE active file.\nSELECT 1;")
            # Excluded layouts exist only in this temp fixture directory.
            repo.write_file("sql/migrations/old_migrations/20990101000001_world.sql", sentinel)
            repo.write_file("sql/migrations/archive/20990101000002_world.sql", sentinel)
            repo.write_file("sql/migrations/nested/deeper/20990101000003_world.sql", sentinel)
            repo.write_file("sql/old_migrations/20990101000004_world.sql", sentinel)
            repo.write_file("sql/unrelated_root.sql", sentinel)
            repo.write_file("sql/migrations/bad.sql", sentinel)
            symlink_created = False
            target_name = "outside_symlink_target.sql"
            if _symlink_works():
                target = repo.root / target_name
                target.write_text(sentinel, encoding="utf-8")
                try:
                    os.symlink(target, repo.migrations_dir / "20990101000005_world.sql")
                    symlink_created = True
                except OSError:
                    symlink_created = False

            from migration_index import discovery, storage  # lazy import

            cfg = repo.config()
            with support.AuditMonitor() as monitor:
                result = discovery.discover(cfg)
                manifest = storage.build_index(cfg, write_sqlite=False)
                check = storage.check_index(cfg)
            self.assertNotEqual(check.get("ok"), False, check)
            self.assertEqual(manifest["counts"]["files"], 2)  # schema setup + active fixture
            self.assertEqual(result.file_count, 2)
            filenames = {p.name for p in repo.active_sql_paths()}
            indexed_paths = {m["path"] for m in self.migrations_rows(repo)}
            for excluded_name in (
                "20990101000001_world.sql",
                "20990101000002_world.sql",
                "20990101000003_world.sql",
                "20990101000004_world.sql",
                "20990101000005_world.sql",
                "unrelated_root.sql",
                "bad.sql",
            ):
                self.assertFalse(any(excluded_name in path for path in indexed_paths), excluded_name)
            self.assertEqual(len(indexed_paths), 2)
            self.assertTrue(filenames)
            self.assertFalse(monitor.any_touched("old_migrations"), monitor.events)
            self.assertFalse(monitor.any_touched("archive"), monitor.events)
            self.assertFalse(monitor.any_touched("nested"), monitor.events)
            self.assertFalse(monitor.any_touched("unrelated_root.sql"), monitor.events)
            self.assertFalse(monitor.any_touched("bad.sql"), monitor.events)
            if symlink_created:
                self.assertFalse(monitor.any_touched(target_name), monitor.events)
                self.assertFalse(monitor.any_touched("20990101000005_world.sql"), monitor.events)
            # Only active migration files were ever opened; excluded content untouched.
            self.assertTrue(monitor.opened)


@unittest.skipUnless(CLI_TESTS_READY, "CLI/storage/pipeline modules not available yet")
class ExitCodeTests(IntegrationCase):
    def _empty_fixture_with_one_file(self) -> support.FixtureRepo:
        repo = support.FixtureRepo(schema=False)
        self.addCleanup(repo.close)
        repo.write_migration("20260101000000", "world", "SELECT 1;")
        return repo

    def test_missing_index_unknown_id_and_invalid_config_exit_codes(self) -> None:
        repo = self._empty_fixture_with_one_file()
        self.cli_fail(repo, "stats", expected_rc=3)
        self.cli_fail(repo, "check", expected_rc=(1, 3))
        self.build(repo)
        self.cli_fail(repo, "explain", "--operation", "op_does_not_exist", expected_rc=2)
        self.cli_fail(repo, "plan", "show", "plan_does_not_exist", expected_rc=2)
        # Invalid TOML config exits 2 (argument/config error), not a traceback.
        repo.config_path.write_text("this is not [valid toml\n", encoding="utf-8", newline="\n")
        self.cli_fail(repo, "stats", expected_rc=2)

    def test_fixture_mode_refused_in_git_checkout_exit_2(self) -> None:
        repo = support.FixtureRepo(schema=False)
        self.addCleanup(repo.close)
        repo.write_migration("20260101000000", "world", "SELECT 1;")
        (repo.root / ".git").mkdir()
        self.cli_fail(repo, "build", expected_rc=2)

    def test_stale_check_exits_1_and_never_writes(self) -> None:
        repo = self._empty_fixture_with_one_file()
        self.build(repo)
        target = repo.migrations_dir / "20260101000000_world.sql"
        target.write_text(
            target.read_text(encoding="utf-8") + "-- synthetic external edit\n",
            encoding="utf-8",
            newline="\n",
        )
        generated_before = self.snapshot_tree(repo.generated_dir)
        state_before = self.snapshot_tree(repo.state_dir)
        history_before = self.snapshot_tree(repo.history_dir)
        self.cli_fail(repo, "check", expected_rc=1)
        self.assertEqual(self.snapshot_tree(repo.generated_dir), generated_before)
        self.assertEqual(self.snapshot_tree(repo.state_dir), state_before)
        self.assertEqual(self.snapshot_tree(repo.history_dir), history_before)

    def test_verification_unavailable_infrastructure_exit_5(self) -> None:
        repo = self._empty_fixture_with_one_file()
        self.build(repo)
        profile = repo.root / "tools" / "migration_index" / "missing_client_profile.json"
        profile.write_text(
            json.dumps(
                {
                    "kind": "mariadb-disposable",
                    "disposable": True,
                    "host": "127.0.0.1",
                    "port": 3306,
                    "user": "fixture",
                    "password_env": "MI_FIXTURE_PASSWORD",
                    "database_prefix": "mi_verify_",
                    "client": "definitely-nonexistent-mariadb-client-xyz",
                },
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
        env = {"MI_FIXTURE_PASSWORD": "fixture-not-real-secret"}
        proc, data = support.run_cli_json(
            repo.root,
            ["verify", "--profile", str(profile)],
            env=env,
        )
        self.assertEqual(
            proc.returncode,
            5,
            f"missing verification infrastructure must exit 5: stdout={proc.stdout!r} stderr={proc.stderr!r}",
        )
        # No verified evidence may be written for unavailable infrastructure.
        verifications = repo.state_dir / "verifications"
        if verifications.is_dir():
            for evidence_file in verifications.rglob("*.json"):
                evidence = json.loads(evidence_file.read_text(encoding="utf-8"))
                self.assertFalse(
                    evidence.get("verified") is True and evidence.get("runtime_verified") is True,
                    f"unexpected verified evidence: {evidence_file}",
                )

    def test_malformed_raw_inputs_handled_as_bytes_without_dropping_valid_file(self) -> None:
        with support.FixtureRepo(schema=False) as repo:
            malformed_dir = support.FIXTURES_DIR / "malformed"
            # Valid native filename with invalid UTF-8 bytes must stay indexed byte-exact.
            non_utf8 = (malformed_dir / "20261001000001_world.sql").read_bytes()
            repo.write_active_file("20261001000001_world.sql", non_utf8)
            # Runner-ineligible / malformed names are reported, not parsed.
            repo.write_active_file("bad_name.sql", "SELECT 1;\n")
            repo.write_active_file("non14_world.sql", "SELECT 2;\n")
            self.build(repo)
            manifest = self.manifest(repo)
            self.assertEqual(manifest["counts"]["files"], 2)  # non-UTF8 valid file + non14 runner-included
            rows = {m["path"]: m for m in self.migrations_rows(repo)}
            target = rows["sql/migrations/20261001000001_world.sql"]
            self.assertEqual(target["bytes"], len(non_utf8))
            self.assertEqual(target["sha256"], support.sha256_bytes(non_utf8))
            self.assertIn("sql/migrations/non14_world.sql", rows)
            scope = manifest.get("scope") or {}
            ineligible_paths = {item.get("path") for item in scope.get("ineligible") or []}
            self.assertIn("sql/migrations/bad_name.sql", ineligible_paths)
            stats = self.cli_json(repo, "stats")
            self.assertEqual(stats["data"]["counts"]["files"], 2)

    def test_cli_entrypoint_module_invocation_and_human_output(self) -> None:
        repo = self._empty_fixture_with_one_file()
        self.build(repo)
        # Human output (no --json) exits 0 and is nonempty.
        proc = support.run_cli(["stats"], repo_root=repo.root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(proc.stdout.strip() or proc.stderr.strip())
        # python -B -m migration_index entrypoint works as well.
        module_proc = support.run_module(["--json", "stats"], repo.root)
        self.assertEqual(module_proc.returncode, 0, module_proc.stderr)
        parsed = json.loads(module_proc.stdout)
        self.assertEqual(parsed.get("schema_version"), 1)


@unittest.skipUnless(CLI_TESTS_READY, "pipeline/CLI modules not available yet")
class EmptyCoverageAndPaginationTests(IntegrationCase):
    def test_empty_result_vs_incomplete_coverage(self) -> None:
        with support.FixtureRepo(schema=False) as repo:
            self.build(repo)
            manifest = self.manifest(repo)
            self.assertEqual(manifest["counts"]["files"], 0)
            self.assertEqual(manifest["counts"]["bytes"], 0)
            self.assertEqual(manifest["counts"]["operations"], 0)
            empty_stats = self.cli_json(repo, "stats")
            self.assertTrue(any(v == 0 for v in numbers_for_keys(empty_stats, "file")) or numbers_for_keys(empty_stats, "file") == [])
            empty_coverage = self.cli_json(repo, "coverage")
            self.assertTrue(all(v == 0 for v in numbers_for_keys(empty_coverage, "unresolved")), empty_coverage)
            coverage_doc = read_json(repo.generated_dir / "coverage.json")
            self.assertEqual(coverage_doc.get("schema_version"), 1)
            self.assertIsInstance(coverage_doc.get("limitations"), list)
            self.assertTrue(all(v == 0 for v in numbers_for_keys(coverage_doc, "unresolved")), coverage_doc)
        with support.FixtureRepo(schema=True) as repo:
            repo.write_migration(
                "20260201000001",
                "world",
                "-- SYNTHETIC FIXTURE malformed statement forces incomplete coverage.\n"
                "FROBNICATE THE DATABASE;",
            )
            self.build(repo)
            manifest = self.manifest(repo)
            self.assertGreaterEqual(manifest["counts"]["unresolved_operations"], 1)
            incomplete_coverage = self.cli_json(repo, "coverage")
            self.assertTrue(
                any(v > 0 for v in numbers_for_keys(incomplete_coverage, "unresolved"))
                or "unresolved" in json.dumps(incomplete_coverage).lower(),
                incomplete_coverage,
            )
            # Distinguish real empty result (no migrations) from incomplete coverage.
            coverage_doc = read_json(repo.generated_dir / "coverage.json")
            self.assertTrue(any(v > 0 for v in numbers_for_keys(coverage_doc, "unresolved")), coverage_doc)

    def test_cli_list_pagination_limit_and_offset(self) -> None:
        with support.FixtureRepo("golden/correction_chain", schema=True) as repo:
            self.build(repo)
            page0 = self.cli_json(repo, "list", "--database", "world", "--limit", "2", "--offset", "0")
            page1 = self.cli_json(repo, "list", "--database", "world", "--limit", "2", "--offset", "1")
            items0 = _record_list(page0)
            items1 = _record_list(page1)
            self.assertIsNotNone(items0, f"list output has no record list: {page0!r}")
            self.assertIsNotNone(items1, f"list output has no record list: {page1!r}")
            self.assertLessEqual(len(items0), 2)
            self.assertLessEqual(len(items1), 2)
            self.assertGreaterEqual(len(items0), 1)
            self.assertNotEqual(json.dumps(items0, sort_keys=True), json.dumps(items1, sort_keys=True))
            # Offset 1 should be a strict shift of the first page when enough rows exist.
            self.assertEqual(json.dumps(items0[1:], sort_keys=True), json.dumps(items1[:1], sort_keys=True))
            self.cli_fail(repo, "list", "--database", "world", "--limit", "0", expected_rc=2)


if __name__ == "__main__":
    unittest.main()
