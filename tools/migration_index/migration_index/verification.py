"""Migration verification profiles and evidence (owner A10).

This module implements the MariaDB disposable verification harness and the
fixture-synthetic verification path.  It is deliberately fail-closed:

* only local disposable MariaDB databases whose names start with the
  configured ``mi_verify_`` prefix are ever created or dropped;
* production-like database names and non-local hosts are refused;
* passwords are taken from an environment variable named by the profile and
  are only passed to client subprocesses through ``MYSQL_PWD``; they are never
  placed in command-line arguments, messages, logs or evidence;
* no subprocess is ever started with ``shell=True``;
* fixture profiles are accepted only in a disposable fixture repository
  (``cfg.fixture_mode`` with the marker and no ``.git`` checkout) and their
  evidence is explicitly labelled ``fixture-synthetic`` with
  ``runtime_verified: false``.

Result convention
-----------------
``verify_plan`` and ``verify_active_corpus`` return a result dictionary::

    {"ok": bool, "exit_code": int, "message": str, "errors": [...],
     "warnings": [...], "plan_digest": str | None,
     "evidence": dict | None, "evidence_path": str | None,
     "mismatches": [...]}

Exit codes follow ``model.EXIT_*``: ``0`` ok, ``1`` verification mismatch,
``2`` invalid argument/config/plan, ``3`` stale/missing artifact, ``4``
blocked/refused, ``5`` verification infrastructure unavailable.  Expected
failures are returned in the result dictionary; ``VerificationError`` carries
the same information for callers of lower-level helpers.

The MariaDB runtime path cannot be exercised in the unit tests here because no
MariaDB server/client is present; tests use fake subprocesses and synthetic
observation snapshots.  Runtime evidence is only ever produced after real
preflight connection probing, baseline loading, corpus application and
comparison have all succeeded.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import glob as _glob
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import tomllib
from typing import Any, Callable, Iterable

from . import SCHEMA_VERSION, TOOL_VERSION
from .config import Config
from .util import (
    ConfigError,
    ScopeError,
    atomic_write_text,
    canonical_json,
    read_json,
    sha256_bytes,
    sha256_file,
    sha256_text,
    utc_now_iso,
    validate_active_relpath,
    write_json_atomic,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

PROFILE_KINDS = ("mariadb-disposable", "fixture")
RUNNER_MODES = ("mangosd", "client-emulation")
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
STREAMS = ("world", "characters", "logon", "logs")

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 3306
DEFAULT_DATABASE_PREFIX = "mi_verify"
DEFAULT_CLIENT = "mariadb"
DEFAULT_DUMP_CLIENT = "mariadb-dump"
DEFAULT_RUNNER_MODE = "client-emulation"
DEFAULT_TIMEOUT_SECONDS = 1800

PRODUCTION_DB_NAMES = frozenset(
    {
        "world",
        "characters",
        "logon",
        "logs",
        "mangos",
        "realmd",
        "mangos_verify",
        "characters_db",
        "world_db",
        "logon_db",
        "logs_db",
        "mysql",
        "information_schema",
        "performance_schema",
        "sys",
        "test",
    }
)
_PRODUCTION_TOKENS = frozenset(
    {"world", "characters", "character", "logon", "login", "logs", "mangos", "realmd", "verify_world"}
)

_EXCLUDED_PATH_PARTS = frozenset({"old_migrations", "migrations_old"})
_SAFE_DB_NAME = re.compile(r"^[A-Za-z0-9_]+$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_NATIVE_FILENAME = re.compile(r"^(.+)_(world|characters|logon|logs)\.sql$")
_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_PLAN_KINDS = ("consolidation", "manual-edit", "semantic-change", "rollback")
_MANIFEST_KINDS = ("row_value", "row_only_original", "row_only_candidate")
_MANIFEST_SIDES = ("original", "candidate")

_INLINE_SECRET_KEYS = frozenset(
    {"password", "passwd", "pwd", "pass", "db_password", "mariadb_password", "mysql_password", "secret"}
)
_PASSWORD_ENV_ALIASES = frozenset({"password_env", "password_env_var", "password_variable"})

FIXTURE_DISCLAIMER = (
    "SYNTHETIC FIXTURE VERIFICATION ONLY — no MariaDB server, SQL statement or "
    "runtime database was used; this is not MariaDB runtime evidence."
)
MARIADB_DISCLAIMER = (
    "Disposable MariaDB runtime verification; production databases and the real "
    "migration ledger were never touched."
)

_CLIENT_QUERY_FLAGS = ("--batch", "--skip-column-names")
_CONNECTION_ERROR_PATTERNS = (
    "can't connect",
    "cannot connect",
    "could not connect",
    "connection refused",
    "lost connection",
    "server has gone away",
    "unknown server host",
    "timed out",
    "access denied",
    "is not allowed to connect",
    "error 1045",
    "error 2002",
    "error 2003",
    "error 2005",
    "error 2006",
    "error 2013",
)

# Process indirection so unit tests can supply fakes without touching a
# database.  Real code always uses subprocess with argument lists and no shell.
def _run_process(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(cmd, **kwargs)


def _popen_process(cmd: list[str], **kwargs: Any) -> subprocess.Popen[bytes]:
    return subprocess.Popen(cmd, **kwargs)


class VerificationError(Exception):
    """Expected verification failure carrying a CLI exit code."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        exit_code: int = 2,
        errors: list[str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.exit_code = int(exit_code)
        self.errors = list(errors) if errors is not None else [message]


@dataclass(frozen=True)
class _Issue:
    code: str
    message: str
    exit_code: int


def _result(
    *,
    ok: bool,
    exit_code: int,
    message: str,
    errors: list[str] | None = None,
    warnings: list[str] | None = None,
    plan_digest: str | None = None,
    evidence: dict[str, Any] | None = None,
    evidence_path: str | None = None,
    mismatches: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    verified = bool(ok)
    if exit_code == 5:
        status = "unavailable"
    elif exit_code == 4:
        status = "blocked"
    elif exit_code == 2:
        status = "invalid"
    elif verified:
        status = "verified"
    else:
        status = "failed"
    result: dict[str, Any] = {
        "ok": bool(ok),
        "verified": verified,
        "exit_code": int(exit_code),
        "status": status,
        "unavailable": exit_code == 5,
        "blocked": exit_code == 4,
        "message": message,
        "errors": list(errors or []),
        "warnings": list(warnings or []),
        "plan_digest": plan_digest,
        "evidence": evidence,
        "evidence_path": evidence_path,
        "mismatches": list(mismatches or []),
    }
    if isinstance(evidence, dict):
        for key in (
            "verification_kind",
            "runtime_verified",
            "verification_digest",
            "profile_fingerprint",
            "generated_at",
            "plan_digest",
        ):
            if evidence.get(key) is not None:
                result[key] = evidence.get(key)
        result["verification_digest"] = evidence.get("verification_digest")
        result["profile_fingerprint"] = evidence.get("profile_fingerprint")
        result["generated_at"] = evidence.get("generated_at")
        result["verification_kind"] = evidence.get("verification_kind")
        result["runtime_verified"] = evidence.get("runtime_verified")
    return result


def _failure_from_errors(
    errors: list[str],
    exit_code: int,
    *,
    plan_digest: str | None = None,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    message = errors[0] if errors else "verification failed"
    return _result(
        ok=False,
        exit_code=exit_code,
        message=message,
        errors=errors,
        warnings=warnings,
        plan_digest=plan_digest,
    )


# ---------------------------------------------------------------------------
# Profile loading and safety validation
# ---------------------------------------------------------------------------


def _profile_path(path: str | Path, cfg: Config) -> Path:
    p = Path(path)
    if p.is_absolute():
        return p
    cwd_candidate = Path.cwd() / p
    if cwd_candidate.exists():
        return cwd_candidate
    return cfg.repo_root / p


def _find_inline_password_keys(obj: Any, prefix: tuple[str, ...] = ()) -> list[str]:
    found: list[str] = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            key_str = str(key)
            norm = key_str.strip().lower().replace("-", "_")
            path = ".".join(prefix + (key_str,))
            if norm in _INLINE_SECRET_KEYS:
                found.append(path)
            elif ("password" in norm or "passwd" in norm) and norm not in _PASSWORD_ENV_ALIASES:
                found.append(path)
            else:
                found.extend(_find_inline_password_keys(value, prefix + (key_str,)))
    elif isinstance(obj, list):
        for index, item in enumerate(obj):
            found.extend(_find_inline_password_keys(item, prefix + (str(index),)))
    return found


def _parse_profile_file(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise VerificationError("profile_not_found", f"verification profile not found: {path.name}", exit_code=2)
    try:
        raw_bytes = path.read_bytes()
    except OSError as exc:
        raise VerificationError("profile_unreadable", f"cannot read verification profile: {type(exc).__name__}", exit_code=2) from exc
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise VerificationError("profile_invalid", "verification profile is not valid UTF-8", exit_code=2) from exc
    suffix = path.suffix.lower()
    if suffix == ".json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise VerificationError(
                "profile_invalid",
                f"invalid JSON verification profile (line {exc.lineno}, column {exc.colno})",
                exit_code=2,
            ) from exc
    elif suffix == ".toml":
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            # Do not echo the parser's message: it may include a line fragment.
            raise VerificationError("profile_invalid", "invalid TOML verification profile", exit_code=2) from exc
    else:
        # Try JSON first, then TOML.
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            try:
                data = tomllib.loads(text)
            except tomllib.TOMLDecodeError as exc:
                raise VerificationError(
                    "profile_invalid",
                    "verification profile is neither valid JSON nor valid TOML",
                    exit_code=2,
                ) from exc
    if not isinstance(data, dict):
        raise VerificationError("profile_invalid", "verification profile must be an object/table", exit_code=2)
    return data


def _normalize_baseline_paths(raw: dict[str, Any]) -> dict[str, str]:
    value: Any = None
    found = False
    for key in ("baseline_paths", "baseline_files", "baselines", "baseline"):
        if key in raw:
            if found:
                raise VerificationError("profile_invalid", "multiple baseline path fields in profile", exit_code=2)
            value = raw[key]
            found = True
    if not found or value is None:
        return {}
    aliases = {
        "character": "characters",
        "characters": "characters",
        "login": "logon",
        "logon": "logon",
        "logs": "logs",
        "log": "logs",
        "world": "world",
    }
    result: dict[str, str] = {}
    if isinstance(value, dict):
        for stream_key, path_value in value.items():
            stream = aliases.get(str(stream_key).strip().lower())
            if stream is None:
                raise VerificationError(
                    "profile_invalid",
                    f"unknown baseline stream {stream_key!r}; expected world, characters, logon, logs",
                    exit_code=2,
                )
            if not isinstance(path_value, str) or not path_value.strip():
                raise VerificationError(
                    "profile_invalid", f"baseline path for {stream} must be a nonempty string", exit_code=2
                )
            if stream in result:
                raise VerificationError("profile_invalid", f"duplicate baseline stream {stream}", exit_code=2)
            result[stream] = path_value.strip()
    elif isinstance(value, list):
        for item in value:
            if not isinstance(item, str) or not item.strip():
                raise VerificationError("profile_invalid", "baseline path list entries must be strings", exit_code=2)
            text = item.strip()
            base = text.replace("\\", "/").rsplit("/", 1)[-1].lower()
            stream: str | None = None
            for candidate in STREAMS:
                if base.endswith(f"_{candidate}.sql") or base.endswith(f"_{candidate}.sql.gz"):
                    stream = candidate
                    break
            if stream is None and (base.endswith(".7z") or base.endswith(".tar") or base.endswith(".tar.gz") or base.endswith(".tgz")):
                stream = "world"
            if stream is None:
                raise VerificationError(
                    "profile_invalid", f"cannot infer baseline stream from {base!r}", exit_code=2
                )
            if stream in result:
                raise VerificationError("profile_invalid", f"duplicate baseline stream {stream}", exit_code=2)
            result[stream] = text
    else:
        raise VerificationError(
            "profile_invalid", "baseline paths must be a table/mapping or list", exit_code=2
        )
    return result


def _normalize_config_inputs(raw: dict[str, Any]) -> list[str]:
    value: Any = None
    for key in ("config_inputs", "config_checksum_inputs", "extra_config_inputs", "checksum_inputs"):
        if key in raw:
            value = raw[key]
            break
    if value is None:
        return []
    if not isinstance(value, list):
        raise VerificationError(
            "profile_invalid", "extra config checksum inputs must be a list of paths", exit_code=2
        )
    out: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise VerificationError(
                "profile_invalid", "extra config checksum inputs must be nonempty path strings", exit_code=2
            )
        out.append(item.strip())
    return out


def _normalize_profile(raw: dict[str, Any]) -> dict[str, Any]:
    inline = _find_inline_password_keys(raw)
    if inline:
        raise VerificationError(
            "inline_password_rejected",
            "inline password fields are refused; use password_env naming an environment variable "
            f"(rejected field(s): {', '.join(inline)})",
            exit_code=2,
        )
    if not isinstance(raw, dict):
        raise VerificationError("profile_invalid", "verification profile must be an object", exit_code=2)

    kind = raw.get("kind")
    if not isinstance(kind, str) or kind not in PROFILE_KINDS:
        raise VerificationError(
            "profile_invalid",
            "profile kind must be 'mariadb-disposable' or 'fixture'",
            exit_code=2,
        )

    disposable_raw = raw.get("disposable", False)
    if not isinstance(disposable_raw, bool):
        raise VerificationError("profile_invalid", "profile disposable field must be a boolean", exit_code=2)

    host = raw.get("host", DEFAULT_HOST)
    if not isinstance(host, str) or not host.strip():
        raise VerificationError("profile_invalid", "profile host must be a nonempty string", exit_code=2)
    host = host.strip()

    port_raw = raw.get("port", DEFAULT_PORT)
    if isinstance(port_raw, bool):
        raise VerificationError("profile_invalid", "profile port must be an integer", exit_code=2)
    if isinstance(port_raw, str) and port_raw.strip().isdigit():
        port = int(port_raw.strip())
    elif isinstance(port_raw, int):
        port = port_raw
    else:
        raise VerificationError("profile_invalid", "profile port must be an integer", exit_code=2)
    if port < 1 or port > 65535:
        raise VerificationError("profile_invalid", "profile port must be between 1 and 65535", exit_code=2)

    user = raw.get("user", "")
    if not isinstance(user, str):
        raise VerificationError("profile_invalid", "profile user must be a string", exit_code=2)

    password_env = raw.get("password_env", "")
    if not isinstance(password_env, str):
        raise VerificationError("profile_invalid", "profile password_env must be a string", exit_code=2)

    database_prefix = raw.get("database_prefix", DEFAULT_DATABASE_PREFIX)
    if not isinstance(database_prefix, str) or not database_prefix.strip():
        raise VerificationError("profile_invalid", "profile database_prefix must be a nonempty string", exit_code=2)

    client = raw.get("client", DEFAULT_CLIENT)
    if not isinstance(client, str) or not client.strip():
        raise VerificationError("profile_invalid", "profile client must be a nonempty string", exit_code=2)
    dump_client = raw.get("dump_client", DEFAULT_DUMP_CLIENT)
    if not isinstance(dump_client, str) or not dump_client.strip():
        raise VerificationError("profile_invalid", "profile dump_client must be a nonempty string", exit_code=2)

    runner_mode = raw.get("runner_mode")
    if runner_mode is None:
        runner_mode = "mangosd" if raw.get("runner_command") else DEFAULT_RUNNER_MODE
    if not isinstance(runner_mode, str) or runner_mode not in RUNNER_MODES:
        raise VerificationError(
            "profile_invalid", "runner_mode must be 'mangosd' or 'client-emulation'", exit_code=2
        )
    runner_command = raw.get("runner_command")
    if runner_command is not None:
        if not isinstance(runner_command, str) or not runner_command.strip():
            raise VerificationError("profile_invalid", "runner_command must be a nonempty string", exit_code=2)
        runner_command = runner_command.strip()

    keep_raw = raw.get("keep_databases", raw.get("keep", False))
    if not isinstance(keep_raw, bool):
        raise VerificationError("profile_invalid", "keep_databases must be a boolean", exit_code=2)

    timeout_raw = raw.get("timeout_seconds", raw.get("timeout", DEFAULT_TIMEOUT_SECONDS))
    if isinstance(timeout_raw, bool) or not isinstance(timeout_raw, (int, float)) or timeout_raw <= 0:
        raise VerificationError("profile_invalid", "timeout_seconds must be a positive number", exit_code=2)
    timeout_seconds = int(timeout_raw)

    baseline_paths = _normalize_baseline_paths(raw)
    config_inputs = _normalize_config_inputs(raw)

    # Reject profile-provided explicit database names that look production-like.
    for key in ("database", "database_name", "databases"):
        if key in raw:
            value = raw[key]
            names: list[str] = []
            if isinstance(value, str):
                names = [value]
            elif isinstance(value, dict):
                names = [str(v) for v in value.values()]
            elif isinstance(value, list):
                names = [v for v in value if isinstance(v, str)]
            for name in names:
                if _is_production_like_database(name):
                    raise VerificationError(
                        "production_database_rejected",
                        f"production-like database name rejected in profile: {name}",
                        exit_code=4,
                    )

    return {
        "kind": kind,
        "disposable": disposable_raw,
        "host": host,
        "port": port,
        "user": user,
        "password_env": password_env,
        "database_prefix": database_prefix.strip(),
        "baseline_paths": baseline_paths,
        "client": client.strip(),
        "dump_client": dump_client.strip(),
        "runner_mode": runner_mode,
        "runner_command": runner_command,
        "config_inputs": config_inputs,
        "keep_databases": keep_raw,
        "timeout_seconds": timeout_seconds,
    }


def load_profile(path: str | Path, cfg: Config) -> dict[str, Any]:
    """Load and normalize a JSON/TOML verification profile.

    The returned mapping contains only normalized profile fields (never a
    secret value).  Inline password fields are rejected with
    ``VerificationError(..., exit_code=2)``.
    """
    resolved = _profile_path(path, cfg)
    raw = _parse_profile_file(resolved)
    profile = _normalize_profile(raw)
    return profile


def _normalize_prefix(raw_prefix: Any) -> str:
    if not isinstance(raw_prefix, str) or not raw_prefix.strip():
        raise VerificationError(
            "invalid_database_prefix", "database_prefix must start with 'mi_verify_'", exit_code=4
        )
    prefix = raw_prefix.strip()
    if prefix == "mi_verify":
        prefix = "mi_verify_"
    elif prefix.startswith("mi_verify_"):
        if not prefix.endswith("_"):
            prefix = prefix + "_"
    else:
        raise VerificationError(
            "invalid_database_prefix",
            "database_prefix must start with 'mi_verify_' (production-like prefixes are refused)",
            exit_code=4,
        )
    if not _SAFE_DB_NAME.fullmatch(prefix):
        raise VerificationError(
            "invalid_database_prefix", "database_prefix may contain only letters, digits and underscores", exit_code=4
        )
    suffix = prefix[len("mi_verify_") :].lower()
    tokens = [part for part in suffix.split("_") if part]
    if any(token in _PRODUCTION_TOKENS for token in tokens):
        raise VerificationError(
            "invalid_database_prefix",
            "database_prefix must not contain production-like database tokens",
            exit_code=4,
        )
    return prefix


def _is_production_like_database(name: Any) -> bool:
    if not isinstance(name, str):
        return True
    norm = name.strip().lower()
    if not norm:
        return True
    if norm in PRODUCTION_DB_NAMES:
        return True
    if norm.startswith(("mangos", "realmd", "characters", "world", "logon", "logs")):
        return True
    if "mangos_verify" in norm:
        return True
    return False


def _validate_disposable_database(name: str, prefix: str) -> None:
    if not isinstance(name, str) or not _SAFE_DB_NAME.fullmatch(name):
        raise VerificationError("unsafe_database_name", "unsafe disposable database name", exit_code=4)
    if not name.startswith(prefix) or not name.startswith("mi_verify_"):
        raise VerificationError(
            "unsafe_database_name", "database name is not prefixed with mi_verify_", exit_code=4
        )
    if len(name) > 64:
        raise VerificationError("unsafe_database_name", "database name exceeds 64 characters", exit_code=4)
    if _is_production_like_database(name):
        raise VerificationError(
            "production_database_rejected", "production-like database name refused", exit_code=4
        )


# ---------------------------------------------------------------------------
# Preflight checks
# ---------------------------------------------------------------------------


def _path_has_excluded_component(path: Path) -> bool:
    for part in path.parts:
        if part.lower() in _EXCLUDED_PATH_PARTS:
            return True
    return False


def _resolve_input_path(value: str, cfg: Config) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise VerificationError("input_path_invalid", "input path must be a non-empty string", exit_code=2)
    raw = Path(value)
    repo = cfg.repo_root.resolve()
    parts = raw.parts
    if raw.is_absolute():
        candidate = raw
        try:
            lexical_rel = candidate.relative_to(repo)
            rel = lexical_rel
        except ValueError:
            try:
                rel = candidate.resolve(strict=False).relative_to(repo)
            except ValueError as exc:
                raise VerificationError(
                    "input_path_rejected",
                    f"input path must stay inside the repository: {raw.name}",
                    exit_code=4,
                ) from exc
    else:
        if any(part == ".." for part in parts) or value.startswith(("/", "\\")):
            raise VerificationError(
                "input_path_rejected",
                f"input path traversal is not allowed: {value!r}",
                exit_code=4,
            )
        candidate = repo / raw
        rel = raw
    resolved = candidate.resolve(strict=False)
    try:
        resolved.relative_to(repo)
    except ValueError as exc:
        raise VerificationError(
            "input_path_rejected",
            f"input path escapes repository: {value!r}",
            exit_code=4,
        ) from exc
    # Reject symlinks anywhere from repo root through the target.
    cursor = repo
    for part in rel.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise VerificationError(
                "input_path_rejected",
                f"symlink input path is not allowed: {value!r}",
                exit_code=4,
            )
    return candidate


def _resolve_executable(value: str, cfg: Config) -> str | None:
    if not value:
        return None
    p = Path(value)
    if p.is_absolute() or len(p.parts) > 1 or p.exists():
        candidate = p if p.is_absolute() else (Path.cwd() / p)
        if not candidate.exists():
            candidate = cfg.repo_root / p
        if candidate.is_file():
            return str(candidate)
        return None
    return shutil.which(value)


def _resolve_tar_executable() -> str | None:
    return shutil.which("bsdtar") or shutil.which("tar")


def resolve_baseline_paths(profile: dict[str, Any], cfg: Config) -> dict[str, Path]:
    """Resolve profile/default baseline files for the four database streams."""
    resolved: dict[str, Path] = {}
    for stream, rel in cfg.baseline_schema_files.items():
        if stream in STREAMS and stream != "world":
            resolved[stream] = _resolve_input_path(str(rel), cfg)

    world_pattern = cfg.world_schema_archive_glob
    if world_pattern:
        pattern_path = Path(world_pattern)
        if pattern_path.is_absolute():
            matches = sorted(Path(p) for p in _glob.glob(str(pattern_path)))
        else:
            matches = sorted(cfg.repo_root.glob(world_pattern))
        if matches:
            resolved["world"] = matches[-1]

    for stream, value in dict(profile.get("baseline_paths") or {}).items():
        if stream not in STREAMS:
            raise VerificationError("invalid_baseline", f"unknown baseline stream {stream!r}", exit_code=2)
        resolved[stream] = _resolve_input_path(str(value), cfg)

    errors: list[str] = []
    for stream in STREAMS:
        path = resolved.get(stream)
        if path is None:
            errors.append(f"baseline file for stream {stream} is not configured/found")
            continue
        if _path_has_excluded_component(path):
            raise VerificationError(
                "baseline_scope_rejected",
                f"baseline path for {stream} points at an excluded directory",
                exit_code=4,
            )
        if not path.is_file():
            errors.append(f"baseline file for stream {stream} does not exist: {path.name}")
    if errors:
        raise VerificationError("baseline_missing", "; ".join(errors), exit_code=5, errors=errors)
    return resolved


def _is_world_archive(path: Path) -> bool:
    lower = path.name.lower()
    return lower.endswith((".7z", ".tar", ".tar.gz", ".tgz", ".tar.xz", ".zip"))


def _extra_config_hashes(profile: dict[str, Any], cfg: Config) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for value in profile.get("config_inputs") or []:
        path = _resolve_input_path(value, cfg)
        if _path_has_excluded_component(path):
            raise VerificationError(
                "config_input_scope_rejected",
                "extra config checksum input points at an excluded directory",
                exit_code=4,
            )
        if not path.is_file():
            raise VerificationError(
                "config_input_missing",
                f"extra config checksum input does not exist: {path.name}",
                exit_code=2,
            )
        try:
            label = path.resolve().relative_to(cfg.repo_root).as_posix()
        except ValueError:
            label = path.name
        hashes[label] = sha256_file(path)
    return hashes


def _profile_fingerprint(profile: dict[str, Any], config_hashes: dict[str, str]) -> str:
    payload = {"profile": profile, "config_input_hashes": config_hashes}
    return sha256_text(canonical_json(payload))


def _password_value(profile: dict[str, Any]) -> str:
    env_name = profile.get("password_env") or ""
    if not isinstance(env_name, str) or not env_name:
        return ""
    return os.environ.get(env_name, "")


def _redact_message(text: str, profile: dict[str, Any]) -> str:
    if not text:
        return ""
    secret = _password_value(profile)
    if secret:
        text = text.replace(secret, "***")
    # Also scrub generic inline password assignments in client diagnostics.
    text = re.sub(r"(?i)(password\s*[=:]\s*)(\S+)", r"\1***", text)
    text = re.sub(r"(?i)(MYSQL_PWD|MARIADB_PWD)=([^\s]+)", r"\1=***", text)
    return text


def _sanitize_output(data: bytes | str | None, profile: dict[str, Any], limit: int = 500) -> str:
    if data is None:
        return ""
    if isinstance(data, bytes):
        text = data.decode("utf-8", errors="replace")
    else:
        text = data
    text = _redact_message(text, profile)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > limit:
        text = text[:limit] + "...(truncated)"
    return text


def _client_command(profile: dict[str, Any], cfg: Config, *, database: str | None = None, query: bool = False) -> list[str]:
    client = profile.get("client") or DEFAULT_CLIENT
    exe = _resolve_executable(client, cfg)
    if not exe:
        raise VerificationError(
            "client_missing", f"MariaDB client executable not found: {client}", exit_code=5
        )
    host = profile.get("host") or DEFAULT_HOST
    port = profile.get("port") or DEFAULT_PORT
    user = profile.get("user") or ""
    cmd = [
        exe,
        "--no-defaults",
        "--protocol=TCP",
        f"--host={host}",
        f"--port={port}",
        f"--user={user}",
        "--default-character-set=utf8mb4",
        "--connect-timeout=10",
    ]
    if query:
        cmd.extend(_CLIENT_QUERY_FLAGS)
    return cmd


def build_client_command(
    profile: dict[str, Any],
    cfg: Config,
    *,
    database: str | None = None,
    query: bool = False,
    sql: str | None = None,
) -> list[str]:
    """Build a MariaDB client argument list (never includes a password)."""
    cmd = _client_command(profile, cfg, query=query)
    if sql is not None:
        cmd.extend(["-e", sql])
    if database is not None:
        cmd.append(database)
    return cmd


def client_env(profile: dict[str, Any], base_env: dict[str, str] | None = None) -> dict[str, str]:
    """Return subprocess environment with MYSQL_PWD set; never log the result."""
    env = dict(os.environ if base_env is None else base_env)
    # Do not inherit unrelated client credentials from the parent environment.
    env.pop("MYSQL_PWD", None)
    env.pop("MARIADB_PWD", None)
    secret = _password_value(profile)
    if secret:
        env["MYSQL_PWD"] = secret
    return env


def _classify_client_failure(text: str) -> int:
    low = (text or "").lower()
    for pattern in _CONNECTION_ERROR_PATTERNS:
        if pattern in low:
            return 5
    return 1


def run_client(
    profile: dict[str, Any],
    cfg: Config | None = None,
    *,
    sql: str | None = None,
    stdin_bytes: bytes | None = None,
    stdin_path: str | Path | None = None,
    database: str | None = None,
    query: bool = False,
    check: bool = True,
    timeout: int | None = None,
) -> subprocess.CompletedProcess[bytes]:
    """Run the MariaDB client with a list command (no shell, no password arg)."""
    if cfg is None:
        raise VerificationError("missing_config", "run_client requires a Config", exit_code=2)
    if sum(x is not None for x in (sql, stdin_bytes, stdin_path)) > 1:
        raise VerificationError(
            "invalid_client_use", "specify only one of sql, stdin_bytes or stdin_path", exit_code=2
        )
    if query and (stdin_bytes is not None or stdin_path is not None):
        raise VerificationError("invalid_client_use", "query mode cannot read stdin", exit_code=2)
    if profile.get("kind") == "mariadb-disposable" and not _password_value(profile):
        env_name = profile.get("password_env") or ""
        raise VerificationError(
            "credential_missing",
            f"credential environment variable {env_name!r} is not set or empty",
            exit_code=5,
        )
    cmd = build_client_command(profile, cfg, database=database, query=query, sql=sql)
    kwargs: dict[str, Any] = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "env": client_env(profile),
        "shell": False,
    }
    eff_timeout = timeout if timeout is not None else profile.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS)
    kwargs["timeout"] = eff_timeout
    handle = None
    if stdin_path is not None:
        try:
            handle = Path(stdin_path).open("rb")
        except OSError as exc:
            raise VerificationError(
                "baseline_unreadable", f"cannot open baseline input {Path(stdin_path).name}: {type(exc).__name__}", exit_code=5
            ) from exc
        kwargs["stdin"] = handle
    elif stdin_bytes is not None:
        kwargs["input"] = stdin_bytes
    elif sql is not None:
        kwargs["stdin"] = subprocess.DEVNULL
    else:
        kwargs["stdin"] = subprocess.DEVNULL
    try:
        try:
            completed = _run_process(cmd, **kwargs)
        except subprocess.TimeoutExpired as exc:
            raise VerificationError(
                "client_timeout",
                f"MariaDB client timed out after {eff_timeout} seconds",
                exit_code=5,
            ) from exc
        except OSError as exc:
            raise VerificationError(
                "client_unavailable",
                f"cannot execute MariaDB client: {type(exc).__name__}",
                exit_code=5,
            ) from exc
    finally:
        if handle is not None:
            handle.close()
    if check and completed.returncode != 0:
        detail = _sanitize_output(completed.stderr or completed.stdout, profile)
        exit_code = _classify_client_failure(detail)
        raise VerificationError(
            "client_command_failed",
            f"MariaDB client failed (exit {completed.returncode}): {detail or 'no diagnostic output'}",
            exit_code=exit_code,
        )
    return completed


def _query_version(profile: dict[str, Any], cfg: Config) -> str:
    completed = run_client(
        profile,
        cfg,
        sql="SELECT VERSION();",
        query=True,
        check=False,
        timeout=min(int(profile.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS)), 60),
    )
    if completed.returncode != 0:
        detail = _sanitize_output(completed.stderr or completed.stdout, profile)
        raise VerificationError(
            "server_unavailable",
            f"MariaDB server unavailable (client exit {completed.returncode}): {detail or 'no diagnostic output'}",
            exit_code=5,
        )
    output = completed.stdout.decode("utf-8", errors="replace")
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    version = lines[0] if lines else ""
    if not version:
        raise VerificationError("server_unavailable", "MariaDB server returned no version", exit_code=5)
    if "mariadb" not in version.lower():
        raise VerificationError(
            "not_mariadb_server",
            f"server is not MariaDB (SELECT VERSION() returned {version!r}); refusing MySQL",
            exit_code=4,
        )
    return version


def _preflight_issues(profile: dict[str, Any], cfg: Config, *, probe: bool = True) -> list[_Issue]:
    issues: list[_Issue] = []
    if not isinstance(profile, dict):
        return [_Issue("profile_invalid", "verification profile must be an object", 2)]

    inline = _find_inline_password_keys(profile)
    if inline:
        issues.append(
            _Issue(
                "inline_password_rejected",
                "inline password fields are refused; use password_env naming an environment variable "
                f"(rejected field(s): {', '.join(inline)})",
                2,
            )
        )

    kind = profile.get("kind")
    if kind not in PROFILE_KINDS:
        issues.append(_Issue("profile_invalid", "profile kind must be 'mariadb-disposable' or 'fixture'", 2))
        return issues

    if profile.get("disposable") is not True:
        issues.append(
            _Issue(
                "not_disposable",
                "profile must declare disposable = true; refusing non-disposable verification targets",
                4,
            )
        )

    host = profile.get("host", DEFAULT_HOST)
    if not isinstance(host, str) or host.strip().lower() not in LOCAL_HOSTS:
        issues.append(
            _Issue(
                "non_local_host",
                f"non-local database host refused; only localhost, 127.0.0.1 and ::1 are allowed (got {host!r})",
                4,
            )
        )

    port = profile.get("port", DEFAULT_PORT)
    if isinstance(port, bool) or not isinstance(port, int) or port < 1 or port > 65535:
        issues.append(_Issue("invalid_port", "port must be an integer between 1 and 65535", 2))

    try:
        prefix = _normalize_prefix(profile.get("database_prefix", DEFAULT_DATABASE_PREFIX))
    except VerificationError as exc:
        issues.append(_Issue(exc.code, exc.message, exc.exit_code))
        prefix = None

    # Explicit profile database names must never be production-like.
    for key in ("database", "database_name", "databases"):
        if key in profile:
            value = profile[key]
            names: list[Any] = []
            if isinstance(value, str):
                names = [value]
            elif isinstance(value, dict):
                names = list(value.values())
            elif isinstance(value, list):
                names = list(value)
            for name in names:
                if _is_production_like_database(name) or (
                    isinstance(name, str) and prefix is not None and not name.startswith(prefix)
                ):
                    issues.append(
                        _Issue(
                            "production_database_rejected",
                            f"production-like or non-prefixed database name refused: {name!r}",
                            4,
                        )
                    )

    if kind == "fixture":
        if not cfg.fixture_mode:
            issues.append(
                _Issue(
                    "fixture_not_allowed",
                    "fixture verification profile is refused outside fixture_mode",
                    4,
                )
            )
        else:
            marker = cfg.repo_root / ".migration-index-fixture"
            if (cfg.repo_root / ".git").exists() or not marker.is_file():
                issues.append(
                    _Issue(
                        "fixture_not_allowed",
                        "fixture verification requires a disposable non-Git fixture repository with "
                        ".migration-index-fixture marker",
                        4,
                    )
                )
        # Fixture verification is static: it does not need MariaDB credentials
        # or baseline dumps.
        return issues

    # MariaDB disposable preflight.
    user = profile.get("user", "")
    if not isinstance(user, str) or not user.strip():
        issues.append(_Issue("invalid_user", "dedicated database user is required", 2))

    password_env = profile.get("password_env", "")
    if not isinstance(password_env, str) or not password_env.strip():
        issues.append(
            _Issue("invalid_password_env", "password_env must name an environment variable", 2)
        )
    elif not _ENV_NAME.fullmatch(password_env.strip()):
        issues.append(
            _Issue("invalid_password_env", "password_env must be a valid environment variable name", 2)
        )
    elif not os.environ.get(password_env.strip()):
        issues.append(
            _Issue(
                "credential_missing",
                f"credential environment variable {password_env.strip()} is not set",
                5,
            )
        )

    # Baseline files, including the world archive.
    baseline_paths: dict[str, Path] = {}
    try:
        baseline_paths = resolve_baseline_paths(profile, cfg)
    except VerificationError as exc:
        issues.append(_Issue(exc.code, exc.message, exc.exit_code))

    if baseline_paths.get("world") is not None and _is_world_archive(baseline_paths["world"]):
        if _resolve_tar_executable() is None:
            issues.append(
                _Issue(
                    "tar_missing",
                    "bsdtar/tar executable not found for streaming the world baseline archive",
                    5,
                )
            )

    # Client executable.
    client = profile.get("client", DEFAULT_CLIENT)
    if not isinstance(client, str) or not _resolve_executable(client, cfg):
        issues.append(
            _Issue("client_missing", f"MariaDB client executable not found: {client}", 5)
        )

    # Runner configuration.
    runner_mode = profile.get("runner_mode", DEFAULT_RUNNER_MODE)
    if runner_mode not in RUNNER_MODES:
        issues.append(
            _Issue("invalid_runner_mode", "runner_mode must be 'mangosd' or 'client-emulation'", 2)
        )
    elif runner_mode == "mangosd":
        runner_command = profile.get("runner_command")
        if not runner_command:
            issues.append(
                _Issue(
                    "runner_command_missing",
                    "runner_mode mangosd requires runner_command pointing at the mangosd binary",
                    5,
                )
            )
        elif not _resolve_executable(str(runner_command), cfg):
            issues.append(
                _Issue(
                    "runner_command_missing",
                    f"runner_command not found: {runner_command}",
                    5,
                )
            )

    # Extra config checksum inputs.
    try:
        _extra_config_hashes(profile, cfg)
    except VerificationError as exc:
        issues.append(_Issue(exc.code, exc.message, exc.exit_code))

    if issues or not probe:
        return issues

    # Fail closed static issues before contacting any server.
    try:
        _query_version(profile, cfg)
    except VerificationError as exc:
        issues.append(_Issue(exc.code, exc.message, exc.exit_code))
    return issues


def _select_exit_code(issues: Iterable[_Issue]) -> int:
    codes = {issue.exit_code for issue in issues if issue.exit_code}
    for candidate in (2, 4, 5, 3, 1):
        if candidate in codes:
            return candidate
    return 1


def preflight_profile(profile: dict[str, Any], cfg: Config) -> list[str]:
    """Return fail-closed preflight error messages (empty when safe to run).

    For ``mariadb-disposable`` profiles this includes a real
    ``SELECT VERSION()`` probe and refuses non-MariaDB servers.  For fixture
    profiles it performs only static fixture/scope checks.
    """
    issues = _preflight_issues(profile, cfg, probe=True)
    return [issue.message for issue in issues]


# ---------------------------------------------------------------------------
# Small process/database helpers
# ---------------------------------------------------------------------------


def _quote_ident(name: str) -> str:
    if not isinstance(name, str) or not _SAFE_DB_NAME.fullmatch(name):
        raise VerificationError("unsafe_identifier", "unsafe SQL identifier refused", exit_code=4)
    return f"`{name}`"


def _quote_str(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _effective_prefix_from_profile(profile: dict[str, Any]) -> str:
    return _normalize_prefix(profile.get("database_prefix", DEFAULT_DATABASE_PREFIX))


def _new_run_id() -> str:
    return secrets.token_hex(4)


def make_disposable_database_names(
    profile: dict[str, Any],
    run_id: str | None = None,
    *,
    sides: tuple[str, ...] = ("original", "candidate"),
) -> dict[str, dict[str, str]]:
    """Deterministically derive prefixed disposable database names per stream."""
    prefix = _effective_prefix_from_profile(profile)
    rid = run_id or _new_run_id()
    if not re.fullmatch(r"[A-Za-z0-9_]+", rid):
        raise VerificationError("unsafe_run_id", "run id contains unsafe characters", exit_code=4)
    suffix_map = {"original": "orig", "candidate": "cand", "active": "active"}
    names: dict[str, dict[str, str]] = {}
    for stream in STREAMS:
        names[stream] = {}
        for side in sides:
            suffix = suffix_map.get(side, side)
            name = f"{prefix}{rid}_{stream}_{suffix}"
            _validate_disposable_database(name, prefix)
            names[stream][side] = name
    return names


def _drop_database_sql(name: str, prefix: str) -> str:
    _validate_disposable_database(name, prefix)
    return f"DROP DATABASE IF EXISTS {_quote_ident(name)};"


def _create_database(profile: dict[str, Any], cfg: Config, name: str, prefix: str) -> None:
    _validate_disposable_database(name, prefix)
    run_client(profile, cfg, sql=f"CREATE DATABASE {_quote_ident(name)};", check=True)


def _drop_database(profile: dict[str, Any], cfg: Config, name: str, prefix: str) -> None:
    run_client(
        profile,
        cfg,
        sql=_drop_database_sql(name, prefix),
        check=True,
    )


def _load_baseline_file(
    profile: dict[str, Any], cfg: Config, path: Path, database: str
) -> None:
    if _is_world_archive(path):
        _load_world_archive(profile, cfg, path, database)
    else:
        run_client(profile, cfg, stdin_path=path, database=database, check=True)


def _load_world_archive(profile: dict[str, Any], cfg: Config, archive: Path, database: str) -> None:
    if archive.is_symlink():
        raise VerificationError("baseline_symlink_rejected", "baseline archive symlink rejected", exit_code=4)
    tar_exe = _resolve_tar_executable()
    if not tar_exe:
        raise VerificationError("tar_missing", "bsdtar/tar executable not found", exit_code=5)
    _validate_disposable_database(database, _effective_prefix_from_profile(profile))
    tar_cmd = [tar_exe, "-xOf", str(archive.resolve())]
    client_cmd = build_client_command(profile, cfg, database=database)
    client_kwargs_env = client_env(profile)
    # tar never receives the database password.
    tar_env = dict(os.environ)
    tar_env.pop("MYSQL_PWD", None)
    tar_env.pop("MARIADB_PWD", None)
    timeout = int(profile.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS))
    tar_proc = None
    client_proc = None
    try:
        try:
            tar_proc = _popen_process(
                tar_cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=tar_env,
                shell=False,
            )
            client_proc = _popen_process(
                client_cmd,
                stdin=tar_proc.stdout,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=client_kwargs_env,
                shell=False,
            )
        except OSError as exc:
            raise VerificationError(
                "baseline_stream_failed",
                f"cannot start baseline archive stream: {type(exc).__name__}",
                exit_code=5,
            ) from exc
        if tar_proc.stdout is not None:
            try:
                tar_proc.stdout.close()
            except OSError:
                pass
        try:
            out, err = client_proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise VerificationError(
                "client_timeout", f"world baseline load timed out after {timeout} seconds", exit_code=5
            ) from exc
        tar_err = b""
        if tar_proc.stderr is not None:
            tar_err = tar_proc.stderr.read() or b""
        try:
            tar_rc = tar_proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            tar_proc.kill()
            raise VerificationError("tar_timeout", "baseline archive extraction timed out", exit_code=5) from exc
        if tar_rc != 0:
            detail = _sanitize_output(tar_err, profile)
            raise VerificationError(
                "baseline_archive_failed",
                f"baseline archive extraction failed (exit {tar_rc}): {detail or 'no diagnostic output'}",
                exit_code=5,
            )
        if client_proc.returncode != 0:
            detail = _sanitize_output(err or out, profile)
            raise VerificationError(
                "baseline_load_failed",
                f"world baseline load failed (client exit {client_proc.returncode}): {detail or 'no diagnostic output'}",
                exit_code=_classify_client_failure(detail),
            )
    finally:
        for proc in (client_proc, tar_proc):
            if proc is not None and proc.poll() is None:
                try:
                    proc.kill()
                except OSError:
                    pass


def _ensure_ledger_table(profile: dict[str, Any], cfg: Config, database: str) -> None:
    sql = (
        "CREATE TABLE IF NOT EXISTS `migrations` ("
        "`id` varchar(255) NOT NULL, PRIMARY KEY (`id`)"
        ") ENGINE=MyISAM DEFAULT CHARSET=utf8;"
    )
    run_client(profile, cfg, sql=sql, database=database, check=True)


def _query_rows_raw(profile: dict[str, Any], cfg: Config, database: str, sql: str) -> str:
    completed = run_client(profile, cfg, sql=sql, database=database, query=True, check=True)
    return completed.stdout.decode("utf-8", errors="replace")


# ---------------------------------------------------------------------------
# Query output encoding helpers
# ---------------------------------------------------------------------------


def _escape_batch_field(value: str) -> str:
    out: list[str] = []
    for ch in value:
        if ch == "\\":
            out.append("\\\\")
        elif ch == "\t":
            out.append("\\t")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\x00":
            out.append("\\0")
        else:
            out.append(ch)
    return "".join(out)


def _decode_batch_field(value: str) -> str:
    if "\\" not in value:
        return value
    mapping = {"0": "\x00", "b": "\b", "n": "\n", "r": "\r", "t": "\t", "Z": "\x1a", "\\": "\\"}
    out: list[str] = []
    i = 0
    n = len(value)
    while i < n:
        ch = value[i]
        if ch == "\\" and i + 1 < n and value[i + 1] in mapping:
            out.append(mapping[value[i + 1]])
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _encode_row_line(values: Iterable[Any], *, binary_columns: set[str] | None = None, columns: list[str] | None = None) -> str:
    """Encode a row into the internal unambiguous multiset line format."""
    binary = binary_columns or set()
    cols = columns or []
    cells: list[str] = []
    for index, value in enumerate(values):
        if value is None:
            cells.append("N:")
        else:
            if isinstance(value, bytes):
                text = value.hex().upper()
            elif isinstance(value, bool):
                text = "1" if value else "0"
            else:
                text = str(value)
            col_name = cols[index] if index < len(cols) else ""
            if col_name in binary and not isinstance(value, bytes):
                # Caller-provided already-hex binary text is preserved.
                pass
            cells.append("V:" + _escape_batch_field(text))
    return "\t".join(cells)


def _decode_row_line(line: str, columns: list[str]) -> dict[str, str | None]:
    cells = line.split("\t") if line else []
    result: dict[str, str | None] = {}
    for index, col in enumerate(columns):
        if index >= len(cells):
            result[col] = None
            continue
        cell = cells[index]
        if cell == "N:":
            result[col] = None
        elif cell.startswith("V:"):
            result[col] = _decode_batch_field(cell[2:])
        else:
            # Tolerate simple synthetic snapshots that use raw/unprefixed cells.
            result[col] = _decode_batch_field(cell)
    return result


def _parse_tsv_output(stdout: str) -> list[list[str]]:
    rows: list[list[str]] = []
    for line in stdout.split("\n"):
        if line.endswith("\r"):
            line = line[:-1]
        if line == "":
            continue
        rows.append([_decode_batch_field(cell) for cell in line.split("\t")])
    return rows


def _column_select_expr(column: str, data_type: str) -> str:
    quoted = _quote_ident(column)
    binary_types = {
        "binary",
        "varbinary",
        "tinyblob",
        "blob",
        "mediumblob",
        "longblob",
        "geometry",
        "point",
        "linestring",
        "polygon",
        "multipoint",
        "multilinestring",
        "multipolygon",
        "geometrycollection",
    }
    if data_type.lower() in binary_types:
        return f"IF({quoted} IS NULL, 'N:', CONCAT('V:', HEX({quoted})))"
    return f"IF({quoted} IS NULL, 'N:', CONCAT('V:', CAST({quoted} AS CHAR)))"


# ---------------------------------------------------------------------------
# Plan and editing integration
# ---------------------------------------------------------------------------


def _plan_digest(plan: dict[str, Any]) -> str:
    if not isinstance(plan, dict):
        raise VerificationError("invalid_plan", "plan must be an object", exit_code=2)
    body = {key: value for key, value in plan.items() if key != "plan_digest"}
    return sha256_text(canonical_json(body))


def _is_sha256_hex(value: Any) -> bool:
    return isinstance(value, str) and bool(_HEX64.fullmatch(value))


def _is_scalar_expected(value: Any) -> bool:
    if value is None or isinstance(value, (str, bool, int)):
        return True
    if isinstance(value, float):
        return value == value and value not in (float("inf"), float("-inf"))
    return False


def validate_expected_differences(manifest: Any) -> list[str]:
    """Validate the expected-differences manifest shape.

    Canonical entry shape::

        {"database": "world|characters|logon|logs",
         "table": "<table>",
         "key": {"<column>": <scalar>},
         "value": <scalar with column | {column: scalar}>,
         "column": "<column>" (optional),
         "kind": "row_value|row_only_original|row_only_candidate" (optional),
         "side": "original|candidate" (optional),
         "rationale": "<text>" (optional)}

    ``expected`` is accepted as an alias for ``value``.  Unknown fields and
    malformed entries are rejected.  Pure consolidation plans must use ``[]``.
    """
    errors: list[str] = []
    if not isinstance(manifest, list):
        return ["expected_differences must be a list"]
    allowed_keys = {
        "database",
        "table",
        "key",
        "value",
        "expected",
        "column",
        "kind",
        "side",
        "rationale",
        "reason",
        "note",
    }
    for index, entry in enumerate(manifest):
        prefix = f"expected_differences[{index}]"
        if not isinstance(entry, dict):
            errors.append(f"{prefix} must be an object")
            continue
        unknown = sorted(set(entry.keys()) - allowed_keys)
        if unknown:
            errors.append(f"{prefix} has unknown field(s): {', '.join(str(k) for k in unknown)}")
        database = entry.get("database")
        if not isinstance(database, str) or database not in STREAMS:
            errors.append(f"{prefix}.database must be one of {', '.join(STREAMS)}")
        table = entry.get("table")
        if not isinstance(table, str) or not table.strip() or "\x00" in table:
            errors.append(f"{prefix}.table must be a nonempty table name")
        key = entry.get("key")
        if not isinstance(key, dict) or not key:
            errors.append(f"{prefix}.key must be a nonempty object mapping columns to scalar values")
        else:
            for col, val in key.items():
                if not isinstance(col, str) or not col.strip() or "\x00" in col:
                    errors.append(f"{prefix}.key has an invalid column name")
                if not _is_scalar_expected(val):
                    errors.append(f"{prefix}.key[{col!r}] must be a scalar value")
        has_value = "value" in entry
        has_expected = "expected" in entry
        if has_value and has_expected:
            errors.append(f"{prefix} must not set both value and expected")
        if not has_value and not has_expected:
            errors.append(f"{prefix}.value is required")
        value = entry.get("value") if has_value else entry.get("expected")
        kind = entry.get("kind", "row_value")
        if kind not in _MANIFEST_KINDS:
            errors.append(f"{prefix}.kind must be one of {', '.join(_MANIFEST_KINDS)}")
        side = entry.get("side", "candidate")
        if side not in _MANIFEST_SIDES:
            errors.append(f"{prefix}.side must be 'original' or 'candidate'")
        column = entry.get("column")
        if column is not None and (not isinstance(column, str) or not column.strip() or "\x00" in column):
            errors.append(f"{prefix}.column must be a nonempty column name")
        if "value" in entry or "expected" in entry:
            if kind == "row_value":
                if column is not None:
                    if not _is_scalar_expected(value):
                        errors.append(f"{prefix}.value must be a scalar when column is set")
                elif not isinstance(value, dict) or not value:
                    errors.append(f"{prefix}.value must be a nonempty column mapping for row_value entries")
            else:
                # row_only_* entries may omit value constraints with null, or
                # use the same scalar/mapping forms as row_value.
                if value is not None:
                    if column is not None:
                        if not _is_scalar_expected(value):
                            errors.append(f"{prefix}.value must be a scalar when column is set")
                    elif not isinstance(value, dict) or not value:
                        errors.append(f"{prefix}.value must be null, a column mapping, or use column=")
            if isinstance(value, dict):
                for col, val in value.items():
                    if not isinstance(col, str) or not col.strip() or "\x00" in col:
                        errors.append(f"{prefix}.value has an invalid column name")
                    if not _is_scalar_expected(val):
                        errors.append(f"{prefix}.value[{col!r}] must be a scalar value")
    return errors


def _validate_plan_structure(plan: Any, cfg: Config) -> list[str]:
    errors: list[str] = []
    if not isinstance(plan, dict):
        return ["plan must be an object"]
    declared = plan.get("plan_digest")
    if not _is_sha256_hex(declared):
        errors.append("plan_digest is missing or is not a 64-character lowercase hex digest")
    else:
        try:
            computed = _plan_digest(plan)
        except (TypeError, ValueError) as exc:
            errors.append(f"plan is not canonical-JSON serializable: {type(exc).__name__}")
        else:
            if declared != computed:
                errors.append("plan_digest does not match canonical plan content (plan tampered or stale)")
    plan_kind = plan.get("plan_kind")
    if plan_kind not in _PLAN_KINDS:
        errors.append(f"plan_kind must be one of {', '.join(_PLAN_KINDS)}")
    files = plan.get("files")
    if not isinstance(files, list):
        errors.append("plan files must be a list")
    else:
        seen: set[str] = set()
        for index, item in enumerate(files):
            prefix = f"plan files[{index}]"
            if not isinstance(item, dict):
                errors.append(f"{prefix} must be an object")
                continue
            path = item.get("path")
            if not isinstance(path, str):
                errors.append(f"{prefix}.path must be a string")
                continue
            try:
                rel = validate_active_relpath(path, cfg.migrations_rel)
            except ScopeError as exc:
                errors.append(f"{prefix}.path rejected: {exc}")
                continue
            if rel in seen:
                errors.append(f"{prefix}.path is duplicated: {rel}")
            seen.add(rel)
            action = item.get("action")
            if action not in ("modify", "delete", "create"):
                errors.append(f"{prefix}.action must be modify, delete or create")
            before = item.get("before_sha256")
            after = item.get("after_sha256")
            if before is not None and not _is_sha256_hex(before):
                errors.append(f"{prefix}.before_sha256 must be null or a sha256 hex digest")
            if after is not None and not _is_sha256_hex(after):
                errors.append(f"{prefix}.after_sha256 must be null or a sha256 hex digest")
            if action == "create":
                if before is not None:
                    errors.append(f"{prefix} create action must have before_sha256 null")
                if not _is_sha256_hex(after):
                    errors.append(f"{prefix} create action requires after_sha256")
            elif action == "delete":
                if not _is_sha256_hex(before):
                    errors.append(f"{prefix} delete action requires before_sha256")
                if after is not None:
                    errors.append(f"{prefix} delete action must have after_sha256 null")
            elif action == "modify":
                if not _is_sha256_hex(before) or not _is_sha256_hex(after):
                    errors.append(f"{prefix} modify action requires before_sha256 and after_sha256")
        before_hashes = plan.get("before_hashes")
        after_hashes = plan.get("after_hashes")
        if before_hashes is not None and not isinstance(before_hashes, dict):
            errors.append("plan before_hashes must be an object")
        if after_hashes is not None and not isinstance(after_hashes, dict):
            errors.append("plan after_hashes must be an object")
        if isinstance(before_hashes, dict) and isinstance(files, list):
            for item in files:
                if not isinstance(item, dict) or not isinstance(item.get("path"), str):
                    continue
                rel = item["path"].replace("\\", "/")
                if rel in before_hashes and before_hashes[rel] != item.get("before_sha256"):
                    errors.append(f"before_hashes entry disagrees with file before_sha256 for {rel}")
        if isinstance(after_hashes, dict) and isinstance(files, list):
            for item in files:
                if not isinstance(item, dict) or not isinstance(item.get("path"), str):
                    continue
                rel = item["path"].replace("\\", "/")
                if rel in after_hashes and after_hashes[rel] != item.get("after_sha256"):
                    errors.append(f"after_hashes entry disagrees with file after_sha256 for {rel}")
    manifest = plan.get("expected_differences")
    manifest_errors = validate_expected_differences(manifest)
    errors.extend(manifest_errors)
    if plan_kind == "consolidation" and isinstance(manifest, list) and manifest:
        errors.append("pure consolidation plans must declare empty expected_differences")
    if not isinstance(plan.get("active_corpus_digest"), str) or not _is_sha256_hex(plan.get("active_corpus_digest")):
        errors.append("plan active_corpus_digest must be a sha256 hex digest")
    if not isinstance(plan.get("config_fingerprint"), str) or not plan.get("config_fingerprint"):
        errors.append("plan config_fingerprint must be a nonempty string")
    return errors


def _editing_module() -> Any:
    try:
        from . import editing  # lazy cross-module dependency
    except ImportError as exc:
        raise VerificationError(
            "editing_unavailable",
            "editing module is unavailable for plan file materialization",
            exit_code=5,
        ) from exc
    return editing


def _read_active_file(relpath: str, cfg: Config) -> bytes | None:
    rel = validate_active_relpath(relpath, cfg.migrations_rel)
    full = cfg.repo_root / rel
    # Reject symlinks on the active path itself and final component.
    current = cfg.repo_root
    for part in Path(rel).parts:
        current = current / part
        if current.is_symlink():
            raise ScopeError(f"symlink rejected in active path: {rel}")
    try:
        if full.is_dir():
            raise ScopeError(f"active path is a directory: {rel}")
        return full.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise VerificationError(
            "active_file_unreadable", f"cannot read {rel}: {type(exc).__name__}", exit_code=2
        ) from exc


def _materialize_plan(plan: dict[str, Any], cfg: Config) -> dict[str, bytes | None]:
    editing = _editing_module()
    materializer = getattr(editing, "materialize_plan", None)
    if not callable(materializer):
        raise VerificationError(
            "editing_unavailable",
            "editing.materialize_plan is unavailable for plan file validation",
            exit_code=5,
        )

    def read_current(relpath: str) -> bytes | None:
        return _read_active_file(relpath, cfg)

    try:
        result = materializer(plan, read_current)
    except VerificationError:
        raise
    except Exception as exc:  # algorithm/profile error; never contains secrets
        raise VerificationError(
            "plan_materialization_failed",
            f"plan file materialization failed: {type(exc).__name__}: {str(exc)[:200]}",
            exit_code=1,
        ) from exc
    if not isinstance(result, dict):
        raise VerificationError(
            "plan_materialization_failed", "editing.materialize_plan did not return a mapping", exit_code=1
        )
    normalized: dict[str, bytes | None] = {}
    for path, value in result.items():
        if not isinstance(path, str):
            raise VerificationError(
                "plan_materialization_failed", "materialized path is not a string", exit_code=1
            )
        try:
            rel = validate_active_relpath(path, cfg.migrations_rel)
        except ScopeError as exc:
            raise VerificationError(
                "plan_materialization_failed", f"materialized path rejected: {exc}", exit_code=1
            ) from exc
        if value is not None and not isinstance(value, bytes):
            raise VerificationError(
                "plan_materialization_failed",
                f"materialized value for {rel} is not bytes or null",
                exit_code=1,
            )
        normalized[rel] = value
    return normalized


def _descriptor_from_original(migration: Any) -> dict[str, Any]:
    return {
        "relpath": migration.relpath,
        "filename": migration.filename,
        "native_id": migration.native_id,
        "stream": migration.stream,
        "sha256": migration.sha256,
        "source_path": migration.path,
        "data": None,
    }


def _descriptor_bytes(descriptor: dict[str, Any]) -> bytes:
    data = descriptor.get("data")
    if data is not None:
        return data
    path = descriptor.get("source_path")
    if not path:
        raise VerificationError("candidate_read_failed", "migration descriptor has no content", exit_code=1)
    try:
        return Path(path).read_bytes()
    except OSError as exc:
        raise VerificationError(
            "candidate_read_failed",
            f"cannot read migration {descriptor.get('relpath', '')}: {type(exc).__name__}",
            exit_code=2,
        ) from exc


def _corpus_digest_from_descriptors(descriptors: Iterable[dict[str, Any]]) -> str:
    payload = "".join(
        f"{d['relpath']}\0{d['sha256']}\n" for d in sorted(descriptors, key=lambda x: x["relpath"])
    )
    return sha256_text(payload)


def _build_candidate_descriptors(
    discovered: Any,
    materialized: dict[str, bytes | None],
    cfg: Config,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    by_rel: dict[str, dict[str, Any]] = {
        m.relpath: _descriptor_from_original(m) for m in discovered.migrations
    }
    mismatches: list[dict[str, Any]] = []
    for raw_path, value in materialized.items():
        try:
            rel = validate_active_relpath(raw_path, cfg.migrations_rel)
        except ScopeError as exc:
            mismatches.append(
                {
                    "kind": "materialized_path_invalid",
                    "path": str(raw_path),
                    "message": str(exc),
                }
            )
            continue
        if value is None:
            by_rel.pop(rel, None)
            continue
        filename = rel.rsplit("/", 1)[-1]
        match = _NATIVE_FILENAME.match(filename)
        if not match:
            mismatches.append(
                {
                    "kind": "materialized_path_not_a_migration",
                    "path": rel,
                    "message": "created materialized file does not match native migration naming",
                }
            )
            continue
        if filename.endswith("_db_updates.sql"):
            mismatches.append(
                {
                    "kind": "materialized_path_not_a_migration",
                    "path": rel,
                    "message": "generated merge file is not an active migration",
                }
            )
            continue
        native_id, stream = match.group(1), match.group(2)
        entry = by_rel.get(rel)
        if entry is None:
            entry = {
                "relpath": rel,
                "filename": filename,
                "native_id": native_id,
                "stream": stream,
                "sha256": "",
                "source_path": None,
                "data": None,
            }
        entry["sha256"] = sha256_bytes(value)
        entry["data"] = value
        entry["source_path"] = None
        by_rel[rel] = entry
    ordered = sorted(by_rel.values(), key=lambda d: (STREAMS.index(d["stream"]), d["filename"]))
    return ordered, mismatches


def _plan_static_checks(
    plan: dict[str, Any],
    cfg: Config,
    *,
    materialize: bool = True,
) -> dict[str, Any]:
    """Check current hashes and materialize plan files when editing is available.

    Raises ``VerificationError`` for infrastructure/unavailable dependencies;
    returns a result dictionary with ``mismatches`` for static mismatches.
    """
    from .discovery import discover  # lazy: avoid circular import overhead

    discovered = discover(cfg)
    corpus_digest = discovered.corpus_digest()
    mismatches: list[dict[str, Any]] = []
    if plan.get("active_corpus_digest") != corpus_digest:
        mismatches.append(
            {
                "kind": "active_corpus_digest_mismatch",
                "message": "plan active_corpus_digest does not match the current active corpus",
                "plan": plan.get("active_corpus_digest"),
                "current": corpus_digest,
            }
        )
    if plan.get("config_fingerprint") != cfg.config_fingerprint:
        mismatches.append(
            {
                "kind": "config_fingerprint_mismatch",
                "message": "plan config_fingerprint does not match the current configuration",
            }
        )

    files = plan.get("files") if isinstance(plan.get("files"), list) else []
    plan_paths: set[str] = set()
    for item in files:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            continue
        try:
            rel = validate_active_relpath(item["path"], cfg.migrations_rel)
        except ScopeError:
            continue
        plan_paths.add(rel)
        action = item.get("action")
        try:
            current_bytes = _read_active_file(rel, cfg)
        except ScopeError as exc:
            raise VerificationError(
                "scope_rejected", f"active path rejected during static check: {exc}", exit_code=4
            ) from exc
        before_expected = item.get("before_sha256")
        if action == "create":
            if current_bytes is not None:
                mismatches.append(
                    {
                        "kind": "before_hash_mismatch",
                        "path": rel,
                        "message": "plan creates a file that already exists",
                    }
                )
        else:
            if current_bytes is None:
                mismatches.append(
                    {
                        "kind": "before_hash_mismatch",
                        "path": rel,
                        "message": "plan expects an existing file that is missing",
                    }
                )
            elif isinstance(before_expected, str) and sha256_bytes(current_bytes) != before_expected:
                mismatches.append(
                    {
                        "kind": "before_hash_mismatch",
                        "path": rel,
                        "message": "current active file hash differs from plan before_sha256",
                        "expected": before_expected,
                        "actual": sha256_bytes(current_bytes),
                    }
                )

    materialized: dict[str, bytes | None] = {}
    if materialize:
        try:
            materialized = _materialize_plan(plan, cfg)
        except VerificationError as exc:
            if exc.code == "editing_unavailable":
                raise
            if exc.code == "plan_materialization_failed":
                mismatches.append(
                    {"kind": "plan_materialization_failed", "message": exc.message}
                )
                materialized = {}
            else:
                raise
        if materialized:
            for rel in sorted(plan_paths):
                if rel not in materialized:
                    mismatches.append(
                        {
                            "kind": "materialized_path_missing",
                            "path": rel,
                            "message": "editing.materialize_plan did not return the declared plan path",
                        }
                    )
            for rel, value in sorted(materialized.items()):
                item = next(
                    (
                        f
                        for f in files
                        if isinstance(f, dict)
                        and isinstance(f.get("path"), str)
                        and validate_active_relpath(f["path"], cfg.migrations_rel) == rel
                    ),
                    None,
                )
                if item is None:
                    # Extra materialized entries are only acceptable as no-op
                    # copies of current active files.
                    try:
                        current = _read_active_file(rel, cfg)
                    except (ScopeError, VerificationError):
                        current = None
                    if value != current:
                        mismatches.append(
                            {
                                "kind": "unexpected_materialized_change",
                                "path": rel,
                                "message": "materializer returned an undeclared changed path",
                            }
                        )
                    continue
                action = item.get("action")
                after_expected = item.get("after_sha256")
                if action == "delete":
                    if value is not None:
                        mismatches.append(
                            {
                                "kind": "after_hash_mismatch",
                                "path": rel,
                                "message": "delete action materialized to non-null content",
                            }
                        )
                else:
                    if value is None:
                        mismatches.append(
                            {
                                "kind": "after_hash_mismatch",
                                "path": rel,
                                "message": "non-delete action materialized to deletion",
                            }
                        )
                    elif isinstance(after_expected, str) and sha256_bytes(value) != after_expected:
                        mismatches.append(
                            {
                                "kind": "after_hash_mismatch",
                                "path": rel,
                                "message": "materialized bytes hash differs from plan after_sha256",
                                "expected": after_expected,
                                "actual": sha256_bytes(value),
                            }
                        )
    return {
        "discovered": discovered,
        "current_corpus_digest": corpus_digest,
        "mismatches": mismatches,
        "materialized": materialized,
    }


# ---------------------------------------------------------------------------
# Observation snapshots and comparison helpers
# ---------------------------------------------------------------------------


def normalize_show_create(text: str, database: str | None = None) -> str:
    """Normalize SHOW CREATE output for cross-database comparison."""
    if text is None:
        return ""
    normalized = str(text).replace("\r\n", "\n").replace("\r", "\n")
    if database:
        normalized = normalized.replace(database, "@DB@")
    # AUTO_INCREMENT table-option state is compared separately.
    normalized = re.sub(r"\s+AUTO_INCREMENT=\d+", "", normalized)
    lines = [line.rstrip() for line in normalized.split("\n")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def _snapshot_metadata_digest(snapshot: dict[str, Any]) -> str:
    payload = {
        "tables": snapshot.get("tables", {}),
        "views": snapshot.get("views", []),
        "triggers": snapshot.get("triggers", []),
        "routines": snapshot.get("routines", []),
        "events": snapshot.get("events", []),
    }
    return sha256_text(canonical_json(payload))


def _query_tsv(profile: dict[str, Any], cfg: Config, database: str, sql: str) -> list[list[str]]:
    return _parse_tsv_output(_query_rows_raw(profile, cfg, database, sql))


def _show_create(profile: dict[str, Any], cfg: Config, database: str, sql: str) -> str:
    stdout = _query_rows_raw(profile, cfg, database, sql).strip("\r\n")
    if not stdout:
        return ""
    lines = stdout.split("\n")
    first = lines[0]
    fields = first.split("\t")
    if len(fields) >= 2:
        return _decode_batch_field(fields[1])
    return _decode_batch_field(first)


def _normalize_definition(value: Any, database: str) -> str:
    if value is None:
        return ""
    text = str(value).replace("\r\n", "\n").replace("\r", "\n").replace(database, "@DB@")
    return re.sub(r"\s+", " ", text).strip()


def observe_database(
    profile: dict[str, Any],
    cfg: Config,
    database: str,
    stream: str,
) -> dict[str, Any]:
    """Observe schema metadata and exact row multisets for one database."""
    db_literal = _quote_str(database)
    table_rows = _query_tsv(
        profile,
        cfg,
        database,
        "SELECT TABLE_NAME, TABLE_TYPE, IFNULL(ENGINE,''), IFNULL(TABLE_COLLATION,''), "
        "IFNULL(AUTO_INCREMENT,'') FROM information_schema.TABLES "
        f"WHERE TABLE_SCHEMA = {db_literal} ORDER BY TABLE_NAME",
    )
    column_rows = _query_tsv(
        profile,
        cfg,
        database,
        "SELECT TABLE_NAME, COLUMN_NAME, ORDINAL_POSITION, IFNULL(COLUMN_DEFAULT,''), "
        "IS_NULLABLE, COLUMN_TYPE, DATA_TYPE, IFNULL(CHARACTER_SET_NAME,''), "
        "IFNULL(COLLATION_NAME,''), COLUMN_KEY, EXTRA, IFNULL(COLUMN_COMMENT,'') "
        f"FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = {db_literal} "
        "ORDER BY TABLE_NAME, ORDINAL_POSITION",
    )
    index_rows = _query_tsv(
        profile,
        cfg,
        database,
        "SELECT TABLE_NAME, INDEX_NAME, NON_UNIQUE, SEQ_IN_INDEX, IFNULL(COLUMN_NAME,''), "
        "IFNULL(SUB_PART,''), NULLABLE, INDEX_TYPE, IFNULL(INDEX_COMMENT,'') "
        f"FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = {db_literal} "
        "ORDER BY TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX",
    )
    constraint_rows = _query_tsv(
        profile,
        cfg,
        database,
        "SELECT TABLE_NAME, CONSTRAINT_NAME, CONSTRAINT_TYPE, IFNULL(ENFORCED,'') "
        f"FROM information_schema.TABLE_CONSTRAINTS WHERE TABLE_SCHEMA = {db_literal} "
        "ORDER BY TABLE_NAME, CONSTRAINT_NAME, CONSTRAINT_TYPE",
    )
    key_usage_rows = _query_tsv(
        profile,
        cfg,
        database,
        "SELECT TABLE_NAME, CONSTRAINT_NAME, COLUMN_NAME, ORDINAL_POSITION, "
        "IFNULL(REFERENCED_TABLE_NAME,''), IFNULL(REFERENCED_COLUMN_NAME,'') "
        f"FROM information_schema.KEY_COLUMN_USAGE WHERE TABLE_SCHEMA = {db_literal} "
        "ORDER BY TABLE_NAME, CONSTRAINT_NAME, ORDINAL_POSITION",
    )
    referential_rows = _query_tsv(
        profile,
        cfg,
        database,
        "SELECT CONSTRAINT_NAME, TABLE_NAME, IFNULL(REFERENCED_TABLE_NAME,''), MATCH_OPTION, "
        "UPDATE_RULE, DELETE_RULE FROM information_schema.REFERENTIAL_CONSTRAINTS "
        f"WHERE CONSTRAINT_SCHEMA = {db_literal} ORDER BY CONSTRAINT_NAME",
    )
    trigger_rows = _query_tsv(
        profile,
        cfg,
        database,
        "SELECT TRIGGER_NAME, EVENT_MANIPULATION, EVENT_OBJECT_TABLE, ACTION_STATEMENT, "
        "ACTION_TIMING, ACTION_ORDER, IFNULL(ACTION_CONDITION,''), SQL_MODE, DEFINER "
        f"FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA = {db_literal} "
        "ORDER BY TRIGGER_NAME",
    )
    routine_rows = _query_tsv(
        profile,
        cfg,
        database,
        "SELECT ROUTINE_NAME, ROUTINE_TYPE, IFNULL(DTD_IDENTIFIER,''), "
        "IFNULL(ROUTINE_DEFINITION,''), IS_DETERMINISTIC, SQL_DATA_ACCESS, "
        "SECURITY_TYPE, SQL_MODE, DEFINER FROM information_schema.ROUTINES "
        f"WHERE ROUTINE_SCHEMA = {db_literal} ORDER BY ROUTINE_TYPE, ROUTINE_NAME",
    )
    event_rows = _query_tsv(
        profile,
        cfg,
        database,
        "SELECT EVENT_NAME, IFNULL(EVENT_DEFINITION,''), EVENT_TYPE, IFNULL(EXECUTE_AT,''), "
        "IFNULL(INTERVAL_VALUE,''), IFNULL(INTERVAL_FIELD,''), STATUS, ON_COMPLETION, "
        "SQL_MODE, TIME_ZONE, DEFINER FROM information_schema.EVENTS "
        f"WHERE EVENT_SCHEMA = {db_literal} ORDER BY EVENT_NAME",
    )

    columns_by_table: dict[str, list[list[str]]] = {}
    for row in column_rows:
        if len(row) >= 12:
            columns_by_table.setdefault(row[0], []).append(row)
    indexes_by_table: dict[str, list[list[str]]] = {}
    for row in index_rows:
        if row:
            indexes_by_table.setdefault(row[0], []).append(row)
    constraints_by_table: dict[str, list[list[str]]] = {}
    for row in constraint_rows:
        if row:
            constraints_by_table.setdefault(row[0], []).append(row)
    key_usage_by_table: dict[str, list[list[str]]] = {}
    for row in key_usage_rows:
        if row:
            key_usage_by_table.setdefault(row[0], []).append(row)
    referential_by_table: dict[str, list[list[str]]] = {}
    for row in referential_rows:
        if len(row) >= 2:
            referential_by_table.setdefault(row[1], []).append(row)

    tables: dict[str, Any] = {}
    views: list[list[str]] = []
    for row in table_rows:
        if len(row) < 5:
            continue
        name, table_type, engine, collation, auto_inc_raw = row[:5]
        if table_type == "VIEW":
            create_view = normalize_show_create(
                _show_create(profile, cfg, database, f"SHOW CREATE VIEW {_quote_ident(name)}"),
                database,
            )
            views.append([name, create_view])
            continue
        auto_increment: int | str | None = None
        if auto_inc_raw not in ("", "NULL"):
            try:
                auto_increment = int(auto_inc_raw)
            except ValueError:
                auto_increment = auto_inc_raw
        cols = columns_by_table.get(name, [])
        col_names = [col[1] for col in cols]
        data_types = {col[1]: col[6] if len(col) > 6 else "" for col in cols}
        exprs = [
            _column_select_expr(col_name, data_types.get(col_name, "")) for col_name in col_names
        ]
        rows_counter: Counter[str] = Counter()
        if exprs:
            select_sql = f"SELECT {', '.join(exprs)} FROM {_quote_ident(name)}"
            raw_out = _query_rows_raw(profile, cfg, database, select_sql)
            for line in raw_out.split("\n"):
                if line.endswith("\r"):
                    line = line[:-1]
                if line == "":
                    # An empty table produces no lines; a single-column empty
                    # string row is still prefixed V:/N: and not empty.
                    continue
                rows_counter[line] += 1
        rows_sorted = sorted(rows_counter.items())
        row_digest = sha256_text("".join(f"{count}\0{line}\n" for line, count in rows_sorted))
        create_table = normalize_show_create(
            _show_create(profile, cfg, database, f"SHOW CREATE TABLE {_quote_ident(name)}"),
            database,
        )
        constraint_bundle = [
            constraints_by_table.get(name, []),
            key_usage_by_table.get(name, []),
            referential_by_table.get(name, []),
        ]
        tables[name] = {
            "table_type": table_type,
            "engine": engine,
            "collation": collation,
            "auto_increment": auto_increment,
            "create": create_table,
            "columns": cols,
            "indexes": indexes_by_table.get(name, []),
            "constraints": constraint_bundle,
            "column_names": col_names,
            "column_types": data_types,
            "rows": rows_counter,
            "row_count": sum(rows_counter.values()),
            "row_digest": row_digest,
        }

    normalized_triggers = []
    for row in trigger_rows:
        normalized_triggers.append(
            [
                row[0],
                row[1],
                row[2],
                _normalize_definition(row[3] if len(row) > 3 else "", database),
                row[4] if len(row) > 4 else "",
                row[5] if len(row) > 5 else "",
                _normalize_definition(row[6] if len(row) > 6 else "", database),
                row[7] if len(row) > 7 else "",
                row[8] if len(row) > 8 else "",
            ]
        )
    normalized_routines = []
    for row in routine_rows:
        normalized_routines.append(
            [
                row[0],
                row[1] if len(row) > 1 else "",
                row[2] if len(row) > 2 else "",
                _normalize_definition(row[3] if len(row) > 3 else "", database),
                *[row[i] if len(row) > i else "" for i in range(4, 9)],
            ]
        )
    normalized_events = []
    for row in event_rows:
        normalized_events.append(
            [
                row[0] if row else "",
                _normalize_definition(row[1] if len(row) > 1 else "", database),
                *[row[i] if len(row) > i else "" for i in range(2, 11)],
            ]
        )
    views.sort(key=lambda item: item[0])
    return {
        "stream": stream,
        "tables": tables,
        "views": views,
        "triggers": sorted(normalized_triggers, key=lambda r: r[0] if r else ""),
        "routines": sorted(normalized_routines, key=lambda r: (r[1] if len(r) > 1 else "", r[0] if r else "")),
        "events": sorted(normalized_events, key=lambda r: r[0] if r else ""),
    }


def _decoded_row_samples(counter: Counter[str], columns: list[str], limit: int = 5) -> list[dict[str, Any]]:
    samples: list[dict[str, Any]] = []
    for line, count in sorted(counter.items())[:limit]:
        row = _decode_row_line(line, columns)
        # Cap long values for evidence readability.
        row = {k: (v[:120] if isinstance(v, str) and len(v) > 120 else v) for k, v in row.items()}
        samples.append({"row": row, "count": count})
    return samples


def compare_snapshots(original: dict[str, Any], candidate: dict[str, Any], database: str) -> dict[str, Any]:
    """Compare two observation snapshots; returns diffs and row multiset deltas."""
    diffs: list[dict[str, Any]] = []
    row_differences: dict[str, Any] = {}
    orig_tables = original.get("tables", {})
    cand_tables = candidate.get("tables", {})
    for name in sorted(set(orig_tables) | set(cand_tables)):
        if name not in orig_tables:
            diffs.append(
                {
                    "database": database,
                    "table": name,
                    "kind": "table_missing_in_original",
                    "explained": False,
                }
            )
            continue
        if name not in cand_tables:
            diffs.append(
                {
                    "database": database,
                    "table": name,
                    "kind": "table_missing_in_candidate",
                    "explained": False,
                }
            )
            continue
        ot = orig_tables[name]
        ct = cand_tables[name]
        if ot.get("create") != ct.get("create"):
            diffs.append(
                {
                    "database": database,
                    "table": name,
                    "kind": "schema_mismatch",
                    "original_create_sha256": sha256_text(str(ot.get("create", ""))),
                    "candidate_create_sha256": sha256_text(str(ct.get("create", ""))),
                    "explained": False,
                }
            )
        if ot.get("auto_increment") != ct.get("auto_increment"):
            diffs.append(
                {
                    "database": database,
                    "table": name,
                    "kind": "auto_increment_mismatch",
                    "original": ot.get("auto_increment"),
                    "candidate": ct.get("auto_increment"),
                    "explained": False,
                }
            )
        if ot.get("columns") != ct.get("columns"):
            diffs.append(
                {
                    "database": database,
                    "table": name,
                    "kind": "columns_mismatch",
                    "explained": False,
                }
            )
        if ot.get("indexes") != ct.get("indexes"):
            diffs.append(
                {
                    "database": database,
                    "table": name,
                    "kind": "indexes_mismatch",
                    "explained": False,
                }
            )
        if ot.get("constraints") != ct.get("constraints"):
            diffs.append(
                {
                    "database": database,
                    "table": name,
                    "kind": "constraints_mismatch",
                    "explained": False,
                }
            )
        orig_rows: Counter[str] = Counter(ot.get("rows") or {})
        cand_rows: Counter[str] = Counter(ct.get("rows") or {})
        orig_only = orig_rows - cand_rows
        cand_only = cand_rows - orig_rows
        if orig_only or cand_only:
            cols = list(ct.get("column_names") or ot.get("column_names") or [])
            diffs.append(
                {
                    "database": database,
                    "table": name,
                    "kind": "row_multiset_mismatch",
                    "original_only_count": sum(orig_only.values()),
                    "candidate_only_count": sum(cand_only.values()),
                    "original_only_examples": _decoded_row_samples(orig_only, cols),
                    "candidate_only_examples": _decoded_row_samples(cand_only, cols),
                    "explained": False,
                }
            )
            row_differences[name] = {
                "original_only": orig_only,
                "candidate_only": cand_only,
                "column_names": cols,
            }
    for key, kind in (
        ("views", "views_mismatch"),
        ("triggers", "triggers_mismatch"),
        ("routines", "routines_mismatch"),
        ("events", "events_mismatch"),
    ):
        if original.get(key, []) != candidate.get(key, []):
            diffs.append({"database": database, "table": None, "kind": kind, "explained": False})
    return {
        "database": database,
        "diffs": diffs,
        "row_differences": row_differences,
        "identical": not diffs,
    }


def snapshot_summary(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Return compact JSON-safe observation evidence without row contents."""
    tables_summary: dict[str, Any] = {}
    for name, table in sorted(snapshot.get("tables", {}).items()):
        tables_summary[name] = {
            "auto_increment": table.get("auto_increment"),
            "create_sha256": sha256_text(str(table.get("create", ""))),
            "columns_sha256": sha256_text(canonical_json(table.get("columns", []))),
            "indexes_sha256": sha256_text(canonical_json(table.get("indexes", []))),
            "constraints_sha256": sha256_text(canonical_json(table.get("constraints", []))),
            "row_count": table.get("row_count", sum((table.get("rows") or {}).values())),
            "row_multiset_digest": table.get("row_digest", ""),
        }
    return {
        "stream": snapshot.get("stream"),
        "tables": tables_summary,
        "rows_total": sum(item["row_count"] for item in tables_summary.values()),
        "views_sha256": sha256_text(canonical_json(snapshot.get("views", []))),
        "triggers_sha256": sha256_text(canonical_json(snapshot.get("triggers", []))),
        "routines_sha256": sha256_text(canonical_json(snapshot.get("routines", []))),
        "events_sha256": sha256_text(canonical_json(snapshot.get("events", []))),
        "metadata_sha256": _snapshot_metadata_digest(snapshot),
    }


# ---------------------------------------------------------------------------
# Expected differences matching
# ---------------------------------------------------------------------------


def _expected_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return str(value)
    return str(value)


def _row_satisfies(row: dict[str, str | None], expected_cols: dict[str, Any]) -> bool:
    for col, expected in expected_cols.items():
        want = _expected_text(expected)
        actual = row.get(col)
        if want is None:
            if actual is not None:
                return False
        elif actual != want:
            return False
    return True


def _manifest_expected_cols(entry: dict[str, Any]) -> dict[str, Any]:
    kind = entry.get("kind", "row_value")
    value = entry.get("value") if "value" in entry else entry.get("expected")
    column = entry.get("column")
    if kind == "row_value":
        if column is not None:
            return {column: value}
        return dict(value)
    if value is None:
        return {}
    if column is not None:
        return {column: value}
    return dict(value)


def _rows_index(
    snapshot: dict[str, Any],
    table: str,
    key_columns: list[str],
) -> dict[tuple[str | None, ...], list[tuple[str, dict[str, str | None]]]] | None:
    table_data = snapshot.get("tables", {}).get(table)
    if table_data is None:
        return None
    columns = list(table_data.get("column_names") or [])
    if any(col not in columns for col in key_columns):
        return None
    index: dict[tuple[str | None, ...], list[tuple[str, dict[str, str | None]]]] = {}
    for line, count in (table_data.get("rows") or Counter()).items():
        decoded = _decode_row_line(line, columns)
        key = tuple(decoded.get(col) for col in key_columns)
        for _ in range(int(count)):
            index.setdefault(key, []).append((line, decoded))
    return index


def _consume(counter: Counter[str] | None, line: str) -> bool:
    if counter is None:
        return False
    if counter.get(line, 0) > 0:
        counter[line] -= 1
        if counter[line] <= 0:
            del counter[line]
        return True
    return False


def evaluate_stream_differences(
    stream: str,
    original_snapshot: dict[str, Any],
    candidate_snapshot: dict[str, Any],
    manifest_with_indices: list[tuple[int, dict[str, Any]]],
) -> dict[str, Any]:
    """Compare one stream and match observed diffs against manifest entries."""
    comparison = compare_snapshots(original_snapshot, candidate_snapshot, stream)
    diffs = comparison["diffs"]
    row_diffs = comparison["row_differences"]
    remaining_orig: dict[str, Counter[str]] = {
        table: Counter(data["original_only"]) for table, data in row_diffs.items()
    }
    remaining_cand: dict[str, Counter[str]] = {
        table: Counter(data["candidate_only"]) for table, data in row_diffs.items()
    }
    stream_manifest = [
        (index, entry) for index, entry in manifest_with_indices if entry.get("database") == stream
    ]
    static_mismatches: list[dict[str, Any]] = []
    index_cache: dict[tuple[str, str], Any] = {}

    for entry_index, entry in stream_manifest:
        table = entry["table"]
        key_map = entry["key"]
        key_columns = sorted(key_map.keys())
        kind = entry.get("kind", "row_value")
        side = entry.get("side", "candidate")
        expected_cols = _manifest_expected_cols(entry)

        orig_cols = list(
            original_snapshot.get("tables", {}).get(table, {}).get("column_names") or []
        )
        cand_cols = list(
            candidate_snapshot.get("tables", {}).get(table, {}).get("column_names") or []
        )
        if table not in row_diffs or not (remaining_orig.get(table) or remaining_cand.get(table)):
            # Maybe a row diff exists but previous entry consumed it.
            static_mismatches.append(
                {
                    "kind": "expected_difference_not_observed",
                    "entry_index": entry_index,
                    "database": stream,
                    "table": table,
                    "key": key_map,
                    "message": "manifest entry does not correspond to any remaining runtime difference",
                }
            )
            continue
        available_cols = cand_cols or orig_cols
        missing_cols = [col for col in key_columns if col not in available_cols]
        missing_cols.extend(col for col in expected_cols if col not in available_cols)
        if missing_cols:
            static_mismatches.append(
                {
                    "kind": "expected_difference_invalid_column",
                    "entry_index": entry_index,
                    "database": stream,
                    "table": table,
                    "message": f"manifest references unknown column(s): {', '.join(sorted(set(missing_cols)))}",
                }
            )
            continue
        cache_key_o = (f"orig:{id(original_snapshot)}", table)
        cache_key_c = (f"cand:{id(candidate_snapshot)}", table)
        if cache_key_o not in index_cache:
            index_cache[cache_key_o] = _rows_index(original_snapshot, table, key_columns)
        if cache_key_c not in index_cache:
            index_cache[cache_key_c] = _rows_index(candidate_snapshot, table, key_columns)
        orig_index = index_cache[cache_key_o]
        cand_index = index_cache[cache_key_c]
        expected_key = tuple(_expected_text(key_map[col]) for col in key_columns)
        orig_matches = list((orig_index or {}).get(expected_key, []))
        cand_matches = list((cand_index or {}).get(expected_key, []))
        if len(orig_matches) > 1 or len(cand_matches) > 1:
            static_mismatches.append(
                {
                    "kind": "expected_difference_ambiguous_key",
                    "entry_index": entry_index,
                    "database": stream,
                    "table": table,
                    "key": key_map,
                    "message": "manifest key does not identify a unique row in both databases",
                }
            )
            continue
        orig_line = orig_matches[0][0] if orig_matches else None
        orig_row = orig_matches[0][1] if orig_matches else None
        cand_line = cand_matches[0][0] if cand_matches else None
        cand_row = cand_matches[0][1] if cand_matches else None
        matched = False
        reason = ""
        if kind == "row_only_candidate":
            if orig_matches:
                reason = "row exists in original database"
            elif cand_row is None:
                reason = "row is absent from candidate database"
            elif not _row_satisfies(cand_row, expected_cols):
                reason = "candidate row values do not match expected value"
            elif _consume(remaining_cand.get(table), cand_line or ""):
                matched = True
            else:
                reason = "candidate row was not part of the remaining row difference"
        elif kind == "row_only_original":
            if cand_matches:
                reason = "row exists in candidate database"
            elif orig_row is None:
                reason = "row is absent from original database"
            elif not _row_satisfies(orig_row, expected_cols):
                reason = "original row values do not match expected value"
            elif _consume(remaining_orig.get(table), orig_line or ""):
                matched = True
            else:
                reason = "original row was not part of the remaining row difference"
        else:  # row_value
            side_row = cand_row if side == "candidate" else orig_row
            side_line = cand_line if side == "candidate" else orig_line
            side_name = "candidate" if side == "candidate" else "original"
            if side_row is None:
                reason = f"row is absent from {side_name} database"
            elif not _row_satisfies(side_row, expected_cols):
                reason = f"{side_name} row values do not match expected value"
            elif sorted([orig_line] if orig_line is not None else []) == sorted(
                [cand_line] if cand_line is not None else []
            ):
                reason = "original and candidate rows are identical"
            else:
                consumed = False
                if orig_line is not None and _consume(remaining_orig.get(table), orig_line):
                    consumed = True
                if cand_line is not None and _consume(remaining_cand.get(table), cand_line):
                    consumed = True
                # For row_value only the expected side is required to exist;
                # the other side may be absent, or differ and is consumed too.
                if side_line is None:
                    consumed = False
                if consumed:
                    matched = True
                else:
                    reason = "difference was already explained or not present"
        if not matched:
            static_mismatches.append(
                {
                    "kind": "expected_difference_mismatch",
                    "entry_index": entry_index,
                    "database": stream,
                    "table": table,
                    "key": key_map,
                    "message": reason or "expected difference did not match runtime observation",
                }
            )

    mismatches: list[dict[str, Any]] = []
    # Non-row diffs are always unexplained (manifest entries describe rows).
    for diff in diffs:
        if diff["kind"] != "row_multiset_mismatch":
            entry = dict(diff)
            entry["explained"] = False
            mismatches.append(
                {
                    "kind": diff["kind"],
                    "database": stream,
                    "table": diff.get("table"),
                    "message": "schema/metadata difference has no expected-differences allowance",
                }
            )
    explained_tables: set[str] = set()
    for table, data in row_diffs.items():
        rem_o = remaining_orig.get(table, Counter())
        rem_c = remaining_cand.get(table, Counter())
        total_remaining = sum(rem_o.values()) + sum(rem_c.values())
        if total_remaining == 0:
            explained_tables.add(table)
        else:
            cols = data.get("column_names", [])
            mismatches.append(
                {
                    "kind": "unexplained_row_difference",
                    "database": stream,
                    "table": table,
                    "original_only_count": sum(rem_o.values()),
                    "candidate_only_count": sum(rem_c.values()),
                    "original_only_examples": _decoded_row_samples(rem_o, cols),
                    "candidate_only_examples": _decoded_row_samples(rem_c, cols),
                    "message": "row multiset difference is not covered by expected_differences",
                }
            )
    observed = []
    for diff in diffs:
        copy = dict(diff)
        if diff["kind"] == "row_multiset_mismatch":
            copy["explained"] = diff.get("table") in explained_tables
        else:
            copy["explained"] = False
        observed.append(copy)
    mismatches.extend(static_mismatches)
    return {
        "observed_differences": observed,
        "mismatches": mismatches,
        "static_vs_runtime_mismatches": static_mismatches,
        "comparison": comparison,
    }


# ---------------------------------------------------------------------------
# Corpus application (MariaDB harness)
# ---------------------------------------------------------------------------


def _delimiter_for_statements(statements: Iterable[Any]) -> str:
    joined = "\n".join(getattr(stmt, "text", str(stmt)) for stmt in statements)
    for _ in range(16):
        token = f"__MI_VERIFY_{secrets.token_hex(6).upper()}__"
        if token not in joined:
            return token
    raise VerificationError("delimiter_failed", "could not choose a safe SQL client delimiter", exit_code=5)


def _client_statement_script(statements: list[Any]) -> bytes:
    delim = _delimiter_for_statements(statements)
    parts: list[str] = [f"DELIMITER {delim}\n"]
    for stmt in statements:
        text = getattr(stmt, "text", str(stmt)).strip()
        if not text:
            continue
        parts.append(text)
        if not text.endswith("\n"):
            parts.append("\n")
        parts.append(delim + "\n")
    parts.append("DELIMITER ;\n")
    return "".join(parts).encode("utf-8")


def _apply_stream_client_emulation(
    profile: dict[str, Any],
    cfg: Config,
    database: str,
    migrations: list[dict[str, Any]],
) -> dict[str, Any]:
    from .sqlsplit import split_native  # lazy import

    prefix = _effective_prefix_from_profile(profile)
    _validate_disposable_database(database, prefix)
    _ensure_ledger_table(profile, cfg, database)
    ledger_out = _query_rows_raw(profile, cfg, database, "SELECT `id` FROM `migrations`;")
    applied_ids = {
        line.strip() for line in ledger_out.splitlines() if line.strip()
    }
    ordered = sorted(migrations, key=lambda d: d["filename"])
    applied = 0
    skipped = 0
    for migration in ordered:
        native_id = str(migration["native_id"])
        if native_id in applied_ids:
            skipped += 1
            continue
        data = _descriptor_bytes(migration)
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise VerificationError(
                "migration_encoding_failed",
                f"migration {migration['relpath']} is not valid UTF-8",
                exit_code=1,
            ) from exc
        statements = split_native(text)
        script = _client_statement_script(statements)
        try:
            run_client(
                profile,
                cfg,
                stdin_bytes=script,
                database=database,
                check=True,
            )
        except VerificationError as exc:
            raise VerificationError(
                "migration_apply_failed",
                f"failed applying {migration['relpath']} to disposable database {database}: {exc.message}",
                exit_code=exc.exit_code if exc.exit_code in (5,) else 1,
            ) from exc
        ledger_sql = (
            "INSERT IGNORE INTO `migrations` (`id`) VALUES "
            f"({_quote_str(native_id)});"
        )
        run_client(profile, cfg, sql=ledger_sql, database=database, check=True)
        applied_ids.add(native_id)
        applied += 1
    return {"runner_mode": "client-emulation", "applied": applied, "skipped": skipped}


def _mangosd_config_text(
    profile: dict[str, Any],
    databases_by_stream: dict[str, str],
    migrations_dir: Path,
) -> str:
    host = profile.get("host") or DEFAULT_HOST
    port = profile.get("port") or DEFAULT_PORT
    user = profile.get("user") or ""
    secret = _password_value(profile)
    lines = [
        f"LoginDatabase.Info = \"{host};{port};{user};{secret};{databases_by_stream['logon']}\"",
        f"WorldDatabase.Info = \"{host};{port};{user};{secret};{databases_by_stream['world']}\"",
        f"CharacterDatabase.Info = \"{host};{port};{user};{secret};{databases_by_stream['characters']}\"",
        f"LogsDatabase.Info = \"{host};{port};{user};{secret};{databases_by_stream['logs']}\"",
        "Database.AutoUpdate.Enabled = 0",
        "Database.AutoUpdate.Migrations.Enabled = 1",
        f"Database.AutoUpdate.MigrationsDir = \"{migrations_dir.as_posix()}\"",
        "",
    ]
    return "\n".join(lines)


def _apply_side_mangosd(
    profile: dict[str, Any],
    cfg: Config,
    databases_by_stream: dict[str, str],
    migrations: list[dict[str, Any]],
    label: str,
) -> dict[str, Any]:
    prefix = _effective_prefix_from_profile(profile)
    for database in databases_by_stream.values():
        _validate_disposable_database(database, prefix)
        _ensure_ledger_table(profile, cfg, database)
    runner_command = profile.get("runner_command")
    if not runner_command:
        raise VerificationError(
            "runner_command_missing", "runner_mode mangosd requires runner_command", exit_code=5
        )
    exe = _resolve_executable(str(runner_command), cfg)
    if not exe:
        raise VerificationError(
            "runner_command_missing", f"runner_command not found: {runner_command}", exit_code=5
        )
    timeout = int(profile.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS))
    with tempfile.TemporaryDirectory(prefix="mi_verify_mangosd_") as tmp:
        tmp_path = Path(tmp)
        corpus_dir = tmp_path / "migrations"
        corpus_dir.mkdir(parents=True, exist_ok=True)
        for migration in migrations:
            filename = migration["filename"]
            if _NATIVE_FILENAME.match(filename) is None or "/" in filename or "\\" in filename:
                raise VerificationError(
                    "candidate_path_invalid",
                    f"refusing to materialize unsafe migration filename in runner corpus: {filename!r}",
                    exit_code=4,
                )
            (corpus_dir / filename).write_bytes(_descriptor_bytes(migration))
        conf_path = tmp_path / "mangosd.conf"
        conf_text = _mangosd_config_text(profile, databases_by_stream, corpus_dir)
        conf_path.write_text(conf_text, encoding="utf-8", newline="\n")
        try:
            os.chmod(conf_path, 0o600)
        except OSError:
            pass
        env = dict(os.environ)
        env.pop("MYSQL_PWD", None)
        env.pop("MARIADB_PWD", None)
        cmd = [exe, "-c", str(conf_path)]
        try:
            try:
                completed = _run_process(
                    cmd,
                    cwd=str(tmp_path),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=env,
                    timeout=timeout,
                    shell=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise VerificationError(
                    "runner_timeout",
                    f"mangosd runner timed out after {timeout} seconds for {label} corpus",
                    exit_code=5,
                ) from exc
            except OSError as exc:
                raise VerificationError(
                    "runner_unavailable",
                    f"cannot execute mangosd runner: {type(exc).__name__}",
                    exit_code=5,
                ) from exc
        finally:
            try:
                conf_path.unlink()
            except OSError:
                pass
        if completed.returncode != 0:
            detail = _sanitize_output(completed.stderr or completed.stdout, profile)
            exit_code = _classify_client_failure(detail)
            raise VerificationError(
                "runner_apply_failed",
                f"mangosd runner failed for {label} corpus (exit {completed.returncode}): "
                f"{detail or 'no diagnostic output'}",
                exit_code=exit_code if exit_code == 5 else 1,
            )
    return {"runner_mode": "mangosd", "applied": len(migrations), "skipped": 0}


def _apply_corpus(
    profile: dict[str, Any],
    cfg: Config,
    databases_by_stream: dict[str, str],
    migrations: list[dict[str, Any]],
    label: str,
) -> dict[str, Any]:
    mode = profile.get("runner_mode") or DEFAULT_RUNNER_MODE
    if mode == "mangosd":
        result = _apply_side_mangosd(profile, cfg, databases_by_stream, migrations, label)
        result["compiled_inventory_note"] = (
            "mangosd uses its compiled MIGRATIONS_* arrays; candidate ids must be present in the "
            "runner binary for AutoUpdate to apply them."
        )
        return result
    per_stream: dict[str, Any] = {}
    for stream in STREAMS:
        stream_migrations = [m for m in migrations if m["stream"] == stream]
        per_stream[stream] = _apply_stream_client_emulation(
            profile, cfg, databases_by_stream[stream], stream_migrations
        )
    total_applied = sum(v["applied"] for v in per_stream.values())
    total_skipped = sum(v["skipped"] for v in per_stream.values())
    return {
        "runner_mode": "client-emulation",
        "applied": total_applied,
        "skipped": total_skipped,
        "streams": per_stream,
    }


# ---------------------------------------------------------------------------
# Compose and seal evidence
# ---------------------------------------------------------------------------


def _verification_digest(evidence: dict[str, Any]) -> str:
    body = {key: value for key, value in evidence.items() if key != "verification_digest"}
    return sha256_text(canonical_json(body))


def _seal_evidence(evidence: dict[str, Any]) -> dict[str, Any]:
    sealed = dict(evidence)
    sealed["verification_digest"] = _verification_digest(sealed)
    return sealed


def _evidence_file_path(cfg: Config, name: str) -> Path:
    return cfg.state_dir / "verifications" / f"{name}.json"


def _write_evidence(cfg: Config, name: str, evidence: dict[str, Any]) -> Path:
    path = _evidence_file_path(cfg, name)
    write_json_atomic(path, evidence)
    return path


def _validate_evidence_shape(evidence: Any) -> bool:
    if not isinstance(evidence, dict):
        return False
    required = (
        "schema_version",
        "tool_version",
        "plan_digest",
        "verification_digest",
        "verification_kind",
        "runtime_verified",
        "verified",
        "config_fingerprint",
        "active_corpus_digest",
        "profile_fingerprint",
        "environment",
        "mismatches",
        "generated_at",
    )
    if any(key not in evidence for key in required):
        return False
    if evidence.get("schema_version") != SCHEMA_VERSION:
        return False
    if not isinstance(evidence.get("tool_version"), str):
        return False
    if evidence.get("verification_kind") not in ("mariadb-disposable", "fixture-synthetic"):
        return False
    if not isinstance(evidence.get("runtime_verified"), bool):
        return False
    if not isinstance(evidence.get("verified"), bool):
        return False
    if not isinstance(evidence.get("config_fingerprint"), str):
        return False
    if not isinstance(evidence.get("active_corpus_digest"), str):
        return False
    if not isinstance(evidence.get("profile_fingerprint"), str):
        return False
    if not isinstance(evidence.get("environment"), dict):
        return False
    if not isinstance(evidence.get("mismatches"), list):
        return False
    if not isinstance(evidence.get("generated_at"), str):
        return False
    plan_digest = evidence.get("plan_digest")
    if plan_digest is not None and not _is_sha256_hex(plan_digest):
        return False
    digest = evidence.get("verification_digest")
    if not _is_sha256_hex(digest):
        return False
    try:
        computed = _verification_digest(evidence)
    except (TypeError, ValueError):
        return False
    if computed != digest:
        return False
    # Defensive secret hygiene: evidence must not contain password values.
    try:
        text = canonical_json(evidence)
    except (TypeError, ValueError):
        return False
    if "MYSQL_PWD=" in text or "MARIADB_PWD=" in text:
        return False
    return True


def load_verification(plan_digest: str, cfg: Config) -> dict[str, Any] | None:
    """Load plan-bound verification evidence; return None if missing/tampered."""
    if not _is_sha256_hex(plan_digest):
        return None
    path = _evidence_file_path(cfg, plan_digest)
    if not path.is_file():
        return None
    try:
        evidence = read_json(path)
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    if not _validate_evidence_shape(evidence):
        return None
    if evidence.get("plan_digest") != plan_digest:
        return None
    return evidence


def verification_is_valid_for(evidence: Any, plan: Any, cfg: Config) -> bool:
    """Return True only for intact, verified, plan- and config-bound evidence."""
    try:
        if not _validate_evidence_shape(evidence):
            return False
        if not isinstance(plan, dict):
            return False
        declared_plan_digest = plan.get("plan_digest")
        if not _is_sha256_hex(declared_plan_digest):
            return False
        if _plan_digest(plan) != declared_plan_digest:
            return False
        if evidence.get("plan_digest") != declared_plan_digest:
            return False
        if evidence.get("config_fingerprint") != cfg.config_fingerprint:
            return False
        plan_corpus = plan.get("active_corpus_digest")
        if not isinstance(plan_corpus, str) or evidence.get("active_corpus_digest") != plan_corpus:
            return False
        if not evidence.get("verified"):
            return False
        if evidence.get("mismatches"):
            return False
        if evidence.get("static_vs_runtime_mismatches"):
            return False
        kind = evidence.get("verification_kind")
        environment = evidence.get("environment") or {}
        if kind == "fixture-synthetic":
            if not cfg.fixture_mode:
                return False
            if evidence.get("runtime_verified") is not False:
                return False
            if environment.get("fixture_mode") is not True:
                return False
            if environment.get("verification_kind") != "fixture-synthetic":
                return False
            if environment.get("runtime_verified") is not False:
                return False
            if not environment.get("observation_granularity"):
                return False
            if not environment.get("disclaimer") and not evidence.get("disclaimer"):
                return False
            if "fixture-synthetic" not in canonical_json(evidence):
                return False
        elif kind == "mariadb-disposable":
            if evidence.get("runtime_verified") is not True:
                return False
            if environment.get("runner_mode") not in RUNNER_MODES:
                return False
            if not environment.get("observation_granularity"):
                return False
        else:
            return False
        # The active corpus must still be the corpus the evidence observed.
        from .discovery import discover  # lazy import

        current_digest = discover(cfg).corpus_digest()
        if current_digest != plan_corpus:
            return False
        if plan.get("plan_kind") == "consolidation" and plan.get("expected_differences"):
            return False
        return True
    except Exception:
        return False


def _base_evidence(
    *,
    cfg: Config,
    plan_digest: str | None,
    verification_kind: str,
    runtime_verified: bool,
    verified: bool,
    active_corpus_digest: str,
    profile_fingerprint: str,
    environment: dict[str, Any],
    mismatches: list[dict[str, Any]],
    static_vs_runtime_mismatches: list[dict[str, Any]],
    observed_differences: list[dict[str, Any]] | None = None,
    verification_scope: str = "plan",
    plan_id: str | None = None,
) -> dict[str, Any]:
    evidence: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "tool_version": TOOL_VERSION,
        "verification_scope": verification_scope,
        "plan_id": plan_id,
        "plan_digest": plan_digest,
        "verification_kind": verification_kind,
        "runtime_verified": bool(runtime_verified),
        "verified": bool(verified),
        "config_fingerprint": cfg.config_fingerprint,
        "active_corpus_digest": active_corpus_digest,
        "profile_fingerprint": profile_fingerprint,
        "environment": environment,
        "observed_differences": list(observed_differences or []),
        "mismatches": list(mismatches),
        "static_vs_runtime_mismatches": list(static_vs_runtime_mismatches),
        "disclaimer": FIXTURE_DISCLAIMER if verification_kind == "fixture-synthetic" else MARIADB_DISCLAIMER,
        "generated_at": utc_now_iso(),
    }
    # Convenience top-level mirrors of key evidence fields (also present in
    # environment), keeping evidence easy for CLI/reporting consumers.
    for key in (
        "baseline_hash",
        "baseline_hashes",
        "server_version",
        "sql_mode",
        "collation",
        "config_input_hashes",
        "migration_checksums",
        "observation_granularity",
        "runner_mode",
    ):
        if key in environment:
            evidence[key] = environment[key]
    return _seal_evidence(evidence)


def _bundle_baseline_hashes(baseline_paths: dict[str, Path]) -> tuple[dict[str, Any], str]:
    hashes: dict[str, Any] = {}
    for stream in STREAMS:
        path = baseline_paths[stream]
        hashes[stream] = {
            "sha256": sha256_file(path),
            "kind": "archive" if _is_world_archive(path) else "sql",
            "bytes": path.stat().st_size,
        }
    combined = sha256_text(canonical_json(hashes))
    return hashes, combined


# ---------------------------------------------------------------------------
# MariaDB harness execution
# ---------------------------------------------------------------------------


def _harness_preflight_environment(
    profile: dict[str, Any],
    cfg: Config,
    baseline_paths: dict[str, Path],
    config_hashes: dict[str, str],
) -> dict[str, Any]:
    baseline_hashes, baseline_hash = _bundle_baseline_hashes(baseline_paths)
    return {
        "profile_kind": profile.get("kind"),
        "host": profile.get("host"),
        "port": profile.get("port"),
        "database_prefix": _effective_prefix_from_profile(profile),
        "baseline_hashes": baseline_hashes,
        "baseline_hash": baseline_hash,
        "config_fingerprint": cfg.config_fingerprint,
        "config_input_hashes": config_hashes,
    }


def _server_environment(profile: dict[str, Any], cfg: Config) -> dict[str, Any]:
    completed = run_client(
        profile,
        cfg,
        sql="SELECT VERSION(), @@sql_mode, @@collation_server;",
        query=True,
        check=True,
        timeout=min(int(profile.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS)), 60),
    )
    rows = _parse_tsv_output(completed.stdout.decode("utf-8", errors="replace"))
    if not rows or len(rows[0]) < 3:
        raise VerificationError(
            "server_probe_failed", "could not read server version/sql_mode/collation", exit_code=5
        )
    version, sql_mode, collation = rows[0][0], rows[0][1], rows[0][2]
    if "mariadb" not in version.lower():
        raise VerificationError(
            "not_mariadb_server", "server is not MariaDB; refusing verification", exit_code=4
        )
    return {
        "server_version": version,
        "sql_mode": sql_mode,
        "collation": collation,
        "sql_mode_and_collation_observed": True,
    }


def _cleanup_databases(
    profile: dict[str, Any],
    cfg: Config,
    created: list[str],
    warnings: list[str],
) -> list[str]:
    if profile.get("keep_databases"):
        return list(created)
    prefix = _effective_prefix_from_profile(profile)
    remaining: list[str] = []
    for name in created:
        try:
            _validate_disposable_database(name, prefix)
        except VerificationError:
            warnings.append("refused to drop non-prefixed disposable database during cleanup")
            remaining.append(name)
            continue
        try:
            _drop_database(profile, cfg, name, prefix)
        except VerificationError as exc:
            warnings.append(f"cleanup failed for disposable database {name}: {exc.message}")
            remaining.append(name)
    return remaining


def _create_database_side(
    profile: dict[str, Any],
    cfg: Config,
    databases_by_stream: dict[str, str],
    created: list[str],
) -> None:
    prefix = _effective_prefix_from_profile(profile)
    for stream in STREAMS:
        name = databases_by_stream[stream]
        _create_database(profile, cfg, name, prefix)
        created.append(name)


def _load_baseline_side(
    profile: dict[str, Any],
    cfg: Config,
    baseline_paths: dict[str, Path],
    databases_by_stream: dict[str, str],
) -> dict[str, int]:
    counts: dict[str, int] = {}
    for stream in STREAMS:
        path = baseline_paths[stream]
        database = databases_by_stream[stream]
        _validate_disposable_database(database, _effective_prefix_from_profile(profile))
        _load_baseline_file(profile, cfg, path, database)
        counts[stream] = 1
    return counts


def _run_plan_mariadb(
    plan: dict[str, Any],
    profile: dict[str, Any],
    cfg: Config,
    *,
    plan_digest_value: str,
    manifest: list[dict[str, Any]],
    warnings: list[str],
) -> dict[str, Any]:
    baseline_paths = resolve_baseline_paths(profile, cfg)
    config_hashes = _extra_config_hashes(profile, cfg)
    profile_fp = _profile_fingerprint(profile, config_hashes)
    environment = _harness_preflight_environment(profile, cfg, baseline_paths, config_hashes)
    environment["runner_mode"] = profile.get("runner_mode") or DEFAULT_RUNNER_MODE
    environment["disclaimer"] = MARIADB_DISCLAIMER

    # Preflight is already done, but re-derive version/mode/collation for evidence.
    server_info = _server_environment(profile, cfg)
    environment.update(server_info)
    if server_info.get("server_version"):
        environment["baseline_hash"] = environment.get("baseline_hash")

    # Static plan checks before launching disposable databases.
    static = _plan_static_checks(plan, cfg, materialize=True)
    if static["mismatches"]:
        static_mismatches = list(static["mismatches"])
        env_evidence = dict(environment)
        env_evidence["static_checks"] = {"passed": False, "mismatches": static_mismatches}
        env_evidence["observation_granularity"] = "static_plan_check_only"
        evidence = _base_evidence(
            cfg=cfg,
            plan_digest=plan_digest_value,
            verification_kind="mariadb-disposable",
            runtime_verified=False,
            verified=False,
            active_corpus_digest=static["current_corpus_digest"],
            profile_fingerprint=profile_fp,
            environment=env_evidence,
            mismatches=static_mismatches,
            static_vs_runtime_mismatches=static_mismatches,
            observed_differences=[],
            plan_id=plan.get("plan_id"),
        )
        path = _write_evidence(cfg, plan_digest_value, evidence)
        return _result(
            ok=False,
            exit_code=1,
            message="plan static validation failed; runtime verification was not started",
            errors=[m.get("message", m.get("kind", "static mismatch")) for m in static_mismatches],
            warnings=warnings,
            plan_digest=plan_digest_value,
            evidence=evidence,
            evidence_path=str(path),
            mismatches=static_mismatches,
        )

    discovered = static["discovered"]
    materialized = static["materialized"]
    candidate_descriptors, candidate_mismatches = _build_candidate_descriptors(
        discovered, materialized, cfg
    )
    if candidate_mismatches:
        env_evidence = dict(environment)
        env_evidence["static_checks"] = {"passed": False, "mismatches": candidate_mismatches}
        env_evidence["observation_granularity"] = "static_plan_check_only"
        evidence = _base_evidence(
            cfg=cfg,
            plan_digest=plan_digest_value,
            verification_kind="mariadb-disposable",
            runtime_verified=False,
            verified=False,
            active_corpus_digest=static["current_corpus_digest"],
            profile_fingerprint=profile_fp,
            environment=env_evidence,
            mismatches=candidate_mismatches,
            static_vs_runtime_mismatches=candidate_mismatches,
            observed_differences=[],
            plan_id=plan.get("plan_id"),
        )
        path = _write_evidence(cfg, plan_digest_value, evidence)
        return _result(
            ok=False,
            exit_code=1,
            message="candidate corpus validation failed; runtime verification was not started",
            errors=[m.get("message", m.get("kind", "candidate mismatch")) for m in candidate_mismatches],
            warnings=warnings,
            plan_digest=plan_digest_value,
            evidence=evidence,
            evidence_path=str(path),
            mismatches=candidate_mismatches,
        )

    original_descriptors = [_descriptor_from_original(m) for m in discovered.migrations]
    original_checksums = {d["relpath"]: d["sha256"] for d in original_descriptors}
    candidate_checksums = {d["relpath"]: d["sha256"] for d in candidate_descriptors}
    original_digest = _corpus_digest_from_descriptors(original_descriptors)
    candidate_digest = _corpus_digest_from_descriptors(candidate_descriptors)

    prefix = _effective_prefix_from_profile(profile)
    names = make_disposable_database_names(profile, sides=("original", "candidate"))
    created: list[str] = []
    warnings_local: list[str] = list(warnings)
    try:
        for side in ("original", "candidate"):
            _create_database_side(
                profile, cfg, {s: names[s][side] for s in STREAMS}, created
            )
        env_evidence = dict(environment)
        env_evidence.update(
            {
                "disposable_databases": {
                    stream: dict(names[stream]) for stream in STREAMS
                },
                "database_prefix": prefix,
                "baseline_loads": {"original": {}, "candidate": {}},
                "migration_checksums": {
                    "original": original_checksums,
                    "candidate": candidate_checksums,
                },
                "corpus_digests": {
                    "original": original_digest,
                    "candidate": candidate_digest,
                },
                "observation_granularity": "schema_show_create_metadata_and_exact_row_multiset_per_table",
                "observation_notes": {
                    "tables_without_primary_key": "included using full quoted-column row multiset",
                    "auto_increment": "information_schema.TABLES.AUTO_INCREMENT compared separately",
                    "schema_canonicalization": "SHOW CREATE normalized without AUTO_INCREMENT=N option",
                },
            }
        )
        for side in ("original", "candidate"):
            side_dbs = {s: names[s][side] for s in STREAMS}
            env_evidence["baseline_loads"][side] = _load_baseline_side(
                profile, cfg, baseline_paths, side_dbs
            )

        # Pre-created ledger schema from baseline; ensure IF NOT EXISTS on both sides.
        for side in ("original", "candidate"):
            for stream in STREAMS:
                _ensure_ledger_table(profile, cfg, names[stream][side])

        runner_results = {}
        runner_results["original"] = _apply_corpus(
            profile,
            cfg,
            {s: names[s]["original"] for s in STREAMS},
            original_descriptors,
            "original",
        )
        runner_results["candidate"] = _apply_corpus(
            profile,
            cfg,
            {s: names[s]["candidate"] for s in STREAMS},
            candidate_descriptors,
            "candidate",
        )
        env_evidence["runner_results"] = runner_results

        original_snapshots: dict[str, Any] = {}
        candidate_snapshots: dict[str, Any] = {}
        for stream in STREAMS:
            original_snapshots[stream] = observe_database(
                profile, cfg, names[stream]["original"], stream
            )
            candidate_snapshots[stream] = observe_database(
                profile, cfg, names[stream]["candidate"], stream
            )

        manifest_with_indices = list(enumerate(manifest))
        all_observed: list[dict[str, Any]] = []
        all_mismatches: list[dict[str, Any]] = []
        all_static_runtime: list[dict[str, Any]] = []
        summaries: dict[str, Any] = {}
        for stream in STREAMS:
            evaluated = evaluate_stream_differences(
                stream,
                original_snapshots[stream],
                candidate_snapshots[stream],
                manifest_with_indices,
            )
            all_observed.extend(evaluated["observed_differences"])
            all_mismatches.extend(evaluated["mismatches"])
            all_static_runtime.extend(evaluated["static_vs_runtime_mismatches"])
            summaries[stream] = {
                "original": snapshot_summary(original_snapshots[stream]),
                "candidate": snapshot_summary(candidate_snapshots[stream]),
            }
        env_evidence["observations"] = summaries
        env_evidence["manifest_entries"] = len(manifest)
        env_evidence["static_checks"] = {"passed": True, "mismatches": []}

        verified = len(all_mismatches) == 0
        evidence = _base_evidence(
            cfg=cfg,
            plan_digest=plan_digest_value,
            verification_kind="mariadb-disposable",
            runtime_verified=True,
            verified=verified,
            active_corpus_digest=static["current_corpus_digest"],
            profile_fingerprint=profile_fp,
            environment=env_evidence,
            mismatches=all_mismatches,
            static_vs_runtime_mismatches=all_static_runtime,
            observed_differences=all_observed,
            plan_id=plan.get("plan_id"),
        )
        path = _write_evidence(cfg, plan_digest_value, evidence)
        result_payload = _result(
            ok=verified,
            exit_code=0 if verified else 1,
            message=(
                "MariaDB disposable verification passed with no unexplained differences"
                if verified
                else f"MariaDB disposable verification found {len(all_mismatches)} mismatch(es)"
            ),
            errors=[] if verified else [m.get("message", m.get("kind", "mismatch")) for m in all_mismatches],
            warnings=warnings_local,
            plan_digest=plan_digest_value,
            evidence=evidence,
            evidence_path=str(path),
            mismatches=all_mismatches,
        )
    finally:
        cleanup_warnings: list[str] = []
        kept = _cleanup_databases(profile, cfg, created, cleanup_warnings)
        if kept and not profile.get("keep_databases"):
            cleanup_warnings.append("one or more disposable databases could not be confirmed removed")
        warnings_local.extend(cleanup_warnings)
        warnings.extend(cleanup_warnings)
        if "result_payload" in locals() and result_payload is not None:
            result_payload["warnings"] = list(warnings_local)
    return result_payload


# ---------------------------------------------------------------------------
# Public verification entry points
# ---------------------------------------------------------------------------


def _fixture_environment(
    profile: dict[str, Any],
    cfg: Config,
    *,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    env = {
        "fixture_mode": True,
        "profile_kind": "fixture",
        "verification_kind": "fixture-synthetic",
        "runtime_verified": False,
        "runner_mode": "none-synthetic-fixture",
        "server_version": None,
        "sql_mode": None,
        "collation": None,
        "baseline_hash": None,
        "baseline_hashes": {},
        "config_fingerprint": cfg.config_fingerprint,
        "migration_checksums": {},
        "observation_granularity": "static_source_and_plan_hashes_only",
        "infrastructure": "none-fixture-synthetic",
        "disclaimer": FIXTURE_DISCLAIMER,
    }
    if extra:
        env.update(extra)
    return env


def _fixture_static_checks(
    plan: dict[str, Any], cfg: Config
) -> dict[str, Any]:
    return _plan_static_checks(plan, cfg, materialize=True)


def verify_plan(plan: dict[str, Any], profile_path: str | Path, cfg: Config) -> dict[str, Any]:
    """Verify a plan in a disposable MariaDB harness or synthetic fixture path.

    Never modifies active migration files, SQL files, real ledgers or
    databases outside disposable mi_verify_* databases.
    """
    plan_digest_value: str | None = None
    warnings: list[str] = []
    try:
        profile = load_profile(profile_path, cfg)
    except VerificationError as exc:
        return _failure_from_errors(exc.errors, exc.exit_code)
    except Exception as exc:  # defensive: never leak a profile value
        return _failure_from_errors(
            [f"verification profile could not be loaded: {type(exc).__name__}"], 2
        )

    if isinstance(plan, dict) and isinstance(plan.get("plan_digest"), str):
        plan_digest_value = plan.get("plan_digest")

    structure_errors = _validate_plan_structure(plan, cfg)
    if structure_errors:
        return _failure_from_errors(structure_errors, 2, plan_digest=plan_digest_value)

    assert isinstance(plan, dict)
    plan_digest_value = plan["plan_digest"]
    manifest = list(plan.get("expected_differences") or [])

    if profile["kind"] == "fixture":
        # Fixture profiles are refused outside fixture_mode before any evidence
        # or synthetic success can be produced.
        issues = _preflight_issues(profile, cfg, probe=False)
        if issues:
            return _failure_from_errors(
                [issue.message for issue in issues],
                _select_exit_code(issues),
                plan_digest=plan_digest_value,
            )
        try:
            config_hashes = _extra_config_hashes(profile, cfg)
            profile_fp = _profile_fingerprint(profile, config_hashes)
            static = _fixture_static_checks(plan, cfg)
        except VerificationError as exc:
            return _failure_from_errors(
                exc.errors, exc.exit_code, plan_digest=plan_digest_value, warnings=warnings
            )
        except Exception as exc:
            return _failure_from_errors(
                [f"fixture verification aborted: {type(exc).__name__}"],
                5,
                plan_digest=plan_digest_value,
                warnings=warnings,
            )
        mismatches = list(static["mismatches"])
        # Include the pure-consolidation static expectation check explicitly.
        if plan.get("plan_kind") == "consolidation" and manifest:
            mismatches.append(
                {
                    "kind": "consolidation_expected_differences_nonempty",
                    "message": "pure consolidation fixture verification requires empty expected_differences",
                }
            )
        verified = not mismatches
        env = _fixture_environment(
            profile,
            cfg,
            extra={
                "config_input_hashes": config_hashes,
                "static_checks": {
                    "passed": verified,
                    "materialized_paths": sorted(static.get("materialized", {}).keys()),
                    "expected_differences_count": len(manifest),
                    "current_corpus_digest": static["current_corpus_digest"],
                    "mismatches": mismatches,
                },
                "fixture_marker": ".migration-index-fixture",
            },
        )
        evidence = _base_evidence(
            cfg=cfg,
            plan_digest=plan_digest_value,
            verification_kind="fixture-synthetic",
            runtime_verified=False,
            verified=verified,
            active_corpus_digest=static["current_corpus_digest"],
            profile_fingerprint=profile_fp,
            environment=env,
            mismatches=mismatches,
            static_vs_runtime_mismatches=[],
            observed_differences=[],
            plan_id=plan.get("plan_id"),
        )
        evidence["disclaimer"] = FIXTURE_DISCLAIMER
        path = _write_evidence(cfg, plan_digest_value, evidence)
        return _result(
            ok=verified,
            exit_code=0 if verified else 1,
            message=(
                "Fixture synthetic verification passed (not MariaDB runtime evidence)"
                if verified
                else f"Fixture synthetic verification failed with {len(mismatches)} static mismatch(es)"
            ),
            errors=[] if verified else [m.get("message", m.get("kind", "static mismatch")) for m in mismatches],
            warnings=warnings,
            plan_digest=plan_digest_value,
            evidence=evidence,
            evidence_path=str(path),
            mismatches=mismatches,
        )

    # MariaDB disposable path: preflight before editing/materialization so a
    # missing client/server is reported as infrastructure unavailable (5).
    issues = _preflight_issues(profile, cfg, probe=True)
    if issues:
        return _failure_from_errors(
            [issue.message for issue in issues],
            _select_exit_code(issues),
            plan_digest=plan_digest_value,
        )
    try:
        return _run_plan_mariadb(
            plan,
            profile,
            cfg,
            plan_digest_value=plan_digest_value,
            manifest=manifest,
            warnings=warnings,
        )
    except VerificationError as exc:
        return _failure_from_errors(
            exc.errors, exc.exit_code, plan_digest=plan_digest_value, warnings=warnings
        )
    except Exception as exc:  # never emit verified evidence on unexpected errors
        return _failure_from_errors(
            [f"verification aborted: {type(exc).__name__}"],
            5,
            plan_digest=plan_digest_value,
            warnings=warnings,
        )


def verify_active_corpus(profile_path: str | Path, cfg: Config) -> dict[str, Any]:
    """Verify the active corpus applies cleanly in a disposable MariaDB harness.

    No plan digest is involved; evidence is written to
    ``state_dir/verifications/active-<corpus_digest>.json``.  Fixture profiles
    follow the same synthetic static-only path and never claim runtime
    verification.
    """
    warnings: list[str] = []
    try:
        profile = load_profile(profile_path, cfg)
    except VerificationError as exc:
        return _failure_from_errors(exc.errors, exc.exit_code)
    except Exception as exc:
        return _failure_from_errors(
            [f"verification profile could not be loaded: {type(exc).__name__}"], 2
        )

    from .discovery import discover  # lazy import

    discovered = discover(cfg)
    corpus_digest = discovered.corpus_digest()

    if profile["kind"] == "fixture":
        issues = _preflight_issues(profile, cfg, probe=False)
        if issues:
            return _failure_from_errors(
                [issue.message for issue in issues], _select_exit_code(issues)
            )
        try:
            config_hashes = _extra_config_hashes(profile, cfg)
            profile_fp = _profile_fingerprint(profile, config_hashes)
        except VerificationError as exc:
            return _failure_from_errors(exc.errors, exc.exit_code)
        env = _fixture_environment(
            profile,
            cfg,
            extra={
                "config_input_hashes": config_hashes,
                "static_checks": {
                    "passed": True,
                    "active_file_count": len(discovered.migrations),
                    "expected_differences_count": 0,
                    "mismatches": [],
                },
            },
        )
        env["migration_checksums"] = {
            "original": {m.relpath: m.sha256 for m in discovered.migrations}
        }
        evidence = _base_evidence(
            cfg=cfg,
            plan_digest=None,
            verification_kind="fixture-synthetic",
            runtime_verified=False,
            verified=True,
            active_corpus_digest=corpus_digest,
            profile_fingerprint=profile_fp,
            environment=env,
            mismatches=[],
            static_vs_runtime_mismatches=[],
            observed_differences=[],
            verification_scope="active-corpus",
            plan_id="active-corpus",
        )
        evidence["disclaimer"] = FIXTURE_DISCLAIMER
        path = _write_evidence(cfg, f"active-{corpus_digest}", evidence)
        return _result(
            ok=True,
            exit_code=0,
            message="Fixture synthetic active-corpus check passed (not MariaDB runtime evidence)",
            warnings=warnings,
            evidence=evidence,
            evidence_path=str(path),
        )

    issues = _preflight_issues(profile, cfg, probe=True)
    if issues:
        return _failure_from_errors([issue.message for issue in issues], _select_exit_code(issues))
    try:
        baseline_paths = resolve_baseline_paths(profile, cfg)
        config_hashes = _extra_config_hashes(profile, cfg)
        profile_fp = _profile_fingerprint(profile, config_hashes)
        environment = _harness_preflight_environment(profile, cfg, baseline_paths, config_hashes)
        environment["runner_mode"] = profile.get("runner_mode") or DEFAULT_RUNNER_MODE
        environment["disclaimer"] = MARIADB_DISCLAIMER
        environment.update(_server_environment(profile, cfg))
        descriptors = [_descriptor_from_original(m) for m in discovered.migrations]
        checksums = {d["relpath"]: d["sha256"] for d in descriptors}
        environment.update(
            {
                "migration_checksums": {"original": checksums},
                "corpus_digests": {"original": corpus_digest},
                "observation_granularity": "schema_show_create_metadata_and_exact_row_multiset_per_table",
                "observation_notes": {
                    "tables_without_primary_key": "included using full quoted-column row multiset",
                    "auto_increment": "information_schema.TABLES.AUTO_INCREMENT compared separately",
                    "schema_canonicalization": "SHOW CREATE normalized without AUTO_INCREMENT=N option",
                },
            }
        )
        prefix = _effective_prefix_from_profile(profile)
        names = make_disposable_database_names(
            profile, sides=("active",)
        )
        created: list[str] = []
        try:
            _create_database_side(
                profile,
                cfg,
                {s: names[s]["active"] for s in STREAMS},
                created,
            )
            active_dbs = {s: names[s]["active"] for s in STREAMS}
            environment["disposable_databases"] = {
                stream: {"active": names[stream]["active"]} for stream in STREAMS
            }
            environment["baseline_loads"] = {
                "active": _load_baseline_side(profile, cfg, baseline_paths, active_dbs)
            }
            for stream in STREAMS:
                _ensure_ledger_table(profile, cfg, active_dbs[stream])
            environment["runner_results"] = {
                "active": _apply_corpus(profile, cfg, active_dbs, descriptors, "active")
            }
            summaries: dict[str, Any] = {}
            for stream in STREAMS:
                snapshot = observe_database(profile, cfg, active_dbs[stream], stream)
                summaries[stream] = snapshot_summary(snapshot)
            environment["observations"] = summaries
            evidence = _base_evidence(
                cfg=cfg,
                plan_digest=None,
                verification_kind="mariadb-disposable",
                runtime_verified=True,
                verified=True,
                active_corpus_digest=corpus_digest,
                profile_fingerprint=profile_fp,
                environment=environment,
                mismatches=[],
                static_vs_runtime_mismatches=[],
                observed_differences=[],
                verification_scope="active-corpus",
                plan_id="active-corpus",
            )
            path = _write_evidence(cfg, f"active-{corpus_digest}", evidence)
            return _result(
                ok=True,
                exit_code=0,
                message="Active corpus applied and observed in disposable MariaDB databases",
                warnings=warnings,
                evidence=evidence,
                evidence_path=str(path),
            )
        finally:
            kept = _cleanup_databases(profile, cfg, created, warnings)
            if kept and not profile.get("keep_databases"):
                warnings.append("one or more disposable databases could not be confirmed removed")
    except VerificationError as exc:
        return _failure_from_errors(exc.errors, exc.exit_code, warnings=warnings)
    except Exception as exc:
        return _failure_from_errors(
            [f"active corpus verification aborted: {type(exc).__name__}"],
            5,
            warnings=warnings,
        )


__all__ = [
    "VerificationError",
    "PROFILE_KINDS",
    "RUNNER_MODES",
    "FIXTURE_DISCLAIMER",
    "MARIADB_DISCLAIMER",
    "load_profile",
    "preflight_profile",
    "verify_plan",
    "verify_active_corpus",
    "load_verification",
    "verification_is_valid_for",
    "validate_expected_differences",
    "resolve_baseline_paths",
    "make_disposable_database_names",
    "build_client_command",
    "client_env",
    "run_client",
    "normalize_show_create",
    "snapshot_summary",
    "compare_snapshots",
    "evaluate_stream_differences",
]
