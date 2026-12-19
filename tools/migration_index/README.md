# Migration index, consolidation and rollback tooling

Offline, deterministic, standard-library tooling for the **active** SQL
migrations in `sql/migrations`: it builds a read-only intelligence index
(operations, record/column lineage, overrides, dependencies, conflicts,
coverage), supports candidate discovery for consolidation, builds digest-bound
maintenance plans with verification evidence, and records managed edits and
rollback in an append-only journal.

The tool **never** replaces MariaDB, never replaces the native C++ migration
runner or its per-database `migrations` ledger, and never executes SQL against a
server as part of indexing, planning, history or rollback. The only runtime
database interaction is the opt-in disposable verification harness, which uses
isolated `mi_verify_` databases on a local MariaDB server with an explicit
profile.

Key rules:

- **Scope is strict:** the only active migration root is the direct children of
  `sql/migrations`. Nested directories (including `old_migrations`), baseline
  dumps, module SQL and symlinks are never read, opened, listed recursively or
  indexed. The generated human-readable catalogue under
  `docs/database/migration-index/catalogue/` is also limited to canonical
  index/ledger inputs and validated active links; it never indexes or links
  excluded directories.
- **No automatic SQL edits:** direct manual editing of active migration SQL is
  prohibited. Only positively established Draft migrations (proven not applied
  to persistent databases, not published/distributed/sealed) may be edited,
  consolidated or renamed, and only through a saved, digest-bound plan, bound
  verification evidence and the owner's exact plan-digest approval after
  dependency checks. Immutable, applied, distributed, sealed, unknown and
  superseded migrations are corrected only with new forward-only migrations.
  There is no force/bypass flag. A disposable test apply does not seal a draft
  if that database is rebuilt/restored before retesting; a manifest/index is
  not proof of application status or gameplay.
- **No ledger changes:** the tool never inserts, edits or deletes rows in the
  native `migrations` table.
- **Evidence is explicit:** every effective operation is conditional on the
  native ledger guard until runtime observed; differing values alone never prove
  a gameplay bug.

## Prerequisites

- Python **3.11 or newer** (uses `tomllib` and modern typing syntax).
- **No third-party Python packages.** Only the standard library is used.
- Optional for runtime verification: a local MariaDB **server** and the
  `mariadb` client executable, reachable only on `127.0.0.1`, `localhost` or
  `::1`, for a disposable profile (`kind = "mariadb-disposable"`).
- Optional for world baseline schema metadata: `tar` (available on Windows 10+
  and Linux) to extract only `CREATE TABLE` DDL from
  `sql/turtle/world_full_*.7z` (7z is supported by bsdtar). Missing baseline
  metadata is reported as a diagnostic and is not fatal.
- Generate and verify the human-readable catalogue against the current index
  and permanent ledger:

```sh
python -B tools/migration_index/mi.py build            # index build also regenerates the catalogue
python -B tools/migration_index/mi.py docs generate    # regenerate from a current index/ledger
python -B tools/migration_index/mi.py docs verify      # read-only freshness/ownership/hash/link check
python -B tools/migration_index/mi.py docs migration 20260101000001_world
python -B tools/migration_index/mi.py docs category creatures
python -B tools/migration_index/mi.py docs history
```

Generated Markdown is written under `docs/database/migration-index/catalogue/`
(README navigation, master catalogue, per-migration reports, category pages,
supersession/duplicate/conflict/consolidation audits, consolidation/rollback
history and per-transaction pages). It is owned by
`catalogue/generated_manifest.json`; manual guides in
`docs/database/migration-index/` are outside that directory and are never
deleted by regeneration. See
[catalogue-runbook.md](../../docs/database/migration-index/catalogue-runbook.md)
and the versioned category mapping
[`category_map.json`](category_map.json).
- No network access and no new services are required for static use.

## Quick start

Run from the repository root. Two equivalent entry points exist:

```sh
# Launcher script (works in any shell, including Windows PowerShell):
python -B tools/migration_index/mi.py <command> [options]

# Module form (POSIX shells):
PYTHONPATH=tools/migration_index python -B -m migration_index <command> [options]

# Module form (Windows PowerShell):
$env:PYTHONPATH = "tools/migration_index"
python -B -m migration_index <command> [options]
```

Build and check the index:

```sh
python -B tools/migration_index/mi.py build
python -B tools/migration_index/mi.py check
```

`build` writes the canonical generated artifacts (local-only, see below) and
the optional disposable SQLite cache. `check` is read-only and verifies that the
index is fresh, well-formed, in scope and consistent with the active root.

Common read-only queries (all accept `--json`):

```sh
python -B tools/migration_index/mi.py stats
python -B tools/migration_index/mi.py list --database world
python -B tools/migration_index/mi.py table --database world --table creature_template
python -B tools/migration_index/mi.py record --database world --table creature_template --key entry=12345
python -B tools/migration_index/mi.py column --database world --table creature_template --column name
python -B tools/migration_index/mi.py explain --operation <operation_id>
python -B tools/migration_index/mi.py overrides --database world
python -B tools/migration_index/mi.py conflicts --severity high
python -B tools/migration_index/mi.py dependencies --migration <migration_id>
python -B tools/migration_index/mi.py coverage
```

Global options (may be placed before or after subcommands): `--config PATH`,
`--repo-root PATH`, `--json`, `--limit N`, `--offset N`, and `--version`.
`--limit`/`--offset` paginate list-style commands (`list`, `table`, `record`,
`column`, `overrides`, `conflicts`, `dependencies`, `history list`).
Human-readable output is the default; `--json` returns the stable envelope
`{"schema_version": 1, "command": ..., ...}`. Errors are printed to stderr.

Exit codes (all CLI commands and modules):

| Code | Meaning |
| :--- | :--- |
| `0` | Success / check or verification passed |
| `1` | Check, verification or comparison failure |
| `2` | Invalid argument, configuration or unknown ID |
| `3` | Stale, missing or malformed index/artifact required by a query/plan command (rebuild with `build`) |
| `4` | Blocked (eligibility, approval, verification or recovery refusal) |
| `5` | Verification infrastructure unavailable (for example no local MariaDB) |

Implemented CLI notes: `check` returns `0` when the index is valid and `1` when
validation fails (including a missing or stale manifest); query commands that
need a missing/stale artifact return `3`. `build` accepts `--no-sqlite` and
`--rebuild-schema`; when the maintenance journal does not exist yet, `build`
also records the initial hash-only snapshot in `maintenance_history/`.

See [usage.md](../../docs/database/migration-index/usage.md) for every command,
flag and output contract.

## Consolidation, editing, plans, history and rollback

These workflows mutate nothing until an owner approves an exact plan digest:

- **Consolidation:** `consolidation audit` discovers candidates (for example a
  fully superseded file, a partially superseded file whose obsolete statements
  can be pruned while fixes remain, exact duplicates, same-value rewrites,
  correction chains, merge candidates). `consolidation show CANDIDATE_ID`
  inspects evidence and blockers. `consolidation plan --candidate ID --strategy
  prune|remove-file|combine|split [--target FILE] [--new-id ID]
  [--expected-differences PATH] [--reason TEXT]` (or `--batch IDs...`) saves a
  plan under `state/plans/`. See [consolidation.md](../../docs/database/migration-index/consolidation.md).
- **Manual edits:** `edit plan --file FILE --patch PATCH --reason TEXT
  [--expected-differences PATH]` builds a lossless unified-diff plan. Semantic
  changes must declare expected differences. See
  [editing.md](../../docs/database/migration-index/editing.md).
- **Verification:** `verify --profile PATH [--plan ID]`, `plan verify PLAN_ID
  --profile PROFILE` and `rollback verify PLAN_ID --profile PROFILE` write
  evidence bound to the plan digest, config fingerprint, active corpus digest
  and profile. Real-repository apply requires disposable MariaDB evidence;
  synthetic `kind = "fixture"` verification is allowed only in a disposable
  fixture repo (`fixture_mode = true` plus `.migration-index-fixture`, refused
  inside a Git checkout) and is labeled `runtime_verified: false`.
- **Plans:** `plan show PLAN_ID`; `plan apply PLAN_ID --approve-digest DIGEST
  --actor LABEL [--reason TEXT]`. `--actor` is required by the CLI. The digest
  must equal the saved `plan_digest` exactly and is supplied by the owner. No
  agent may approve its own destructive plan.
- **History:** `history list`, `history show TX`, `history diff TX`,
  `history verify` inspect the append-only hash-chained journal in
  `maintenance_history/`. History survives index regeneration. See
  [history-and-rollback.md](../../docs/database/migration-index/history-and-rollback.md).
- **Rollback:** `rollback plan TX`, `rollback verify PLAN_ID --profile PROFILE`,
  `rollback apply PLAN_ID --approve-digest DIGEST --actor LABEL`. Rollback is
  a new linked transaction; LIFO is the default and older transactions require
  conflict checks. It restores exact file bytes only and never executes SQL.
- **Recovery:** `recovery status` (read-only) and `recovery restore TX
  [--actor LABEL]` (actor defaults to `owner`) recover an interrupted managed
  transaction from validated exact bytes. See
  [owner-runbook.md](../../docs/database/migration-index/owner-runbook.md) for
  copyable operator scenarios and troubleshooting.

## Scope, exclusions and safety

- **Active root:** only direct `*.sql` children of `sql/migrations`
  (`<native_id>_<world|characters|logon|logs>.sql`) as selected by the native
  CMake glob. Ordering is per database stream (native filename/ID lexicographic
  order); there is no invented global order across streams.
- **Never read/opened:** any nested directory, including `sql/old_migrations`
  (discovery does not descend into subdirectories, not even to list them);
  symlinks (rejected without opening the target); `*_db_updates.sql` generated
  merge files; non-SQL files; baseline dumps as migration inputs; module SQL.
- **Runner-ineligible SQL** (top-level `.sql` files that do not match
  `_<stream>.sql`) are reported as diagnostics, not indexed as migrations.
- **Baseline schema metadata:** only `CREATE TABLE` DDL is parsed from
  `sql/characters.sql`, `sql/logon.sql`, `sql/logs.sql` and the world archive
  `sql/turtle/world_full_*.7z`. No baseline rows are stored or indexed. This is
  auxiliary key/schema evidence, not part of the migration corpus.
- **Fixture safety:** `fixture_mode = true` is refused in any Git checkout and
  requires the `.migration-index-fixture` marker in a disposable directory.
  Tests use temp fixture repos and never modify real `sql/migrations`.
- **No commits/pushes/deploys** are performed by the tool.

## Generated artifacts and local-only policy

All paths are relative to the repository root and overridable in
`tools/migration_index/config.toml`:

- `tools/migration_index/generated/` — canonical, deterministic build output:
  `manifest.json`, `migrations.jsonl`, `operations.jsonl`, `dependencies.jsonl`,
  `findings.jsonl`, `coverage.json`, `lineage.jsonl`, `overrides.jsonl`,
  `consolidation_candidates.jsonl`, `consolidation_report.json`,
  `schema_catalog.json`, and optional derived `index.sqlite`.
  Canonical artifacts contain no timestamps, absolute paths or machine names.
  Generated artifacts are intentionally **local-only** (not committed: size) and
  reproducible with `build`. `index.sqlite` is a disposable query cache derived
  from the JSONL artifacts and can always be rebuilt (`--no-sqlite` skips it).
  `build` also records an initial hash-only snapshot event in
  `maintenance_history/` when no journal exists yet.
- `tools/migration_index/state/` — local runtime state: saved plans
  (`plans/<plan_id>.json`), bound verification evidence
  (`verifications/<plan_digest>.json`), staging files and the active transaction
  lock. Plan/verification state is local; verification evidence is required
  when applying.
- `tools/migration_index/maintenance_history/` — durable maintenance history:
  `history.jsonl` (append-only hash-chained journal), `blobs/sha256/<sha>`
  (full exact before/after file bytes captured for managed transactions),
  `transactions/` and `manifests/`. This is never inside the active migration
  root and survives index regeneration. The initial snapshot records hashes
  only, not full baseline blobs; missing preimages are reported honestly.
- Inputs/manifests: `tools/migration_index/config.toml`,
  `tools/migration_index/category_map.json` (versioned table-to-category
  mapping), `tools/migration_index/eligibility.json` (missing file or missing
  entry means **blocked**; default manifest is empty),
  `tools/migration_index/suppressions.json` and
  `tools/migration_index/schemas/*.schema.json`.
- `docs/database/migration-index/catalogue/`: generated human-readable
  Markdown catalogue and reports (tracked reviewable documentation) owned by
  `generated_manifest.json`. Manual guides in the parent directory are never
  modified or deleted by the generator. `build`, approved maintenance/verification
  workflows and `docs generate` refresh it; `docs verify` is read-only.

## Agents and skills

Portable Markdown role definitions live in [`agents/`](agents/) and reusable
skills in [`skills/`](skills/). They are **not auto-registered** by the
repository or by the tool. To use them, point your host's skill/agent loader at
these directories or copy the desired files into the host's configured
agents/skills location (for example an OpenCode skills directory
`.opencode/skills/<name>/SKILL.md` or a T3 Code agent/skill registration),
keeping the relative links or adjusting them to your host layout. Registration
is a host/user action; see
[agent-workflow.md](../../docs/database/migration-index/agent-workflow.md#registering-agents-and-skills).

Role definitions (11): `migration-auditor`, `sql-lineage-analyst`,
`conflict-reviewer`, `mariadb-verification-specialist`, `index-maintainer`,
`consolidation-auditor`, `dependency-safe-rewrite-planner`,
`deployment-eligibility-reviewer`, `controlled-maintenance-operator`,
`history-rollback-custodian`, `independent-equivalence-reviewer`.

Skills (16): `index-querying`, `pre-migration-review`, `override-investigation`,
`index-regeneration`, `mariadb-verification`, `correction-chain-analysis`,
`full-partial-supersession`, `combining-migrations`, `safe-manual-editing`,
`forward-correction-protected-migrations`, `plan-verification`,
`transaction-application`, `history-queries`, `rollback`, `crash-recovery`, and
`docs-maintenance` (catalogue/documentation maintenance).

## Documentation

- [Migration documentation index](../../docs/database/migration-index/README.md)
  and [catalogue developer runbook](../../docs/database/migration-index/catalogue-runbook.md).
  Generated human-readable catalogue:
  [catalogue/README.md](../../docs/database/migration-index/catalogue/README.md).
- [Architecture](../../docs/database/migration-index/architecture.md) and
  [data model](../../docs/database/migration-index/data-model.md) of the tool.
- [Usage](../../docs/database/migration-index/usage.md) — complete CLI reference,
  output envelopes and exit codes.
- [Limitations](../../docs/database/migration-index/limitations.md) — parse gaps,
  truncation, static conditionality, triggers/dynamic SQL, schema baseline
  caveats, verification limits, no gameplay proof and no ledger changes.
- [Agent workflow](../../docs/database/migration-index/agent-workflow.md) —
  mandatory pre-change checklist for future agents and role/skill registration.
- [Consolidation](../../docs/database/migration-index/consolidation.md),
  [editing](../../docs/database/migration-index/editing.md) and
  [history and rollback](../../docs/database/migration-index/history-and-rollback.md).
- [Owner runbook](../../docs/database/migration-index/owner-runbook.md) —
  copyable operator scenarios, prerequisites and troubleshooting.
- [Native migration runner audit](../../docs/database/migration-index/native-runner.md)
  — observed CMake/native runner, splitter and ledger semantics.
- [Deployment and upgrade safety](../../docs/database/migration-index/deployment-safety.md)
  — fail-closed eligibility manifest, reason codes and owner review process.
- [Audit report](../../docs/database/migration-index/audit.md),
  [maintenance](../../docs/database/migration-index/maintenance.md),
  [recovery runbook](../../docs/database/migration-index/recovery-runbook.md) and
  [testing](../../docs/database/migration-index/testing.md).
- [ADR 0001](../../docs/database/migration-index/decisions/0001-migration-index.md)
  — accepted architecture decision and recorded deviations.

Repository-wide rules live in [AGENTS.md](../../AGENTS.md) and the
[port-tortoise skill](../../.claude/skills/port-tortoise/SKILL.md).
