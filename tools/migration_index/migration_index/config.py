"""Configuration loading and safety validation.

The default repository configuration lives in
``tools/migration_index/config.toml``. ``fixture_mode`` is ONLY honored for a
disposable fixture repository that has no ``.git`` directory and contains the
marker file ``.migration-index-fixture``; it cannot be enabled in the real
checkout to bypass verification or eligibility rules.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import os
import re
import tomllib
from typing import Any

from . import CONFIG_VERSION
from .util import ConfigError, canonical_json, sha256_text


def _default_repo_root() -> Path:
    # tools/migration_index/migration_index/config.py -> core root
    return Path(__file__).resolve().parents[3]


@dataclass
class Config:
    repo_root: Path
    migrations_rel: str = "sql/migrations"
    generated_rel: str = "tools/migration_index/generated"
    history_rel: str = "tools/migration_index/maintenance_history"
    state_rel: str = "tools/migration_index/state"
    schemas_rel: str = "tools/migration_index/schemas"
    eligibility_rel: str = "tools/migration_index/eligibility.json"
    suppressions_rel: str = "tools/migration_index/suppressions.json"
    schema_catalog_rel: str = "tools/migration_index/generated/schema_catalog.json"
    world_schema_archive_glob: str = "sql/turtle/world_full_*.7z"
    baseline_schema_files: dict[str, str] = field(
        default_factory=lambda: {
            "characters": "sql/characters.sql",
            "logon": "sql/logon.sql",
            "logs": "sql/logs.sql",
        }
    )
    max_insert_rows: int = 256
    max_in_values: int = 256
    max_display_rows: int = 100
    fixture_mode: bool = False
    config_path: Path | None = None
    config_fingerprint: str = ""
    warnings: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.repo_root = Path(self.repo_root).resolve()
        self._validate_paths()
        if self.fixture_mode:
            self._validate_fixture_mode()
        self.config_fingerprint = sha256_text(canonical_json(self.canonical_dict()))

    def _validate_rel_path(self, name: str, value: Any, *, allow_glob: bool = False) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ConfigError(f"config path {name} must be a non-empty relative path")
        text = value.strip().replace("\\", "/")
        if text.startswith("/") or re.match(r"^[A-Za-z]:", text):
            raise ConfigError(f"config path {name} must be repository-relative, got {value!r}")
        parts = text.split("/")
        if any(part in ("", ".", "..") for part in parts):
            raise ConfigError(f"config path {name} contains empty/./.. segments: {value!r}")
        if any(part.lower() in ("old_migrations", "migrations_old", "archive", "archives") for part in parts):
            raise ConfigError(f"config path {name} targets an excluded directory: {value!r}")
        if not allow_glob and any(ch in text for ch in "*?["):
            raise ConfigError(f"config path {name} must not contain glob characters: {value!r}")
        target = (self.repo_root / text).resolve(strict=False)
        try:
            target.relative_to(self.repo_root)
        except ValueError as exc:
            raise ConfigError(f"config path {name} escapes repository root: {value!r}") from exc
        return text

    def _validate_paths(self) -> None:
        for name in (
            "migrations_rel",
            "generated_rel",
            "history_rel",
            "state_rel",
            "schemas_rel",
            "eligibility_rel",
            "suppressions_rel",
            "schema_catalog_rel",
        ):
            value = getattr(self, name)
            normalized = self._validate_rel_path(name, value)
            setattr(self, name, normalized)
        migrations = self.migrations_rel.rstrip("/")
        for name in (
            "generated_rel",
            "history_rel",
            "state_rel",
            "schemas_rel",
            "eligibility_rel",
            "suppressions_rel",
            "schema_catalog_rel",
        ):
            other = getattr(self, name).rstrip("/")
            if other == migrations or other.startswith(migrations + "/"):
                raise ConfigError(
                    f"tooling path {name} must stay outside the active migrations root {migrations!r}"
                )
        glob_value = self.world_schema_archive_glob
        if isinstance(glob_value, str) and not glob_value.strip():
            # An explicit empty archive glob disables optional world baseline
            # extraction (used by fixture/unit configurations).
            self.world_schema_archive_glob = ""
        else:
            self.world_schema_archive_glob = self._validate_rel_path(
                "world_schema_archive_glob", glob_value, allow_glob=True
            )
        if not isinstance(self.baseline_schema_files, dict):
            raise ConfigError("baseline_schema_files must be a mapping")
        cleaned: dict[str, str] = {}
        for db, rel in self.baseline_schema_files.items():
            cleaned[str(db)] = self._validate_rel_path(
                f"baseline_schema_files.{db}", rel, allow_glob=False
            )
        self.baseline_schema_files = cleaned

    def _validate_fixture_mode(self) -> None:
        # Reject when repo_root or any ancestor is a Git worktree/checkout.
        for ancestor in [self.repo_root, *self.repo_root.parents]:
            if (ancestor / ".git").exists():
                raise ConfigError(
                    "fixture_mode cannot be enabled inside a Git checkout/worktree; "
                    "use a disposable directory outside any Git ancestry"
                )
        marker = self.repo_root / ".migration-index-fixture"
        if not marker.is_file():
            raise ConfigError(
                "fixture_mode requires the marker file .migration-index-fixture in a non-Git directory"
            )

    def canonical_dict(self) -> dict[str, Any]:
        """Config fields that participate in fingerprints (no absolute paths)."""
        return {
            "config_version": CONFIG_VERSION,
            "migrations_rel": self.migrations_rel,
            "generated_rel": self.generated_rel,
            "history_rel": self.history_rel,
            "state_rel": self.state_rel,
            "schemas_rel": self.schemas_rel,
            "eligibility_rel": self.eligibility_rel,
            "suppressions_rel": self.suppressions_rel,
            "schema_catalog_rel": self.schema_catalog_rel,
            "world_schema_archive_glob": self.world_schema_archive_glob,
            "baseline_schema_files": self.baseline_schema_files,
            "max_insert_rows": self.max_insert_rows,
            "max_in_values": self.max_in_values,
            "fixture_mode": self.fixture_mode,
        }

    @property
    def migrations_dir(self) -> Path:
        return self.repo_root / self.migrations_rel

    @property
    def generated_dir(self) -> Path:
        return self.repo_root / self.generated_rel

    @property
    def history_dir(self) -> Path:
        return self.repo_root / self.history_rel

    @property
    def state_dir(self) -> Path:
        return self.repo_root / self.state_rel

    @property
    def schemas_dir(self) -> Path:
        return self.repo_root / self.schemas_rel

    @property
    def eligibility_path(self) -> Path:
        return self.repo_root / self.eligibility_rel

    @property
    def suppressions_path(self) -> Path:
        return self.repo_root / self.suppressions_rel

    @property
    def schema_catalog_path(self) -> Path:
        return self.repo_root / self.schema_catalog_rel

    def ensure_runtime_dirs(self) -> None:
        for path in (self.generated_dir, self.history_dir, self.state_dir):
            path.mkdir(parents=True, exist_ok=True)


def _read_toml(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as handle:
            return tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"cannot read config {path}: {exc}") from exc


def load_config(repo_root: str | Path | None = None, config_path: str | Path | None = None) -> Config:
    root = Path(repo_root).resolve() if repo_root is not None else _default_repo_root()
    if config_path is None:
        env_path = os.environ.get("MIGRATION_INDEX_CONFIG")
        if env_path:
            config_path = env_path
        else:
            candidate = Path(__file__).resolve().parents[1] / "config.toml"
            if root != _default_repo_root().resolve():
                candidate = root / "tools/migration_index/config.toml"
            config_path = candidate
    path = Path(config_path).resolve() if config_path else None
    data: dict[str, Any] = {}
    if path and path.is_file():
        data = _read_toml(path)
    elif config_path is not None:
        raise ConfigError(f"config file not found: {path}")

    paths = data.get("paths", {}) if isinstance(data.get("paths", {}), dict) else {}
    parser = data.get("parser", {}) if isinstance(data.get("parser", {}), dict) else {}
    safety = data.get("safety", {}) if isinstance(data.get("safety", {}), dict) else {}
    schema = data.get("schema", {}) if isinstance(data.get("schema", {}), dict) else {}
    kwargs: dict[str, Any] = {"repo_root": root, "config_path": path}
    mapping = {
        "migrations_rel": paths.get("migrations_rel"),
        "generated_rel": paths.get("generated_rel"),
        "history_rel": paths.get("history_rel"),
        "state_rel": paths.get("state_rel"),
        "schemas_rel": paths.get("schemas_rel"),
        "eligibility_rel": paths.get("eligibility_rel"),
        "suppressions_rel": paths.get("suppressions_rel"),
        "schema_catalog_rel": paths.get("schema_catalog_rel"),
        "world_schema_archive_glob": schema.get("world_schema_archive_glob"),
        "baseline_schema_files": schema.get("baseline_schema_files"),
        "max_insert_rows": parser.get("max_insert_rows"),
        "max_in_values": parser.get("max_in_values"),
        "max_display_rows": parser.get("max_display_rows"),
        "fixture_mode": safety.get("fixture_mode"),
    }
    for key, value in mapping.items():
        if value is not None:
            if key in ("max_insert_rows", "max_in_values", "max_display_rows"):
                if not isinstance(value, int) or value < 1:
                    raise ConfigError(f"{key} must be a positive integer")
            if key == "baseline_schema_files" and not isinstance(value, dict):
                raise ConfigError("baseline_schema_files must be a table/mapping")
            if key == "fixture_mode" and not isinstance(value, bool):
                raise ConfigError("fixture_mode must be a boolean")
            kwargs[key] = value
    return Config(**kwargs)
