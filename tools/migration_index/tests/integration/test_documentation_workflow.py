"""Documentation workflow integration tests (synthetic disposable fixtures only).

Covers approved manual edit apply/rollback, approved consolidation/remove-file,
and a synthetic committed combine ledger record.  All SQL is copied/written
inside temporary fixture repositories; the real active corpus is never touched.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

TOOL_ROOT = Path(__file__).resolve().parents[2]
TESTS_DIR = Path(__file__).resolve().parents[1]
INTEGRATION_DIR = Path(__file__).resolve().parent
for _p in (TOOL_ROOT, TESTS_DIR, INTEGRATION_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import support  # noqa: E402
from migration_index import config as config_mod, documentation, editing, storage  # noqa: E402
from migration_index.history import History  # noqa: E402


def _data(envelope):
    if isinstance(envelope, dict) and isinstance(envelope.get("data"), dict):
        return envelope["data"]
    return envelope if isinstance(envelope, dict) else {}


def _success(proc, envelope, label=""):
    if proc.returncode != 0:
        raise AssertionError(f"{label}: exit {proc.returncode}\nstdout:\n{proc.stdout[-4000:]}\nstderr:\n{proc.stderr[-4000:]}")
    if isinstance(envelope, dict) and envelope.get("ok") is False:
        raise AssertionError(f"{label}: envelope ok=false: {envelope!r}")
    return _data(envelope)


class DocumentationWorkflowTests(unittest.TestCase):
    def make_repo(self, fixture: str | None = None, *, schema: bool = True) -> support.FixtureRepo:
        repo = support.FixtureRepo(fixture, schema=schema)
        self.addCleanup(repo.close)
        return repo

    def cli_ok(self, repo: support.FixtureRepo, *args: str):
        proc, env = support.run_cli_json(repo.root, args)
        return _success(proc, env, " ".join(args))

    def docs_verify_ok(self, repo: support.FixtureRepo):
        data = self.cli_ok(repo, "docs", "verify")
        self.assertTrue(data.get("ok"), data)
        return data

    def test_edit_apply_rollback_regenerates_docs_and_history_reports(self) -> None:
        repo = self.make_repo("golden/correction_chain")
        repo.write_eligibility()
        profile = repo.write_fixture_profile()
        repo.write_file("docs/database/migration-index/MANUAL.md", "# Manual guide\n\nKeep me.\n")
        manual = repo.root / "docs/database/migration-index/MANUAL.md"
        build = self.cli_ok(repo, "build")
        self.assertTrue(build.get("docs", {}).get("ok"), build.get("docs"))
        self.docs_verify_ok(repo)

        relpath = "sql/migrations/20260101000003_world.sql"
        target = repo.root / relpath
        before = target.read_bytes()
        old = b"`level` = 30"
        new = b"`level` = 31"
        self.assertIn(old, before)
        after = before.replace(old, new, 1)
        patch = editing.build_file_patch(relpath, before, after)
        patch_path = repo.write_file("tools/migration_index/edit.patch", patch)
        differences = [
            {
                "database": "world",
                "table": "creature_template",
                "key": {"entry": 1001},
                "column": "level",
                "value": 31,
                "kind": "row_value",
                "side": "candidate",
                "rationale": "Synthetic fixture manual correction.",
            }
        ]
        diffs_path = repo.write_expected_differences(differences)
        plan_data = self.cli_ok(
            repo,
            "edit",
            "plan",
            "--file",
            relpath,
            "--patch",
            str(patch_path),
            "--reason",
            "Synthetic documentation workflow edit",
            "--expected-differences",
            str(diffs_path),
        )
        self.assertTrue(plan_data.get("docs", {}).get("ok"), plan_data.get("docs"))
        plan = plan_data["plan"]
        plan_id = plan["plan_id"]
        plan_digest = plan["plan_digest"]
        verified = self.cli_ok(repo, "plan", "verify", plan_id, "--profile", str(profile))
        self.assertTrue(verified.get("docs", {}).get("ok"), verified.get("docs"))
        self.docs_verify_ok(repo)

        applied = self.cli_ok(repo, "plan", "apply", plan_id, "--approve-digest", plan_digest, "--actor", "owner")
        self.assertTrue(applied.get("docs", {}).get("ok"), applied.get("docs"))
        self.assertEqual(target.read_bytes(), after)
        self.docs_verify_ok(repo)
        catalogue = repo.root / documentation.CATALOGUE_REL
        history = self.cli_ok(repo, "history", "list")
        events = history.get("events") or []
        tx1 = next(e["transaction_id"] for e in events if e.get("event_type") == "committed")
        manifest = json.loads((catalogue / "generated_manifest.json").read_text(encoding="utf-8"))
        self.assertIn(tx1, manifest["transaction_reports"])
        tx1_page = (catalogue / manifest["transaction_reports"][tx1]).read_text(encoding="utf-8")
        self.assertIn(relpath, tx1_page)
        self.assertIn("committed", tx1_page)
        self.assertIn("manual-edit", tx1_page) or self.assertIn("semantic-change", tx1_page)
        hist_doc = (catalogue / "CONSOLIDATION_HISTORY.md").read_text(encoding="utf-8")
        self.assertIn(tx1, hist_doc)
        self.assertIn(plan_digest, hist_doc)
        self.assertIn("blobs/sha256", tx1_page)

        rollback_plan_data = self.cli_ok(repo, "rollback", "plan", tx1)
        self.assertTrue(rollback_plan_data.get("docs", {}).get("ok"), rollback_plan_data.get("docs"))
        rollback_plan = rollback_plan_data["plan"]
        rb_id = rollback_plan["plan_id"]
        rb_digest = rollback_plan["plan_digest"]
        rb_verified = self.cli_ok(repo, "rollback", "verify", rb_id, "--profile", str(profile))
        self.assertTrue(rb_verified.get("docs", {}).get("ok"), rb_verified.get("docs"))
        rb_applied = self.cli_ok(repo, "rollback", "apply", rb_id, "--approve-digest", rb_digest, "--actor", "owner")
        self.assertTrue(rb_applied.get("docs", {}).get("ok"), rb_applied.get("docs"))
        self.assertEqual(target.read_bytes(), before)
        self.docs_verify_ok(repo)
        manifest2 = json.loads((catalogue / "generated_manifest.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(manifest2["transaction_reports"]), 2)
        rb_history = (catalogue / "ROLLBACK_HISTORY.md").read_text(encoding="utf-8")
        self.assertIn(tx1, rb_history)
        self.assertIn("rollback", rb_history.lower())
        # Original transaction is retained and both transaction pages exist.
        for tx_id in manifest2["transaction_reports"]:
            self.assertTrue((catalogue / manifest2["transaction_reports"][tx_id]).is_file())
        self.assertEqual(manual.read_text(encoding="utf-8"), "# Manual guide\n\nKeep me.\n")
        self.assertTrue(History(config_mod.load_config(repo.root, repo.config_path)).verify().get("ok"))

    def test_remove_file_consolidation_regenerates_docs_and_preserves_removed_history(self) -> None:
        repo = self.make_repo("golden/correction_chain")
        repo.write_eligibility()
        profile = repo.write_fixture_profile()
        repo.write_file("docs/database/migration-index/MANUAL.md", "# Manual\n")
        manual = repo.root / "docs/database/migration-index/MANUAL.md"
        self.cli_ok(repo, "build")
        candidates = [
            json.loads(line)
            for line in (repo.generated_dir / "consolidation_candidates.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        chosen = next(
            c
            for c in candidates
            if c.get("type") == "fully_superseded_file"
            and c.get("proof_status") == "proven"
            and c.get("status") in ("eligible", "detected")
        )
        removed_rel = chosen["files"][0]
        removed_name = Path(removed_rel).name
        removed_id = removed_name[: -len(".sql")]
        plan_data = self.cli_ok(
            repo,
            "consolidation",
            "plan",
            "--candidate",
            chosen["id"],
            "--strategy",
            "remove-file",
            "--reason",
            "Synthetic documentation removal workflow",
        )
        plan = plan_data["plan"]
        pid = plan["plan_id"]
        self.cli_ok(repo, "plan", "verify", pid, "--profile", str(profile))
        applied = self.cli_ok(repo, "plan", "apply", pid, "--approve-digest", plan["plan_digest"], "--actor", "owner")
        self.assertTrue(applied.get("docs", {}).get("ok"), applied.get("docs"))
        self.assertFalse((repo.root / removed_rel).exists())
        self.docs_verify_ok(repo)
        catalogue = repo.root / documentation.CATALOGUE_REL
        manifest = json.loads((catalogue / "generated_manifest.json").read_text(encoding="utf-8"))
        self.assertNotIn(removed_id, manifest["migration_reports"])
        self.assertFalse((catalogue / "by-migration" / f"{removed_id}.md").exists())
        history_text = (catalogue / "CONSOLIDATION_HISTORY.md").read_text(encoding="utf-8")
        self.assertIn(removed_rel, history_text)
        self.assertTrue(manifest["transaction_reports"])
        pages = [
            (catalogue / rel).read_text(encoding="utf-8")
            for rel in manifest["transaction_reports"].values()
        ]
        removed_pages = [p for p in pages if removed_rel in p]
        self.assertTrue(removed_pages, "transaction page must preserve the removed active path reference")
        text = removed_pages[0]
        self.assertIn("historical path (not currently active)", text)
        self.assertIn("blobs/sha256", text)
        self.assertEqual(manual.read_text(encoding="utf-8"), "# Manual\n")
        self.assertTrue(History(config_mod.load_config(repo.root, repo.config_path)).verify().get("ok"))

    def test_verify_hooks_refresh_docs_and_stale_docs_failure_is_reported(self) -> None:
        repo = self.make_repo("golden/correction_chain")
        repo.write_eligibility()
        profile = repo.write_fixture_profile()
        self.cli_ok(repo, "build")
        self.docs_verify_ok(repo)
        # Active-corpus fixture verification writes state evidence; CLI hook
        # must refresh docs so docs verify remains fresh.
        active = self.cli_ok(repo, "verify", "--profile", str(profile))
        self.assertNotEqual(active.get("ok"), False, active)
        self.assertIn("docs", active)
        self.assertTrue(active.get("docs", {}).get("ok"), active.get("docs"))
        self.docs_verify_ok(repo)

        # Failed plan verification writes unverified evidence; hook must refresh
        # docs and the failed result must report its docs status honestly.
        relpath = "sql/migrations/20260101000003_world.sql"
        target = repo.root / relpath
        before = target.read_bytes()
        after = before.replace(b"`level` = 30", b"`level` = 31", 1)
        patch = editing.build_file_patch(relpath, before, after)
        patch_path = repo.write_file("tools/migration_index/fail_verify.patch", patch)
        diffs_path = repo.write_expected_differences(
            [
                {
                    "database": "world",
                    "table": "creature_template",
                    "key": {"entry": 1001},
                    "column": "level",
                    "value": 31,
                    "kind": "row_value",
                    "side": "candidate",
                    "rationale": "Synthetic failed-verification doc workflow.",
                }
            ]
        )
        plan_data = self.cli_ok(
            repo,
            "edit",
            "plan",
            "--file",
            relpath,
            "--patch",
            str(patch_path),
            "--reason",
            "Synthetic failed plan verification docs test",
            "--expected-differences",
            str(diffs_path),
        )
        plan = plan_data["plan"]
        # External edit makes the plan's before-hash stale; fixture verification
        # still writes verified=false evidence with exit 1.
        target.write_bytes(before + b"\n-- external edit before verify\n")
        proc, env = support.run_cli_json(repo.root, ["plan", "verify", plan["plan_id"], "--profile", str(profile)])
        self.assertEqual(proc.returncode, 1, proc.stdout[-2000:] + proc.stderr[-2000:])
        failed_data = _data(env)
        self.assertIn("docs", failed_data)
        self.assertTrue(failed_data.get("docs", {}).get("ok"), failed_data.get("docs"))
        evidence_path = repo.state_dir / "verifications" / f"{plan['plan_digest']}.json"
        self.assertTrue(evidence_path.is_file())
        self.assertIs(json.loads(evidence_path.read_text(encoding="utf-8")).get("verified"), False)
        # Restore exact active bytes so the index is fresh again; docs remain valid.
        target.write_bytes(before)
        self.docs_verify_ok(repo)

        # Regeneration failure after a committed transaction must report
        # stale_docs and remediation without rolling back committed history.
        catalogue = repo.root / documentation.CATALOGUE_REL
        (catalogue / "UNOWNED_TEST.md").write_text("# unowned\n", encoding="utf-8")
        plan2_data = self.cli_ok(
            repo,
            "edit",
            "plan",
            "--file",
            relpath,
            "--patch",
            str(patch_path),
            "--reason",
            "Synthetic committed transaction with stale docs failure",
            "--expected-differences",
            str(diffs_path),
        )
        plan2 = plan2_data["plan"]
        verified = self.cli_ok(repo, "plan", "verify", plan2["plan_id"], "--profile", str(profile))
        self.assertTrue(verified.get("docs", {}).get("ok") is False, verified.get("docs"))
        self.assertEqual(verified.get("docs", {}).get("status"), "stale_docs")
        applied = self.cli_ok(
            repo,
            "plan",
            "apply",
            plan2["plan_id"],
            "--approve-digest",
            plan2["plan_digest"],
            "--actor",
            "owner",
        )
        self.assertTrue(applied.get("docs", {}).get("ok") is False, applied.get("docs"))
        self.assertEqual(applied.get("docs", {}).get("status"), "stale_docs")
        self.assertIn("docs generate", applied.get("docs", {}).get("remediation", ""))
        self.assertEqual(target.read_bytes(), after)
        hist = History(config_mod.load_config(repo.root, repo.config_path))
        self.assertTrue(hist.verify().get("ok"))
        self.assertEqual(repo.state_dir.exists(), True)
        # Clean the unowned test file and regenerate safely; committed history
        # is unchanged and documented.
        unowned = catalogue / "UNOWNED_TEST.md"
        unowned.unlink()
        regen = self.cli_ok(repo, "docs", "generate")
        self.assertTrue(regen.get("ok"))
        self.docs_verify_ok(repo)
        manifest = json.loads((catalogue / "generated_manifest.json").read_text(encoding="utf-8"))
        self.assertTrue(manifest["transaction_reports"])
        hist_after = History(config_mod.load_config(repo.root, repo.config_path))
        self.assertTrue(hist_after.verify().get("ok"))
        self.assertEqual(len(hist_after.events()), len(hist.events()))

    def test_combine_transaction_ledger_reporting_and_old_migration_exclusion(self) -> None:
        repo = self.make_repo(schema=False)
        source_rel = "sql/migrations/20260101000001_world.sql"
        target_rel = "sql/migrations/20260101000002_world.sql"
        source_bytes = b"UPDATE `creature_template` SET `level` = 20 WHERE `entry` = 1;\n"
        target_before = b"UPDATE `creature_template` SET `level` = 30 WHERE `entry` = 1;\n"
        target_after = source_bytes + target_before
        repo.write_file(source_rel, source_bytes)
        repo.write_file(target_rel, target_before)
        repo.write_eligibility()
        repo.write_file(
            "sql/migrations/old_migrations/sentinel.sql",
            b"-- OLD_COMBINE_SENTINEL\nUPDATE `creature_template` SET `level` = 999 WHERE `entry` = 1;\n",
        )
        self.cli_ok(repo, "build")
        cfg = config_mod.load_config(repo.root, repo.config_path)
        hist = History(cfg)
        # Simulate an approved combine result in the disposable fixture: source
        # file removed, target file extended, index rebuilt, and a valid ledger
        # transaction appended (blobs/manifests created via History APIs).
        src_path = repo.root / source_rel
        tgt_path = repo.root / target_rel
        src_sha = hist.put_blob(source_bytes)
        target_before_sha = hist.put_blob(target_before)
        target_after_sha = hist.put_blob(target_after)
        before_files = [
            {"path": source_rel, "sha256": src_sha, "bytes": len(source_bytes)},
            {"path": target_rel, "sha256": target_before_sha, "bytes": len(target_before)},
        ]
        after_files = [
            {"path": target_rel, "sha256": target_after_sha, "bytes": len(target_after)},
        ]
        before_manifest = hist.write_manifest(before_files)
        after_manifest = hist.write_manifest(after_files)
        tgt_path.write_bytes(target_after)
        src_path.unlink()
        storage.build_index(cfg, write_sqlite=True)
        plan_id = "plan_combine_doc_test"
        plan_digest = "c" * 64
        (cfg.state_dir / "plans").mkdir(parents=True, exist_ok=True)
        (cfg.state_dir / "plans" / f"{plan_id}.json").write_text(
            json.dumps(
                {
                    "plan_id": plan_id,
                    "plan_kind": "consolidation",
                    "strategy": "combine",
                    "candidate_ids": ["cand_combine_doc"],
                    "plan_digest": plan_digest,
                    "affected_paths": [source_rel, target_rel],
                },
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        event_kwargs = {
            "transaction_id": "tx_combine_doc_test",
            "actor_label": "owner",
            "reason": "Synthetic documentation combine transaction",
            "plan_digest": plan_digest,
            "source_head": "0" * 40,
            "before_corpus_digest": before_manifest["corpus_digest"],
            "after_corpus_digest": after_manifest["corpus_digest"],
            "affected_paths": [source_rel, target_rel],
            "before_blobs": [
                {"path": source_rel, "sha256": src_sha},
                {"path": target_rel, "sha256": target_before_sha},
            ],
            "after_blobs": [{"path": target_rel, "sha256": target_after_sha}],
            "before_manifest": before_manifest,
            "after_manifest": after_manifest,
            "before_manifest_sha256": before_manifest["sha256"],
            "after_manifest_sha256": after_manifest["sha256"],
            "candidate_ids": ["cand_combine_doc"],
            "verification_digest": "d" * 64,
            "approval": {"actor_label": "owner", "approval_digest": plan_digest},
            "original_migration_ids": ["20260101000001_world"],
            "new_migration_ids": ["20260101000002_world"],
        }
        hist.append_event("prepared", **event_kwargs)
        hist.append_event("applied", **{**event_kwargs, "applied_actions": [{"path": source_rel, "action": "delete", "existed": True}, {"path": target_rel, "action": "write", "sha256": target_after_sha}]})
        hist.append_event("committed", **event_kwargs)
        # Render directly under AuditMonitor to prove excluded directories are never read.
        with support.AuditMonitor() as monitor:
            result = documentation.generate_docs(cfg, verify_index=True)
        self.assertTrue(result.get("ok"))
        self.assertFalse(monitor.any_touched("old_migrations"))
        self.docs_verify_ok(repo)
        catalogue = repo.root / documentation.CATALOGUE_REL
        manifest = json.loads((catalogue / "generated_manifest.json").read_text(encoding="utf-8"))
        self.assertIn("tx_combine_doc_test", manifest["transaction_reports"])
        self.assertNotIn("20260101000001_world", manifest["migration_reports"])
        page = (catalogue / manifest["transaction_reports"]["tx_combine_doc_test"]).read_text(encoding="utf-8")
        self.assertIn("combine", page)
        self.assertIn("historical path (not currently active)", page)
        self.assertIn(source_rel, page)
        self.assertIn("blobs/sha256", page)
        self.assertIn("Maintenance transaction: `tx_combine_doc_test`", page)
        history_doc = (catalogue / "CONSOLIDATION_HISTORY.md").read_text(encoding="utf-8")
        self.assertIn("tx_combine_doc_test", history_doc)
        self.assertIn(source_rel, history_doc)
        all_text = "".join(p.read_text(encoding="utf-8", errors="replace") for p in catalogue.rglob("*.md"))
        self.assertNotIn("OLD_COMBINE_SENTINEL", all_text)
        self.assertTrue(History(cfg).verify().get("ok"))


if __name__ == "__main__":
    unittest.main()
