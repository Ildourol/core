---
name: pre-migration-review
description: Review existing migration history and dependencies before writing a new migration or changing database content; establishes baseline, overlaps and evidence.
---

# Skill: Pre-migration review

Mandatory review before any database/migration change. Docs:
[agent-workflow.md](../../../../docs/database/migration-index/agent-workflow.md),
[native-runner.md](../../../../docs/database/migration-index/native-runner.md),
[deployment-safety.md](../../../../docs/database/migration-index/deployment-safety.md).

## Safety gates

- Active root only: direct `sql/migrations` children. Never inspect, list
  recursively, open or execute `sql/old_migrations`; never use baseline dumps or
  module SQL as migration corpus.
- Never edit an applied migration (correct with a new migration); never edit
  active SQL by hand; never change `migrations` ledger rows.
- No runtime SQL against real/test DBs. Never enable `fixture_mode` in the real
  Git checkout. Owner approval only for managed plans.

## Workflow and commands

```sh
MI="python -B tools/migration_index/mi.py"
$MI check                                                    # expect 0; if nonzero (CLI exit 1) -> $MI build && $MI check
$MI stats --json
$MI coverage --json                                         # record unresolved/partial/truncated gaps
$MI table --database <db> --table <table> --json
$MI record --database <db> --table <table> --key <col>=<val> --json
$MI column --database <db> --table <table> --column <col> --json
$MI dependencies --migration <latest_native_id>_<db> --json
$MI conflicts --severity high --json
$MI overrides --database <db> --json
```

1. Confirm index fresh (`check` `0`) and note coverage limitations.
2. Find existing writes/overlaps for affected tables/records/columns; inspect
   source spans and evidence/confidence; check dependencies (including
   `possible`/unresolved schema/FK/trigger/dynamic SQL) and stream independence.
3. Confirm native runner semantics: per-database stream order, wrapper/guard
   forms, `YYYYmmddHHMMSS_<world|characters|logon|logs>.sql` naming after
   newest active file, wrapper skeleton and idempotent SQL behavior.
4. Add a new direct active migration file in the correct stream; never modify
   existing files/ledger/old_migrations. Keep edits minimal and consistent.
5. Regenerate/verify and run tests (fixtures only):
   `$MI build` (0), `$MI check` (0), unittest discover (report actual results).
6. Verify new migration with `table`/`record`/`explain`; record residual
   uncertainty and required runtime checks per `docs/turtle-port/verification.md`.

## Expected exit codes

`check` `0` fresh (nonzero/`1` failed check → build; query commands needing
missing/stale artifacts exit `3`). `explain` unknown op `2`. Plan apply not part
of this additive review. Verification unavailable `5` if run.

## Escalation

Unresolved coverage, possible trigger/FK/dynamic SQL effects, contradictory/
high conflicts, applied-migration correction needed (new forward migration +
owner flow), or baseline/schema metadata missing.

## Human-readable catalogue

Consult the generated catalogue (`docs/database/migration-index/catalogue/README.md`)
and canonical index before changes. Refresh with `mi.py build` or `mi.py docs generate`
and check with `mi.py docs verify`; never hand-edit generated catalogue files or delete
unowned files. See [catalogue runbook](../../../../docs/database/migration-index/catalogue-runbook.md).
