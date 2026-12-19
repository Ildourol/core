"""Active migration intelligence, consolidation and rollback tooling.

Standard-library only. This package builds a deterministic, read-only index of
the active MariaDB migration root (``sql/migrations``) and implements
owner-authorized maintenance planning, verification, history and rollback.

The package never replaces MariaDB, never replaces the native migration
runner or its ledger, and never scans excluded directories such as
``old_migrations``.
"""

SCHEMA_VERSION = 1
TOOL_VERSION = "0.1.0"
PARSER_VERSION = "1.0"
ORDERING_POLICY = "native_cmake_glob_lexicographic_v1"
CONFIG_VERSION = 1

__all__ = [
    "SCHEMA_VERSION",
    "TOOL_VERSION",
    "PARSER_VERSION",
    "ORDERING_POLICY",
    "CONFIG_VERSION",
]
