"""Shared test helpers for the migration_index test suite.

Everything in this module is standard-library only and operates on disposable
fixture repositories under ``tempfile.TemporaryDirectory`` (or, for a few
explicitly read-only regression tests, reads the real active migration root
without ever touching excluded directories such as ``old_migrations``).

Synthetic fixture repositories always carry the ``.migration-index-fixture``
marker so ``fixture_mode = true`` is legal.  No helper here writes to the real
checkout's SQL trees.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from dataclasses import dataclass, field
import hashlib
import importlib
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Iterable, Iterator

TESTS_DIR = Path(__file__).resolve().parent
TOOL_ROOT = TESTS_DIR.parent
REAL_REPO_ROOT = TOOL_ROOT.parents[1]
MI_PY = TOOL_ROOT / "mi.py"
FIXTURES_DIR = TESTS_DIR / "fixtures"
SCHEMA_SETUP_ID = "20200101000000"
SCHEMA_SETUP_FILENAME = f"{SCHEMA_SETUP_ID}_world.sql"

if str(TOOL_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOL_ROOT))

_REQUIRED_STDLIB_MODULES = frozenset(
    {"importlib", "importlib.util", "os", "pathlib", "shutil", "subprocess", "sys", "tempfile", "time"}
)
_OPTIONAL_MODULE_CACHE: dict[str, bool] = {}


def ensure_tool_path() -> Path:
    if str(TOOL_ROOT) not in sys.path:
        sys.path.insert(0, str(TOOL_ROOT))
    return TOOL_ROOT


def module_available(dotted: str) -> bool:
    """Return True when a migration_index submodule can be imported.

    Missing optional modules (still being written by other agents in parallel)
    are detected without creating files or stubs.
    """
    ensure_tool_path()
    if dotted in _OPTIONAL_MODULE_CACHE:
        return _OPTIONAL_MODULE_CACHE[dotted]
    try:
        available = dotted in sys.modules or importlib.util.find_spec(dotted) is not None
    except (ImportError, AttributeError, ValueError):
        available = False
    _OPTIONAL_MODULE_CACHE[dotted] = available
    return available


def import_module(dotted: str) -> Any:
    ensure_tool_path()
    return importlib.import_module(dotted)


def require_modules(*dotted_names: str) -> bool:
    """True when all named migration_index modules are present."""
    return all(module_available(name) for name in dotted_names)


def lazy_import(dotted: str) -> Any:
    ensure_tool_path()
    return importlib.import_module(dotted)


def cli_modules_available() -> bool:
    return module_available("migration_index.cli") and module_available("migration_index.storage")


def pipeline_modules_available() -> bool:
    return all(
        module_available(f"migration_index.{name}")
        for name in ("cli", "storage", "parser", "schema", "lineage", "dependencies", "conflicts")
    )


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalize_newlines(text: str, newline: str = "\n") -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if newline == "\n":
        return text
    return text.replace("\n", newline)


# ---------------------------------------------------------------------------
# Migration SQL wrapper generators
# ---------------------------------------------------------------------------


def _banner(migration_id: str, database: str, newline: str, banner: bool) -> str:
    if not banner:
        return ""
    return f"-- Synthetic test fixture migration {migration_id} ({database}); not real content.{newline}"


def legacy_wrapper(
    inner_sql: str,
    migration_id: str,
    database: str = "world",
    *,
    newline: str = "\n",
    bom: bool = False,
    banner: bool = True,
    end_comment: bool = True,
) -> str:
    """Build the legacy ``DECLARE v`` guarded stored-procedure wrapper."""
    inner = normalize_newlines(inner_sql, newline).strip("\r\n")
    lines = [
        _banner(migration_id, database, newline, banner) + f"DROP PROCEDURE IF EXISTS add_migration;{newline}"
        f"DELIMITER ??{newline}"
        f"CREATE PROCEDURE `add_migration`(){newline}"
        f"BEGIN{newline}"
        f"DECLARE v INT DEFAULT 1;{newline}"
        f"SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='{migration_id}');{newline}"
        f"IF v = 0 THEN{newline}"
        f"INSERT INTO `migrations` VALUES ('{migration_id}');{newline}"
        f"-- Add your query below.{newline}"
        f"{newline}"
        f"{inner}{newline}"
        f"{newline}"
    ]
    if end_comment:
        lines.append(f"-- End of migration.{newline}")
    lines.append(
        f"END IF;{newline}"
        f"END??{newline}"
        f"DELIMITER ;{newline}"
        f"CALL add_migration();{newline}"
        f"DROP PROCEDURE IF EXISTS add_migration;{newline}"
    )
    text = "".join(lines)
    return ("\ufeff" + text) if bom else text


def if_not_exists_wrapper(
    inner_sql: str,
    migration_id: str,
    database: str = "world",
    *,
    newline: str = "\n",
    bom: bool = False,
    banner: bool = True,
    ledger_after_inner: bool = True,
) -> str:
    """Build the ``IF NOT EXISTS`` guarded stored-procedure wrapper."""
    inner = normalize_newlines(inner_sql, newline).strip("\r\n")
    ledger = f"INSERT INTO `migrations` (`id`) VALUES ('{migration_id}');{newline}"
    body = ""
    if ledger_after_inner:
        body = f"{inner}{newline}{newline}{ledger}"
    else:
        body = f"{ledger}{newline}{inner}{newline}"
    text = (
        _banner(migration_id, database, newline, banner)
        + f"DROP PROCEDURE IF EXISTS add_migration;{newline}"
        f"DELIMITER ??{newline}"
        f"CREATE PROCEDURE `add_migration`(){newline}"
        f"BEGIN{newline}"
        f"IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '{migration_id}') THEN{newline}"
        f"{newline}"
        f"{body}"
        f"END IF;{newline}"
        f"END??{newline}"
        f"DELIMITER ;{newline}"
        f"CALL add_migration();{newline}"
        f"DROP PROCEDURE IF EXISTS add_migration;{newline}"
    )
    return ("\ufeff" + text) if bom else text


def migration_sql(
    inner_sql: str,
    migration_id: str,
    database: str = "world",
    *,
    guard: str = "legacy",
    newline: str = "\n",
    bom: bool = False,
    banner: bool = True,
) -> str:
    if guard == "legacy":
        return legacy_wrapper(inner_sql, migration_id, database, newline=newline, bom=bom, banner=banner)
    if guard == "if_not_exists":
        return if_not_exists_wrapper(inner_sql, migration_id, database, newline=newline, bom=bom, banner=banner)
    raise ValueError(f"unknown guard form: {guard!r}")


def migration_bytes(
    inner_sql: str,
    migration_id: str,
    database: str = "world",
    *,
    guard: str = "legacy",
    newline: str = "\n",
    bom: bool = False,
    banner: bool = True,
) -> bytes:
    return migration_sql(
        inner_sql,
        migration_id,
        database,
        guard=guard,
        newline=newline,
        bom=bom,
        banner=banner,
    ).encode("utf-8")


# ---------------------------------------------------------------------------
# Fixture repositories
# ---------------------------------------------------------------------------


def _real_config_template() -> str:
    config_path = TOOL_ROOT / "config.toml"
    if config_path.is_file():
        return config_path.read_text(encoding="utf-8")
    return (
        '[paths]\n'
        'migrations_rel = "sql/migrations"\n'
        'generated_rel = "tools/migration_index/generated"\n'
        'history_rel = "tools/migration_index/maintenance_history"\n'
        'state_rel = "tools/migration_index/state"\n'
        'schemas_rel = "tools/migration_index/schemas"\n'
        'eligibility_rel = "tools/migration_index/eligibility.json"\n'
        'suppressions_rel = "tools/migration_index/suppressions.json"\n'
        'schema_catalog_rel = "tools/migration_index/generated/schema_catalog.json"\n'
        '\n'
        '[schema]\n'
        'world_schema_archive_glob = "sql/turtle/world_full_*.7z"\n'
        '\n'
        '[schema.baseline_schema_files]\n'
        'characters = "sql/characters.sql"\n'
        'logon = "sql/logon.sql"\n'
        'logs = "sql/logs.sql"\n'
        '\n'
        '[parser]\n'
        'max_insert_rows = 256\n'
        'max_in_values = 256\n'
        'max_display_rows = 100\n'
        '\n'
        '[safety]\n'
        'fixture_mode = false\n'
    )


def _fixture_config_text() -> str:
    text = _real_config_template()
    if "fixture_mode" in text:
        text = text.replace("fixture_mode = false", "fixture_mode = true")
        text = text.replace("fixture_mode = true", "fixture_mode = true")
    else:
        text += "\n[safety]\nfixture_mode = true\n"
    if "fixture_mode = true" not in text:
        text += "\n[safety]\nfixture_mode = true\n"
    return normalize_newlines(text, "\n")


class FixtureRepo:
    """A disposable synthetic repository rooted in a TemporaryDirectory."""

    def __init__(
        self,
        fixture: str | None = None,
        *,
        schema: bool = True,
        guard: str = "legacy",
        newline: str = "\n",
        create_dirs: bool = True,
    ) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="migration-index-fixture-")
        self.root = Path(self._tmp.name).resolve()
        self.guard = guard
        self.newline = newline
        (self.root / ".migration-index-fixture").write_text(
            "synthetic disposable test fixture\n", encoding="utf-8"
        )
        config_path = self.root / "tools" / "migration_index" / "config.toml"
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(_fixture_config_text(), encoding="utf-8", newline="\n")
        self.config_path = config_path
        if create_dirs:
            (self.root / "sql" / "migrations").mkdir(parents=True, exist_ok=True)
            (self.root / "tools" / "migration_index" / "schemas").mkdir(parents=True, exist_ok=True)
        if schema:
            self.write_schema_setup()
        if fixture:
            self.copy_fixture(fixture)

    # -- lifecycle ---------------------------------------------------------
    def __enter__(self) -> "FixtureRepo":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def close(self) -> None:
        self._tmp.cleanup()

    # -- paths -------------------------------------------------------------
    @property
    def migrations_dir(self) -> Path:
        return self.root / "sql" / "migrations"

    @property
    def generated_dir(self) -> Path:
        return self.root / "tools" / "migration_index" / "generated"

    @property
    def state_dir(self) -> Path:
        return self.root / "tools" / "migration_index" / "state"

    @property
    def history_dir(self) -> Path:
        return self.root / "tools" / "migration_index" / "maintenance_history"

    @property
    def eligibility_path(self) -> Path:
        return self.root / "tools" / "migration_index" / "eligibility.json"

    @property
    def suppressions_path(self) -> Path:
        return self.root / "tools" / "migration_index" / "suppressions.json"

    def config(self) -> Any:
        ensure_tool_path()
        from migration_index.config import load_config

        return load_config(self.root, self.config_path)

    # -- writes (fixture temp only) ---------------------------------------
    def _safe_target(self, relpath: str) -> Path:
        rel = str(relpath).replace("\\", "/")
        if not rel or rel.startswith("/") or (len(rel) > 1 and rel[1] == ":"):
            raise ValueError(f"fixture helper only writes relative paths: {relpath!r}")
        target = (self.root / rel).resolve(strict=False)
        try:
            target.relative_to(self.root)
        except ValueError as exc:
            raise ValueError(f"fixture path escapes temp repo: {relpath!r}") from exc
        return target

    def write_file(self, relpath: str, data: str | bytes, *, newline: str = "\n") -> Path:
        target = self._safe_target(relpath)
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, bytes):
            target.write_bytes(data)
        else:
            with target.open("w", encoding="utf-8", newline=newline) as handle:
                handle.write(data)
        return target

    def write_bytes(self, relpath: str, data: bytes) -> Path:
        return self.write_file(relpath, data)

    def write_active_file(self, filename: str, data: str | bytes) -> Path:
        if "/" in filename or "\\" in filename or ".." in filename:
            raise ValueError("active migration fixtures must use a direct filename")
        return self.write_file(f"sql/migrations/{filename}", data)

    def write_migration(
        self,
        native_id: str,
        database: str = "world",
        inner_sql: str = "",
        *,
        guard: str | None = None,
        newline: str | None = None,
        bom: bool = False,
        banner: bool = True,
        filename: str | None = None,
        raw: str | bytes | None = None,
    ) -> Path:
        name = filename or f"{native_id}_{database}.sql"
        if raw is not None:
            data = raw.encode("utf-8") if isinstance(raw, str) else raw
        else:
            data = migration_bytes(
                inner_sql,
                native_id,
                database,
                guard=guard or self.guard,
                newline=newline or self.newline,
                bom=bom,
                banner=banner,
            )
        return self.write_active_file(name, data)

    def write_schema_setup(self, guard: str | None = None) -> Path:
        world_schema = (FIXTURES_DIR / "schemas" / "world_schema.sql").read_text(encoding="utf-8")
        for name in ("characters", "logon", "logs"):
            source = FIXTURES_DIR / "schemas" / f"{name}.sql"
            dest = self._safe_target(f"sql/{name}.sql")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(source.read_bytes())
        return self.write_migration(
            SCHEMA_SETUP_ID,
            "world",
            world_schema,
            guard=guard or self.guard,
            newline=self.newline,
            banner=True,
        )

    def copy_fixture(self, relname: str) -> list[Path]:
        source_dir = FIXTURES_DIR / relname
        if not source_dir.is_dir():
            raise FileNotFoundError(f"fixture directory missing: {source_dir}")
        copied: list[Path] = []
        for source in sorted(source_dir.iterdir(), key=lambda p: p.name):
            if not source.is_file() or source.suffix != ".sql":
                continue
            dest = self.migrations_dir / source.name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, dest)
            copied.append(dest)
        return copied

    def active_sql_paths(self) -> list[Path]:
        return sorted((p for p in self.migrations_dir.iterdir() if p.is_file()), key=lambda p: p.name)

    def snapshot_migration_bytes(self) -> dict[str, bytes]:
        return {p.name: p.read_bytes() for p in self.active_sql_paths()}

    # -- eligibility / profiles -------------------------------------------
    def write_eligibility(
        self,
        relpaths: Iterable[str] | None = None,
        *,
        status: str = "unreleased-confirmed",
        expires: str | None = "2099-01-01",
        assessed_at: str = "2026-01-01",
    ) -> Path:
        if relpaths is None:
            relpaths = [f"sql/migrations/{p.name}" for p in self.active_sql_paths()]
        entries: dict[str, Any] = {}
        for relpath in relpaths:
            path = self._safe_target(relpath)
            filename = Path(relpath).name
            stem = filename[: -len(".sql")] if filename.endswith(".sql") else filename
            if "_" in stem:
                native_id, database = stem.rsplit("_", 1)
            else:
                native_id, database = stem, "world"
            entry: dict[str, Any] = {
                "native_id": native_id,
                "database": database,
                "sha256": sha256_file(path),
                "status": status,
                "evidence": "synthetic fixture owner attestation for testing only",
                "owner_attestation": {
                    "actor": "fixture-owner",
                    "date": "2026-01-01",
                    "statement": "Synthetic fixture file may be consolidated during tests.",
                },
                "supported_deployment_scope": "solo-gm-realm",
                "upgrade_compatibility": {
                    "checked": True,
                    "starting_points": ["fresh-install"],
                    "contains_id": False,
                    "placement_dependencies": "no supported starting point depends on original placement",
                },
                "assessed_at": assessed_at,
            }
            if expires:
                entry["expires"] = expires
            entries[relpath] = entry
        manifest = {"schema_version": 1, "migrations": entries}
        import json

        self.eligibility_path.parent.mkdir(parents=True, exist_ok=True)
        self.eligibility_path.write_text(
            json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        return self.eligibility_path

    def write_fixture_profile(self, name: str = "fixture_profile.json") -> Path:
        target = self._safe_target(f"tools/migration_index/{name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        import json

        target.write_text(
            json.dumps({"kind": "fixture", "disposable": True}, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        return target

    def write_expected_differences(self, differences: Any, name: str = "expected_differences.json") -> Path:
        target = self._safe_target(f"tools/migration_index/{name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        import json

        target.write_text(
            json.dumps(differences, sort_keys=True, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        return target


def create_fixture_repo(fixture: str | None = None, **kwargs: Any) -> FixtureRepo:
    return FixtureRepo(fixture, **kwargs)


def build_repo(fixture: str | None = None, **kwargs: Any) -> FixtureRepo:
    """Create a disposable fixture repository (alias for FixtureRepo)."""
    return FixtureRepo(fixture, **kwargs)


def copy_fixture(repo: FixtureRepo, relname: str) -> list[Path]:
    """Copy the static ``*.sql`` files of a named golden fixture into a repo."""
    return repo.copy_fixture(relname)


# ---------------------------------------------------------------------------
# CLI invocation
# ---------------------------------------------------------------------------


def _cli_env(env: dict[str, str] | None) -> dict[str, str]:
    out = os.environ.copy()
    out["PYTHONDONTWRITEBYTECODE"] = "1"
    existing = out.get("PYTHONPATH", "")
    out["PYTHONPATH"] = str(TOOL_ROOT) + (os.pathsep + existing if existing else "")
    if env:
        for key, value in env.items():
            out[str(key)] = str(value)
    return out


def cli_command(args: Iterable[str], repo_root: Path | None = None) -> list[str]:
    cmd = [sys.executable, "-B", str(MI_PY)]
    if repo_root is not None:
        root = Path(repo_root)
        cmd.extend(
            [
                "--repo-root",
                str(root),
                "--config",
                str(root / "tools" / "migration_index" / "config.toml"),
            ]
        )
    cmd.extend(str(a) for a in args)
    return cmd


def run_cli(
    args: Iterable[str],
    env: dict[str, str] | None = None,
    *,
    repo_root: Path | None = None,
    timeout: float = 180.0,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run the repository launcher with ``-B`` and capture text output."""
    cmd = cli_command(args, repo_root)
    workdir = str(cwd or repo_root or REAL_REPO_ROOT)
    return subprocess.run(
        cmd,
        cwd=workdir,
        env=_cli_env(env),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def run_cli_json(
    repo_root: Path | None,
    args: Iterable[str],
    env: dict[str, str] | None = None,
    *,
    timeout: float = 180.0,
) -> tuple[subprocess.CompletedProcess[str], Any]:
    proc = run_cli(["--json", *args], env=env, repo_root=repo_root, timeout=timeout)
    import json

    data = None
    if proc.stdout.strip():
        try:
            data = json.loads(proc.stdout)
        except json.JSONDecodeError:
            data = None
    return proc, data


def run_module(
    args: Iterable[str],
    repo_root: Path,
    env: dict[str, str] | None = None,
    *,
    timeout: float = 180.0,
) -> subprocess.CompletedProcess[str]:
    cmd = [
        sys.executable,
        "-B",
        "-m",
        "migration_index",
        "--repo-root",
        str(repo_root),
        "--config",
        str(repo_root / "tools" / "migration_index" / "config.toml"),
        *[str(a) for a in args],
    ]
    return subprocess.run(
        cmd,
        cwd=str(repo_root),
        env=_cli_env(env),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


# ---------------------------------------------------------------------------
# JSON traversal helpers (tolerant of envelope key choices)
# ---------------------------------------------------------------------------


def iter_dicts(obj: Any) -> Iterator[dict[str, Any]]:
    if isinstance(obj, dict):
        yield obj
        for value in obj.values():
            yield from iter_dicts(value)
    elif isinstance(obj, list):
        for item in obj:
            yield from iter_dicts(item)


def iter_values(obj: Any) -> Iterator[Any]:
    if isinstance(obj, dict):
        for value in obj.values():
            yield from iter_values(value)
    elif isinstance(obj, list):
        for item in obj:
            yield from iter_values(item)
    else:
        yield obj


def json_contains_scalar(obj: Any, expected: Any) -> bool:
    for value in iter_values(obj):
        if value == expected:
            return True
        if isinstance(value, str) and isinstance(expected, str) and expected in value:
            return True
    return False


def find_dicts(obj: Any, predicate) -> list[dict[str, Any]]:
    return [d for d in iter_dicts(obj) if predicate(d)]


# ---------------------------------------------------------------------------
# Audit monitor for excluded paths / never-opened checks
# ---------------------------------------------------------------------------


_AUDIT_ACTIVE: list["AuditMonitor"] = []
_AUDIT_HOOK_INSTALLED = False


def _install_audit_hook() -> None:
    global _AUDIT_HOOK_INSTALLED
    if _AUDIT_HOOK_INSTALLED:
        return
    _AUDIT_HOOK_INSTALLED = True

    def hook(event: str, args: tuple[Any, ...]) -> None:
        if not _AUDIT_ACTIVE:
            return
        if event in ("open", "os.scandir", "os.listdir", "os.stat", "os.lstat", "os.remove", "os.rename"):
            if not args:
                return
            raw = args[0]
            if isinstance(raw, int):
                return
            try:
                text = os.fsdecode(raw)
            except (TypeError, ValueError):
                return
            for monitor in list(_AUDIT_ACTIVE):
                monitor._record(event, text)

    sys.addaudithook(hook)


class AuditMonitor(AbstractContextManager):
    """Records Python audit events for file opens and directory listings."""

    def __init__(self) -> None:
        self.events: list[tuple[str, str]] = []
        self.opened: list[str] = []
        self.scanned: list[str] = []

    def __enter__(self) -> "AuditMonitor":
        _install_audit_hook()
        _AUDIT_ACTIVE.append(self)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            _AUDIT_ACTIVE.remove(self)
        except ValueError:
            pass

    def _record(self, event: str, path: str) -> None:
        normalized = path.replace("\\", "/")
        try:
            if not os.path.isabs(path):
                normalized = os.path.abspath(path).replace("\\", "/")
            else:
                normalized = os.path.abspath(path).replace("\\", "/")
        except (OSError, ValueError):
            pass
        self.events.append((event, normalized))
        if event == "open":
            self.opened.append(normalized)
        elif event in ("os.scandir", "os.listdir"):
            self.scanned.append(normalized)

    def path_was_opened(self, fragment: str) -> bool:
        needle = fragment.replace("\\", "/").lower()
        return any(needle in path.lower() for path in self.opened)

    def path_was_scanned(self, fragment: str) -> bool:
        needle = fragment.replace("\\", "/").lower()
        return any(needle in path.lower() for path in self.scanned)

    def any_touched(self, fragment: str) -> bool:
        needle = fragment.replace("\\", "/").lower()
        return any(needle in path.lower() for _, path in self.events)


def timing_label(start: float) -> str:
    return f"{time.perf_counter() - start:.3f}s"
