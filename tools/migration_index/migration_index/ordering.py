"""Execution streams and ordering helpers.

Ordering is per database stream and deterministic: native CMake glob order
(lexicographic filename) and runtime std::set lexical migration-ID order for
standard 14-digit names. There is no invented global ordering across
independent database streams.
"""

from __future__ import annotations

from typing import Any, Iterable

from .discovery import STREAMS, DiscoveredMigration, DiscoveryResult
from .util import sha256_text


def ordered_streams(result: DiscoveryResult) -> dict[str, list[DiscoveredMigration]]:
    return {stream: list(result.streams.get(stream, [])) for stream in STREAMS}


def flatten_order(result: DiscoveryResult) -> list[DiscoveredMigration]:
    """Deterministic processing order: stream order then native order."""
    out: list[DiscoveredMigration] = []
    for stream in STREAMS:
        out.extend(sorted(result.streams.get(stream, []), key=lambda m: m.order_index))
    return out


def native_stream_order_map(result: DiscoveryResult) -> dict[str, dict[str, int]]:
    return {
        stream: {m.native_id: m.order_index for m in result.streams.get(stream, [])}
        for stream in STREAMS
    }


def order_fingerprint(result: DiscoveryResult) -> str:
    payload: list[str] = []
    for stream in STREAMS:
        payload.append(f"stream:{stream}")
        for m in result.streams.get(stream, []):
            payload.append(f"{m.order_index}\0{m.native_id}\0{m.filename}\0{m.sha256}")
    return sha256_text("\n".join(payload))


def check_runner_inventory(result: DiscoveryResult, expected_arrays: dict[str, list[str]]) -> list[dict[str, Any]]:
    """Compare discovered active files with optional native MIGRATIONS_* arrays."""
    errors: list[dict[str, Any]] = []
    mapping = {"characters": "CHARACTERS", "world": "WORLD", "logon": "LOGON", "logs": "LOGS"}
    for stream, key in mapping.items():
        disk = [m.native_id for m in result.streams.get(stream, [])]
        expected = list(expected_arrays.get(key, []))
        if disk != expected:
            missing = sorted(set(expected) - set(disk))
            extra = sorted(set(disk) - set(expected))
            errors.append(
                {
                    "code": "runner_inventory_mismatch",
                    "severity": "error",
                    "stream": stream,
                    "message": "discovered active migrations differ from supplied runner array",
                    "missing_from_disk": missing,
                    "not_in_runner_array": extra,
                    "order_matches": disk == expected,
                }
            )
    return errors
