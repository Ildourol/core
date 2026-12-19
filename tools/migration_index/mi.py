#!/usr/bin/env python3
"""Repository-local launcher: ``python -B tools/migration_index/mi.py ...``.

Equivalent to setting PYTHONPATH=tools/migration_index and running
``python -m migration_index``.
"""

from __future__ import annotations

from pathlib import Path
import sys

TOOL_ROOT = Path(__file__).resolve().parent
if str(TOOL_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOL_ROOT))

from migration_index.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
