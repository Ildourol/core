"""Active migration discovery with strict native-runner and scope fidelity.

Only direct children of the configured active migrations directory are
considered. Nested directories (including any named ``old_migrations`` or
archive folders) are never entered or opened. Symlinks are rejected without
following. Nonmatching SQL files are reported as runner-ineligible diagnostics
and are never opened as part of the index corpus.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import re
from typing import Any

from .config import Config
from .util import normalize_relpath, sha256_file

STREAMS = ("world", "characters", "logon", "logs")
_NATIVE_FILENAME = re.compile(r"^(.+)_(world|characters|logon|logs)\.sql$")
_STRICT_ID = re.compile(r"^\d{14}$")


@dataclass(frozen=True)
class DiscoveredMigration:
    migration_id: str
    native_id: str
    database: str
    stream: str
    filename: str
    relpath: str
    path: str
    order_index: int
    sha256: str
    bytes: int
    strict_filename: bool
    flags: tuple[str, ...] = ()


@dataclass
class DiscoveryResult:
    migrations: list[DiscoveredMigration]
    streams: dict[str, list[DiscoveredMigration]]
    ineligible: list[dict[str, Any]] = field(default_factory=list)
    ignored: list[dict[str, Any]] = field(default_factory=list)
    diagnostics: list[dict[str, Any]] = field(default_factory=list)
    active_root: str = "sql/migrations"

    @property
    def file_count(self) -> int:
        return len(self.migrations)

    @property
    def total_bytes(self) -> int:
        return sum(item.bytes for item in self.migrations)

    def corpus_digest(self) -> str:
        """Deterministic digest over active relative paths + file bytes."""
        from .util import sha256_text

        payload = "".join(
            f"{m.relpath}\0{m.sha256}\n" for m in sorted(self.migrations, key=lambda x: x.relpath)
        )
        return sha256_text(payload)


def discover(cfg: Config) -> DiscoveryResult:
    """Scan only direct children of the active migration root."""
    root = cfg.migrations_dir
    active_rel = normalize_relpath(cfg.migrations_rel).rstrip("/")
    if not root.is_dir():
        return DiscoveryResult(
            migrations=[],
            streams={stream: [] for stream in STREAMS},
            diagnostics=[
                {
                    "code": "migrations_directory_missing",
                    "severity": "error",
                    "message": f"active migrations directory not found: {active_rel}",
                }
            ],
            active_root=active_rel,
        )

    entries: list[os.DirEntry[str]] = []
    with os.scandir(root) as iterator:
        for entry in iterator:
            entries.append(entry)
    entries.sort(key=lambda e: e.name)

    found: list[DiscoveredMigration] = []
    ineligible: list[dict[str, Any]] = []
    ignored: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []

    for entry in entries:
        name = entry.name
        relpath = f"{active_rel}/{name}" if active_rel else name
        try:
            is_symlink = entry.is_symlink()
        except OSError:
            is_symlink = False
        if is_symlink:
            # Never follow a symlink (even if it points inside active root).
            if name.endswith(".sql"):
                ineligible.append(
                    {
                        "path": relpath,
                        "reason": "symlink_rejected",
                        "kind": "symlink",
                    }
                )
                diagnostics.append(
                    {
                        "code": "symlink_rejected",
                        "severity": "warning",
                        "path": relpath,
                        "message": "symlink ignored; target was not opened",
                    }
                )
            else:
                ignored.append({"path": relpath, "reason": "symlink"})
            continue
        try:
            is_dir = entry.is_dir(follow_symlinks=False)
        except OSError:
            is_dir = False
        if is_dir:
            # Deliberately do not descend. Listing the directory name does not
            # open or read any file inside it (e.g. nested old_migrations).
            ignored.append({"path": relpath, "reason": "directory_not_traversed"})
            if name.lower() == "old_migrations":
                diagnostics.append(
                    {
                        "code": "excluded_directory_present",
                        "severity": "info",
                        "path": relpath,
                        "message": "excluded directory is present but was not traversed or opened",
                    }
                )
            continue
        try:
            is_file = entry.is_file(follow_symlinks=False)
        except OSError:
            is_file = False
        if not is_file:
            ignored.append({"path": relpath, "reason": "not_regular_file"})
            continue
        if not name.lower().endswith(".sql"):
            ignored.append({"path": relpath, "reason": "non_sql_file"})
            continue
        if name.endswith("_db_updates.sql"):
            ignored.append({"path": relpath, "reason": "generated_merge_file_excluded"})
            continue

        match = _NATIVE_FILENAME.match(name)
        if not match:
            # Could be suffix with unsupported stream or missing underscore.
            ineligible.append({"path": relpath, "reason": "runner_ineligible_filename", "kind": "file"})
            diagnostics.append(
                {
                    "code": "runner_ineligible_sql",
                    "severity": "warning",
                    "path": relpath,
                    "message": "top-level SQL file is not discoverable by the native CMake glob/stream arrays",
                }
            )
            continue

        native_id, database = match.group(1), match.group(2)
        path = root / name
        # Prevent any race/escape: verify path is inside active root and not a
        # symlink (we already checked). Read metadata/hash only after checks.
        try:
            stat = path.stat(follow_symlinks=False)
            digest = sha256_file(path)
        except OSError as exc:
            diagnostics.append(
                {
                    "code": "unreadable_migration",
                    "severity": "error",
                    "path": relpath,
                    "message": f"cannot read {relpath}: {exc}",
                }
            )
            continue
        strict = bool(_STRICT_ID.fullmatch(native_id))
        flags: list[str] = []
        if not strict:
            flags.append("nonstandard_migration_id")
            diagnostics.append(
                {
                    "code": "nonstandard_migration_id",
                    "severity": "warning",
                    "path": relpath,
                    "message": f"native id {native_id!r} is not 14 digits; runner still globs it",
                }
            )
        found.append(
            DiscoveredMigration(
                migration_id=f"{native_id}_{database}",
                native_id=native_id,
                database=database,
                stream=database,
                filename=name,
                relpath=relpath,
                path=str(path),
                order_index=0,
                sha256=digest,
                bytes=stat.st_size,
                strict_filename=strict,
                flags=tuple(flags),
            )
        )

    # Native CMake file(GLOB) order is lexicographic by filename; the runtime
    # missing-migration applying loop iterates a std::set by migration ID,
    # which for standard IDs and this naming scheme is the same ordering.
    streams: dict[str, list[DiscoveredMigration]] = {stream: [] for stream in STREAMS}
    ordered: list[DiscoveredMigration] = []
    for stream in STREAMS:
        stream_items = sorted((m for m in found if m.stream == stream), key=lambda m: m.filename)
        stream_ordered: list[DiscoveredMigration] = []
        for idx, item in enumerate(stream_items, 1):
            stream_ordered.append(
                DiscoveredMigration(
                    migration_id=item.migration_id,
                    native_id=item.native_id,
                    database=item.database,
                    stream=item.stream,
                    filename=item.filename,
                    relpath=item.relpath,
                    path=item.path,
                    order_index=idx,
                    sha256=item.sha256,
                    bytes=item.bytes,
                    strict_filename=item.strict_filename,
                    flags=item.flags,
                )
            )
        streams[stream] = stream_ordered
        ordered.extend(stream_ordered)

    # Duplicate IDs within a stream are structurally impossible for valid
    # names; report cross-stream duplicate native IDs as informational.
    ids_by_stream: dict[str, set[str]] = {}
    for stream, items in streams.items():
        seen: set[str] = set()
        for item in items:
            if item.native_id in seen:
                diagnostics.append(
                    {
                        "code": "duplicate_native_id_in_stream",
                        "severity": "error",
                        "path": item.relpath,
                        "message": f"duplicate native id {item.native_id!r} in stream {stream}",
                    }
                )
            seen.add(item.native_id)
        ids_by_stream[stream] = seen
    all_ids: dict[str, list[str]] = {}
    for stream, ids in ids_by_stream.items():
        for native_id in ids:
            all_ids.setdefault(native_id, []).append(stream)
    for native_id, stream_list in sorted(all_ids.items()):
        if len(stream_list) > 1:
            diagnostics.append(
                {
                    "code": "duplicate_id_across_streams",
                    "severity": "info",
                    "message": f"id {native_id!r} exists in independent streams: {', '.join(sorted(stream_list))}",
                }
            )

    ordered.sort(key=lambda m: (STREAMS.index(m.stream), m.order_index))
    return DiscoveryResult(
        migrations=ordered,
        streams=streams,
        ineligible=ineligible,
        ignored=ignored,
        diagnostics=diagnostics,
        active_root=active_rel,
    )


def inventory_arrays(result: DiscoveryResult) -> dict[str, list[str]]:
    """Native MIGRATIONS_* array order (sorted IDs per stream)."""
    return {
        "CHARACTERS": [m.native_id for m in result.streams["characters"]],
        "WORLD": [m.native_id for m in result.streams["world"]],
        "LOGON": [m.native_id for m in result.streams["logon"]],
        "LOGS": [m.native_id for m in result.streams["logs"]],
    }
