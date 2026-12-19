"""Unit tests for migration_index.ordering."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

_TESTS_DIR = Path(__file__).resolve().parents[1]
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))

import support  # noqa: E402

support.ensure_tool_path()
from migration_index.discovery import DiscoveredMigration, DiscoveryResult  # noqa: E402
from migration_index.ordering import (  # noqa: E402
    check_runner_inventory,
    flatten_order,
    native_stream_order_map,
    order_fingerprint,
    ordered_streams,
)


def _m(stream: str, native_id: str, order_index: int, *, digest: str | None = None, filename: str | None = None):
    name = filename or f"{native_id}_{stream}.sql"
    sha = digest or support.sha256_bytes(f"{stream}:{name}:{native_id}".encode("utf-8"))
    return DiscoveredMigration(
        migration_id=f"{native_id}_{stream}",
        native_id=native_id,
        database=stream,
        stream=stream,
        filename=name,
        relpath=f"sql/migrations/{name}",
        path=f"/synthetic/sql/migrations/{name}",
        order_index=order_index,
        sha256=sha,
        bytes=len(sha),
        strict_filename=len(native_id) == 14 and native_id.isdigit(),
        flags=(),
    )


def _result(streams: dict[str, list[DiscoveredMigration]]) -> DiscoveryResult:
    all_streams = {name: list(streams.get(name, [])) for name in ("world", "characters", "logon", "logs")}
    ordered = [m for name in ("world", "characters", "logon", "logs") for m in all_streams[name]]
    return DiscoveryResult(migrations=ordered, streams=all_streams)


class FlattenOrderTests(unittest.TestCase):
    def test_flatten_order_is_world_then_characters_then_logon_then_logs(self) -> None:
        result = _result(
            {
                "logs": [_m("logs", "20260101000001", 1)],
                "logon": [_m("logon", "20260101000001", 1)],
                "characters": [_m("characters", "20260101000001", 1)],
                "world": [_m("world", "20260101000002", 2), _m("world", "20260101000001", 1)],
            }
        )
        flat = flatten_order(result)
        self.assertEqual(
            [m.migration_id for m in flat],
            [
                "20260101000001_world",
                "20260101000002_world",
                "20260101000001_characters",
                "20260101000001_logon",
                "20260101000001_logs",
            ],
        )

    def test_flatten_order_sorts_each_stream_by_order_index_not_list_position(self) -> None:
        world = [_m("world", "20260101000003", 3), _m("world", "20260101000001", 1), _m("world", "20260101000002", 2)]
        flat = flatten_order(_result({"world": world}))
        self.assertEqual([m.order_index for m in flat], [1, 2, 3])
        self.assertEqual([m.native_id for m in flat], ["20260101000001", "20260101000002", "20260101000003"])

    def test_flatten_order_handles_missing_streams_and_empty_result(self) -> None:
        partial = DiscoveryResult(migrations=[], streams={"world": [_m("world", "20260101000001", 1)]})
        self.assertEqual([m.stream for m in flatten_order(partial)], ["world"])
        self.assertEqual(flatten_order(DiscoveryResult(migrations=[], streams={})), [])

    def test_ordered_streams_returns_defensive_copies_in_fixed_order(self) -> None:
        world = [_m("world", "20260101000001", 1)]
        result = _result({"world": world})
        streams = ordered_streams(result)
        self.assertEqual(list(streams), ["world", "characters", "logon", "logs"])
        streams["world"].clear()
        self.assertEqual(len(result.streams["world"]), 1)


class NativeStreamOrderMapTests(unittest.TestCase):
    def test_native_stream_order_map_per_stream(self) -> None:
        result = _result(
            {
                "world": [
                    _m("world", "20260101000002", 2),
                    _m("world", "20260101000001", 1),
                ],
                "characters": [_m("characters", "20260101000003", 1)],
            }
        )
        mapping = native_stream_order_map(result)
        self.assertEqual(set(mapping), {"world", "characters", "logon", "logs"})
        self.assertEqual(mapping["world"], {"20260101000002": 2, "20260101000001": 1})
        self.assertEqual(mapping["characters"], {"20260101000003": 1})
        self.assertEqual(mapping["logon"], {})
        self.assertEqual(mapping["logs"], {})


class OrderFingerprintTests(unittest.TestCase):
    def test_fingerprint_stable_for_equal_results(self) -> None:
        first = _result({"world": [_m("world", "20260101000001", 1), _m("world", "20260101000002", 2)]})
        second = _result({"world": [_m("world", "20260101000001", 1), _m("world", "20260101000002", 2)]})
        self.assertEqual(order_fingerprint(first), order_fingerprint(second))
        self.assertEqual(len(order_fingerprint(first)), 64)

    def test_fingerprint_changes_with_hash_order_index_filename_or_stream(self) -> None:
        base = _result(
            {
                "world": [_m("world", "20260101000001", 1), _m("world", "20260101000002", 2)],
                "characters": [_m("characters", "20260101000001", 1)],
            }
        )
        base_fp = order_fingerprint(base)

        changed_hash = _result(
            {
                "world": [
                    _m("world", "20260101000001", 1, digest="0" * 64),
                    _m("world", "20260101000002", 2),
                ],
                "characters": [_m("characters", "20260101000001", 1)],
            }
        )
        self.assertNotEqual(order_fingerprint(changed_hash), base_fp)

        swapped = _result(
            {
                "world": [
                    _m("world", "20260101000001", 2),
                    _m("world", "20260101000002", 1),
                ],
                "characters": [_m("characters", "20260101000001", 1)],
            }
        )
        self.assertNotEqual(order_fingerprint(swapped), base_fp)

        moved_stream = _result(
            {
                "world": [_m("world", "20260101000001", 1)],
                "characters": [
                    _m("characters", "20260101000001", 1),
                    _m("characters", "20260101000002", 2),
                ],
            }
        )
        self.assertNotEqual(order_fingerprint(moved_stream), base_fp)

        renamed = _result(
            {
                "world": [
                    _m("world", "20260101000001", 1, filename="20260101000001_world.sql"),
                    _m("world", "20260101000002", 2, filename="20260101000002_world_renamed.sql"),
                ],
                "characters": [_m("characters", "20260101000001", 1)],
            }
        )
        self.assertNotEqual(order_fingerprint(renamed), base_fp)


class RunnerInventoryTests(unittest.TestCase):
    def _matching_arrays(self, result: DiscoveryResult) -> dict[str, list[str]]:
        mapping = {"characters": "CHARACTERS", "world": "WORLD", "logon": "LOGON", "logs": "LOGS"}
        return {
            key: [m.native_id for m in result.streams.get(stream, [])]
            for stream, key in mapping.items()
        }

    def test_matching_inventory_has_no_errors(self) -> None:
        result = _result(
            {
                "world": [_m("world", "20260101000002", 2), _m("world", "20260101000001", 1)],
                "characters": [_m("characters", "20260101000003", 1)],
            }
        )
        # Native arrays are sorted by ID; disk order per stream also sorted filename.
        result = _result(
            {
                "world": [_m("world", "20260101000001", 1), _m("world", "20260101000002", 2)],
                "characters": [_m("characters", "20260101000003", 1)],
            }
        )
        self.assertEqual(check_runner_inventory(result, self._matching_arrays(result)), [])

    def test_missing_and_extra_entries_reported_per_stream(self) -> None:
        result = _result(
            {
                "world": [_m("world", "20260101000001", 1), _m("world", "20260101000002", 2)],
                "characters": [_m("characters", "20260101000003", 1)],
            }
        )
        expected = {
            "CHARACTERS": ["20260101000003", "20260101000004"],  # missing 000004 on disk
            "WORLD": ["20260101000001"],  # extra 000002 on disk, missing expected none? (missing 000002 from array)
            "LOGON": [],
            "LOGS": [],
        }
        errors = check_runner_inventory(result, expected)
        by_stream = {e["stream"]: e for e in errors}
        self.assertEqual(set(by_stream), {"world", "characters"})
        self.assertEqual(by_stream["world"]["code"], "runner_inventory_mismatch")
        self.assertEqual(by_stream["world"]["missing_from_disk"], [])
        self.assertEqual(by_stream["world"]["not_in_runner_array"], ["20260101000002"])
        self.assertFalse(by_stream["world"]["order_matches"])
        self.assertEqual(by_stream["characters"]["missing_from_disk"], ["20260101000004"])
        self.assertEqual(by_stream["characters"]["not_in_runner_array"], [])
        self.assertFalse(by_stream["characters"]["order_matches"])

    def test_order_mismatch_only(self) -> None:
        result = _result(
            {
                "world": [_m("world", "20260101000001", 1), _m("world", "20260101000002", 2)],
            }
        )
        expected = {
            "CHARACTERS": [],
            "WORLD": ["20260101000002", "20260101000001"],
            "LOGON": [],
            "LOGS": [],
        }
        errors = check_runner_inventory(result, expected)
        self.assertEqual(len(errors), 1)
        error = errors[0]
        self.assertEqual(error["stream"], "world")
        self.assertEqual(error["missing_from_disk"], [])
        self.assertEqual(error["not_in_runner_array"], [])
        self.assertFalse(error["order_matches"])

    def test_missing_array_key_treated_as_empty_and_extra_stream_detected(self) -> None:
        result = _result({"logs": [_m("logs", "20260101000001", 1)]})
        errors = check_runner_inventory(result, {"WORLD": [], "CHARACTERS": [], "LOGON": []})
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["stream"], "logs")
        self.assertEqual(errors[0]["not_in_runner_array"], ["20260101000001"])


if __name__ == "__main__":
    unittest.main()
