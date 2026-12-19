"""Integration tests for consolidation, manual edits, verification, apply,
history and rollback workflows in disposable fixture repositories.
"""

from __future__ import annotations

import json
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
from common import IntegrationCase, read_json, read_jsonl  # noqa: E402

WORKFLOW_READY = common.workflow_ready()


def _find_plan_id(data) -> str | None:
    if isinstance(data, dict):
        for key in ("plan_id",):
            value = data.get(key)
            if isinstance(value, str) and value.startswith("plan_"):
                return value
        for value in data.values():
            found = _find_plan_id(value)
            if found:
                return found
    elif isinstance(data, list):
        for item in data:
            found = _find_plan_id(item)
            if found:
                return found
    elif isinstance(data, str) and data.startswith("plan_"):
        return data
    return None


def _find_digest(data) -> str | None:
    if isinstance(data, dict):
        for key in ("plan_digest", "approve_digest"):
            value = data.get(key)
            if isinstance(value, str) and len(value) == 64:
                return value
        for value in data.values():
            found = _find_digest(value)
            if found:
                return found
    elif isinstance(data, list):
        for item in data:
            found = _find_digest(item)
            if found:
                return found
    return None


def _journal_events(repo: support.FixtureRepo) -> list[dict]:
    path = repo.history_dir / "history.jsonl"
    if not path.is_file():
        return []
    return read_jsonl(path)


class _WorkflowCase(IntegrationCase):
    fixture_name = "golden/correction_chain"

    def setUp(self) -> None:
        super().setUp()
        self.repo = support.FixtureRepo(self.fixture_name, schema=True)
        self.addCleanup(self.repo.close)
        # Empty suppressions file keeps conflict loading quiet in fixtures.
        self.repo.suppressions_path.parent.mkdir(parents=True, exist_ok=True)
        self.repo.suppressions_path.write_text(
            json.dumps({"schema_version": 1, "suppressions": []}, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        self.repo.write_eligibility()
        self.profile = self.repo.write_fixture_profile()
        self.build(self.repo)

    def _make_manual_edit_plan(self, target_name: str = "20260101000003_world.sql"):
        """Create a digest-bound manual correction plan with expected differences via CLI."""
        from migration_index import editing  # lazy import for strict unified diff helper

        relpath = f"sql/migrations/{target_name}"
        target = self.repo.root / relpath
        before = target.read_bytes()
        old_token = b"`level` = 30"
        new_token = b"`level` = 31"
        self.assertIn(old_token, before)
        after = before.replace(old_token, new_token, 1)
        self.assertNotEqual(before, after)
        patch = editing.build_file_patch(relpath, before, after)
        differences = [
            {
                "database": "world",
                "table": "creature_template",
                "key": {"entry": 1001},
                "column": "level",
                "value": 31,
                "kind": "row_value",
                "side": "candidate",
                "rationale": "Synthetic fixture manual correction expected difference.",
            }
        ]
        patch_path = self.repo.write_file("tools/migration_index/fixture_manual_edit.patch", patch)
        diffs_path = self.repo.write_expected_differences(differences)
        result = self.cli_json(
            self.repo,
            "edit",
            "plan",
            "--file",
            relpath,
            "--patch",
            str(patch_path),
            "--reason",
            "Synthetic fixture manual correction with expected difference",
            "--expected-differences",
            str(diffs_path),
        )
        plan_id = _find_plan_id(result)
        self.assertIsNotNone(plan_id, f"edit plan result missing plan_id: {result!r}")
        plan = self.plan_file(self.repo, plan_id)
        self.assertEqual(plan.get("plan_id"), plan_id)
        return plan, relpath, before, after, differences


@unittest.skipUnless(WORKFLOW_READY, "workflow modules/CLI not available yet")
class ConsolidationWorkflowTests(_WorkflowCase):
    def test_consolidation_audit_show_and_plan_creation(self) -> None:
        audit_path = self.repo.root / "fixture_consolidation_audit.json"
        proc, data = support.run_cli_json(
            self.repo.root,
            ["consolidation", "audit", "--output", str(audit_path)],
        )
        self.assertSuccess(proc, data, "consolidation audit")
        self.assertTrue(audit_path.is_file())
        audit = read_json(audit_path)
        candidates = [
            d
            for d in support.iter_dicts(audit)
            if isinstance(d.get("id"), str)
            and d["id"].startswith("cand_")
            and "candidates" not in d
        ]
        self.assertTrue(candidates, f"no consolidation candidates detected: {audit!r}")
        # Select a proven candidate tied to the correction-chain fixture files
        # whose proposed edit supports prune/remove-file (not merge/combine).
        prune_types = {
            "fully_superseded_file",
            "partially_superseded_file",
            "correction_chain",
            "same_value_rewrite",
            "exact_duplicate",
        }
        chosen = next(
            (
                c
                for c in candidates
                if c.get("proof_status") == "proven"
                and c.get("type") in prune_types
                and any("2026010100000" in str(f) for f in (c.get("files") or []))
            ),
            None,
        )
        if chosen is None:
            chosen = next(
                (c for c in candidates if c.get("proof_status") == "proven" and c.get("type") in prune_types),
                None,
            )
        if chosen is None:
            chosen = next((c for c in candidates if c.get("proof_status") == "proven"), candidates[0])
        cand_id = chosen["id"]
        self.assertIn("files", chosen)
        show = self.cli_json(self.repo, "consolidation", "show", cand_id)
        self.assertIn(cand_id, json.dumps(show))
        self.assertIn(chosen.get("type") or "", json.dumps(show))
        # Plan creation for the proven candidate (prune supports all proven
        # structured-edit types; remove-file is the obvious default for a
        # fully superseded single-statement file).
        strategy = "remove-file" if chosen.get("type") == "fully_superseded_file" else "prune"
        plan_result = self.cli_json(
            self.repo,
            "consolidation",
            "plan",
            "--candidate",
            cand_id,
            "--strategy",
            strategy,
            "--reason",
            "Synthetic fixture consolidation plan",
        )
        plan_id = _find_plan_id(plan_result)
        self.assertIsNotNone(plan_id, f"plan_id missing from consolidation plan result: {plan_result!r}")
        plan = self.plan_file(self.repo, plan_id)
        self.assertEqual(plan.get("plan_kind"), "consolidation")
        self.assertEqual(plan.get("strategy"), strategy)
        self.assertIn(cand_id, plan.get("candidate_ids") or [])
        self.assertEqual(plan.get("approval_scope"), "single-plan-bound")
        self.assertTrue(plan.get("files"))
        self.assertEqual(plan.get("expected_differences"), [])
        util = support.lazy_import("migration_index.util")
        recomputed = util.sha256_text(util.canonical_json({k: v for k, v in plan.items() if k != "plan_digest"}))
        self.assertEqual(plan.get("plan_digest"), recomputed)
        shown_plan = self.cli_json(self.repo, "plan", "show", plan_id)
        shown_text = json.dumps(shown_plan)
        self.assertIn(plan_id, shown_text)
        self.assertIn(plan["plan_digest"], shown_text)
        # Fixture verification accepts the pure consolidation plan as synthetic
        # evidence only (never runtime verified).
        verify_result = self.cli_json(
            self.repo,
            "plan",
            "verify",
            plan_id,
            "--profile",
            str(self.profile),
        )
        self.assertNotEqual(verify_result.get("ok"), False, verify_result)
        evidence_path = self.repo.state_dir / "verifications" / f"{plan['plan_digest']}.json"
        self.assertTrue(evidence_path.is_file(), f"verification evidence missing: {evidence_path}")
        evidence = read_json(evidence_path)
        self.assertEqual(evidence.get("plan_digest"), plan["plan_digest"])
        self.assertEqual(evidence.get("verification_kind"), "fixture-synthetic")
        self.assertIs(evidence.get("runtime_verified"), False)
        self.assertIs(evidence.get("verified"), True)


@unittest.skipUnless(WORKFLOW_READY, "workflow modules/CLI not available yet")
class EditApplyHistoryRollbackTests(_WorkflowCase):
    def test_edit_plan_verify_reject_wrong_digest_apply_history_and_rollback(self) -> None:
        plan, relpath, before, after, differences = self._make_manual_edit_plan()
        plan_id = plan["plan_id"]
        plan_digest = plan["plan_digest"]
        self.assertEqual(plan.get("plan_kind"), "semantic-change")
        self.assertEqual(plan.get("expected_differences"), differences)
        self.assertEqual(plan.get("owner_reason"), "Synthetic fixture manual correction with expected difference")
        # Plan file matches digest.
        stored = self.plan_file(self.repo, plan_id)
        self.assertEqual(stored.get("plan_digest"), plan_digest)
        self.assertEqual(stored.get("expected_differences"), differences)
        # Show via CLI.
        shown = self.cli_json(self.repo, "plan", "show", plan_id)
        shown_text = json.dumps(shown)
        self.assertIn(plan_id, shown_text)
        self.assertIn(plan_digest, shown_text)
        # Fixture verification writes synthetic evidence bound to plan digest.
        verified = self.cli_json(
            self.repo,
            "plan",
            "verify",
            plan_id,
            "--profile",
            str(self.profile),
        )
        self.assertNotEqual(verified.get("ok"), False, verified)
        evidence_path = self.repo.state_dir / "verifications" / f"{plan_digest}.json"
        self.assertTrue(evidence_path.is_file())
        evidence = read_json(evidence_path)
        self.assertEqual(evidence.get("plan_digest"), plan_digest)
        self.assertEqual(evidence.get("verification_kind"), "fixture-synthetic")
        self.assertIs(evidence.get("runtime_verified"), False)
        self.assertIs(evidence.get("verified"), True)
        # Approval digest mismatch is rejected without mutating active SQL.
        sql_before_failed_apply = self.repo.snapshot_migration_bytes()
        proc_bad, data_bad = support.run_cli_json(
            self.repo.root,
            [
                "plan",
                "apply",
                plan_id,
                "--approve-digest",
                "0" * 64,
                "--actor",
                "owner",
            ],
        )
        self.assertEqual(
            proc_bad.returncode,
            4,
            f"wrong digest must be blocked with exit 4: stdout={proc_bad.stdout!r} stderr={proc_bad.stderr!r}",
        )
        self.assertEqual(self.repo.snapshot_migration_bytes(), sql_before_failed_apply)
        self.assertFalse(
            any(e.get("event_type") == "committed" for e in _journal_events(self.repo)),
            "failed approval must not commit a transaction",
        )
        # Exact digest apply succeeds and changes only the target file.
        apply_result = self.cli_json(
            self.repo,
            "plan",
            "apply",
            plan_id,
            "--approve-digest",
            plan_digest,
            "--actor",
            "owner",
        )
        self.assertNotEqual(apply_result.get("ok"), False, apply_result)
        self.assertEqual((self.repo.root / relpath).read_bytes(), after)
        active_after_apply = self.repo.snapshot_migration_bytes()
        for name, original_bytes in sql_before_failed_apply.items():
            if name == Path(relpath).name:
                self.assertEqual(active_after_apply[name], after)
            else:
                self.assertEqual(active_after_apply[name], original_bytes, f"unrelated file changed: {name}")
        self.cli_json(self.repo, "check")
        events = _journal_events(self.repo)
        plan_events = [e for e in events if e.get("plan_digest") == plan_digest]
        event_types = {e.get("event_type") for e in plan_events}
        self.assertIn("prepared", event_types)
        self.assertIn("applied", event_types)
        self.assertIn("committed", event_types)
        tx1 = next(e["transaction_id"] for e in plan_events if e.get("event_type") == "committed")
        # History list/show/verify/diff commands.
        hist_list = self.cli_json(self.repo, "history", "list")
        self.assertIn(tx1, json.dumps(hist_list))
        hist_show = self.cli_json(self.repo, "history", "show", tx1)
        show_text = json.dumps(hist_show)
        self.assertIn(tx1, show_text)
        self.assertIn(plan_digest, show_text)
        hist_verify = self.cli_json(self.repo, "history", "verify")
        self.assertNotEqual(hist_verify.get("ok"), False, hist_verify)
        hist_diff = self.cli_json(self.repo, "history", "diff", tx1)
        diff_text = json.dumps(hist_diff)
        self.assertTrue(
            "20260101000003_world.sql" in diff_text or "manual_patch" in diff_text or "@@" in diff_text,
            f"history diff did not describe the changed file: {hist_diff!r}",
        )
        # Rollback plan/verify/apply restores exact original bytes.
        original_snapshot = {
            "20260101000003_world.sql": before,
        }
        rollback_plan_data = self.cli_json(self.repo, "rollback", "plan", tx1)
        rb_plan_id = _find_plan_id(rollback_plan_data)
        self.assertIsNotNone(rb_plan_id, rollback_plan_data)
        rb_plan = self.plan_file(self.repo, rb_plan_id)
        self.assertEqual(rb_plan.get("plan_kind"), "rollback")
        rb_digest = rb_plan["plan_digest"]
        self.assertEqual(_find_digest(rollback_plan_data) or rb_digest, rb_digest)
        rb_verify = self.cli_json(
            self.repo,
            "rollback",
            "verify",
            rb_plan_id,
            "--profile",
            str(self.profile),
        )
        self.assertNotEqual(rb_verify.get("ok"), False, rb_verify)
        # Wrong rollback digest blocked.
        proc_rb_bad, _ = support.run_cli_json(
            self.repo.root,
            [
                "rollback",
                "apply",
                rb_plan_id,
                "--approve-digest",
                "f" * 64,
                "--actor",
                "owner",
            ],
        )
        self.assertEqual(proc_rb_bad.returncode, 4, proc_rb_bad.stdout + proc_rb_bad.stderr)
        self.assertEqual((self.repo.root / relpath).read_bytes(), after)
        rb_result = self.cli_json(
            self.repo,
            "rollback",
            "apply",
            rb_plan_id,
            "--approve-digest",
            rb_digest,
            "--actor",
            "owner",
        )
        self.assertNotEqual(rb_result.get("ok"), False, rb_result)
        # Byte-identical restoration of the edited file.
        self.assertEqual((self.repo.root / relpath).read_bytes(), original_snapshot["20260101000003_world.sql"])
        self.cli_json(self.repo, "check")
        events_after = _journal_events(self.repo)
        tx_ids = {e.get("transaction_id") for e in events_after}
        self.assertIn(tx1, tx_ids)
        self.assertTrue(len(tx_ids) >= 2, f"expected both apply and rollback transactions: {tx_ids}")
        rolled = [e for e in events_after if e.get("event_type") in ("rolled_back",)]
        self.assertTrue(rolled, "rollback event missing from history")
        self.assertTrue(
            any(e.get("rollback_of") == tx1 or e.get("transaction_id") != tx1 for e in rolled),
            rolled,
        )
        hist_verify_after = self.cli_json(self.repo, "history", "verify")
        self.assertNotEqual(hist_verify_after.get("ok"), False, hist_verify_after)
        final_list = self.cli_json(self.repo, "history", "list")
        final_list_text = json.dumps(final_list)
        for tx in tx_ids:
            if tx:
                self.assertIn(tx, final_list_text)


@unittest.skipUnless(WORKFLOW_READY, "workflow modules/CLI not available yet")
class CrashRecoveryIntegrationTests(_WorkflowCase):
    def test_crash_mid_apply_then_recovery_status_and_restore(self) -> None:
        plan, relpath, before, after, _differences = self._make_manual_edit_plan()
        plan_id = plan["plan_id"]
        plan_digest = plan["plan_digest"]
        self.cli_json(self.repo, "plan", "verify", plan_id, "--profile", str(self.profile))
        proc = support.run_cli(
            [
                "--json",
                "plan",
                "apply",
                plan_id,
                "--approve-digest",
                plan_digest,
                "--actor",
                "owner",
            ],
            env={"MIGRATION_INDEX_CRASH_AT": "mid_apply"},
            repo_root=self.repo.root,
        )
        self.assertEqual(
            proc.returncode,
            90,
            f"crash injection must exit 90: stdout={proc.stdout!r} stderr={proc.stderr!r}",
        )
        events = _journal_events(self.repo)
        prepared = [
            e for e in events if e.get("event_type") == "prepared" and e.get("plan_digest") == plan_digest
        ]
        self.assertTrue(prepared, f"prepared event missing after crash: {events!r}")
        self.assertFalse(
            any(e.get("event_type") == "committed" and e.get("plan_digest") == plan_digest for e in events),
            "crashed apply must not be committed",
        )
        tx_id = prepared[-1]["transaction_id"]
        status = self.cli_json(self.repo, "recovery", "status")
        self.assertIn(tx_id, json.dumps(status))
        restored = self.cli_json(self.repo, "recovery", "restore", tx_id, "--actor", "owner")
        self.assertNotEqual(restored.get("ok"), False, restored)
        self.assertEqual((self.repo.root / relpath).read_bytes(), before)
        self.cli_json(self.repo, "check")
        hist_verify = self.cli_json(self.repo, "history", "verify")
        self.assertNotEqual(hist_verify.get("ok"), False, hist_verify)
        status_after = self.cli_json(self.repo, "recovery", "status")
        self.assertIsInstance(status_after, dict)


if __name__ == "__main__":
    unittest.main()
