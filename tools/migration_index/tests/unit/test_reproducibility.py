"""Reproducibility, CI workflow static contract and benchmark smoke tests.

The fixture build runs only against a disposable non-Git temp directory carrying
the ``.migration-index-fixture`` marker. It never reads or mutates the real
``sql/migrations`` corpus (and never scans any excluded directory).
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import unittest


TOOL_ROOT = Path(__file__).resolve().parents[2]
TESTS_DIR = TOOL_ROOT / "tests"
REPO_ROOT = TOOL_ROOT.parents[1]
for _path in (str(TOOL_ROOT), str(TESTS_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from migration_index.config import Config  # noqa: E402
from migration_index.util import ConfigError  # noqa: E402


_FIXTURE_INNER_SQL = (
    "CREATE TABLE IF NOT EXISTS `fixture_world_items` (\n"
    "  `id` INT UNSIGNED NOT NULL,\n"
    "  `name` VARCHAR(32) NOT NULL DEFAULT '',\n"
    "  PRIMARY KEY (`id`)\n"
    ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;\n"
    "INSERT INTO `fixture_world_items` (`id`, `name`) VALUES (1, 'alpha');\n"
    "UPDATE `fixture_world_items` SET `name` = 'beta' WHERE `id` = 1;\n"
)


def _canonical_artifacts(generated_dir: Path) -> dict[str, bytes]:
    """Return canonical JSON/JSONL artifacts excluding disposable indexes."""
    result: dict[str, bytes] = {}
    if not generated_dir.is_dir():
        return result
    for entry in sorted(generated_dir.iterdir(), key=lambda p: p.name):
        if not entry.is_file():
            continue
        name = entry.name
        if name.startswith(".") or name.endswith(".tmp"):
            continue
        if not (name.endswith(".json") or name.endswith(".jsonl")):
            continue
        result[name] = entry.read_bytes()
    return result


class ReproducibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import support  # lazy shared fixture helper

        cls.repo = support.FixtureRepo(schema=True)
        cls.root = cls.repo.root
        cls.repo.write_migration(
            "20260101000001",
            "world",
            inner_sql=_FIXTURE_INNER_SQL,
        )
        cls.cfg = cls.repo.config()
        from migration_index.storage import build_index  # lazy integration import

        cls.first_result = build_index(cls.cfg)
        cls.first_artifacts = _canonical_artifacts(cls.cfg.generated_dir)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.repo.close()

    def test_deterministic_build_hashes_and_counts(self) -> None:
        from migration_index.storage import build_index

        self.assertTrue(self.first_artifacts, "fixture build produced no canonical artifacts")
        self.assertIn("manifest.json", self.first_artifacts)
        self.assertIn("migrations.jsonl", self.first_artifacts)
        self.assertIn("operations.jsonl", self.first_artifacts)

        manifest = json.loads(self.first_artifacts["manifest.json"].decode("utf-8"))
        self.assertEqual(manifest.get("schema_version"), 1)
        self.assertEqual(manifest.get("counts", {}).get("files"), 2)
        self.assertEqual(manifest.get("corpus_digest", ""), self._cached_corpus_digest())

        second_result = build_index(self.cfg)
        second_artifacts = _canonical_artifacts(self.cfg.generated_dir)
        self.assertEqual(sorted(self.first_artifacts), sorted(second_artifacts))
        for name in sorted(self.first_artifacts):
            self.assertEqual(
                self.first_artifacts[name],
                second_artifacts[name],
                f"canonical artifact changed between deterministic builds: {name}",
            )
        self.assertEqual(self.first_result, second_result)

    def _cached_corpus_digest(self) -> str:
        from migration_index.discovery import discover

        return discover(self.cfg).corpus_digest()

    def test_canonical_artifacts_have_no_absolute_paths_or_wall_clock_timestamps(self) -> None:
        root_forms = {
            str(self.root),
            self.root.as_posix(),
            str(self.root.resolve()),
            self.root.resolve().as_posix(),
        }
        hostname = socket.gethostname()
        timestamp_patterns = [
            re.compile(r"\b20\d{2}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}"),
            re.compile(r"\b20\d{2}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z\b"),
        ]
        for name, raw in sorted(self.first_artifacts.items()):
            text = raw.decode("utf-8")
            for form in root_forms:
                if form:
                    self.assertNotIn(form, text, f"absolute repo path leaked into {name}")
            for pattern in timestamp_patterns:
                self.assertIsNone(
                    pattern.search(text), f"wall-clock timestamp pattern leaked into {name}"
                )
            if hostname and len(hostname) >= 4:
                self.assertNotIn(hostname, text, f"host name leaked into {name}")

    def test_schema_json_files_parse_valid(self) -> None:
        schemas_dir = TOOL_ROOT / "schemas"
        schema_files = sorted(schemas_dir.glob("*.json"))
        self.assertTrue(schema_files, "no schema JSON files found")
        for path in schema_files:
            with self.subTest(schema=path.name):
                data = json.loads(path.read_text(encoding="utf-8"))
                self.assertIsInstance(data, dict)
                self.assertTrue(data, f"empty schema object: {path.name}")
                self.assertIn("$schema", data)
                self.assertIn("type", data)
        for required in ("manifest.schema.json", "coverage.schema.json", "operation.schema.json"):
            self.assertTrue((schemas_dir / required).is_file(), f"missing {required}")

    def test_fixture_mode_refused_in_git_checkout(self) -> None:
        with tempfile.TemporaryDirectory(prefix="mi-git-refuse-") as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            (root / ".migration-index-fixture").write_text("fixture\n", encoding="utf-8")
            (root / "tools" / "migration_index").mkdir(parents=True)
            (root / "tools" / "migration_index" / "config.toml").write_text(
                "[paths]\nmigrations_rel = \"sql/migrations\"\n\n[safety]\nfixture_mode = true\n",
                encoding="utf-8",
            )
            with self.assertRaises(ConfigError):
                Config(repo_root=root, fixture_mode=True)
            from migration_index.config import load_config

            with self.assertRaises(ConfigError):
                load_config(
                    repo_root=root,
                    config_path=root / "tools" / "migration_index" / "config.toml",
                )

        with tempfile.TemporaryDirectory(prefix="mi-marker-refuse-") as tmp:
            root = Path(tmp)
            with self.assertRaises(ConfigError):
                Config(repo_root=root, fixture_mode=True)

    def test_workflow_yaml_static_contract(self) -> None:
        workflow = REPO_ROOT / ".github" / "workflows" / "migration-index.yml"
        self.assertTrue(workflow.is_file(), "migration-index workflow is missing")
        text = workflow.read_text(encoding="utf-8")
        for required in (
            "name: Migration Index",
            "pull_request:",
            "push:",
            "permissions:",
            "contents: read",
            "sql/migrations/**",
            "tools/migration_index/**",
            ".github/workflows/migration-index.yml",
            "retention-days: 14",
            "if-no-files-found: ignore",
            "GITHUB_STEP_SUMMARY",
            "mariadb",
            "mariadb-disposable",
            "mi_verify_",
            "disposable = true",
            "docs verify",
        ):
            self.assertIn(required, text)
        self.assertNotIn("old_migrations", text)
        self.assertNotIn(":latest", text)
        self.assertNotRegex(
            text, r"(?i)\bgit\s+commit\b|\bgit\s+push\b", "workflow must not commit or push"
        )
        # Every `uses:` action reference must be pinned to a version tag.
        uses = re.findall(r"^\s*-?\s*uses:\s*(\S+)", text, flags=re.MULTILINE)
        self.assertTrue(uses, "workflow has no actions")
        for action in uses:
            self.assertRegex(
                action,
                r"^actions/(checkout|upload-artifact)@v\d+$",
                f"action is not pinned consistently: {action}",
            )
        for forbidden_upload in (
            "operations.jsonl",
            "index.sqlite",
            "findings.jsonl",
            "overrides.jsonl",
            "consolidation_candidates.jsonl",
        ):
            upload_section = text.split("Upload migration index artifacts", 1)[-1]
            self.assertNotIn(forbidden_upload, upload_section)
        self.assertIn("docs verify", text)
        self.assertIn("docs/database/migration-index/catalogue", text)
        self.assertIn("branches:", text)
        self.assertIn("main", text)

    def test_benchmark_help_exits_zero(self) -> None:
        benchmark = TOOL_ROOT / "benchmark.py"
        completed = subprocess.run(
            [sys.executable, "-B", str(benchmark), "--help"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("--repo-root", completed.stdout)
        self.assertIn("--config", completed.stdout)
        self.assertIn("--json", completed.stdout)


if __name__ == "__main__":
    unittest.main()
