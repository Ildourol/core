"""Shared helpers for integration tests (standard library only)."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest
from typing import Any, Iterable

_INTEGRATION_DIR = Path(__file__).resolve().parent
_TESTS_DIR = _INTEGRATION_DIR.parent
for _p in (_TESTS_DIR, _INTEGRATION_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import support  # noqa: E402

WORKFLOW_MODULES = (
    "cli",
    "storage",
    "parser",
    "schema",
    "lineage",
    "dependencies",
    "conflicts",
    "eligibility",
    "consolidation",
    "editing",
    "history",
    "transaction",
    "rollback",
    "verification",
)


def pipeline_ready() -> bool:
    return support.pipeline_modules_available()


def cli_ready() -> bool:
    return support.cli_modules_available()


def workflow_ready() -> bool:
    return all(support.module_available(f"migration_index.{name}") for name in WORKFLOW_MODULES)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with Path(path).open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError as exc:
                raise AssertionError(f"{path}:{line_number}: invalid JSONL: {exc}") from exc
            if not isinstance(value, dict):
                raise AssertionError(f"{path}:{line_number}: expected JSON object, got {type(value).__name__}")
            rows.append(value)
    return rows


def read_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def numbers_for_keys(obj: Any, key_substring: str) -> list[float]:
    """Find numeric values whose dict key (or an ancestor key) contains ``key_substring``.

    This handles both flat reports (`unresolved_operations: 3`) and sectioned
    reports (`"unresolved": {"total": 3, ...}`), where the section key is the
    meaningful label.
    """
    needle = key_substring.lower()
    out: list[float] = []

    def walk(value: Any, inherited: bool) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                inside = inherited or needle in str(key).lower()
                if isinstance(child, (int, float)) and not isinstance(child, bool) and inside:
                    out.append(child)
                walk(child, inside)
        elif isinstance(value, list):
            for item in value:
                walk(item, inherited)

    walk(obj, False)
    return out


def strings_for_key(obj: Any, key: str) -> list[Any]:
    out: list[Any] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key:
                out.append(v)
            out.extend(strings_for_key(v, key))
    elif isinstance(obj, list):
        for item in obj:
            out.extend(strings_for_key(item, key))
    return out


def select_records(data: Any, *, predicate) -> list[dict[str, Any]]:
    return support.find_dicts(data, predicate)


class IntegrationCase(unittest.TestCase):
    """Base with CLI, artifact and fixture helpers."""

    maxDiff = None

    # -- CLI ---------------------------------------------------------------
    def assertSuccess(self, proc, data: Any, label: str = "") -> None:
        prefix = f"{label}: " if label else ""
        self.assertEqual(
            proc.returncode,
            0,
            f"{prefix}command failed rc={proc.returncode}\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}",
        )
        self.assertIsNotNone(data, f"{prefix}stdout was not JSON:\n{proc.stdout}\nstderr:\n{proc.stderr}")
        self.assertIsInstance(data, dict, f"{prefix}JSON envelope must be an object, got {type(data).__name__}")
        self.assertEqual(data.get("schema_version"), 1, f"{prefix}unexpected envelope: {data!r}")

    def cli_json(self, repo: support.FixtureRepo, *args: Any, env: dict[str, str] | None = None):
        proc, data = support.run_cli_json(repo.root, args, env=env)
        self.assertSuccess(proc, data, " ".join(str(a) for a in args))
        return data

    def cli_fail(
        self,
        repo: support.FixtureRepo,
        *args: Any,
        expected_rc: int | Iterable[int] | None = None,
        env: dict[str, str] | None = None,
    ):
        proc, data = support.run_cli_json(repo.root, args, env=env)
        self.assertNotEqual(
            proc.returncode,
            0,
            f"expected failure for {args!r}, got rc=0 stdout={proc.stdout!r} stderr={proc.stderr!r}",
        )
        if expected_rc is not None:
            if isinstance(expected_rc, int):
                self.assertEqual(
                    proc.returncode,
                    expected_rc,
                    f"unexpected exit code for {args!r}: rc={proc.returncode}\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}",
                )
            else:
                self.assertIn(proc.returncode, tuple(expected_rc))
        return proc, data

    def build(self, repo: support.FixtureRepo, *, env: dict[str, str] | None = None):
        return self.cli_json(repo, "build", env=env)

    # -- artifacts ---------------------------------------------------------
    def manifest(self, repo: support.FixtureRepo) -> dict[str, Any]:
        path = repo.generated_dir / "manifest.json"
        self.assertTrue(path.is_file(), f"manifest missing: {path}")
        data = read_json(path)
        self.assertIsInstance(data, dict)
        return data

    def migrations_rows(self, repo: support.FixtureRepo) -> list[dict[str, Any]]:
        return read_jsonl(repo.generated_dir / "migrations.jsonl")

    def operations_rows(self, repo: support.FixtureRepo) -> list[dict[str, Any]]:
        return read_jsonl(repo.generated_dir / "operations.jsonl")

    def findings_rows(self, repo: support.FixtureRepo) -> list[dict[str, Any]]:
        path = repo.generated_dir / "findings.jsonl"
        return read_jsonl(path) if path.is_file() else []

    def overrides_rows(self, repo: support.FixtureRepo) -> list[dict[str, Any]]:
        path = repo.generated_dir / "overrides.jsonl"
        return read_jsonl(path) if path.is_file() else []

    def lineage_rows(self, repo: support.FixtureRepo) -> list[dict[str, Any]]:
        path = repo.generated_dir / "lineage.jsonl"
        return read_jsonl(path) if path.is_file() else []

    def plan_file(self, repo: support.FixtureRepo, plan_id: str) -> dict[str, Any]:
        path = repo.state_dir / "plans" / f"{plan_id}.json"
        self.assertTrue(path.is_file(), f"plan file missing: {path}")
        return read_json(path)

    def snapshot_tree(self, root: Path) -> dict[str, bytes]:
        out: dict[str, bytes] = {}
        root = Path(root)
        if not root.exists():
            return out
        for path in sorted(root.rglob("*")):
            if path.is_file():
                out[str(path.relative_to(root)).replace("\\", "/")] = path.read_bytes()
        return out

    def migration_file_text(self, repo: support.FixtureRepo, name: str) -> str:
        return (repo.migrations_dir / name).read_text(encoding="utf-8")
