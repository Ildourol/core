"""Focused security and integrity tests for the migration index (owner A15).

All tests operate on disposable temporary fixture repositories (``tempfile``)
with the ``.migration-index-fixture`` marker.  The real ``sql/migrations``
corpus and maintenance history are never mutated.  Standard library only.
"""

from __future__ import annotations

import builtins
import contextlib
import copy
import io
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TOOL_ROOT = Path(__file__).resolve().parents[2]
if str(TOOL_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOL_ROOT))

from migration_index import (  # noqa: E402
    cli,
    config as config_mod,
    consolidation,
    discovery,
    editing,
    eligibility,
    history,
    parser,
    schema,
    storage,
    transaction,
    util,
    verification,
)
from migration_index.config import Config  # noqa: E402
from migration_index.util import ConfigError, ScopeError  # noqa: E402

FIXTURE_ID_1 = "20260101000001"
FIXTURE_ID_2 = "20260101000002"
SECRET_VALUE = "mi-sec-fixture-secret-9f3c7a1b2d4e"
EXCLUDED_PARTS = frozenset({"old_migrations", "migrations_old", "archive", "archives"})


def migration_sql(native_id: str, body: str | None = None) -> str:
    if body is None:
        body = "UPDATE `fixture_items` SET `name` = 'fixture' WHERE `id` = 1; "
    return (
        "-- security fixture migration\n"
        "DROP PROCEDURE IF EXISTS add_migration;\n"
        "DELIMITER ??\n"
        "CREATE PROCEDURE `add_migration`() BEGIN DECLARE v INT DEFAULT 1; "
        f"SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='{native_id}'); "
        f"IF v = 0 THEN INSERT INTO `migrations` VALUES ('{native_id}'); {body}"
        "END IF; END??\n"
        "DELIMITER ;\n"
        "CALL add_migration();\n"
        "DROP PROCEDURE IF EXISTS add_migration;\n"
    )


def eligibility_entry(relpath: str, sha256: str) -> dict:
    basename = relpath.rsplit("/", 1)[-1]
    native_id, database = basename[: -len(".sql")].rsplit("_", 1)
    return {
        "native_id": native_id,
        "database": database,
        "sha256": sha256,
        "status": "unreleased-confirmed",
        "evidence": "Synthetic fixture eligibility entry for security testing.",
        "owner_attestation": {
            "actor": "fixture-owner-not-real",
            "date": "2026-12-18",
            "statement": "Synthetic fixture attestation; not a real approval.",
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


class _FixtureMixin(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="mi-sec-test-")
        self.root = Path(self._tmp.name)
        self.addCleanup(self._cleanup_tmp)

    def _cleanup_tmp(self) -> None:
        for marker in ("MI_SEC_MARKER", "mi_sec_marker"):
            for directory in (self.root, Path.cwd()):
                candidate = directory / marker
                if candidate.exists():
                    try:
                        candidate.unlink()
                    except OSError:
                        pass
        self._tmp.cleanup()

    def make_fixture(
        self,
        files: dict[str, str] | None = None,
        *,
        eligible: list[str] | None = None,
        fixture_mode: bool = True,
        extra_setup=None,
    ) -> Config:
        root = self.root
        if fixture_mode:
            (root / ".migration-index-fixture").write_text("fixture\n", encoding="utf-8", newline="\n")
        tool = root / "tools" / "migration_index"
        tool.mkdir(parents=True, exist_ok=True)
        (tool / "suppressions.json").write_text(
            util.pretty_json({"schema_version": 1, "suppressions": []}), encoding="utf-8", newline="\n"
        )
        migrations = root / "sql" / "migrations"
        migrations.mkdir(parents=True, exist_ok=True)
        if files is None:
            files = {
                f"{FIXTURE_ID_1}_world.sql": migration_sql(FIXTURE_ID_1),
                f"{FIXTURE_ID_2}_characters.sql": migration_sql(FIXTURE_ID_2),
            }
        for name, text in files.items():
            (migrations / name).write_text(text, encoding="utf-8", newline="\n")
        if extra_setup is not None:
            extra_setup(root)
        cfg = Config(repo_root=root, fixture_mode=fixture_mode)
        entries = {}
        for rel in eligible or []:
            entries[rel] = eligibility_entry(rel, util.sha256_file(root / rel))
        (tool / "eligibility.json").write_text(
            util.pretty_json({"schema_version": 1, "migrations": entries}),
            encoding="utf-8",
            newline="\n",
        )
        return cfg

    def fixture_profile(self, name: str = "security_fixture_profile.json") -> Path:
        path = self.root / "tools" / "migration_index" / name
        path.write_text(
            json.dumps({"kind": "fixture", "disposable": True}, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        return path

    def build_plan(self, cfg: Config, relpath: str, body: str) -> dict:
        target = cfg.repo_root / relpath
        before = target.read_bytes()
        native_id = target.name[: -len(".sql")].rsplit("_", 1)[0]
        after = migration_sql(native_id, body=body).encode("utf-8")
        patch = editing.build_file_patch(relpath, before, after)
        plan = consolidation.build_edit_plan(
            relpath, patch, "Security fixture plan edit.", cfg, expected_differences=[]
        )
        consolidation.save_plan(plan, cfg)
        return plan


@contextlib.contextmanager
def audit_file_access():
    """Record filesystem open/list calls made by Python code in the block."""
    accessed: list[tuple[str, str]] = []
    originals: list[tuple[object, str, object]] = []

    def record(kind: str, value: object) -> None:
        try:
            text = os.fspath(value)
        except TypeError:
            text = str(value)
        if isinstance(text, bytes):
            text = text.decode("utf-8", "replace")
        accessed.append((kind, text))

    def wrap(owner: object, name: str, kind: str) -> None:
        original = getattr(owner, name, None)
        if original is None:
            return
        originals.append((owner, name, original))

        def wrapped(*args, **kwargs):
            if args:
                record(kind, args[0])
            return original(*args, **kwargs)

        setattr(owner, name, wrapped)

    wrap(builtins, "open", "open")
    wrap(io, "open", "open")
    wrap(os, "open", "open")
    wrap(os, "scandir", "list")
    wrap(os, "listdir", "list")
    wrap(Path, "open", "open")
    wrap(Path, "read_bytes", "open")
    wrap(Path, "read_text", "open")
    try:
        yield accessed
    finally:
        for owner, name, original in reversed(originals):
            setattr(owner, name, original)


def _bad_access(accessed: list[tuple[str, str]], extra_names: tuple[str, ...] = ()) -> list[tuple[str, str]]:
    bad: list[tuple[str, str]] = []
    for kind, value in accessed:
        normalized = value.replace("\\", "/")
        parts = [part.lower() for part in normalized.split("/") if part]
        if any(part in EXCLUDED_PARTS for part in parts):
            bad.append((kind, value))
        elif "canary" in normalized.lower():
            bad.append((kind, value))
        elif any(name.lower() in normalized.lower() for name in extra_names):
            bad.append((kind, value))
    return bad


class StaticExecutionIsolationTests(_FixtureMixin):
    def test_static_pipeline_never_spawns_process_or_network(self) -> None:
        payload = (
            "UPDATE `fixture_items` SET `name` = '\"; touch MI_SEC_MARKER; "
            "$(touch mi_sec_marker) `touch mi_sec_marker`' WHERE `id` = 1;\n"
            "-- $(touch MI_SEC_MARKER)\n"
        )
        cfg = self.make_fixture(
            files={
                f"{FIXTURE_ID_1}_world.sql": migration_sql(FIXTURE_ID_1, body=payload),
                f"{FIXTURE_ID_2}_characters.sql": migration_sql(FIXTURE_ID_2),
            }
        )
        calls: list[str] = []

        def deny(name: str):
            def wrapper(*args, **kwargs):
                calls.append(name)
                raise AssertionError(f"unexpected process/network call during static use: {name}")

            return wrapper

        patches = [
            mock.patch.object(subprocess, "Popen", deny("subprocess.Popen")),
            mock.patch.object(subprocess, "run", deny("subprocess.run")),
            mock.patch.object(subprocess, "call", deny("subprocess.call")),
            mock.patch.object(subprocess, "check_call", deny("subprocess.check_call")),
            mock.patch.object(subprocess, "check_output", deny("subprocess.check_output")),
            mock.patch.object(os, "system", deny("os.system")),
            mock.patch.object(os, "popen", deny("os.popen")),
            mock.patch.object(socket, "socket", deny("socket.socket")),
            mock.patch.object(socket, "create_connection", deny("socket.create_connection")),
        ]
        with contextlib.ExitStack() as stack:
            for patcher in patches:
                stack.enter_context(patcher)
            storage.build_index(cfg)
            check = storage.check_index(cfg)
            self.assertTrue(check.get("ok"), check)
            stats = storage.query_stats(cfg)
            self.assertIsInstance(stats, dict)
            listing = storage.query_list(cfg, limit=10)
            self.assertIsInstance(listing, dict)
            findings = storage.query_conflicts(cfg, limit=50)
            self.assertIsInstance(findings, dict)
            coverage = storage.query_coverage(cfg)
            self.assertIsInstance(coverage, dict)
            discovered = discovery.discover(cfg)
            self.assertTrue(discovered.migrations)
            parsed = parser.parse_migration(discovered.migrations[0], cfg)
            self.assertIsInstance(parsed, dict)
        self.assertEqual(calls, [])
        for marker in ("MI_SEC_MARKER", "mi_sec_marker"):
            self.assertFalse((self.root / marker).exists(), f"shell marker created: {marker}")
            self.assertFalse((Path.cwd() / marker).exists(), f"shell marker created in cwd: {marker}")

    def test_verification_client_uses_arg_lists_and_scrubs_secret(self) -> None:
        cfg = self.make_fixture()
        profile = {
            "kind": "mariadb-disposable",
            "disposable": True,
            "host": "127.0.0.1",
            "port": 3306,
            "user": "mi_fixture_user",
            "password_env": "MI_SEC_TEST_PASSWORD",
            "database_prefix": "mi_verify_",
            "client": "mariadb",
            "runner_mode": "client-emulation",
        }
        captured: dict[str, object] = {}

        def fake_run(cmd, **kwargs):
            captured["cmd"] = list(cmd)
            captured["kwargs"] = dict(kwargs)
            return subprocess.CompletedProcess(
                cmd,
                1,
                stdout=b"",
                stderr=(
                    f"ERROR 1045 Access denied password={SECRET_VALUE} MYSQL_PWD={SECRET_VALUE}"
                ).encode("utf-8"),
            )

        env = {
            "MI_SEC_TEST_PASSWORD": SECRET_VALUE,
            "MYSQL_PWD": "stale-inherited",
            "MARIADB_PWD": "stale-inherited-2",
        }
        with mock.patch.dict(os.environ, env, clear=False):
            os.environ.pop("MYSQL_PWD", None)
            os.environ.pop("MARIADB_PWD", None)
            with mock.patch.object(verification, "_resolve_executable", return_value="mariadb"):
                with mock.patch.object(verification, "_run_process", side_effect=fake_run):
                    sql = "UPDATE `t` SET `v` = '$(touch MI_SEC_MARKER); --' WHERE `id` = 1;"
                    completed = verification.run_client(
                        profile, cfg, sql=sql, query=True, check=False
                    )
                    self.assertEqual(completed.returncode, 1)
                    cmd = captured["cmd"]
                    kwargs = captured["kwargs"]
                    assert isinstance(cmd, list)
                    assert isinstance(kwargs, dict)
                    self.assertFalse(kwargs.get("shell", False))
                    self.assertTrue(all(SECRET_VALUE not in str(part) for part in cmd))
                    self.assertIn(sql, cmd)
                    self.assertEqual(kwargs["env"].get("MYSQL_PWD"), SECRET_VALUE)
                    self.assertNotIn("MARIADB_PWD", kwargs["env"])
                    self.assertNotIn("stale-inherited", kwargs["env"].values())
                    with self.assertRaises(verification.VerificationError) as ctx:
                        verification.run_client(profile, cfg, sql="SELECT 1;", check=True)
                    self.assertNotIn(SECRET_VALUE, ctx.exception.message)
                    self.assertNotIn(SECRET_VALUE, " ".join(ctx.exception.errors))
                    self.assertEqual(ctx.exception.exit_code, 5)
            # Missing credential env is refused before any process starts.
            with mock.patch.dict(os.environ, {}, clear=True):
                with mock.patch.object(verification, "_resolve_executable", return_value="mariadb"):
                    with self.assertRaises(verification.VerificationError) as exc:
                        verification.run_client(profile, cfg, sql="SELECT 1;")
                    self.assertEqual(exc.exception.code, "credential_missing")
        self.assertFalse((self.root / "MI_SEC_MARKER").exists())

    def test_preflight_refuses_unsafe_profiles_and_non_mariadb_server(self) -> None:
        cfg = self.make_fixture(fixture_mode=False)
        safe_base = {
            "kind": "mariadb-disposable",
            "disposable": True,
            "host": "127.0.0.1",
            "port": 3306,
            "user": "mi_user",
            "password_env": "MI_SEC_TEST_PASSWORD",
            "database_prefix": "mi_verify_",
            "client": "mariadb",
            "runner_mode": "client-emulation",
        }
        with mock.patch.dict(os.environ, {"MI_SEC_TEST_PASSWORD": SECRET_VALUE}, clear=False):
            cases = [
                ({**safe_base, "host": "db.example.com"}, "non_local_host", 4),
                ({**safe_base, "disposable": False}, "not_disposable", 4),
                ({**safe_base, "database_prefix": "world"}, "invalid_database_prefix", 4),
                ({**safe_base, "database": "characters"}, "production_database_rejected", 4),
                ({**safe_base, "password": SECRET_VALUE}, "inline_password_rejected", 2),
                ({**safe_base, "kind": "fixture"}, "fixture_not_allowed", 4),
            ]
            for profile, expected_code, exit_code in cases:
                with self.subTest(code=expected_code):
                    issues = verification._preflight_issues(profile, cfg, probe=False)
                    self.assertTrue(
                        any(issue.code == expected_code and issue.exit_code == exit_code for issue in issues),
                        [f"{i.code}:{i.exit_code}:{i.message}" for i in issues],
                    )
                    joined = " ".join(issue.message for issue in issues)
                    self.assertNotIn(SECRET_VALUE, joined)

        # Missing credential environment variable is a fail-closed issue.
        with mock.patch.dict(os.environ, {}, clear=True):
            issues = verification._preflight_issues(safe_base, cfg, probe=False)
            self.assertTrue(any(issue.code == "credential_missing" for issue in issues))

        # Non-MariaDB versions are refused before any verification evidence.
        ok_profile = verification._normalize_profile(safe_base)
        with mock.patch.dict(os.environ, {"MI_SEC_TEST_PASSWORD": SECRET_VALUE}, clear=False):
            with mock.patch.object(verification, "_resolve_executable", return_value="mariadb"):
                with mock.patch.object(
                    verification,
                    "_run_process",
                    return_value=subprocess.CompletedProcess([], 0, stdout=b"8.0.36\n", stderr=b""),
                ):
                    with self.assertRaises(verification.VerificationError) as exc:
                        verification._query_version(ok_profile, cfg)
                    self.assertEqual(exc.exception.code, "not_mariadb_server")
                    self.assertEqual(exc.exception.exit_code, 4)
                with mock.patch.object(
                    verification,
                    "_run_process",
                    return_value=subprocess.CompletedProcess(
                        [], 0, stdout=b"10.11.6-MariaDB\n", stderr=b""
                    ),
                ):
                    self.assertEqual(verification._query_version(ok_profile, cfg), "10.11.6-MariaDB")


class FixtureModeConfigTests(_FixtureMixin):
    def test_fixture_mode_requires_marker_and_refuses_git_checkout(self) -> None:
        # Missing marker in a non-Git directory.
        with self.assertRaises(ConfigError):
            Config(repo_root=self.root, fixture_mode=True)

        # Marker + .git directory (ordinary checkout).
        (self.root / ".migration-index-fixture").write_text("fixture\n", encoding="utf-8")
        (self.root / ".git").mkdir()
        with self.assertRaises(ConfigError):
            Config(repo_root=self.root, fixture_mode=True)

        # Marker + .git file (linked worktree / submodule style checkout).
        (self.root / ".git").rmdir()
        (self.root / ".git").write_text("gitdir: ../somewhere\n", encoding="utf-8")
        with self.assertRaises(ConfigError):
            Config(repo_root=self.root, fixture_mode=True)

        # Remove .git: marker-only disposable directory is valid.
        (self.root / ".git").unlink()
        cfg = Config(repo_root=self.root, fixture_mode=True)
        self.assertTrue(cfg.fixture_mode)

        # load_config must enforce the same refusal from TOML.
        tool = self.root / "tools" / "migration_index"
        tool.mkdir(parents=True)
        config_path = tool / "config.toml"
        config_path.write_text(
            '[paths]\nmigrations_rel = "sql/migrations"\n[safety]\nfixture_mode = true\n',
            encoding="utf-8",
        )
        (self.root / ".git").mkdir()
        with self.assertRaises(ConfigError):
            config_mod.load_config(repo_root=self.root)
        config_path.write_text(
            '[paths]\nmigrations_rel = "sql/migrations"\n[safety]\nfixture_mode = "yes"\n',
            encoding="utf-8",
        )
        with self.assertRaises(ConfigError):
            config_mod.load_config(repo_root=self.root)


class ScopeAndPathSafetyTests(_FixtureMixin):
    def test_excluded_dirs_never_opened_and_merge_file_ignored(self) -> None:
        cfg = self.make_fixture()
        migrations = self.root / "sql" / "migrations"
        excluded_dirs = [
            migrations / "old_migrations",
            migrations / "archive",
            migrations / "nested" / "old_migrations",
            self.root / "sql" / "old_migrations",
        ]
        for directory in excluded_dirs:
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "canary_world.sql").write_text(
                migration_sql("20990101000000"), encoding="utf-8", newline="\n"
            )
        merge = migrations / "20260101000003_world_db_updates.sql"
        merge.write_text("-- merge file\nSELECT 1;\n", encoding="utf-8", newline="\n")
        external = self.root / "canary_external_world.sql"
        external.write_text(migration_sql("20990101000004"), encoding="utf-8", newline="\n")
        symlink = migrations / "20260101000005_world.sql"
        try:
            os.symlink(external, symlink)
            symlink_supported = True
        except (OSError, NotImplementedError):
            symlink_supported = False

        with audit_file_access() as accessed:
            discovered = discovery.discover(cfg)
            storage.build_index(cfg)
            self.assertTrue(storage.check_index(cfg).get("ok"))

        bad = _bad_access(accessed, extra_names=("canary_external_world.sql",))
        self.assertEqual(bad, [], f"excluded/symlink target paths were accessed: {bad!r}")
        names = sorted(Path(m.relpath).name for m in discovered.migrations)
        self.assertEqual(names, [f"{FIXTURE_ID_1}_world.sql", f"{FIXTURE_ID_2}_characters.sql"])
        ignored = {item["path"]: item["reason"] for item in discovered.ignored}
        self.assertEqual(
            ignored.get("sql/migrations/20260101000003_world_db_updates.sql"),
            "generated_merge_file_excluded",
        )
        if symlink_supported:
            self.assertNotIn(symlink.name, names)
            self.assertTrue(
                any(
                    item.get("path", "").endswith(symlink.name) and item.get("reason") == "symlink_rejected"
                    for item in discovered.ineligible
                )
            )

    def test_parser_and_validators_reject_escaped_or_symlink_paths(self) -> None:
        cfg = self.make_fixture()
        discovered = discovery.discover(cfg)
        legit = next(m for m in discovered.migrations if m.migration_id == f"{FIXTURE_ID_1}_world")
        external = self.root / "canary_escape_world.sql"
        external.write_text(migration_sql("20990101000009"), encoding="utf-8", newline="\n")

        escaped = copy.copy(legit)
        object.__setattr__(escaped, "path", str(external))
        external_sha = util.sha256_file(external)
        external_size = external.stat().st_size
        with audit_file_access() as accessed:
            with self.assertRaises(ScopeError):
                parser.parse_migration(escaped, cfg)
            with self.assertRaises(ScopeError):
                parser.parse_migration(
                    type(legit)(
                        migration_id="20990101000000_world",
                        native_id="20990101000000",
                        database="world",
                        stream="world",
                        filename="20990101000000_world.sql",
                        relpath="sql/migrations/../old_migrations/20990101000000_world.sql",
                        path=str(external),
                        order_index=1,
                        sha256=external_sha,
                        bytes=external_size,
                        strict_filename=True,
                    ),
                    cfg,
                )
        bad = _bad_access(accessed, extra_names=("canary_escape_world.sql",))
        self.assertEqual(bad, [], f"escaped path was read during parse: {bad!r}")

        active = self.root / "sql" / "migrations" / "20260101000009_world.sql"
        try:
            os.symlink(external, active)
        except (OSError, NotImplementedError):
            pass
        else:
            linked = type(legit)(
                migration_id="20260101000009_world",
                native_id="20260101000009",
                database="world",
                stream="world",
                filename=active.name,
                relpath=f"sql/migrations/{active.name}",
                path=str(active),
                order_index=1,
                sha256=external_sha,
                bytes=external_size,
                strict_filename=True,
            )
            with audit_file_access() as accessed:
                with self.assertRaises(ScopeError):
                    parser.parse_migration(linked, cfg)
            self.assertEqual(
                _bad_access(accessed, extra_names=("canary_escape_world.sql",)),
                [],
            )

        bad_paths = [
            "sql/migrations/../escape_world.sql",
            "sql/old_migrations/20260101000001_world.sql",
            "sql/migrations/old_migrations/20260101000001_world.sql",
            "sql/migrations/OLD_MIGRATIONS/20260101000001_world.sql",
            "sql/migrations/archive/20260101000001_world.sql",
            "sql/migrations/20260101000001_world_db_updates.sql",
            "sql/migrations/20260101000001_world.txt",
            "sql/characters.sql",
            "/sql/migrations/20260101000001_world.sql",
            "C:/sql/migrations/20260101000001_world.sql",
            "",
        ]
        for bad_path in bad_paths:
            with self.subTest(path=bad_path):
                with self.assertRaises(ScopeError):
                    util.validate_active_relpath(bad_path)
                with self.assertRaises(ScopeError):
                    transaction.validate_plan_active_path(cfg, bad_path)
        self.assertEqual(
            util.validate_active_relpath("sql/migrations/20260101000001_world.sql"),
            "sql/migrations/20260101000001_world.sql",
        )
        # Eligibility manifest rejects excluded/non-canonical/case-colliding keys.
        good_rel = f"sql/migrations/{FIXTURE_ID_1}_world.sql"
        good_sha = util.sha256_file(self.root / good_rel)
        manifest = {
            "schema_version": 1,
            "migrations": {
                "sql/migrations/old_migrations/20260101000001_world.sql": eligibility_entry(
                    "sql/migrations/old_migrations/20260101000001_world.sql", good_sha
                ),
                good_rel: eligibility_entry(good_rel, good_sha),
                good_rel.upper(): eligibility_entry(good_rel.upper(), good_sha),
            },
        }
        errors = eligibility.validate_eligibility(manifest, cfg)
        self.assertTrue(any("old_migrations" in e or "excluded" in e for e in errors), errors)
        self.assertTrue(any("case" in e.lower() or "collid" in e.lower() for e in errors), errors)

    def test_baseline_rows_not_indexed_and_excluded_baseline_paths_refused(self) -> None:
        def setup_baseline(root: Path) -> None:
            (root / "sql").mkdir(parents=True, exist_ok=True)
            (root / "sql" / "characters.sql").write_text(
                "CREATE TABLE `base_table` (`id` int NOT NULL, PRIMARY KEY (`id`)) ENGINE=InnoDB;\n"
                "INSERT INTO `base_table` VALUES (1, 'BASELINE_ROW_SECRET_9f3c');\n",
                encoding="utf-8",
                newline="\n",
            )
            (root / "sql" / "old_migrations").mkdir(parents=True, exist_ok=True)
            (root / "sql" / "old_migrations" / "baseline.sql").write_text(
                "CREATE TABLE `old_table` (`id` int);\n", encoding="utf-8", newline="\n"
            )

        cfg = self.make_fixture(extra_setup=setup_baseline)
        catalog = schema.build_schema_catalog(cfg)
        self.assertIn("base_table", catalog.get("characters", {}))
        serialized = util.canonical_json(catalog)
        self.assertNotIn("BASELINE_ROW_SECRET_9f3c", serialized)
        self.assertNotIn("INSERT INTO", serialized)

        with self.assertRaises(verification.VerificationError) as exc:
            verification.resolve_baseline_paths(
                {"baseline_paths": {"characters": "sql/old_migrations/baseline.sql"}}, cfg
            )
        self.assertEqual(exc.exception.code, "baseline_scope_rejected")
        self.assertEqual(exc.exception.exit_code, 4)

        with self.assertRaises(verification.VerificationError) as exc:
            verification._extra_config_hashes(
                {"config_inputs": ["sql/old_migrations/config.cnf"]}, cfg
            )
        self.assertEqual(exc.exception.code, "config_input_scope_rejected")
        self.assertEqual(exc.exception.exit_code, 4)

    def test_untrusted_plan_patch_and_id_paths_rejected(self) -> None:
        cfg = self.make_fixture()
        rel = f"sql/migrations/{FIXTURE_ID_1}_world.sql"
        target = self.root / rel
        before = target.read_bytes()
        after = migration_sql(
            FIXTURE_ID_1, body="UPDATE `fixture_items` SET `name` = 'changed' WHERE `id` = 1; "
        ).encode("utf-8")
        good_patch = editing.build_file_patch(rel, before, after)

        # Patch headers targeting another file must be rejected.
        wrong_target_patch = good_patch.replace(f"a/{rel}", "a/sql/migrations/other_world.sql", 1)
        with self.assertRaises(editing.EditError):
            editing.apply_unified_patch(rel, before, wrong_target_patch)
        traversal_patch = good_patch.replace(f"a/{rel}", "a/../outside_world.sql", 1)
        with self.assertRaises(editing.EditError):
            editing.apply_unified_patch(rel, before, traversal_patch)

        # Invalid plan paths are rejected before any filesystem action.
        base_entry = {
            "path": rel,
            "action": "modify",
            "before_sha256": util.sha256_bytes(before),
            "after_sha256": util.sha256_bytes(after),
            "patch": good_patch,
            "edits": [],
        }
        bad_plan_paths = [
            "sql/migrations/../escape_world.sql",
            "sql/migrations/old_migrations/20260101000001_world.sql",
            "/sql/migrations/20260101000001_world.sql",
            "C:/sql/migrations/20260101000001_world.sql",
            "sql/migrations/20260101000001_world_db_updates.sql",
        ]
        for bad_path in bad_plan_paths:
            with self.subTest(path=bad_path):
                entry = dict(base_entry)
                entry["path"] = bad_path
                plan = {
                    "files": [entry],
                    "affected_paths": [bad_path],
                    "before_hashes": {bad_path: entry["before_sha256"]},
                    "after_hashes": {bad_path: entry["after_sha256"]},
                }
                problems = editing.validate_plan_files(plan, cfg)
                self.assertTrue(problems, f"bad plan path accepted: {bad_path}")
                with self.assertRaises(editing.EditError):
                    editing.materialize_plan(plan, lambda p: before if p == rel else None)

        # Case-insensitive duplicate plan paths rejected.
        upper_rel = rel[: -len("world.sql")] + "WORLD.sql"
        upper_entry = dict(base_entry)
        upper_entry["path"] = upper_rel
        case_plan = {
            "files": [dict(base_entry), upper_entry],
            "affected_paths": [rel, upper_rel],
            "before_hashes": {rel: base_entry["before_sha256"], upper_rel: base_entry["before_sha256"]},
            "after_hashes": {rel: base_entry["after_sha256"], upper_rel: base_entry["after_sha256"]},
        }
        codes = {p.get("code") for p in editing.validate_plan_files(case_plan, cfg)}
        self.assertIn("duplicate_path_case_collision", codes)

        # Plan/transaction/history identifiers cannot escape state/history dirs.
        bad_plan = {"plan_id": "../../escape", "files": []}
        with self.assertRaises(consolidation.ConsolidationError):
            consolidation.save_plan(bad_plan, cfg)
        self.assertFalse((self.root / "tools" / "migration_index" / "escape.json").exists())
        with self.assertRaises(consolidation.ConsolidationError):
            consolidation.load_plan("../../escape", cfg)
        loaded, blocked = transaction.load_plan_artifact("../../escape", cfg)
        self.assertIsNone(loaded)
        self.assertIsInstance(blocked, dict)
        self.assertNotEqual(blocked.get("exit_code"), 0)
        hist = history.History(cfg)
        with self.assertRaises(ValueError):
            hist.transaction_dir("../../escape")
        with self.assertRaises(ValueError):
            hist.blob_path("../../escape")

        # CLI output path guard refuses active/excluded trees.
        with self.assertRaises(cli.CliError):
            cli._validate_output_path(cfg, str(self.root / "sql" / "migrations" / "out.json"))
        with self.assertRaises(cli.CliError):
            cli._validate_output_path(cfg, str(self.root / "sql" / "old_migrations" / "out.json"))
        allowed = cli._validate_output_path(cfg, str(self.root / "allowed_report.json"))
        self.assertEqual(allowed, (self.root / "allowed_report.json").resolve())


class ApprovalIntegrityAndEvidenceTests(_FixtureMixin):
    def test_no_force_cli_flags_and_actor_or_digest_bypass_blocked(self) -> None:
        def collect_options(parser_obj=None) -> set[str]:
            options: set[str] = set()

            def visit(p) -> None:
                for action in getattr(p, "_actions", []):
                    for option in getattr(action, "option_strings", []) or []:
                        options.add(str(option).lower())
                    choices = getattr(action, "choices", None)
                    if isinstance(choices, dict):
                        for child in choices.values():
                            visit(child)

            if parser_obj is not None:
                visit(parser_obj)
            return options

        options = collect_options(cli.build_parser())
        for forbidden in ("--force", "--bypass", "--override", "--skip-verification", "--unsafe", "--yes"):
            self.assertNotIn(forbidden, options)
        self.assertFalse(any("force" in opt or "bypass" in opt for opt in options), sorted(options))

        for bad_actor in ("", "   ", "agent", "Agent", "auto", "automatic", "bypass", "system", "bot", "ai"):
            self.assertIsNotNone(transaction.validate_actor_label(bad_actor), bad_actor)
        self.assertIsNone(transaction.validate_actor_label("owner"))

        cfg = self.make_fixture(eligible=[f"sql/migrations/{FIXTURE_ID_1}_world.sql"])
        storage.build_index(cfg)
        rel = f"sql/migrations/{FIXTURE_ID_1}_world.sql"
        plan = self.build_plan(
            cfg, rel, "UPDATE `fixture_items` SET `name` = 'edited' WHERE `id` = 1; "
        )
        profile = self.fixture_profile()
        result = verification.verify_plan(plan, profile, cfg)
        self.assertTrue(result.get("ok"), result)
        before_active = (self.root / rel).read_bytes()

        with mock.patch.dict(
            os.environ, {"MIGRATION_INDEX_FORCE": "1", "MIGRATION_INDEX_BYPASS": "1"}, clear=False
        ):
            wrong = transaction.apply_plan(
                plan["plan_id"], "0" * 64, cfg, actor_label="owner", reason="bypass attempt"
            )
            self.assertFalse(wrong.get("ok"))
            self.assertEqual(wrong.get("exit_code"), 4)
            bad_actor = transaction.apply_plan(
                plan["plan_id"], plan["plan_digest"], cfg, actor_label="agent", reason="agent attempt"
            )
            self.assertFalse(bad_actor.get("ok"))
            self.assertEqual(bad_actor.get("exit_code"), 4)
        self.assertEqual((self.root / rel).read_bytes(), before_active)
        events = history.History(cfg).events()
        self.assertFalse(any(e.get("event_type") in ("prepared", "applied", "committed") for e in events))

    def test_corrupt_plan_artifact_and_tampered_digest_detected(self) -> None:
        cfg = self.make_fixture(eligible=[f"sql/migrations/{FIXTURE_ID_1}_world.sql"])
        storage.build_index(cfg)
        rel = f"sql/migrations/{FIXTURE_ID_1}_world.sql"
        plan = self.build_plan(cfg, rel, "UPDATE `fixture_items` SET `name` = 'edited2' WHERE `id` = 1; ")
        plan_path = cfg.state_dir / "plans" / f"{plan['plan_id']}.json"
        original_plan = json.loads(plan_path.read_text(encoding="utf-8"))

        tampered = copy.deepcopy(original_plan)
        tampered["owner_reason"] = "tampered reason"
        plan_path.write_text(json.dumps(tampered, sort_keys=True) + "\n", encoding="utf-8")
        self.assertTrue(transaction.validate_plan_structure(tampered, cfg, ("manual-edit",)))
        with self.assertRaises(consolidation.ConsolidationError):
            consolidation.load_plan(plan["plan_id"], cfg)

        # apply_plan reloads from disk and rejects the tampered artifact.
        result = transaction.apply_plan(
            plan["plan_id"], plan["plan_digest"], cfg, actor_label="owner", reason="tampered"
        )
        self.assertFalse(result.get("ok"))
        self.assertNotEqual(result.get("exit_code"), 0)
        self.assertFalse(
            any(e.get("event_type") == "committed" for e in history.History(cfg).events())
        )

        # Stale config fingerprint is rejected.
        stale_cfg = Config(repo_root=self.root, fixture_mode=True, max_insert_rows=1)
        errors = transaction.validate_plan_structure(original_plan, stale_cfg, ("manual-edit",))
        self.assertTrue(any(e.get("code") == "plan_config_stale" for e in errors), errors)

        # Corrupt plan artifact JSON is reported as stale/missing without mutation.
        plan_path.write_text("{not valid json\n", encoding="utf-8")
        loaded, blocked = transaction.load_plan_artifact(plan["plan_id"], cfg)
        self.assertIsNone(loaded)
        self.assertIsInstance(blocked, dict)
        self.assertFalse(blocked.get("ok", True))
        self.assertEqual(blocked.get("exit_code"), 3)

    def test_verification_evidence_corpus_plan_and_blob_binding(self) -> None:
        cfg = self.make_fixture(eligible=[f"sql/migrations/{FIXTURE_ID_1}_world.sql"])
        storage.build_index(cfg)
        rel = f"sql/migrations/{FIXTURE_ID_1}_world.sql"
        plan = self.build_plan(cfg, rel, "UPDATE `fixture_items` SET `name` = 'edited3' WHERE `id` = 1; ")
        profile = self.fixture_profile()
        verified = verification.verify_plan(plan, profile, cfg)
        self.assertTrue(verified.get("ok"), verified)
        evidence = verification.load_verification(plan["plan_digest"], cfg)
        self.assertIsInstance(evidence, dict)
        self.assertTrue(verification.verification_is_valid_for(evidence, plan, cfg))
        self.assertIsNone(verification.load_verification("0" * 64, cfg))

        errors = transaction.validate_verification_evidence(
            evidence, plan, cfg, current_corpus_digest="f" * 64
        )
        self.assertTrue(any(e.get("code") == "verification_corpus_stale" for e in errors), errors)

        # Tampered evidence digest fails shape validation and load.
        corrupt = dict(evidence)
        corrupt["verified"] = False
        self.assertFalse(verification._validate_evidence_shape(corrupt))
        evidence_path = cfg.state_dir / "verifications" / f"{plan['plan_digest']}.json"
        evidence_path.write_text(json.dumps(corrupt, sort_keys=True), encoding="utf-8")
        self.assertIsNone(verification.load_verification(plan["plan_digest"], cfg))

        # Journal and blob integrity: corrupt blob/journal are detected.
        hist = history.History(cfg)
        hist.ensure_initial_snapshot(cfg, discovery.discover(cfg))
        sha = hist.put_blob(b"security-blob-bytes\n")
        self.assertEqual(hist.get_blob(sha), b"security-blob-bytes\n")
        hist.append_event(
            "observed_drift",
            actor_label="system",
            reason="security blob integrity probe",
            before_blobs=[
                {
                    "path": rel,
                    "sha256": sha,
                    "bytes": 20,
                    "present": True,
                    "missing_preimage": False,
                }
            ],
        )
        self.assertTrue(hist.verify().get("ok"), hist.verify())
        hist.blob_path(sha).write_bytes(b"corrupted\n")
        verdict = hist.verify()
        self.assertFalse(verdict.get("ok", True), verdict)
        self.assertTrue(any(e.get("code") == "blob_hash_mismatch" for e in verdict.get("errors", [])), verdict)
        journal_before = hist.journal_path.read_bytes()
        text = journal_before.decode("utf-8")
        journal_tampered = text.replace("initial_snapshot", "tampered_snapshot", 1)
        self.assertNotEqual(journal_tampered, text)
        hist.journal_path.write_text(journal_tampered, encoding="utf-8", newline="\n")
        self.assertFalse(hist.verify().get("ok", True))

    # ------------------------------------------------------------------
    # Known confirmed defects (reported to the lead; kept as expected
    # failures so the security suite stays green until they are fixed).
    # ------------------------------------------------------------------
    def test_eligibility_gate_must_assess_plan_files_not_plan_supplied_paths(self) -> None:
        """Defect D1: plan-supplied eligibility_paths can redirect the gate to a decoy."""
        rel1 = f"sql/migrations/{FIXTURE_ID_1}_world.sql"
        rel2 = f"sql/migrations/{FIXTURE_ID_2}_characters.sql"
        cfg = self.make_fixture(eligible=[rel1])
        storage.build_index(cfg)
        plan = self.build_plan(
            cfg, rel2, "UPDATE `fixture_items` SET `name` = 'ineligible' WHERE `id` = 1; "
        )
        plan["eligibility_paths"] = [
            {"path": rel1, "sha256": util.sha256_file(self.root / rel1)}
        ]
        consolidation.save_plan(plan, cfg)
        verified = verification.verify_plan(plan, self.fixture_profile(), cfg)
        self.assertTrue(verified.get("ok"), verified)
        result = transaction.apply_plan(
            plan["plan_id"], plan["plan_digest"], cfg, actor_label="owner", reason="eligibility probe"
        )
        self.assertFalse(
            result.get("ok"),
            "ineligible plan file was applied because eligibility_paths named an eligible decoy",
        )

    def test_apply_rejects_evidence_with_static_runtime_mismatches(self) -> None:
        """Defect D2: transaction validation ignores static_vs_runtime_mismatches."""
        rel1 = f"sql/migrations/{FIXTURE_ID_1}_world.sql"
        cfg = self.make_fixture(eligible=[rel1])
        storage.build_index(cfg)
        plan = self.build_plan(
            cfg, rel1, "UPDATE `fixture_items` SET `name` = 'static-mismatch' WHERE `id` = 1; "
        )
        verified = verification.verify_plan(plan, self.fixture_profile(), cfg)
        self.assertTrue(verified.get("ok"), verified)
        evidence_path = cfg.state_dir / "verifications" / f"{plan['plan_digest']}.json"
        evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
        evidence["static_vs_runtime_mismatches"] = [{"kind": "probe_static_mismatch"}]
        evidence["verification_digest"] = verification._verification_digest(evidence)
        evidence_path.write_text(json.dumps(evidence, sort_keys=True), encoding="utf-8")
        result = transaction.apply_plan(
            plan["plan_id"], plan["plan_digest"], cfg, actor_label="owner", reason="static mismatch probe"
        )
        self.assertFalse(
            result.get("ok"),
            "apply accepted evidence carrying static_vs_runtime_mismatches",
        )


if __name__ == "__main__":
    unittest.main()
