"""Unit and fixture integration tests for the human-readable catalogue generator.

All tests use disposable fixture repositories (``tempfile`` with the
``.migration-index-fixture`` marker) and never touch the real active SQL tree or
excluded historical directories.  Standard library only.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

TOOL_ROOT = Path(__file__).resolve().parents[2]
TESTS_DIR = Path(__file__).resolve().parents[1]
for _p in (TOOL_ROOT, TESTS_DIR, TESTS_DIR / "unit"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import support  # noqa: E402
from migration_index import config as config_mod, documentation, storage  # noqa: E402
from migration_index.documentation import DocumentationError  # noqa: E402
from migration_index.history import History  # noqa: E402
from migration_index.util import ConfigError, sha256_file  # noqa: E402

CATALOGUE_REL = documentation.CATALOGUE_REL


def _data(envelope):
    if isinstance(envelope, dict) and isinstance(envelope.get("data"), dict):
        return envelope["data"]
    return envelope if isinstance(envelope, dict) else {}


def _success(proc, envelope, label=""):
    if proc.returncode != 0:
        raise AssertionError(
            f"{label}: exit {proc.returncode}\nstdout:\n{proc.stdout[-4000:]}\nstderr:\n{proc.stderr[-4000:]}"
        )
    if isinstance(envelope, dict) and envelope.get("ok") is False:
        raise AssertionError(f"{label}: envelope ok=false: {envelope!r}")
    return _data(envelope)


class CategoryMapTests(unittest.TestCase):
    def test_versioned_mapping_and_representative_categories(self) -> None:
        cmap = documentation.load_category_map()
        self.assertEqual(cmap["version"], 1)
        self.assertEqual(
            documentation.category_ids(cmap),
            [
                "creatures",
                "spells",
                "trainers",
                "quests",
                "items",
                "loot",
                "gameobjects",
                "spawns",
                "scripts",
                "schema",
                "other",
            ],
        )
        self.assertEqual(documentation.categorize_table("creature_template", cmap), (["creatures"], False))
        self.assertEqual(
            documentation.categorize_table("creature_loot_template", cmap),
            (["creatures", "loot"], False),
        )
        self.assertEqual(
            documentation.categorize_table("creature_questrelation", cmap),
            (["creatures", "quests"], False),
        )
        self.assertEqual(documentation.categorize_table("spell_template", cmap), (["spells"], False))
        self.assertEqual(documentation.categorize_table("npc_trainer", cmap), (["trainers"], False))
        self.assertEqual(documentation.categorize_table("quest_template", cmap), (["quests"], False))
        self.assertEqual(documentation.categorize_table("item_template", cmap), (["items"], False))
        self.assertEqual(documentation.categorize_table("gameobject_template", cmap), (["gameobjects"], False))
        self.assertEqual(
            documentation.categorize_table("creature", cmap),
            (["creatures", "spawns"], False),
        )
        self.assertEqual(documentation.categorize_table("script_texts", cmap), (["scripts"], False))
        self.assertEqual(documentation.categorize_table("mystery_unmapped_table", cmap), ([], True))
        cats, tables, unc = documentation.operation_categories(
            {"kind": "alter_table", "effective": True, "table": "creature_template"}, cmap
        )
        self.assertIn("schema", cats)
        self.assertIn("creatures", cats)
        self.assertEqual(tables, ["creature_template"])
        self.assertEqual(unc, [])
        cats, _tables, unc = documentation.operation_categories(
            {"kind": "update", "effective": True, "table": "mystery_unmapped_table"}, cmap
        )
        self.assertEqual(cats, ["other"])
        self.assertEqual(unc, ["mystery_unmapped_table"])

    def test_mapping_file_is_valid_and_sha_stable(self) -> None:
        cmap_path = documentation.CATEGORY_MAP_PATH
        self.assertTrue(cmap_path.is_file())
        self.assertEqual(len(documentation.category_map_sha256()), 64)
        raw = json.loads(cmap_path.read_text(encoding="utf-8"))
        self.assertEqual(raw["version"], 1)
        self.assertEqual(documentation.category_map_sha256(), sha256_file(cmap_path))


class MarkdownAndIdentifierTests(unittest.TestCase):
    def test_markdown_escaping_and_unicode(self) -> None:
        escaped = documentation._md_text("a|b `c` *d* [e] café")
        self.assertIn("\\|", escaped)
        self.assertIn("\\`", escaped)
        self.assertIn("café", escaped)
        self.assertNotIn("|", escaped.replace("\\|", ""))
        code = documentation._md_code("SELECT 'a|b' FROM `t`")
        self.assertIn("\\|", code)
        self.assertTrue(code.startswith("`") and code.endswith("`"))
        code_bt = documentation._md_code("value with ` backtick")
        self.assertTrue(code_bt.startswith("``"))
        self.assertIn("value with ` backtick", code_bt)

    def test_stable_ids_and_generated_path_safety(self) -> None:
        slug = documentation._stable_report_slug("20260101000001_world")
        self.assertEqual(slug, "20260101000001_world")
        weird = documentation._stable_report_slug("../old_migrations/x")
        self.assertNotIn("/", weird)
        self.assertNotIn("..", weird)
        self.assertNotIn("old_migrations", weird)
        self.assertNotEqual(weird, documentation._stable_report_slug("../old_migrations/y"))
        tx = documentation._safe_tx_slug("tx../x")
        self.assertNotIn("/", tx)
        self.assertNotIn("..", tx)
        for bad in ("../x.md", "old_migrations/x.md", "archive/x.md", "/abs.md", "a\\b.md", "x.sql"):
            with self.assertRaises(DocumentationError):
                documentation._validate_generated_relpath(bad)
        self.assertEqual(documentation._validate_generated_relpath("by-migration/x.md"), "by-migration/x.md")


class DocumentationFixtureCase(unittest.TestCase):
    def make_repo(self, fixture: str | None = None, *, schema: bool = True) -> support.FixtureRepo:
        repo = support.FixtureRepo(fixture, schema=schema)
        self.addCleanup(repo.close)
        return repo

    def write_rich_migrations(self, repo: support.FixtureRepo) -> None:
        repo.write_migration(
            "20260101000001",
            "world",
            (
                "-- Synthetic rich documentation fixture with Unicode café and a | pipe and ` tick.\n"
                "UPDATE `creature_template` SET `name` = 'A|B`C' WHERE `entry` = 1;\n"
                "UPDATE `creature_template` SET `name` = 'New' WHERE `entry` = 1;\n"
                "UPDATE `creature_loot_template` SET `Chance` = NULL WHERE `entry` = 1 AND `item` = 2;\n"
                "DELETE FROM `creature_unique` WHERE `guid` = 7;\n"
                "UPDATE `mystery_unmapped_table` SET `x` = 1 WHERE `id` = 1;\n"
            ),
            banner=True,
        )
        repo.write_migration(
            "20260101000002",
            "world",
            (
                "UPDATE `creature_template` SET `level` = 25 WHERE `entry` = 1 AND `name` IS NOT NULL;\n"
                "SET @s = 'UPDATE creature_template SET level=99 WHERE entry=1';\n"
                "PREPARE stmt FROM @s;\n"
                "EXECUTE stmt;\n"
                "DEALLOCATE PREPARE stmt;\n"
                "INSERT INTO `creature_template` (`entry`, `name`) VALUES (5, 'x');\n"
            ),
            banner=True,
        )
        # Same native id in an independent database stream (valid per-database).
        repo.write_migration(
            "20260101000001",
            "characters",
            "UPDATE `characters` SET `name` = 'Bob' WHERE `guid` = 1;\n",
            banner=True,
        )
        # Empty inner migration (wrapper/guard only, no effective data operations).
        repo.write_migration("20260101000004", "world", "", banner=True)
        # Excluded-style canary under old_migrations must never be indexed or linked.
        repo.write_file(
            "sql/migrations/old_migrations/sentinel.sql",
            "-- OLD_SENTINEL_DO_NOT_INDEX\nUPDATE `creature_template` SET `name`='SENTINEL' WHERE `entry`=999;\n",
        )

    def build_cli(self, repo: support.FixtureRepo, *extra: str):
        proc, env = support.run_cli_json(repo.root, ["build", *extra])
        data = _success(proc, env, "build")
        return data

    def docs(self, repo: support.FixtureRepo, *args: str, expect_rc: int | None = 0):
        proc, env = support.run_cli_json(repo.root, ["docs", *args])
        if expect_rc is not None:
            self.assertEqual(
                proc.returncode,
                expect_rc,
                f"docs {' '.join(args)} rc={proc.returncode}\nstdout={proc.stdout[-3000:]}\nstderr={proc.stderr[-3000:]}",
            )
        return proc, env, _data(env)

    def catalogue_dir(self, repo: support.FixtureRepo) -> Path:
        return repo.root / CATALOGUE_REL

    def docs_manifest(self, repo: support.FixtureRepo) -> dict:
        return json.loads((self.catalogue_dir(repo) / "generated_manifest.json").read_text(encoding="utf-8"))


class DocumentationHelperTests(unittest.TestCase):
    def test_duplicate_candidate_ids_get_unique_pages_and_anchors(self) -> None:
        rows = [{"id": "cand_dup", "_row_index": idx} for idx in range(1005)]

        class _FakeInputs:
            def __init__(self, candidates):
                self.candidates = candidates
                self.candidate_pages = {}

            def sorted_candidates(self):
                return sorted(
                    self.candidates,
                    key=lambda c: (str(c.get("id") or ""), int(c.get("_row_index", 0))),
                )

        fake = _FakeInputs(rows)
        documentation._DocInputs._assign_candidate_pages(fake)
        pages = {row["_page_rel"] for row in rows}
        anchors = [row["_page_anchor"] for row in rows]
        self.assertEqual(pages, {"consolidation/candidates-001.md", "consolidation/candidates-002.md"})
        self.assertEqual(len(set(anchors)), 1005)
        self.assertEqual(rows[0]["_page_rel"], "consolidation/candidates-001.md")
        self.assertEqual(rows[-1]["_page_rel"], "consolidation/candidates-002.md")
        first_loc = documentation._DocInputs.candidate_location(fake, rows[0])
        last_loc = documentation._DocInputs.candidate_location(fake, rows[-1])
        self.assertNotEqual(first_loc, last_loc)
        self.assertEqual(first_loc[1], "cand-cand_dup-r0")
        self.assertEqual(last_loc[1], "cand-cand_dup-r1004")
        self.assertEqual(fake.candidate_pages["cand_dup"], first_loc)

    def test_generated_link_validator_checks_fragments_and_headings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = config_mod.Config(repo_root=root)
            cat = root / documentation.CATALOGUE_REL
            cat.mkdir(parents=True)
            (cat / "a.md").write_text(
                '<a id="cand-x-r1"></a>row\n\n## Coverage limitations\n',
                encoding="utf-8",
            )
            (cat / "README.md").write_text(
                "[explicit](a.md#cand-x-r1) [heading](a.md#coverage-limitations) "
                "[bad](a.md#missing-anchor) [same](#local-missing)\n",
                encoding="utf-8",
            )
            errors = documentation._validate_generated_links(
                cfg, cat, {"README.md": {}, "a.md": {}}
            )
            self.assertTrue(any("missing-anchor" in err for err in errors), errors)
            self.assertTrue(any("local-missing" in err for err in errors), errors)
            self.assertFalse(any("cand-x-r1" in err for err in errors), errors)
            self.assertFalse(any("coverage-limitations" in err for err in errors), errors)

    def test_swap_fallback_removes_stale_and_rolls_back_on_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "generated"
            staging = root / "staging"
            target.mkdir()
            (target / "old.txt").write_text("old", encoding="utf-8")
            (target / "stale.txt").write_text("stale", encoding="utf-8")
            staging.mkdir()
            (staging / "new.txt").write_text("new", encoding="utf-8")

            def deny_dir_renames(src, dst, **kwargs):
                if Path(src).is_dir():
                    raise PermissionError("simulated Windows dir rename denial")
                Path(dst).parent.mkdir(parents=True, exist_ok=True)
                Path(src).rename(dst)

            with mock.patch.object(storage, "_rename_dir_retry", side_effect=deny_dir_renames):
                storage._swap_generated_dir(target, staging)
            self.assertEqual((target / "new.txt").read_text(encoding="utf-8"), "new")
            self.assertFalse((target / "old.txt").exists())
            self.assertFalse((target / "stale.txt").exists())
            self.assertFalse(staging.exists())

            # Rollback path: old files restored and newly installed files removed.
            target2 = root / "generated2"
            staging2 = root / "staging2"
            target2.mkdir()
            (target2 / "old.txt").write_text("old2", encoding="utf-8")
            (target2 / "stale2.txt").write_text("stale2", encoding="utf-8")
            staging2.mkdir()
            (staging2 / "new1.txt").write_text("new1", encoding="utf-8")
            (staging2 / "new2.txt").write_text("new2", encoding="utf-8")
            original_replace = storage._replace_file_retry
            calls = {"n": 0}

            def fail_one_new_file(src, dst, **kwargs):
                if Path(src).parent == staging2:
                    calls["n"] += 1
                    if calls["n"] == 2:
                        raise PermissionError("simulated publish failure")
                return original_replace(src, dst, **kwargs)

            with mock.patch.object(storage, "_rename_dir_retry", side_effect=deny_dir_renames), mock.patch.object(
                storage, "_replace_file_retry", side_effect=fail_one_new_file
            ):
                with self.assertRaises(PermissionError):
                    storage._swap_generated_dir(target2, staging2)
            self.assertEqual((target2 / "old.txt").read_text(encoding="utf-8"), "old2")
            self.assertEqual((target2 / "stale2.txt").read_text(encoding="utf-8"), "stale2")
            self.assertFalse((target2 / "new1.txt").exists())
            self.assertFalse((target2 / "new2.txt").exists())


class DocumentationGenerationTests(DocumentationFixtureCase):
    def test_build_generates_complete_catalogue_and_cli_queries(self) -> None:
        repo = self.make_repo()
        self.write_rich_migrations(repo)
        repo.write_eligibility()
        repo.write_file("docs/database/migration-index/MANUAL.md", "# Manual guide\n\nDo not overwrite.\n")
        manual = repo.root / "docs/database/migration-index/MANUAL.md"
        sql_snapshot = repo.snapshot_migration_bytes()
        build = self.build_cli(repo)
        self.assertTrue(build.get("docs", {}).get("ok"), build.get("docs"))
        catalogue = self.catalogue_dir(repo)
        manifest = self.docs_manifest(repo)
        index_manifest = json.loads((repo.generated_dir / "manifest.json").read_text(encoding="utf-8"))
        active_ids = [m["id"] for m in (json.loads(line) for line in (repo.generated_dir / "migrations.jsonl").read_text(encoding="utf-8").splitlines() if line.strip())]
        self.assertEqual(sorted(manifest["migration_reports"]), sorted(active_ids))
        self.assertEqual(manifest["counts"]["migrations"], len(active_ids))
        self.assertEqual(manifest["counts"]["operations"], index_manifest["counts"]["operations"])
        # One report per active migration, including wrapper-only and dynamic SQL.
        for mid in active_ids:
            info = manifest["migration_reports"][mid]
            self.assertTrue((catalogue / info["report"]).is_file(), info["report"])
        self.assertFalse((catalogue / "by-migration/old_migrations").exists())
        self.assertNotIn("OLD_SENTINEL_DO_NOT_INDEX", (catalogue / "MIGRATION_CATALOGUE.md").read_text(encoding="utf-8"))
        self.assertNotIn("SENTINEL", "".join(p.read_text(encoding="utf-8", errors="replace") for p in catalogue.rglob("*.md")))
        # Catalogue includes all migrations, source links and native order per stream.
        catalogue_text = (catalogue / "MIGRATION_CATALOGUE.md").read_text(encoding="utf-8")
        for mid in active_ids:
            self.assertIn(mid, catalogue_text)
        self.assertIn("20260101000001_world", catalogue_text)
        self.assertIn("20260101000001_characters", catalogue_text)
        self.assertLess(catalogue_text.index("20260101000001_world"), catalogue_text.index("20260101000002_world"))
        # Rich report content: identity, summary comments, statement inventory, values, categories, limitations.
        rich = (catalogue / "by-migration/20260101000001_world.md").read_text(encoding="utf-8")
        self.assertIn("café", rich)
        self.assertIn("Documented motivation", rich)
        self.assertIn("[coverage report](../README.md#coverage-limitations)", rich)
        self.assertIn("[`sql/migrations/20260101000001_world.sql`", rich)
        self.assertIn("Statement inventory", rich)
        self.assertIn("Value lineage", rich)
        self.assertIn("Supersession", rich)
        self.assertIn("Dependencies", rich)
        self.assertIn("Limitations", rich)
        self.assertIn("New", rich)
        self.assertIn("A\\|B", rich)
        self.assertIn("café", rich)
        # Multi-category and unknown-table visibility.
        creatures = (catalogue / "by-category/CREATURES.md").read_text(encoding="utf-8")
        self.assertIn("20260101000001_world", creatures)
        loot = (catalogue / "by-category/LOOT.md").read_text(encoding="utf-8")
        self.assertIn("20260101000001_world", loot)
        other = (catalogue / "by-category/OTHER.md").read_text(encoding="utf-8")
        self.assertIn("Uncategorized tables", other)
        self.assertIn("mystery_unmapped_table", other)
        schema = (catalogue / "by-category/SCHEMA.md").read_text(encoding="utf-8")
        self.assertIn("20200101000000_world", schema)
        # Dynamic SQL/unresolved facts are marked, not hidden.
        dyn = (catalogue / "by-migration/20260101000002_world.md").read_text(encoding="utf-8")
        self.assertIn("dynamic SQL", dyn)
        self.assertIn("Limitations", dyn)
        empty = (catalogue / "by-migration/20260101000004_world.md").read_text(encoding="utf-8")
        self.assertIn("no effective operations", empty.lower())
        # Manual documentation outside generated catalogue is preserved byte-identically.
        self.assertEqual(manual.read_text(encoding="utf-8"), "# Manual guide\n\nDo not overwrite.\n")
        self.assertEqual(repo.snapshot_migration_bytes(), sql_snapshot)
        # CLI docs verify and queries.
        proc, env, verify = self.docs(repo, "verify")
        self.assertTrue(verify.get("ok"), verify)
        self.assertEqual(verify.get("counts", {}).get("migrations"), len(active_ids))
        proc, env, migrated = self.docs(repo, "migration", "20260101000001_world")
        self.assertEqual(migrated.get("migration_id"), "20260101000001_world")
        self.assertIn("Migration report", migrated.get("markdown", ""))
        # Resolve by SQL path and filename, and reject ambiguous native id.
        proc, env, by_path = self.docs(repo, "migration", "sql/migrations/20260101000001_world.sql")
        self.assertEqual(by_path.get("migration_id"), "20260101000001_world")
        proc, env, by_file = self.docs(repo, "migration", "20260101000002_world.sql")
        self.assertEqual(by_file.get("migration_id"), "20260101000002_world")
        proc, env, none = self.docs(repo, "migration", "20260101000001", expect_rc=2)
        self.assertIn("ambiguous_migration", proc.stdout + proc.stderr)
        proc, env, unknown = self.docs(repo, "migration", "no_such_migration", expect_rc=2)
        self.assertIn("unknown_migration", proc.stdout + proc.stderr)
        proc, env, traversal = self.docs(repo, "migration", "../old_migrations/sentinel.sql", expect_rc=2)
        self.assertIn("invalid_argument", proc.stdout + proc.stderr)
        proc, env, category = self.docs(repo, "category", "creatures")
        self.assertEqual(category.get("category"), "creatures")
        self.assertIn("CREATURES", category.get("report", ""))
        proc, env, bad_cat = self.docs(repo, "category", "not_a_category", expect_rc=2)
        self.assertIn("unknown_category", proc.stdout + proc.stderr)
        proc, env, history = self.docs(repo, "history")
        self.assertIn("migration_history", history.get("reports", {}))
        self.assertIn("consolidation_history", history.get("reports", {}))
        self.assertIn("rollback_history", history.get("reports", {}))
        # Read-only verification/query did not mutate SQL, docs or ledger.
        sql_after = repo.snapshot_migration_bytes()
        self.assertEqual(sql_after, sql_snapshot)
        self.assertEqual(manual.read_text(encoding="utf-8"), "# Manual guide\n\nDo not overwrite.\n")

    def test_deterministic_generation_and_stale_modified_detection(self) -> None:
        repo = self.make_repo()
        self.write_rich_migrations(repo)
        repo.write_eligibility()
        self.build_cli(repo)
        catalogue = self.catalogue_dir(repo)
        before = {
            p.relative_to(catalogue).as_posix(): sha256_file(p)
            for p in sorted(catalogue.rglob("*"))
            if p.is_file()
        }
        proc, env, gen = self.docs(repo, "generate")
        after = {
            p.relative_to(catalogue).as_posix(): sha256_file(p)
            for p in sorted(catalogue.rglob("*"))
            if p.is_file()
        }
        self.assertEqual(before, after, "repeated docs generation must be byte-deterministic")
        # Read-only docs verify must not change any file.
        verify_before = {p.relative_to(repo.root).as_posix(): sha256_file(p) for p in repo.root.rglob("*") if p.is_file()}
        proc, env, verify = self.docs(repo, "verify")
        verify_after = {p.relative_to(repo.root).as_posix(): sha256_file(p) for p in repo.root.rglob("*") if p.is_file()}
        self.assertTrue(verify.get("ok"))
        self.assertEqual(verify_before, verify_after)
        # Modified generated document is detected.
        target = catalogue / "by-migration/20260101000001_world.md"
        original = target.read_bytes()
        target.write_bytes(original + b"\nTampered.\n")
        proc, env, bad = self.docs(repo, "verify", expect_rc=1)
        self.assertFalse(bad.get("ok"))
        self.assertTrue(any(e.get("code") == "modified_generated_doc" for e in bad.get("errors", [])))
        # Regeneration repairs the modified file.
        self.docs(repo, "generate")
        self.assertEqual(target.read_bytes(), original)
        # Missing generated report is detected.
        target.unlink()
        proc, env, bad2 = self.docs(repo, "verify", expect_rc=1)
        self.assertTrue(any(e.get("code") == "missing_generated_doc" or e.get("code") == "missing_migration_report" for e in bad2.get("errors", [])))
        self.docs(repo, "generate")
        self.assertTrue(target.is_file())

    def test_stale_index_and_safe_generated_cleanup_and_ownership(self) -> None:
        repo = self.make_repo()
        self.write_rich_migrations(repo)
        repo.write_eligibility()
        repo.write_file("docs/database/migration-index/MANUAL.md", "# Manual\n")
        self.build_cli(repo)
        catalogue = self.catalogue_dir(repo)
        manual = repo.root / "docs/database/migration-index/MANUAL.md"
        # Unrelated/unowned file inside generated catalogue blocks replacement.
        (catalogue / "UNOWNED.md").write_text("# user file\n", encoding="utf-8")
        old_manifest = (catalogue / "generated_manifest.json").read_bytes()
        proc, env, failure = self.docs(repo, "generate", expect_rc=4)
        self.assertIn("unowned_generated_file", proc.stdout + proc.stderr)
        self.assertEqual((catalogue / "generated_manifest.json").read_bytes(), old_manifest)
        self.assertTrue((catalogue / "UNOWNED.md").is_file())
        (catalogue / "UNOWNED.md").unlink()
        # Remove vote: remove a fixture migration, rebuild index (auto docs),
        # and verify the stale report disappears while manual docs remain.
        removed = repo.migrations_dir / "20260101000004_world.sql"
        removed.unlink()
        self.build_cli(repo)
        manifest = self.docs_manifest(repo)
        self.assertNotIn("20260101000004_world", manifest["migration_reports"])
        self.assertFalse((catalogue / "by-migration/20260101000004_world.md").exists())
        self.assertEqual(manual.read_text(encoding="utf-8"), "# Manual\n")
        # Stale index: edit active SQL without rebuilding; docs generate/verify refuse.
        target = repo.migrations_dir / "20260101000002_world.sql"
        target.write_text(target.read_text(encoding="utf-8") + "\n-- drift\n", encoding="utf-8")
        proc, env, stale_gen = self.docs(repo, "generate", expect_rc=3)
        self.assertIn("stale_index", proc.stdout + proc.stderr)
        proc, env, stale_verify = self.docs(repo, "verify", expect_rc=1)
        self.assertFalse(stale_verify.get("ok"))
        self.assertTrue(any(e.get("code") == "stale_index" for e in stale_verify.get("errors", [])))
        # Manual doc untouched.
        self.assertEqual(manual.read_text(encoding="utf-8"), "# Manual\n")

    def test_corrupt_ledger_and_incomplete_transaction_are_not_false_success(self) -> None:
        repo = self.make_repo()
        self.write_rich_migrations(repo)
        repo.write_eligibility()
        self.build_cli(repo)
        cfg = config_mod.load_config(repo.root, repo.config_path)
        journal = cfg.history_dir / "history.jsonl"
        original_journal = journal.read_bytes()
        sql_before = repo.snapshot_migration_bytes()
        # Corrupt ledger: generation refuses and verify fails without touching SQL.
        journal.write_bytes(original_journal + b"{broken json\n")
        with self.assertRaises(DocumentationError) as ctx:
            documentation.generate_docs(cfg, verify_index=True)
        self.assertEqual(ctx.exception.code, "invalid_ledger")
        self.assertEqual(repo.snapshot_migration_bytes(), sql_before)
        proc, env, verify = self.docs(repo, "verify", expect_rc=1)
        self.assertFalse(verify.get("ok"))
        journal.write_bytes(original_journal)
        # Incomplete transaction events are rendered honestly, never as committed success.
        hist = History(cfg)
        hist.append_event(
            "prepared",
            transaction_id="tx_doc_incomplete",
            plan_digest="a" * 64,
            actor_label="owner",
            affected_paths=["sql/migrations/20260101000002_world.sql"],
            reason="synthetic incomplete transaction for documentation test",
        )
        self.docs(repo, "generate")
        manifest = self.docs_manifest(repo)
        self.assertIn("tx_doc_incomplete", manifest["transaction_reports"])
        page = (self.catalogue_dir(repo) / manifest["transaction_reports"]["tx_doc_incomplete"]).read_text(encoding="utf-8")
        self.assertIn("tx_doc_incomplete", page)
        self.assertIn("do not interpret this record as a successful committed source edit", page)
        hist_text = (self.catalogue_dir(repo) / "CONSOLIDATION_HISTORY.md").read_text(encoding="utf-8")
        self.assertIn("tx_doc_incomplete", hist_text)
        self.assertNotIn("| committed |", page)
        # Documentation generation/verification did not alter active SQL.
        self.assertEqual(repo.snapshot_migration_bytes(), sql_before)
        proc, env, verify_after = self.docs(repo, "verify")
        self.assertTrue(verify_after.get("ok"), verify_after)

    def test_docs_commands_help_and_error_exit_codes(self) -> None:
        proc = support.run_cli(["docs", "--help"])
        self.assertEqual(proc.returncode, 0)
        for token in ("generate", "verify", "migration", "category", "history"):
            self.assertIn(token, proc.stdout)
        repo = self.make_repo()
        self.write_rich_migrations(repo)
        repo.write_eligibility()
        # Missing catalogue before build.
        proc, env, verify = self.docs(repo, "verify", expect_rc=1)
        self.assertFalse(verify.get("ok"))
        proc, env, query = self.docs(repo, "migration", "20260101000001_world", expect_rc=3)
        self.assertIn("docs_missing", proc.stdout + proc.stderr)
        self.build_cli(repo)
        self.docs(repo, "verify")

    def test_plan_verification_false_evidence_not_reported_verified(self) -> None:
        from migration_index import editing

        repo = self.make_repo("golden/correction_chain")
        repo.write_eligibility()
        repo.write_fixture_profile()
        self.build_cli(repo)
        relpath = "sql/migrations/20260101000003_world.sql"
        target = repo.root / relpath
        before = target.read_bytes()
        old = b"`level` = 30"
        self.assertIn(old, before)
        after = before.replace(old, b"`level` = 31", 1)
        patch = editing.build_file_patch(relpath, before, after)
        patch_path = repo.write_file("tools/migration_index/doc_test.patch", patch)
        proc, env = support.run_cli_json(
            repo.root,
            [
                "edit",
                "plan",
                "--file",
                relpath,
                "--patch",
                str(patch_path),
                "--reason",
                "doc verification evidence test",
            ],
        )
        plan_data = _success(proc, env, "edit plan")
        plan_digest = plan_data["plan"]["plan_digest"]
        # Write a negative/failed verification evidence record for the plan.
        ev_path = repo.state_dir / "verifications" / f"{plan_digest}.json"
        ev_path.parent.mkdir(parents=True, exist_ok=True)
        ev_path.write_text(
            json.dumps(
                {
                    "plan_digest": plan_digest,
                    "verified": False,
                    "verification_kind": "fixture-synthetic",
                    "runtime_verified": False,
                    "mismatches": [{"kind": "synthetic_failed_verification"}],
                },
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        self.docs(repo, "generate")
        state = config_mod.load_config(repo.root, repo.config_path)
        info, _ = documentation._scan_state(state)
        for plan in info["plans"].values():
            self.assertFalse(plan.get("verified"), plan)
        # No false verified plan claim; the failed evidence is not reported as verified.
        text = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in self.catalogue_dir(repo).rglob("*.md"))
        self.assertNotIn("verified plan `plan_", text)
        # Failed verification must not create a committed transaction in the ledger.
        hist = History(state)
        self.assertFalse([e for e in hist.events() if e.get("event_type") == "committed"])


if __name__ == "__main__":
    unittest.main()
