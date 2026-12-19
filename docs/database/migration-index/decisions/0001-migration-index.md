# ADR 0001 — Active migration index, consolidation and rollback architecture

- Status: accepted (lead orchestrator), 2026-12-19
- Target: `Ildourol/core` `main` at `2ae2161153a7e2dd4a95d4bcae09ae5182f73e4e`
- Deciders: lead orchestrator with A01–A20 specialist input

## Context

The active migration root is `sql/migrations`: 1,294 SQL files (~61.7 MB)
wrapped in `CREATE PROCEDURE add_migration()` guards, executed by the native
C++ runner (`src/mangosd/Master.cpp` + `src/shared/Database/Database.cpp`).
Existing SQL must not be edited in this assignment. AI/developers need an
offline, deterministic, scope-safe index of active migrations plus future
owner-authorized consolidation/rollback tooling that never replaces MariaDB or
the native migration ledger.

## Decision

1. **Python 3.11+ standard library only** under `tools/migration_index/`
   with canonical compact JSON/JSONL artifacts and an optional disposable
   `index.sqlite` query cache. No network or new services for static use.
2. **Scope is strict**: discovery reads only direct children of the configured
   active migrations root; nested directories (including `old_migrations`) are
   never entered or opened; symlinks, traversal, `*_db_updates.sql`, baseline
   dumps and module SQL are excluded. `sql/turtle/world_full_*.7z` is not
   indexed; only baseline `CREATE TABLE` DDL is extracted into a separate
   schema catalog for key evidence (no baseline rows).
3. **Canonical model is versioned independently**: manifest, migrations,
   operations, dependencies, findings, lineage/overrides, coverage. IDs are
   content/path/ordinal-derived; no absolute paths, timestamps or machine data
   appear in canonical artifacts. Run metadata and maintenance history are
   separate.
4. **Native fidelity**: a Python port of `SplitSqlStatements` splits top-level
   statements; the stored-procedure body is separately split into effective
   operations under the ledger guard. Every discovered file and statement is
   accounted for; unsupported syntax keeps spans/diagnostics as unresolved.
   Ordering is per database stream (CMake glob filename order, matching
   std::set ID order for standard IDs); no global ordering across streams.
5. **Evidence levels are explicit**: `static_exact`, `static_conditional`,
   `static_symbolic`, `runtime_observed`, `unresolved`. Every effective body
   operation is conditional on the native ledger guard until runtime observed.
   Differing values alone never prove a gameplay bug.
6. **Consolidation is fail-closed**: every existing migration is protected by
   default; eligibility requires a fresh owner attestation matching the exact
   SHA-256, `unreleased-confirmed` status and proven upgrade compatibility. No
   force/bypass flag. Plans are digest-bound; apply requires exact digest
   approval plus verification evidence bound to the same plan/config/corpus.
   Real-repository apply requires disposable MariaDB evidence; synthetic
   fixtures may use a clearly labeled non-MariaDB fixture verification path.
7. **History is separate and durable**: append-only hash-chained journal +
   content-addressed full before/after blobs and manifests under
   `tools/migration_index/maintenance_history/`, never inside active
   discovery. Initial snapshot records hashes (not 61 MB of blobs); managed
   transactions capture exact before/after bytes. Rollback is a new linked
   transaction, never history deletion, and never executes SQL.
8. **No real SQL mutation** is performed by this assignment. Fixture tests
   use disposable temp repos with explicit `.migration-index-fixture` marker
   (refused inside a Git checkout).

## Deviations / decisions not explicitly guided

- `schema_catalog.json` extracts only DDL metadata from the shipped world dump
  (and baseline schema SQL for characters/logon/logs) to resolve keys without
  indexing baseline rows/dumps. It is auxiliary schema metadata, not part of
  the migration corpus.
- Canonical generated JSONL/SQLite artifacts are intentionally not committed
  (size); compact reports/docs/schemas/code and reproducible build/CI commands
  are delivered, and the local generated index is produced by `build`.
- `edit plan` accepts an optional `--expected-differences` manifest in
  addition to the proposed CLI example, because semantic manual corrections
  must declare expected differences for verification.
- Suppression expiry is evaluated against the build/query date; the
  suppressions digest is recorded separately from canonical inputs.
- **Catalogue addendum:** the human-readable Markdown catalogue under
  `docs/database/migration-index/catalogue/` is deterministic, tracked
  documentation owned by `generated_manifest.json` (atomic staging publish,
  input fingerprint over index/ledger/state/category-map, unowned-file refusal,
  read-only `docs verify`). Canonical JSONL/SQLite artifacts remain local-only;
  manual guides outside `catalogue/` are never modified/deleted. Category rules
  live in the versioned `tools/migration_index/category_map.json`; unknown
  tables remain visible under Other/Uncategorized. The generator is a read-only
  consumer of canonical artifacts and the permanent ledger and never edits SQL
  or claims live deployment. Combine workflow reporting is covered by a
  synthetic committed-ledger fixture because full-corpus merge candidates are
  intentionally blocked by dependency/reordering safety proof; real edit,
  remove-file and rollback workflows are exercised through disposable fixtures.

## Consequences

Positive: deterministic offline queries; scope safety; explicit uncertainty;
reproducible verification and crash-safe managed maintenance in fixtures.
Negative: static lineage is conditioned on the ledger guard and cannot model
triggers/dynamic SQL/cascades; full MariaDB verification is implemented but
unexecuted on this machine (no MariaDB executable/server); huge generated
artifacts stay local/CI artifacts rather than Git-tracked files.
