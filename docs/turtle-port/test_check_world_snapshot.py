"""Focused cases for the Turtle world snapshot check."""

from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import tempfile
import unittest

from check_world_snapshot import parse_migration_ledger, read_world_migrations, report_migrations


FIRST = "20261211000000"
SECOND = "20261212000000"
THIRD = "20261213000000"


class SnapshotTests(unittest.TestCase):
    def test_reads_only_migration_inserts(self):
        sql = (
            "INSERT INTO `other` VALUES ('20261214000000');\n"
            f"INSERT INTO `migrations` VALUES ('{FIRST}'),\n"
            f"('{SECOND}');\n"
            f"INSERT IGNORE INTO migrations (id) VALUES ('{THIRD}');\n"
        )
        self.assertEqual(parse_migration_ledger(io.StringIO(sql)), {FIRST, SECOND, THIRD})

    def test_rejects_missing_or_malformed_ledger(self):
        for sql in (
            "",
            f"INSERT INTO `migrations` VALUES ('{FIRST}')",
            "INSERT INTO `migrations` VALUES ('invalid');",
            f"INSERT INTO `migrations` VALUES ('{FIRST}'),('{FIRST}');",
        ):
            with self.subTest(sql=sql), self.assertRaises(ValueError):
                parse_migration_ledger(io.StringIO(sql))

    def test_reads_marker_like_the_dump_builder(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / f"{FIRST}_world.sql").write_text("-- regular", encoding="utf-8")
            (root / f"{SECOND}_world.sql").write_text("-- turtle-dump: on top", encoding="utf-8")
            (root / f"{THIRD}_characters.sql").write_text("-- turtle-dump: on top", encoding="utf-8")
            self.assertEqual(read_world_migrations(root), {FIRST: False, SECOND: True})

    def test_pending_migrations_are_normal(self):
        out = io.StringIO()
        with redirect_stdout(out):
            status = report_migrations({FIRST}, {FIRST: False, SECOND: False, THIRD: True})
        self.assertEqual(status, 0)
        self.assertIn("Pending world migrations: 2 (1 on top)", out.getvalue())
        self.assertIn(f"{THIRD}_world.sql (on top)", out.getvalue())

    def test_rejects_on_top_migration_registered_in_dump(self):
        errors = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(errors):
            status = report_migrations({FIRST}, {FIRST: True})
        self.assertEqual(status, 1)
        self.assertIn(f"already registered: {FIRST}_world.sql", errors.getvalue())


if __name__ == "__main__":
    unittest.main()

