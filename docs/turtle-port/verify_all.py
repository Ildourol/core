#!/usr/bin/env python3
"""Run the repository's preflight verification steps in order."""

from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]

STEPS = (
    ("git diff --check", ["git", "diff", "--check"]),
    (
        "unit tests",
        [
            sys.executable,
            "-B",
            "-m",
            "unittest",
            "discover",
            "-s",
            "docs/turtle-port",
            "-p",
            "test_*.py",
        ],
    ),
    (
        "world snapshot",
        [sys.executable, "-B", "docs/turtle-port/check_world_snapshot.py"],
    ),
    (
        "documentation verification",
        [sys.executable, "-B", "docs/turtle-port/verify_docs.py"],
    ),
    (
        "compatibility verification",
        [sys.executable, "-B", "docs/turtle-port/verify_compat.py"],
    ),
)


def main():
    results = []
    for index, (name, command) in enumerate(STEPS, 1):
        print(f"=== [{index}/{len(STEPS)}] {name} ===", flush=True)
        print("Command: " + " ".join(command), flush=True)
        completed = subprocess.run(command, cwd=ROOT)
        results.append((name, completed.returncode))
        status = "PASS" if completed.returncode == 0 else "FAIL"
        print(f"=== [{index}/{len(STEPS)}] {status}: {name} (exit {completed.returncode}) ===", flush=True)
        print(flush=True)

    print("Preflight summary:", flush=True)
    for name, returncode in results:
        status = "PASS" if returncode == 0 else "FAIL"
        print(f"  {status}  {name} (exit {returncode})", flush=True)

    return 0 if all(returncode == 0 for _, returncode in results) else 1


if __name__ == "__main__":
    sys.exit(main())
