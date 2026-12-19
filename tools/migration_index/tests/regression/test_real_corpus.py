"""Read-only regression tests against the real checkout's active corpus.

Nothing in this module writes to ``sql/migrations`` or any SQL tree.  Excluded
directories (``sql/old_migrations`` etc.) are never listed, entered or opened:
only direct children of ``sql/migrations`` are scanned and read.  The full
build test is skipped when ``MI_SKIP_SLOW`` is set in the environment.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import unittest

_REGRESSION_DIR = Path(__file__).resolve().parent
_TESTS_DIR = _REGRESSION_DIR.parent
_INTEGRATION_DIR = _TESTS_DIR / "integration"
for _p in (_TESTS_DIR, _INTEGRATION_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import support  # noqa: E402
import common  # noqa: E402
from common import numbers_for_keys, read_json, read_jsonl  # noqa: E402

REAL_REPO = support.REAL_REPO_ROOT
REAL_MIGRATIONS = REAL_REPO / "sql" / "migrations"
HEADER_PATH = REAL_REPO / "src" / "shared" / "migrations_list.h"

# Observed real-corpus snapshot at the time these tests were written; tests
# also recompute these values from disk and assert discovery matches.
OBSERVED_FILES = 1294
OBSERVED_BYTES = 61706075
OBSERVED_STREAMS = {"world": 1254, "characters": 22, "logon": 11, "logs": 7}


def _active_entries() -> list[os.DirEntry[str]]:
    with os.scandir(REAL_MIGRATIONS) as iterator:
        return sorted(iterator, key=lambda e: e.name)


def _disk_counts() -> tuple[int, int, dict[str, int]]:
    entries = _active_entries()
    sql_files = [
        e
        for e in entries
        if e.is_file(follow_symlinks=False)
        and e.name.endswith(".sql")
        and not e.name.endswith("_db_updates.sql")
    ]
    total_bytes = sum(e.stat(follow_symlinks=False).st_size for e in sql_files)
    streams = {"world": 0, "characters": 0, "logon": 0, "logs": 0}
    pattern = re.compile(r"_(world|characters|logon|logs)\.sql$")
    for entry in sql_files:
        match = pattern.search(entry.name)
        if match:
            streams[match.group(1)] += 1
    return len(sql_files), total_bytes, streams


def _readonly_snapshot() -> tuple[dict[str, tuple[int, int]], str | None]:
    """Top-level active file metadata (size, mtime_ns) + git status for sql/."""
    files: dict[str, tuple[int, int]] = {}
    for entry in _active_entries():
        if entry.is_file(follow_symlinks=False):
            stat = entry.stat(follow_symlinks=False)
            files[entry.name] = (stat.st_size, stat.st_mtime_ns)
    status = None
    try:
        proc = subprocess.run(
            ["git", "status", "--porcelain", "--", "sql/migrations", "sql/old_migrations"],
            cwd=str(REAL_REPO),
            capture_output=True,
            text=True,
            timeout=60,
        )
        if proc.returncode == 0:
            status = proc.stdout
    except (OSError, subprocess.SubprocessError):
        status = None
    return files, status


_SNAPSHOT_START = _readonly_snapshot()


def tearDownModule() -> None:
    after = _readonly_snapshot()
    if after != _SNAPSHOT_START:
        raise AssertionError(
            "real repository SQL tree changed during regression tests: "
            f"before_files={len(_SNAPSHOT_START[0])} after_files={len(after[0])} "
            f"status_before={_SNAPSHOT_START[1]!r} status_after={after[1]!r}"
        )


class RealCorpusDiscoveryTests(unittest.TestCase):
    maxDiff = None

    def test_discover_counts_match_disk_and_observed_snapshot(self) -> None:
        disk_count, disk_bytes, disk_streams = _disk_counts()
        self.assertEqual(disk_count, OBSERVED_FILES)
        self.assertEqual(disk_bytes, OBSERVED_BYTES)
        self.assertEqual(disk_streams, OBSERVED_STREAMS)
        from migration_index.config import load_config  # lazy import
        from migration_index.discovery import discover

        cfg = load_config(repo_root=REAL_REPO)
        started = time.perf_counter()
        result = discover(cfg)
        elapsed = time.perf_counter() - started
        self.assertEqual(result.active_root, "sql/migrations")
        self.assertEqual(result.file_count, disk_count, f"discover elapsed {elapsed:.3f}s")
        self.assertEqual(result.total_bytes, disk_bytes)
        observed_streams = {stream: len(items) for stream, items in result.streams.items()}
        self.assertEqual(observed_streams, disk_streams)
        self.assertEqual(observed_streams, {"world": 1254, "characters": 22, "logon": 11, "logs": 7})
        # Every top-level runner-eligible file is present exactly once with the
        # stream listed by its filename; no ineligible files exist today.
        self.assertEqual(result.ineligible, [])
        for stream in ("world", "characters", "logon", "logs"):
            items = result.streams[stream]
            self.assertEqual([m.order_index for m in items], list(range(1, len(items) + 1)))
            for migration in items:
                self.assertEqual(migration.relpath, f"sql/migrations/{migration.filename}")
                self.assertEqual(migration.stream, stream)
                self.assertEqual(migration.database, stream)
                self.assertTrue(migration.strict_filename)
        # All active names are unique within each stream.
        for stream, items in result.streams.items():
            filenames = [m.filename for m in items]
            self.assertEqual(len(filenames), len(set(filenames)), stream)
        print(f"[real-corpus] discover {result.file_count} files / {result.total_bytes} bytes in {elapsed:.3f}s")

    def test_discover_never_touches_excluded_or_nested_directories(self) -> None:
        from migration_index.config import load_config
        from migration_index.discovery import discover

        cfg = load_config(repo_root=REAL_REPO)
        with support.AuditMonitor() as monitor:
            result = discover(cfg)
        self.assertEqual(result.file_count, OBSERVED_FILES)
        # No event may reference excluded/sibling trees.
        for forbidden in (
            "old_migrations",
            "migrations_old",
            "sql/custom",
            "sql/turtle",
            "sql/translations",
        ):
            self.assertFalse(monitor.any_touched(forbidden), f"discover touched {forbidden}: {monitor.events[:5]}")
        # Every opened path must be an active top-level file we discovered.
        discovered_paths = {
            str(Path(m.path).resolve()).replace("\\", "/").lower() for m in result.migrations
        }
        for opened in monitor.opened:
            resolved = str(Path(opened).resolve()).replace("\\", "/").lower()
            self.assertIn(resolved, discovered_paths, f"discover opened unexpected path: {opened}")
        # Every scanned directory must be the active migrations root itself.
        active_root = str(REAL_MIGRATIONS.resolve()).replace("\\", "/").lower()
        for scanned in monitor.scanned:
            resolved = str(Path(scanned).resolve()).replace("\\", "/").lower()
            self.assertEqual(resolved, active_root, f"discover scanned unexpected directory: {scanned}")


class NativeRunnerInventoryTests(unittest.TestCase):
    def test_native_migrations_list_header_exists_and_matches_discovery(self) -> None:
        if not HEADER_PATH.is_file():
            self.skipTest(f"native runner header unavailable: {HEADER_PATH}")
        try:
            text = HEADER_PATH.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            self.skipTest(f"native runner header unreadable: {exc}")
        arrays: dict[str, list[str]] = {}
        for name in ("CHARACTERS", "WORLD", "LOGON", "LOGS"):
            match = re.search(
                rf"static\s+const\s+char\s*\*MIGRATIONS_{name}\[\]\s*=\s*\{{(.*?)\}};",
                text,
                re.DOTALL,
            )
            self.assertIsNotNone(match, f"MIGRATIONS_{name} array missing from {HEADER_PATH}")
            arrays[name] = re.findall(r'"([^"]+)"', match.group(1))
            self.assertTrue(arrays[name], f"MIGRATIONS_{name} is empty")
        from migration_index.config import load_config
        from migration_index.discovery import discover, inventory_arrays
        from migration_index.ordering import check_runner_inventory

        result = discover(load_config(repo_root=REAL_REPO))
        disk_arrays = inventory_arrays(result)
        self.assertEqual(disk_arrays, arrays)
        self.assertEqual(check_runner_inventory(result, arrays), [])
        self.assertEqual(len(arrays["WORLD"]), OBSERVED_STREAMS["world"])
        self.assertEqual(len(arrays["CHARACTERS"]), OBSERVED_STREAMS["characters"])
        self.assertEqual(len(arrays["LOGON"]), OBSERVED_STREAMS["logon"])
        self.assertEqual(len(arrays["LOGS"]), OBSERVED_STREAMS["logs"])
        # Confirm the generated header is git-ignored (ignored file exists).
        try:
            proc = subprocess.run(
                ["git", "check-ignore", "-q", "src/shared/migrations_list.h"],
                cwd=str(REAL_REPO),
                capture_output=True,
                text=True,
                timeout=30,
            )
            if proc.returncode in (0, 1):
                self.assertEqual(proc.returncode, 0, "migrations_list.h should be git-ignored")
        except (OSError, subprocess.SubprocessError):
            pass


class RealCorpusExcludedAuditTests(unittest.TestCase):
    def test_old_migrations_never_opened_by_discovery_audit_hook(self) -> None:
        from migration_index.config import load_config
        from migration_index.discovery import discover

        cfg = load_config(repo_root=REAL_REPO)
        with support.AuditMonitor() as monitor:
            result = discover(cfg)
        self.assertEqual(result.file_count, OBSERVED_FILES)
        self.assertFalse(monitor.any_touched("old_migrations"))
        self.assertFalse(monitor.any_touched("archive"))


class RealCorpusRepresentativeParserTests(unittest.TestCase):
    def _representative_files(self, discovered) -> dict[str, str]:
        """Locate real representative files without touching excluded trees."""
        by_name = {m.filename: m for m in discovered.migrations}
        selected: dict[str, str] = {}

        # Legacy DECLARE v wrapper variant (earliest world migration).
        world_files = [m.filename for m in discovered.streams["world"]]
        selected["legacy_wrapper"] = world_files[0]
        # IF NOT EXISTS wrapper variant (known real file, fall back to any file
        # whose contents contain IF NOT EXISTS).
        candidate_if_not_exists = "20261219010400_world.sql"
        if candidate_if_not_exists in by_name:
            selected["if_not_exists_wrapper"] = candidate_if_not_exists
        # Dynamic SQL PREPARE/EXECUTE file (known real characters migration).
        if "20261218090000_characters.sql" in by_name:
            selected["dynamic_sql"] = "20261218090000_characters.sql"
        # ALTER/DDL file (known real logon migration).
        if "20260426145511_logon.sql" in by_name:
            selected["alter_ddl"] = "20260426145511_logon.sql"
        # Known recent world migration with INSERT ... SELECT.
        if "20261219010400_world.sql" in by_name:
            selected["recent_world_insert_select"] = "20261219010400_world.sql"

        # SET @variable file: scan only small active top-level files until found.
        entries = _active_entries()
        for entry in entries:
            if not entry.is_file(follow_symlinks=False) or not entry.name.endswith(".sql"):
                continue
            try:
                size = entry.stat(follow_symlinks=False).st_size
            except OSError:
                continue
            if size > 200_000:
                continue
            try:
                raw = Path(entry.path).read_bytes()
            except OSError:
                continue
            if b"SET @" in raw and b"PREPARE" not in raw:
                selected["set_variable"] = entry.name
                break
        # Fallback for wrapper variant if the known file is absent.
        for key in list(selected):
            if selected[key] not in by_name:
                selected.pop(key)
        return selected

    def test_representative_real_files_parse_without_dropping_operations(self) -> None:
        if not support.module_available("migration_index.parser"):
            self.skipTest("parser module not available yet")
        from migration_index.config import load_config
        from migration_index.discovery import discover
        from migration_index import parser as parser_mod  # lazy import
        from migration_index.sqlsplit import split_native

        cfg = load_config(repo_root=REAL_REPO)
        discovered = discover(cfg)
        by_name = {m.filename: m for m in discovered.migrations}
        selected = self._representative_files(discovered)
        self.assertTrue(selected, "no representative files selected")
        for label, filename in selected.items():
            with self.subTest(role=label, file=filename):
                migration = by_name[filename]
                started = time.perf_counter()
                parsed = parser_mod.parse_migration(migration, cfg, None)
                elapsed = time.perf_counter() - started
                mig_meta = parsed.get("migration") or {}
                ops = parsed.get("operations") or []
                for key in (
                    "guard_form",
                    "ledger_ids",
                    "markers",
                    "encoding",
                    "has_bom",
                    "line_ending",
                    "statement_count",
                    "inner_statement_count",
                    "operation_count",
                    "effective_operation_count",
                    "unresolved_count",
                    "parse_status",
                    "diagnostics",
                ):
                    self.assertIn(key, mig_meta, f"migration metadata missing {key} for {filename}")
                text = Path(migration.path).read_text(encoding="utf-8-sig")
                native_statements = split_native(text)
                self.assertEqual(mig_meta.get("statement_count"), len(native_statements))
                self.assertTrue(ops, f"no operations parsed for {filename}")
                self.assertEqual(mig_meta.get("operation_count"), len(ops))
                self.assertEqual(
                    mig_meta.get("effective_operation_count"),
                    sum(1 for op in ops if op.get("effective") is True),
                )
                self.assertEqual(
                    mig_meta.get("unresolved_count"),
                    sum(1 for op in ops if op.get("parse_status") == "unresolved"),
                )
                ordinals = {op.get("statement_ordinal") for op in ops}
                self.assertEqual(
                    ordinals,
                    set(range(1, len(native_statements) + 1)),
                    f"native statements dropped/accounted incorrectly for {filename}: {sorted(ordinals)}",
                )
                for op in ops:
                    self.assertEqual(op.get("migration_id"), migration.migration_id)
                    self.assertEqual(op.get("path"), migration.relpath)
                    self.assertIn("source", op)
                    self.assertIn("parse_status", op)
                self.assertTrue(mig_meta.get("guard_form"))
                effective_ops = [op for op in ops if op.get("effective") is True]
                self.assertTrue(effective_ops, f"no effective body operation parsed for {filename}: {mig_meta!r}")
                if label == "dynamic_sql":
                    kinds = {op.get("kind") for op in ops}
                    self.assertTrue({"prepare", "execute"} & kinds or "set_variable" in kinds, kinds)
                    self.assertIn("20261218090000", json.dumps(mig_meta.get("ledger_ids") or []) + json.dumps(parsed))
                if label in ("legacy_wrapper", "if_not_exists_wrapper", "recent_world_insert_select"):
                    kinds = {op.get("kind") for op in effective_ops}
                    self.assertTrue(kinds & {"insert", "insert_select", "update", "replace", "delete"}, kinds)
                if label == "alter_ddl":
                    kinds = {op.get("kind") for op in ops}
                    self.assertIn("alter_table", kinds, kinds)
                print(
                    f"[real-corpus] parser {label} {filename}: statements={len(native_statements)} "
                    f"operations={len(ops)} in {elapsed:.3f}s"
                )


@unittest.skipUnless(common.pipeline_ready(), "full pipeline modules not available yet")
class RealCorpusBuildCheckTests(unittest.TestCase):
    maxDiff = None

    def test_build_and_check_real_corpus_read_only_sql(self) -> None:
        if os.environ.get("MI_SKIP_SLOW") or os.environ.get("MI_RUN_SLOW") != "1":
            self.skipTest(
                "full real-corpus build regression is opt-in; set MI_RUN_SLOW=1 "
                "(and unset MI_SKIP_SLOW) to run it"
            )
        started = time.perf_counter()
        proc, data = support.run_cli_json(None, ["build"], timeout=2400)
        self.assertEqual(
            proc.returncode,
            0,
            f"real corpus build failed rc={proc.returncode}\nstdout tail:\n{proc.stdout[-2000:]}\nstderr tail:\n{proc.stderr[-2000:]}",
        )
        self.assertIsNotNone(data, proc.stdout[-2000:])
        self.assertEqual(data.get("schema_version"), 1)
        generated = REAL_REPO / "tools" / "migration_index" / "generated"
        manifest = read_json(generated / "manifest.json")
        self.assertEqual(manifest["counts"]["files"], OBSERVED_FILES)
        self.assertEqual(manifest["counts"]["bytes"], OBSERVED_BYTES)
        self.assertEqual(manifest["corpus_digest"], support.lazy_import("migration_index.discovery").discover(support.lazy_import("migration_index.config").load_config(repo_root=REAL_REPO)).corpus_digest())
        ops_path = generated / "operations.jsonl"
        op_count = 0
        effective_count = 0
        unresolved_count = 0
        with ops_path.open("r", encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                row = json.loads(line)
                op_count += 1
                if row.get("effective"):
                    effective_count += 1
                if row.get("parse_status") == "unresolved":
                    unresolved_count += 1
        self.assertEqual(manifest["counts"]["operations"], op_count)
        self.assertEqual(manifest["counts"]["effective_operations"], effective_count)
        self.assertEqual(manifest["counts"]["unresolved_operations"], unresolved_count)
        migrations_rows = read_jsonl(generated / "migrations.jsonl")
        self.assertEqual(len(migrations_rows), OBSERVED_FILES)
        # Candidate report counts, when present, are consistent with the
        # candidate JSONL artifact and parseable JSON.
        report_path = generated / "consolidation_report.json"
        candidates_path = generated / "consolidation_candidates.jsonl"
        if report_path.is_file() and candidates_path.is_file():
            report = read_json(report_path)
            self.assertEqual(report.get("schema_version"), 1)
            self.assertIsInstance(report, dict)
            candidate_count = 0
            with candidates_path.open("r", encoding="utf-8") as handle:
                for line in handle:
                    if line.strip():
                        candidate_count += 1
            count_values = numbers_for_keys(report, "candidate")
            if count_values:
                self.assertTrue(
                    any(int(v) == candidate_count for v in count_values) or candidate_count == 0,
                    f"candidate report counts inconsistent: {report.get('counts') if isinstance(report, dict) else report!r} candidates={candidate_count}",
                )
        check_proc, check_data = support.run_cli_json(None, ["check"], timeout=300)
        self.assertEqual(
            check_proc.returncode,
            0,
            f"real corpus check failed rc={check_proc.returncode}\nstdout tail:\n{check_proc.stdout[-2000:]}\nstderr tail:\n{check_proc.stderr[-2000:]}",
        )
        self.assertEqual(check_data.get("schema_version"), 1)
        self.assertNotEqual(check_data.get("ok"), False, check_data)
        elapsed = time.perf_counter() - started
        print(
            f"[real-corpus] build+check {OBSERVED_FILES} files / {OBSERVED_BYTES} bytes / "
            f"{op_count} operations in {elapsed:.3f}s"
        )
        # Active SQL tree remained byte-identical (top-level metadata+status).
        after = _readonly_snapshot()
        self.assertEqual(after, _SNAPSHOT_START)


if __name__ == "__main__":
    unittest.main()
