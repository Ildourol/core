# Migration index CLI usage

Entry point from the repository root:

```sh
python -B tools/migration_index/mi.py [global-options] <command> [command-options]
# or (POSIX shells):
PYTHONPATH=tools/migration_index python -B -m migration_index [global-options] <command> [command-options]
```

Requires Python 3.11+ and only the standard library. Run commands from the
repository root; `--repo-root PATH` points at another checkout or disposable
fixture repo (fixture `config.toml` is read from
`<repo-root>/tools/migration_index/config.toml` unless `--config` is given).

## Global options, output and exit codes

| Option | Meaning |
| :--- | :--- |
| `--config PATH` | Explicit `config.toml` path (also honored via `MIGRATION_INDEX_CONFIG`). |
| `--repo-root PATH` | Repository/fixture root containing the active migrations and config. |
| `--json` | Machine-readable output. Default is human-readable text. |
| `--limit N` / `--offset N` | Global pagination (default limit: all; offset 0) for list-style commands: `list`, `table`, `record`, `column`, `overrides`, `conflicts`, `dependencies`, `history list`. May be placed before or after subcommands. |
| `--version` | Print tool version (`0.1.0`). |

- **JSON envelope:** `{"schema_version": 1, "command": "<command>", ...}` with
  stable ordering. The exact payload fields vary by command and are additive.
- **Errors** are printed to stderr; non-zero exit codes signal failure.
- **No partial SQL edits:** read-only commands never write active SQL. `build`
  writes generated artifacts/schema catalog (and may record an initial
  hash-only snapshot event in `maintenance_history/` if the journal is absent);
  plan/verify/history commands write only under `state/` (and `--output` only
  where documented); `plan apply`/`rollback apply`/`recovery restore` are the
  only mutators of active migration files and require all gates.

| Exit code | Meaning |
| :--- | :--- |
| `0` | Success; check/verification passed. |
| `1` | Check, verification or comparison failure. In the implemented CLI `check` returns `1` for any validation failure including missing/stale manifest. |
| `2` | Invalid argument, configuration or unknown ID. |
| `3` | Stale, missing or malformed index/artifact required by a query/plan command. Re-run `build`. |
| `4` | Blocked: eligibility, approval digest, verification evidence or recovery refusal. |
| `5` | Verification infrastructure unavailable (for example no local MariaDB/server or client). |

## Read-only index and query commands

Unless noted, these require a current generated index; if the index is
missing/stale they fail with exit code `3` (run `build` first).

| Command | Arguments/options | Purpose |
| :--- | :--- | :--- |
| `build` | `[--no-sqlite] [--rebuild-schema]` + global options | Rebuild the canonical index and generated artifacts from the active root. `--no-sqlite` skips the disposable SQLite cache; `--rebuild-schema` rebuilds the baseline schema catalog. A failed build leaves a valid prior index intact. When no maintenance journal exists yet, `build` also records the hash-only `initial_snapshot` event in `maintenance_history/`; on success it regenerates the human-readable catalogue under `docs/database/migration-index/catalogue/` (reporting stale docs honestly if rendering fails). Never mutates active SQL. |
| `check` | global options | Read-only verification of index freshness, hashes, schema, scope and runner inventory. Exit `0` if valid, `1` if validation fails (implemented CLI returns `1` for stale/missing manifest too). Never modifies files. |
| `stats` | global options | Summary counts (files, statements, operations, effective/unresolved, dependencies, findings), streams, scope and index/corpus identifiers. |
| `list` | `--database DB` | List indexed migrations for one stream (`world`, `characters`, `logon`, `logs`). Paginated by `--limit`/`--offset`. |
| `table` | `--database DB --table TABLE` | Show indexed operations, schema keys and coverage for one table. Paginated. |
| `record` | `--database DB --table TABLE --key col=val [...] [--column COL]` (+ global `--limit`/`--offset`) | Show writes for a record key: exact matches, separate possible broad matches, final static assignments, verified effective value (static index only unless runtime evidence exists), coverage gaps and related dependencies. `--key` may be repeated for composite keys. `--column` narrows to one column. Paginated by global `--limit`/`--offset`. |
| `column` | `--database DB --table TABLE --column COL` | List indexed writes/reads/assignments for a column across migrations. Paginated. |
| `explain` | `--operation ID` | Explain one operation: kind, role, source span, SQL snippet, selector, evidence/confidence, conditions, diagnostics. Unknown ID exits `2`. |
| `overrides` | `--database DB` | List lineage override edges for a database (sequential overrides, same-value rewrites, possible overrides, delete/reinsert, contradictory writes). Paginated. |
| `conflicts` | `[--severity info|low|medium|high] [--database DB]` | List conflict/coverage findings, optionally filtered by severity and/or database. Suppressed findings remain visible with `suppressed: true` and a suppressed count. Paginated. |
| `dependencies` | `--migration ID` | List dependency edges involving a migration ID (`<native_id>_<database>`), including provenance and reasons. Paginated. |
| `coverage` | global options | Report file/statement/operation coverage, unresolved counts, construct counts and limitations. Use this to tell "no matching data" from incomplete static coverage. |

## Human-readable catalogue (`docs`) commands

The dedicated documentation generator (`migration_index/documentation.py`) renders deterministic
Markdown from the canonical index, permanent maintenance ledger and state plan/verification
metadata. It never parses SQL independently, edits active SQL, mutates the ledger or scans
`old_migrations`. Generated output lives under `docs/database/migration-index/catalogue/` and is
owned by `catalogue/generated_manifest.json`; manual guides in the parent directory are untouched.

| Command | Arguments/options | Purpose |
| :--- | :--- | :--- |
| `docs generate` | global options | Regenerate all catalogue/report files from a current index and valid ledger, staging then publishing atomically. Refuses stale/invalid index (`stale_index`, exit `3`), changed inputs during rendering (`stale_docs_input`, exit `3`), corrupt ledger (`invalid_ledger`, exit `3`), or unowned files in the existing `catalogue/` directory (`unowned_generated_file`, exit `4`). Candidate rows preserve duplicate candidate IDs as separate rows with unique row-level page anchors so every link resolves to the exact candidate row; publication fallback is stale-safe and rolls back installed files on failure. |
| `docs verify` | global options | Read-only verification of index freshness, ledger validity, input fingerprint, generated manifest ownership, file hashes/sizes, migration/category/transaction reconciliation and relative links including generated fragment anchors/headings. Exit `0` when valid; exit `1` with actionable error codes (`stale_index`, `stale_docs`, `modified_generated_doc`, `missing_generated_doc`, `unexpected_generated_doc`, `missing_migration_report`, `catalogue_migration_mismatch`, `broken_generated_link`, etc.) otherwise. Never writes. |
| `docs migration` | `ID_OR_PATH` | Resolve one migration by stable index id (`<native_id>_<database>`), active SQL relative path, filename, report path or slug and return/print its generated report. Unknown IDs exit `2` (`unknown_migration`); ambiguous bare native ID across independent streams exits `2` (`ambiguous_migration`) listing the stable choices; traversal/excluded input is rejected (`invalid_argument`). Missing/modified generated report exits `3`. |
| `docs category` | `CATEGORY` | Resolve a category id/title case-insensitively (e.g. `creatures`, `Other`) and return/print the category report; unknown category exits `2` with valid list. |
| `docs history` | global options | Return/print generated history report paths and per-transaction page paths/counts. |

Generated catalogue layout:

- `README.md` — navigation, counts, category links, coverage limitations, regenerate/verify usage.
- `MIGRATION_CATALOGUE.md` — every active migration grouped by stream in native execution order:
  source/report links, categories, tables, statements/operations, known-vs-unknown record coverage,
  operation types, coverage, status flags, consolidation eligibility and plan status.
- `by-migration/<stable-id>.md` (plus flat linked `.statements-NN.md`, `.lineage-NN.md`,
  `.overrides-NN.md`, `.dependencies-NN.md`, `.findings-NN.md`, `.candidates-NN.md` pages when a
  section is large) — identity, documented/inferred summary, affected tables/categories/coverage,
  complete statement inventory, value lineage, supersession, dependencies, findings, consolidation
  assessment, maintenance history and limitations.
- `by-category/<CATEGORY>.md` plus `by-category/<CATEGORY>.operations-NN.md` — overlapping category
  reports and effective-operation detail pages; unknown tables appear under `OTHER.md` →
  **Uncategorized tables**.
- `MIGRATION_HISTORY.md`, `SUPERSEDED_MIGRATIONS.md` (+ `reports/superseded-*.md`),
  `DUPLICATE_MIGRATIONS.md`, `CONFLICTING_MIGRATIONS.md`, `CONSOLIDATION_CANDIDATES.md` (+
  `consolidation/candidates-*.md`), `CONSOLIDATION_HISTORY.md`, `ROLLBACK_HISTORY.md`, and
  `by-transaction/<transaction-id>.md` (when transactions are recorded).
- `generated_manifest.json` — schema/generator version, category-map version/SHA-256, input
  fingerprint over index/ledger/state inputs, counts, migration/category/transaction report maps
  and owned-file SHA-256/size/kind records. Regeneration never deletes unowned files.

`build` regenerates the catalogue after publishing the index; approved `plan apply`, `rollback
apply`, `recovery restore`, plan creation and plan/rollback/active verification also attempt
best-effort regeneration when plan/verification state changes (including failed verification
evidence). If regeneration fails after a committed/refreshed operation, the command reports
`stale_docs` (with `remediation: python -B tools/migration_index/mi.py docs generate`) without
rolling back the committed transaction. Category mapping is defined by the versioned
[`tools/migration_index/category_map.json`](../../../tools/migration_index/category_map.json)
(`version: 1`) and can assign multiple categories per table; unknown tables are never dropped.
See the [catalogue runbook](catalogue-runbook.md) for browse/trace/rollback examples.

### Pagination and truncation

- `--limit N` and `--offset N` are global options and paginate list-style
  commands (`list`, `table`, `record`, `column`, `overrides`, `conflicts`,
  `dependencies`, `history list`) with a `pagination` object in JSON output.
  Human tables may also truncate wide columns for display.
- Parser expansion limits are not pagination: multi-row INSERT expansion is
  capped by `max_insert_rows` (default 256; `insert.rows_truncated: true`,
  `insert.row_count` is the actual source count) and IN-list key sets by
  `max_in_values` (default 256; `selector.truncated: true`,
  `selector.original_count`). Truncated data is incomplete by design and
  reflected in coverage/diagnostics.

### No match vs incomplete coverage

`record` reports an explicit `result_status`: `matched` (exact writes found),
`no_indexed_match` (no exact or broad match and `coverage.complete` is true), or
`incomplete_coverage` (no exact match but gaps exist, so absence cannot be
proven). It separates `possible_broad_matches` from `exact_matches` and reports
`coverage: {complete, gaps}` plus `final_static_assignments` and
`verified_effective_value` (the latter is "not observed" on a static index).
More generally, an empty result from `table`/`column`/`conflicts` can mean the
index has no matching proven record/operation, or the relevant SQL was
`partial`/`unresolved`, used a broad/unresolved selector (`all_rows`,
`predicate`, `join_derived`, `subquery_derived`, `unknown`), exceeded an
expansion cap, or involved dynamic SQL/triggers not statically modeled. Always
inspect `coverage`, `stats` and `explain --operation ID` (or the operation's
`parse_status`, `confidence`, `selector.type`, `flags`, `diagnostics`) before
concluding data is absent. Commands that require a missing/stale index/artifact
exit `3`; no query result should be trusted until `build` succeeds and `check`
returns `0`.

## Verification commands

| Command | Arguments/options | Purpose |
| :--- | :--- | :--- |
| `verify` | `--profile PATH [--plan ID]` | Run verification for a plan (`--plan`) or the active corpus against a verification profile. Writes bound evidence under `state/verifications/` on success (`<plan_digest>.json` for plans; implemented CLI writes active-corpus evidence to `active-<corpus_digest>.json`). |
| `plan verify` | `PLAN_ID --profile PROFILE` | Verify a saved plan against a profile; evidence binds to the plan digest, config fingerprint, active corpus digest and profile. |
| `rollback verify` | `PLAN_ID --profile PROFILE` | Verify a rollback plan against a profile. |

Profiles are TOML or JSON. Recognized keys include `kind`, `disposable`, `host`,
`port`, `user`, `password_env`, `database_prefix`, `client` (default
`mariadb`), `dump_client`, `runner_mode = "mangosd" | "client-emulation"`,
optional `runner_command`, `keep_databases`, `timeout_seconds`, baseline
paths and config inputs:

- `kind = "mariadb-disposable"`: real disposable MariaDB verification. Requires
  `disposable: true`, local host only (`127.0.0.1`, `localhost`, `::1`), port,
  user, `password_env` (name of an environment variable holding the password;
  never inline a password: inline password fields are rejected with exit `2`),
  database prefix `mi_verify_` enforced, baseline paths, client executable
  `mariadb` (default) and runner mode. Rejects non-local hosts, production-like
  database/prefix names, `disposable != true`, missing credential env, missing
  client binary and non-MariaDB servers (must pass MariaDB version check).
  Never uses `shell=True` and never logs secrets. Uses isolated disposable
  `mi_verify_` databases only. Unavailable infrastructure exits `5` and never
  writes verified evidence.
- `kind = "fixture"`: accepted **only** when `fixture_mode = true` in a
  disposable fixture repo (`.migration-index-fixture`, no `.git`). Static
  hash/expected-differences validation only; records
  `verification_kind: "fixture-synthetic"` and `runtime_verified: false`. Must
  never be presented as MariaDB runtime evidence. Refused on the real checkout.

## Consolidation, editing, plans and apply

| Command | Arguments/options | Purpose |
| :--- | :--- | :--- |
| `consolidation audit` | `[--output PATH] [--database DB] [--table TABLE] [--key col=val ...] [--file PATH] [--candidate-type TYPE]` | Audit the index for consolidation candidates; optional filters; `--output PATH` writes the full audit JSON report to that path. Read-only with respect to active SQL. |
| `consolidation show` | `CANDIDATE_ID` | Show one candidate's evidence, proposed edit, eligibility, blockers, risks and required verification. Unknown ID exits `2`. |
| `consolidation plan` | `--candidate ID` (repeatable) or `--batch IDs...` (repeatable; comma/space separated) `--strategy prune|remove-file|combine|split` (default `prune`) `[--target FILE] [--new-id ID] [--expected-differences PATH] [--reason TEXT]` | Build and save a digest-bound consolidation plan under `state/plans/<plan_id>.json`. `combine` requires `--target FILE`; `split` requires `--new-id ID`. Eligibility/scope failures block (exit `4`). |
| `edit plan` | `--file FILE --patch PATCH --reason TEXT [--expected-differences PATH]` | Build and save a lossless unified-diff plan (`manual-edit` or `semantic-change`). The optional `--expected-differences` manifest is accepted for semantic corrections that intentionally change results. |
| `plan show` | `PLAN_ID` | Show the saved plan: files/actions, before/after hashes, patch/diff, intended effects, expected differences, eligibility/dependency analysis, verification requirements, rollback feasibility, plan digest. |
| `plan apply` | `PLAN_ID --approve-digest DIGEST --actor LABEL [--reason TEXT]` | Apply a verified plan via the controlled transaction API. `--actor` is required by the implemented CLI. Requires exact digest approval by the owner, fresh eligibility, clean affected hashes, no incomplete transaction, valid bound verification evidence, exclusive lock, durable journal events and post-apply consistency checks. Exit `4` on any gate refusal (including digest mismatch). |
| `plan verify` | `PLAN_ID --profile PROFILE` | See verification commands. |

`plan apply` and `rollback apply` must display the plan/diff and require the
exact `plan_digest` as `--approve-digest`; there is no force/bypass option. The
owner supplies the digest; an agent must not self-approve.

## History, rollback and recovery

| Command | Arguments/options | Purpose |
| :--- | :--- | :--- |
| `history list` | global options | List maintenance journal events/transactions in sequence. Paginated; missing journal exits `3`. |
| `history show` | `TX` | Show one transaction's (or event ID's) journal events and metadata. Unknown TX exits `2`. |
| `history diff` | `TX` | Show before/after file changes recorded for a transaction (from content-addressed blobs; flags missing preimages). |
| `history verify` | global options | Verify the journal hash chain, event hashes, sequence continuity and blob references. Exit `1` on integrity failure. |
| `rollback plan` | `TX` | Build and save a digest-bound rollback plan (a new linked transaction with `rollback_of: TX`) under `state/plans/`. LIFO default; older transactions may be blocked by overlap conflicts. |
| `rollback verify` | `PLAN_ID --profile PROFILE` | Verify a rollback plan against a profile. |
| `rollback apply` | `PLAN_ID --approve-digest DIGEST --actor LABEL` | Apply a verified rollback plan (`plan_kind: "rollback"`; `--actor` required). Restores exact before bytes, restores deleted files, removes created-by-tx files only when unchanged, appends `rolled_back` events and rebuilds the index. Never executes SQL. |
| `recovery status` | global options | Read-only report of incomplete transactions, lock/staging state and recovery eligibility. Exit `1` if status reports `ok: false`. |
| `recovery restore` | `TX [--actor LABEL]` | Restore validated exact pre-staging bytes for an incomplete transaction; refuses to overwrite later external edits; idempotent. `--actor` defaults to `owner`. |

Details: [consolidation.md](consolidation.md), [editing.md](editing.md),
[history-and-rollback.md](history-and-rollback.md) and
[owner-runbook.md](owner-runbook.md).

## Examples (synthetic fixtures)

The examples below are **synthetic fixture scenarios**, not real-corpus output.
Create a disposable temp directory outside the Git checkout with the
`.migration-index-fixture` marker and a copy of `config.toml` with
`fixture_mode = true`; add only synthetic SQL under its
`sql/migrations/`. `fixture_mode` is refused inside a Git checkout.

```sh
# Synthetic fixture (POSIX shell); FIxture path is a disposable temp directory.
cd "${FIXTURE_ROOT:?not set}"
python -B /path/to/core/tools/migration_index/mi.py --repo-root "$FIXTURE_ROOT" build   # exit 0 on success
python -B /path/to/core/tools/migration_index/mi.py --repo-root "$FIXTURE_ROOT" check   # exit 0 if current
python -B /path/to/core/tools/migration_index/mi.py --repo-root "$FIXTURE_ROOT" stats --json
python -B /path/to/core/tools/migration_index/mi.py --repo-root "$FIXTURE_ROOT" list --database world
python -B /path/to/core/tools/migration_index/mi.py --repo-root "$FIXTURE_ROOT" table --database world --table fixture_table
python -B /path/to/core/tools/migration_index/mi.py --repo-root "$FIXTURE_ROOT" record \
  --database world --table fixture_table --key entry=1 --limit 20 --offset 0
python -B /path/to/core/tools/migration_index/mi.py --repo-root "$FIXTURE_ROOT" coverage --json
```

Expected behavior in the fixture: `build` exits `0` and creates files under
`<fixture>/tools/migration_index/generated/`; editing a synthetic file without
rebuilding makes `check` exit non-zero (stale index); running a query against a
missing index exits `3`; an unknown `explain --operation` ID exits `2`. JSON
output uses the envelope `{"schema_version": 1, "command": "...", ...}`.

Example synthetic consolidation/plan sequence (fixture only, not a real
approval):

```sh
# 1. Audit and inspect a candidate (replace <candidate_id> with the real output of audit).
python -B tools/migration_index/mi.py --repo-root "$FIXTURE_ROOT" consolidation audit --json
python -B tools/migration_index/mi.py --repo-root "$FIXTURE_ROOT" consolidation show <candidate_id>

# 2. Build a plan (saved under state/plans/<plan_id>.json).
python -B tools/migration_index/mi.py --repo-root "$FIXTURE_ROOT" consolidation plan \
  --candidate <candidate_id> --strategy prune --reason "SYNTHETIC fixture plan only"

# 3. Show the plan and its digest, verify it with a fixture profile, then apply
#    ONLY with the owner-provided exact digest in a fixture repo.
python -B tools/migration_index/mi.py --repo-root "$FIXTURE_ROOT" plan show <plan_id>
python -B tools/migration_index/mi.py --repo-root "$FIXTURE_ROOT" plan verify <plan_id> --profile <fixture_profile.toml>
python -B tools/migration_index/mi.py --repo-root "$FIXTURE_ROOT" plan apply <plan_id> \
  --approve-digest <exact_plan_digest> --actor fixture-owner-not-real

# 4. Inspect immutable history.
python -B tools/migration_index/mi.py --repo-root "$FIXTURE_ROOT" history list
python -B tools/migration_index/mi.py --repo-root "$FIXTURE_ROOT" history verify
```

Fixture verification (`kind = "fixture"`) records `runtime_verified: false`; it
is never MariaDB evidence. Real-repository apply also requires a disposable
MariaDB profile and the owner's exact plan-digest approval. Do not use this
document's examples as real-corpus counts or approvals.
