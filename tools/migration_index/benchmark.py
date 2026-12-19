#!/usr/bin/env python3
"""Benchmark the migration index build and query surface.

This is a standalone, standard-library-only utility. It:

* builds the index twice using the public storage API and measures wall time
  plus Python allocation peak (``tracemalloc``) and process peak RSS when the
  platform exposes ``resource``;
* records canonical artifact sizes and SHA-256 hashes and compares the two
  builds for deterministic output (manifest, JSON/JSONL artifacts; the
  disposable SQLite cache is excluded);
* measures CLI query latency for ``stats``, ``list``, ``table``, ``record``,
  ``column``, ``explain``, ``overrides``, ``conflicts`` and ``coverage`` by
  invoking the read-only CLI in a subprocess; and
* never edits SQL. Only the normal generated index directory (for example
  ``tools/migration_index/generated``) is written by ``build_index``.

Run from the repository root::

    PYTHONPATH=tools/migration_index python -B tools/migration_index/benchmark.py --json

or simply::

    python -B tools/migration_index/benchmark.py --repo-root . --config tools/migration_index/config.toml --json
"""

from __future__ import annotations

import argparse
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys
import time
import tracemalloc
from typing import Any

try:  # Optional: unavailable on Windows.
    import resource  # type: ignore[import-not-found]
except Exception:  # pragma: no cover - platform dependent
    resource = None  # type: ignore[assignment]


TOOL_ROOT = Path(__file__).resolve().parent
REPO_DEFAULT = TOOL_ROOT.parents[1]
MI_LAUNCHER = TOOL_ROOT / "mi.py"

# Generated files that are disposable caches rather than canonical artifacts.
_NON_CANONICAL_SUFFIXES = (".sqlite", ".sqlite-journal", ".sqlite-wal", ".sqlite-shm")
_QUERY_TIMEOUT_SECONDS = 180


def _ensure_tool_path() -> None:
    if str(TOOL_ROOT) not in sys.path:
        sys.path.insert(0, str(TOOL_ROOT))


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical_artifact_hashes(generated_dir: Path) -> dict[str, dict[str, Any]]:
    """Hash generated JSON/JSONL canonical artifacts, ignoring SQLite caches."""
    result: dict[str, dict[str, Any]] = {}
    if not generated_dir.is_dir():
        return result
    for entry in sorted(generated_dir.iterdir(), key=lambda p: p.name):
        if not entry.is_file():
            continue
        name = entry.name
        if name.startswith(".") or name.endswith(".tmp"):
            continue
        if any(name.endswith(suffix) for suffix in _NON_CANONICAL_SUFFIXES):
            continue
        if not (name.endswith(".json") or name.endswith(".jsonl")):
            continue
        result[name] = {
            "sha256": _sha256_file(entry),
            "bytes": entry.stat().st_size,
        }
    return result


def _combined_digest(artifacts: dict[str, dict[str, Any]]) -> str:
    digest = hashlib.sha256()
    for name in sorted(artifacts):
        digest.update(name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(artifacts[name]["sha256"].encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def _peak_rss_bytes() -> int | None:
    if resource is None:
        return None
    try:
        usage = resource.getrusage(resource.RUSAGE_SELF)
        value = int(usage.ru_maxrss)
    except Exception:  # pragma: no cover - platform dependent
        return None
    # Linux reports KiB, macOS reports bytes.
    if sys.platform == "darwin":
        return value
    if os.name == "posix":
        return value * 1024
    return value


def _operation_has_columns(obj: dict[str, Any]) -> bool:
    assignments = obj.get("assignments")
    if isinstance(assignments, list) and assignments:
        return True
    writes = obj.get("writes")
    if isinstance(writes, list):
        for write in writes:
            if isinstance(write, dict) and isinstance(write.get("columns"), list) and write["columns"]:
                return True
    selector = obj.get("selector")
    if isinstance(selector, dict):
        kcs = selector.get("key_columns")
        if isinstance(kcs, list) and kcs:
            return True
    ddl = obj.get("ddl")
    if isinstance(ddl, dict):
        create = ddl.get("create_table")
        if isinstance(create, dict) and isinstance(create.get("columns"), list) and create["columns"]:
            return True
    return False


def _first_operation(generated_dir: Path, *, max_scan_lines: int = 20000) -> dict[str, Any] | None:
    """Pick a representative operation with a table/columns when available."""
    path = generated_dir / "operations.jsonl"
    if not path.is_file():
        return None
    fallback: dict[str, Any] | None = None
    first_table: dict[str, Any] | None = None
    try:
        with path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, 1):
                if line_number > max_scan_lines:
                    break
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(obj, dict):
                    continue
                if fallback is None:
                    fallback = obj
                raw_table = obj.get("table")
                if not (isinstance(raw_table, str) and raw_table):
                    continue
                if first_table is None:
                    first_table = obj
                if _operation_has_columns(obj):
                    return obj
    except OSError:
        return None
    return first_table or fallback


def _load_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError):
        return None


def _pick_database(manifest: Any, operation: dict[str, Any] | None) -> str:
    if isinstance(operation, dict):
        database = operation.get("database")
        if isinstance(database, str) and database:
            return database
    if isinstance(manifest, dict):
        streams = manifest.get("streams")
        if isinstance(streams, dict) and streams:
            best = max(
                streams.items(),
                key=lambda item: (
                    len(item[1]) if isinstance(item[1], list) else 0,
                    str(item[0]),
                ),
            )
            if isinstance(best[0], str) and best[0]:
                return best[0]
    return "world"


def _query_commands(
    repo_root: Path,
    config_path: Path | None,
    manifest: Any,
    operation: dict[str, Any] | None,
    schema_catalog: Any,
) -> list[tuple[str, list[str]]]:
    database = _pick_database(manifest, operation)
    table: str | None = None
    column: str | None = None
    key_column: str | None = None
    key_value: str | None = None
    if isinstance(operation, dict):
        raw_table = operation.get("table")
        if isinstance(raw_table, str) and raw_table:
            table = raw_table
    if isinstance(operation, dict) and isinstance(operation.get("selector"), dict):
        selector = operation["selector"]
        kcs = selector.get("key_columns")
        kvs = selector.get("key_values")
        if isinstance(kcs, list) and kcs and isinstance(kvs, list) and kvs:
            key_column = kcs[0] if isinstance(kcs[0], str) else None
            first_value = kvs[0]
            if isinstance(first_value, dict):
                key_value = first_value.get("value")
                if key_value is None:
                    key_value = first_value.get("raw")
            else:
                key_value = first_value
            if key_value is not None:
                key_value = str(key_value)
    if isinstance(operation, dict):
        writes = operation.get("writes")
        if column is None and isinstance(writes, list):
            for write in writes:
                if isinstance(write, dict) and isinstance(write.get("columns"), list):
                    for candidate in write["columns"]:
                        if isinstance(candidate, str) and candidate:
                            column = candidate
                            break
                if column:
                    break
        if column is None:
            assignments = operation.get("assignments")
            if isinstance(assignments, list):
                for assignment in assignments:
                    if isinstance(assignment, dict) and isinstance(assignment.get("column"), str):
                        column = assignment["column"]
                        break

    catalog_table = None
    if isinstance(schema_catalog, dict) and isinstance(schema_catalog.get(database), dict):
        db_catalog = schema_catalog[database]
        tables = db_catalog.get("tables") if isinstance(db_catalog.get("tables"), dict) else db_catalog
        if isinstance(tables, dict) and table and isinstance(tables.get(table), dict):
            catalog_table = tables[table]
    if isinstance(catalog_table, dict):
        cols = catalog_table.get("columns")
        if column is None and isinstance(cols, list) and cols:
            first = cols[0]
            if isinstance(first, dict) and isinstance(first.get("name"), str):
                column = first["name"]
            elif isinstance(first, str):
                column = first
        if key_column is None:
            pk = catalog_table.get("primary_key")
            if isinstance(pk, list) and pk and isinstance(pk[0], str):
                key_column = pk[0]
    if key_column and key_value is None:
        key_value = "0"

    prefix = [sys.executable, "-B", str(MI_LAUNCHER), "--json"]
    if repo_root is not None:
        prefix.extend(["--repo-root", str(repo_root)])
    if config_path is not None:
        prefix.extend(["--config", str(config_path)])

    commands: list[tuple[str, list[str]]] = []
    commands.append(("stats", ["stats"]))
    commands.append(("list", ["list", "--database", database]))
    if table:
        commands.append(("table", ["table", "--database", database, "--table", table]))
    if table and key_column and key_value is not None:
        commands.append(
            (
                "record",
                [
                    "record",
                    "--database",
                    database,
                    "--table",
                    table,
                    "--key",
                    f"{key_column}={key_value}",
                    "--limit",
                    "1",
                ],
            )
        )
    if table and column:
        commands.append(
            (
                "column",
                ["column", "--database", database, "--table", table, "--column", column],
            )
        )
    operation_id = None
    if isinstance(operation, dict):
        raw_id = operation.get("id")
        if isinstance(raw_id, str) and raw_id:
            operation_id = raw_id
    if operation_id:
        commands.append(("explain", ["explain", "--operation", operation_id]))
    commands.append(("overrides", ["overrides", "--database", database]))
    commands.append(("conflicts", ["conflicts"]))
    commands.append(("coverage", ["coverage"]))
    return [(name, prefix + args) for name, args in commands]


def _run_queries(
    repo_root: Path,
    config_path: Path | None,
    manifest: Any,
    operation: dict[str, Any] | None,
    schema_catalog: Any,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    if not MI_LAUNCHER.is_file():
        return [
            {
                "name": name,
                "seconds": None,
                "exit_code": None,
                "error": "mi.py launcher not found",
            }
            for name in (
                "stats",
                "list",
                "table",
                "record",
                "column",
                "explain",
                "overrides",
                "conflicts",
                "coverage",
            )
        ]
    for name, command in _query_commands(
        repo_root, config_path, manifest, operation, schema_catalog
    ):
        entry: dict[str, Any] = {
            "name": name,
            "argv": command[3:],  # omit interpreter/launcher noise
        }
        start = time.perf_counter()
        try:
            completed = subprocess.run(
                command,
                cwd=str(repo_root),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=_QUERY_TIMEOUT_SECONDS,
                check=False,
            )
            elapsed = time.perf_counter() - start
            entry["seconds"] = round(elapsed, 6)
            entry["exit_code"] = completed.returncode
            entry["stdout_bytes"] = len(completed.stdout.encode("utf-8"))
            entry["stderr_bytes"] = len(completed.stderr.encode("utf-8"))
            if completed.returncode != 0:
                tail = completed.stderr.strip().splitlines()[-3:]
                entry["error"] = " | ".join(tail)[:500]
            else:
                try:
                    envelope = json.loads(completed.stdout)
                except json.JSONDecodeError:
                    entry["json_ok"] = False
                else:
                    entry["json_ok"] = isinstance(envelope, dict)
        except subprocess.TimeoutExpired:
            entry["seconds"] = round(time.perf_counter() - start, 6)
            entry["exit_code"] = None
            entry["error"] = f"timed out after {_QUERY_TIMEOUT_SECONDS}s"
        except OSError as exc:
            entry["seconds"] = round(time.perf_counter() - start, 6)
            entry["exit_code"] = None
            entry["error"] = f"could not launch CLI: {exc}"
        results.append(entry)
    return results


def run_benchmark(repo_root: Path, config_path: Path | None) -> dict[str, Any]:
    _ensure_tool_path()
    from migration_index.config import load_config  # lazy import
    from migration_index.storage import build_index  # lazy import

    repo_root = repo_root.resolve()
    cfg = load_config(repo_root=repo_root, config_path=config_path)

    report: dict[str, Any] = {
        "schema_version": 1,
        "tool": "migration_index/benchmark.py",
        "repo_root": str(repo_root),
        "config_rel": None
        if config_path is None
        else str(config_path),
        "generated_rel": cfg.generated_rel,
        "build": {},
        "deterministic": {},
        "artifacts": [],
        "queries": [],
        "ok": False,
    }

    # First build: measure Python allocation peak and wall time with tracemalloc.
    tracemalloc.start()
    try:
        first_start = time.perf_counter()
        manifest_first = build_index(cfg)
        first_seconds = time.perf_counter() - first_start
        current_bytes, peak_bytes = tracemalloc.get_traced_memory()
    finally:
        # Always stop tracing even if the build raised.
        tracemalloc.stop()
    first_hashes = _canonical_artifact_hashes(cfg.generated_dir)
    rss_bytes = _peak_rss_bytes()

    # Second build: determinism check and clean (non-traced) timing.
    second_start = time.perf_counter()
    manifest_second = build_index(cfg)
    second_seconds = time.perf_counter() - second_start
    second_hashes = _canonical_artifact_hashes(cfg.generated_dir)

    mismatches: list[dict[str, Any]] = []
    for name in sorted(set(first_hashes) | set(second_hashes)):
        left = first_hashes.get(name)
        right = second_hashes.get(name)
        if left != right:
            mismatches.append({"name": name, "first": left, "second": right})

    build_result_type = type(manifest_second).__name__
    manifest_obj: Any = manifest_second
    if not isinstance(manifest_obj, dict):
        manifest_file = _load_json(cfg.generated_dir / "manifest.json")
        if isinstance(manifest_file, dict):
            manifest_obj = manifest_file
    counts: Any = None
    if isinstance(manifest_obj, dict):
        counts = manifest_obj.get("counts")
    if isinstance(manifest_first, dict) and isinstance(manifest_second, dict):
        # The returned manifest objects should be identical too.
        same_return = manifest_first == manifest_second
    else:
        same_return = manifest_first == manifest_second

    generated_files = []
    if cfg.generated_dir.is_dir():
        for entry in sorted(cfg.generated_dir.iterdir(), key=lambda p: p.name):
            if entry.is_file() and not entry.name.startswith(".") and not entry.name.endswith(".tmp"):
                generated_files.append(entry)
    sqlite_path = cfg.generated_dir / "index.sqlite"
    report["build"] = {
        "iterations": 2,
        "first_seconds_with_tracemalloc": round(first_seconds, 6),
        "second_seconds_clean": round(second_seconds, 6),
        "tracemalloc_peak_bytes": int(peak_bytes),
        "tracemalloc_peak_mib": round(peak_bytes / (1024 * 1024), 3),
        "tracemalloc_current_bytes_after_build": int(current_bytes),
        "process_peak_rss_bytes": rss_bytes,
        "process_peak_rss_mib": None
        if rss_bytes is None
        else round(rss_bytes / (1024 * 1024), 3),
        "generated_dir_bytes_total": sum(p.stat().st_size for p in generated_files),
        "sqlite_bytes": sqlite_path.stat().st_size if sqlite_path.is_file() else 0,
        "build_result_type": build_result_type,
        "manifest_counts": counts,
    }
    report["deterministic"] = {
        "equal": not mismatches and same_return,
        "mismatches": mismatches,
        "same_returned_manifest": same_return,
        "canonical_artifacts": first_hashes,
        "combined_sha256": _combined_digest(first_hashes),
    }
    report["artifacts"] = [
        {"name": name, **info} for name, info in sorted(second_hashes.items())
    ]

    operation = _first_operation(cfg.generated_dir)
    schema_catalog = _load_json(cfg.schema_catalog_path)
    if schema_catalog is None:
        schema_catalog = _load_json(cfg.generated_dir / "schema_catalog.json")
    report["queries"] = _run_queries(
        repo_root, config_path, manifest_obj, operation, schema_catalog
    )
    report["totals"] = {
        "artifact_bytes": sum(info["bytes"] for info in second_hashes.values()),
        "artifact_files": len(second_hashes),
        "query_seconds": round(
            sum(
                entry["seconds"]
                for entry in report["queries"]
                if isinstance(entry.get("seconds"), (int, float))
            ),
            6,
        ),
        "query_failures": sum(
            1 for entry in report["queries"] if entry.get("exit_code") != 0
        ),
    }
    report["ok"] = bool(
        report["deterministic"]["equal"] and report["totals"]["query_failures"] == 0
    )
    return report


def _print_human(report: dict[str, Any]) -> None:
    build = report.get("build", {})
    deterministic = report.get("deterministic", {})
    print("Migration index benchmark")
    print(f"  repo_root: {report.get('repo_root')}")
    print(f"  generated_rel: {report.get('generated_rel')}")
    print(
        "  build: "
        f"traced={build.get('first_seconds_with_tracemalloc')}s "
        f"clean={build.get('second_seconds_clean')}s "
        f"peak_tracemalloc={build.get('tracemalloc_peak_mib')}MiB "
        f"peak_rss={build.get('process_peak_rss_mib')}MiB"
    )
    print(
        "  deterministic: "
        f"{deterministic.get('equal')} "
        f"combined_sha256={deterministic.get('combined_sha256')}"
    )
    if deterministic.get("mismatches"):
        for mismatch in deterministic["mismatches"]:
            print(f"    MISMATCH {mismatch.get('name')}")
    print("  artifacts:")
    for artifact in report.get("artifacts", []):
        print(f"    {artifact['name']}: {artifact['bytes']} bytes {artifact['sha256']}")
    print("  queries:")
    for query in report.get("queries", []):
        status = query.get("exit_code")
        seconds = query.get("seconds")
        print(f"    {query.get('name')}: exit={status} seconds={seconds}")
        if query.get("error"):
            print(f"      error: {query.get('error')}")
    print(f"  ok: {report.get('ok')}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Benchmark migration index build time/peak memory, artifact sizes, "
            "deterministic rebuilds and read-only CLI query latency."
        )
    )
    parser.add_argument(
        "--repo-root",
        default=str(REPO_DEFAULT),
        help="Repository root (default: %(default)s)",
    )
    parser.add_argument(
        "--config",
        default=None,
        help="Path to config.toml (default: repository or tool default)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit machine-readable JSON to stdout",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    repo_root = Path(args.repo_root)
    config_path = Path(args.config) if args.config else None
    try:
        report = run_benchmark(repo_root, config_path)
    except Exception as exc:  # Keep failures legible; never hide traceback in human mode.
        if args.json_output:
            print(
                json.dumps(
                    {
                        "schema_version": 1,
                        "tool": "migration_index/benchmark.py",
                        "ok": False,
                        "error": f"{type(exc).__name__}: {exc}",
                    },
                    sort_keys=True,
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            print(f"benchmark failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    if args.json_output:
        print(json.dumps(report, sort_keys=True, ensure_ascii=False, indent=2))
    else:
        _print_human(report)
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
