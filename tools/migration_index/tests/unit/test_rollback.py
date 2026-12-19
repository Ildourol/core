"""Unit tests for transaction engine and rollback (temp fixture dirs only)."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from migration_index import TOOL_VERSION, ordering
from migration_index.config import Config
from migration_index.discovery import discover
from migration_index.history import History, derive_transactions
from migration_index.model import digest_object, schema_fingerprint
from migration_index import rollback as rbmod
from migration_index import transaction
from migration_index.util import (
    read_json,
    sha256_bytes,
    sha256_text,
    utc_now_iso,
    write_json_atomic,
)

F1 = "sql/migrations/20240101000001_world.sql"
F2 = "sql/migrations/20240101000002_world.sql"
F4 = "sql/migrations/20240101000003_characters.sql"
F3 = "sql/migrations/20240101000005_world.sql"

ORIG_F1 = b"\xef\xbb\xbf-- migration one\r\nUPDATE t SET a=1;\r\n"
ORIG_F2 = b"CREATE TABLE old_table (id INT);\n"
ORIG_F4 = b"-- unrelated characters\r\nDELETE FROM t WHERE id=9;\r\n"
ORIG_F3 = b"INSERT INTO t_new VALUES (1);\n"


class RollbackFixture(unittest.TestCase):
    test_plan_seq = 0

    def setUp(self) -> None:
        self.rebuild_calls: list[Config] = []
        self._patchers: list[mock._patch] = []

        def fake_rebuild(cfg: Config):
            self.rebuild_calls.append(cfg)
            return {"ok": True, "test_rebuild": True}

        def fake_materialize(plan: dict, cfg: Config):
            hist = History(cfg)
            out: dict[str, bytes | None] = {}
            for f in plan["files"]:
                if f["after_sha256"] is None:
                    out[f["path"]] = None
                elif isinstance(f.get("test_after_hex"), str):
                    out[f["path"]] = bytes.fromhex(f["test_after_hex"])
                else:
                    out[f["path"]] = hist.get_blob(f["after_sha256"])
            return out

        def fake_eligibility(plan: dict, cfg: Config):
            return {
                "eligible": True,
                "reasons": [],
                "files": [
                    {"path": p["path"], "sha256": p["sha256"], "eligible": True, "status": "unreleased-confirmed"}
                    for p in (plan.get("eligibility_paths") or [])
                ],
                "pairs": plan.get("eligibility_paths") or [],
            }

        def fake_load_verification(plan_digest: str, cfg: Config):
            path = cfg.state_dir / "verifications" / f"{plan_digest}.json"
            if not path.is_file():
                return None
            obj = read_json(path)
            return obj if isinstance(obj, dict) else None

        for name, fn in (
            ("_rebuild_index", fake_rebuild),
            ("_materialize_plan", fake_materialize),
            ("_assess_eligibility", fake_eligibility),
            ("_load_verification_evidence", fake_load_verification),
        ):
            patcher = mock.patch.object(transaction, name, new=fn)
            patcher.start()
            self._patchers.append(patcher)

    def tearDown(self) -> None:
        os.environ.pop("MIGRATION_INDEX_CRASH_AT", None)
        for patcher in reversed(self._patchers):
            patcher.stop()

    def new_fixture(self, *, fixture_mode: bool = True, with_f1: bool = True):
        tmp = tempfile.TemporaryDirectory(prefix="mi_tx_")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / ".migration-index-fixture").write_text("fixture\n", encoding="utf-8")
        mig = root / "sql" / "migrations"
        mig.mkdir(parents=True)
        (root / F1).write_bytes(ORIG_F1)
        if with_f1:
            pass
        (root / F2).write_bytes(ORIG_F2)
        (root / F4).write_bytes(ORIG_F4)
        cfg = Config(repo_root=root, fixture_mode=fixture_mode)
        History.ensure_initial_snapshot(cfg, discover(cfg), actor_label="owner")
        return root, cfg

    def _next_plan_id(self) -> str:
        type(self).test_plan_seq += 1
        return f"plan_test_{type(self).test_plan_seq}"

    def make_plan(
        self,
        cfg: Config,
        changes: dict[str, bytes | None],
        *,
        plan_id: str | None = None,
        kind: str = "consolidation",
        owner_reason: str = "test plan",
        dependency_analysis: dict | None = None,
        extra: dict | None = None,
    ) -> dict:
        plan_id = plan_id or self._next_plan_id()
        files = []
        before_hashes: dict[str, str | None] = {}
        after_hashes: dict[str, str | None] = {}
        for path in sorted(changes):
            abs_path = cfg.repo_root / path
            before = abs_path.read_bytes() if abs_path.exists() else None
            after = changes[path]
            before_sha = sha256_bytes(before) if before is not None else None
            after_sha = sha256_bytes(after) if after is not None else None
            if before is None and after is not None:
                action = "create"
            elif before is not None and after is None:
                action = "delete"
            else:
                action = "modify"
            entry = {
                "path": path,
                "action": action,
                "before_sha256": before_sha,
                "after_sha256": after_sha,
                "patch": "",
                "edits": [],
            }
            if after is not None:
                entry["test_after_hex"] = after.hex()
            files.append(entry)
            before_hashes[path] = before_sha
            after_hashes[path] = after_sha
        disc = discover(cfg)
        plan = {
            "plan_id": plan_id,
            "plan_kind": kind,
            "schema_version": 1,
            "tool_version": TOOL_VERSION,
            "created_at": utc_now_iso(),
            "target_head": "test-head",
            "active_corpus_digest": disc.corpus_digest(),
            "config_fingerprint": cfg.config_fingerprint,
            "schema_fingerprint": schema_fingerprint(),
            "runner_fingerprint": ordering.order_fingerprint(disc),
            "candidate_ids": [],
            "strategy": "prune",
            "target": None,
            "files": files,
            "affected_paths": sorted(changes),
            "before_hashes": before_hashes,
            "after_hashes": after_hashes,
            "intended_effects": [],
            "expected_differences": [],
            "eligibility_evidence": {"test": True},
            "dependency_analysis": dependency_analysis or {},
            "verification_requirements": ["fresh-bound-verification"],
            "verification_required": True,
            "rollback_feasibility": {},
            "owner_reason": owner_reason,
            "approval_scope": "single-plan-bound",
            "created_by": "test-owner",
        }
        if extra:
            plan.update(extra)
        plan["plan_digest"] = digest_object(plan)
        write_json_atomic(cfg.state_dir / "plans" / f"{plan_id}.json", plan)
        return plan

    def write_evidence(self, cfg: Config, plan: dict, *, remove: list[str] | None = None, **overrides):
        data = {
            "schema_version": 1,
            "tool_version": TOOL_VERSION,
            "plan_digest": plan["plan_digest"],
            "verification_kind": "mariadb-disposable",
            "runtime_verified": True,
            "verified": True,
            "config_fingerprint": cfg.config_fingerprint,
            "active_corpus_digest": plan["active_corpus_digest"],
            "profile_fingerprint": "profile-test",
            "environment": {
                "host": "127.0.0.1",
                "port": 3307,
                "runner_mode": "client-emulation",
                "observation_granularity": "synthetic-fixture-test",
            },
            "mismatches": [],
            "static_vs_runtime_mismatches": [],
            "generated_at": utc_now_iso(),
        }
        data.update(overrides)
        if data.get("verification_kind") == "fixture-synthetic":
            env = dict(data.get("environment") or {})
            env.setdefault("fixture_mode", True)
            env.setdefault("verification_kind", "fixture-synthetic")
            env.setdefault("runtime_verified", False)
            env.setdefault("observation_granularity", "synthetic-fixture-test")
            env.setdefault("disclaimer", "synthetic fixture verification; not MariaDB runtime evidence")
            data["environment"] = env
            data.setdefault(
                "disclaimer", "synthetic fixture verification; not MariaDB runtime evidence"
            )
        for key in remove or []:
            data.pop(key, None)
        if "verification_digest" not in overrides and "verification_digest" not in (remove or []):
            from migration_index.util import canonical_json

            body = {k: v for k, v in data.items() if k != "verification_digest"}
            data["verification_digest"] = sha256_text(canonical_json(body))
        path = cfg.state_dir / "verifications" / f"{plan['plan_digest']}.json"
        write_json_atomic(path, data)
        return data

    def apply_ok(self, cfg: Config, plan: dict, **kwargs) -> dict:
        self.write_evidence(cfg, plan)
        result = transaction.apply_plan(plan["plan_id"], plan["plan_digest"], cfg, **kwargs)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["exit_code"], 0)
        return result

    def events(self, cfg: Config) -> list[dict]:
        return History(cfg).events()


class TestTransactionAndRollback(RollbackFixture):
    def test_apply_and_rollback_exact_bytes_unrelated_edit_preserved(self) -> None:
        root, cfg = self.new_fixture()
        hist = History(cfg)
        new_f1 = b"\xef\xbb\xbf-- updated one\r\nUPDATE t SET a=2;\r\n"
        plan = self.make_plan(
            cfg,
            {F1: new_f1, F2: None, F3: ORIG_F3},
            owner_reason="consolidate old migration",
        )
        result = self.apply_ok(cfg, plan, actor_label="owner", reason="owner approved merge")
        tx_id = result["transaction_id"]
        self.assertTrue(tx_id.startswith("tx_"))
        self.assertEqual(result["status"], "committed")
        self.assertEqual(result["terminal_event_type"], "committed")
        assert tx_id is not None
        self.assertEqual((root / F1).read_bytes(), new_f1)
        self.assertFalse((root / F2).exists())
        self.assertEqual((root / F3).read_bytes(), ORIG_F3)
        self.assertEqual((root / F4).read_bytes(), ORIG_F4)

        self.assertTrue(hist.verify()["ok"])
        self.assertEqual(len(hist.events()), 4)  # initial + prepared/applied/committed
        rec = hist.transaction(tx_id)
        assert rec is not None
        self.assertEqual(rec["status"], "committed")
        self.assertEqual(rec["plan_digest"], plan["plan_digest"])
        self.assertEqual(rec["event_types"], ["prepared", "applied", "committed"])
        prepared = rec["events"][0]
        self.assertEqual(prepared["prev_event_hash"], hist.events()[0]["event_hash"])
        before_by_path = {e["path"]: e for e in prepared["before_blobs"]}
        after_by_path = {e["path"]: e for e in prepared["after_blobs"]}
        self.assertEqual(before_by_path[F1]["sha256"], sha256_bytes(ORIG_F1))
        self.assertTrue(before_by_path[F1]["present"])
        self.assertEqual(hist.get_blob(sha256_bytes(ORIG_F1)), ORIG_F1)
        self.assertEqual(hist.get_blob(sha256_bytes(new_f1)), new_f1)
        self.assertIsNone(before_by_path[F3]["sha256"])
        self.assertFalse(before_by_path[F3]["present"])
        self.assertFalse(before_by_path[F3]["missing_preimage"])
        self.assertEqual(after_by_path[F3]["sha256"], sha256_bytes(ORIG_F3))
        tx_dir = hist.transaction_dir(tx_id)
        for name in ("plan.json", "approval.json", "diff.json", "verification.json"):
            self.assertTrue((tx_dir / name).is_file(), name)
        self.assertFalse((cfg.state_dir / "staging" / tx_id).exists())
        self.assertFalse((cfg.state_dir / "lock").exists())

        # External unrelated edit before rollback plan; must be preserved.
        new_f4 = b"-- unrelated external edit\r\nDELETE FROM t WHERE id=10;\r\n"
        (root / F4).write_bytes(new_f4)
        rb_plan = rbmod.build_rollback_plan(tx_id, cfg)
        self.assertNotIn("ok", rb_plan)
        self.assertEqual(rb_plan["plan_kind"], "rollback")
        self.assertEqual(rb_plan["rollback_of"], tx_id)
        self.assertEqual(rb_plan["verification_required"], True)
        self.assertEqual(rb_plan["expected_differences"], [])
        self.assertTrue(rb_plan["eligibility_evidence"]["eligible"])
        self.assertTrue((cfg.state_dir / "plans" / f"{rb_plan['plan_id']}.json").is_file())
        rb_files = {f["path"]: f for f in rb_plan["files"]}
        self.assertEqual(rb_files[F1]["action"], "modify")
        self.assertEqual(rb_files[F1]["before_sha256"], sha256_bytes(new_f1))
        self.assertEqual(rb_files[F1]["after_sha256"], sha256_bytes(ORIG_F1))
        self.assertEqual(rb_files[F2]["action"], "create")
        self.assertIsNone(rb_files[F2]["before_sha256"])
        self.assertEqual(rb_files[F2]["after_sha256"], sha256_bytes(ORIG_F2))
        self.assertEqual(rb_files[F3]["action"], "delete")
        self.assertEqual(rb_files[F3]["before_sha256"], sha256_bytes(ORIG_F3))
        self.assertIsNone(rb_files[F3]["after_sha256"])
        self.assertEqual(rb_plan["affected_paths"], sorted([F1, F2, F3]))

        self.write_evidence(cfg, rb_plan)
        events_before = len(hist.events())
        wrong = rbmod.apply_rollback(rb_plan["plan_id"], "0" * 64, cfg, actor_label="owner")
        self.assertFalse(wrong["ok"])
        self.assertEqual(wrong["exit_code"], 4)
        self.assertEqual((root / F1).read_bytes(), new_f1)
        self.assertEqual(len(hist.events()), events_before)

        result2 = rbmod.apply_rollback(rb_plan["plan_id"], rb_plan["plan_digest"], cfg, actor_label="owner")
        self.assertTrue(result2["ok"], result2)
        self.assertEqual(result2["exit_code"], 0)
        self.assertEqual(result2["status"], "rolled_back")
        tx2 = result2["transaction_id"]
        self.assertNotEqual(tx2, tx_id)
        self.assertEqual(result2["rollback_of"], tx_id)
        self.assertEqual((root / F1).read_bytes(), ORIG_F1)  # exact BOM + CRLF
        self.assertEqual((root / F2).read_bytes(), ORIG_F2)
        self.assertFalse((root / F3).exists())
        self.assertEqual((root / F4).read_bytes(), new_f4)  # unrelated external edit preserved

        verify = hist.verify()
        self.assertTrue(verify["ok"], verify["errors"])
        self.assertEqual(len(hist.events()), events_before + 3)
        orig_rec = hist.transaction(tx_id)
        assert orig_rec is not None
        self.assertEqual(orig_rec["status"], "rolled_back")
        self.assertEqual(orig_rec["pre_rollback_status"], "committed")
        self.assertEqual(orig_rec["rolled_back_by"], [tx2])
        self.assertEqual(orig_rec["event_types"], ["prepared", "applied", "committed"])
        rb_rec = hist.transaction(tx2)
        assert rb_rec is not None
        self.assertEqual(rb_rec["status"], "rolled_back")
        self.assertEqual(rb_rec["rollback_of"], tx_id)
        self.assertEqual(rb_rec["event_types"], ["prepared", "applied", "rolled_back"])
        self.assertEqual(rb_rec["events"][-1]["event_type"], "rolled_back")
        self.assertIn("rollback_evidence", rb_rec["events"][-1])
        self.assertFalse((cfg.state_dir / "staging" / tx2).exists())
        self.assertFalse((cfg.state_dir / "lock").exists())

        # Original history is preserved; second rollback is refused without new events.
        again = rbmod.build_rollback_plan(tx_id, cfg)
        self.assertFalse(again.get("ok", True))
        self.assertEqual(again["exit_code"], 4)
        self.assertEqual(again["code"], "already_rolled_back")
        count = len(hist.events())
        again_apply = rbmod.apply_rollback(rb_plan["plan_id"], rb_plan["plan_digest"], cfg, actor_label="owner")
        self.assertFalse(again_apply["ok"])
        self.assertEqual(again_apply["exit_code"], 4)
        self.assertEqual(len(hist.events()), count)
        self.assertTrue(hist.verify()["ok"])

    def test_rollback_external_edit_conflict_and_apply_stale(self) -> None:
        root, cfg = self.new_fixture()
        new_f1 = b"-- first new\nUPDATE t SET a=2;\n"
        plan = self.make_plan(cfg, {F1: new_f1})
        result = self.apply_ok(cfg, plan)
        tx_id = result["transaction_id"]

        external = b"-- external user edit not from tx\n"
        (root / F1).write_bytes(external)
        blocked = rbmod.build_rollback_plan(tx_id, cfg)
        self.assertFalse(blocked["ok"])
        self.assertEqual(blocked["exit_code"], 4)
        self.assertEqual(blocked["code"], "external_edit_conflict")
        self.assertTrue(any(c.get("path") == F1 for c in blocked["conflicts"]))
        self.assertFalse(any(p.name.startswith("plan_rollback_") for p in (cfg.state_dir / "plans").iterdir()))
        self.assertEqual((root / F1).read_bytes(), external)

        # Put file back to tx-after and build a valid rollback plan.
        (root / F1).write_bytes(new_f1)
        rb_plan = rbmod.build_rollback_plan(tx_id, cfg)
        self.assertEqual(rb_plan["plan_kind"], "rollback")
        self.write_evidence(cfg, rb_plan)
        (root / F1).write_bytes(b"-- external edit after plan build\n")
        events_before = len(self.events(cfg))
        res = rbmod.apply_rollback(rb_plan["plan_id"], rb_plan["plan_digest"], cfg, actor_label="owner")
        self.assertFalse(res["ok"])
        self.assertEqual(res["exit_code"], 4)
        self.assertEqual((root / F1).read_bytes(), b"-- external edit after plan build\n")
        self.assertEqual(len(self.events(cfg)), events_before)
        self.assertFalse((cfg.state_dir / "lock").exists())

    def test_approval_actor_and_plan_validation_blocks(self) -> None:
        root, cfg = self.new_fixture()
        new_f1 = b"-- new one\n"
        plan = self.make_plan(cfg, {F1: new_f1})
        self.write_evidence(cfg, plan)
        hist = History(cfg)
        initial_events = len(hist.events())

        for digest in ("0" * 64, None, "", "not-a-digest"):
            res = transaction.apply_plan(plan["plan_id"], digest, cfg, actor_label="owner")
            self.assertFalse(res["ok"])
            self.assertEqual(res["exit_code"], 4)
            self.assertEqual(res["code"], "approval_digest_mismatch")
        for actor in ("", "   ", "agent", "auto", "system", "unknown", "owner-agent", "automatic"):
            res = transaction.apply_plan(plan["plan_id"], plan["plan_digest"], cfg, actor_label=actor)
            self.assertFalse(res["ok"])
            self.assertEqual(res["exit_code"], 4)
            self.assertEqual(res["code"], "invalid_actor_label", actor)
        self.assertEqual((root / F1).read_bytes(), ORIG_F1)
        self.assertEqual(len(hist.events()), initial_events)
        self.assertFalse((cfg.state_dir / "lock").exists())

        res = transaction.apply_plan("plan_does_not_exist", plan["plan_digest"], cfg)
        self.assertEqual(res["exit_code"], 2)
        res = transaction.apply_plan("bad plan id!", plan["plan_digest"], cfg)
        self.assertEqual(res["exit_code"], 2)

        # Tampered plan file -> digest mismatch blocked.
        plan_path = cfg.state_dir / "plans" / f"{plan['plan_id']}.json"
        original_text = plan_path.read_text(encoding="utf-8")
        tampered = json.loads(original_text)
        tampered["owner_reason"] = "tampered reason"
        plan_path.write_text(json.dumps(tampered), encoding="utf-8")
        res = transaction.apply_plan(plan["plan_id"], plan["plan_digest"], cfg)
        self.assertFalse(res["ok"])
        self.assertEqual(res["exit_code"], 4)
        self.assertIn("plan_digest_mismatch", [e.get("code") for e in res["errors"]])
        plan_path.write_text(original_text, encoding="utf-8")

        # Rollback kind cannot be applied through apply_plan.
        rollback_plan = self.make_plan(
            cfg,
            {F1: new_f1},
            kind="rollback",
            extra={"rollback_of": "tx_something"},
        )
        self.write_evidence(cfg, rollback_plan)
        res = transaction.apply_plan(rollback_plan["plan_id"], rollback_plan["plan_digest"], cfg)
        self.assertFalse(res["ok"])
        self.assertEqual(res["exit_code"], 4)
        self.assertIn("plan_kind_not_allowed", [e.get("code") for e in res["errors"]])
        self.assertEqual((root / F1).read_bytes(), ORIG_F1)

    def test_verification_binding_and_fixture_mode(self) -> None:
        root, cfg = self.new_fixture()
        new_f1 = b"-- new one\n"
        plan = self.make_plan(cfg, {F1: new_f1})
        hist = History(cfg)
        initial_events = len(hist.events())

        # Missing evidence.
        res = transaction.apply_plan(plan["plan_id"], plan["plan_digest"], cfg)
        self.assertFalse(res["ok"])
        self.assertEqual(res["exit_code"], 4)
        self.assertIn("verification_missing", [e.get("code") for e in res["errors"]])

        bad_variants = [
            ({"plan_digest": "f" * 64}, "verification_plan_mismatch"),
            ({"verified": False}, "verification_not_verified"),
            ({"mismatches": [{"table": "t"}]}, "verification_mismatches"),
            ({"verification_digest": "short"}, "verification_invalid"),
            ({"active_corpus_digest": "e" * 64}, "verification_corpus_mismatch"),
            ({"config_fingerprint": "wrong"}, "verification_config_mismatch"),
            ({"runtime_verified": False}, "runtime_not_verified"),
            ({"verification_kind": "fixture-synthetic", "runtime_verified": True}, "fixture_runtime_flag_invalid"),
            ({"verification_kind": "other"}, "verification_invalid"),
        ]
        for overrides, expected_code in bad_variants:
            self.write_evidence(cfg, plan, **overrides)
            res = transaction.apply_plan(plan["plan_id"], plan["plan_digest"], cfg)
            self.assertFalse(res["ok"], overrides)
            self.assertEqual(res["exit_code"], 4, overrides)
            self.assertIn(expected_code, [e.get("code") for e in res["errors"]], overrides)
            self.assertEqual((root / F1).read_bytes(), ORIG_F1)
            self.assertEqual(len(hist.events()), initial_events)
            self.assertFalse((cfg.state_dir / "lock").exists())

        # Fixture-synthetic accepted in fixture_mode (with runtime_verified=false).
        plan_fx = self.make_plan(cfg, {F1: b"-- fixture synthetic result\n"})
        self.write_evidence(
            cfg, plan_fx, verification_kind="fixture-synthetic", runtime_verified=False
        )
        res = transaction.apply_plan(plan_fx["plan_id"], plan_fx["plan_digest"], cfg)
        self.assertTrue(res["ok"], res)
        self.assertEqual((root / F1).read_bytes(), b"-- fixture synthetic result\n")

        # Fixture-synthetic rejected in non-fixture config; make plan under non-fixture cfg.
        root2, cfg_nf = self.new_fixture(fixture_mode=False)
        plan_nf = self.make_plan(cfg_nf, {F1: b"-- non fixture\n"})
        self.write_evidence(cfg_nf, plan_nf, verification_kind="fixture-synthetic", runtime_verified=False)
        res = transaction.apply_plan(plan_nf["plan_id"], plan_nf["plan_digest"], cfg_nf)
        self.assertFalse(res["ok"])
        self.assertEqual(res["exit_code"], 4)
        self.assertIn("fixture_verification_not_allowed", [e.get("code") for e in res["errors"]])
        self.assertEqual((root2 / F1).read_bytes(), ORIG_F1)
        # MariaDB runtime evidence works in non-fixture config.
        self.write_evidence(cfg_nf, plan_nf)
        res = transaction.apply_plan(plan_nf["plan_id"], plan_nf["plan_digest"], cfg_nf)
        self.assertTrue(res["ok"], res)
        self.assertEqual((root2 / F1).read_bytes(), b"-- non fixture\n")

    def test_stale_plan_current_mismatch_and_materialize_hash_mismatch(self) -> None:
        root, cfg = self.new_fixture()
        new_f1 = b"-- new one\n"
        plan = self.make_plan(cfg, {F1: new_f1})
        self.write_evidence(cfg, plan)
        (root / F1).write_bytes(b"-- external edit\n")
        events_before = len(self.events(cfg))
        res = transaction.apply_plan(plan["plan_id"], plan["plan_digest"], cfg)
        self.assertFalse(res["ok"])
        self.assertEqual(res["exit_code"], 4)
        self.assertIn(res["code"], ("plan_stale", "plan_stale_files"))
        self.assertEqual((root / F1).read_bytes(), b"-- external edit\n")
        self.assertEqual(len(self.events(cfg)), events_before)
        self.assertFalse((cfg.state_dir / "lock").exists())

        # Restore original and test materialize hash mismatch blocks before prepared.
        (root / F1).write_bytes(ORIG_F1)
        bad_plan = self.make_plan(cfg, {F1: new_f1})
        bad_plan["files"][0]["test_after_hex"] = b"-- different materialized bytes\n".hex()
        # Recompute digest so new approval/plan is internally consistent, but hashes mismatch.
        bad_plan.pop("plan_digest")
        bad_plan["plan_digest"] = digest_object(bad_plan)
        write_json_atomic(cfg.state_dir / "plans" / f"{bad_plan['plan_id']}.json", bad_plan)
        self.write_evidence(cfg, bad_plan)
        bad_file_path = bad_plan["files"][0]["path"]
        res = transaction.apply_plan(bad_plan["plan_id"], bad_plan["plan_digest"], cfg)
        self.assertFalse(res["ok"])
        self.assertEqual(res["exit_code"], 4)
        self.assertEqual(res["code"], "materialize_failed")
        self.assertTrue(any(e.get("code") == "materialize_hash_mismatch" for e in res["errors"]))
        self.assertEqual((root / bad_file_path).read_bytes(), ORIG_F1)
        self.assertEqual(len(self.events(cfg)), events_before)
        self.assertFalse((cfg.state_dir / "lock").exists())

    def test_eligibility_blocked_and_interpreter(self) -> None:
        root, cfg = self.new_fixture()
        plan = self.make_plan(cfg, {F1: b"-- new\n"})
        self.write_evidence(cfg, plan)
        hist = History(cfg)
        events_before = len(hist.events())
        blocked_result = {
            "eligible": False,
            "reasons": [{"code": "applied", "status": "applied", "message": "migration already applied"}],
            "files": [{"path": F1, "eligible": False, "status": "applied"}],
        }
        with mock.patch.object(transaction, "_assess_eligibility", new=lambda plan, cfg: blocked_result):
            res = transaction.apply_plan(plan["plan_id"], plan["plan_digest"], cfg)
        self.assertFalse(res["ok"])
        self.assertEqual(res["exit_code"], 4)
        self.assertEqual(res["code"], "eligibility_blocked")
        self.assertEqual((root / F1).read_bytes(), ORIG_F1)
        self.assertEqual(len(hist.events()), events_before)
        self.assertFalse((cfg.state_dir / "lock").exists())

        interp = transaction._interpret_eligibility_result
        good = interp(
            {"files": {F1: {"eligible": True, "status": "unreleased-confirmed"}}, "eligible": True},
            [(F1, "a" * 64)],
        )
        self.assertTrue(good["eligible"])
        bad = interp(
            {"eligible": True, "files": {F1: {"eligible": False, "status": "applied"}}},
            [(F1, "a" * 64)],
        )
        self.assertFalse(bad["eligible"])
        self.assertFalse(interp(None, []).get("eligible"))

    def test_crash_injection_recovery_status_and_idempotent_restore(self) -> None:
        new_f1 = b"-- crash plan new f1\r\nUPDATE t SET a=5;\r\n"
        for point in (
            "after_prepare",
            "mid_apply",
            "after_apply_before_commit",
            "after_commit_before_cleanup",
        ):
            with self.subTest(point=point):
                root, cfg = self.new_fixture()
                hist = History(cfg)
                plan = self.make_plan(cfg, {F1: new_f1, F2: None, F3: ORIG_F3})
                self.write_evidence(cfg, plan)
                os.environ["MIGRATION_INDEX_CRASH_AT"] = point
                try:
                    with self.assertRaises(SystemExit) as ctx:
                        transaction.apply_plan(plan["plan_id"], plan["plan_digest"], cfg, actor_label="owner")
                    self.assertEqual(ctx.exception.code, 90)
                finally:
                    os.environ.pop("MIGRATION_INDEX_CRASH_AT", None)
                events = hist.events()
                tx_events = [e for e in events if e.get("transaction_id")]
                tx_id = tx_events[-1]["transaction_id"]
                rec = hist.transaction(tx_id)
                assert rec is not None

                if point == "after_commit_before_cleanup":
                    self.assertEqual(rec["status"], "committed")
                    self.assertFalse(rec["incomplete"])
                    self.assertEqual((root / F1).read_bytes(), new_f1)
                    self.assertFalse((root / F2).exists())
                    self.assertEqual((root / F3).read_bytes(), ORIG_F3)
                    # Read-only recovery_status detects stale terminal lock/staging.
                    def tree_snapshot(base: Path) -> dict[str, bytes]:
                        out: dict[str, bytes] = {}
                        if base.exists():
                            for p in sorted(base.rglob("*")):
                                if p.is_file():
                                    out[str(p.relative_to(base))] = p.read_bytes()
                        return out

                    before_state = tree_snapshot(cfg.state_dir)
                    before_hist = tree_snapshot(cfg.history_dir)
                    status = transaction.recovery_status(cfg)
                    self.assertEqual(before_state, tree_snapshot(cfg.state_dir))
                    self.assertEqual(before_hist, tree_snapshot(cfg.history_dir))
                    self.assertTrue(status["journal_ok"])
                    self.assertEqual(status["incomplete_transactions"], [])
                    self.assertIsNotNone(status["lock"])
                    self.assertEqual(status["lock"]["transaction_id"], tx_id)
                    self.assertEqual(status["lock"]["state"], "stale_terminal")
                    self.assertTrue(any(s["transaction_id"] == tx_id for s in status["staging"]))
                    self.assertTrue(status["needs_recovery"])
                    self.assertEqual(status["status"], "recovery_required")
                    # Committed transaction recovery is refused; no journal rewrite.
                    events_before = len(hist.events())
                    refused = transaction.recovery_restore(tx_id, cfg, actor_label="owner")
                    self.assertFalse(refused["ok"])
                    self.assertEqual(refused["exit_code"], 4)
                    self.assertEqual(refused["code"], "transaction_not_incomplete")
                    self.assertEqual(len(hist.events()), events_before)
                    self.assertEqual((root / F1).read_bytes(), new_f1)
                    # A subsequent apply auto-cleans the stale terminal lock/staging.
                    plan2 = self.make_plan(cfg, {F1: b"-- next after committed crash\n"})
                    self.write_evidence(cfg, plan2)
                    res2 = transaction.apply_plan(plan2["plan_id"], plan2["plan_digest"], cfg)
                    self.assertTrue(res2["ok"], res2)
                    self.assertTrue(any(w.get("code") == "stale_terminal_lock_cleaned" for w in res2["warnings"]))
                    self.assertEqual((root / F1).read_bytes(), b"-- next after committed crash\n")
                    self.assertTrue(hist.verify()["ok"])
                    continue

                expected_status = "applied" if point == "after_apply_before_commit" else "prepared"
                self.assertEqual(rec["status"], expected_status)
                self.assertTrue(rec["incomplete"])

                def tree_snapshot2(base: Path) -> dict[str, bytes]:
                    out: dict[str, bytes] = {}
                    if base.exists():
                        for p in sorted(base.rglob("*")):
                            if p.is_file():
                                out[str(p.relative_to(base))] = p.read_bytes()
                    return out

                before_state = tree_snapshot2(cfg.state_dir)
                before_hist = tree_snapshot2(cfg.history_dir)
                status = transaction.recovery_status(cfg)
                self.assertEqual(before_state, tree_snapshot2(cfg.state_dir))
                self.assertEqual(before_hist, tree_snapshot2(cfg.history_dir))
                self.assertTrue(status["journal_ok"])
                self.assertTrue(status["needs_recovery"])
                self.assertEqual(len(status["incomplete_transactions"]), 1)
                info = status["incomplete_transactions"][0]
                self.assertEqual(info["transaction_id"], tx_id)
                self.assertEqual(info["status"], expected_status)
                self.assertTrue(info["lock_matches"])
                self.assertTrue(info["staging_present"])
                self.assertEqual(status["lock"]["state"], "incomplete_transaction")
                self.assertEqual(status["lock"]["transaction_id"], tx_id)
                states = {item["path"]: item["state"] for item in info["files"]}
                if point == "after_prepare":
                    self.assertEqual(states[F1], "before")
                    self.assertEqual(states[F2], "before")
                    self.assertEqual(states[F3], "before")
                elif point == "mid_apply":
                    self.assertEqual(states[F1], "after")
                    self.assertEqual(states[F2], "before")
                    self.assertEqual(states[F3], "before")
                else:
                    self.assertEqual(states[F1], "after")
                    self.assertEqual(states[F2], "after")
                    self.assertEqual(states[F3], "after")

                restored = transaction.recovery_restore(tx_id, cfg, actor_label="owner")
                self.assertTrue(restored["ok"], restored)
                self.assertEqual(restored["exit_code"], 0)
                self.assertEqual(restored["status"], "recovered")
                self.assertEqual((root / F1).read_bytes(), ORIG_F1)
                self.assertEqual((root / F2).read_bytes(), ORIG_F2)
                self.assertFalse((root / F3).exists())
                self.assertEqual((root / F4).read_bytes(), ORIG_F4)
                self.assertFalse((cfg.state_dir / "lock").exists())
                self.assertFalse((cfg.state_dir / "staging" / tx_id).exists())
                verify = hist.verify()
                self.assertTrue(verify["ok"], verify["errors"])
                rec2 = hist.transaction(tx_id)
                assert rec2 is not None
                self.assertEqual(rec2["status"], "recovered")
                self.assertFalse(rec2["incomplete"])
                self.assertEqual(rec2["event_types"][-1], "recovered")
                # Prior events were not rewritten.
                self.assertEqual(events[0]["event_hash"], hist.events()[0]["event_hash"])
                event_count = len(hist.events())

                # Idempotent repeated recovery: no duplicate event, no file mutation.
                again = transaction.recovery_restore(tx_id, cfg, actor_label="owner")
                self.assertTrue(again["ok"], again)
                self.assertEqual(again["status"], "already_recovered")
                self.assertTrue(again.get("idempotent"))
                self.assertEqual(len(hist.events()), event_count)
                self.assertEqual((root / F1).read_bytes(), ORIG_F1)
                self.assertEqual((root / F2).read_bytes(), ORIG_F2)
                self.assertFalse((root / F3).exists())
                status_after = transaction.recovery_status(cfg)
                self.assertTrue(status_after["journal_ok"])
                self.assertFalse(status_after["needs_recovery"])
                self.assertEqual(status_after["status"], "clean")
                self.assertIsNone(status_after["lock"])
                self.assertEqual(status_after["incomplete_transactions"], [])

    def test_recovery_refuses_external_edit_and_missing_preimage(self) -> None:
        root, cfg = self.new_fixture()
        hist = History(cfg)
        new_f1 = b"-- crash new\r\nUPDATE t SET a=7;\r\n"
        plan = self.make_plan(cfg, {F1: new_f1, F2: None, F3: ORIG_F3})
        self.write_evidence(cfg, plan)
        os.environ["MIGRATION_INDEX_CRASH_AT"] = "mid_apply"
        try:
            with self.assertRaises(SystemExit):
                transaction.apply_plan(plan["plan_id"], plan["plan_digest"], cfg)
        finally:
            os.environ.pop("MIGRATION_INDEX_CRASH_AT", None)
        tx_id = [e for e in hist.events() if e.get("transaction_id")][-1]["transaction_id"]
        external = b"-- external edit while incomplete\r\n"
        (root / F1).write_bytes(external)
        events_before = len(hist.events())
        refused = transaction.recovery_restore(tx_id, cfg)
        self.assertFalse(refused["ok"])
        self.assertEqual(refused["exit_code"], 4)
        self.assertEqual(refused["code"], "recovery_conflict")
        self.assertTrue(any(e.get("code") == "external_edit_conflict" and e.get("path") == F1 for e in refused["errors"]))
        self.assertEqual((root / F1).read_bytes(), external)
        self.assertEqual((root / F2).read_bytes(), ORIG_F2)
        self.assertEqual(len(hist.events()), events_before)
        status = transaction.recovery_status(cfg)
        self.assertTrue(any(d.get("code") == "external_edit_conflict" for d in status["discrepancies"]))

        # Missing preimage: crash after full apply, delete before blob, no partial mutation.
        root2, cfg2 = self.new_fixture()
        hist2 = History(cfg2)
        plan2 = self.make_plan(cfg2, {F1: new_f1, F2: None, F3: ORIG_F3})
        self.write_evidence(cfg2, plan2)
        os.environ["MIGRATION_INDEX_CRASH_AT"] = "after_apply_before_commit"
        try:
            with self.assertRaises(SystemExit):
                transaction.apply_plan(plan2["plan_id"], plan2["plan_digest"], cfg2)
        finally:
            os.environ.pop("MIGRATION_INDEX_CRASH_AT", None)
        tx2 = [e for e in hist2.events() if e.get("transaction_id")][-1]["transaction_id"]
        blob_path = hist2.blob_path(sha256_bytes(ORIG_F1))
        self.assertTrue(blob_path.is_file())
        blob_path.unlink()
        events_before2 = len(hist2.events())
        refused2 = transaction.recovery_restore(tx2, cfg2)
        self.assertFalse(refused2["ok"])
        self.assertEqual(refused2["exit_code"], 4)
        self.assertEqual(refused2["code"], "recovery_conflict")
        self.assertTrue(any(e.get("code") == "missing_preimage" and e.get("path") == F1 for e in refused2["errors"]))
        # Atomic preflight: F2 (restorable) was not written back and F3 not removed.
        self.assertEqual((root2 / F1).read_bytes(), new_f1)
        self.assertFalse((root2 / F2).exists())
        self.assertEqual((root2 / F3).read_bytes(), ORIG_F3)
        self.assertEqual(len(hist2.events()), events_before2)
        status2 = transaction.recovery_status(cfg2)
        self.assertTrue(any(d.get("code") == "missing_preimage" for d in status2["discrepancies"]))
        info = status2["incomplete_transactions"][0]
        self.assertTrue(any(m.get("path") == F1 for m in info["missing_preimages"]))

    def test_apply_failure_rolls_back_exact_and_appends_aborted_then_retry(self) -> None:
        root, cfg = self.new_fixture()
        hist = History(cfg)
        new_f1 = b"-- retry\r\nUPDATE t SET a=9;\r\n"
        plan = self.make_plan(cfg, {F1: new_f1, F2: None, F3: ORIG_F3})
        self.write_evidence(cfg, plan)
        calls = {"n": 0}

        def flaky_rebuild(c):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("boom-index")
            self.rebuild_calls.append(c)
            return {"ok": True}

        with mock.patch.object(transaction, "_rebuild_index", new=flaky_rebuild):
            res = transaction.apply_plan(plan["plan_id"], plan["plan_digest"], cfg)
        self.assertFalse(res["ok"])
        self.assertEqual(res["exit_code"], 4)
        self.assertEqual(res["status"], "aborted")
        self.assertEqual(res["errors"][0]["code"], "apply_failed")
        tx_id = res["transaction_id"]
        self.assertEqual((root / F1).read_bytes(), ORIG_F1)
        self.assertEqual((root / F2).read_bytes(), ORIG_F2)
        self.assertFalse((root / F3).exists())
        verify = hist.verify()
        self.assertTrue(verify["ok"], verify["errors"])
        rec = hist.transaction(tx_id)
        assert rec is not None
        self.assertEqual(rec["status"], "aborted")
        self.assertFalse(rec["incomplete"])
        self.assertEqual(rec["event_types"], ["prepared", "applied", "aborted"])
        aborted_ev = rec["events"][-1]
        self.assertEqual(aborted_ev["recovery_info"]["restored"], True)
        self.assertIn("boom-index", aborted_ev["error"]["message"])
        self.assertFalse((cfg.state_dir / "lock").exists())
        self.assertFalse((cfg.state_dir / "staging" / tx_id).exists())
        # Blobs remain intact even after abort.
        self.assertTrue(hist.has_blob(sha256_bytes(ORIG_F1)))
        self.assertTrue(hist.has_blob(sha256_bytes(new_f1)))

        # Retry the same plan succeeds: no incomplete tx remains.
        res2 = transaction.apply_plan(plan["plan_id"], plan["plan_digest"], cfg)
        self.assertTrue(res2["ok"], res2)
        self.assertEqual(res2["status"], "committed")
        self.assertNotEqual(res2["transaction_id"], tx_id)
        self.assertEqual((root / F1).read_bytes(), new_f1)
        self.assertFalse((root / F2).exists())
        self.assertEqual((root / F3).read_bytes(), ORIG_F3)
        self.assertTrue(hist.verify()["ok"])

    def test_rollback_older_conflict_with_later_tx_and_independent_proof(self) -> None:
        root, cfg = self.new_fixture()
        plan1 = self.make_plan(cfg, {F1: b"-- tx1 changes f1\n"})
        tx1 = self.apply_ok(cfg, plan1)["transaction_id"]
        plan2 = self.make_plan(cfg, {F4: b"-- tx2 changes f4\n"})
        tx2 = self.apply_ok(cfg, plan2)["transaction_id"]

        blocked = rbmod.build_rollback_plan(tx1, cfg)
        self.assertFalse(blocked["ok"])
        self.assertEqual(blocked["exit_code"], 4)
        self.assertEqual(blocked["code"], "later_transaction_conflict")
        self.assertTrue(any(c.get("later_transaction_id") == tx2 for c in blocked["conflicts"]))
        self.assertTrue(any(c.get("kind") == "dependency_unproven" for c in blocked["conflicts"]))
        self.assertIn("Rollback later", blocked["recommendation"])
        self.assertTrue(any(item["transaction_id"] == tx2 for item in blocked["later_transactions"]))
        self.assertFalse(any(p.name.startswith("plan_rollback_") for p in (cfg.state_dir / "plans").iterdir()))

        # Provide explicit independent proof in the later tx artifact (artifacts are evidence).
        artifact = cfg.history_dir / "transactions" / tx2 / "plan.json"
        later_plan = read_json(artifact)
        later_plan["dependency_analysis"] = {"independent": True, "checked": True, "independent_of": [tx1]}
        write_json_atomic(artifact, later_plan)
        rb_plan = rbmod.build_rollback_plan(tx1, cfg)
        self.assertEqual(rb_plan.get("plan_kind"), "rollback")
        self.assertEqual(rb_plan["rollback_of"], tx1)
        self.assertEqual(rb_plan["affected_paths"], [F1])
        self.assertEqual(rb_plan["dependency_analysis"]["later_transactions"][0]["independent"], True)
        self.write_evidence(cfg, rb_plan)
        res = rbmod.apply_rollback(rb_plan["plan_id"], rb_plan["plan_digest"], cfg)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["status"], "rolled_back")
        self.assertEqual((root / F1).read_bytes(), ORIG_F1)
        self.assertEqual((root / F4).read_bytes(), b"-- tx2 changes f4\n")
        hist = History(cfg)
        self.assertTrue(hist.verify()["ok"])
        self.assertEqual(hist.transaction(tx1)["status"], "rolled_back")
        self.assertEqual(hist.transaction(tx2)["status"], "committed")

    def test_rollback_eligibility_deployed_blocked_and_fresh_recheck(self) -> None:
        root, cfg = self.new_fixture()
        plan = self.make_plan(cfg, {F1: b"-- tx new f1\n"})
        tx_id = self.apply_ok(cfg, plan)["transaction_id"]
        deployed = {
            "eligible": False,
            "reasons": [{"code": "deployed", "status": "distributed", "message": "migration distributed since tx"}],
            "files": [{"path": F1, "eligible": False, "status": "distributed"}],
        }
        with mock.patch.object(transaction, "_assess_eligibility", new=lambda plan, cfg: deployed):
            blocked = rbmod.build_rollback_plan(tx_id, cfg)
        self.assertFalse(blocked["ok"])
        self.assertEqual(blocked["exit_code"], 4)
        self.assertEqual(blocked["code"], "eligibility_blocked")
        self.assertFalse(any(p.name.startswith("plan_rollback_") for p in (cfg.state_dir / "plans").iterdir()))

        rb_plan = rbmod.build_rollback_plan(tx_id, cfg)
        self.assertEqual(rb_plan.get("plan_kind"), "rollback")
        self.write_evidence(cfg, rb_plan)
        events_before = len(self.events(cfg))
        with mock.patch.object(transaction, "_assess_eligibility", new=lambda plan, cfg: deployed):
            blocked_apply = rbmod.apply_rollback(rb_plan["plan_id"], rb_plan["plan_digest"], cfg)
        self.assertFalse(blocked_apply["ok"])
        self.assertEqual(blocked_apply["exit_code"], 4)
        self.assertEqual(blocked_apply["code"], "eligibility_blocked")
        self.assertEqual(len(self.events(cfg)), events_before)
        self.assertEqual((root / F1).read_bytes(), b"-- tx new f1\n")
        self.assertFalse((cfg.state_dir / "lock").exists())

    def test_rollback_missing_preimage_blocked(self) -> None:
        root, cfg = self.new_fixture()
        plan = self.make_plan(cfg, {F1: b"-- tx new f1\n"})
        tx_id = self.apply_ok(cfg, plan)["transaction_id"]
        hist = History(cfg)
        hist.blob_path(sha256_bytes(ORIG_F1)).unlink()
        blocked = rbmod.build_rollback_plan(tx_id, cfg)
        self.assertFalse(blocked["ok"])
        self.assertEqual(blocked["exit_code"], 4)
        self.assertEqual(blocked["code"], "missing_preimages")
        self.assertTrue(any(
            e.get("code") == "missing_preimage" and e.get("path") == F1 for e in blocked["errors"]
        ))
        self.assertFalse(any(p.name.startswith("plan_rollback_") for p in (cfg.state_dir / "plans").iterdir()))

    def test_recovery_status_clean_and_unknown_ids(self) -> None:
        root, cfg = self.new_fixture()
        hist = History(cfg)
        plan = self.make_plan(cfg, {F1: b"-- clean apply\n"})
        result = self.apply_ok(cfg, plan)
        tx_id = result["transaction_id"]
        status = transaction.recovery_status(cfg)
        self.assertTrue(status["ok"])
        self.assertTrue(status["journal_ok"])
        self.assertFalse(status["needs_recovery"])
        self.assertEqual(status["status"], "clean")
        self.assertEqual(status["incomplete_transactions"], [])
        self.assertIsNone(status["lock"])
        self.assertEqual(status["staging"], [])

        bad = transaction.recovery_restore("not a tx id", cfg)
        self.assertEqual(bad["exit_code"], 2)
        unknown = transaction.recovery_restore("tx_does_not_exist", cfg)
        self.assertEqual(unknown["exit_code"], 2)
        self.assertEqual(unknown["code"], "unknown_transaction")
        committed = transaction.recovery_restore(tx_id, cfg)
        self.assertFalse(committed["ok"])
        self.assertEqual(committed["exit_code"], 4)
        self.assertEqual(committed["code"], "transaction_not_incomplete")
        self.assertEqual(committed.get("transaction_status"), "committed")
        self.assertTrue(hist.verify()["ok"])
        bad_actor = transaction.recovery_restore("tx_whatever", cfg, actor_label="agent")
        self.assertFalse(bad_actor["ok"])
        self.assertEqual(bad_actor["exit_code"], 4)


if __name__ == "__main__":
    unittest.main()
