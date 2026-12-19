# Migration index maintenance and CI guide

This guide covers day-to-day maintenance of the active migration index, the
checksum and history policies, schema/parser upgrades, CI behavior, and known
limits. It complements the frozen contracts in
[`tools/migration_index/INTERFACES.md`](../../../tools/migration_index/INTERFACES.md),
the architecture decision in
[`decisions/0001-migration-index.md`](decisions/0001-migration-index.md),
the deployment contract in [`deployment-safety.md`](deployment-safety.md),
the native runner audit in [`native-runner.md`](native-runner.md), and the
test instructions in [`testing.md`](testing.md).

The index is read-only decision support. It never replaces MariaDB, the native
`mangosd`/`realmd` migration runner, or each database's `migrations` ledger.

## 1. Regenerating after a new migration

> **Human-readable catalogue:** `build` regenerates the tracked generated Markdown under
> `docs/database/migration-index/catalogue/` (owned by `generated_manifest.json`) in addition to
> the local `tools/migration_index/generated/` index. Run
> `python -B tools/migration_index/mi.py docs verify` after rebuilding; regenerate explicitly with
> `mi.py docs generate` after planning/verification/apply/rollback or state changes. Never
> hand-edit catalogue files or delete unowned files; manual docs in the parent directory are
> preserved. See [catalogue-runbook.md](catalogue-runbook.md).

A normal new migration is a **new** active file directly under
`sql/migrations/` named `YYYYmmddHHMMSS_<world|characters|logon|logs>.sql`
using the native stored-procedure wrapper. Never edit, rename, or delete an
existing active migration to make room for it; add a new migration id instead.

1. Add the new migration file.
2. Rebuild and check the index from the repository root:

   ```sh
   python -B tools/migration_index/mi.py build
   python -B tools/migration_index/mi.py check
   python -B tools/migration_index/mi.py docs verify
   ```

   `build` writes both the local canonical index and the tracked human-readable catalogue;
   `docs verify` is read-only and checks freshness/ownership/hashes/links.

   Equivalent package invocation:

   ```sh
   PYTHONPATH=tools/migration_index python -B -m migration_index build
   PYTHONPATH=tools/migration_index python -B -m migration_index check
   PYTHONPATH=tools/migration_index python -B -m migration_index docs verify
   ```

3. Run the test suite and (optionally) the benchmark described in
   [`testing.md`](testing.md).
4. Commit the migration and any related tooling/docs/tests. Do **not** commit
   the generated index under `tools/migration_index/generated/`: the manifest,
   JSONL streams and SQLite cache are reproducible local/CI outputs, not
   tracked source.

`build` writes the generated artifacts atomically and replaces a valid index
only after the build succeeds. `check` never writes. Both refuse to traverse
nested directories (including archived/historical SQL folders), symlinks,
baseline dumps as migration inputs, and `*_db_updates.sql` merge outputs.

### Managed-edit policy for existing active files

CI enforces the owner maintenance rule for `sql/migrations`:

- **Added** direct active migration files are allowed.
- **Modified, deleted, renamed-away, or type-changed** existing direct active
  files require committed transaction evidence in
  `tools/migration_index/maintenance_history/history.jsonl`.
- The committed journal must pass history verification, be committed at `HEAD`
  with no uncommitted changes, contain a `committed` event whose
  `affected_paths` includes the file, whose `after_blobs` SHA-256 matches the
  current exact file bytes, and whose committed `after_manifest` records the
  same SHA-256 for the path. A deletion requires a committed event with the
  path in `before_blobs`, no live after blob for that path, and a committed
  after manifest that omits it.
- If evidence is missing, the policy step exits nonzero. It never auto-applies,
  repairs, or approves a plan. Managed transactions are performed only through
  the owner-approved, digest-bound workflows documented in
  [`deployment-safety.md`](deployment-safety.md).

Nested paths that are not direct children of the configured active migrations
root are outside the active corpus and are not read by discovery or the index.

## 2. Checksum drift policy

The canonical manifest records the active input fingerprint (relative path to
SHA-256), the corpus digest, and the configuration, ordering and parser
fingerprints. Canonical JSON/JSONL artifacts contain no absolute repository
paths, host names, or wall-clock timestamps.

Drift has two distinct meanings:

- **Index staleness (recoverable):** the working tree changed after the last
  local build, or a new active file was added. `check` reports stale/missing
  artifacts (exit code `1`); query and plan commands that require a missing or
  stale index exit `3`. Re-run `build`, then `check`; the result is
  deterministic for the same inputs and configuration.
- **Protected SQL drift (not silently recoverable):** the exact bytes of an
  existing active migration differ from what the index/history recorded.
  `check` detects the changed SHA-256, history verification/recording reports
  the difference, and CI blocks the protected edit without committed
  transaction evidence. Do not normalize, reformat, or rewrite an existing
  migration to silence drift: applied realms skip it based on the id-only
  native ledger, while fresh installs would execute the changed bytes, creating
  divergent deployments. Add a new migration id or follow the owner-approved
  consolidation/rollback process with fresh eligibility and verification.

Checksums in the index and history are evidence for review; they are not
permission to edit SQL. Eligibility remains fail-closed (`unreleased-confirmed`
with matching SHA-256, owner attestation, and proven upgrade compatibility),
and no force/bypass flag exists.

## 3. Parser gaps and review workflow

The parser indexes every discovered active file and statement, but unsupported
or dynamic constructs remain explicitly uncertain rather than silently dropped.
Review these signals after adding migrations or changing parser logic:

- `manifest.json` / `migrations.jsonl`: counts, `unresolved_count`, scope and
  parse diagnostics.
- `coverage.json`: file, statement, operation and unresolved coverage, construct
  counts, and limitations.
- `findings.jsonl`: categories such as `unresolved_operation`,
  `dynamic_sql_unresolved`, `trigger_possible`, `coverage_gap`, and
  `schema_order_hazard`.
- `operations.jsonl`: `parse_status` (`parsed|partial|unresolved`),
  `confidence`, flags and source spans.

Known static limitations to review, not paper over:

- Effective body operations stay conditional on the native ledger guard until
  runtime evidence exists; static exactness is not runtime proof.
- Dynamic SQL (`PREPARE` / `EXECUTE` / `DEALLOCATE`) and unresolved SQL keep
  source spans and diagnostics; they may hide reads/writes.
- Triggers, stored routines, events, cascades, subqueries and join-derived
  writes are not fully modeled. Multi-table updates are flagged.
- Large `INSERT` row lists and `IN` lists are bounded by
  `max_insert_rows` and `max_in_values` in
  [`tools/migration_index/config.toml`](../../../tools/migration_index/config.toml);
  truncation flags remain visible.
- Baseline schema evidence depends on the configured baseline dumps and the
  world archive glob. Missing baseline input produces diagnostics rather than
  invented keys; non-key predicates keep predicate/evidence fields.
- Executable comments (`/*! ... */`), nonstandard wrappers, unusual delimiters
  or syntax not matched by the parser stay unresolved with diagnostics.
- External module SQL, baseline rows/dumps, generated merge files and excluded
  historical directories are never part of the active corpus.

When a parser gap matters, add or extend a disposable fixture test, update the
parser intentionally, bump the parser version if the canonical model/output
changes, rebuild, and record any suppressions with rationale, owner and expiry
in `tools/migration_index/suppressions.json`. Never suppress a finding merely
because the explanation is inconvenient; suppressed findings remain present
and visible with `suppressed: true`.

## 4. Schema, parser and tool upgrades

Version constants live in `tools/migration_index/migration_index/__init__.py`
and are repeated in the canonical schemas under
`tools/migration_index/schemas/`:

- `schema_version`: currently `1`, used by canonical artifacts and JSON
  schemas.
- `tool_version`: currently `0.1.0`.
- `parser_version`: currently `1.0`.
- `ordering_policy`: `native_cmake_glob_lexicographic_v1` (per-stream
  lexicographic filename/ID order; no invented global ordering).

Upgrade rules:

1. Keep the canonical JSON/JSONL model deterministic and versioned. Any
   incompatible field or semantic change bumps `schema_version` and updates the
   JSON schemas, docs and tests together; do not change the meaning of a field
   in place.
2. Parser output changes that affect canonical artifacts bump or update the
   parser version in the release metadata and require rebuilding generated
   artifacts. Old generated artifacts are disposable and are not migrated in
   place.
3. Change configuration, ordering or schemas only with corresponding fixture
   tests. A new configuration fingerprint invalidates cached index artifacts
   and old verification evidence bound to the previous plan/config/corpus.
4. Schema JSON files use JSON Schema draft 2020-12. Keep them parseable valid
   JSON and validate them in the reproducibility suite.
5. `fixture_mode = true` is legal only in a disposable non-Git directory that
   contains `.migration-index-fixture`. It is refused in a Git checkout and
   must never be used to bypass real-repository verification.

## 5. History integrity

The append-only maintenance history lives under
`tools/migration_index/maintenance_history/`:

- `history.jsonl`: hash-chained events (`seq`, `prev_event_hash`,
  `event_hash`, UTC timestamp, transaction id, event type, actor, reason,
  plan digest, before/after corpus digests, affected paths, blobs, ids and
  verification/approval metadata).
- `blobs/sha256/<sha256>`: exact content-addressed bytes captured for affected
  paths before/after a managed transaction.
- Transaction manifests and state evidence are separate from active migrations
  and never placed under `sql/migrations`.

Rules:

- Never delete, reorder, edit, squash or rewrite journal entries or blobs.
  Rollback is a new linked transaction recorded in the journal, not deletion
  of history.
- Run `python -B tools/migration_index/mi.py history verify` (or the CI step)
  whenever the journal exists. CI runs verification automatically when
  `history.jsonl` is present.
- Committed transaction evidence is read from `HEAD` by the managed-edit
  policy; uncommitted or malformed journals fail closed.
- A failed apply records failure/abort evidence and restores exact preimages.
  Recovery restores only validated incomplete transactions and refuses to
  overwrite later unrelated edits.
- History never replaces the native `migrations` ledger. Never delete or edit
  rows in a live database's `migrations` table.

## 6. CI workflow details

The workflow lives at
[`.github/workflows/migration-index.yml`](../../../.github/workflows/migration-index.yml)
and is named **Migration Index**. It has `contents: read` permissions and only
pinned actions (`actions/checkout@v6`, `actions/upload-artifact@v7`). It never
commits, pushes, deploys, or auto-applies maintenance plans.

### Triggers

- `pull_request` and `push` to `main`, limited to paths:
  `sql/migrations/**`, `tools/migration_index/**`,
  `docs/database/migration-index/**`, and
  `.github/workflows/migration-index.yml`.
- `workflow_dispatch`.
- Excluded historical SQL locations are separate paths and are not workflow
  triggers; the workflow never scans or opens them. Documentation-only changes
  do not run runtime database verification.

### `static-index` job

Runs on `ubuntu-latest` with a 60-minute timeout:

1. Executes the unit test discovery command from [`testing.md`](testing.md)
   with `MI_SKIP_SLOW=1` (the opt-in 13-minute real-corpus rebuild test is
   skipped in CI because later steps perform the real builds), with a fallback
   to direct `unit`, `integration` and `regression` directory discovery if
   package-recursive discovery reports no tests.
2. Builds the index in the working tree (`mi.py build`), which also regenerates
   the tracked human-readable catalogue under
   `docs/database/migration-index/catalogue/` (canonical JSONL/SQLite artifacts
   stay local/CI outputs).
3. Runs `mi.py check` and requires exit code `0`.
4. Runs `mi.py docs verify` (read-only freshness, ownership, hashes and
   links) and `git diff --exit-code -- docs/database/migration-index/catalogue`
   to prove the catalogue regenerated by `build` is complete and deterministic
   against committed documentation (no duplicate full `docs generate` run in
   CI, avoiding a second ~17-minute render).
5. Records hashes of canonical `.json`/`.jsonl` artifacts (excluding disposable
   SQLite caches), rebuilds without SQLite, and fails if the manifest or JSONL
   bytes change.
6. Appends build counts and coverage JSON to `GITHUB_STEP_SUMMARY`.
7. Proves the job left SQL untouched with
   `git diff --exit-code -- sql/migrations sql/turtle`.
8. Verifies `maintenance_history/history.jsonl` when present.
9. Runs the managed-edit policy for modified/deleted existing active files.
10. Uploads only bounded artifacts (`manifest.json`, `coverage.json`,
    `schema_catalog.json`, `consolidation_report.json`, `migrations.jsonl`,
    `catalogue/generated_manifest.json`, `catalogue/README.md`) with
    `retention-days: 14` and `if-no-files-found: ignore`. Huge
    `operations.jsonl`, `index.sqlite`, `findings.jsonl`, `overrides.jsonl` and
    `consolidation_candidates.jsonl` are intentionally not uploaded.

### `changes` and `mariadb-integration` jobs

The `changes` job classifies changed paths. `mariadb-integration` runs on
`ubuntu-latest` only for `workflow_dispatch` or when active migrations/tooling
changed; docs-only changes skip it. When it runs:

- A disposable MariaDB service uses the pinned image `mariadb:10.11` with a
  fixed dummy CI root password (not a repository secret).
- The client package (`mariadb-client`) and `bsdtar` archive helper
  (`libarchive-tools`, used to stream the `.7z` world baseline) are installed
  on the runner.
- A temporary profile under `${RUNNER_TEMP:-/tmp}` is generated with
  `kind = "mariadb-disposable"`, `disposable = true`, `host = "127.0.0.1"`,
  `port = 3306`, `user = "root"`,
  `password_env = "MIGRATION_INDEX_CI_MARIADB_PASSWORD"`,
  `database_prefix = "mi_verify_"`, and `client = "mariadb"`.
- The job builds the index and runs
  `python -B tools/migration_index/mi.py verify --profile "$MI_PROFILE"`.
  Plan-bound verification (when a plan exists) uses
  `verify --profile PROFILE --plan PLAN_ID`; plans are never applied by CI.

The local execution status of these jobs is recorded in
[`testing.md`](testing.md). The workflow file is static-checked locally, but it
has not been executed in GitHub Actions from this checkout.

## 7. Committed content vs CI artifacts

- **Tracked/committed source under `tools/migration_index/`:** standard-library
  Python code, `config.toml`, `category_map.json`, JSON schemas, default fail-closed
  `eligibility.json` / `suppressions.json`, tests, `INTERFACES.md`, benchmark,
  and the CI workflow. Compact docs live under
  `docs/database/migration-index/`. Committed maintenance transactions add
  only their journal/blobs/manifests under `maintenance_history/` as evidence.
  The generated human-readable Markdown under
  `docs/database/migration-index/catalogue/` is deterministic, owned by
  `catalogue/generated_manifest.json`, and tracked as reviewable documentation
  (regenerated from canonical inputs; manual guides outside `catalogue/` are
  never overwritten).
- **Not tracked:** generated `tools/migration_index/generated/` artifacts
  (`manifest.json`, `*.jsonl`, `coverage.json`, `schema_catalog.json`,
  `index.sqlite`, reports). They are deterministically rebuildable from active
  inputs plus tool/config versions and can be large.
- **CI artifacts:** bounded copies of selected reports for review/debugging,
  retained for 14 days. They are not authoritative inputs and are never used to
  authorize SQL edits or replace a local deterministic rebuild.

## 8. Supported upgrade matrix and limitations

The matrix is derived from the native runner behavior in
[`native-runner.md`](native-runner.md) and the fail-closed eligibility contract
in [`deployment-safety.md`](deployment-safety.md); runtime behavior is not
invented by the index.

| Deployment / change scenario | Native runner consequence | Index / maintenance support |
| :--- | :--- | :--- |
| Fresh install / fresh dump with all compiled active ids | Applies all active files per stream in compiled/ledger order | Supported: index covers direct active files and static operations; static evidence stays conditional on ledger guards |
| Existing realm missing a newly added compiled id | Fails startup when auto-update is disabled; auto-update path applies the missing file when enabled and directory/suffix resolve | Add new migration ids only; model both fresh and existing-path effects and keep new SQL safe for already-migrated data; never assume a timestamp watermark |
| Existing realm with extra ledger ids | Warning only, startup succeeds | Supported/read-only: index never assumes ledger rows are deleted or rewritten; removing old compiled files turns old ids into warnings only after recompilation |
| Editing/renaming/deleting an existing active file | Alters fresh-install behavior while applied realms skip the old id; missing compiled file fails startup | Blocked by default. CI requires committed transaction evidence; do not edit applied SQL. Use a new migration id |
| Consolidating or removing old migrations into a new id | New id runs on existing realms; old ledger ids remain; fresh dumps execute only the new compiled set | Owner-approved plan only: eligibility (`unreleased-confirmed`, matching SHA-256, owner attestation, proven upgrade compatibility), fresh verification bound to the exact plan/config/corpus, exact digest approval, and committed history; rollback is a new linked transaction |
| Historical/excluded SQL directories or merge outputs | Outside the native active glob/corpus or not consumed as migrations | Excluded from discovery, index and workflow triggers; never opened or traversed |
| Local static use on Linux/macOS/Windows | No database required | Python 3.11+ standard library only; CI runs on Ubuntu; `resource` is optional in the benchmark on platforms without it |
| Disposable MariaDB runtime verification | Not performed by `check`; only explicit `verify` with a valid profile | CI uses `mariadb:10.11` with local disposable profile; locally parse/verification code can be tested with fixtures, but real MariaDB execution requires a local server/client and is not claimed until observed |

Known limitations:

- Static analysis cannot prove runtime equivalence or detect all trigger,
  dynamic SQL, cascade, procedure or concurrent effects.
- The native `migrations` ledger stores ids only (no checksum or body hash), so
  index/history checksums are external evidence, not a database constraint.
- Baseline world schema metadata is extracted only if the configured archive is
  available; absent baselines weaken key evidence and yield diagnostics.
- The tool intentionally does not provide a force/bypass flag for eligibility,
  verification, history or rollback refusals.
- MariaDB verification refuses remote/production-like targets and requires
  MariaDB (not MySQL); fixture-kind verification is synthetic and is never
  labeled runtime MariaDB evidence.
- Existing repository CI scripts that use `mysql:5.6` for dump checks are
  separate from this tool's MariaDB disposable verification job.

## 9. Troubleshooting

Exit codes used by the CLI/modules:

| Code | Meaning | Typical action |
| :--- | :--- | :--- |
| `0` | Success | Continue |
| `1` | Check/verification/test failure | Read diagnostics/errors; do not suppress or bypass |
| `2` | Invalid argument, configuration or unknown ID | Fix command/config/manifest path |
| `3` | Stale, missing or malformed index/artifact | Run `mi.py check`, inspect errors, rebuild with `mi.py build` |
| `4` | Blocked (eligibility, approval, verification or recovery refusal) | Resolve the stated prerequisite/attestation/evidence; never force |
| `5` | Verification infrastructure unavailable | Fix client/server/network/local profile environment; no verified evidence is written |

Common problems:

- **`check` says the index is stale:** the working tree changed or artifacts
  are missing. Rebuild and verify determinism; confirm generated files are not
  being hand-edited.
- **Deterministic rebuild mismatch:** compare artifact hashes and run
  `python -B tools/migration_index/benchmark.py --repo-root . --config tools/migration_index/config.toml --json`;
  look for newly introduced absolute paths, host names, timestamps, unordered
  dictionaries, or set iteration in canonical output.
- **`fixture_mode` refused:** remove `fixture_mode = true` from the real
  checkout; fixtures must use a disposable non-Git temp directory with
  `.migration-index-fixture`.
- **Managed-edit policy failed:** confirm whether the change modifies/deletes an
  existing direct active migration. Additions are allowed; protected edits need
  committed `committed` history events matching exact current bytes (or a
  documented deletion with before blob). Do not hand-edit `history.jsonl`.
- **History verification failed:** stop maintenance, inspect the reported
  event/chain/blob error, and do not rewrite or delete journal entries. Restore
  a genuinely missing committed evidence file from version control, then
  re-verify.
- **MariaDB job skipped:** docs-only changes intentionally skip runtime
  verification; use `workflow_dispatch` to force it. Check the `changes` job
  classification log.
- **MariaDB verification exit `5` or unavailable:** verify `mariadb` client in
  `PATH`, server reachable on `127.0.0.1`, disposable password env set,
  database prefix `mi_verify_`, and server reports MariaDB. Never substitute a
  real realm database or record fixture synthetic verification as MariaDB
  evidence.
- **Artifact upload warning:** if a bounded report does not exist,
  `if-no-files-found: ignore` avoids failure; check earlier build/check steps.
  `operations.jsonl` is intentionally absent from uploads.
- **Benchmark query failure:** the JSON result lists each query with exit code
  and error; a failure does not grant permission to skip `check` or tests. On
  Windows, peak RSS may be absent because `resource` is optional; Python
  allocation peak is still reported.
