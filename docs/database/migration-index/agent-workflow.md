# Mandatory agent workflow for database changes

This workflow is mandatory for any future agent or contributor who plans,
reviews or applies a change that touches the SQL migration corpus or makes
claims about migration history. Read [`tools/migration_index/README.md`](../../../tools/migration_index/README.md)
and the [limitations](limitations.md) first. Repository-wide rules remain in
[AGENTS.md](../../../AGENTS.md); the [port-tortoise skill](../../../.claude/skills/port-tortoise/SKILL.md)
covers porting rules.

## Non-negotiable boundaries

1. **Active root only:** the migration corpus is the direct `*.sql` children of
   `sql/migrations`. Never inspect, list recursively, open, parse or execute
   anything under `sql/old_migrations` (or any archive directory). Do not use
   wildcard recursive searches that could descend into excluded directories.
2. **Never modify protected/active SQL by hand:** direct manual editing of
   active migration SQL is prohibited. Positively established Draft migrations
   (proven not applied to persistent databases, not published, distributed or
   sealed) may be edited, consolidated or renamed only through the tool's
   digest-bound plan + verification + owner approval gates after dependency
   checks. Immutable, applied, distributed, sealed, unknown or superseded
   migrations are never edited, renamed or deleted (correct with a new
   forward-only migration). `migrations` ledger rows are never changed.
3. **Never touch the native ledger:** never insert, update or delete rows in the
   `migrations` table. Never rename/delete an applied migration as part of
   cleanup.
4. **No runtime SQL except authorized disposable verification:** do not run SQL
   against any realm/test/production database as part of index work. The only
   permitted runtime database use is the disposable MariaDB verification harness
   (`mi_verify_` databases on localhost) when explicitly authorized, or fixture
   verification in a disposable fixture repo.
5. **Fixtures only for mutation tests:** `fixture_mode = true` is only for
   disposable temp repos with `.migration-index-fixture` and no `.git`; tests must
   never mutate real `sql/migrations`.
6. **No self-approval:** an agent may prepare/audit/verify a plan but may never
   supply its own approval for a destructive/active-SQL plan. Only the owner's
   exact plan-digest approval authorizes apply. There is no force flag.
7. **The index is not gameplay proof:** static findings/lineage/values do not
   prove a gameplay bug or correctness. Treat `static_conditional`,
   `static_symbolic`, `unresolved`, broad selectors, triggers/cascades/dynamic
   SQL and unexecuted MariaDB verification as uncertainty.
8. **Read-only audits stay read-only:** do not run the mutating `build`,
   plan-apply/edit/rollback commands merely to refresh or inspect during a
   read-only audit; report a stale/missing index as a blocker or use an
   approved isolated staging area. The index/manifest is an audit aid and not
   proof of application status, runtime correctness or gameplay.
9. **No commits/pushes/deploys** by agent tooling. The index never commits or
   deploys; generated artifacts are local-only.

## Required workflow before any database/migration change

> **Catalogue first:** consult the generated human-readable catalogue
> ([catalogue/README.md](catalogue/README.md), `MIGRATION_CATALOGUE.md`, per-migration/category
> reports, candidate/conflict/supersession audits and maintenance/rollback history pages) and the
> [catalogue runbook](catalogue-runbook.md) before proposing or applying changes. Refresh the index
> and regenerate documentation after authorized changes (`mi.py build`, then `mi.py docs verify`).
> Never hand-edit generated catalogue files, delete unowned files, or scan/link `old_migrations`.

### Step 1 - Confirm scope, fresh index and catalogue (read-only)

From the repository root:

```sh
python -B tools/migration_index/mi.py check
python -B tools/migration_index/mi.py stats --json
python -B tools/migration_index/mi.py coverage --json
python -B tools/migration_index/mi.py docs verify
```

- `check` exit `0` means the generated index matches the active corpus and
  config. A nonzero `check` (implemented CLI exits `1` on validation failure,
  including missing/stale manifest) or a query/plan exit `3` (missing/stale
  index/artifact) means run `python -B tools/migration_index/mi.py build` first,
  then re-run `check`. Never edit generated artifacts by hand and never trust
  queries on a stale index.
- Inspect `coverage`, unresolved/partial counts and diagnostics. If coverage of
  the relevant tables/streams is incomplete, record that as an explicit risk.

### Step 2 — Read native runner and schema/runner semantics

Confirm how the corpus is executed and ordered before reasoning about changes:
[native-runner.md](native-runner.md), [deployment-safety.md](deployment-safety.md)
and any SQL-dialect/testing/maintenance sibling docs present in
`docs/database/migration-index/`. Key facts:

- Files are executed per database stream (`world`, `characters`, `logon`,
  `logs`) in native filename/ID order; each database has its own `migrations`
  ledger; the same native ID may exist in two streams.
- Active files use a `DROP PROCEDURE` / `DELIMITER ??` /
  `CREATE PROCEDURE add_migration()` wrapper with a ledger guard
  (`count_if_v0` or `if_not_exists`). Effective body SQL is conditional on the
  guard.
- The native runner adds no transaction around a migration file; DDL implicitly
  commits and the observed ledger schema is MyISAM. A failure can leave partial
  SQL and/or a ledger row depending on the wrapper form.
- New additive migrations use `sql/migrations/YYYYmmddHHMMSS_<stream>.sql` with
  final filenames allocated centrally using the actual native per-stream runner
  ordering, an ID that sorts after prerequisites and affected immutable
  migrations, and the native wrapper format. Design repeatable effects where
  technically appropriate, but distinguish a safe rerun from native once-only
  execution: a second native pass only skips recorded IDs and does not prove the
  body is rerun-safe; where repeatability is unsafe (DDL implicit commit,
  destructive delete/reinsert) document why and test the once-only path and
  failure recovery. Current wrapper details belong to `native-runner.md`; SQL
  compatibility rules belong to the SQL dialect/testing docs and
  `verify_compat.py`.

### Step 3 — Inspect lineage, overlaps, dependencies and source spans

Use the index CLI (read-only) before deciding what to touch:

```sh
python -B tools/migration_index/mi.py list --database world
python -B tools/migration_index/mi.py table --database <db> --table <table>
python -B tools/migration_index/mi.py record --database <db> --table <table> --key <col>=<value> [--column <col>]
python -B tools/migration_index/mi.py column --database <db> --table <table> --column <col>
python -B tools/migration_index/mi.py explain --operation <operation_id>
python -B tools/migration_index/mi.py overrides --database <db>
python -B tools/migration_index/mi.py conflicts --severity high
python -B tools/migration_index/mi.py dependencies --migration <native_id>_<database>
```

- For every claim, locate the `source` span (`path`, lines/offsets,
  `statement_sha256`) and read the exact active SQL lines that the index cites.
  Verify the file's current SHA-256 matches the index/migrations record; if not,
  rebuild and re-check.
- Distinguish exact key evidence (`exact_single_key`/`exact_composite_key`,
  `static_exact`) from key-set/range/predicate/join/subquery/all-rows/unknown
  selectors and from `static_conditional`/`static_symbolic`/`unresolved`.
- Inspect `operation.parse_status`, `confidence`, `flags`, `diagnostics`,
  `condition`, `insert.rows_truncated`, `selector.truncated` and `coverage` to
  avoid treating incomplete data as absence.
- Dependencies have provenance `proven | possible | unresolved`; check schema and
  foreign-key/trigger possible edges and cross-stream independence. Do not
  assume a global order across databases.
- Overrides/conflicts are review signals, not verdicts. Never infer that
  different values are a bug from value comparison alone. Record evidence level
  and remaining uncertainty.

### Step 4 — Choose the correct change path

- **New additive fix/content:** add a new active migration file in the correct
  stream with a new 14-digit ID after the newest file. Do not edit existing
  files, delete ledger rows, or put backups in `sql/migrations`. Follow the
  feature/commit rules in [AGENTS.md](../../../AGENTS.md) and
  [port-tortoise](../../../.claude/skills/port-tortoise/SKILL.md).
- **Consolidation/removal/manual edit of a protected migration:** first check
  eligibility (default is **blocked**; each file needs a fresh owner attestation
  matching its exact SHA-256, `unreleased-confirmed`, scope `solo-gm-realm` and
  proven upgrade compatibility). Only the owner can supply that attestation in
  `tools/migration_index/eligibility.json`; an agent must never invent or
  self-approve it. Follow [consolidation.md](consolidation.md) and
  [editing.md](editing.md): audit candidate → plan with reason/expected
  differences → verify against a profile (real repository requires disposable
  MariaDB evidence; fixture is synthetic only) → owner reviews diff and exact
  `plan_digest` → owner-authorized apply via the controlled transaction. Never
  hand-edit active SQL even if eligible.
- **Semantic correction to an unreleased eligible file:** manual/semantic-change
  plan with an explicit expected-differences manifest; pure consolidation expects
  no differences. If the file is protected/applied/distributed/unknown, do not
  edit it: use forward correction with a new migration (see
  [forward-correction-protected-migrations](../../../tools/migration_index/skills/forward-correction-protected-migrations/SKILL.md)).
- **Rollback of a prior managed transaction:** only via
  `rollback plan`/`verify`/`apply`; it restores active files only and never
  executes SQL or repairs already-applied database state. Recheck deployment
  impact and conflicts for older transactions; see
  [history-and-rollback.md](history-and-rollback.md).

### Step 5 — After a permitted new migration (normal additive change)

1. Ensure the new file is a direct child of `sql/migrations`, matches the
   native filename/stream rules and wrapper format, and has repeatable effects
   where technically appropriate (or a documented once-only path and failure
   verification where rerun is unsafe). Do not touch `sql/old_migrations` or
   baseline dumps.
2. Regenerate the index: `python -B tools/migration_index/mi.py build` (expected
   exit `0`), then `python -B tools/migration_index/mi.py check` (expected exit
   `0`). Generated artifacts remain local-only; do not commit them.
3. Run the tool's test suite if present, using temp fixtures only:
   `PYTHONPATH=tools/migration_index python -B -m unittest discover -s tools/migration_index/tests -p "test_*.py"`.
   Never run tests that mutate real `sql/migrations`; fixture mode must be
   active for mutation tests. Report actual observed results only; distinguish
   source/doc checks, compile/build, SQL/runtime, startup and in-game checks.
4. Verify the new migration's exact source with the index (table/record/explain)
   and review any new conflicts/dependencies/coverage gaps. Static checks do not
   replace SQL runtime verification or in-game checks required by
   `docs/turtle-port/verification.md`.
5. If a managed transaction was applied (owner-authorized), verify afterwards:
   `check` exits `0`, `history verify` exits `0`, `recovery status` shows no
   incomplete transaction, and deployment implications (native runner compiled
   list, ledger ids, fresh dumps) are reviewed per
   [history-and-rollback.md](history-and-rollback.md).

### Step 6 — Report evidence honestly

State what you actually ran and observed, with exit codes and artifact paths.
Never fabricate counts, test results or runtime verification. Label synthetic
fixture results as synthetic; label MariaDB runtime evidence only when a real
disposable MariaDB run produced it. If a command was unavailable (exit `5`) or
the index reported unresolved/partial coverage, say so.

## Evidence versus inference quick reference

| Label / signal | What it supports | What it does not prove |
| :--- | :--- | :--- |
| `static_exact` (schema key) | Exact literal key match against catalog/DDL evidence | That the statement ran, or runtime row contents |
| `static_conditional` | Prediction conditioned on ledger guard/static conditions | Applied state or gameplay effect |
| `static_symbolic` | Symbolic/expression/variable involvement | Resolved values |
| `unresolved` / `partial` | Statement preserved with span + diagnostic | Anything about its effects |
| `proven` provenance edge | Statically demonstrated dependency | Runtime trigger/cascade effects |
| `possible`/`unresolved` edge | Review signal | Proof of dependency |
| `overrides`/`conflicts` | Write-order/value/schema anomaly review signal | Gameplay bug or required change |
| Fixture verification (`runtime_verified: false`) | Static patch/hash/expected-difference checks in fixture | MariaDB/runtime correctness |
| MariaDB disposable verification | Harness-observed schema/row/object comparison in disposable DBs | Gameplay correctness or real realm state |
| History journal/hash chain | Integrity of recorded managed transactions | That SQL was applied to a realm DB |

## Registering agents and skills

The 11 role definitions in `tools/migration_index/agents/*.md` and 15 skills
in `tools/migration_index/skills/<name>/SKILL.md` are portable Markdown. The
repository and tool do **not** auto-register them with any host. To use them:

- **OpenCode:** place or symlink the desired skill directory (for example
  `tools/migration_index/skills/index-querying/`) into the OpenCode skills
  location configured for your project/user (commonly
  `.opencode/skills/<name>/SKILL.md`), or add the directory through your
  OpenCode agent/skill configuration. Role Markdown files can be referenced as
  agent instructions or copied into the host's agent definitions. Keep the
  relative documentation links valid or adjust them for the new location.
- **T3 Code:** register/attach the role or skill Markdown through the host's
  agent/skill configuration or reference it in the agent instructions for the
  thread; T3 Code does not discover these files automatically either.
- Regardless of host, the same safety boundaries apply: no agent may approve
  its own destructive/active-SQL plan; owner digest approval is required; never
  inspect `old_migrations`; never execute runtime SQL outside an authorized
  disposable MariaDB verification profile.

### Role index

- [migration-auditor](../../../tools/migration_index/agents/migration-auditor.md)
- [sql-lineage-analyst](../../../tools/migration_index/agents/sql-lineage-analyst.md)
- [conflict-reviewer](../../../tools/migration_index/agents/conflict-reviewer.md)
- [mariadb-verification-specialist](../../../tools/migration_index/agents/mariadb-verification-specialist.md)
- [index-maintainer](../../../tools/migration_index/agents/index-maintainer.md)
- [consolidation-auditor](../../../tools/migration_index/agents/consolidation-auditor.md)
- [dependency-safe-rewrite-planner](../../../tools/migration_index/agents/dependency-safe-rewrite-planner.md)
- [deployment-eligibility-reviewer](../../../tools/migration_index/agents/deployment-eligibility-reviewer.md)
- [controlled-maintenance-operator](../../../tools/migration_index/agents/controlled-maintenance-operator.md)
- [history-rollback-custodian](../../../tools/migration_index/agents/history-rollback-custodian.md)
- [independent-equivalence-reviewer](../../../tools/migration_index/agents/independent-equivalence-reviewer.md)

### Skill index

- [index-querying](../../../tools/migration_index/skills/index-querying/SKILL.md)
- [pre-migration-review](../../../tools/migration_index/skills/pre-migration-review/SKILL.md)
- [override-investigation](../../../tools/migration_index/skills/override-investigation/SKILL.md)
- [index-regeneration](../../../tools/migration_index/skills/index-regeneration/SKILL.md)
- [mariadb-verification](../../../tools/migration_index/skills/mariadb-verification/SKILL.md)
- [correction-chain-analysis](../../../tools/migration_index/skills/correction-chain-analysis/SKILL.md)
- [full-partial-supersession](../../../tools/migration_index/skills/full-partial-supersession/SKILL.md)
- [combining-migrations](../../../tools/migration_index/skills/combining-migrations/SKILL.md)
- [safe-manual-editing](../../../tools/migration_index/skills/safe-manual-editing/SKILL.md)
- [forward-correction-protected-migrations](../../../tools/migration_index/skills/forward-correction-protected-migrations/SKILL.md)
- [plan-verification](../../../tools/migration_index/skills/plan-verification/SKILL.md)
- [transaction-application](../../../tools/migration_index/skills/transaction-application/SKILL.md)
- [history-queries](../../../tools/migration_index/skills/history-queries/SKILL.md)
- [rollback](../../../tools/migration_index/skills/rollback/SKILL.md)
- [crash-recovery](../../../tools/migration_index/skills/crash-recovery/SKILL.md)
