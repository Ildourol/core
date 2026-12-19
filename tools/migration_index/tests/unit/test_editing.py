"""Unit tests for migration_index.editing (lossless patches and edits)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

from migration_index import editing
from migration_index.config import Config
from migration_index.sqlsplit import split_native
from migration_index.util import ScopeError, sha256_bytes


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _fixture_root():
    tmp = tempfile.TemporaryDirectory(prefix="mi-edit-test-")
    root = Path(tmp.name).resolve()
    (root / ".migration-index-fixture").write_text("fixture\n", encoding="utf-8")
    (root / "sql" / "migrations").mkdir(parents=True, exist_ok=True)
    return tmp, root


def _cfg(root: Path) -> Config:
    return Config(repo_root=root, fixture_mode=True)


def _statement_source(text: str, ordinal: int = 1) -> dict:
    stmts = split_native(text)
    st = stmts[ordinal - 1]
    from migration_index.util import sha256_text

    return {
        "start_line": st.start_line,
        "end_line": st.end_line,
        "start_offset": st.start_offset,
        "end_offset": st.end_offset,
        "statement_sha256": sha256_text(st.text),
    }


class PatchTests(unittest.TestCase):
    def test_roundtrip_crlf_bom_comments_and_no_newline_eof(self):
        rel = "sql/migrations/20200101000000_characters.sql"
        before = (
            b"\xef\xbb\xbf-- header comment\r\n"
            b"UPDATE characters SET level = 1, /* keep */ name = 'A' WHERE guid = 1;\r\n"
            b"-- tail comment without newline"
        )
        after = (
            b"\xef\xbb\xbf-- header comment\r\n"
            b"UPDATE characters SET level = 2, /* keep */ name = 'A' WHERE guid = 1;\r\n"
            b"-- tail comment without newline"
        )
        patch = editing.build_file_patch(rel, before, after)
        self.assertIn(f"diff --git a/{rel} b/{rel}", patch)
        self.assertIn(f"--- a/{rel}", patch)
        self.assertIn(f"+++ b/{rel}", patch)
        self.assertIn("\\ No newline at end of file", patch)
        self.assertEqual(editing.patch_effect(rel, patch), "modify")
        self.assertEqual(editing.apply_unified_patch(rel, before, patch), after)
        # Deterministic.
        self.assertEqual(patch, editing.build_file_patch(rel, before, after))

    def test_roundtrip_bom_first_line_change_and_added_newline(self):
        rel = "sql/migrations/20200101000000_world.sql"
        before = b"\xef\xbb\xbfUPDATE t SET x=1;"
        after = b"\xef\xbb\xbfUPDATE t SET x=1;\r\n"
        patch = editing.build_file_patch(rel, before, after)
        self.assertEqual(editing.apply_unified_patch(rel, before, patch), after)

    def test_create_and_delete_roundtrip(self):
        rel = "sql/migrations/20200101000000_characters.sql"
        content = b"\xef\xbb\xbf-- created\r\nINSERT INTO t (id) VALUES (1);\r\n"
        create_patch = editing.build_file_patch(rel, None, content)
        self.assertEqual(editing.patch_effect(rel, create_patch), "create")
        self.assertIn("--- /dev/null", create_patch)
        self.assertEqual(editing.apply_unified_patch(rel, b"", create_patch), content)

        delete_patch = editing.build_file_patch(rel, content, None)
        self.assertEqual(editing.patch_effect(rel, delete_patch), "delete")
        self.assertIn("+++ /dev/null", delete_patch)
        self.assertEqual(editing.apply_unified_patch(rel, content, delete_patch), b"")

        empty_create = editing.build_file_patch(rel, None, b"")
        self.assertEqual(editing.apply_unified_patch(rel, b"", empty_create), b"")
        empty_delete = editing.build_file_patch(rel, b"", None)
        self.assertEqual(editing.apply_unified_patch(rel, b"", empty_delete), b"")

    def test_patch_strict_mismatch_rejected(self):
        rel = "sql/migrations/20200101000000_characters.sql"
        before = b"UPDATE t SET x=1;\nUPDATE t SET y=2;\n"
        after = b"UPDATE t SET x=9;\nUPDATE t SET y=2;\n"
        patch = editing.build_file_patch(rel, before, after)
        # Different content at the expected line: no fuzz allowed.
        changed = b"UPDATE t SET x=7;\nUPDATE t SET y=2;\n"
        with self.assertRaises(editing.EditError):
            editing.apply_unified_patch(rel, changed, patch)
        # Simulate fuzz attempt by shifting the hunk line number.
        with self.assertRaises(editing.EditError):
            editing.apply_unified_patch(rel, b"SELECT 1;\n" + before, patch.replace("@@ -1,2", "@@ -2,2"))
        # Wrong target path rejected.
        with self.assertRaises(editing.EditError):
            editing.apply_unified_patch("sql/migrations/20200101000001_characters.sql", before, patch)
        with self.assertRaises(ScopeError):
            editing.build_file_patch("../escape.sql", before, after)

    def test_materialize_plan_roundtrip_hashes_and_actions(self):
        root_tmp, root = _fixture_root()
        try:
            cfg = _cfg(root)
            p_mod = "sql/migrations/20200101000000_characters.sql"
            p_del = "sql/migrations/20200101000001_characters.sql"
            p_new = "sql/migrations/20200101000002_characters.sql"
            mod_before = b"UPDATE t SET x=1;\r\n"
            mod_after = b"UPDATE t SET x=2;\r\n"
            del_before = b"DELETE FROM t WHERE id=1;\n"
            new_after = b"INSERT INTO t (id) VALUES (2);\n"
            files = [
                {
                    "path": p_mod,
                    "action": "modify",
                    "before_sha256": sha256_bytes(mod_before),
                    "after_sha256": sha256_bytes(mod_after),
                    "patch": editing.build_file_patch(p_mod, mod_before, mod_after),
                    "edits": [{"op": "manual_patch"}],
                },
                {
                    "path": p_del,
                    "action": "delete",
                    "before_sha256": sha256_bytes(del_before),
                    "after_sha256": None,
                    "patch": editing.build_file_patch(p_del, del_before, None),
                    "edits": [{"op": "delete_file"}],
                },
                {
                    "path": p_new,
                    "action": "create",
                    "before_sha256": None,
                    "after_sha256": sha256_bytes(new_after),
                    "patch": editing.build_file_patch(p_new, None, new_after),
                    "edits": [{"op": "create_file"}],
                },
            ]
            plan = {
                "plan_id": "plan_test_materialize",
                "files": files,
                "affected_paths": [p_mod, p_del, p_new],
                "before_hashes": {f["path"]: f["before_sha256"] for f in files},
                "after_hashes": {f["path"]: f["after_sha256"] for f in files},
            }
            current = {p_mod: mod_before, p_del: del_before}

            def read_current(path: str):
                return current.get(path)

            result = editing.materialize_plan(plan, read_current)
            self.assertEqual(result[p_mod], mod_after)
            self.assertIsNone(result[p_del])
            self.assertEqual(result[p_new], new_after)

            # Tampered before hash rejected.
            bad_plan = json.loads(json.dumps(plan))
            bad_plan["files"][0]["before_sha256"] = "0" * 64
            with self.assertRaises(editing.EditError):
                editing.materialize_plan(bad_plan, read_current)
            # Tampered after hash rejected.
            bad_plan2 = json.loads(json.dumps(plan))
            bad_plan2["files"][0]["after_sha256"] = "1" * 64
            with self.assertRaises(editing.EditError):
                editing.materialize_plan(bad_plan2, read_current)
            # Path traversal / nested paths rejected before reads.
            bad_plan3 = json.loads(json.dumps(plan))
            bad_plan3["files"][0]["path"] = "sql/migrations/../evil.sql"
            with self.assertRaises(editing.EditError):
                editing.materialize_plan(bad_plan3, read_current)

            # validate_plan_files: write current fixture files to disk.
            _write(root / p_mod, mod_before)
            _write(root / p_del, del_before)
            problems = editing.validate_plan_files(plan, cfg)
            self.assertEqual(problems, [])
            # Serialize plan to add plan_digest and mutate a file -> hash mismatch.
            plan["plan_digest"] = editing.plan_digest_local(plan)
            _write(root / p_mod, b"UPDATE t SET x=3;\r\n")
            problems = editing.validate_plan_files(plan, cfg)
            self.assertTrue(any(p["code"] == "before_hash_mismatch" for p in problems))
        finally:
            root_tmp.cleanup()

    def test_validate_plan_files_symlink_component_rejected(self):
        root_tmp, root = _fixture_root()
        try:
            cfg = _cfg(root)
            real_dir = root / "real"
            real_dir.mkdir()
            (real_dir / "20200101000000_characters.sql").write_bytes(b"UPDATE t SET x=1;\n")
            link_dir = root / "sql" / "linked"
            try:
                os.symlink(real_dir, link_dir, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("symlink creation unavailable on this host")
            # Create a symlinked active migrations dir layout: root/link/sql/...
            # Simpler: symlink a file inside active root and validate plan for it.
            link_file = root / "sql" / "migrations" / "20200101000000_characters.sql"
            try:
                os.symlink(real_dir / "20200101000000_characters.sql", link_file)
            except (OSError, NotImplementedError):
                os.remove(link_dir)
                self.skipTest("file symlink creation unavailable on this host")
            before = (real_dir / "20200101000000_characters.sql").read_bytes()
            after = b"UPDATE t SET x=2;\n"
            rel = "sql/migrations/20200101000000_characters.sql"
            plan = {
                "plan_id": "plan_test_symlink",
                "files": [
                    {
                        "path": rel,
                        "action": "modify",
                        "before_sha256": sha256_bytes(before),
                        "after_sha256": sha256_bytes(after),
                        "patch": editing.build_file_patch(rel, before, after),
                        "edits": [{"op": "manual_patch"}],
                    }
                ],
                "affected_paths": [rel],
                "before_hashes": {rel: sha256_bytes(before)},
                "after_hashes": {rel: sha256_bytes(after)},
            }
            plan["plan_digest"] = editing.plan_digest_local(plan)
            problems = editing.validate_plan_files(plan, cfg)
            self.assertTrue(problems)
            self.assertTrue(any("symlink" in p["message"].lower() for p in problems))
        finally:
            root_tmp.cleanup()


class PruneAndRemoveTests(unittest.TestCase):
    def test_prune_assignment_keeps_bom_crlf_comments_and_other_columns(self):
        sql = (
            b"\xef\xbb\xbf-- migration header\r\n"
            b"UPDATE characters SET level = 5000, /* keep name */ name = 'Hero', title = 'T' WHERE guid = 1;\r\n"
            b"UPDATE characters SET gold = 10 WHERE guid = 2;\r\n"
        )
        text = sql.decode("utf-8")
        source = _statement_source(text, 1)
        result = editing.prune_assignment_text(sql, source, [1])
        result_text = result.decode("utf-8")
        self.assertTrue(result.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn("level = 5000", result_text)
        self.assertIn("/* keep name */ name = 'Hero'", result_text)
        self.assertIn("title = 'T'", result_text)
        self.assertIn("UPDATE characters SET gold = 10 WHERE guid = 2;\r\n", result_text)
        self.assertIn("-- migration header\r\n", result_text)
        self.assertEqual(result.count(b"\r\n"), sql.count(b"\r\n"))
        # Only the removed assignment code/spacing changed.
        self.assertIn(b"UPDATE characters SET ", result)
        self.assertIn(b"WHERE guid = 1;\r\n", result)

    def test_prune_middle_and_last_assignment_preserves_other_lines(self):
        sql = (
            b"UPDATE t SET\r\n"
            b"  a = 1, -- note a\r\n"
            b"  b = 2, -- note b\r\n"
            b"  c = 3 -- note c\r\n"
            b"WHERE id = 1;\n"
        )
        text = sql.decode("utf-8")
        source = _statement_source(text, 1)
        # Remove middle assignment b: comment about b is preserved (all comments
        # not inside removed assignment code are preserved) and line ending of a/c remain.
        result = editing.prune_assignment_text(sql, source, [2]).decode("utf-8")
        self.assertNotIn("b = 2", result)
        self.assertIn("a = 1", result)
        self.assertIn("c = 3", result)
        self.assertIn("-- note a\r\n", result)
        self.assertIn("-- note b", result)
        self.assertIn("-- note c\r\n", result)
        self.assertIn("WHERE id = 1;", result)
        # Remove last assignment c: preceding comma goes away, other columns stay.
        result2 = editing.prune_assignment_text(sql, source, [3]).decode("utf-8")
        self.assertNotIn("c = 3", result2)
        self.assertIn("a = 1", result2)
        self.assertIn("b = 2", result2)
        # Remove first assignment a: following comma goes away.
        result3 = editing.prune_assignment_text(sql, source, [1]).decode("utf-8")
        self.assertNotIn("a = 1", result3)
        self.assertIn("b = 2", result3)
        self.assertIn("c = 3", result3)

    def test_prune_multiple_nonadjacent_assignments(self):
        sql = b"UPDATE t SET a = 1, b = 2, c = 3, d = 4 WHERE id = 1;\n"
        text = sql.decode("utf-8")
        source = _statement_source(text, 1)
        result = editing.prune_assignment_text(sql, source, [2, 4]).decode("utf-8")
        self.assertNotIn("b = 2", result)
        self.assertNotIn("d = 4", result)
        self.assertIn("a = 1", result)
        self.assertIn("c = 3", result)
        self.assertIn("WHERE id = 1;", result)
        # Adjacent groups at the start, middle, and end keep valid commas.
        r12 = editing.prune_assignment_text(sql, source, [1, 2]).decode("utf-8")
        self.assertNotIn("a = 1", r12)
        self.assertNotIn("b = 2", r12)
        self.assertEqual(r12, "UPDATE t SET c = 3, d = 4 WHERE id = 1;\n")
        r23 = editing.prune_assignment_text(sql, source, [2, 3]).decode("utf-8")
        self.assertEqual(r23, "UPDATE t SET a = 1, d = 4 WHERE id = 1;\n")
        r34 = editing.prune_assignment_text(sql, source, [3, 4]).decode("utf-8")
        self.assertEqual(r34, "UPDATE t SET a = 1, b = 2 WHERE id = 1;\n")
        r13 = editing.prune_assignment_text(sql, source, [1, 3]).decode("utf-8")
        self.assertEqual(r13, "UPDATE t SET b = 2, d = 4 WHERE id = 1;\n")

    def test_prune_validation_errors(self):
        sql = b"UPDATE t SET a = 1, b = 2 WHERE id = 1;\n"
        text = sql.decode("utf-8")
        source = _statement_source(text, 1)
        with self.assertRaises(editing.EditError):
            editing.prune_assignment_text(sql, source, [1, 2])  # all assignments refused
        with self.assertRaises(editing.EditError):
            editing.prune_assignment_text(sql, source, [3])  # out of range
        with self.assertRaises(editing.EditError):
            editing.prune_assignment_text(sql, source, [0])
        with self.assertRaises(editing.EditError):
            editing.prune_assignment_text(sql, source, [])
        with self.assertRaises(editing.EditError):
            editing.prune_assignment_text(b"DELETE FROM t WHERE id = 1;\n", _statement_source("DELETE FROM t WHERE id = 1;\n", 1), [1])

    def test_remove_statement_preserves_other_lines_and_bom_crlf(self):
        sql = (
            b"\xef\xbb\xbf-- header\r\n"
            b"UPDATE t SET a = 1 WHERE id = 1;\r\n"
            b"UPDATE t SET b = 2 WHERE id = 2;\r\n"
            b"-- trailer\r\n"
        )
        text = sql.decode("utf-8")
        source = _statement_source(text, 2)
        result = editing.remove_statement_text(sql, source)
        self.assertTrue(result.startswith(b"\xef\xbb\xbf-- header\r\n"))
        self.assertIn(b"UPDATE t SET a = 1 WHERE id = 1;\r\n", result)
        self.assertNotIn(b"b = 2", result)
        self.assertIn(b"-- trailer\r\n", result)
        self.assertNotIn(b"\n\r\n", result.replace(b"\r\n", b"X"))  # no duplicated newline artifacts

    def test_combine_sql_buffers_preserves_raw_chunks(self):
        target = b"-- target\nUPDATE t SET x=3 WHERE id=1;\r\n"
        src1 = b"\xef\xbb\xbf-- src1\nUPDATE t SET x=1 WHERE id=1;\r\n"
        src2 = b"-- src2\r\nUPDATE t SET x=2 WHERE id=1;\r\n"
        combined = editing.combine_sql_buffers(
            target, [("sql/migrations/1_characters.sql", src1), ("sql/migrations/2_characters.sql", src2)]
        )
        # Sources first (relative execution order preserved), then target exact suffix.
        idx1 = combined.index(b"UPDATE t SET x=1 WHERE id=1;\r\n")
        idx2 = combined.index(b"UPDATE t SET x=2 WHERE id=1;\r\n")
        idx3 = combined.index(b"UPDATE t SET x=3 WHERE id=1;\r\n")
        self.assertLess(idx1, idx2)
        self.assertLess(idx2, idx3)
        self.assertTrue(combined.endswith(target))
        self.assertIn(b"-- target\n", combined)
        self.assertEqual(combined.count(b"\xef\xbb\xbf"), 1)
        self.assertTrue(combined.startswith(b"\xef\xbb\xbf"))
        self.assertIn(b"-- consolidated from sql/migrations/1_characters.sql", combined)
        self.assertIn(b"-- consolidated from sql/migrations/2_characters.sql", combined)


class ManualPlanTests(unittest.TestCase):
    def test_build_edit_plan_modify_defaults_to_semantic_change_blocker(self):
        root_tmp, root = _fixture_root()
        try:
            cfg = _cfg(root)
            rel = "sql/migrations/20200101000000_characters.sql"
            before = b"UPDATE t SET x = 1 WHERE id = 1;\r\n"
            after = b"UPDATE t SET x = 2 WHERE id = 1;\r\n"
            _write(root / rel, before)
            # No eligibility manifest => fresh assessment blocks, but plan still built/saved.
            patch = editing.build_file_patch(rel, before, after)
            patch_path = root / "patch.diff"
            patch_path.write_text(patch, encoding="utf-8", newline="\n")
            plan = editing  # placeholder to avoid unused import lint
            from migration_index import consolidation

            built = consolidation.build_edit_plan(rel, str(patch_path), "manual tweak", cfg)
            self.assertEqual(built["plan_kind"], "semantic-change")
            self.assertFalse(built["declared_expected_differences"])
            self.assertIn("expected_differences_manifest_missing", built["blockers"])
            self.assertIn("expected_differences_manifest_required", built["verification_requirements"])
            self.assertTrue(built["verification_required"])
            self.assertEqual(built["expected_differences"], [])
            self.assertEqual(built["approval_scope"], "single-plan-bound")
            self.assertEqual(built["plan_digest"], consolidation.plan_digest(built))
            self.assertTrue(built["eligibility_failures"])
            self.assertEqual(built["files"][0]["action"], "modify")
            self.assertEqual(built["files"][0]["before_sha256"], sha256_bytes(before))
            self.assertEqual(built["files"][0]["after_sha256"], sha256_bytes(after))
            # Canonical patch stored and materializes to exact after bytes.
            self.assertEqual(built["files"][0]["patch"], editing.build_file_patch(rel, before, after))
            materialized = editing.materialize_plan(
                built, lambda p: (root / p).read_bytes() if (root / p).is_file() else None
            )
            self.assertEqual(materialized[rel], after)
            # validate_plan_files passes for fresh file (eligibility lives in blockers).
            self.assertEqual(editing.validate_plan_files(built, cfg), [])
            # save/load roundtrip in state_dir/plans.
            saved_path = consolidation.save_plan(built, cfg)
            self.assertEqual(saved_path, cfg.state_dir / "plans" / f"{built['plan_id']}.json")
            loaded = consolidation.load_plan(built["plan_id"], cfg)
            self.assertEqual(loaded["plan_digest"], built["plan_digest"])

            # Explicit expected differences manifest flips plan kind/blockers.
            diff_path = root / "expected.json"
            diff_path.write_text(
                json.dumps(
                    [
                        {
                            "database": "characters",
                            "table": "characters",
                            "key": {"guid": 1},
                            "column": "level",
                            "value": 2,
                            "kind": "row_value",
                            "side": "candidate",
                            "rationale": "x changes 1 -> 2",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            built2 = consolidation.build_edit_plan(rel, patch, "semantic change", cfg, expected_differences=str(diff_path))
            self.assertEqual(built2["plan_kind"], "semantic-change")
            self.assertTrue(built2["declared_expected_differences"])
            self.assertEqual(len(built2["expected_differences"]), 1)
            self.assertNotIn("expected_differences_manifest_missing", built2["blockers"])
            self.assertIn("expected_differences_manifest_check", built2["verification_requirements"])
            built3 = consolidation.build_edit_plan(rel, patch, "equivalent edit", cfg, expected_differences=[])
            self.assertEqual(built3["plan_kind"], "manual-edit")
            self.assertTrue(built3["declared_expected_differences"])
            self.assertEqual(built3["expected_differences"], [])
            self.assertNotIn("expected_differences_manifest_missing", built3["blockers"])
        finally:
            root_tmp.cleanup()

    def test_build_edit_plan_create_delete_and_rejections(self):
        root_tmp, root = _fixture_root()
        try:
            cfg = _cfg(root)
            from migration_index import consolidation

            rel = "sql/migrations/20200101000000_characters.sql"
            content = b"INSERT INTO t (id) VALUES (1);\n"
            # Create patch on absent file.
            create_patch = editing.build_file_patch(rel, None, content)
            plan = consolidation.build_edit_plan(rel, create_patch, "create migration", cfg, expected_differences=[])
            self.assertEqual(plan["files"][0]["action"], "create")
            self.assertIsNone(plan["files"][0]["before_sha256"])
            self.assertEqual(plan["files"][0]["after_sha256"], sha256_bytes(content))
            self.assertIn("register_new_migration_eligibility_manifest", plan["verification_requirements"])
            result = editing.materialize_plan(plan, lambda p: None)
            self.assertEqual(result[rel], content)
            # Create patch on existing file rejected.
            _write(root / rel, content)
            with self.assertRaises(consolidation.ConsolidationError):
                consolidation.build_edit_plan(rel, create_patch, "create again", cfg, expected_differences=[])
            # Delete patch works and materializes absent.
            del_patch = editing.build_file_patch(rel, content, None)
            del_plan = consolidation.build_edit_plan(rel, del_patch, "delete migration", cfg, expected_differences=[])
            self.assertEqual(del_plan["files"][0]["action"], "delete")
            self.assertIsNone(del_plan["files"][0]["after_sha256"])
            self.assertIsNone(editing.materialize_plan(del_plan, lambda p: content)[rel])
            # Patch for a different path rejected.
            wrong_patch = editing.build_file_patch(
                "sql/migrations/20200101000001_characters.sql", content, content + b"-- x\n"
            )
            with self.assertRaises(consolidation.ConsolidationError):
                consolidation.build_edit_plan(rel, wrong_patch, "wrong path", cfg, expected_differences=[])
            # Traversal / nested paths rejected.
            for bad in (
                "../evil.sql",
                "sql/migrations/../evil.sql",
                "sql/migrations/nested/20200101000000_characters.sql",
                "sql/migrations/20200101000000_world.sql",
                "sql/migrations/20200101000000_characters.sql.bak",
            ):
                with self.assertRaises((consolidation.ConsolidationError, ScopeError)):
                    consolidation.build_edit_plan(
                        bad,
                        editing.build_file_patch("sql/migrations/20200101000000_characters.sql", content, content + b"-- x\n"),
                        "bad path",
                        cfg,
                        expected_differences=[],
                    )
            # Strict stale context: patch built for old bytes no longer applies.
            stale_patch = editing.build_file_patch(rel, content, content + b"-- new\n")
            _write(root / rel, content + b"-- changed\n")
            with self.assertRaises(consolidation.ConsolidationError):
                consolidation.build_edit_plan(rel, stale_patch, "stale", cfg, expected_differences=[])
            # Empty reason rejected.
            with self.assertRaises(consolidation.ConsolidationError):
                consolidation.build_edit_plan(rel, stale_patch, "   ", cfg, expected_differences=[])
        finally:
            root_tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
