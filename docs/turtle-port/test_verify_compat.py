"""Focused tests for the fast C++14/SQL compatibility checker."""

from pathlib import Path
import subprocess
import tempfile
import unittest

from verify_compat import (
    check_sql_quotes,
    lint_cpp_text,
    lint_migration_text,
    load_manifest,
    resolve_base,
    run_checks,
    sqlite_sanity_check,
    strip_cpp_code,
)


ROOT = Path(__file__).resolve().parents[2]
MIGRATION_ID = "20261217120000"


def make_migration(body, migration_id=MIGRATION_ID, guard="new", marker=""):
    if guard == "new":
        guard_block = (
            "IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '%s') THEN\n"
            "%s\n"
            "INSERT INTO `migrations` (`id`) VALUES ('%s');\n"
            "END IF;\n" % (migration_id, body, migration_id)
        )
    else:
        guard_block = (
            "DECLARE v INT DEFAULT 1;\n"
            "SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='%s');\n"
            "IF v = 0 THEN\n"
            "INSERT INTO `migrations` VALUES ('%s');\n"
            "%s\n"
            "END IF;\n" % (migration_id, migration_id, body)
        )
    return (
        "%sDROP PROCEDURE IF EXISTS add_migration;\n"
        "DELIMITER ??\n"
        "CREATE PROCEDURE `add_migration`()\n"
        "BEGIN\n"
        "%s"
        "END??\n"
        "DELIMITER ;\n"
        "CALL add_migration();\n"
        "DROP PROCEDURE IF EXISTS add_migration;\n"
        % (marker, guard_block)
    )


class CppCompatibilityTests(unittest.TestCase):
    def test_hard_fails_std_clamp_and_std_optional(self):
        errors, _ = lint_cpp_text(
            "src/game/Test.cpp",
            "int a = std::clamp(x, 0, 10);\nstd::optional<int> b;\n",
        )
        self.assertEqual(len(errors), 2, errors)
        self.assertIn("std::clamp", errors[0])
        self.assertIn("std::optional", errors[1])

    def test_allows_nonstd_optional_and_min_max(self):
        errors, warnings = lint_cpp_text(
            "src/game/Test.cpp",
            "nonstd::optional<int> a;\nint b = std::min(x, y);\n",
        )
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_comments_and_strings_are_ignored(self):
        text = (
            "// std::clamp in a comment\n"
            "/* std::optional in a block comment */\n"
            'const char* s = "std::clamp std::optional";\n'
        )
        errors, warnings = lint_cpp_text("src/game/Test.cpp", text)
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_ambiguous_cpp17_patterns_warn_only(self):
        text = (
            "std::string_view view = value;\n"
            "auto [a, b] = pair_value;\n"
            "if (int x = get(); x > 0) {}\n"
        )
        errors, warnings = lint_cpp_text("src/game/Test.cpp", text)
        self.assertEqual(errors, [])
        self.assertEqual(len(warnings), 3, warnings)

    def test_only_src_files_are_checked(self):
        errors, warnings = lint_cpp_text(
            "tools/helper.cpp", "int a = std::clamp(x, 0, 1);\n"
        )
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])
        errors, warnings = lint_cpp_text(
            "modules/example/src/helper.cpp", "int a = std::clamp(x, 0, 1);\n"
        )
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_added_lines_limit_reporting(self):
        text = "int a = std::clamp(x, 0, 1);\nint b = std::min(x, y);\n"
        errors, _ = lint_cpp_text("src/game/Test.cpp", text, added_lines={2})
        self.assertEqual(errors, [])
        errors, _ = lint_cpp_text("src/game/Test.cpp", text, added_lines={1})
        self.assertEqual(len(errors), 1)

    def test_strip_cpp_code_preserves_line_count(self):
        text = '// comment\nconst char* s = "x\\ny";\nint x;\n'
        stripped = strip_cpp_code(text)
        self.assertEqual(stripped.count("\n"), text.count("\n"))


class SqlQuoteTests(unittest.TestCase):
    def test_balanced_quotes_and_escapes(self):
        sql = "SELECT 'it''s', 'a\\'b', \"name\", `id`; -- ' comment\n"
        self.assertEqual(check_sql_quotes(sql), [])

    def test_unbalanced_single_double_and_backtick_quotes(self):
        self.assertEqual(
            check_sql_quotes("SELECT 'unterminated;\n")[0][0], 1
        )
        self.assertIn(
            "double", check_sql_quotes('UPDATE t SET a = "oops;\n')[0][1]
        )
        self.assertIn(
            "backtick", check_sql_quotes("UPDATE `t SET a = 1;\n")[0][1]
        )

    def test_quotes_in_comments_are_ignored(self):
        sql = "-- don't fail here\n/* also \"fine\" */\nSELECT 1;\n"
        self.assertEqual(check_sql_quotes(sql), [])


class MigrationLintTests(unittest.TestCase):
    def setUp(self):
        self.manifest = load_manifest()

    def test_valid_new_guard_migration_passes(self):
        text = make_migration(
            "UPDATE `spell_template` SET `effectItemType1` = 1 WHERE `entry` = 1;"
        )
        errors = lint_migration_text(
            "sql/migrations/%s_world.sql" % MIGRATION_ID,
            text,
            self.manifest,
        )
        self.assertEqual(errors, [])

    def test_valid_old_guard_migration_passes(self):
        text = make_migration(
            "UPDATE `spell_template` SET `effectItemType1` = 1 WHERE `entry` = 1;",
            guard="old",
        )
        errors = lint_migration_text(
            "sql/migrations/%s_world.sql" % MIGRATION_ID,
            text,
            self.manifest,
        )
        self.assertEqual(errors, [])

    def test_spell_affect_is_rejected(self):
        text = make_migration(
            "UPDATE `spell_affect` SET `SpellFamilyMask` = 1 WHERE `entry` = 1;"
        )
        errors = lint_migration_text(
            "sql/migrations/%s_world.sql" % MIGRATION_ID,
            text,
            self.manifest,
        )
        self.assertTrue(any("spell_affect" in error for error in errors), errors)

    def test_spell_affect_in_comment_is_allowed(self):
        text = make_migration(
            "-- Replaces the old spell_affect row.\n"
            "UPDATE `spell_template` SET `effectItemType1` = 1 WHERE `entry` = 1;"
        )
        errors = lint_migration_text(
            "sql/migrations/%s_world.sql" % MIGRATION_ID,
            text,
            self.manifest,
        )
        self.assertEqual(errors, [])

    def test_forbidden_progressive_columns_are_rejected(self):
        text = make_migration(
            "UPDATE `creature` SET `patch_min` = 0, `patch_max` = 10 WHERE `guid` = 1;"
        )
        errors = lint_migration_text(
            "sql/migrations/%s_world.sql" % MIGRATION_ID,
            text,
            self.manifest,
        )
        self.assertTrue(any("patch_min" in error for error in errors), errors)
        self.assertTrue(any("patch_max" in error for error in errors), errors)

    def test_missing_wrapper_and_guard_are_rejected(self):
        text = "UPDATE `spell_template` SET `effectItemType1` = 1 WHERE `entry` = 1;\n"
        errors = lint_migration_text(
            "sql/migrations/%s_world.sql" % MIGRATION_ID,
            text,
            self.manifest,
        )
        self.assertTrue(any("DROP PROCEDURE" in error for error in errors), errors)
        self.assertTrue(any("idempotency guard" in error for error in errors), errors)

    def test_wrong_registration_id_is_rejected(self):
        text = make_migration(
            "UPDATE `spell_template` SET `effectItemType1` = 1 WHERE `entry` = 1;",
            migration_id="20261217120001",
        )
        errors = lint_migration_text(
            "sql/migrations/%s_world.sql" % MIGRATION_ID,
            text,
            self.manifest,
        )
        self.assertTrue(any("idempotency guard" in error for error in errors), errors)

    def test_unbalanced_quote_is_rejected(self):
        text = make_migration(
            "UPDATE `spell_template` SET `script_name` = 'oops WHERE `entry` = 1;"
        )
        errors = lint_migration_text(
            "sql/migrations/%s_world.sql" % MIGRATION_ID,
            text,
            self.manifest,
        )
        self.assertTrue(any("unbalanced" in error for error in errors), errors)


class SqliteSanityTests(unittest.TestCase):
    def test_pure_ddl_dml_passes(self):
        body = (
            "CREATE TABLE `test_items` (`id` INTEGER PRIMARY KEY, `name` TEXT);\n"
            "INSERT INTO `test_items` (`id`, `name`) VALUES (1, 'a');\n"
            "UPDATE `test_items` SET `name` = 'b' WHERE `id` = 1;\n"
            "DELETE FROM `test_items` WHERE `id` = 2;"
        )
        text = make_migration(body)
        self.assertEqual(sqlite_sanity_check(text, MIGRATION_ID), [])

    def test_invalid_sql_syntax_fails(self):
        body = "UPDATE `test_items` SET `name` = WHERE `id` = 1;"
        text = make_migration(body)
        errors = sqlite_sanity_check(text, MIGRATION_ID)
        self.assertTrue(any("SQLite sanity check" in msg for _, msg in errors), errors)

    def test_mysql_only_alter_is_skipped_without_false_positive(self):
        body = (
            "ALTER TABLE `guild_bank_money`\n"
            "  MODIFY COLUMN `money` int(10) unsigned NOT NULL DEFAULT 0;"
        )
        text = make_migration(body)
        self.assertEqual(sqlite_sanity_check(text, MIGRATION_ID), [])

    def test_dummy_tables_allow_schema_dependent_dml(self):
        body = (
            "UPDATE `spell_template`\n"
            "SET `spellFamilyFlags` = `spellFamilyFlags` | 18014398509481984\n"
            "WHERE `entry` IN (370, 8012);"
        )
        text = make_migration(body)
        self.assertEqual(sqlite_sanity_check(text, MIGRATION_ID), [])

    def test_mysql_string_escapes_and_boolean_and_pass(self):
        body = (
            "UPDATE `creature_template`\n"
            "SET `name` = 'Gor\\'shak', `subname` = 'Gurub\\'shi'\n"
            "WHERE `entry` = 1 && `faction` = 2;"
        )
        text = make_migration(body)
        self.assertEqual(sqlite_sanity_check(text, MIGRATION_ID), [])

    def test_mysql_create_table_extensions_are_skipped(self):
        body = (
            "CREATE TABLE `test_items` (\n"
            "  `id` int(10) unsigned NOT NULL AUTO_INCREMENT,\n"
            "  `name` varchar(64) NOT NULL COMMENT 'display name',\n"
            "  PRIMARY KEY (`id`),\n"
            "  KEY `idx_name` (`name`)\n"
            ") ENGINE=InnoDB DEFAULT CHARSET=utf8;"
        )
        text = make_migration(body)
        self.assertEqual(sqlite_sanity_check(text, MIGRATION_ID), [])


class RepositoryDiffTests(unittest.TestCase):
    def test_live_repository_is_compatible(self):
        errors, _ = run_checks(ROOT)
        self.assertEqual(errors, [], "\n".join(errors))

    def test_unstaged_cpp_change_and_untracked_migration_are_found(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "src" / "game").mkdir(parents=True)
            (root / "src" / "game" / "Test.cpp").write_text(
                "int a = std::min(x, y);\n", encoding="utf-8"
            )
            subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
            subprocess.run(
                ["git", "config", "user.name", "Test"], cwd=root, check=True
            )
            subprocess.run(
                ["git", "config", "user.email", "test@example.com"],
                cwd=root,
                check=True,
            )
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(
                ["git", "commit", "-m", "baseline"],
                cwd=root,
                check=True,
                capture_output=True,
            )
            (root / "src" / "game" / "Test.cpp").write_text(
                "int a = std::clamp(x, y, z);\n", encoding="utf-8"
            )
            migrations = root / "sql" / "migrations"
            migrations.mkdir(parents=True)
            (migrations / ("%s_world.sql" % MIGRATION_ID)).write_text(
                make_migration("UPDATE `spell_affect` SET `x` = 1;"),
                encoding="utf-8",
            )
            errors, _ = run_checks(root)
            joined = "\n".join(errors)
            self.assertIn("std::clamp", joined)
            self.assertIn("spell_affect", joined)

    def test_origin_main_base_finds_committed_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "src" / "game").mkdir(parents=True)
            test_file = root / "src" / "game" / "Test.cpp"
            test_file.write_text("int a = std::min(x, y);\n", encoding="utf-8")
            subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
            subprocess.run(
                ["git", "config", "user.name", "Test"], cwd=root, check=True
            )
            subprocess.run(
                ["git", "config", "user.email", "test@example.com"],
                cwd=root,
                check=True,
            )
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(
                ["git", "commit", "-m", "baseline"],
                cwd=root,
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["git", "update-ref", "refs/remotes/origin/main", "HEAD"],
                cwd=root,
                check=True,
            )
            self.assertEqual(resolve_base(root), "origin/main")
            self.assertEqual(resolve_base(root, "HEAD"), "HEAD")
            test_file.write_text("int a = std::clamp(x, y, z);\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(
                ["git", "commit", "-m", "bad"],
                cwd=root,
                check=True,
                capture_output=True,
            )
            errors, _ = run_checks(root)
            self.assertTrue(any("std::clamp" in error for error in errors), errors)


if __name__ == "__main__":
    unittest.main()
