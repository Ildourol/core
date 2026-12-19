# Migration index architecture

This document describes the implementation architecture of
`tools/migration_index/` for the active migration root `sql/migrations`. The
frozen module contracts are in
[`tools/migration_index/INTERFACES.md`](../../../tools/migration_index/INTERFACES.md);
the accepted decision and recorded deviations are in
[ADR 0001](decisions/0001-migration-index.md). The native runner and splitter
facts this design mirrors are recorded in [native-runner.md](native-runner.md).

Constants: `SCHEMA_VERSION = 1`, `TOOL_VERSION = "0.1.0"`,
`PARSER_VERSION = "1.0"`,
`ORDERING_POLICY = "native_cmake_glob_lexicographic_v1"`,
`CONFIG_VERSION = 1`.

## 1. Design principles

1. **Standard library only (Python 3.11+).** No third-party dependencies, no
   network, no services for static use. `tomllib` reads configuration.
2. **Strict scope.** Discovery reads only direct children of the configured
   active migrations root. It never enters, opens or lists nested directories
   (including `old_migrations`), never follows symlinks, and excludes merged
   `*_db_updates.sql` files, baseline dumps and module SQL.
3. **Deterministic canonical model.** All canonical artifacts contain no
   timestamps, absolute paths or machine names. IDs are derived from
   path/content/ordinal inputs. Wall-clock metadata and maintenance history are
   kept in separate runtime/history areas.
4. **Native fidelity.** The splitter is a faithful port of the native
   `SplitSqlStatements`; wrapper statements, guards, ledger operations and body
   operations are all indexed. Every discovered file and statement is accounted
   for; unknown syntax becomes an unresolved operation with preserved spans and
   diagnostics, never silently skipped.
5. **Explicit evidence.** Operation confidence and dependency provenance are
   labeled. Effective body operations are conditional on the native ledger guard
   (`static_conditional`) until runtime observed. Differing values alone never
   prove a gameplay bug.
6. **Fail-closed maintenance.** Every active migration is protected by default.
   Eligibility requires a fresh owner attestation bound to the exact SHA-256,
   `unreleased-confirmed` status and proven upgrade compatibility; there is no
   force/override flag. Plans are digest-bound; apply requires the owner's exact
   digest approval and bound verification evidence.
7. **Separated durable history.** The append-only hash-chained journal,
   content-addressed before/after blobs and transaction manifests live under
   `maintenance_history/`, never inside active discovery, and survive index
   regeneration. History events are never rewritten or deleted; rollback is a
   new linked transaction.
8. **Read-only intelligence; managed mutation only.** Indexing, queries,
   planning, verification and history inspection never edit active SQL. Managed
   edits happen only through the transaction API after all gates pass. No SQL is
   ever executed against a database except in the opt-in disposable MariaDB
   verification harness. The native `migrations` ledger is never modified.

## 2. Module map

All modules are under `tools/migration_index/migration_index/` and use only the
standard library.

| Module | Responsibility |
| :--- | :--- |
| `__init__.py` | Version and policy constants (`SCHEMA_VERSION`, `TOOL_VERSION`, `PARSER_VERSION`, `ORDERING_POLICY`, `CONFIG_VERSION`). |
| `__main__.py`, `../mi.py` | CLI entry points (`python -m migration_index`, `python -B tools/migration_index/mi.py`). |
| `config.py` | `Config` and `load_config`: reads `tools/migration_index/config.toml` (or `--config` / `MIGRATION_INDEX_CONFIG`), computes `config_fingerprint` over canonical config fields, and refuses `fixture_mode = true` inside a Git checkout or without `.migration-index-fixture`. |
| `util.py` | Canonical/pretty JSON, sha256 helpers, `stable_id`, atomic file writes (`temp + fsync + os.replace`), durable JSONL append, `validate_active_relpath`, `assert_no_symlink_components`, `ScopeError`, `ConfigError`. |
| `discovery.py` | `discover(cfg) -> DiscoveryResult` for direct active children only: symlink rejection, directory non-traversal, filename stream matching, ineligible/ignored/diagnostic lists, per-stream native ordering and `corpus_digest()`. |
| `ordering.py` | Stream definitions (`world`, `characters`, `logon`, `logs`), deterministic stream-then-order flattening, order fingerprint and optional native `MIGRATIONS_*` array inventory comparison. |
| `sqlsplit.py` | `split_native` (native-compatible top-level splitter with spans/lines), `split_inner_statements` (stored-procedure body split), `mask_sql_comments` (length-preserving comment masking), `LineIndex`. |
| `parser.py` | `parse_migration`: recognizes wrapper/guard/ledger/control statements and the procedure body; emits operations for DML/DDL/dynamic SQL/transactions with assignments, insert data, selector candidates, conditions, DDL metadata, source spans and diagnostics. |
| `schema.py` | Baseline schema catalog (`build_schema_catalog`, `load_schema_catalog`) from `sql/characters.sql`, `sql/logon.sql`, `sql/logs.sql` and only `CREATE TABLE` DDL from `sql/turtle/world_full_*.7z`; `SchemaState` refines operation selectors with schema key evidence and evolves schema through DDL in native stream order. |
| `lineage.py` | `build_lineage`: chronological per-database/table/record/column write entries, overrides between adjacent writes, and `final_assignments`; preserves intermediate writes and explicit coverage gaps. |
| `dependencies.py` | `build_dependencies`: streaming/streaming-index dependency edges (read/write ordering, schema, foreign keys, subqueries, possible triggers) with provenance `proven|possible|unresolved`. |
| `conflicts.py` | `load_suppressions`, `build_findings`: converts lineage/dependency/schema conditions and coverage gaps into findings; applies documented suppressions without hiding them. |
| `eligibility.py` | Fail-closed deployment eligibility (`load_eligibility`, `validate_eligibility`, `assess_file`, `assess_paths`); see [deployment-safety.md](deployment-safety.md). |
| `consolidation.py` | `audit_candidates`, candidate construction, `build_plan_from_candidates`, `build_edit_plan` (canonical implementation), `plan_digest`, `load_plan`, `save_plan` (`state/plans/<plan_id>.json`). |
| `editing.py` | Lossless unified-diff patch creation/application, `build_edit_plan` (thin delegate to `consolidation`), `materialize_plan`, scope/symlink/hash validation, `prune_assignment_text`/`remove_statement_text`/`delete_operation_text` for scoped lossless removal, split/combine byte helpers. |
| `verification.py` | Verification profile loading/preflight, fixture-synthetic and disposable MariaDB plan verification, active-corpus verification, bound evidence storage (`state/verifications/<plan_digest>.json`). |
| `history.py` | `History`: append-only hash-chained journal, content-addressed blobs, transaction/manifest directories, initial hash-only snapshot, journal verification and drift recording. |
| `transaction.py` | `apply_plan` crash-safe managed apply (approval digest, eligibility, hash/lock/staging/journal gates), `recovery_status` (read-only) and `recovery_restore`. |
| `rollback.py` | `build_rollback_plan` (new linked rollback plan) and `apply_rollback` (LIFO/conflict-checked restoration of exact bytes). |
| `storage.py` | `build_index` pipeline and atomic artifact publication, `load_index`, read-only `check_index`, `coverage_report`, query helpers. |
| `documentation.py` | Read-only human-readable catalogue generator: versioned category mapping, per-migration/category/cross-audit/history Markdown pages, ownership manifest + input fingerprint, `generate_docs`, `verify_docs`, `query_docs_*`. Reuses canonical index/lineage/findings/ledger APIs; no independent SQL parser. |
| `category_map.json` | Versioned explicit table-to-category rules (categories `creatures`, `spells`, `trainers`, `quests`, `items`, `loot`, `gameobjects`, `spawns`, `scripts`, `schema`, `other`; multiple categories allowed; unknown tables fall back to Other/Uncategorized). |
| `cli.py`, `reporting.py` | Single CLI dispatcher, argument parsing, human and JSON envelopes, pagination/limits, error/exit-code mapping (`docs generate|verify|migration|category|history`). |
| `../schemas/*.schema.json` | JSON schema definitions for manifest, migration, operation, candidate, finding, coverage, eligibility, suppressions, plan, transaction and verification artifacts. |

## 3. Build pipeline

`storage.build_index(cfg)` runs:

1. **Discover** (`discovery.discover`): scan only direct active children,
   compute each file's SHA-256 and byte size, classify streams, order each stream
   by filename (native CMake glob order; equivalent to runtime lexicographic
   ID order for standard 14-digit names). No global cross-stream ordering is
   invented. Scope diagnostics are recorded; ineligible/ignored entries are not
   parsed.
2. **Schema catalog** (`schema.load_schema_catalog` / `build_schema_catalog`):
   load or rebuild the auxiliary baseline DDL metadata, then create per-stream
   `SchemaState`.
3. **Parse in native order** (`parser.parse_migration`): for each stream in
   stream order and each migration in stream order, split top-level statements
   with `sqlsplit.split_native`, parse wrapper and body operations, refine
   selectors with the current stream `SchemaState`, then apply DDL to evolve the
   stream schema. Unknown/unsupported SQL yields unresolved/partial operations
   with source spans and diagnostics.
4. **Dependencies** (`dependencies.build_dependencies`): stream-aware edges
   between operations using per-table last-writer/read indexes, avoiding an
   all-pairs blow-up on the full corpus.
5. **Lineage** (`lineage.build_lineage`): chronological per-record/column write
   entries, adjacent-write override edges and static `final_assignments`.
6. **Findings** (`conflicts.build_findings`): conflict/override/coverage
   findings with suppression application (suppressed findings remain visible
   with `suppressed: true`).
7. **Coverage and consolidation artifacts**: coverage report and consolidation
   candidate audit/report files.
8. **Manifest and atomic publication**: write artifacts to staging/temp within
   the generated directory, compute their sizes/SHA-256, then publish. A failed
   build never replaces an already-valid index. `manifest.json` records input
   fingerprints (active relative path -> SHA-256), `corpus_digest`, config,
   ordering and parser fingerprints, counts, scope diagnostics and artifact
   hashes/sizes (excluding `manifest.json` itself and `index.sqlite`), plus
   `schema_catalog_sha256`.

`check_index(cfg)` is read-only. It validates the manifest and artifact
hashes/schema, detects stale active file hashes, new or missing runner-eligible
files, malformed JSON/JSONL, schema mismatches, native runner inventory
mismatches (when supplied) and scope violations. Nested excluded files are not
read while checking. The implemented CLI maps `check_index` `ok: true` to exit
`0` and any validation failure (including a missing/stale manifest) to exit `1`;
query/plan commands that require a missing/stale artifact exit `3`.

The CLI `build` command additionally accepts `--no-sqlite` (skip disposable
SQLite cache) and `--rebuild-schema` (rebuild schema catalog). When the
maintenance journal does not exist yet, the CLI also records the initial
hash-only snapshot event in `maintenance_history/` (via `History.ensure_initial_snapshot`),
so a first build creates the journal side effect in addition to `generated/`
artifacts; tests of the module-level `storage.build_index` see only generated
artifact writes.

## 4. Native fidelity details

- **Filename discovery:** direct `*.sql` children matching
  `^(.*)_(world|characters|logon|logs)\.sql$` (greedy first group, matching the
  CMake generator's regex). Nonmatching top-level SQL files are reported as
  runner-ineligible diagnostics and are not opened as migration corpus files.
  `*_db_updates.sql` merge outputs are excluded. IDs are not required to be 14
  digits: a nonstandard ID gets a `nonstandard_migration_id` warning flag but is
  still indexed because the native runner globs it.
- **Identity:** canonical migration ID is `<native_id>_<database>`; the same
  native ID may appear in two streams because each database has its own ledger.
- **Statement splitting (`sqlsplit.split_native`):** ports `SplitSqlStatements`
  from `src/mangosd/Master.cpp`: leading UTF-8 BOM, `--` comments only when
  followed by whitespace/control/EOF, `#` line comments, ordinary `/* ... */`
  comments replaced by a space, executable `/*! ... */` comments preserved
  verbatim and flagged, single/double/backtick quotes with backslash escapes for
  non-backtick quotes and doubled-quote escapes, `DELIMITER` lines only at line
  start after whitespace with no pending SQL, exact delimiter matching and a
  trailing statement. No SQL mode (`NO_BACKSLASH_ESCAPES`) is consulted, matching
  the native splitter.
- **Wrapper model:** native top-level statements (for example
  `DROP PROCEDURE`, `CREATE PROCEDURE`, `CALL`, `DROP PROCEDURE`) are indexed as
  non-effective operations. The `CREATE PROCEDURE add_migration()` body is split
  into inner statements with preserved source offsets/lines. Guard/ledger/control
  chunks are non-effective; actual body SQL is `role: "effective"`,
  `effective: true` with condition
  `{"type": "ledger_guard", "guard_form": ..., "ledger_id": ...}`. Every native
  statement gets at least one operation. Both guard forms (`count_if_v0`,
  `if_not_exists`) and variants are recognized; the observed unquoted numeric ID
  form is handled by generic literal parsing.
- **Source spans:** each operation carries `source` (`start_line`, `end_line`,
  1-based; `start_offset`, `end_offset`; `statement_sha256`) and a
  `raw_excerpt` of at most 240 characters, so every claim can be checked against
  the exact active file bytes.
- **Streams are independent:** dependencies, schema evolution and ordering are
  computed per database/stream unless a SQL statement qualifies a cross-database
  target or read.

## 5. Schema catalog and selector refinement

- The baseline schema catalog is keyed by database (`world`, `characters`,
  `logon`, `logs`) and table, with columns
  `{name, type, nullable, default, auto_increment}`, primary key, unique keys,
  keys, foreign keys and `source` (`baseline` or `migration`).
- Baseline extraction parses only `CREATE TABLE` DDL from `sql/characters.sql`,
  `sql/logon.sql`, `sql/logs.sql`, and from the shipped world archive
  `sql/turtle/world_full_*.7z` via `tar -xOf`. **No baseline rows are read,
  stored or indexed.** Missing baseline files/archives produce diagnostics, not
  a fatal error. The catalog is auxiliary schema metadata, not part of the
  migration corpus; `schema_catalog_sha256` is recorded in the manifest.
- `SchemaState.refine_operation` promotes a WHERE clause to
  `exact_single_key` or `exact_composite_key` only when it matches the table's
  primary or unique key with all key columns and literal values. IN-lists on
  keys become `finite_key_set` (bounded list, `truncated`, `original_count`);
  other predicates become `range` or `predicate`; INSERT rows derive row keys
  only when key columns are present and rows are not truncated. Non-key cases
  keep `predicate`, `join_derived`, `subquery_derived`, `all_rows` or `unknown`
  with evidence fields. Keys are never invented from column names without schema
  evidence.
- `SchemaState.apply_operation` applies CREATE/DROP/ALTER/TRUNCATE DDL in
  native stream order and records schema version/diagnostics.

## 6. Storage, determinism and cache

- **Canonical serialization:** sorted-key UTF-8 JSON; compact sorted JSON with
  LF-separated JSONL records (`ensure_ascii=False`, `allow_nan=False`). Digests
  and `plan_digest` use canonical compact JSON. Canonical artifacts contain no
  timestamps, absolute paths or machine names.
- **Atomic writes:** temp file in the destination directory, flush, `fsync`,
  `os.replace`, best-effort directory fsync. JSONL artifacts are written to a
  temp file then replaced. Journal appends are flushed and `fsync`ed.
- **Artifact set under `generated/`:** `manifest.json`, `migrations.jsonl`,
  `operations.jsonl`, `dependencies.jsonl`, `findings.jsonl`, `coverage.json`,
  `lineage.jsonl`, `overrides.jsonl`, `consolidation_candidates.jsonl`,
  `consolidation_report.json`, `schema_catalog.json`, optional `index.sqlite`.
  `manifest.json` lists the digests/sizes of all artifacts except itself and the
  SQLite cache.
- **SQLite is a disposable query cache.** `index.sqlite` is derived only from
  the canonical JSONL artifacts, can be rebuilt deterministically, and is not a
  source of truth or an input to manifest integrity. Deleting it loses nothing.
- **Generated artifacts are local-only** (not committed) because of size;
  `build` reproduces them deterministically from the active corpus, config,
  schema metadata and suppressions.
- **Config fingerprint:** `config.py` hashes canonical non-absolute config fields
  (paths relative, parser limits, fixture flag); changing config invalidates
  bound verification/approval expectations via fingerprints.

## 7. Maintenance, verification, history and rollback

The maintenance architecture is layered so each gate can fail closed:

1. **Candidate audit** (`consolidation.audit_candidates`) reads the index
   operations/lineage/dependencies/findings and eligibility assessments to
   produce candidates with evidence, blockers and estimated reduction. It never
   changes files.
2. **Plan construction** (`build_plan_from_candidates`, `build_edit_plan`) saves
   a canonical plan under `state/plans/<plan_id>.json` with target head, active
   corpus digest, config/schema/runner fingerprints, per-file before/after
   hashes, lossless unified patch and edits, intended effects, expected
   differences, eligibility evidence, dependency analysis, verification
   requirements, rollback feasibility, reason and
   `approval_scope: "single-plan-bound"`. `plan_digest` is the SHA-256 of the
   canonical plan object without `plan_digest`; any change to SQL bytes,
   eligibility, runner/config/schema or the plan changes the digest.
3. **Verification** (`verification.verify_plan` / `verify_active_corpus`) loads
   and preflights a profile: only local hosts, `disposable: true`, database
   prefix `mi_verify_`, `password_env` (never inline passwords), `mariadb`
   client executable and MariaDB server version check. It writes
   `state/verifications/<plan_digest>.json` bound to the plan digest,
   verification digest, config fingerprint, active corpus digest and
   profile/environment fingerprint (active-corpus verification writes
   `state/verifications/active-<corpus_digest>.json`). Recognized profile keys
   include `database_prefix`, `client`, `dump_client`, `runner_mode`,
   `runner_command`, `keep_databases` and `timeout_seconds` in addition to the
   frozen contract fields; inline password fields are rejected with exit `2`.
   Fixture verification (`kind: "fixture"`) is
   accepted only in `fixture_mode` repos, validates static hashes/expected
   differences only, records `verification_kind: "fixture-synthetic"` and
   `runtime_verified: false`, and must never be labeled MariaDB runtime
   evidence. Unavailable infrastructure returns a clear error and exit code 5
   without writing verified evidence.
4. **History** (`history.History`): `maintenance_history/history.jsonl` is an
   append-only hash chain (`event_hash = sha256(canonical event without
   event_hash)`, `prev_event_hash` links to the previous event or 64 zeros for
   genesis). Blobs are content-addressed full exact bytes under
   `blobs/sha256/<sha>`. The initial snapshot records hashes only, not full
   baseline blobs; every managed transaction captures exact before/after blobs
   for its affected paths. Missing preimages are reported honestly.
5. **Transaction apply** (`transaction.apply_plan`): requires exact
   `approve_digest == plan_digest`, fresh eligibility, affected paths matching
   their before hashes, no incomplete transaction, valid bound verification
   evidence (MariaDB disposable on real repositories; fixture only in
   `fixture_mode`), an exclusive active lock, staging under `state/staging`,
   durable journal events (`prepared`, `applied`, `committed` or `aborted`),
   controlled replacement/deletion of affected files only, and post-apply index
   regeneration plus corpus digest/runner inventory/history consistency checks.
   On failure it restores exact preimages, removes only files it created,
   rebuilds the index and appends failure evidence. Unrelated edits on other
   paths are preserved. Test-only crash injection uses
   `MIGRATION_INDEX_CRASH_AT` (`after_prepare`, `mid_apply`,
   `after_apply_before_commit`, `after_commit_before_cleanup`, raising
   `SystemExit(90)`).
6. **Recovery** (`transaction.recovery_status` read-only,
   `recovery_restore`): recovers only an incomplete transaction, restores
   validated exact bytes, is idempotent, and refuses to overwrite later external
   edits.
7. **Rollback** (`rollback.build_rollback_plan`, `apply_rollback`): a rollback
   is a new linked transaction (`rollback_of`), LIFO by default. An older
   transaction is allowed only when no later transaction overlaps affected
   paths, migration IDs, tables/dependencies or schema; otherwise it is blocked
   with a conflict report and ordered-rollback/compensating-patch recommendation.
   It restores exact before bytes, restores deleted files, removes created-by-tx
   files only if unchanged, verifies current hashes match the transaction's
   after hashes, blocks on external edits or deployed migration-identity
   conflicts, requires fresh verification evidence and exact digest approval,
   records `rolled_back` events and rebuilds the index. It never executes SQL
   and never modifies the native ledger.

## 9. Human-readable catalogue generator

`documentation.py` consumes only canonical index artifacts (`manifest.json`, `migrations.jsonl`,
operations/lineage/overrides/findings/candidates via SQLite or JSONL fallback), the permanent
maintenance ledger (`History.verify`, events/blobs/manifests) and plan/verification state metadata.
It does not parse SQL, scan active directories directly or touch excluded directories. It renders
deterministic Markdown under `docs/database/migration-index/catalogue/` using the versioned
`category_map.json` and stable migration/transaction report identifiers derived from index ids
(unsafe/excluded tokens collapse to hash-based slugs). Candidate rows retain every duplicate
candidate ID as an independent row with a unique row-level page/anchor assignment; large migration
sections and catalogue lists are split into linked pages with explicit “nothing omitted” coverage
notices. Publication validates existing catalogue ownership against `generated_manifest.json`
(refusing unowned files), renders in a private sibling staging directory, rechecks index/ledger/state
inputs before publishing, and swaps atomically using the tested Windows-safe directory/file publish
fallback (old files moved to backup first, stale files removed on success, installed files removed
and all old files restored on failure). `docs verify` uses a lightweight loader (skipping large
detail maps) and is read-only; it checks freshness, ownership, hashes/sizes, migration/category/
transaction reconciliation and all relative links including generated anchors/headings; `build` and
committed/state-changing CLI hooks regenerate best-effort and report `stale_docs` without rewriting
history when rendering fails. See
[usage.md](usage.md), [catalogue-runbook.md](catalogue-runbook.md) and
[testing.md](testing.md).

## 8. Deviations and trade-offs (recorded)

From [ADR 0001](decisions/0001-migration-index.md) and the frozen contracts:

- `schema_catalog.json` extracts only DDL metadata from the shipped world dump
  and baseline schema SQL to resolve keys without indexing baseline rows/dumps.
  It is auxiliary schema metadata, not part of the migration corpus, and a
  missing baseline is diagnostic rather than fatal.
- Canonical generated JSONL/SQLite artifacts are intentionally not committed
  (size). Compact reports, docs, schemas, code and reproducible build/test
  commands are delivered; the local generated index is produced by `build`.
- `edit plan` accepts an optional `--expected-differences` manifest in addition
  to the base CLI example, because semantic manual corrections must declare
  expected differences for verification.
- Suppression expiry is evaluated against the build/query date; the suppressions
  digest is recorded separately from canonical inputs.
- The disposable MariaDB verification harness is implemented but not exercised
  on the maintainer machine unless a local MariaDB server/client and profile are
  supplied; the environment audit observed no `mariadb`/`mysql` executable. The
  fixture verification path is synthetic-only and explicitly labeled
  `runtime_verified: false`.
- Static lineage is conditioned on the ledger guard and cannot model triggers,
  cascades, dynamic SQL, routines/events or runtime ledger contents; broad,
  predicate, join/subquery-derived and unresolved operations remain explicit
  coverage gaps. See [limitations.md](limitations.md).
- No automatic baseline sealing/edit path for protected/applied migrations is
  implemented. Correcting a protected migration is a distinct forward-correction
  workflow requiring a new migration and owner review, not pure consolidation.
