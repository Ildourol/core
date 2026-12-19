"""Unit tests for verification profiles, fixture path, comparison and evidence.

No real MariaDB server/client, SQL execution, migration file modification or
production ledger is used.  Process interaction is exercised with fakes only.
"""

from __future__ import annotations

from collections import Counter
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

from migration_index.config import Config
from migration_index import verification as v
from migration_index.sqlsplit import split_native


def write_file(path: Path, data: bytes | str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        path.write_text(data, encoding="utf-8", newline="\n")
    else:
        path.write_bytes(data)
    return path


def make_cfg(root: Path, *, fixture_mode: bool = False) -> Config:
    return Config(
        repo_root=root,
        fixture_mode=fixture_mode,
        state_rel="state",
        generated_rel="generated",
        history_rel="history",
        eligibility_rel="eligibility.json",
        suppressions_rel="suppressions.json",
        schema_catalog_rel="generated/schema_catalog.json",
    )


def make_repo(root: Path, *, fixture_mode: bool = False, with_baselines: bool = True) -> Config:
    write_file(root / "sql" / "migrations" / "20260101000000_world.sql", "-- fixture migration\n")
    if fixture_mode:
        write_file(root / ".migration-index-fixture", "fixture\n")
    if with_baselines:
        write_file(root / "sql" / "characters.sql", "-- characters baseline\n")
        write_file(root / "sql" / "logon.sql", "-- logon baseline\n")
        write_file(root / "sql" / "logs.sql", "-- logs baseline\n")
        write_file(root / "sql" / "world.sql", "-- world baseline\n")
    return make_cfg(root, fixture_mode=fixture_mode)


def write_profile(root: Path, name: str, data: dict, *, ext: str = ".json") -> Path:
    path = root / "profiles" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if ext == ".json":
        path.write_text(json.dumps(data), encoding="utf-8", newline="\n")
    else:
        # tiny flat TOML writer for tests
        lines = []
        for key, value in data.items():
            if isinstance(value, str):
                lines.append(f'{key} = "{value}"')
            elif isinstance(value, bool):
                lines.append(f"{key} = {'true' if value else 'false'}")
            else:
                lines.append(f"{key} = {value}")
        path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return path


def mariadb_profile_dict(client: str, **overrides) -> dict:
    data = {
        "kind": "mariadb-disposable",
        "disposable": True,
        "host": "127.0.0.1",
        "port": 3306,
        "user": "mi_verify_user",
        "password_env": "MI_TEST_DB_PASSWORD",
        "database_prefix": "mi_verify",
        "client": client,
        "runner_mode": "client-emulation",
        "baseline_paths": {"world": "sql/world.sql"},
    }
    data.update(overrides)
    return data


def dummy_executable(root: Path, name: str = "fake_mariadb") -> str:
    path = root / name
    path.write_bytes(b"fake-executable")
    return str(path)


def make_plan(
    cfg: Config,
    *,
    files: list[dict] | None = None,
    plan_kind: str = "consolidation",
    expected_differences: list[dict] | None = None,
    plan_id: str = "plan_test_1",
) -> dict:
    from migration_index.discovery import discover

    files = list(files or [])
    plan = {
        "plan_id": plan_id,
        "plan_kind": plan_kind,
        "schema_version": 1,
        "tool_version": "0.1.0",
        "created_at": "2026-12-19T00:00:00Z",
        "target_head": "0" * 40,
        "active_corpus_digest": discover(cfg).corpus_digest(),
        "config_fingerprint": cfg.config_fingerprint,
        "schema_fingerprint": {},
        "candidate_ids": [],
        "strategy": "test",
        "target": None,
        "files": files,
        "affected_paths": [item["path"] for item in files],
        "before_hashes": {
            item["path"]: item["before_sha256"]
            for item in files
            if item.get("before_sha256") is not None
        },
        "after_hashes": {
            item["path"]: item["after_sha256"]
            for item in files
            if item.get("after_sha256") is not None
        },
        "intended_effects": [],
        "expected_differences": expected_differences if expected_differences is not None else [],
        "eligibility_evidence": {},
        "dependency_analysis": {},
        "verification_requirements": [],
        "verification_required": True,
        "rollback_feasibility": {},
        "owner_reason": "unit test",
        "approval_scope": "single-plan-bound",
        "created_by": "test",
    }
    plan["plan_digest"] = v._plan_digest(plan)
    return plan


class FakeEditing:
    def __init__(self, materialized=None, error: Exception | None = None):
        self.materialized = materialized
        self.error = error

    def materialize_plan(self, plan, read_current):
        if self.error is not None:
            raise self.error
        if callable(self.materialized):
            return self.materialized(plan, read_current)
        return dict(self.materialized or {})


def completed(cmd, returncode=0, stdout=b"", stderr=b""):
    return subprocess.CompletedProcess(cmd, returncode, stdout, stderr)


def snapshot_table(rows, column_names=("id", "name"), **overrides) -> dict:
    cols = list(column_names)
    lines = Counter(v._encode_row_line(row, columns=cols) for row in rows)
    entry = {
        "table_type": "BASE TABLE",
        "engine": "InnoDB",
        "collation": "utf8mb4_general_ci",
        "auto_increment": None,
        "create": "CREATE TABLE `t` (`id` int NOT NULL, `name` varchar(20)) ENGINE=InnoDB",
        "columns": [["t", col, str(i + 1)] for i, col in enumerate(cols)],
        "indexes": [],
        "constraints": [[], [], []],
        "column_names": cols,
        "column_types": {col: "varchar" for col in cols},
        "rows": lines,
        "row_count": sum(lines.values()),
        "row_digest": v.sha256_text("\n".join(sorted(lines))),
    }
    entry.update(overrides)
    return entry


def snapshot(tables: dict | None = None, **overrides) -> dict:
    data = {
        "stream": "world",
        "tables": tables or {},
        "views": [],
        "triggers": [],
        "routines": [],
        "events": [],
    }
    data.update(overrides)
    return data


class ProfileLoadingTests(unittest.TestCase):
    def test_json_and_toml_profiles_and_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = make_cfg(root)
            raw = mariadb_profile_dict("mariadb", database_prefix="mi_verify")
            raw.pop("runner_mode")
            path = write_profile(root, "p.json", raw)
            profile = v.load_profile(path, cfg)
            self.assertEqual(profile["kind"], "mariadb-disposable")
            self.assertTrue(profile["disposable"])
            self.assertEqual(profile["host"], "127.0.0.1")
            self.assertEqual(profile["port"], 3306)
            self.assertEqual(profile["database_prefix"], "mi_verify")
            self.assertEqual(profile["client"], "mariadb")
            self.assertEqual(profile["dump_client"], "mariadb-dump")
            self.assertEqual(profile["runner_mode"], "client-emulation")
            self.assertEqual(profile["baseline_paths"], {"world": "sql/world.sql"})
            self.assertEqual(profile["config_inputs"], [])
            self.assertFalse(profile["keep_databases"])

            toml_path = write_profile(
                root,
                "p.toml",
                {
                    "kind": "mariadb-disposable",
                    "disposable": True,
                    "user": "u",
                    "password_env": "MI_TEST_DB_PASSWORD",
                },
                ext=".toml",
            )
            toml_profile = v.load_profile(toml_path, cfg)
            self.assertEqual(toml_profile["user"], "u")
            self.assertEqual(toml_profile["port"], 3306)

            # Unknown extension: try JSON then TOML.
            unknown = write_profile(
                root,
                "p.profile",
                {"kind": "fixture", "disposable": True},
                ext=".toml",
            )
            unknown_loaded = v.load_profile(unknown, cfg)
            self.assertEqual(unknown_loaded["kind"], "fixture")

    def test_inline_password_fields_are_rejected_without_leaking_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = make_cfg(root)
            secret = "INLINE_SECRET_VALUE_12345"
            for raw in (
                {**mariadb_profile_dict("mariadb"), "password": secret},
                {**mariadb_profile_dict("mariadb"), "mariadb": {"password": secret}},
                {**mariadb_profile_dict("mariadb"), "db_passwd": secret},
            ):
                with self.subTest(raw=raw):
                    path = write_profile(root, "bad.json", raw)
                    with self.assertRaises(v.VerificationError) as ctx:
                        v.load_profile(path, cfg)
                    self.assertEqual(ctx.exception.exit_code, 2)
                    self.assertEqual(ctx.exception.code, "inline_password_rejected")
                    self.assertNotIn(secret, str(ctx.exception))
                    self.assertNotIn(secret, ctx.exception.message)
            ok_path = write_profile(
                root,
                "ok.json",
                {**mariadb_profile_dict("mariadb"), "password_env": "MI_TEST_DB_PASSWORD"},
            )
            profile = v.load_profile(ok_path, cfg)
            self.assertEqual(profile["password_env"], "MI_TEST_DB_PASSWORD")

    def test_invalid_profile_syntax_does_not_echo_secret(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = make_cfg(root)
            path = root / "broken.json"
            path.write_text('{"password": "LEAK_ME_NOT", bad}', encoding="utf-8")
            with self.assertRaises(v.VerificationError) as ctx:
                v.load_profile(path, cfg)
            self.assertEqual(ctx.exception.exit_code, 2)
            self.assertNotIn("LEAK_ME_NOT", str(ctx.exception))
            missing = root / "missing.json"
            with self.assertRaises(v.VerificationError) as ctx2:
                v.load_profile(missing, cfg)
            self.assertEqual(ctx2.exception.exit_code, 2)


class PreflightTests(unittest.TestCase):
    def _profile(self, **overrides):
        raw = mariadb_profile_dict(overrides.pop("client", "mariadb"), **overrides)
        return v._normalize_profile(raw)

    def test_static_preflight_rejections_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(
            os.environ, {"MI_TEST_DB_PASSWORD": "SECRET_PREFLIGHT_PW"}, clear=False
        ):
            root = Path(tmp)
            cfg = make_repo(root)
            self.assertIn(
                "non-local",
                " ".join(v.preflight_profile(self._profile(host="db.example.com"), cfg)),
            )
            self.assertIn(
                "disposable",
                " ".join(v.preflight_profile(self._profile(disposable=False), cfg)),
            )
            self.assertIn(
                "database_prefix",
                " ".join(v.preflight_profile(self._profile(database_prefix="world"), cfg)),
            )
            self.assertIn(
                "database_prefix",
                " ".join(v.preflight_profile(self._profile(database_prefix="mi_verify_world"), cfg)),
            )
            prod_profile = self._profile(client="definitely_missing_binary")
            prod_profile["database"] = "mangos"
            self.assertIn(
                "production-like",
                " ".join(v.preflight_profile(prod_profile, cfg)),
            )
            self.assertIn(
                "credential environment variable",
                " ".join(
                    v.preflight_profile(
                        self._profile(password_env="MI_DOES_NOT_EXIST_ENV"), cfg
                    )
                ),
            )
            profile_missing_client = self._profile(client="definitely_missing_mariadb_binary_xyz")
            errors = v.preflight_profile(profile_missing_client, cfg)
            self.assertTrue(any("client executable not found" in e for e in errors), errors)
            self.assertFalse(any("SECRET_PREFLIGHT_PW" in e for e in errors))
            self.assertIn(
                "fixture verification profile is refused",
                " ".join(
                    v.preflight_profile(
                        v._normalize_profile({"kind": "fixture", "disposable": True}), cfg
                    )
                ),
            )
            self.assertIn(
                "password_env",
                " ".join(v.preflight_profile(self._profile(password_env="bad name"), cfg)),
            )
            self.assertIn(
                "password_env",
                " ".join(v.preflight_profile(self._profile(password_env=""), cfg)),
            )
            self.assertIn(
                "user",
                " ".join(v.preflight_profile(self._profile(user=""), cfg)),
            )
            self.assertIn(
                "runner_mode",
                " ".join(
                    v.preflight_profile(
                        self._profile(runner_mode="mangosd", runner_command=None), cfg
                    )
                ),
            )
            missing_baseline = self._profile(
                baseline_paths={"world": "sql/no_such_world.sql"}
            )
            errors = v.preflight_profile(missing_baseline, cfg)
            self.assertTrue(any("baseline" in e for e in errors), errors)

            # Inline password supplied directly to preflight is also refused.
            raw_inline = dict(mariadb_profile_dict("mariadb"))
            raw_inline["password"] = "INLINE_SECRET_999"
            errors = v.preflight_profile(raw_inline, cfg)
            self.assertTrue(any("inline password" in e for e in errors), errors)
            self.assertFalse(any("INLINE_SECRET_999" in e for e in errors))

    def test_preflight_ok_with_local_fake_mariadb_and_secret_env(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(
            os.environ, {"MI_TEST_DB_PASSWORD": "SECRET_PW_OK"}, clear=False
        ):
            root = Path(tmp)
            cfg = make_repo(root)
            client = dummy_executable(root)
            profile = self._profile(client=client)
            calls = []

            def fake_run(cmd, **kwargs):
                calls.append((list(cmd), dict(kwargs)))
                return completed(cmd, 0, b"10.11.6-MariaDB\n")

            with mock.patch.object(v, "_run_process", side_effect=fake_run):
                errors = v.preflight_profile(profile, cfg)
            self.assertEqual(errors, [])
            self.assertEqual(len(calls), 1)
            cmd, kwargs = calls[0]
            self.assertIsInstance(cmd, list)
            self.assertIn("SELECT VERSION();", cmd)
            self.assertNotIn("SECRET_PW_OK", " ".join(cmd))
            self.assertEqual(kwargs["env"]["MYSQL_PWD"], "SECRET_PW_OK")
            self.assertIs(kwargs.get("shell"), False)

    def test_preflight_rejects_mysql_and_redacts_connection_failure(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(
            os.environ, {"MI_TEST_DB_PASSWORD": "SECRET_PW_REDACT"}, clear=False
        ):
            root = Path(tmp)
            cfg = make_repo(root)
            client = dummy_executable(root)
            profile = self._profile(client=client)
            with mock.patch.object(
                v, "_run_process", return_value=completed([], 0, b"8.0.36\n")
            ):
                errors = v.preflight_profile(profile, cfg)
            self.assertEqual(len(errors), 1)
            self.assertIn("not MariaDB", errors[0])

            shown_secret = "SECRET_PW_REDACT"
            with mock.patch.object(
                v,
                "_run_process",
                return_value=completed(
                    [], 1, b"", f"ERROR 2002: Can't connect using {shown_secret}".encode()
                ),
            ):
                errors = v.preflight_profile(profile, cfg)
            self.assertEqual(len(errors), 1)
            self.assertIn("MariaDB server unavailable", errors[0])
            self.assertNotIn(shown_secret, errors[0])
            self.assertIn("***", errors[0])

    def test_preflight_tar_missing_for_world_archive(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(
            os.environ, {"MI_TEST_DB_PASSWORD": "SECRET_PW_TAR"}, clear=False
        ):
            root = Path(tmp)
            cfg = make_repo(root, with_baselines=False)
            write_file(root / "sql" / "characters.sql", "-- chars\n")
            write_file(root / "sql" / "logon.sql", "-- logon\n")
            write_file(root / "sql" / "logs.sql", "-- logs\n")
            write_file(root / "sql" / "world_full_test.7z", b"not really 7z")
            write_file(root / "sql" / "turtle" / "world_full_test.7z", b"not really 7z")
            client = dummy_executable(root)
            profile = v._normalize_profile(
                mariadb_profile_dict(client, baseline_paths={})
            )
            with mock.patch.object(v, "_resolve_tar_executable", return_value=None):
                errors = v.preflight_profile(profile, cfg)
            self.assertTrue(any("bsdtar/tar" in e for e in errors), errors)

    def test_disposable_database_name_safety(self):
        profile = v._normalize_profile(mariadb_profile_dict("mariadb"))
        names = v.make_disposable_database_names(profile, "abc12345")
        for stream in v.STREAMS:
            for side in ("original", "candidate"):
                name = names[stream][side]
                self.assertTrue(name.startswith("mi_verify_"))
                self.assertIn("_abc12345_", name)
        for bad in ("world", "characters", "mangos_verify", "mi_verify_world", "mysql"):
            with self.subTest(bad=bad):
                with self.assertRaises(v.VerificationError) as ctx:
                    v.make_disposable_database_names(
                        v._normalize_profile(
                            mariadb_profile_dict("mariadb", database_prefix=bad)
                        ),
                        "abc12345",
                    )
                self.assertEqual(ctx.exception.exit_code, 4)
        with self.assertRaises(v.VerificationError):
            v._drop_database_sql("world", "mi_verify_")
        self.assertEqual(
            v._drop_database_sql("mi_verify_abc_world_orig", "mi_verify_"),
            "DROP DATABASE IF EXISTS `mi_verify_abc_world_orig`;",
        )


class ClientAndProcessTests(unittest.TestCase):
    def test_build_client_command_has_no_password_and_uses_argv_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = make_cfg(root)
            client = dummy_executable(root)
            profile = v._normalize_profile(
                mariadb_profile_dict(
                    client,
                    host="localhost",
                    port=3307,
                    user="verify_user",
                    database_prefix="mi_verify",
                )
            )
            with mock.patch.dict(os.environ, {"MI_TEST_DB_PASSWORD": "SECRET_ARG"}, clear=False):
                query_cmd = v.build_client_command(
                    profile,
                    cfg,
                    database="mi_verify_x_world_orig",
                    query=True,
                    sql="SELECT VERSION();",
                )
                stdin_cmd = v.build_client_command(
                    profile, cfg, database="mi_verify_x_world_cand"
                )
            self.assertNotIn("SECRET_ARG", " ".join(query_cmd))
            self.assertNotIn("password", " ".join(query_cmd).lower().replace("--no-defaults", ""))
            self.assertEqual(query_cmd[0], client)
            self.assertEqual(query_cmd[1], "--no-defaults")
            self.assertIn("--host=localhost", query_cmd)
            self.assertIn("--port=3307", query_cmd)
            self.assertIn("--user=verify_user", query_cmd)
            self.assertIn("--batch", query_cmd)
            self.assertIn("--skip-column-names", query_cmd)
            self.assertEqual(query_cmd[-1], "mi_verify_x_world_orig")
            self.assertEqual(
                query_cmd[query_cmd.index("-e") + 1], "SELECT VERSION();"
            )
            self.assertNotIn("-e", stdin_cmd)
            self.assertEqual(stdin_cmd[-1], "mi_verify_x_world_cand")

    def test_run_client_env_no_shell_and_secret_redaction(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(
            os.environ, {"MI_TEST_DB_PASSWORD": "TOPSECRET_PASSWORD_123"}, clear=False
        ):
            root = Path(tmp)
            cfg = make_cfg(root)
            client = dummy_executable(root)
            profile = v._normalize_profile(mariadb_profile_dict(client))
            calls = []

            def fake_run(cmd, **kwargs):
                calls.append((list(cmd), dict(kwargs)))
                return completed(
                    cmd,
                    1,
                    b"",
                    b"ERROR 1045: Access denied for user using TOPSECRET_PASSWORD_123",
                )

            with mock.patch.object(v, "_run_process", side_effect=fake_run):
                result = v.run_client(
                    profile, cfg, sql="SELECT 1;", query=True, check=False
                )
                self.assertEqual(result.returncode, 1)
                with self.assertRaises(v.VerificationError) as ctx:
                    v.run_client(profile, cfg, sql="SELECT 1;", query=True, check=True)
            self.assertEqual(ctx.exception.exit_code, 5)
            self.assertNotIn("TOPSECRET_PASSWORD_123", str(ctx.exception))
            self.assertIn("***", str(ctx.exception))
            cmd, kwargs = calls[0]
            self.assertNotIn("TOPSECRET_PASSWORD_123", " ".join(cmd))
            self.assertNotIn("--password", " ".join(cmd))
            self.assertEqual(kwargs["env"]["MYSQL_PWD"], "TOPSECRET_PASSWORD_123")
            self.assertIs(kwargs.get("shell"), False)
            self.assertGreater(kwargs["timeout"], 0)

    def test_run_client_missing_credential_env_exit_5(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = make_cfg(root)
            client = dummy_executable(root)
            profile = v._normalize_profile(
                mariadb_profile_dict(client, password_env="MI_MISSING_ENV_XYZ")
            )
            clean = {k: val for k, val in os.environ.items() if k != "MI_MISSING_ENV_XYZ"}
            with mock.patch.dict(os.environ, clean, clear=True):
                with self.assertRaises(v.VerificationError) as ctx:
                    v.run_client(profile, cfg, sql="SELECT 1;", query=True)
            self.assertEqual(ctx.exception.exit_code, 5)
            self.assertIn("MI_MISSING_ENV_XYZ", ctx.exception.message)

    def test_run_client_timeout_and_query_version(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(
            os.environ, {"MI_TEST_DB_PASSWORD": "SECRET_TIMEOUT"}, clear=False
        ):
            root = Path(tmp)
            cfg = make_cfg(root)
            client = dummy_executable(root)
            profile = v._normalize_profile(mariadb_profile_dict(client))
            with mock.patch.object(
                v,
                "_run_process",
                side_effect=subprocess.TimeoutExpired(cmd=["mariadb"], timeout=1),
            ):
                with self.assertRaises(v.VerificationError) as ctx:
                    v.run_client(profile, cfg, sql="SELECT 1;", query=True)
            self.assertEqual(ctx.exception.exit_code, 5)
            self.assertIn("timed out", ctx.exception.message)

            with mock.patch.object(
                v,
                "_run_process",
                return_value=completed([], 0, b"10.6.17-MariaDB-0ubuntu0.22.04.1\n"),
            ):
                self.assertEqual(v._query_version(profile, cfg), "10.6.17-MariaDB-0ubuntu0.22.04.1")
            with mock.patch.object(
                v, "_run_process", return_value=completed([], 0, b"5.7.44-log\n")
            ):
                with self.assertRaises(v.VerificationError) as ctx2:
                    v._query_version(profile, cfg)
            self.assertEqual(ctx2.exception.exit_code, 4)

    def test_world_archive_pipeline_uses_tar_and_client_without_shell(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(
            os.environ, {"MI_TEST_DB_PASSWORD": "SECRET_PIPE"}, clear=False
        ):
            root = Path(tmp)
            cfg = make_cfg(root)
            client = dummy_executable(root)
            archive = root / "world_full_test.7z"
            archive.write_bytes(b"fake7z")
            profile = v._normalize_profile(mariadb_profile_dict(client))
            popen_calls = []

            class FakeTarProc:
                def __init__(self):
                    self.stdout = io.BytesIO(b"CREATE TABLE t (id int);\n")
                    self.stderr = io.BytesIO(b"")
                    self._rc = 0

                def poll(self):
                    return self._rc

                def wait(self, timeout=None):
                    return self._rc

                def kill(self):
                    self._rc = -9

            class FakeClientProc:
                def __init__(self, stdin):
                    self.stdin = stdin
                    self.received = b""
                    self.returncode = 0
                    self._rc = 0

                def communicate(self, timeout=None):
                    # The parent closes its copy of tar's stdout after starting
                    # the client; use the captured payload for the fake pipe.
                    try:
                        self.received = self.stdin.read()
                    except ValueError:
                        self.received = b"CREATE TABLE t (id int);\n"
                    return b"", b""

                def poll(self):
                    return self._rc

                def kill(self):
                    self._rc = -9

            def fake_popen(cmd, **kwargs):
                popen_calls.append((list(cmd), dict(kwargs)))
                if len(popen_calls) == 1:
                    return FakeTarProc()
                return FakeClientProc(kwargs.get("stdin"))

            with mock.patch.object(v, "_resolve_tar_executable", return_value="tar"), \
                 mock.patch.object(v, "_popen_process", side_effect=fake_popen):
                v._load_world_archive(profile, cfg, archive, "mi_verify_abc_world_orig")
            self.assertEqual(len(popen_calls), 2)
            tar_cmd, tar_kwargs = popen_calls[0]
            cli_cmd, cli_kwargs = popen_calls[1]
            self.assertEqual(tar_cmd, ["tar", "-xOf", str(archive)])
            self.assertEqual(cli_cmd[0], client)
            self.assertEqual(cli_cmd[-1], "mi_verify_abc_world_orig")
            self.assertIs(tar_kwargs.get("shell"), False)
            self.assertIs(cli_kwargs.get("shell"), False)
            self.assertNotIn("MYSQL_PWD", tar_kwargs["env"])
            self.assertEqual(cli_kwargs["env"]["MYSQL_PWD"], "SECRET_PIPE")
            self.assertNotIn("SECRET_PIPE", " ".join(cli_cmd))


class FixtureVerificationTests(unittest.TestCase):
    def _fixture_setup(self, tmp: str, *, before=b"SELECT 1;\n", after=b"SELECT 1;\n-- ok\n"):
        root = Path(tmp)
        cfg = make_repo(root, fixture_mode=True, with_baselines=False)
        rel = "sql/migrations/20260101000000_world.sql"
        write_file(root / rel, before)
        file_entry = {
            "path": rel,
            "action": "modify",
            "before_sha256": v.sha256_bytes(before),
            "after_sha256": v.sha256_bytes(after),
            "patch": "--- a\n+++ b\n",
            "edits": [],
        }
        plan = make_plan(cfg, files=[file_entry], plan_kind="consolidation")
        profile_path = write_profile(
            root, "profile.json", {"kind": "fixture", "disposable": True}
        )
        return root, cfg, rel, file_entry, plan, profile_path, after

    def test_fixture_verification_success_disclaimer_and_static_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, cfg, rel, file_entry, plan, profile_path, after = self._fixture_setup(tmp)
            editing = FakeEditing({rel: after})
            with mock.patch.object(v, "_editing_module", return_value=editing):
                result = v.verify_plan(plan, profile_path, cfg)
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["exit_code"], 0)
            evidence = result["evidence"]
            self.assertEqual(evidence["verification_kind"], "fixture-synthetic")
            self.assertFalse(evidence["runtime_verified"])
            self.assertTrue(evidence["verified"])
            self.assertEqual(evidence["plan_digest"], plan["plan_digest"])
            self.assertIn("not mariadb runtime evidence", evidence["disclaimer"].lower())
            self.assertIn("no mariadb", evidence["disclaimer"].lower())
            self.assertTrue(evidence["environment"]["fixture_mode"])
            # evidence exists and is loaded/digest-valid
            path = Path(result["evidence_path"])
            self.assertTrue(path.is_file())
            self.assertEqual(path.parent, cfg.state_dir / "verifications")
            self.assertEqual(path.name, f"{plan['plan_digest']}.json")
            loaded = v.load_verification(plan["plan_digest"], cfg)
            self.assertEqual(loaded, evidence)
            self.assertTrue(v.verification_is_valid_for(loaded, plan, cfg))
            # Active file was never modified and no SQL was executed.
            self.assertEqual((root / rel).read_bytes(), b"SELECT 1;\n")
            self.assertIn("fixture-synthetic", json.dumps(evidence))

    def test_fixture_preflight_rejected_in_real_repo_no_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = make_repo(root, fixture_mode=False, with_baselines=False)
            plan = make_plan(cfg)
            profile_path = write_profile(
                root, "profile.json", {"kind": "fixture", "disposable": True}
            )
            result = v.verify_plan(plan, profile_path, cfg)
            self.assertFalse(result["ok"])
            self.assertEqual(result["exit_code"], 4)
            self.assertIsNone(result["evidence"])
            self.assertFalse(any((cfg.state_dir / "verifications").glob("*.json")))
            self.assertIn(
                "fixture", " ".join(v.preflight_profile(
                    v._normalize_profile({"kind": "fixture", "disposable": True}), cfg
                )).lower()
            )

    def test_fixture_before_hash_mismatch_writes_unverified_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, cfg, rel, file_entry, plan, profile_path, after = self._fixture_setup(tmp)
            # External edit after the plan was built.
            write_file(root / rel, b"SELECT 1;\n-- external edit\n")
            editing = FakeEditing({rel: after})
            with mock.patch.object(v, "_editing_module", return_value=editing):
                result = v.verify_plan(plan, profile_path, cfg)
            self.assertFalse(result["ok"])
            self.assertEqual(result["exit_code"], 1)
            self.assertTrue(result["evidence"]["verified"] is False)
            self.assertFalse(result["evidence"]["runtime_verified"])
            kinds = [m["kind"] for m in result["mismatches"]]
            self.assertIn("before_hash_mismatch", kinds)
            self.assertFalse(v.verification_is_valid_for(result["evidence"], plan, cfg))

    def test_fixture_after_hash_mismatch_and_materialization_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, cfg, rel, file_entry, plan, profile_path, after = self._fixture_setup(tmp)
            editing = FakeEditing({rel: b"tampered"})
            with mock.patch.object(v, "_editing_module", return_value=editing):
                result = v.verify_plan(plan, profile_path, cfg)
            self.assertFalse(result["ok"])
            self.assertEqual(result["exit_code"], 1)
            kinds = [m["kind"] for m in result["mismatches"]]
            self.assertIn("after_hash_mismatch", kinds)
            self.assertFalse(result["evidence"]["verified"])

            editing_fail = FakeEditing(error=RuntimeError("patch context mismatch"))
            with mock.patch.object(v, "_editing_module", return_value=editing_fail):
                result2 = v.verify_plan(plan, profile_path, cfg)
            self.assertFalse(result2["ok"])
            self.assertEqual(result2["exit_code"], 1)
            kinds2 = [m["kind"] for m in result2["mismatches"]]
            self.assertIn("plan_materialization_failed", kinds2)

    def test_fixture_editing_unavailable_exit_5_no_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, cfg, rel, file_entry, plan, profile_path, after = self._fixture_setup(tmp)
            with mock.patch.object(
                v,
                "_editing_module",
                side_effect=v.VerificationError(
                    "editing_unavailable", "editing module is unavailable", exit_code=5
                ),
            ):
                result = v.verify_plan(plan, profile_path, cfg)
            self.assertFalse(result["ok"])
            self.assertEqual(result["exit_code"], 5)
            self.assertIsNone(result["evidence"])
            self.assertFalse((cfg.state_dir / "verifications" / f"{plan['plan_digest']}.json").exists())

    def test_plan_structure_and_manifest_errors_exit_2_no_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, cfg, rel, file_entry, plan, profile_path, after = self._fixture_setup(tmp)
            tampered = dict(plan)
            tampered["owner_reason"] = "tampered"
            editing = FakeEditing({rel: after})
            with mock.patch.object(v, "_editing_module", return_value=editing):
                result = v.verify_plan(tampered, profile_path, cfg)
            self.assertEqual(result["exit_code"], 2)
            self.assertIsNone(result["evidence"])

            bad_manifest_plan = make_plan(
                cfg,
                files=[file_entry],
                plan_kind="manual-edit",
                expected_differences=[{"database": "world", "table": "t"}],
            )
            with mock.patch.object(v, "_editing_module", return_value=editing):
                result2 = v.verify_plan(bad_manifest_plan, profile_path, cfg)
            self.assertEqual(result2["exit_code"], 2)
            self.assertIsNone(result2["evidence"])

            consolidation_manifest = make_plan(
                cfg,
                files=[file_entry],
                plan_kind="consolidation",
                expected_differences=[
                    {"database": "world", "table": "t", "key": {"id": 1}, "value": {"name": "x"}}
                ],
            )
            with mock.patch.object(v, "_editing_module", return_value=editing):
                result3 = v.verify_plan(consolidation_manifest, profile_path, cfg)
            self.assertEqual(result3["exit_code"], 2)
            self.assertIsNone(result3["evidence"])


class ManifestTests(unittest.TestCase):
    def test_validate_expected_differences_shape(self):
        valid = [
            {
                "database": "world",
                "table": "creature_template",
                "key": {"entry": 123},
                "value": {"name": "Fixed"},
                "rationale": "manual fix",
            },
            {
                "database": "characters",
                "table": "characters",
                "key": {"guid": 1},
                "column": "level",
                "value": 60,
                "kind": "row_value",
                "side": "candidate",
            },
            {
                "database": "logon",
                "table": "account",
                "key": {"id": 2},
                "kind": "row_only_candidate",
                "value": None,
            },
            {
                "database": "logs",
                "table": "logs",
                "key": {"id": 3},
                "expected": {"message": "x"},
                "kind": "row_only_original",
            },
        ]
        self.assertEqual(v.validate_expected_differences(valid), [])
        self.assertEqual(v.validate_expected_differences([]), [])

        invalid_cases = [
            None,
            {},
            ["not-an-object"],
            [{"table": "t", "key": {"id": 1}, "value": {"a": 1}}],
            [{"database": "bogus", "table": "t", "key": {"id": 1}, "value": {"a": 1}}],
            [{"database": "world", "table": "", "key": {"id": 1}, "value": {"a": 1}}],
            [{"database": "world", "table": "t", "key": {}, "value": {"a": 1}}],
            [{"database": "world", "table": "t", "key": {"id": [1]}, "value": {"a": 1}}],
            [{"database": "world", "table": "t", "key": {"id": 1}}],
            [{"database": "world", "table": "t", "key": {"id": 1}, "value": {"a": 1}, "extra": 1}],
            [{"database": "world", "table": "t", "key": {"id": 1}, "value": 5}],
            [{"database": "world", "table": "t", "key": {"id": 1}, "column": "c", "value": {}}],
            [{"database": "world", "table": "t", "key": {"id": 1}, "value": {"a": [1]}}],
            [{"database": "world", "table": "t", "key": {"id": 1}, "value": {"a": 1}, "kind": "other"}],
            [{"database": "world", "table": "t", "key": {"id": 1}, "value": {"a": 1}, "side": "both"}],
            [{"database": "world", "table": "t", "key": {"id": 1}, "value": {"a": 1}, "expected": {"a": 1}}],
        ]
        for case in invalid_cases:
            with self.subTest(case=case):
                self.assertTrue(v.validate_expected_differences(case), f"expected errors for {case}")

    def test_compare_snapshots_detects_schema_metadata_and_row_multisets(self):
        base_table = snapshot_table([(1, "a"), (2, "b"), (2, "b")])
        orig = snapshot(
            {
                "t": base_table,
                "gone": snapshot_table([(9, "z")], column_names=("id", "name")),
                "no_pk": snapshot_table([(1, "x")], column_names=("a", "b")),
            },
            views=[["v", "CREATE VIEW v AS SELECT 1"]],
            triggers=[["trg", "ACTION"]],
            routines=[["proc", "PROCEDURE"]],
            events=[["ev", "EVENT"]],
        )
        cand = snapshot(
            {
                "t": snapshot_table(
                    [(1, "a"), (2, "b")],
                    create="CREATE TABLE `t` DIFFERENT",
                    auto_increment=10,
                    columns=[["t", "id", "1"], ["t", "name", "2"], ["t", "extra", "3"]],
                    indexes=[["t", "PRIMARY", "0", "1", "id", None, "", "BTREE", ""]],
                    constraints=[[["t", "PRIMARY", "PRIMARY KEY"]], [], []],
                ),
                "added": snapshot_table([], column_names=("a", "b")),
                "no_pk": snapshot_table([(1, "y")], column_names=("a", "b")),
            },
            views=[["v", "CREATE VIEW v AS SELECT 2"]],
            triggers=[["trg", "OTHER"]],
            routines=[["proc", "FUNCTION"]],
            events=[["ev", "OTHER"]],
        )
        comparison = v.compare_snapshots(orig, cand, "world")
        kinds = {diff["kind"] for diff in comparison["diffs"]}
        self.assertFalse(comparison["identical"])
        for expected_kind in (
            "table_missing_in_candidate",
            "table_missing_in_original",
            "schema_mismatch",
            "auto_increment_mismatch",
            "columns_mismatch",
            "indexes_mismatch",
            "constraints_mismatch",
            "row_multiset_mismatch",
            "views_mismatch",
            "triggers_mismatch",
            "routines_mismatch",
            "events_mismatch",
        ):
            self.assertIn(expected_kind, kinds)
        # Duplicate row count difference is a multiset difference (not set).
        t_diff = next(
            d for d in comparison["diffs"]
            if d["kind"] == "row_multiset_mismatch" and d["table"] == "t"
        )
        self.assertEqual(t_diff["original_only_count"], 1)
        self.assertEqual(t_diff["candidate_only_count"], 0)
        no_pk_diff = comparison["row_differences"]["no_pk"]
        self.assertEqual(sum(no_pk_diff["original_only"].values()), 1)
        self.assertEqual(sum(no_pk_diff["candidate_only"].values()), 1)

        identical = v.compare_snapshots(orig, orig, "world")
        self.assertTrue(identical["identical"])
        self.assertEqual(identical["diffs"], [])

    def test_evaluate_manifest_explains_expected_row_value(self):
        orig = snapshot({"t": snapshot_table([(1, "old"), (2, "same")])})
        cand = snapshot({"t": snapshot_table([(1, "new"), (2, "same")])})
        manifest = [
            {
                "database": "world",
                "table": "t",
                "key": {"id": 1},
                "value": {"name": "new"},
                "kind": "row_value",
                "side": "candidate",
                "rationale": "manual change",
            }
        ]
        evaluated = v.evaluate_stream_differences(
            "world", orig, cand, list(enumerate(manifest))
        )
        self.assertEqual(evaluated["mismatches"], [])
        self.assertTrue(evaluated["observed_differences"])
        self.assertTrue(all(d["explained"] for d in evaluated["observed_differences"]))
        self.assertEqual(evaluated["static_vs_runtime_mismatches"], [])

    def test_evaluate_manifest_rejects_wrong_value_unobserved_and_unexpected_diffs(self):
        orig = snapshot({"t": snapshot_table([(1, "old"), (2, "same")])})
        cand = snapshot({"t": snapshot_table([(1, "new2"), (2, "same"), (3, "extra")])})
        wrong_value = [
            {"database": "world", "table": "t", "key": {"id": 1}, "value": {"name": "expected"}}
        ]
        evaluated = v.evaluate_stream_differences(
            "world", orig, cand, list(enumerate(wrong_value))
        )
        self.assertTrue(any(m["kind"] == "expected_difference_mismatch" for m in evaluated["mismatches"]))
        self.assertTrue(any(m["kind"] == "unexplained_row_difference" for m in evaluated["mismatches"]))

        not_observed = [
            {"database": "world", "table": "t", "key": {"id": 99}, "value": {"name": "x"}}
        ]
        evaluated2 = v.evaluate_stream_differences(
            "world", orig, orig, list(enumerate(not_observed))
        )
        self.assertTrue(
            any(m["kind"] == "expected_difference_not_observed" for m in evaluated2["mismatches"])
        )

        # Explaining row 1 still leaves row 3 and duplicate/row-only diffs unexplained.
        good_plus_extra = [
            {"database": "world", "table": "t", "key": {"id": 1}, "value": {"name": "new2"}}
        ]
        evaluated3 = v.evaluate_stream_differences(
            "world", orig, cand, list(enumerate(good_plus_extra))
        )
        unexplained = [m for m in evaluated3["mismatches"] if m["kind"] == "unexplained_row_difference"]
        self.assertEqual(len(unexplained), 1)
        self.assertEqual(unexplained[0]["candidate_only_count"], 1)

        # Schema differences are never explained by row manifest entries.
        cand_schema = snapshot(
            {"t": snapshot_table([(1, "new2")], create="CREATE TABLE different")}
        )
        evaluated4 = v.evaluate_stream_differences(
            "world",
            orig,
            cand_schema,
            list(enumerate(good_plus_extra)),
        )
        self.assertTrue(any(m["kind"] == "schema_mismatch" for m in evaluated4["mismatches"]))

    def test_evaluate_manifest_row_only_and_column_forms(self):
        orig = snapshot({"t": snapshot_table([(1, "old"), (2, "removed")])})
        cand = snapshot({"t": snapshot_table([(1, "changed"), (3, "added")])})
        manifest = [
            {
                "database": "world",
                "table": "t",
                "key": {"id": 2},
                "kind": "row_only_original",
                "value": {"name": "removed"},
            },
            {
                "database": "world",
                "table": "t",
                "key": {"id": 3},
                "kind": "row_only_candidate",
                "column": "name",
                "value": "added",
            },
            {
                "database": "world",
                "table": "t",
                "key": {"id": 1},
                "column": "name",
                "value": "changed",
                "side": "candidate",
            },
        ]
        evaluated = v.evaluate_stream_differences(
            "world", orig, cand, list(enumerate(manifest))
        )
        self.assertEqual(evaluated["mismatches"], [], evaluated["mismatches"])

    def test_normalize_show_create(self):
        db_orig = "mi_verify_abcd_world_orig"
        db_cand = "mi_verify_abcd_world_cand"
        text = (
            f"CREATE TABLE `x` (\r\n  `id` int NOT NULL AUTO_INCREMENT,\r\n"
            f"  PRIMARY KEY (`id`)\r\n) ENGINE=InnoDB AUTO_INCREMENT=42 DEFAULT CHARSET=utf8mb4"
        )
        norm = v.normalize_show_create(text, db_orig)
        self.assertNotIn("AUTO_INCREMENT=42", norm)
        self.assertNotIn("\r", norm)
        self.assertEqual(
            v.normalize_show_create(text.replace(db_orig, db_cand), db_cand),
            norm,
        )
        self.assertIn("@DB@", v.normalize_show_create(f"REFERENCES `{db_orig}`.`x`", db_orig))


class EvidenceTests(unittest.TestCase):
    def test_load_verification_rejects_tamper_and_plan_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = make_repo(root, fixture_mode=True, with_baselines=False)
            rel = "sql/migrations/20260101000000_world.sql"
            before = (root / rel).read_bytes()
            after = before + b"-- x\n"
            file_entry = {
                "path": rel,
                "action": "modify",
                "before_sha256": v.sha256_bytes(before),
                "after_sha256": v.sha256_bytes(after),
                "patch": "",
                "edits": [],
            }
            plan = make_plan(cfg, files=[file_entry], plan_kind="consolidation")
            profile_path = write_profile(
                root, "fixture.json", {"kind": "fixture", "disposable": True}
            )
            with mock.patch.object(v, "_editing_module", return_value=FakeEditing({rel: after})):
                result = v.verify_plan(plan, profile_path, cfg)
            self.assertTrue(result["ok"])
            evidence = result["evidence"]
            self.assertEqual(v.load_verification(plan["plan_digest"], cfg), evidence)
            self.assertIsNone(v.load_verification("0" * 64, cfg))
            self.assertIsNone(v.load_verification("not-a-digest", cfg))
            self.assertIsNone(v.load_verification(plan["plan_digest"].upper(), cfg))

            path = Path(result["evidence_path"])
            original_text = path.read_text(encoding="utf-8")
            tampered = json.loads(original_text)
            tampered["verified"] = False
            path.write_text(json.dumps(tampered), encoding="utf-8")
            self.assertIsNone(v.load_verification(plan["plan_digest"], cfg))
            no_digest = json.loads(original_text)
            no_digest["verification_digest"] = "f" * 64
            path.write_text(json.dumps(no_digest), encoding="utf-8")
            self.assertIsNone(v.load_verification(plan["plan_digest"], cfg))
            path.write_text("{not json", encoding="utf-8")
            self.assertIsNone(v.load_verification(plan["plan_digest"], cfg))
            path.write_text(original_text, encoding="utf-8")

            # Verification binding failures.
            self.assertTrue(v.verification_is_valid_for(evidence, plan, cfg))
            other_plan = dict(plan)
            other_plan["owner_reason"] = "different"
            self.assertFalse(v.verification_is_valid_for(evidence, other_plan, cfg))
            altered_cfg = Config(
                repo_root=root,
                fixture_mode=True,
                max_insert_rows=999,
                state_rel="state",
                generated_rel="generated",
                history_rel="history",
                eligibility_rel="eligibility.json",
                suppressions_rel="suppressions.json",
                schema_catalog_rel="generated/schema_catalog.json",
            )
            self.assertFalse(v.verification_is_valid_for(evidence, plan, altered_cfg))
            unverified = dict(evidence)
            unverified["verified"] = False
            unverified["verification_digest"] = v._verification_digest(unverified)
            self.assertFalse(v.verification_is_valid_for(unverified, plan, cfg))
            # fixture-synthetic is only valid in fixture_mode
            cfg_nonfixture = Config(
                repo_root=root,
                fixture_mode=False,
                state_rel="state",
                generated_rel="generated",
                history_rel="history",
                eligibility_rel="eligibility.json",
                suppressions_rel="suppressions.json",
                schema_catalog_rel="generated/schema_catalog.json",
            )
            self.assertFalse(v.verification_is_valid_for(evidence, plan, cfg_nonfixture))

    def test_active_corpus_fixture_static_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = make_repo(root, fixture_mode=True, with_baselines=False)
            profile_path = write_profile(
                root, "fixture.json", {"kind": "fixture", "disposable": True}
            )
            result = v.verify_active_corpus(profile_path, cfg)
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["exit_code"], 0)
            evidence = result["evidence"]
            self.assertEqual(evidence["verification_kind"], "fixture-synthetic")
            self.assertFalse(evidence["runtime_verified"])
            self.assertIsNone(evidence["plan_digest"])
            self.assertEqual(evidence["verification_scope"], "active-corpus")
            self.assertTrue(evidence["verified"])
            self.assertTrue(Path(result["evidence_path"]).is_file())
            self.assertTrue(Path(result["evidence_path"]).name.startswith("active-"))
            self.assertTrue(v._validate_evidence_shape(evidence))

    def test_missing_mariadb_client_exit_5_no_evidence(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(
            os.environ, {"MI_TEST_DB_PASSWORD": "SECRET_MISSING_CLIENT"}, clear=False
        ):
            root = Path(tmp)
            cfg = make_repo(root, with_baselines=True)
            profile_path = write_profile(
                root,
                "mariadb.json",
                mariadb_profile_dict("definitely_missing_mariadb_binary_xyz"),
            )
            plan = make_plan(cfg)
            result = v.verify_plan(plan, profile_path, cfg)
            self.assertFalse(result["ok"])
            self.assertEqual(result["exit_code"], 5)
            self.assertIsNone(result["evidence"])
            self.assertIsNone(result["evidence_path"])
            self.assertTrue(any("client executable not found" in e for e in result["errors"]))
            self.assertFalse((cfg.state_dir / "verifications" / f"{plan['plan_digest']}.json").exists())
            self.assertNotIn("SECRET_MISSING_CLIENT", json.dumps(result))

            active = v.verify_active_corpus(profile_path, cfg)
            self.assertFalse(active["ok"])
            self.assertEqual(active["exit_code"], 5)
            self.assertIsNone(active["evidence"])
            self.assertFalse((cfg.state_dir / "verifications").exists())

    def test_missing_mariadb_server_exit_5_and_mysql_exit_4_no_evidence(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(
            os.environ, {"MI_TEST_DB_PASSWORD": "SECRET_SERVER_DOWN"}, clear=False
        ):
            root = Path(tmp)
            cfg = make_repo(root, with_baselines=True)
            client = dummy_executable(root)
            profile_path = write_profile(
                root, "mariadb.json", mariadb_profile_dict(client)
            )
            plan = make_plan(cfg)
            # Connection failure is infrastructure unavailable (5), redacted.
            with mock.patch.object(
                v,
                "_run_process",
                return_value=completed(
                    [],
                    1,
                    b"",
                    b"ERROR 2002: Can't connect using SECRET_SERVER_DOWN",
                ),
            ):
                result = v.verify_plan(plan, profile_path, cfg)
            self.assertFalse(result["ok"])
            self.assertEqual(result["exit_code"], 5)
            self.assertIsNone(result["evidence"])
            self.assertFalse((cfg.state_dir / "verifications").exists())
            self.assertNotIn("SECRET_SERVER_DOWN", json.dumps(result))
            self.assertTrue(any("MariaDB server unavailable" in e for e in result["errors"]))
            # Non-MariaDB server is refused (4) before any disposable DB work.
            with mock.patch.object(
                v, "_run_process", return_value=completed([], 0, b"8.0.36\n")
            ):
                result_mysql = v.verify_plan(plan, profile_path, cfg)
            self.assertFalse(result_mysql["ok"])
            self.assertEqual(result_mysql["exit_code"], 4)
            self.assertIsNone(result_mysql["evidence"])
            self.assertFalse((cfg.state_dir / "verifications").exists())


class HarnessFakeProcessTests(unittest.TestCase):
    def test_client_emulation_applies_split_native_and_inserts_ledger_row(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(
            os.environ, {"MI_TEST_DB_PASSWORD": "SECRET_EMULATE"}, clear=False
        ):
            root = Path(tmp)
            cfg = make_repo(root, with_baselines=False)
            client = dummy_executable(root)
            profile = v._normalize_profile(mariadb_profile_dict(client))
            migration_path = root / "sql" / "migrations" / "20260101000000_world.sql"
            migration_text = (
                "DROP PROCEDURE IF EXISTS add_migration;\n"
                "delimiter ??\n"
                "CREATE PROCEDURE `add_migration`()\n"
                "BEGIN\n"
                "UPDATE `t` SET `name`='x' WHERE `id`=1;\n"
                "END??\n"
                "delimiter ;\n"
                "CALL add_migration();\n"
                "DROP PROCEDURE IF EXISTS add_migration;\n"
            )
            migration_path.write_text(migration_text, encoding="utf-8", newline="\n")
            descriptor = {
                "relpath": "sql/migrations/20260101000000_world.sql",
                "filename": "20260101000000_world.sql",
                "native_id": "20260101000000",
                "stream": "world",
                "sha256": v.sha256_bytes(migration_path.read_bytes()),
                "source_path": str(migration_path),
                "data": None,
            }
            calls = []

            def fake_run(cmd, **kwargs):
                cmd_list = list(cmd)
                calls.append((cmd_list, dict(kwargs)))
                if "-e" in cmd_list:
                    sql = cmd_list[cmd_list.index("-e") + 1]
                    if "SELECT `id` FROM `migrations`" in sql:
                        return completed(cmd, 0, b"")
                    return completed(cmd, 0, b"")
                return completed(cmd, 0, b"")

            with mock.patch.object(v, "_run_process", side_effect=fake_run):
                result = v._apply_stream_client_emulation(
                    profile, cfg, "mi_verify_abc_world_cand", [descriptor]
                )
            self.assertEqual(result["applied"], 1)
            self.assertEqual(result["skipped"], 0)
            # CREATE TABLE, SELECT id, migration script, INSERT IGNORE ledger.
            self.assertEqual(len(calls), 4)
            for cmd, kwargs in calls:
                self.assertNotIn("SECRET_EMULATE", " ".join(cmd))
                self.assertIs(kwargs.get("shell"), False)
                self.assertEqual(cmd[-1], "mi_verify_abc_world_cand")
                self.assertEqual(kwargs["env"]["MYSQL_PWD"], "SECRET_EMULATE")
            script = calls[2][1]["input"].decode("utf-8")
            self.assertIn("DELIMITER __MI_VERIFY_", script)
            self.assertIn("CREATE PROCEDURE `add_migration`()", script)
            self.assertIn("UPDATE `t` SET `name`='x'", script)
            self.assertIn("CALL add_migration()", script)
            ledger_cmd, _ = calls[3]
            ledger_sql = ledger_cmd[ledger_cmd.index("-e") + 1]
            self.assertIn("INSERT IGNORE INTO `migrations` (`id`) VALUES ('20260101000000');", ledger_sql)

            # If the ledger already has the id, the migration is skipped.
            calls.clear()

            def fake_run_skip(cmd, **kwargs):
                cmd_list = list(cmd)
                calls.append((cmd_list, dict(kwargs)))
                if "-e" in cmd_list:
                    sql = cmd_list[cmd_list.index("-e") + 1]
                    if "SELECT `id` FROM `migrations`" in sql:
                        return completed(cmd, 0, b"20260101000000\n")
                return completed(cmd, 0, b"")

            with mock.patch.object(v, "_run_process", side_effect=fake_run_skip):
                skipped_result = v._apply_stream_client_emulation(
                    profile, cfg, "mi_verify_abc_world_cand", [descriptor]
                )
            self.assertEqual(skipped_result["applied"], 0)
            self.assertEqual(skipped_result["skipped"], 1)
            self.assertEqual(len(calls), 2)  # CREATE TABLE + SELECT id only

    def test_mangosd_generated_config_and_runner_invocation(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(
            os.environ, {"MI_TEST_DB_PASSWORD": "SECRET_MANGOSD"}, clear=False
        ):
            root = Path(tmp)
            cfg = make_repo(root, with_baselines=False)
            runner = dummy_executable(root, "fake_mangosd")
            profile = v._normalize_profile(
                mariadb_profile_dict(
                    dummy_executable(root),
                    runner_mode="mangosd",
                    runner_command=runner,
                )
            )
            descriptor = {
                "relpath": "sql/migrations/20260101000000_world.sql",
                "filename": "20260101000000_world.sql",
                "native_id": "20260101000000",
                "stream": "world",
                "sha256": v.sha256_bytes(b"SELECT 1;\n"),
                "source_path": None,
                "data": b"SELECT 1;\n",
            }
            dbs = {stream: f"mi_verify_abc_{stream}_orig" for stream in v.STREAMS}
            calls = []
            seen_config_text = {}

            def fake_run(cmd, **kwargs):
                calls.append((list(cmd), dict(kwargs)))
                if isinstance(cmd, list) and cmd and cmd[0] == runner:
                    conf_path = Path(cmd[cmd.index("-c") + 1])
                    seen_config_text["text"] = conf_path.read_text(encoding="utf-8")
                    seen_config_text["dir"] = conf_path.parent
                return completed(cmd, 0, b"")

            # All run_client calls in mangosd mode are CREATE TABLE IF NOT EXISTS ledger.
            with mock.patch.object(v, "_run_process", side_effect=fake_run):
                result = v._apply_side_mangosd(profile, cfg, dbs, [descriptor], "original")
            self.assertEqual(result["runner_mode"], "mangosd")
            self.assertEqual(result["applied"], 1)
            runner_calls = [
                (cmd, kwargs) for cmd, kwargs in calls if cmd and cmd[0] == runner
            ]
            self.assertEqual(len(runner_calls), 1)
            cmd, kwargs = runner_calls[0]
            self.assertEqual(cmd[1], "-c")
            self.assertIs(kwargs.get("shell"), False)
            self.assertNotIn("MYSQL_PWD", kwargs["env"])
            config_text = seen_config_text["text"]
            self.assertIn("Database.AutoUpdate.Migrations.Enabled = 1", config_text)
            self.assertIn("Database.AutoUpdate.MigrationsDir = ", config_text)
            self.assertIn("mi_verify_abc_world_orig", config_text)
            self.assertIn("mi_verify_abc_characters_orig", config_text)
            self.assertIn("mi_verify_abc_logon_orig", config_text)
            self.assertIn("mi_verify_abc_logs_orig", config_text)
            self.assertIn("AutoUpdate.Enabled = 0", config_text)
            self.assertNotIn(";world;", config_text)
            # temp config directory was removed after the run
            self.assertFalse(seen_config_text["dir"].exists())
            self.assertNotIn("SECRET_MANGOSD", json.dumps(result))

    def test_mangosd_config_text_contains_expected_keys_only(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(
            os.environ, {"MI_TEST_DB_PASSWORD": "SECRET_CFG_TEXT"}, clear=False
        ):
            root = Path(tmp)
            cfg = make_cfg(root)
            profile = v._normalize_profile(
                mariadb_profile_dict(dummy_executable(root), runner_mode="mangosd", runner_command="mangosd")
            )
            dbs = {stream: f"mi_verify_abc_{stream}_orig" for stream in v.STREAMS}
            text = v._mangosd_config_text(profile, dbs, root / "corpus")
            self.assertIn('LoginDatabase.Info = "127.0.0.1;3306;mi_verify_user;', text)
            self.assertIn("Database.AutoUpdate.Migrations.Enabled = 1", text)
            self.assertIn("corpus", text)
            self.assertNotIn("world;", text)


if __name__ == "__main__":
    unittest.main()
