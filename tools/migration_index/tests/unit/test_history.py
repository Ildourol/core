"""Unit tests for migration_index.history (append-only journal, blobs, drift)."""

from __future__ import annotations

import json
import unittest
import tempfile
from pathlib import Path

from migration_index.config import Config
from migration_index.discovery import discover
from migration_index.history import (
    GENESIS_PREV_HASH,
    History,
    derive_transactions,
    manifest_object,
)
from migration_index.util import canonical_json, sha256_bytes, sha256_text


SQL1 = b"\xef\xbb\xbf-- first migration\r\nCREATE TABLE t_one (id INT);\r\n"
SQL2 = b"INSERT INTO t_one VALUES (1);\n"


class HistoryFixture(unittest.TestCase):
    def make_fixture(self) -> tuple[tempfile.TemporaryDirectory, Path, Config]:
        tmp = tempfile.TemporaryDirectory(prefix="mi_hist_")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / ".migration-index-fixture").write_text("fixture\n", encoding="utf-8")
        mig = root / "sql" / "migrations"
        mig.mkdir(parents=True)
        (mig / "20240101000001_world.sql").write_bytes(SQL1)
        (mig / "20240101000002_characters.sql").write_bytes(SQL2)
        (mig / "notes.txt").write_text("ignored\n", encoding="utf-8")
        (mig / "helper.sql").write_text("-- not runner named\n", encoding="utf-8")
        cfg = Config(repo_root=root, fixture_mode=True)
        return tmp, root, cfg


class TestHistory(HistoryFixture):
    def test_initial_snapshot_idempotent_and_hash_only(self) -> None:
        _tmp, _root, cfg = self.make_fixture()
        disc = discover(cfg)
        event = History.ensure_initial_snapshot(cfg, disc, actor_label="owner")
        self.assertIsNotNone(event)
        assert event is not None
        self.assertEqual(event["event_type"], "initial_snapshot")
        self.assertEqual(event["seq"], 1)
        self.assertEqual(event["prev_event_hash"], GENESIS_PREV_HASH)
        self.assertEqual(event["actor_label"], "owner")
        self.assertEqual(
            event["affected_paths"],
            [
                "sql/migrations/20240101000001_world.sql",
                "sql/migrations/20240101000002_characters.sql",
            ],
        )
        self.assertEqual(event["after_corpus_digest"], disc.corpus_digest())
        manifest_ref = event["after_manifest"]
        self.assertEqual(manifest_ref["sha256"], event["after_manifest_sha256"])
        hist = History(cfg)
        manifest_path = hist.manifest_path(manifest_ref["sha256"])
        self.assertTrue(manifest_path.is_file())
        manifest = hist.load_manifest(manifest_ref)
        self.assertEqual(manifest["count"], 2)
        self.assertEqual(manifest["total_bytes"], len(SQL1) + len(SQL2))
        self.assertNotIn("sql/migrations/notes.txt", [f["path"] for f in manifest["files"]])
        self.assertNotIn("sql/migrations/helper.sql", [f["path"] for f in manifest["files"]])
        # Initial snapshot is hash-only: no full blobs copied.
        self.assertFalse(hist.blobs_dir.exists() and any(hist.blobs_dir.iterdir()))

        result = hist.verify()
        self.assertTrue(result["ok"], result["errors"])
        self.assertEqual(result["events"], 1)
        self.assertEqual(result["incomplete_transactions"], [])

        # Idempotent: second call does not append or rewrite.
        self.assertIsNone(History.ensure_initial_snapshot(cfg, disc, actor_label="owner"))
        self.assertEqual(len(hist.events()), 1)
        self.assertTrue(hist.verify()["ok"])

    def test_blob_roundtrip_and_tamper_detection(self) -> None:
        _tmp, _root, cfg = self.make_fixture()
        hist = History(cfg)
        self.assertFalse(hist.has_blob("0" * 64))
        with self.assertRaises(ValueError):
            hist.get_blob("not-a-sha")
        with self.assertRaises(FileNotFoundError):
            hist.get_blob("0" * 64)
        data = b"\xef\xbb\xbf-- crlf\r\nSELECT 1;\r\n"
        sha = hist.put_blob(data)
        self.assertEqual(sha, sha256_bytes(data))
        self.assertTrue(hist.has_blob(sha))
        self.assertEqual(hist.get_blob(sha), data)
        self.assertEqual(hist.put_blob(data), sha)
        self.assertEqual(len(list(hist.blobs_dir.iterdir())), 1)

        hist.append_event(
            "prepared",
            transaction_id="tx_blob_ref",
            actor_label="owner",
            plan_digest="a" * 64,
            before_blobs=[
                {
                    "path": "sql/migrations/20240101000001_world.sql",
                    "sha256": sha,
                    "bytes": len(data),
                    "present": True,
                    "missing_preimage": False,
                }
            ],
        )
        result = hist.verify()
        self.assertTrue(result["ok"], result["errors"])
        self.assertEqual(result["blob_references"], 1)
        self.assertEqual(result["incomplete_transactions"], ["tx_blob_ref"])

        # Corrupt blob content -> hash mismatch evidence, read-only verify.
        blob_path = hist.blob_path(sha)
        original_blob = blob_path.read_bytes()
        journal_before = hist.journal_path.read_bytes()
        blob_path.write_bytes(b"tampered")
        try:
            bad = hist.verify()
            self.assertFalse(bad["ok"])
            codes = [e["code"] for e in bad["errors"]]
            self.assertIn("blob_hash_mismatch", codes)
            self.assertEqual(hist.journal_path.read_bytes(), journal_before)
            self.assertEqual(blob_path.read_bytes(), b"tampered")
        finally:
            blob_path.write_bytes(original_blob)
        self.assertTrue(hist.verify()["ok"])

    def test_verify_tamper_edit_reorder_delete_duplicate_malformed_missing_blob(self) -> None:
        _tmp, _root, cfg = self.make_fixture()
        hist = History(cfg)
        hist.append_event("observed_drift", actor_label="system", reason="one")
        hist.append_event("observed_drift", actor_label="system", reason="two")
        hist.append_event("observed_drift", actor_label="system", reason="three")
        self.assertTrue(hist.verify()["ok"])
        original = hist.journal_path.read_text(encoding="utf-8")
        lines = [line for line in original.split("\n") if line.strip()]
        self.assertEqual(len(lines), 3)

        def write_lines(items: list[str]) -> None:
            hist.journal_path.write_text("\n".join(items) + "\n", encoding="utf-8")

        try:
            # Edit a field -> hash mismatch.
            obj = json.loads(lines[1])
            obj["reason"] = "tampered"
            write_lines([lines[0], json.dumps(obj, separators=(",", ":"), sort_keys=True), lines[2]])
            result = hist.verify()
            self.assertFalse(result["ok"])
            self.assertIn("event_hash_mismatch", [e["code"] for e in result["errors"]])

            # Reorder lines -> chain break.
            write_lines([lines[0], lines[2], lines[1]])
            result = hist.verify()
            self.assertFalse(result["ok"])
            codes = {e["code"] for e in result["errors"]}
            self.assertTrue({"seq_mismatch", "prev_hash_mismatch"} & codes)

            # Delete a line -> missing seq/gap.
            write_lines([lines[0], lines[2]])
            result = hist.verify()
            self.assertFalse(result["ok"])
            self.assertIn("seq_mismatch", [e["code"] for e in result["errors"]])

            # Duplicate a line -> duplicate seq/event id.
            write_lines([lines[0], lines[1], lines[1], lines[2]])
            result = hist.verify()
            self.assertFalse(result["ok"])
            codes = {e["code"] for e in result["errors"]}
            self.assertIn("duplicate_seq", codes)
            self.assertIn("duplicate_event_id", codes)

            # Malformed JSON line.
            hist.journal_path.write_text(original + "{not json}\n", encoding="utf-8")
            result = hist.verify()
            self.assertFalse(result["ok"])
            self.assertIn("invalid_json", [e["code"] for e in result["errors"]])
        finally:
            hist.journal_path.write_text(original, encoding="utf-8")
        self.assertTrue(hist.verify()["ok"])

        # Missing referenced blob on a transaction event is an error.
        hist.append_event(
            "prepared",
            transaction_id="tx_missing_blob",
            actor_label="owner",
            plan_digest="b" * 64,
            before_blobs=[
                {
                    "path": "sql/migrations/20240101000001_world.sql",
                    "sha256": "c" * 64,
                    "present": True,
                    "missing_preimage": False,
                }
            ],
        )
        bad = hist.verify()
        self.assertFalse(bad["ok"])
        self.assertIn("blob_missing", [e["code"] for e in bad["errors"]])

    def test_verify_read_only_and_manifest_tamper(self) -> None:
        _tmp, _root, cfg = self.make_fixture()
        disc = discover(cfg)
        event = History.ensure_initial_snapshot(cfg, disc, actor_label="owner")
        assert event is not None
        hist = History(cfg)

        def snapshot_tree() -> dict[str, bytes]:
            root = cfg.history_dir
            out: dict[str, bytes] = {}
            for path in sorted(root.rglob("*")):
                if path.is_file():
                    out[str(path.relative_to(root))] = path.read_bytes()
            return out

        before = snapshot_tree()
        self.assertTrue(hist.verify()["ok"])
        self.assertEqual(before, snapshot_tree())

        manifest_path = hist.manifest_path(event["after_manifest"]["sha256"])
        original_manifest = manifest_path.read_text(encoding="utf-8")
        manifest_obj = json.loads(original_manifest)
        manifest_obj["files"][0]["bytes"] += 1
        manifest_path.write_text(canonical_json(manifest_obj) + "\n", encoding="utf-8")
        try:
            result = hist.verify()
            self.assertFalse(result["ok"])
            self.assertIn("manifest_hash_mismatch", [e["code"] for e in result["errors"]])
        finally:
            manifest_path.write_text(original_manifest, encoding="utf-8")
        self.assertTrue(hist.verify()["ok"])

        manifest_path.unlink()
        result = hist.verify()
        self.assertFalse(result["ok"])
        self.assertIn("manifest_missing", [e["code"] for e in result["errors"]])
        # verify() did not recreate the missing manifest.
        self.assertFalse(manifest_path.exists())

    def test_transaction_status_derivation_and_rollback_link(self) -> None:
        _tmp, _root, cfg = self.make_fixture()
        hist = History(cfg)
        for et in ("prepared", "applied"):
            hist.append_event(et, transaction_id="tx_a", actor_label="owner", plan_digest="1" * 64)
        hist.append_event("committed", transaction_id="tx_a", actor_label="owner", plan_digest="1" * 64)
        hist.append_event("prepared", transaction_id="tx_b", actor_label="owner", plan_digest="2" * 64)
        hist.append_event("prepared", transaction_id="tx_c", actor_label="owner", plan_digest="3" * 64)
        hist.append_event("applied", transaction_id="tx_c", actor_label="owner", plan_digest="3" * 64)
        hist.append_event("prepared", transaction_id="tx_d", actor_label="owner", plan_digest="4" * 64)
        hist.append_event("aborted", transaction_id="tx_d", actor_label="owner", plan_digest="4" * 64)
        # Rollback transaction linked to tx_a.
        hist.append_event("prepared", transaction_id="tx_r", actor_label="owner", plan_digest="5" * 64, rollback_of="tx_a")
        hist.append_event("applied", transaction_id="tx_r", actor_label="owner", plan_digest="5" * 64, rollback_of="tx_a")
        hist.append_event("rolled_back", transaction_id="tx_r", actor_label="owner", plan_digest="5" * 64, rollback_of="tx_a")

        txs = derive_transactions(hist.events())
        self.assertEqual(txs["tx_a"]["status"], "rolled_back")
        self.assertEqual(txs["tx_a"]["pre_rollback_status"], "committed")
        self.assertEqual(txs["tx_a"]["rolled_back_by"], ["tx_r"])
        self.assertFalse(txs["tx_a"]["incomplete"])
        self.assertEqual(txs["tx_b"]["status"], "prepared")
        self.assertTrue(txs["tx_b"]["incomplete"])
        self.assertEqual(txs["tx_c"]["status"], "applied")
        self.assertTrue(txs["tx_c"]["incomplete"])
        self.assertEqual(txs["tx_d"]["status"], "aborted")
        self.assertFalse(txs["tx_d"]["incomplete"])
        self.assertEqual(txs["tx_r"]["status"], "rolled_back")
        self.assertEqual(txs["tx_r"]["rollback_of"], "tx_a")
        self.assertFalse(txs["tx_r"]["incomplete"])

        rec = hist.transaction("tx_a")
        assert rec is not None
        self.assertEqual(rec["status"], "rolled_back")
        self.assertIsNone(hist.transaction("tx_missing"))
        result = hist.verify()
        self.assertTrue(result["ok"], result["errors"])
        self.assertEqual(sorted(result["incomplete_transactions"]), ["tx_b", "tx_c"])

    def test_record_drift_flags_and_no_duplicate_consecutive(self) -> None:
        _tmp, root, cfg = self.make_fixture()
        hist = History(cfg)
        # No journal yet -> no drift event.
        self.assertIsNone(History.record_drift(cfg, discover(cfg)))

        disc = discover(cfg)
        History.ensure_initial_snapshot(cfg, disc, actor_label="owner")
        events_before = len(hist.events())
        # Unchanged corpus -> None.
        self.assertIsNone(History.record_drift(cfg, discover(cfg)))
        self.assertEqual(len(hist.events()), events_before)

        mig = root / "sql" / "migrations"
        target2 = mig / "20240101000002_characters.sql"
        new_content = b"INSERT INTO t_one VALUES (1),(2);\n"
        target2.write_bytes(new_content)
        drift = History.record_drift(cfg, discover(cfg))
        self.assertIsNotNone(drift)
        assert drift is not None
        self.assertEqual(drift["event_type"], "observed_drift")
        self.assertEqual(drift["seq"], 2)
        self.assertEqual(drift["affected_paths"], ["sql/migrations/20240101000002_characters.sql"])
        self.assertEqual(drift["drift"]["modified"][0]["before_sha256"], sha256_bytes(SQL2))
        self.assertEqual(drift["drift"]["modified"][0]["after_sha256"], sha256_bytes(new_content))
        before_entry = drift["before_blobs"][0]
        after_entry = drift["after_blobs"][0]
        self.assertEqual(before_entry["sha256"], sha256_bytes(SQL2))
        self.assertFalse(before_entry["present"])
        self.assertTrue(before_entry["missing_preimage"])
        self.assertEqual(after_entry["sha256"], sha256_bytes(new_content))
        self.assertFalse(after_entry["present"])
        self.assertNotEqual(drift["before_corpus_digest"], drift["after_corpus_digest"])

        result = hist.verify()
        self.assertTrue(result["ok"], result["errors"])
        self.assertEqual(len(result["missing_preimages"]), 1)
        self.assertEqual(result["missing_preimages"][0]["path"], "sql/migrations/20240101000002_characters.sql")

        # Consecutive drift over the same state -> no duplicate event.
        self.assertIsNone(History.record_drift(cfg, discover(cfg)))
        self.assertEqual(len(hist.events()), 2)

        # Store the old blob, then add a new file: preimage is now present.
        hist.put_blob(SQL2)
        new_file = mig / "20240101000003_world.sql"
        new_file.write_bytes(b"CREATE TABLE t_three (id INT);\n")
        drift2 = History.record_drift(cfg, discover(cfg))
        self.assertIsNotNone(drift2)
        assert drift2 is not None
        self.assertEqual(drift2["seq"], 3)
        self.assertEqual(
            drift2["affected_paths"], ["sql/migrations/20240101000003_world.sql"]
        )
        self.assertEqual(drift2["drift"]["added"][0]["path"], "sql/migrations/20240101000003_world.sql")
        self.assertEqual(drift2["before_blobs"][0]["sha256"], None)
        self.assertTrue(hist.verify()["ok"])
        self.assertEqual(len(hist.events()), 3)

        # Manifest object hash ignores presentation kind and matches snapshot entries.
        obj = manifest_object(
            [{"path": "sql/migrations/20240101000003_world.sql", "sha256": sha256_bytes(new_file.read_bytes()), "bytes": new_file.stat().st_size}]
        )
        self.assertEqual(obj["count"], 1)
        self.assertEqual(obj["corpus_digest"], sha256_text("sql/migrations/20240101000003_world.sql\0" + sha256_bytes(new_file.read_bytes()) + "\n"))


if __name__ == "__main__":
    unittest.main()
