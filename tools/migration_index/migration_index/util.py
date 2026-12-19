"""Deterministic serialization, hashing, atomic writes and path safety helpers.

Canonical JSON/JSONL output never contains absolute filesystem paths or
wall-clock timestamps. Volatile run metadata and maintenance history are kept
separate and may contain timestamps.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Iterable, Iterator


class ScopeError(ValueError):
    """Raised when a path/operation would leave the active migration scope."""


class ConfigError(ValueError):
    """Raised for invalid configuration or unsafe fixture mode."""


EXCLUDED_DIR_NAMES = frozenset({"old_migrations", "migrations_old", "archive", "archives"})


def canonical_json(obj: Any) -> str:
    """Return deterministic compact JSON (UTF-8 text, sorted keys)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def pretty_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def jsonl_line(obj: Any) -> str:
    return canonical_json(obj) + "\n"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stable_id(prefix: str, *parts: Any, length: int = 16) -> str:
    """Stable identifier derived from normalized components."""
    payload = "\x1f".join(str(part) for part in parts)
    digest = sha256_text(payload)
    return f"{prefix}_{digest[:length]}"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def normalize_relpath(value: str | Path) -> str:
    """Return a POSIX-style relative path without leading ``./``."""
    text = str(value).replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text


def validate_active_relpath(relpath: str, migrations_rel: str = "sql/migrations") -> str:
    """Validate and return a canonical active-root migration path.

    Only direct children of the configured active migrations root are valid.
    Nested paths, archive paths, old_migrations, traversal, absolute/drive
    paths and generated merge files (*_db_updates.sql) are rejected.
    """
    rel = normalize_relpath(relpath)
    if not rel or rel.startswith("/") or (len(rel) > 1 and rel[1] == ":"):
        raise ScopeError(f"absolute or empty path rejected: {relpath!r}")
    raw_parts = rel.split("/")
    if any(part in ("", ".", "..") for part in raw_parts):
        raise ScopeError(f"path traversal or empty segment rejected: {relpath!r}")
    if any(part.lower() in EXCLUDED_DIR_NAMES for part in raw_parts):
        raise ScopeError(f"excluded directory rejected: {relpath!r}")
    active = normalize_relpath(migrations_rel).rstrip("/")
    active_parts = active.split("/") if active else []
    if len(raw_parts) != len(active_parts) + 1 or raw_parts[:-1] != active_parts:
        raise ScopeError(f"path is not a direct child of active migrations root {active!r}: {relpath!r}")
    filename = raw_parts[-1]
    if filename.endswith("_db_updates.sql"):
        raise ScopeError(f"generated merge file rejected: {relpath!r}")
    if not filename.endswith(".sql"):
        raise ScopeError(f"not an SQL migration file: {relpath!r}")
    return rel


def is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve(strict=False).relative_to(root.resolve(strict=False))
        return True
    except (ValueError, OSError):
        return False


def assert_no_symlink_components(path: Path, root: Path) -> None:
    """Reject symlinks anywhere from root (exclusive) through path."""
    root = root.resolve(strict=False)
    current = path
    # Walk relative components without resolving the final target first.
    try:
        rel_parts = path.relative_to(root).parts
    except ValueError as exc:
        raise ScopeError(f"path escapes root: {path}") from exc
    cursor = root
    for part in rel_parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ScopeError(f"symlink rejected: {cursor}")
        if not is_within(cursor, root):
            raise ScopeError(f"path escapes root: {cursor}")


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Durably write bytes via temp file + fsync + os.replace in same dir."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
        # Best-effort directory fsync on platforms that support it.
        try:
            dir_fd = os.open(str(path.parent), os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError:
            pass
    except BaseException:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise


def atomic_write_text(path: Path, text: str, encoding: str = "utf-8") -> None:
    atomic_write_bytes(path, text.encode(encoding))


def write_json_atomic(path: Path, obj: Any, *, pretty: bool = True) -> None:
    text = pretty_json(obj) if pretty else canonical_json(obj) + "\n"
    atomic_write_text(path, text)


def write_jsonl_atomic(path: Path, rows: Iterable[Any]) -> None:
    chunks: list[str] = []
    out = path
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{out.name}.", suffix=".tmp", dir=str(out.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            for row in rows:
                handle.write(jsonl_line(row))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, out)
    except BaseException:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise


def read_json(path: Path) -> Any:
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def iter_jsonl(path: Path) -> Iterator[Any]:
    with Path(path).open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{line_number}: invalid JSONL: {exc}") from exc


def read_jsonl(path: Path) -> list[Any]:
    return list(iter_jsonl(path))


def append_jsonl_durable(path: Path, obj: Any) -> None:
    """Append one JSONL record and fsync it (journal writes)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = jsonl_line(obj).encode("utf-8")
    with path.open("ab") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
