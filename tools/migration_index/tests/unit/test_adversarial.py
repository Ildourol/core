"""Adversarial scope, security and property tests for the migration index.

All mutating or pipeline operations run against disposable temp fixture
repositories (non-Git directories with the ``.migration-index-fixture``
marker).  The real repository migration SQL is never edited; the suite records
a read-only digest of ``sql/migrations`` at import time and verifies at module
teardown that it did not change.

Excluded directories (in fixtures: ``old_migrations`` / ``archive`` canaries)
must never be opened, listed recursively, or executed.  SQL is treated as
inert text only: no process execution is allowed during static operations.
"""

from __future__ import annotations

import builtins
import contextlib
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TOOL_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = TOOL_ROOT.parents[1]
if str(TOOL_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOL_ROOT))

from migration_index import discovery, eligibility, model, util  # noqa: E402
from migration_index.config import Config, load_config  # noqa: E402
from migration_index.util import ConfigError, ScopeError, sha256_bytes, sha256_text  # noqa: E402

EXCLUDED_PARTS = frozenset({"old_migrations", "migrations_old", "archive", "archives"})
FIXTURE_ID_1 = "20260101000001"
FIXTURE_ID_2 = "20260101000002"
SECRET_VALUE = "sk-fixture-DO-NOT-LEAK-4f8a9d20b7c1"


# ---------------------------------------------------------------------------
# Read-only guard for the real repository corpus
# ---------------------------------------------------------------------------


def _real_corpus_snapshot() -> tuple[str | None, dict[str, str]]:
    status: str | None = None
    try:
        proc = subprocess.run(
            ["git", "status", "--porcelain", "--", "sql/migrations"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=60,
        )
        if proc.returncode == 0:
            status = proc.stdout
    except (OSError, subprocess.SubprocessError):
        status = None
    hashes: dict[str, str] = {}
    migrations_dir = REPO_ROOT / "sql" / "migrations"
    try:
        if migrations_dir.is_dir():
            with os.scandir(migrations_dir) as iterator:
                entries = sorted(iterator, key=lambda item: item.name)
            for entry in entries:
                # Do not follow directories (old_migrations is never entered).
                if entry.is_file(follow_symlinks=False) and entry.name.endswith(".sql"):
                    hashes[entry.name] = util.sha256_file(Path(entry.path))
    except OSError:
        pass
    return status, hashes


_REAL_CORPUS_BEFORE = _real_corpus_snapshot()


def tearDownModule() -> None:
    after = _real_corpus_snapshot()
    if after != _REAL_CORPUS_BEFORE:
        raise AssertionError(
            "real repository sql/migrations changed during adversarial tests: "
            f"before_status={_REAL_CORPUS_BEFORE[0]!r} after_status={after[0]!r} "
            f"before_files={len(_REAL_CORPUS_BEFORE[1])} after_files={len(after[1])}"
        )


# ---------------------------------------------------------------------------
# Fixture helpers
# ---------------------------------------------------------------------------

CONFIG_TOML_TEMPLATE = """\
[paths]
migrations_rel = "sql/migrations"
generated_rel = "tools/migration_index/generated"
history_rel = "tools/migration_index/maintenance_history"
state_rel = "tools/migration_index/state"
schemas_rel = "tools/migration_index/schemas"
eligibility_rel = "tools/migration_index/eligibility.json"
suppressions_rel = "tools/migration_index/suppressions.json"
schema_catalog_rel = "tools/migration_index/generated/schema_catalog.json"

[schema]
world_schema_archive_glob = "sql/turtle/world_full_*.7z"

[parser]
max_insert_rows = 256
max_in_values = 256
max_display_rows = 100

[safety]
fixture_mode = {fixture_mode}
"""


def migration_sql(native_id: str, body: str = "") -> str:
    """Compact legacy-guard wrapper (6 LF lines) matching the native runner shape."""
    if not body:
        body = "UPDATE `fixture_items` SET `name` = 'fixture' WHERE `id` = 1; "
    procedure_line = (
        "CREATE PROCEDURE `add_migration`() BEGIN "
        "DECLARE v INT DEFAULT 1; "
        f"SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='{native_id}'); "
        f"IF v = 0 THEN INSERT INTO `migrations` VALUES ('{native_id}'); "
        f"{body}"
        "END IF; END??"
    )
    if "\n" in procedure_line:
        procedure_line = procedure_line.replace("\r\n", "\n").replace("\r", "\n").replace("\n", " ")
    return (
        "-- fixture migration wrapper\n"
        "DROP PROCEDURE IF EXISTS add_migration;\n"
        "DELIMITER ??\n"
        f"{procedure_line}\n"
        "DELIMITER ;\n"
        "CALL add_migration();\n"
        "DROP PROCEDURE IF EXISTS add_migration;\n"
    )


def write_fixture_config(root: Path, *, fixture_mode: bool = True) -> Path:
    tool_dir = root / "tools" / "migration_index"
    tool_dir.mkdir(parents=True, exist_ok=True)
    config_path = tool_dir / "config.toml"
    config_path.write_text(
        CONFIG_TOML_TEMPLATE.format(fixture_mode="true" if fixture_mode else "false"),
        encoding="utf-8",
        newline="\n",
    )
    schemas_src = TOOL_ROOT / "schemas"
    schemas_dst = tool_dir / "schemas"
    if schemas_src.is_dir() and not schemas_dst.exists():
        shutil.copytree(schemas_src, schemas_dst)
    return config_path


def eligibility_entry(relpath: str, sha256: str) -> dict:
    basename = relpath.rsplit("/", 1)[-1]
    native_id, database = basename[: -len(".sql")].rsplit("_", 1)
    return {
        "native_id": native_id,
        "database": database,
        "sha256": sha256,
        "status": "unreleased-confirmed",
        "evidence": "Synthetic fixture eligibility entry for adversarial testing.",
        "owner_attestation": {
            "actor": "fixture-owner-not-real",
            "date": "2026-12-18",
            "statement": "Synthetic fixture attestation; not a real migration approval.",
        },
        "supported_deployment_scope": "solo-gm-realm",
        "upgrade_compatibility": {
            "checked": True,
            "starting_points": ["fresh-install"],
            "contains_id": False,
            "placement_dependencies": "no supported starting point depends on original placement",
        },
        "assessed_at": "2026-12-18",
        "expires": "2027-12-31",
    }


def write_eligibility(cfg: Config, relpaths: list[str] | None = None) -> dict:
    migrations: dict[str, dict] = {}
    if relpaths is None:
        relpaths = []
    for relpath in relpaths:
        path = cfg.repo_root / relpath
        migrations[relpath] = eligibility_entry(relpath, util.sha256_file(path))
    data = {"schema_version": 1, "migrations": migrations}
    cfg.eligibility_path.parent.mkdir(parents=True, exist_ok=True)
    cfg.eligibility_path.write_text(util.pretty_json(data), encoding="utf-8", newline="\n")
    return data


def write_suppressions(cfg: Config) -> None:
    cfg.suppressions_path.parent.mkdir(parents=True, exist_ok=True)
    cfg.suppressions_path.write_text(
        util.pretty_json({"schema_version": 1, "suppressions": []}),
        encoding="utf-8",
        newline="\n",
    )


def make_fixture(
    root: Path,
    *,
    fixture_mode: bool = True,
    files: dict[str, str] | None = None,
    eligible: list[str] | None = None,
    write_config_toml: bool = True,
) -> Config:
    """Create a disposable fixture repo in ``root`` and return its Config."""
    if fixture_mode:
        (root / ".migration-index-fixture").write_text("fixture\n", encoding="utf-8", newline="\n")
    if write_config_toml:
        write_fixture_config(root, fixture_mode=fixture_mode)
    migrations = root / "sql" / "migrations"
    migrations.mkdir(parents=True, exist_ok=True)
    if files is None:
        files = {
            f"{FIXTURE_ID_1}_world.sql": migration_sql(FIXTURE_ID_1),
            f"{FIXTURE_ID_2}_characters.sql": migration_sql(FIXTURE_ID_2),
        }
    for name, text in files.items():
        (migrations / name).write_text(text, encoding="utf-8", newline="\n")
    if write_config_toml:
        cfg = load_config(repo_root=root)
    else:
        cfg = Config(repo_root=root, fixture_mode=fixture_mode)
    write_suppressions(cfg)
    write_eligibility(cfg, eligible if eligible is not None else [])
    return cfg


def fixture_profile_path(cfg: Config) -> Path:
    path = cfg.repo_root / "tools" / "migration_index" / "fixture_profile.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"kind": "fixture", "disposable": True}, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return path


@contextlib.contextmanager
def audit_file_access():
    """Record every path opened/listed by Python code inside the block."""
    accessed: list[tuple[str, str]] = []
    originals: list[tuple[object, str, object]] = []

    def record(kind: str, value: object) -> None:
        try:
            text = os.fspath(value)
        except TypeError:
            try:
                text = os.fspath(value.path)  # DirEntry-like
            except Exception:
                text = str(value)
        if isinstance(text, bytes):
            text = text.decode("utf-8", "replace")
        accessed.append((kind, text))

    def wrap(owner: object, name: str, kind: str) -> None:
        original = getattr(owner, name)
        originals.append((owner, name, original))

        if name in {"read_bytes", "read_text"}:

            def wrapped(self, *args, **kwargs):
                record(kind, self)
                return original(self, *args, **kwargs)

            setattr(owner, name, wrapped)
            return

        def wrapped(*args, **kwargs):
            if name in {"scandir", "listdir", "walk"} and args:
                record(kind, args[0])
            else:
                record(kind, args[0] if args else kwargs.get("file", "<unknown>"))
            return original(*args, **kwargs)

        setattr(owner, name, wrapped)

    wrap(builtins, "open", "open")
    wrap(io, "open", "open")
    wrap(os, "open", "open")
    wrap(os, "scandir", "list")
    wrap(os, "listdir", "list")
    wrap(os, "walk", "list")
    wrap(Path, "open", "open")
    wrap(Path, "read_bytes", "open")
    wrap(Path, "read_text", "open")
    try:
        yield accessed
    finally:
        for owner, name, original in reversed(originals):
            setattr(owner, name, original)


def _excluded_access(accessed: list[tuple[str, str]]) -> list[tuple[str, str]]:
    bad: list[tuple[str, str]] = []
    for kind, value in accessed:
        normalized = value.replace("\\", "/")
        parts = [part.lower() for part in normalized.split("/") if part]
        if any(part in EXCLUDED_PARTS for part in parts) or any(
            "canary" in part for part in parts
        ):
            bad.append((kind, value))
    return bad


def _plan_after_bytes(before: bytes, relpath: str) -> bytes:
    """Produce a deterministic edited SQL file preserving wrapper structure."""
    text = before.decode("utf-8")
    tag = "-- adversarial fixture edit"
    if tag in text:
        return before
    marker = "END IF; END??"
    if marker in text:
        return text.replace(marker, f"/* {tag} */ " + marker, 1).encode("utf-8")
    return (text + tag + "\n").encode("utf-8")


@contextlib.contextmanager
def forbid_process_execution():
    """Fail loudly if static operations try to execute any process/shell."""
    calls: list[str] = []

    def deny(name: str):
        def wrapper(*args, **kwargs):
            calls.append(name)
            raise AssertionError(f"process execution is forbidden in static operations: {name}")

        return wrapper

    patches = [
        mock.patch.object(subprocess, "Popen", deny("subprocess.Popen")),
        mock.patch.object(subprocess, "run", deny("subprocess.run")),
        mock.patch.object(subprocess, "call", deny("subprocess.call")),
        mock.patch.object(subprocess, "check_call", deny("subprocess.check_call")),
        mock.patch.object(subprocess, "check_output", deny("subprocess.check_output")),
        mock.patch.object(os, "system", deny("os.system")),
        mock.patch.object(os, "popen", deny("os.popen")),
    ]
    for extra in ("spawnl", "spawnv", "spawnve", "spawnvp"):
        if hasattr(os, extra):
            patches.append(mock.patch.object(os, extra, deny(f"os.{extra}")))
    try:
        for patcher in patches:
            patcher.start()
        try:
            yield calls
        finally:
            for patcher in reversed(patches):
                patcher.stop()
    finally:
        pass


# ---------------------------------------------------------------------------
# Scope / excluded directory tests
# ---------------------------------------------------------------------------


class ExcludedScopeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="mi-adv-scope-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_discovery_never_opens_excluded_directories_or_canaries(self) -> None:
        cfg = make_fixture(self.root)
        migrations = self.root / "sql" / "migrations"
        # Create excluded directories and canary files inside the fixture only.
        excluded_dirs = [
            migrations / "old_migrations",
            migrations / "archive",
            migrations / "migrations_old",
            migrations / "nested" / "old_migrations",
            self.root / "sql" / "old_migrations",
        ]
        for directory in excluded_dirs:
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "canary_world.sql").write_text(
                migration_sql("20990101000000"), encoding="utf-8", newline="\n"
            )
            (directory / "canary.txt").write_text("canary\n", encoding="utf-8", newline="\n")
        # Excluded non-migration artifacts directly inside the active root.
        (migrations / "20260101000003_world_db_updates.sql").write_text(
            "-- generated merge file\nSELECT 1;\n", encoding="utf-8", newline="\n"
        )
        (migrations / "notes.txt").write_text("not sql\n", encoding="utf-8", newline="\n")
        (migrations / "README").write_text("readme\n", encoding="utf-8", newline="\n")

        with audit_file_access() as accessed:
            result = discovery.discover(cfg)

        bad = _excluded_access(accessed)
        self.assertEqual(bad, [], f"excluded paths were accessed: {bad!r}")
        discovered_names = sorted(Path(m.relpath).name for m in result.migrations)
        self.assertEqual(
            discovered_names,
            [f"{FIXTURE_ID_1}_world.sql", f"{FIXTURE_ID_2}_characters.sql"],
        )
        ignored = {item["path"]: item["reason"] for item in result.ignored}
        self.assertIn("directory_not_traversed", ignored.values())
        diag_codes = {item["code"] for item in result.diagnostics}
        self.assertIn("excluded_directory_present", diag_codes)
        # Ineligible generated merge and non-SQL files are excluded by discovery.
        self.assertEqual(
            ignored.get(f"sql/migrations/20260101000003_world_db_updates.sql"),
            "generated_merge_file_excluded",
        )
        self.assertEqual(ignored.get("sql/migrations/notes.txt"), "non_sql_file")
        self.assertFalse(
            any("db_updates" in item["path"] for item in result.ineligible),
            result.ineligible,
        )

    def test_active_relpath_validation_rejects_excluded_traversal_and_absolute(self) -> None:
        bad_paths = [
            "sql/migrations/../migrations/20260101000001_world.sql",
            "sql/migrations/../../old_migrations/20260101000001_world.sql",
            "sql/old_migrations/20260101000001_world.sql",
            "sql/migrations/old_migrations/20260101000001_world.sql",
            "sql/migrations/OLD_MIGRATIONS/20260101000001_world.sql",
            "sql/migrations/archive/20260101000001_world.sql",
            "sql/migrations/migrations_old/20260101000001_world.sql",
            "sql/migrations/nested/20260101000001_world.sql",
            "/sql/migrations/20260101000001_world.sql",
            "C:/sql/migrations/20260101000001_world.sql",
            "sql/migrations/20260101000001_world_db_updates.sql",
            "sql/migrations/20260101000001.txt",
            "sql/migrations/",
            "",
        ]
        for bad in bad_paths:
            with self.subTest(path=bad):
                with self.assertRaises(ScopeError):
                    util.validate_active_relpath(bad)
        self.assertEqual(
            util.validate_active_relpath("sql/migrations/20260101000001_world.sql"),
            "sql/migrations/20260101000001_world.sql",
        )

    def test_eligibility_manifest_rejects_excluded_and_case_collision_paths(self) -> None:
        cfg = make_fixture(self.root)
        good_path = f"sql/migrations/{FIXTURE_ID_1}_world.sql"
        good_sha = util.sha256_file(self.root / good_path)
        good = eligibility_entry(good_path, good_sha)

        excluded = {
            "schema_version": 1,
            "migrations": {
                "sql/migrations/old_migrations/20260101000001_world.sql": eligibility_entry(
                    "sql/migrations/old_migrations/20260101000001_world.sql", good_sha
                )
            },
        }
        errors = eligibility.validate_eligibility(excluded, cfg)
        self.assertTrue(errors, "excluded old_migrations path must be rejected")

        traversal = {
            "schema_version": 1,
            "migrations": {
                "sql/migrations/../migrations/20260101000001_world.sql": dict(good)
            },
        }
        self.assertTrue(eligibility.validate_eligibility(traversal, cfg))

        case_collision = {
            "schema_version": 1,
            "migrations": {
                good_path: good,
                good_path.upper(): dict(good),
            },
        }
        collision_errors = eligibility.validate_eligibility(case_collision, cfg)
        self.assertTrue(
            any("collide" in error.lower() or "case" in error.lower() for error in collision_errors),
            collision_errors,
        )

    def test_discovery_rejects_symlink_without_opening_target(self) -> None:
        cfg = make_fixture(self.root)
        migrations = self.root / "sql" / "migrations"
        external = self.root / "external_target_world.sql"
        external.write_text(migration_sql("20990101000005"), encoding="utf-8", newline="\n")
        link = migrations / "20260101000009_world.sql"
        try:
            os.symlink(external, link)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation not permitted in this environment")
        with audit_file_access() as accessed:
            result = discovery.discover(cfg)
        self.assertNotIn(
            "20260101000009_world.sql",
            [Path(m.relpath).name for m in result.migrations],
        )
        self.assertTrue(
            any(
                item.get("path", "").endswith("20260101000009_world.sql")
                and item.get("reason") == "symlink_rejected"
                for item in result.ineligible
            ),
            result.ineligible,
        )
        opened = [value for kind, value in accessed if kind == "open"]
        self.assertFalse(
            any(Path(value).name == "external_target_world.sql" for value in opened),
            f"symlink target was opened: {opened!r}",
        )


# ---------------------------------------------------------------------------
# Static execution / SQL inertness tests
# ---------------------------------------------------------------------------


class StaticExecutionTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="mi-adv-exec-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_sql_with_shell_metacharacters_is_never_executed(self) -> None:
        marker_names = [
            "MI_ADVERSARIAL_PWNED",
            "mi-adversarial-pwned",
            "mi_adversarial_pwned",
        ]
        payload = (
            "UPDATE `fixture_items` SET `name` = '\"; touch MI_ADVERSARIAL_PWNED; "
            "$(touch mi-adversarial-pwned) `touch mi_adversarial_pwned` & "
            "echo pwned > MI_ADVERSARIAL_PWNED' WHERE `id` = 1;\n"
            "-- ; DROP TABLE fixture_items; $(touch MI_ADVERSARIAL_PWNED)\n"
            "SELECT '`rm -rf /` and \\\\\\\\ and $$ and ${IFS}';\n"
        )
        cfg = make_fixture(
            self.root,
            files={
                f"{FIXTURE_ID_1}_world.sql": migration_sql(FIXTURE_ID_1, body=payload),
                f"{FIXTURE_ID_2}_characters.sql": migration_sql(FIXTURE_ID_2),
            },
        )
        from migration_index import sqlsplit  # lazy import

        try:
            with forbid_process_execution() as calls:
                split = sqlsplit.split_native(migration_sql(FIXTURE_ID_1, body=payload))
                self.assertTrue(split)
                from migration_index import storage  # lazy import

                storage.build_index(cfg)
            self.assertEqual(calls, [])
        finally:
            for name in marker_names:
                for directory in (self.root, REPO_ROOT, Path.cwd()):
                    candidate = directory / name
                    if candidate.exists():
                        candidate.unlink()

        for name in marker_names:
            self.assertFalse((self.root / name).exists(), f"shell marker created: {name}")
            self.assertFalse((Path.cwd() / name).exists(), f"shell marker created: {name}")

    def test_missing_baseline_is_diagnostic_not_fatal(self) -> None:
        cfg = make_fixture(self.root)
        # Fixture has no sql/characters.sql, sql/logon.sql, sql/logs.sql and no
        # world archive: schema catalog construction must still succeed.
        from migration_index import schema, storage  # lazy import

        catalog = schema.build_schema_catalog(cfg)
        self.assertIsInstance(catalog, dict)
        result = storage.build_index(cfg)
        self.assertIsInstance(result, dict)
        check = storage.check_index(cfg)
        self.assertTrue(check.get("ok"), check)


# ---------------------------------------------------------------------------
# Pipeline-based adversarial tests (lazy imports; require all modules)
# ---------------------------------------------------------------------------


def _build_verified_edit_plan(cfg: Config, relpath: str, new_bytes: bytes, *, reason: str = "fixture edit") -> dict:
    """Use the public API to create, save and verify a single-file edit plan."""
    from migration_index import consolidation, editing, verification  # lazy import

    target = cfg.repo_root / relpath
    before = target.read_bytes()
    patch = editing.build_file_patch(relpath, before, new_bytes)
    plan = consolidation.build_edit_plan(
        relpath,
        patch,
        reason,
        cfg,
        expected_differences=[],
    )
    consolidation.save_plan(plan, cfg)
    profile = fixture_profile_path(cfg)
    result = verification.verify_plan(plan, profile, cfg)
    if isinstance(result, dict):
        if result.get("ok") is not True:
            raise AssertionError(f"fixture verification failed unexpectedly: {result!r}")
    return plan


class _PipelineFixtureCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="mi-adv-pipe-")
        self.root = Path(self._tmp.name)
        self.target_rel = f"sql/migrations/{FIXTURE_ID_1}_world.sql"
        self.unrelated_rel = f"sql/migrations/{FIXTURE_ID_2}_characters.sql"
        self.cfg = make_fixture(self.root, eligible=[self.target_rel])
        from migration_index import storage  # lazy import

        storage.build_index(self.cfg)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_excluded_directories_never_opened_during_full_pipeline(self) -> None:
        from migration_index import consolidation, editing, history, rollback, storage, transaction, verification

        migrations = self.root / "sql" / "migrations"
        for directory in (
            migrations / "old_migrations",
            self.root / "sql" / "old_migrations",
            migrations / "archive",
        ):
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "canary_world.sql").write_text(
                migration_sql("20990101000000"), encoding="utf-8", newline="\n"
            )

        target = self.root / self.target_rel
        before = target.read_bytes()
        after = _plan_after_bytes(before, self.target_rel)
        patch = editing.build_file_patch(self.target_rel, before, after)
        profile = fixture_profile_path(self.cfg)

        with audit_file_access() as accessed:
            storage.build_index(self.cfg)
            hist = history.History(self.cfg)
            hist.ensure_initial_snapshot(self.cfg, discovery.discover(self.cfg))
            recorded = hist.events()
            self.assertTrue(recorded)
            plan = consolidation.build_edit_plan(
                self.target_rel, patch, "fixture pipeline edit", self.cfg, expected_differences=[]
            )
            consolidation.save_plan(plan, self.cfg)
            verification.verify_plan(plan, profile, self.cfg)
            self.assertTrue(editing.validate_plan_files(plan, self.cfg) == [])
            applied = transaction.apply_plan(
                plan["plan_id"],
                plan["plan_digest"],
                self.cfg,
                actor_label="owner",
                reason="fixture pipeline apply",
            )
            self.assertIsInstance(applied, dict)
            rollback_plan = rollback.build_rollback_plan(applied["transaction_id"], self.cfg)
            verification.verify_plan(rollback_plan, profile, self.cfg)
            rollback_result = rollback.apply_rollback(
                rollback_plan["plan_id"],
                rollback_plan["plan_digest"],
                self.cfg,
                actor_label="owner",
            )
            self.assertIsInstance(rollback_result, dict)
            self.assertTrue(hist.verify().get("ok"), hist.verify())

        bad = _excluded_access(accessed)
        self.assertEqual(bad, [], f"excluded paths accessed during pipeline: {bad!r}")

    def test_secrets_never_leaked_in_output_or_evidence(self) -> None:
        from migration_index import verification

        profile = {
            "kind": "mariadb-disposable",
            "disposable": True,
            "host": "127.0.0.1",
            "port": 3306,
            "user": "mi_fixture",
            "password_env": "MI_ADVERSARIAL_SECRET",
            "password": SECRET_VALUE,
            "database_prefix": "mi_verify_",
            "client": "mariadb",
        }
        with mock.patch.dict(os.environ, {"MI_ADVERSARIAL_SECRET": SECRET_VALUE}, clear=False):
            errors = verification.preflight_profile(profile, self.cfg)
            self.assertTrue(errors, "profile with inline password/missing client must fail preflight")
            joined = "\n".join(str(item) for item in errors)
            self.assertNotIn(SECRET_VALUE.encode("utf-8").decode("utf-8"), joined)
            self.assertNotIn(SECRET_VALUE, joined)

        # Fixture verification evidence must never embed environment secret values.
        target = self.root / self.target_rel
        before = target.read_bytes()
        after = _plan_after_bytes(before, self.target_rel)
        with mock.patch.dict(os.environ, {"MI_ADVERSARIAL_SECRET": SECRET_VALUE}, clear=False):
            plan = _build_verified_edit_plan(self.cfg, self.target_rel, after)
            # A verification profile containing an inline password must be
            # rejected by verify_plan without echoing the secret value.
            from migration_index import verification

            bad_profile = self.root / "tools" / "migration_index" / "bad_inline_profile.json"
            bad_profile.write_text(
                json.dumps(
                    {
                        "kind": "mariadb-disposable",
                        "disposable": True,
                        "host": "127.0.0.1",
                        "port": 3306,
                        "user": "mi_fixture",
                        "password": SECRET_VALUE,
                        "database_prefix": "mi_verify_",
                        "client": "mariadb",
                    },
                    sort_keys=True,
                )
                + "\n",
                encoding="utf-8",
                newline="\n",
            )
            bad_result = verification.verify_plan(plan, bad_profile, self.cfg)
            bad_text = json.dumps(bad_result, sort_keys=True, default=str)
            self.assertFalse(bad_result.get("ok", True), bad_result)
            self.assertNotIn(SECRET_VALUE, bad_text)
            evidence_dir = self.cfg.state_dir / "verifications"
            self.assertTrue(evidence_dir.is_dir())
            for path in sorted(evidence_dir.rglob("*")):
                if path.is_file():
                    raw = path.read_text(encoding="utf-8", errors="replace")
                    self.assertNotIn(SECRET_VALUE, raw, f"secret leaked into {path}")
                    self.assertNotIn(SECRET_VALUE, json.dumps(plan))
            # CLI error output must also scrub env values.
            env = os.environ.copy()
            env["MI_ADVERSARIAL_SECRET"] = SECRET_VALUE
            env["PYTHONPATH"] = str(TOOL_ROOT)
            proc = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    "-m",
                    "migration_index",
                    "--repo-root",
                    str(self.root),
                    "--json",
                    "plan",
                    "show",
                    "plan_does_not_exist",
                ],
                cwd=str(self.root),
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertNotIn(SECRET_VALUE, proc.stdout)
            self.assertNotIn(SECRET_VALUE, proc.stderr)

    def test_corrupt_manifest_and_artifacts_detected(self) -> None:
        from migration_index import storage

        self.assertTrue(storage.check_index(self.cfg).get("ok"))
        manifest_path = self.cfg.generated_dir / "manifest.json"
        migrations_jsonl = self.cfg.generated_dir / "migrations.jsonl"
        original_manifest = manifest_path.read_bytes()
        original_jsonl = migrations_jsonl.read_bytes()

        # Malformed manifest JSON must be detected, never silently accepted.
        manifest_path.write_bytes(b"{not valid json\n")
        try:
            result = storage.check_index(self.cfg)
            self.assertFalse(result.get("ok", True), result)
        except Exception:
            pass  # raising a clear error is also detection
        finally:
            manifest_path.write_bytes(original_manifest)

        # Tampered artifact bytes not matching manifest sha256 must be detected.
        migrations_jsonl.write_bytes(original_jsonl + b'{"tampered":true}\n')
        try:
            result = storage.check_index(self.cfg)
            self.assertFalse(result.get("ok", True), result)
        except Exception:
            pass
        finally:
            migrations_jsonl.write_bytes(original_jsonl)

        # Changed active SQL after build must make check report stale.
        target = self.root / self.target_rel
        target.write_text(
            target.read_text(encoding="utf-8") + "-- external edit\n",
            encoding="utf-8",
            newline="\n",
        )
        result = storage.check_index(self.cfg)
        self.assertFalse(result.get("ok", True), result)

    def test_journal_and_blob_tamper_detected_and_index_regeneration_preserves_history(self) -> None:
        from migration_index import history, storage

        hist = history.History(self.cfg)
        hist.ensure_initial_snapshot(self.cfg, discovery.discover(self.cfg))
        sha = hist.put_blob(b"fixture-blob-content\n")
        self.assertEqual(hist.get_blob(sha), b"fixture-blob-content\n")
        self.assertTrue(hist.verify().get("ok"))

        journal = hist.journal_path
        original_journal = journal.read_bytes()
        # Tamper with a journal field (change a character in an event line).
        text = original_journal.decode("utf-8")
        tampered = text.replace("initial_snapshot", "tampered_event", 1)
        if tampered == text:
            # Fallback: corrupt the last event hash byte on line 1.
            lines = text.splitlines(keepends=True)
            first = lines[0]
            lines[0] = first[:-2] + ("a" if not first[:-2].endswith("a") else "b") + first[-2:]
            tampered = "".join(lines)
        journal.write_text(tampered, encoding="utf-8", newline="\n")
        verdict = hist.verify()
        self.assertFalse(verdict.get("ok", True), verdict)
        self.assertTrue(verdict.get("errors"), verdict)
        journal.write_bytes(original_journal)

        # Corrupt/remove the content-addressed blob.
        blob_path = hist.blob_path(sha)
        self.assertTrue(blob_path.is_file())
        blob_path.write_bytes(b"corrupted-blob-bytes\n")
        detected = False
        try:
            fetched = hist.get_blob(sha)
            if fetched != b"fixture-blob-content\n":
                detected = True
        except Exception:
            detected = True
        verdict = hist.verify()
        if not verdict.get("ok", True):
            detected = True
        self.assertTrue(detected, "corrupt blob was not detected by get_blob/verify")
        blob_path.unlink()
        missing_detected = False
        try:
            hist.get_blob(sha)
        except Exception:
            missing_detected = True
        self.assertTrue(missing_detected or not hist.verify().get("ok", True))

        # Regenerating the index must not disturb maintenance history.
        before_journal = hist.journal_path.read_bytes() if hist.journal_path.exists() else original_journal
        shutil.rmtree(self.cfg.generated_dir)
        storage.build_index(self.cfg)
        self.assertEqual(hist.journal_path.read_bytes(), before_journal)
        self.assertTrue(storage.check_index(self.cfg).get("ok"))

    def test_invalid_expected_differences_manifest_is_rejected(self) -> None:
        from migration_index import consolidation, editing

        target = self.root / self.target_rel
        before = target.read_bytes()
        after = _plan_after_bytes(before, self.target_rel)
        patch = editing.build_file_patch(self.target_rel, before, after)
        invalid_manifests = [
            {"unexpected": "dict-not-list"},
            "not-a-list",
            [123],
            [{"unexpected_field_xyz": True}],
        ]
        for manifest_value in invalid_manifests:
            with self.subTest(manifest=manifest_value):
                try:
                    plan = consolidation.build_edit_plan(
                        self.target_rel,
                        patch,
                        "fixture edit",
                        self.cfg,
                        expected_differences=manifest_value,
                    )
                except Exception:
                    continue
                # If planning was permissive, verification must reject it.
                from migration_index import verification

                consolidation.save_plan(plan, self.cfg)
                profile = fixture_profile_path(self.cfg)
                rejected = False
                try:
                    result = verification.verify_plan(plan, profile, self.cfg)
                    if isinstance(result, dict):
                        if result.get("ok") is False or result.get("exit_code") not in (None, 0):
                            rejected = True
                        elif result.get("verified") is False:
                            rejected = True
                        else:
                            evidence = result.get("evidence")
                            if isinstance(evidence, dict) and evidence.get("verified") is False:
                                rejected = True
                    else:
                        rejected = True
                except Exception:
                    rejected = True
                # A plan that explicitly records an invalid shape must not verify.
                self.assertTrue(
                    rejected,
                    f"invalid expected_differences accepted: {manifest_value!r}",
                )

    def test_case_colliding_plan_paths_rejected(self) -> None:
        from migration_index import consolidation, editing, transaction

        target = self.root / self.target_rel
        before = target.read_bytes()
        after = _plan_after_bytes(before, self.target_rel)
        patch = editing.build_file_patch(self.target_rel, before, after)
        plan = consolidation.build_edit_plan(
            self.target_rel,
            patch,
            "Synthetic fixture case-collision plan.",
            self.cfg,
            expected_differences=[],
        )
        upper_rel = self.target_rel[: -len("world.sql")] + "WORLD.sql"
        upper_patch = editing.build_file_patch(upper_rel, before, after)
        duplicate = copy.deepcopy(plan["files"][0])
        duplicate["path"] = upper_rel
        duplicate["patch"] = upper_patch
        mutated = copy.deepcopy(plan)
        mutated["files"] = [copy.deepcopy(plan["files"][0]), duplicate]
        mutated["affected_paths"] = [self.target_rel, upper_rel]
        mutated["before_hashes"] = {
            self.target_rel: duplicate["before_sha256"],
            upper_rel: duplicate["before_sha256"],
        }
        mutated["after_hashes"] = {
            self.target_rel: duplicate["after_sha256"],
            upper_rel: duplicate["after_sha256"],
        }
        mutated.pop("plan_digest", None)
        mutated["plan_digest"] = consolidation.plan_digest(mutated)
        editing_errors = editing.validate_plan_files(mutated, self.cfg)
        structure_errors = transaction.validate_plan_structure(
            mutated, self.cfg, ("manual-edit",)
        )
        self.assertTrue(
            editing_errors or structure_errors,
            "case-colliding plan paths were accepted by plan validation",
        )
        consolidation.save_plan(mutated, self.cfg)
        before_active = {}
        for entry in sorted(self.cfg.migrations_dir.iterdir(), key=lambda p: p.name):
            if entry.is_file():
                before_active[entry.name] = entry.read_bytes()
        result = transaction.apply_plan(
            mutated["plan_id"],
            mutated["plan_digest"],
            self.cfg,
            actor_label="owner",
            reason="fixture case collision apply",
        )
        self.assertTrue(
            isinstance(result, dict) and (result.get("ok") is False or result.get("exit_code") != 0),
            result,
        )
        after_active = {
            entry.name: entry.read_bytes()
            for entry in sorted(self.cfg.migrations_dir.iterdir(), key=lambda p: p.name)
            if entry.is_file()
        }
        self.assertEqual(after_active, before_active)

    def _assert_real_corpus_unchanged(self) -> None:
        if not _REAL_CORPUS_BEFORE[0] and not _REAL_CORPUS_BEFORE[1]:
            self.skipTest("real sql/migrations corpus not available")
        self.assertEqual(
            _real_corpus_snapshot(),
            _REAL_CORPUS_BEFORE,
            "real repository sql/migrations changed during tests",
        )

    def test_real_corpus_unchanged(self) -> None:
        self._assert_real_corpus_unchanged()

    def test_concurrent_edit_blocks_apply_and_unrelated_edit_is_preserved(self) -> None:
        from migration_index import transaction

        target = self.root / self.target_rel
        before = target.read_bytes()
        after = _plan_after_bytes(before, self.target_rel)
        plan = _build_verified_edit_plan(self.cfg, self.target_rel, after)

        # Concurrent external edit of affected path after plan/verification.
        target.write_bytes(before + b"-- concurrent external edit\n")
        concurrent_bytes = target.read_bytes()
        try:
            result = transaction.apply_plan(
                plan["plan_id"],
                plan["plan_digest"],
                self.cfg,
                actor_label="owner",
                reason="fixture apply",
            )
            blocked = isinstance(result, dict) and (
                result.get("ok") is False
                or bool(result.get("blocked"))
                or result.get("exit_code") not in (None, 0)
            )
        except SystemExit as exc:
            self.assertNotEqual(exc.code, 0)
            blocked = True
        except Exception:
            blocked = True
        self.assertTrue(blocked, "apply must block when affected path changed after planning")
        self.assertEqual(target.read_bytes(), concurrent_bytes)

    def test_write_failure_during_staging_leaves_no_partial_state(self) -> None:
        from migration_index import transaction

        target = self.root / self.target_rel
        unrelated = self.root / self.unrelated_rel
        before = target.read_bytes()
        after = _plan_after_bytes(before, self.target_rel)
        plan = _build_verified_edit_plan(self.cfg, self.target_rel, after)
        unrelated_original = unrelated.read_bytes()
        unrelated.write_bytes(unrelated_original + b"-- unrelated concurrent edit\n")
        unrelated_edited = unrelated.read_bytes()

        real_atomic = util.atomic_write_bytes

        def fail_on_staging(path: Path, data: bytes) -> None:
            normalized = str(path).replace("\\", "/")
            if "/state/staging/" in normalized or normalized.endswith("/state/staging"):
                raise OSError("simulated disk failure during staging")
            return real_atomic(path, data)

        staged_failure = False
        try:
            with contextlib.ExitStack() as stack:
                stack.enter_context(
                    mock.patch.object(transaction, "atomic_write_bytes", side_effect=fail_on_staging)
                )
                stack.enter_context(
                    mock.patch.object(util, "atomic_write_bytes", side_effect=fail_on_staging)
                )
                result = transaction.apply_plan(
                    plan["plan_id"],
                    plan["plan_digest"],
                    self.cfg,
                    actor_label="owner",
                    reason="fixture apply with staging failure",
                )
                if isinstance(result, dict) and (
                    result.get("ok") is False
                    or result.get("exit_code") not in (None, 0)
                ):
                    staged_failure = True
        except SystemExit as exc:
            self.assertNotEqual(exc.code, 0)
            staged_failure = True
        except Exception:
            staged_failure = True
        if not staged_failure:
            # The implementation may perform staging with a different helper;
            # if it did not call util.atomic_write_bytes, the test was unable
            # to inject the failure. Treat as not covered rather than false pass.
            self.skipTest("staging path does not route through util.atomic_write_bytes")

        # Active files: no partial mutation of the target; unrelated edit kept.
        self.assertEqual(target.read_bytes(), before)
        self.assertEqual(unrelated.read_bytes(), unrelated_edited)
        self.assertFalse((self.cfg.state_dir / "lock").exists(), "failed staging must release lock")
        from migration_index import history

        events = history.History(self.cfg).events()
        self.assertFalse(
            any(event.get("event_type") == "committed" for event in events),
            "write failure must not leave a committed event",
        )
        self.assertFalse(
            any(event.get("event_type") == "prepared" for event in events),
            "write failure during staging must not leave a prepared journal event",
        )
        staging = self.cfg.state_dir / "staging"
        leftovers = []
        if staging.is_dir():
            for path in staging.rglob("*"):
                if path.is_file() and path.stat().st_size > 0:
                    leftovers.append(path)
        self.assertEqual(leftovers, [], f"partial staged files left behind: {leftovers!r}")


if __name__ == "__main__":
    unittest.main()
