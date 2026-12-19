"""End-to-end destructive-operation QA for the controlled maintenance engine.

Every test runs in a disposable temp fixture repository with the
``.migration-index-fixture`` marker.  Nothing under the real repository
``sql/migrations`` or excluded directories is modified or traversed by these
tests.  The module records a read-only digest of the real ``sql/migrations``
corpus at import time and checks it again in ``tearDownModule``.
"""

from __future__ import annotations

import contextlib
import hashlib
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
from migration_index.util import ScopeError  # noqa: E402

ID_A = "20260101000001"
ID_B = "20260101000002"
ID_C = "20260101000003"
REL_A = f"sql/migrations/{ID_A}_world.sql"
REL_B = f"sql/migrations/{ID_B}_characters.sql"
REL_C = f"sql/migrations/{ID_C}_logon.sql"
REL_NEW = "sql/migrations/20260101000004_logs.sql"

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
world_schema_archive_glob = "sql/turtle/nonexistent_*.7z"

[schema.baseline_schema_files]

[parser]
max_insert_rows = 256
max_in_values = 256
max_display_rows = 100

[safety]
fixture_mode = {fixture_mode}
"""


# ---------------------------------------------------------------------------
# Real-corpus read-only guard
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
            "real repository sql/migrations changed during apply/recovery tests: "
            f"before_status={_REAL_CORPUS_BEFORE[0]!r} after_status={after[0]!r} "
            f"before_files={len(_REAL_CORPUS_BEFORE[1])} after_files={len(after[1])}"
        )


# ---------------------------------------------------------------------------
# Fixture helpers
# ---------------------------------------------------------------------------


def migration_sql(native_id: str, body: str = "") -> str:
    """Compact legacy-guard wrapper (6 LF lines) matching the native runner shape.

    Keeping the wrapper to six lines means a generated 3-context unified diff
    covers the whole file as a single hunk, which the strict patcher requires.
    """
    if not body:
        body = "UPDATE `fixture_items` SET `name` = 'fixture' WHERE `id` = 1; "
    if "\n" in body:
        # Multi-line bodies are only used for non-edited parser fixtures.
        body = body.replace("\r\n", "\n").replace("\r", "\n")
    procedure_line = (
        "CREATE PROCEDURE `add_migration`() BEGIN "
        "DECLARE v INT DEFAULT 1; "
        f"SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='{native_id}'); "
        f"IF v = 0 THEN INSERT INTO `migrations` VALUES ('{native_id}'); "
        f"{body}"
        "END IF; END??"
    )
    if "\n" in procedure_line:
        procedure_line = procedure_line.replace("\n", " ")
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
        "evidence": "Synthetic fixture eligibility entry for QA testing.",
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


def write_eligibility_from_disk(cfg: Config, relpaths: list[str] | None = None) -> dict:
    if relpaths is None:
        relpaths = sorted(
            f"{cfg.migrations_rel}/{p.name}"
            for p in cfg.migrations_dir.iterdir()
            if p.is_file() and p.name.endswith(".sql")
        )
    migrations: dict[str, dict] = {}
    for relpath in relpaths:
        path = cfg.repo_root / relpath
        if path.is_file():
            migrations[relpath] = eligibility_entry(relpath, util.sha256_file(path))
    data = {"schema_version": 1, "migrations": migrations}
    cfg.eligibility_path.parent.mkdir(parents=True, exist_ok=True)
    cfg.eligibility_path.write_text(util.pretty_json(data), encoding="utf-8", newline="\n")
    return data


def make_fixture(root: Path, *, fixture_mode: bool = True, files: dict[str, str] | None = None) -> Config:
    if fixture_mode:
        (root / ".migration-index-fixture").write_text("fixture\n", encoding="utf-8", newline="\n")
    write_fixture_config(root, fixture_mode=fixture_mode)
    migrations = root / "sql" / "migrations"
    migrations.mkdir(parents=True, exist_ok=True)
    if files is None:
        files = {
            f"{ID_A}_world.sql": migration_sql(ID_A),
            f"{ID_B}_characters.sql": migration_sql(ID_B),
            f"{ID_C}_logon.sql": migration_sql(ID_C),
        }
    for name, text in files.items():
        (migrations / name).write_text(text, encoding="utf-8", newline="\n")
    cfg = load_config(repo_root=root)
    migrations_dir = cfg.suppressions_path.parent
    migrations_dir.mkdir(parents=True, exist_ok=True)
    cfg.suppressions_path.write_text(
        util.pretty_json({"schema_version": 1, "suppressions": []}), encoding="utf-8", newline="\n"
    )
    write_eligibility_from_disk(cfg)
    return cfg


def fixture_profile(cfg: Config) -> Path:
    path = cfg.repo_root / "tools" / "migration_index" / "fixture_profile.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"kind": "fixture", "disposable": True}, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return path


def snapshot_active(cfg: Config) -> dict[str, bytes]:
    result: dict[str, bytes] = {}
    for entry in sorted(cfg.migrations_dir.iterdir(), key=lambda p: p.name):
        if entry.is_file() and entry.name.endswith(".sql"):
            result[entry.name] = entry.read_bytes()
    return result


def snapshot_tree(root: Path, *, skip_dirs: tuple[str, ...] = ()) -> dict[str, bytes]:
    result: dict[str, bytes] = {}
    skip = {name.lower() for name in skip_dirs}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(name for name in dirnames if name.lower() not in skip)
        for name in sorted(filenames):
            path = Path(dirpath) / name
            try:
                rel = path.relative_to(root).as_posix()
                result[rel] = path.read_bytes()
            except OSError:
                pass
    return result


def edited_bytes(before: bytes, tag: bytes = b"owner-authorized-edit") -> bytes:
    """Insert a safe SQL comment on the middle wrapper line (line 3 of 6)."""
    text = before.decode("utf-8")
    marker = "END IF; END??"
    if marker not in text:
        raise AssertionError("fixture wrapper missing marker")
    insertion = f"/* {tag.decode('utf-8')} */ "
    return text.replace(marker, insertion + marker, 1).encode("utf-8")


# ---------------------------------------------------------------------------
# API adapters (lazy imports; resilient to blocked exception/result styles)
# ---------------------------------------------------------------------------


_UNSET = object()


class _ApiMixin:
    def _tx_id_for_plan(self, plan: dict, cfg: Config | None = None) -> str:
        events = self.events(cfg or self.cfg)
        prepared = [
            event
            for event in events
            if event.get("event_type") == "prepared"
            and event.get("plan_digest") == plan["plan_digest"]
        ]
        self.assertTrue(prepared, f"prepared event missing: {events!r}")
        return prepared[-1]["transaction_id"]

    def crash_apply(self, root: Path, cfg: Config, plan: dict, crash_at: str) -> subprocess.CompletedProcess:
        env = os.environ.copy()
        env["PYTHONPATH"] = str(TOOL_ROOT)
        env["MIGRATION_INDEX_CRASH_AT"] = crash_at
        return subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                CRASH_SCRIPT,
                str(root),
                plan["plan_id"],
                plan["plan_digest"],
            ],
            cwd=str(root),
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )

    def assertBlocked(self, fn, label: str):
        try:
            result = fn()
        except SystemExit as exc:
            self.assertNotIn(exc.code, (0, 90), f"{label}: unexpected SystemExit({exc.code})")
            return {"_system_exit": exc.code}
        except Exception as exc:  # blocked/refused error
            return {"_exception": f"{type(exc).__name__}: {exc}"}
        if isinstance(result, dict):
            ok = result.get("ok")
            exit_code = result.get("exit_code")
            blocked = result.get("blocked")
            status = str(result.get("status", "")).lower()
            if (
                ok is False
                or blocked is True
                or (exit_code is not None and exit_code != 0)
                or status in {"blocked", "refused", "error", "failed", "conflict", "incomplete"}
            ):
                return result
        self.fail(f"{label}: expected a blocked outcome, got {result!r}")

    def apply(
        self,
        cfg: Config,
        plan: dict,
        *,
        digest: object = _UNSET,
        actor: str = "owner",
        reason: str | None = "Synthetic fixture owner-authorized maintenance.",
    ):
        from migration_index import transaction

        kwargs = {"actor_label": actor}
        if reason is not None:
            kwargs["reason"] = reason
        actual_digest = plan["plan_digest"] if digest is _UNSET else digest
        return transaction.apply_plan(plan["plan_id"], actual_digest, cfg, **kwargs)

    def make_plan(
        self,
        cfg: Config,
        relpath: str,
        after: bytes,
        *,
        reason: str = "Synthetic fixture edit approved by fixture owner.",
        expected_differences: object = None,
    ) -> tuple[dict, bytes, bytes]:
        from migration_index import consolidation, editing

        target = cfg.repo_root / relpath
        before = target.read_bytes()
        patch = editing.build_file_patch(relpath, before, after)
        kwargs: dict[str, object] = {
            "expected_differences": [] if expected_differences is None else expected_differences
        }
        plan = consolidation.build_edit_plan(relpath, patch, reason, cfg, **kwargs)
        consolidation.save_plan(plan, cfg)
        return plan, before, after

    def verify(self, cfg: Config, plan: dict) -> dict:
        from migration_index import verification

        result = verification.verify_plan(plan, fixture_profile(cfg), cfg)
        if isinstance(result, dict):
            self.assertTrue(
                result.get("ok") is True,
                f"fixture verification failed unexpectedly: {result!r}",
            )
        return result

    def prepare_verified_plan(
        self,
        cfg: Config,
        relpath: str = REL_A,
        *,
        tag: bytes = b"owner-authorized-edit",
        refresh_eligibility: bool = False,
        verify: bool = True,
    ) -> tuple[dict, bytes, bytes]:
        from migration_index import storage

        if refresh_eligibility:
            write_eligibility_from_disk(cfg)
            storage.build_index(cfg)
        before = (cfg.repo_root / relpath).read_bytes()
        after = edited_bytes(before, tag)
        plan, before, after = self.make_plan(cfg, relpath, after)
        if verify:
            self.verify(cfg, plan)
        return plan, before, after

    def events(self, cfg: Config) -> list[dict]:
        from migration_index.history import History

        return History(cfg).events()

    def history_verify(self, cfg: Config) -> dict:
        from migration_index.history import History

        return History(cfg).verify()

    def find_transaction_id(self, cfg: Config, plan_digest: str | None = None, *, prefer_committed: bool = False) -> str:
        events = self.events(cfg)
        candidates: list[str] = []
        for event in events:
            if event.get("event_type") not in {"prepared", "applied", "committed", "recovered", "aborted", "rolled_back"}:
                continue
            if plan_digest is not None and event.get("plan_digest") not in (None, plan_digest):
                continue
            tx_id = event.get("transaction_id")
            if tx_id and tx_id not in candidates:
                candidates.append(tx_id)
        self.assertTrue(candidates, f"no transaction found in journal: {events!r}")
        if prefer_committed:
            committed = [
                event.get("transaction_id")
                for event in events
                if event.get("event_type") == "committed"
                and event.get("transaction_id") in candidates
            ]
            if committed:
                return committed[-1]
        return candidates[-1]

    def run_cli(self, cfg: Config, args: list[str], *, env: dict[str, str] | None = None):
        env_vars = os.environ.copy()
        env_vars["PYTHONPATH"] = str(TOOL_ROOT)
        if env is not None:
            env_vars.update(env)
        return subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "migration_index",
                "--repo-root",
                str(cfg.repo_root),
                "--json",
                *args,
            ],
            cwd=str(cfg.repo_root),
            env=env_vars,
            capture_output=True,
            text=True,
            timeout=120,
        )


# ---------------------------------------------------------------------------
# Base fixture case
# ---------------------------------------------------------------------------


class _FixtureCase(_ApiMixin, unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="mi-apply-")
        self.root = Path(self._tmp.name)
        self.cfg = make_fixture(self.root)
        from migration_index import storage

        storage.build_index(self.cfg)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def refresh_for_current_corpus(self, *, rebuild: bool = True) -> None:
        from migration_index import storage

        write_eligibility_from_disk(self.cfg)
        if rebuild:
            storage.build_index(self.cfg)

    def active_bytes(self, relpath: str) -> bytes:
        return (self.root / relpath).read_bytes()


# ---------------------------------------------------------------------------
# Approval bypass tests
# ---------------------------------------------------------------------------


class ApprovalBypassTests(_FixtureCase):
    def test_missing_wrong_and_other_plan_digest_blocked(self) -> None:
        plan, before, after = self.prepare_verified_plan(self.cfg)
        before_active = snapshot_active(self.cfg)
        no_committed_before = [
            event for event in self.events(self.cfg) if event.get("event_type") == "committed"
        ]
        self.assertEqual(no_committed_before, [])

        other_target = self.root / REL_B
        other_before_bytes = other_target.read_bytes()
        other_after = edited_bytes(other_before_bytes, b"other-plan-edit")
        other_plan, _, _ = self.make_plan(self.cfg, REL_B, other_after)
        self.verify(self.cfg, other_plan)
        self.assertNotEqual(plan["plan_digest"], other_plan["plan_digest"])

        invalid_digests = [
            None,
            "",
            "0" * 64,
            "not-a-digest",
            "f" * 64,
            other_plan["plan_digest"],
        ]
        for digest in invalid_digests:
            with self.subTest(digest=digest):
                self.assertBlocked(
                    lambda d=digest: self.apply(self.cfg, plan, digest=d),
                    f"apply with digest {digest!r}",
                )
                self.assertEqual(snapshot_active(self.cfg), before_active)
        self.assertFalse(
            any(event.get("event_type") == "committed" for event in self.events(self.cfg)),
            "no committed event may be appended for rejected approvals",
        )
        self.assertTrue(self.history_verify(self.cfg).get("ok"))

    def test_blank_agent_and_non_owner_actor_labels_blocked(self) -> None:
        plan, before, after = self.prepare_verified_plan(self.cfg)
        before_active = snapshot_active(self.cfg)
        bad_actors = ["", "   ", "\t", "agent", "Agent", "AI agent", "agent:claude", "bot", "automation"]
        for actor in bad_actors:
            with self.subTest(actor=actor):
                self.assertBlocked(
                    lambda a=actor: self.apply(self.cfg, plan, actor=a),
                    f"apply with actor {actor!r}",
                )
                self.assertEqual(snapshot_active(self.cfg), before_active)
        self.assertFalse(
            any(event.get("event_type") == "committed" for event in self.events(self.cfg))
        )
        # A genuine owner-label apply still works in fixture mode.
        result = self.apply(self.cfg, plan, actor="owner")
        self.assertIsInstance(result, dict)
        self.assertEqual(self.active_bytes(REL_A), after)
        committed = [e for e in self.events(self.cfg) if e.get("event_type") == "committed"]
        self.assertEqual(len(committed), 1)

    def test_blank_reason_rejected_in_plan_and_apply(self) -> None:
        from migration_index import consolidation, editing

        target = self.root / REL_A
        before = target.read_bytes()
        after = edited_bytes(before)
        patch = editing.build_file_patch(REL_A, before, after)
        before_active = snapshot_active(self.cfg)
        for reason in ["", "   ", "\n\t"]:
            with self.subTest(reason=reason):
                self.assertBlocked(
                    lambda r=reason: consolidation.build_edit_plan(REL_A, patch, r, self.cfg),
                    f"build_edit_plan blank reason {reason!r}",
                )
        # Plan with an explicitly blank owner_reason must not apply.
        plan, _, _ = self.prepare_verified_plan(self.cfg)
        plan["owner_reason"] = ""
        plan.pop("plan_digest", None)
        plan["plan_digest"] = consolidation.plan_digest(plan)
        consolidation.save_plan(plan, self.cfg)
        self.assertBlocked(
            lambda: self.apply(self.cfg, plan, actor="owner"),
            "apply with blank owner_reason",
        )
        for reason in ["", "   "]:
            self.assertBlocked(
                lambda r=reason: self.apply(self.cfg, plan, actor="owner", reason=r),
                f"apply with blank reason parameter {reason!r}",
            )
        self.assertEqual(snapshot_active(self.cfg), before_active)

    def test_modified_plan_after_digest_blocked(self) -> None:
        from migration_index import consolidation

        plan, before, after = self.prepare_verified_plan(self.cfg)
        before_active = snapshot_active(self.cfg)
        plan_path = self.cfg.state_dir / "plans" / f"{plan['plan_id']}.json"
        self.assertTrue(plan_path.is_file())
        original = json.loads(plan_path.read_text(encoding="utf-8"))

        # Edit plan content on disk while leaving stale plan_digest.
        tampered = json.loads(json.dumps(original))
        tampered["intended_effects"] = [{"tampered": True}]
        plan_path.write_text(util.pretty_json(tampered), encoding="utf-8", newline="\n")
        self.assertBlocked(
            lambda: self.apply(self.cfg, plan, actor="owner"),
            "apply plan whose content changed with stale digest",
        )
        self.assertEqual(snapshot_active(self.cfg), before_active)

        # Edit plan content on disk and recompute plan_digest; the old
        # approval digest no longer matches the new plan digest.
        tampered = json.loads(json.dumps(original))
        tampered["intended_effects"] = [{"tampered_again": True}]
        tampered.pop("plan_digest", None)
        tampered["plan_digest"] = consolidation.plan_digest(tampered)
        plan_path.write_text(util.pretty_json(tampered), encoding="utf-8", newline="\n")
        self.assertBlocked(
            lambda: self.apply(self.cfg, plan, actor="owner"),
            "apply edited plan with old approval digest",
        )
        self.assertBlocked(
            lambda: self.apply(self.cfg, tampered, digest=original["plan_digest"], actor="owner"),
            "apply edited plan with old stored digest",
        )
        self.assertEqual(snapshot_active(self.cfg), before_active)
        self.assertFalse(
            any(event.get("event_type") == "committed" for event in self.events(self.cfg))
        )

    def test_modified_eligibility_after_digest_blocked(self) -> None:
        from migration_index import storage

        plan, before, after = self.prepare_verified_plan(self.cfg)
        before_active = snapshot_active(self.cfg)
        manifest = json.loads(self.cfg.eligibility_path.read_text(encoding="utf-8"))

        variants: list[tuple[str, dict]] = []
        v = json.loads(json.dumps(manifest))
        v["migrations"][REL_A]["status"] = "applied"
        variants.append(("status_applied", v))
        v = json.loads(json.dumps(manifest))
        v["migrations"][REL_A]["sha256"] = "0" * 64
        variants.append(("sha_mismatch", v))
        v = json.loads(json.dumps(manifest))
        v["migrations"][REL_A]["owner_attestation"]["actor"] = ""
        variants.append(("blank_attestation_actor", v))
        v = json.loads(json.dumps(manifest))
        v["migrations"].pop(REL_A)
        variants.append(("entry_removed", v))
        v = json.loads(json.dumps(manifest))
        v["migrations"][REL_A]["upgrade_compatibility"]["checked"] = False
        variants.append(("upgrade_not_checked", v))

        for name, data in variants:
            with self.subTest(variant=name):
                self.cfg.eligibility_path.write_text(
                    util.pretty_json(data), encoding="utf-8", newline="\n"
                )
                self.assertBlocked(
                    lambda: self.apply(self.cfg, plan, actor="owner"),
                    f"apply with eligibility variant {name}",
                )
                self.assertEqual(snapshot_active(self.cfg), before_active)
        self.assertFalse(
            any(event.get("event_type") == "committed" for event in self.events(self.cfg))
        )
        # Persist no stale lock/incomplete state after blocked attempts.
        self.assertEqual(snapshot_active(self.cfg), before_active)

    def test_modified_verification_after_digest_blocked(self) -> None:
        plan, before, after = self.prepare_verified_plan(self.cfg)
        before_active = snapshot_active(self.cfg)
        evidence_path = self.cfg.state_dir / "verifications" / f"{plan['plan_digest']}.json"
        self.assertTrue(evidence_path.is_file(), "fixture verification evidence must exist")
        original = json.loads(evidence_path.read_text(encoding="utf-8"))

        variants: list[tuple[str, dict]] = []
        v = json.loads(json.dumps(original))
        v["verified"] = False
        variants.append(("verified_false", v))
        v = json.loads(json.dumps(original))
        v["plan_digest"] = "0" * 64
        variants.append(("other_plan_digest", v))
        v = json.loads(json.dumps(original))
        v["config_fingerprint"] = "0" * 64
        variants.append(("other_config", v))
        v = json.loads(json.dumps(original))
        v["active_corpus_digest"] = "0" * 64
        variants.append(("other_corpus", v))
        v = json.loads(json.dumps(original))
        v["runtime_verified"] = True
        v["verified"] = False
        variants.append(("contradictory_runtime", v))

        for name, data in variants:
            with self.subTest(variant=name):
                evidence_path.write_text(
                    util.pretty_json(data), encoding="utf-8", newline="\n"
                )
                self.assertBlocked(
                    lambda: self.apply(self.cfg, plan, actor="owner"),
                    f"apply with tampered verification variant {name}",
                )
                self.assertEqual(snapshot_active(self.cfg), before_active)
        evidence_path.unlink()
        self.assertBlocked(
            lambda: self.apply(self.cfg, plan, actor="owner"),
            "apply with missing verification evidence",
        )
        self.assertEqual(snapshot_active(self.cfg), before_active)
        self.assertFalse(
            any(event.get("event_type") == "committed" for event in self.events(self.cfg))
        )

    def test_modified_sql_and_config_after_digest_blocked(self) -> None:
        from migration_index import storage

        plan, before, after = self.prepare_verified_plan(self.cfg)
        before_active = snapshot_active(self.cfg)

        # Modified SQL after plan/verification.
        target = self.root / REL_A
        target.write_bytes(before + b"-- concurrent external edit\n")
        concurrent = target.read_bytes()
        self.assertBlocked(
            lambda: self.apply(self.cfg, plan, actor="owner"),
            "apply after affected SQL modified",
        )
        self.assertEqual(target.read_bytes(), concurrent)
        self.assertEqual(snapshot_active(self.cfg)[Path(REL_B).name], before_active[Path(REL_B).name])

        # Restore SQL and verify; now modify config fingerprint.
        target.write_bytes(before)
        plan2, _, _ = self.prepare_verified_plan(self.cfg)
        changed_cfg = Config(
            repo_root=self.root,
            fixture_mode=True,
            max_insert_rows=7,
            baseline_schema_files={},
            world_schema_archive_glob="sql/turtle/nonexistent_*.7z",
        )
        self.assertNotEqual(changed_cfg.config_fingerprint, self.cfg.config_fingerprint)
        self.assertBlocked(
            lambda: self.apply(changed_cfg, plan2, actor="owner"),
            "apply with changed config fingerprint",
        )
        self.assertEqual(snapshot_active(self.cfg), before_active)
        self.assertFalse(
            any(event.get("event_type") == "committed" for event in self.events(self.cfg))
        )
        _ = storage  # keep lazy import explicit

    def test_cli_approval_bypasses_exit_nonzero_without_mutation(self) -> None:
        plan, before, after = self.prepare_verified_plan(self.cfg)
        before_active = snapshot_active(self.cfg)
        cases = [
            ["plan", "apply", plan["plan_id"]],
            ["plan", "apply", plan["plan_id"], "--approve-digest", "0" * 64],
            [
                "plan",
                "apply",
                plan["plan_id"],
                "--approve-digest",
                plan["plan_digest"],
                "--actor",
                "agent",
            ],
            [
                "plan",
                "apply",
                plan["plan_id"],
                "--approve-digest",
                plan["plan_digest"],
                "--actor",
                "   ",
            ],
        ]
        for args in cases:
            with self.subTest(args=args):
                proc = self.run_cli(self.cfg, args)
                self.assertNotEqual(proc.returncode, 0, f"{args}: {proc.stdout}\n{proc.stderr}")
                self.assertNotEqual(proc.returncode, 90)
                self.assertEqual(snapshot_active(self.cfg), before_active)
        self.assertFalse(
            any(event.get("event_type") == "committed" for event in self.events(self.cfg))
        )


# ---------------------------------------------------------------------------
# Verification evidence binding tests
# ---------------------------------------------------------------------------


class VerificationBindingTests(_ApiMixin, unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="mi-verifybind-")
        self.root = Path(self._tmp.name)
        self.cfg = make_fixture(self.root)
        from migration_index import storage

        storage.build_index(self.cfg)
        self.target = self.root / REL_A

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _plan_without_verify(self) -> tuple[dict, bytes, bytes]:
        before = self.target.read_bytes()
        after = edited_bytes(before)
        plan, before, after = self.make_plan(self.cfg, REL_A, after)
        return plan, before, after

    def test_fixture_synthetic_evidence_rejected_in_non_fixture_config(self) -> None:
        from migration_index import consolidation, storage, verification

        # Build a non-fixture temp repo (no marker, fixture_mode=false).
        nonfixture_root = Path(tempfile.mkdtemp(prefix="mi-nonfixture-"))
        self.addCleanup(shutil.rmtree, nonfixture_root, ignore_errors=True)
        cfg = make_fixture(nonfixture_root, fixture_mode=False)
        self.assertFalse(cfg.fixture_mode)
        storage.build_index(cfg)
        target = nonfixture_root / REL_A
        before = target.read_bytes()
        after = edited_bytes(before)
        plan = self._make_plan_on(cfg, REL_A, after)

        # Fixture profile verification must be refused outside fixture mode.
        fixture_profile_path = nonfixture_root / "tools" / "migration_index" / "fixture_profile.json"
        fixture_profile_path.write_text(
            json.dumps({"kind": "fixture", "disposable": True}, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        self.assertBlocked(
            lambda: verification.verify_plan(plan, fixture_profile_path, cfg),
            "fixture profile verify_plan under non-fixture config",
        )
        evidence_dir = cfg.state_dir / "verifications"
        evidence_path = evidence_dir / f"{plan['plan_digest']}.json"
        self.assertFalse(
            evidence_path.exists() and json.loads(evidence_path.read_text(encoding="utf-8")).get("verified"),
            "fixture verification must not write verified evidence in non-fixture mode",
        )

        # Even a hand-written fixture-synthetic evidence file bound to the
        # exact plan/config/corpus must be rejected (no MariaDB evidence).
        manifest_path = cfg.generated_dir / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        evidence_dir.mkdir(parents=True, exist_ok=True)
        import migration_index as migration_index_pkg

        synthetic = {
            "schema_version": 1,
            "tool_version": migration_index_pkg.TOOL_VERSION,
            "verification_scope": "plan",
            "plan_id": plan.get("plan_id"),
            "plan_digest": plan["plan_digest"],
            "verification_kind": "fixture-synthetic",
            "runtime_verified": False,
            "verified": True,
            "config_fingerprint": cfg.config_fingerprint,
            "active_corpus_digest": plan["active_corpus_digest"],
            "profile_fingerprint": "b" * 64,
            "environment": {
                "fixture_mode": True,
                "profile_kind": "fixture",
                "verification_kind": "fixture-synthetic",
                "runtime_verified": False,
                "disclaimer": "synthetic",
            },
            "observed_differences": [],
            "mismatches": [],
            "static_vs_runtime_mismatches": [],
            "disclaimer": "synthetic",
            "generated_at": "2026-12-19T00:00:00Z",
        }
        body = {
            key: value for key, value in synthetic.items() if key != "verification_digest"
        }
        synthetic["verification_digest"] = util.sha256_text(util.canonical_json(body))
        evidence_path.write_text(
            util.pretty_json(synthetic), encoding="utf-8", newline="\n"
        )
        before_active = snapshot_active(cfg)
        self.assertBlocked(
            lambda: self.apply(cfg, plan, actor="owner"),
            "apply with hand-written fixture-synthetic evidence in non-fixture config",
        )
        self.assertEqual(snapshot_active(cfg), before_active)
        _ = consolidation, manifest

    @staticmethod
    def _make_plan_on(cfg: Config, relpath: str, after: bytes) -> dict:
        from migration_index import consolidation, editing

        target = cfg.repo_root / relpath
        before = target.read_bytes()
        patch = editing.build_file_patch(relpath, before, after)
        plan = consolidation.build_edit_plan(
            relpath,
            patch,
            "Synthetic fixture edit for non-fixture evidence test.",
            cfg,
            expected_differences=[],
        )
        consolidation.save_plan(plan, cfg)
        return plan

    def test_missing_stale_and_other_plan_evidence_rejected(self) -> None:
        from migration_index import consolidation, storage, verification

        # Missing evidence entirely.
        plan, before, after = self._plan_without_verify()
        self.assertBlocked(
            lambda: self.apply(self.cfg, plan, actor="owner"),
            "apply without verification evidence",
        )
        self.assertEqual(self.target.read_bytes(), before)

        # Verify, then copy another plan's evidence over this plan's file.
        verification.verify_plan(plan, fixture_profile(self.cfg), self.cfg)
        other_before = (self.root / REL_B).read_bytes()
        other_after = edited_bytes(other_before, b"other-edit")
        other_plan = self._make_plan_on(self.cfg, REL_B, other_after)
        verification.verify_plan(other_plan, fixture_profile(self.cfg), self.cfg)
        other_evidence = (
            self.cfg.state_dir / "verifications" / f"{other_plan['plan_digest']}.json"
        ).read_bytes()
        (
            self.cfg.state_dir / "verifications" / f"{plan['plan_digest']}.json"
        ).write_bytes(other_evidence)
        self.assertBlocked(
            lambda: self.apply(self.cfg, plan, actor="owner"),
            "apply with another plan's evidence file",
        )
        self.assertEqual(self.target.read_bytes(), before)

        # Evidence whose profile/environment binding was replaced with other
        # profile evidence must be rejected.
        good_evidence_path = (
            self.cfg.state_dir / "verifications" / f"{plan['plan_digest']}.json"
        )
        verification.verify_plan(plan, fixture_profile(self.cfg), self.cfg)
        good = json.loads(good_evidence_path.read_text(encoding="utf-8"))
        for field, value in [
            ("active_corpus_digest", "0" * 64),
            ("config_fingerprint", "0" * 64),
            ("verification_digest", "0" * 64),
            ("profile_fingerprint", "0" * 64),
        ]:
            with self.subTest(field=field):
                bad = json.loads(json.dumps(good))
                bad[field] = value
                good_evidence_path.write_text(
                    util.pretty_json(bad), encoding="utf-8", newline="\n"
                )
                self.assertBlocked(
                    lambda: self.apply(self.cfg, plan, actor="owner"),
                    f"apply with evidence field {field} replaced",
                )
                self.assertEqual(self.target.read_bytes(), before)
        _ = consolidation, storage

    def test_positive_fixture_verification_enables_apply(self) -> None:
        plan, before, after = self._plan_without_verify()
        self.verify(self.cfg, plan)
        self.apply(self.cfg, plan, actor="owner")
        self.assertEqual(self.target.read_bytes(), after)
        committed = [e for e in self.events(self.cfg) if e.get("event_type") == "committed"]
        self.assertEqual(len(committed), 1)
        self.assertTrue(self.history_verify(self.cfg).get("ok"))


# ---------------------------------------------------------------------------
# Crash injection / recovery tests
# ---------------------------------------------------------------------------


CRASH_SCRIPT = r"""
import json
import sys
from pathlib import Path
from migration_index.config import load_config
from migration_index.transaction import apply_plan

cfg = load_config(repo_root=Path(sys.argv[1]))
result = apply_plan(
    sys.argv[2],
    sys.argv[3],
    cfg,
    actor_label="owner",
    reason="Synthetic fixture crash-injection apply.",
)
if isinstance(result, dict) and not result.get("ok"):
    print(json.dumps(result, default=str), file=sys.stderr)
    raise SystemExit(1)
"""


class CrashRecoveryTests(_FixtureCase):
    def _crash_apply(self, plan: dict, crash_at: str, root: Path | None = None) -> subprocess.CompletedProcess:
        return self.crash_apply(root or self.root, self.cfg, plan, crash_at)

    def test_crash_points_leave_expected_journal_and_recovery_restores(self) -> None:
        from migration_index import history, storage, transaction

        for crash_at in ("after_prepare", "mid_apply", "after_apply_before_commit"):
            with self.subTest(crash_at=crash_at):
                tmp = tempfile.TemporaryDirectory(prefix=f"mi-crash-{crash_at}-")
                self.addCleanup(tmp.cleanup)
                root = Path(tmp.name)
                cfg = make_fixture(root)
                storage.build_index(cfg)
                profile = fixture_profile(cfg)
                from migration_index import verification

                target = root / REL_A
                before_bytes = target.read_bytes()
                after_bytes = edited_bytes(before_bytes, f"crash-{crash_at}".encode())
                plan, _, _ = self.make_plan(cfg, REL_A, after_bytes)
                verification.verify_plan(plan, profile, cfg)
                active_before = snapshot_active(cfg)

                proc = self.crash_apply(root, cfg, plan, crash_at)
                self.assertEqual(
                    proc.returncode,
                    90,
                    f"{crash_at}: expected SystemExit(90), stdout={proc.stdout!r} stderr={proc.stderr!r}",
                )
                hist = history.History(cfg)
                events = hist.events()
                prepared = [
                    e
                    for e in events
                    if e.get("event_type") == "prepared" and e.get("plan_digest") == plan["plan_digest"]
                ]
                applied = [
                    e
                    for e in events
                    if e.get("event_type") == "applied" and e.get("plan_digest") == plan["plan_digest"]
                ]
                committed = [
                    e
                    for e in events
                    if e.get("event_type") == "committed" and e.get("plan_digest") == plan["plan_digest"]
                ]
                self.assertTrue(prepared, f"{crash_at}: prepared event must be durable")
                if crash_at == "after_apply_before_commit":
                    self.assertTrue(applied, f"{crash_at}: applied event must be durable")
                self.assertFalse(committed, f"{crash_at}: no committed event before commit")
                tx_id = prepared[-1]["transaction_id"]
                self.assertTrue(hist.verify().get("ok"), f"{crash_at}: journal chain must verify")
                # History blobs referenced by prepared/applied must exist.
                for event in prepared + applied:
                    for blob in list(event.get("before_blobs") or []) + list(
                        event.get("after_blobs") or []
                    ):
                        sha = blob if isinstance(blob, str) else (blob.get("sha256") if isinstance(blob, dict) else None)
                        if sha:
                            self.assertTrue(
                                hist.has_blob(sha),
                                f"{crash_at}: referenced blob {sha} missing",
                            )

                # recovery_status is read-only and reports the incomplete tx.
                journal_bytes = hist.journal_path.read_bytes()
                tree_before_status = snapshot_tree(root)
                status = transaction.recovery_status(cfg)
                self.assertEqual(
                    snapshot_tree(root),
                    tree_before_status,
                    f"{crash_at}: recovery_status must be read-only",
                )
                self.assertEqual(hist.journal_path.read_bytes(), journal_bytes)
                self.assertIn(tx_id, json.dumps(status, default=str), f"{crash_at}: status={status!r}")
                self.assertTrue(self._status_incomplete(status, tx_id), f"{crash_at}: status not incomplete: {status!r}")

                # recovery_restore restores byte-identical preimages.
                transaction.recovery_restore(tx_id, cfg, actor_label="owner")
                self.assertEqual(snapshot_active(cfg), active_before, f"{crash_at}: preimages not restored")
                events_after = hist.events()
                for event_type in ("prepared",) + (("applied",) if applied else ()):
                    self.assertTrue(
                        any(
                            e.get("event_type") == event_type
                            and e.get("transaction_id") == tx_id
                            for e in events_after
                        ),
                        f"{crash_at}: {event_type} event must be retained after recovery",
                    )
                self.assertFalse(
                    any(
                        e.get("event_type") == "committed" and e.get("transaction_id") == tx_id
                        for e in events_after
                    ),
                    f"{crash_at}: pre-commit crash must never become committed",
                )
                self.assertTrue(hist.verify().get("ok"), f"{crash_at}: chain must verify after recovery")
                self.assertTrue(storage.check_index(cfg).get("ok"), f"{crash_at}: index must be valid")

                # Repeated recovery is idempotent (no error, no file changes, valid chain).
                tree_after_recovery = snapshot_active(cfg)
                journal_after_recovery = hist.journal_path.read_bytes()
                transaction.recovery_restore(tx_id, cfg, actor_label="owner")
                self.assertEqual(snapshot_active(cfg), tree_after_recovery)
                self.assertEqual(hist.journal_path.read_bytes(), journal_after_recovery)
                self.assertTrue(hist.verify().get("ok"), f"{crash_at}: chain must verify after repeat recovery")

    @staticmethod
    def _status_incomplete(status: object, tx_id: str) -> bool:
        if isinstance(status, dict):
            text = json.dumps(status, sort_keys=True, default=str)
            if tx_id not in text:
                return False
            for value in status.values():
                if isinstance(value, bool) and value is True and "complete" in text.lower():
                    pass
            incomplete = status.get("incomplete")
            if isinstance(incomplete, list):
                return any(tx_id in json.dumps(item, default=str) for item in incomplete)
            if isinstance(incomplete, bool):
                return incomplete is True
            if status.get("incomplete_transactions") is not None:
                return tx_id in json.dumps(status.get("incomplete_transactions"), default=str)
            if status.get("transactions") is not None:
                return tx_id in json.dumps(status.get("transactions"), default=str)
            return True
        return False

    def test_crash_after_apply_before_commit_external_edit_refused(self) -> None:
        from migration_index import storage, transaction, verification

        target = self.root / REL_A
        before_bytes = target.read_bytes()
        after_bytes = edited_bytes(before_bytes, b"external-edit-protection")
        plan, _, _ = self.make_plan(self.cfg, REL_A, after_bytes)
        verification.verify_plan(plan, fixture_profile(self.cfg), self.cfg)
        proc = self._crash_apply(plan, "after_apply_before_commit")
        self.assertEqual(proc.returncode, 90, proc.stderr)
        tx_id = self._tx_id_for_plan(plan)
        self.assertEqual(target.read_bytes(), after_bytes)

        # External edit after crash must be preserved; recovery refuses to
        # overwrite it.
        external = after_bytes + b"-- external user edit after crash\n"
        target.write_bytes(external)
        result = self.assertBlocked(
            lambda: transaction.recovery_restore(tx_id, self.cfg, actor_label="owner"),
            "recovery_restore over later external edit",
        )
        self.assertTrue(result is not None)
        self.assertEqual(target.read_bytes(), external)
        self.assertTrue(self.history_verify(self.cfg).get("ok"))
        # Still incomplete until the operator resolves the conflict.
        status = transaction.recovery_status(self.cfg)
        self.assertTrue(self._status_incomplete(status, tx_id), status)

    def test_unrelated_edits_preserved_across_apply_and_recovery(self) -> None:
        from migration_index import storage, transaction, verification

        # Edit unrelated file before plan creation and refresh index/plan.
        unrelated = self.root / REL_B
        unrelated.write_bytes(unrelated.read_bytes() + b"-- unrelated edit before plan\n")
        unrelated_expected = unrelated.read_bytes()
        self.refresh_for_current_corpus()
        plan, _, after = self.prepare_verified_plan(self.cfg)
        self.apply(self.cfg, plan, actor="owner")
        self.assertEqual(self.active_bytes(REL_A), after)
        self.assertEqual(unrelated.read_bytes(), unrelated_expected)

        # Crash an apply on A after an update, edit unrelated C, recover:
        # unrelated edit must survive recovery.
        self.refresh_for_current_corpus()
        current_a_before = self.active_bytes(REL_A)
        plan2, _, after2 = self.prepare_verified_plan(self.cfg, tag=b"second-approved-edit")
        proc = self._crash_apply(plan2, "after_apply_before_commit")
        self.assertEqual(proc.returncode, 90, proc.stderr)
        tx2 = self._tx_id_for_plan(plan2)
        c = self.root / REL_C
        c.write_bytes(c.read_bytes() + b"-- unrelated edit during crash window\n")
        c_expected = c.read_bytes()
        self.assertEqual(self.active_bytes(REL_A), after2)
        transaction.recovery_restore(tx2, self.cfg, actor_label="owner")
        self.assertEqual(self.active_bytes(REL_A), current_a_before)
        self.assertEqual(c.read_bytes(), c_expected)
        self.assertEqual(unrelated.read_bytes(), unrelated_expected)
        verified = self.history_verify(self.cfg)
        self.assertTrue(verified.get("ok"), verified.get("errors"))

    def test_crash_recovery_removes_created_and_restores_deleted_and_modified(self) -> None:
        from migration_index import consolidation, editing, history, rollback, storage, transaction, verification

        before_a = self.active_bytes(REL_A)
        before_b = self.active_bytes(REL_B)
        after_a = edited_bytes(before_a, b"crash-multi-modify")
        before_active = snapshot_active(self.cfg)
        new_bytes = migration_sql("20260101000004", body="-- crash-created file\n").encode("utf-8")

        base_plan, _, _ = self.make_plan(self.cfg, REL_A, after_a)
        files_spec = [
            (REL_A, "modify", before_a, after_a),
            (REL_B, "delete", before_b, None),
            (REL_NEW, "create", None, new_bytes),
        ]
        files: list[dict] = []
        affected: list[str] = []
        before_hashes: dict[str, str | None] = {}
        after_hashes: dict[str, str | None] = {}
        for relpath, action, before, after in files_spec:
            files.append(
                {
                    "path": relpath,
                    "action": action,
                    "before_sha256": util.sha256_bytes(before) if before is not None else None,
                    "after_sha256": util.sha256_bytes(after) if after is not None else None,
                    "patch": editing.build_file_patch(relpath, before, after),
                    "edits": [],
                }
            )
            affected.append(relpath)
            before_hashes[relpath] = util.sha256_bytes(before) if before is not None else None
            after_hashes[relpath] = util.sha256_bytes(after) if after is not None else None
        multi = json.loads(json.dumps(base_plan))
        multi["plan_id"] = model.stable_id("plan", *affected)
        multi["files"] = files
        multi["affected_paths"] = affected
        multi["before_hashes"] = before_hashes
        multi["after_hashes"] = after_hashes
        multi.pop("plan_digest", None)
        multi["plan_digest"] = consolidation.plan_digest(multi)
        consolidation.save_plan(multi, self.cfg)
        manifest = json.loads(self.cfg.eligibility_path.read_text(encoding="utf-8"))
        manifest["migrations"][REL_NEW] = eligibility_entry(REL_NEW, util.sha256_bytes(new_bytes))
        self.cfg.eligibility_path.write_text(
            util.pretty_json(manifest), encoding="utf-8", newline="\n"
        )
        verification.verify_plan(multi, fixture_profile(self.cfg), self.cfg)
        proc = self.crash_apply(self.root, self.cfg, multi, "after_apply_before_commit")
        self.assertEqual(proc.returncode, 90, proc.stderr)
        tx_id = self._tx_id_for_plan(multi)
        # Post-crash state: A modified, B deleted, D created.
        self.assertEqual(self.active_bytes(REL_A), after_a)
        self.assertFalse((self.root / REL_B).exists())
        self.assertEqual(self.active_bytes(REL_NEW), new_bytes)
        transaction.recovery_restore(tx_id, self.cfg, actor_label="owner")
        self.assertEqual(snapshot_active(self.cfg), before_active)
        self.assertEqual(self.active_bytes(REL_A), before_a)
        self.assertEqual(self.active_bytes(REL_B), before_b)
        self.assertFalse((self.root / REL_NEW).exists())
        self.assertFalse((self.cfg.state_dir / "staging").exists() and any((self.cfg.state_dir / "staging").iterdir()))
        self.assertFalse((self.cfg.state_dir / "lock").exists())
        self.assertTrue(history.History(self.cfg).verify().get("ok"))
        self.assertTrue(storage.check_index(self.cfg).get("ok"))
        # A rollback plan for a recovered (never committed) transaction is refused.
        self.assertBlocked(
            lambda: rollback.build_rollback_plan(tx_id, self.cfg),
            "rollback plan for a recovered transaction",
        )

    def test_crash_after_commit_before_cleanup_and_committed_tx_refusal(self) -> None:
        from migration_index import storage, transaction, verification

        target = self.root / REL_A
        before_bytes = target.read_bytes()
        after_bytes = edited_bytes(before_bytes, b"commit-crash")
        plan, _, _ = self.make_plan(self.cfg, REL_A, after_bytes)
        verification.verify_plan(plan, fixture_profile(self.cfg), self.cfg)
        proc = self._crash_apply(plan, "after_commit_before_cleanup")
        self.assertEqual(proc.returncode, 90, proc.stderr)
        events = self.events(self.cfg)
        committed = [
            e
            for e in events
            if e.get("event_type") == "committed" and e.get("plan_digest") == plan["plan_digest"]
        ]
        self.assertEqual(len(committed), 1, f"after commit crash: committed event missing: {events!r}")
        tx_id = committed[0]["transaction_id"]
        self.assertEqual(target.read_bytes(), after_bytes)
        # recovery_status is read-only and reports the committed-but-uncleaned tx.
        tree_before = snapshot_tree(self.root)
        status = transaction.recovery_status(self.cfg)
        self.assertEqual(snapshot_tree(self.root), tree_before)
        self.assertIn(tx_id, json.dumps(status, default=str))
        # Recovery must refuse to restore a committed transaction.
        self.assertBlocked(
            lambda: transaction.recovery_restore(tx_id, self.cfg, actor_label="owner"),
            "recovery_restore on committed tx",
        )
        self.assertEqual(target.read_bytes(), after_bytes)
        self.assertTrue(self.history_verify(self.cfg).get("ok"))
        self.assertTrue(storage.check_index(self.cfg).get("ok"))

        # A normally completed (committed) transaction is also refused.
        tmp = tempfile.TemporaryDirectory(prefix="mi-committed-")
        self.addCleanup(tmp.cleanup)
        root2 = Path(tmp.name)
        cfg2 = make_fixture(root2)
        storage.build_index(cfg2)
        plan2, _, after2, tx2 = self._apply_new_plan(cfg2, REL_A, b"normal-commit")
        self.assertBlocked(
            lambda: transaction.recovery_restore(tx2, cfg2, actor_label="owner"),
            "recovery_restore on already committed transaction",
        )
        self.assertEqual((root2 / REL_A).read_bytes(), after2)
        self.assertTrue(self.history_verify(cfg2).get("ok"))
        _ = plan2

    def _apply_new_plan(self, cfg: Config, relpath: str, tag: bytes) -> tuple[dict, bytes, bytes, str]:
        from migration_index import verification

        before = (cfg.repo_root / relpath).read_bytes()
        after = edited_bytes(before, tag)
        plan, before, after = self.make_plan(cfg, relpath, after)
        verification.verify_plan(plan, fixture_profile(cfg), cfg)
        result = self.apply(cfg, plan, actor="owner")
        tx_id = result.get("transaction_id") if isinstance(result, dict) else None
        if not tx_id:
            tx_id = self.find_transaction_id(cfg, plan["plan_digest"], prefer_committed=True)
        return plan, before, after, tx_id


# ---------------------------------------------------------------------------
# Lock / incomplete transaction blocking tests
# ---------------------------------------------------------------------------


class LockAndIncompleteBlockingTests(_FixtureCase):
    def test_active_lock_blocks_second_apply_until_removed(self) -> None:
        plan, before, after = self.prepare_verified_plan(self.cfg)
        before_active = snapshot_active(self.cfg)
        lock_path = self.cfg.state_dir / "lock"
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock_path.write_text(
            util.pretty_json(
                {
                    "mode": "apply",
                    "transaction_id": "tx_other_active_transaction",
                    "plan_id": "plan_other",
                    "plan_digest": "0" * 64,
                    "actor_label": "owner",
                    "reason": "other active apply",
                    "pid": 999999,
                    "lock_token": "fedcba9876543210fedcba98",
                    "created_at": "2026-12-19T00:00:00Z",
                }
            ),
            encoding="utf-8",
            newline="\n",
        )
        try:
            locked = self.assertBlocked(
                lambda: self.apply(self.cfg, plan, actor="owner"),
                "apply while active lock present",
            )
            self.assertEqual(
                locked.get("code") if isinstance(locked, dict) else None,
                "lock_held",
                f"unexpected lock refusal: {locked!r}",
            )
            self.assertEqual(snapshot_active(self.cfg), before_active)
            self.assertFalse(
                any(event.get("event_type") == "committed" for event in self.events(self.cfg))
            )
            self.assertTrue(lock_path.is_file(), "blocked apply must not remove the foreign lock")
        finally:
            try:
                lock_path.unlink()
            except OSError:
                pass
        result = self.apply(self.cfg, plan, actor="owner")
        self.assertTrue(result.get("ok"), result)
        self.assertEqual(self.active_bytes(REL_A), after)
        self.assertFalse(lock_path.exists(), "lock must be released after successful apply")

    def test_incomplete_transaction_blocks_new_apply_until_recovery(self) -> None:
        from migration_index import storage, transaction, verification

        plan, before, after = self.prepare_verified_plan(self.cfg)
        proc = self.crash_apply(self.root, self.cfg, plan, "after_apply_before_commit")
        self.assertEqual(proc.returncode, 90, proc.stderr)
        tx_id = self._tx_id_for_plan(plan)

        # A second independent plan on an unrelated path cannot apply while the
        # first transaction is incomplete.
        c_before = (self.root / REL_C).read_bytes()
        c_after = edited_bytes(c_before, b"second-independent-plan")
        second_plan, _, _ = self.make_plan(self.cfg, REL_C, c_after)
        verification.verify_plan(second_plan, fixture_profile(self.cfg), self.cfg)
        before_active = snapshot_active(self.cfg)
        self.assertBlocked(
            lambda: self.apply(self.cfg, second_plan, actor="owner"),
            "new apply while incomplete transaction pending",
        )
        self.assertEqual(snapshot_active(self.cfg), before_active)

        # Recovery clears the incomplete state; the second plan then applies.
        transaction.recovery_restore(tx_id, self.cfg, actor_label="owner")
        self.assertEqual(self.active_bytes(REL_A), before)
        # Second plan's verification was bound to the pre-recovery corpus; the
        # fixture verification evidence is now stale after recovery changed
        # the active corpus, so rebuild/reverify before applying.
        self.refresh_for_current_corpus()
        # Re-plan rather than reusing stale eligibility because corpus changed.
        second_plan, _, _ = self.make_plan(self.cfg, REL_C, c_after)
        self.verify(self.cfg, second_plan)
        self.apply(self.cfg, second_plan, actor="owner")
        self.assertEqual(self.active_bytes(REL_C), c_after)
        self.assertTrue(storage.check_index(self.cfg).get("ok"))


# ---------------------------------------------------------------------------
# Plan path / editing safety tests
# ---------------------------------------------------------------------------


class PlanSafetyTests(_FixtureCase):
    def test_affected_path_external_modification_rejected(self) -> None:
        plan, before, after = self.prepare_verified_plan(self.cfg)
        target = self.root / REL_A
        target.write_bytes(before + b"-- external modification\n")
        external = target.read_bytes()
        self.assertBlocked(
            lambda: self.apply(self.cfg, plan, actor="owner"),
            "apply after affected file external modification",
        )
        self.assertEqual(target.read_bytes(), external)

    def test_unrelated_edits_preserved_on_normal_apply(self) -> None:
        unrelated = self.root / REL_B
        unrelated.write_bytes(unrelated.read_bytes() + b"-- unrelated edit before plan\n")
        unrelated_bytes = unrelated.read_bytes()
        self.refresh_for_current_corpus()
        plan, before, after = self.prepare_verified_plan(self.cfg)
        self.apply(self.cfg, plan, actor="owner")
        self.assertEqual(self.active_bytes(REL_A), after)
        self.assertEqual(unrelated.read_bytes(), unrelated_bytes)
        self.assertTrue(self.history_verify(self.cfg).get("ok"))

    def test_symlink_traversal_and_excluded_paths_in_plan_rejected(self) -> None:
        from migration_index import consolidation, editing

        plan, before, after = self.prepare_verified_plan(self.cfg)
        base_files = json.loads(json.dumps(plan["files"]))
        self.assertTrue(editing.validate_plan_files(plan, self.cfg) == [])

        bad_paths = [
            "sql/migrations/../migrations/20260101000001_world.sql",
            "sql/migrations/../../old_migrations/20260101000001_world.sql",
            "sql/migrations/old_migrations/20260101000001_world.sql",
            "sql/old_migrations/20260101000001_world.sql",
            "sql/migrations/archive/20260101000001_world.sql",
            "sql/migrations/nested/20260101000001_world.sql",
            "/sql/migrations/20260101000001_world.sql",
            "C:/sql/migrations/20260101000001_world.sql",
            "sql/migrations/20260101000001_world_db_updates.sql",
        ]
        for bad_path in bad_paths:
            with self.subTest(path=bad_path):
                mutated = json.loads(json.dumps(plan))
                mutated["files"] = json.loads(json.dumps(base_files))
                mutated["files"][0]["path"] = bad_path
                mutated["affected_paths"] = [bad_path]
                errors = editing.validate_plan_files(mutated, self.cfg)
                self.assertTrue(errors, f"validate_plan_files accepted bad path {bad_path!r}")

                # A tampered plan with recomputed digest must also be blocked.
                tampered = json.loads(json.dumps(mutated))
                tampered.pop("plan_digest", None)
                tampered["plan_digest"] = consolidation.plan_digest(tampered)
                consolidation.save_plan(tampered, self.cfg)
                before_active = snapshot_active(self.cfg)
                self.assertBlocked(
                    lambda p=tampered: self.apply(self.cfg, p, actor="owner"),
                    f"apply tampered plan path {bad_path!r}",
                )
                self.assertEqual(snapshot_active(self.cfg), before_active)

        # Symlink in active tree (if supported by platform) rejected.
        link = self.root / "sql" / "migrations" / "20260101000009_world.sql"
        try:
            os.symlink(self.root / REL_A, link)
        except (OSError, NotImplementedError):
            return
        try:
            mutated = json.loads(json.dumps(plan))
            mutated["files"] = json.loads(json.dumps(base_files))
            mutated["files"][0]["path"] = "sql/migrations/20260101000009_world.sql"
            mutated["affected_paths"] = ["sql/migrations/20260101000009_world.sql"]
            errors = editing.validate_plan_files(mutated, self.cfg)
            self.assertTrue(errors, "symlink plan path must be rejected")
        finally:
            try:
                link.unlink()
            except OSError:
                pass

    def test_plan_path_shell_metacharacters_not_interpolated(self) -> None:
        from migration_index import consolidation, editing

        plan, before, after = self.prepare_verified_plan(self.cfg)
        marker = self.root / "MI_PLAN_SHELL_PWNED"
        bad_paths = [
            f"sql/migrations/{ID_A}_world.sql; touch {marker.as_posix()}",
            f"sql/migrations/$(touch {marker.as_posix()})_world.sql",
            f"sql/migrations/`touch {marker.as_posix()}`_world.sql",
        ]
        for bad_path in bad_paths:
            with self.subTest(path=bad_path):
                mutated = json.loads(json.dumps(plan))
                mutated["files"][0]["path"] = bad_path
                mutated["affected_paths"] = [bad_path]
                self.assertTrue(editing.validate_plan_files(mutated, self.cfg))
                mutated.pop("plan_digest", None)
                mutated["plan_digest"] = consolidation.plan_digest(mutated)
                consolidation.save_plan(mutated, self.cfg)
                before_active = snapshot_active(self.cfg)
                self.assertBlocked(
                    lambda p=mutated: self.apply(self.cfg, p, actor="owner"),
                    f"apply path with shell metacharacters {bad_path!r}",
                )
                self.assertEqual(snapshot_active(self.cfg), before_active)
                self.assertFalse(marker.exists(), f"shell interpolation executed for {bad_path!r}")


# ---------------------------------------------------------------------------
# Rollback tests
# ---------------------------------------------------------------------------


class RollbackTests(_FixtureCase):
    def _refresh_eligibility(self, extras: dict[str, str] | None = None) -> None:
        entries: dict[str, dict] = {}
        for entry in sorted(self.cfg.migrations_dir.iterdir(), key=lambda p: p.name):
            if not entry.is_file() or not entry.name.endswith(".sql"):
                continue
            relpath = f"{self.cfg.migrations_rel}/{entry.name}"
            entries[relpath] = eligibility_entry(relpath, util.sha256_file(entry))
        for relpath, sha in (extras or {}).items():
            entries[relpath] = eligibility_entry(relpath, sha)
        self.cfg.eligibility_path.write_text(
            util.pretty_json({"schema_version": 1, "migrations": entries}),
            encoding="utf-8",
            newline="\n",
        )

    def _attest_for_rollback(self, tx_id: str) -> None:
        """Attest the exact content hashes the rollback eligibility recheck expects."""
        from migration_index import history

        hist = history.History(self.cfg)
        events = hist.events()
        prepared = next(
            (
                event
                for event in events
                if event.get("event_type") == "prepared"
                and event.get("transaction_id") == tx_id
            ),
            None,
        )
        self.assertIsNotNone(prepared, f"no prepared event for {tx_id}")
        assert prepared is not None
        manifest_path = self.cfg.eligibility_path
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        entries = manifest.setdefault("migrations", {})
        before_map = {
            entry["path"]: entry.get("sha256")
            for entry in prepared.get("before_blobs") or []
            if isinstance(entry, dict) and isinstance(entry.get("path"), str)
        }
        after_map = {
            entry["path"]: entry.get("sha256")
            for entry in prepared.get("after_blobs") or []
            if isinstance(entry, dict) and isinstance(entry.get("path"), str)
        }
        for path in prepared.get("affected_paths") or []:
            sha = before_map.get(path)
            if sha is None:
                sha = after_map.get(path)
            if isinstance(sha, str):
                entries[path] = eligibility_entry(path, sha)
        manifest_path.write_text(util.pretty_json(manifest), encoding="utf-8", newline="\n")

    def _apply_tx(self, *, tag: bytes, relpath: str = REL_A, refresh: bool = False) -> tuple[str, bytes, bytes]:
        from migration_index import verification

        plan, before, after = self.prepare_verified_plan(
            self.cfg, relpath=relpath, tag=tag, refresh_eligibility=refresh
        )
        result = self.apply(self.cfg, plan, actor="owner")
        self.assertTrue(result.get("ok"), result)
        tx_id = result.get("transaction_id")
        if not tx_id:
            tx_id = self.find_transaction_id(self.cfg, plan["plan_digest"], prefer_committed=True)
        return tx_id, before, after

    def _build_rollback(self, tx_id: str, *, verify: bool = True) -> dict:
        from migration_index import rollback, verification

        self._attest_for_rollback(tx_id)
        plan = rollback.build_rollback_plan(tx_id, self.cfg)
        self.assertIsInstance(plan, dict)
        if not plan.get("plan_digest"):
            self.fail(f"rollback plan was refused: {plan!r}")
        # build_rollback_plan saves via consolidation.save_plan per contract.
        if not (self.cfg.state_dir / "plans" / f"{plan['plan_id']}.json").exists():
            from migration_index import consolidation

            consolidation.save_plan(plan, self.cfg)
        if verify:
            result = verification.verify_plan(plan, fixture_profile(self.cfg), self.cfg)
            if isinstance(result, dict):
                self.assertTrue(result.get("ok") is True, f"rollback plan verification failed: {result!r}")
        return plan

    def _apply_rollback(self, plan: dict, *, digest: str | None = None, actor: str = "owner"):
        from migration_index import rollback

        return rollback.apply_rollback(
            plan["plan_id"],
            plan["plan_digest"] if digest is None else digest,
            self.cfg,
            actor_label=actor,
        )

    def test_rollback_restores_modified_deleted_created_byte_identical(self) -> None:
        from migration_index import consolidation, editing, history, rollback, storage, verification

        # Build a multi-file maintenance plan: modify A, delete B, create new D.
        before_a = self.active_bytes(REL_A)
        before_b = self.active_bytes(REL_B)
        after_a = edited_bytes(before_a, b"multi-file-modify")
        new_bytes = migration_sql("20260101000004", body="-- created by fixture plan\n").encode("utf-8")

        base_plan, _, _ = self.make_plan(self.cfg, REL_A, after_a)
        files_spec = [
            (REL_A, "modify", before_a, after_a),
            (REL_B, "delete", before_b, None),
            (REL_NEW, "create", None, new_bytes),
        ]
        files: list[dict] = []
        affected: list[str] = []
        before_hashes: dict[str, str | None] = {}
        after_hashes: dict[str, str | None] = {}
        for relpath, action, before, after in files_spec:
            patch = editing.build_file_patch(relpath, before, after)
            files.append(
                {
                    "path": relpath,
                    "action": action,
                    "before_sha256": util.sha256_bytes(before) if before is not None else None,
                    "after_sha256": util.sha256_bytes(after) if after is not None else None,
                    "patch": patch,
                    "edits": [],
                }
            )
            affected.append(relpath)
            before_hashes[relpath] = util.sha256_bytes(before) if before is not None else None
            after_hashes[relpath] = util.sha256_bytes(after) if after is not None else None
        multi = json.loads(json.dumps(base_plan))
        multi["plan_id"] = model.stable_id("plan", *affected)
        multi["files"] = files
        multi["affected_paths"] = affected
        multi["before_hashes"] = before_hashes
        multi["after_hashes"] = after_hashes
        multi.pop("plan_digest", None)
        multi["plan_digest"] = consolidation.plan_digest(multi)
        consolidation.save_plan(multi, self.cfg)
        # Eligibility must also attest the new path/sha before the create plan
        # is applied; the fixture owner re-attests the planned post-state.
        self._refresh_eligibility(
            {REL_NEW: util.sha256_bytes(new_bytes)}
        )
        verification.verify_plan(multi, fixture_profile(self.cfg), self.cfg)
        active_before = snapshot_active(self.cfg)
        tx_id = None
        result = self.apply(self.cfg, multi, actor="owner")
        self.assertTrue(result.get("ok"), result)
        if isinstance(result, dict):
            tx_id = result.get("transaction_id")
        if not tx_id:
            tx_id = self.find_transaction_id(self.cfg, multi["plan_digest"], prefer_committed=True)
        self.assertEqual(self.active_bytes(REL_A), after_a)
        self.assertFalse((self.root / REL_B).exists())
        self.assertEqual(self.active_bytes(REL_NEW), new_bytes)

        # The pre-apply eligibility manifest already attests the rollback
        # recheck hashes (before bytes for modify/delete, after bytes for the
        # created path).
        rb = rollback.build_rollback_plan(tx_id, self.cfg)
        self.assertTrue(rb.get("plan_digest"), f"rollback plan refused: {rb!r}")
        if not (self.cfg.state_dir / "plans" / f"{rb['plan_id']}.json").exists():
            consolidation.save_plan(rb, self.cfg)
        active_after_tx = snapshot_active(self.cfg)
        self.assertBlocked(
            lambda: self._apply_rollback(rb),
            "rollback without fresh verification evidence",
        )
        self.assertEqual(snapshot_active(self.cfg), active_after_tx)
        verification.verify_plan(rb, fixture_profile(self.cfg), self.cfg)
        self.assertBlocked(
            lambda: self._apply_rollback(rb, digest="0" * 64),
            "rollback with wrong digest",
        )
        self.assertBlocked(
            lambda: rollback.apply_rollback(rb["plan_id"], rb["plan_digest"], self.cfg, actor_label="agent"),
            "rollback with agent actor label",
        )
        self.assertEqual(snapshot_active(self.cfg), active_after_tx)

        # Valid rollback restores byte-identical preimages and removes created file.
        rollback_result = self._apply_rollback(rb)
        self.assertIsInstance(rollback_result, dict)
        self.assertEqual(snapshot_active(self.cfg), active_before)
        self.assertEqual(self.active_bytes(REL_A), before_a)
        self.assertEqual(self.active_bytes(REL_B), before_b)
        self.assertFalse((self.root / REL_NEW).exists())
        events = self.events(self.cfg)
        self.assertTrue(
            any(
                e.get("event_type") == "rolled_back"
                and (e.get("rollback_of") == tx_id or e.get("transaction_id") == tx_id)
                for e in events
            ),
            f"rolled_back event missing: {events!r}",
        )
        # History is preserved (original committed events still present) and verifies.
        self.assertTrue(
            any(e.get("event_type") == "committed" and e.get("transaction_id") == tx_id for e in events)
        )
        self.assertTrue(history.History(self.cfg).verify().get("ok"))
        self.assertTrue(storage.check_index(self.cfg).get("ok"))

    def test_rollback_lifo_and_older_overlapping_conflict_report(self) -> None:
        from migration_index import history, rollback, storage, verification

        tx1, before1, after1 = self._apply_tx(tag=b"tx1-edit")
        self.refresh_for_current_corpus()
        tx2, before2, after2 = self._apply_tx(tag=b"tx2-edit")
        self.assertEqual(self.active_bytes(REL_A), after2)

        # Older overlapping transaction rollback must be refused with a conflict report.
        conflict = self.assertBlocked(
            lambda: rollback.build_rollback_plan(tx1, self.cfg),
            "rollback plan for older overlapping transaction",
        )
        text = json.dumps(conflict, default=str).lower()
        if isinstance(conflict, dict) and "_exception" in conflict:
            text = conflict["_exception"].lower()
        if isinstance(conflict, dict) and "_system_exit" in conflict:
            self.fail("build_rollback_plan exit should surface conflict, not bare SystemExit")
        self.assertTrue(
            any(word in text for word in ("conflict", "overlap", "later", "lifo", "rolled")),
            f"conflict report lacks explanation: {conflict!r}",
        )
        self.assertEqual(self.active_bytes(REL_A), after2)

        # LIFO: rollback of the latest tx succeeds.
        rb2 = self._build_rollback(tx2)
        result2 = self._apply_rollback(rb2)
        self.assertTrue(result2.get("ok"), result2)
        self.assertEqual(self.active_bytes(REL_A), before2)
        self.assertTrue(history.History(self.cfg).verify().get("ok"))
        self.assertTrue(storage.check_index(self.cfg).get("ok"))

    def test_rollback_refused_after_external_edit(self) -> None:
        from migration_index import rollback, verification

        tx_id, before, after = self._apply_tx(tag=b"rollback-external-edit")
        self._attest_for_rollback(tx_id)
        rb = rollback.build_rollback_plan(tx_id, self.cfg)
        self.assertTrue(rb.get("plan_digest"), f"rollback plan refused: {rb!r}")
        from migration_index import consolidation

        if not (self.cfg.state_dir / "plans" / f"{rb['plan_id']}.json").exists():
            consolidation.save_plan(rb, self.cfg)
        verification.verify_plan(rb, fixture_profile(self.cfg), self.cfg)
        target = self.root / REL_A
        external = self.active_bytes(REL_A) + b"-- external edit after apply\n"
        target.write_bytes(external)
        self.assertBlocked(
            lambda: self._apply_rollback(rb),
            "rollback after external edit",
        )
        self.assertEqual(target.read_bytes(), external)
        # Building a fresh rollback plan after the external edit is also refused.
        self.assertBlocked(
            lambda: rollback.build_rollback_plan(tx_id, self.cfg),
            "rollback plan after external edit",
        )
        self.assertEqual(target.read_bytes(), external)

    def test_rollback_requires_eligibility_recheck(self) -> None:
        from migration_index import consolidation, rollback, verification

        tx_id, before, after = self._apply_tx(tag=b"rollback-eligibility-recheck")
        self._attest_for_rollback(tx_id)
        rb = rollback.build_rollback_plan(tx_id, self.cfg)
        self.assertTrue(rb.get("plan_digest"), f"rollback plan refused: {rb!r}")
        if not (self.cfg.state_dir / "plans" / f"{rb['plan_id']}.json").exists():
            consolidation.save_plan(rb, self.cfg)
        verification.verify_plan(rb, fixture_profile(self.cfg), self.cfg)

        # Mark the rollback-target file hashes as deployed/applied in the
        # eligibility manifest after rollback plan verification; apply must
        # recheck and block.
        manifest = json.loads(self.cfg.eligibility_path.read_text(encoding="utf-8"))
        manifest["schema_version"] = 1
        migrations = manifest.setdefault("migrations", {})
        entry = eligibility_entry(REL_A, util.sha256_bytes(before))
        entry["status"] = "applied"
        migrations[REL_A] = entry
        self.cfg.eligibility_path.write_text(
            util.pretty_json(manifest), encoding="utf-8", newline="\n"
        )
        self.assertBlocked(
            lambda: self._apply_rollback(rb),
            "rollback with deployed/applied eligibility status",
        )
        self.assertEqual(self.active_bytes(REL_A), after)
        self.assertTrue(self.history_verify(self.cfg).get("ok"))


# ---------------------------------------------------------------------------
# History integrity tests
# ---------------------------------------------------------------------------


class HistoryIntegrityTests(_FixtureCase):
    def test_history_chain_and_blobs_intact_after_crash_recovery_and_rollback(self) -> None:
        from migration_index import history, rollback, storage, transaction, verification

        hist = history.History(self.cfg)
        plan, before, after = self.prepare_verified_plan(self.cfg)
        proc = self.crash_apply(self.root, self.cfg, plan, "after_apply_before_commit")
        self.assertEqual(proc.returncode, 90, proc.stderr)
        events = hist.events()
        tx_id = [e for e in events if e.get("event_type") == "prepared"][-1]["transaction_id"]
        blobs_before = sorted(p.name for p in hist.blobs_dir.glob("*") if p.is_file())
        journal_before = hist.journal_path.read_bytes()
        transaction.recovery_restore(tx_id, self.cfg, actor_label="owner")
        journal_after = hist.journal_path.read_bytes()
        self.assertGreaterEqual(len(journal_after), len(journal_before))
        self.assertTrue(journal_after.startswith(journal_before), "journal prefix must never be rewritten")
        for blob_name in blobs_before:
            self.assertTrue((hist.blobs_dir / blob_name).is_file(), f"blob deleted: {blob_name}")
        self.assertTrue(hist.verify().get("ok"))
        self.assertTrue(storage.check_index(self.cfg).get("ok"))

        # Now apply normally, build rollback, apply rollback; history and blobs
        # stay intact and chain verifies throughout.
        self.refresh_for_current_corpus()
        plan2, before2, after2 = self.prepare_verified_plan(self.cfg, tag=b"history-rollback")
        result = self.apply(self.cfg, plan2, actor="owner")
        tx2 = result.get("transaction_id") if isinstance(result, dict) else None
        if not tx2:
            tx2 = self.find_transaction_id(self.cfg, plan2["plan_digest"], prefer_committed=True)
        rb = rollback.build_rollback_plan(tx2, self.cfg)
        if not (self.cfg.state_dir / "plans" / f"{rb['plan_id']}.json").exists():
            from migration_index import consolidation

            consolidation.save_plan(rb, self.cfg)
        verification.verify_plan(rb, fixture_profile(self.cfg), self.cfg)
        rollback.apply_rollback(rb["plan_id"], rb["plan_digest"], self.cfg, actor_label="owner")
        self.assertEqual(self.active_bytes(REL_A), before2)
        for blob_name in blobs_before:
            self.assertTrue((hist.blobs_dir / blob_name).is_file())
        self.assertTrue(hist.verify().get("ok"))

        # Tamper detection: corrupt a blob and corrupt the journal.
        blob_dir = hist.blobs_dir
        blob_files = sorted(p for p in blob_dir.glob("*") if p.is_file())
        self.assertTrue(blob_files)
        victim = blob_files[0]
        original_blob = victim.read_bytes()
        victim.write_bytes(b"corrupted-history-blob\n")
        blob_detected = False
        try:
            hist.get_blob(victim.name)
        except Exception:
            blob_detected = True
        if not hist.verify().get("ok"):
            blob_detected = True
        self.assertTrue(blob_detected, "corrupt history blob was not detected")
        victim.write_bytes(original_blob)
        self.assertTrue(hist.verify().get("ok"))

        original_journal = hist.journal_path.read_bytes()
        text = original_journal.decode("utf-8")
        lines = text.splitlines(keepends=True)
        self.assertTrue(lines)
        first = json.loads(lines[0])
        first["reason"] = "tampered-reason"
        lines[0] = util.canonical_json(first) + "\n"
        hist.journal_path.write_text("".join(lines), encoding="utf-8", newline="\n")
        verdict = hist.verify()
        self.assertFalse(verdict.get("ok", True), "tampered journal must fail verification")
        self.assertTrue(verdict.get("errors"))
        hist.journal_path.write_bytes(original_journal)
        self.assertTrue(hist.verify().get("ok"))


if __name__ == "__main__":
    unittest.main()
