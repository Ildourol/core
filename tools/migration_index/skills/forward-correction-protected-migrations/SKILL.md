---
name: forward-correction-protected-migrations
description: Correct protected/applied migrations safely with a new forward migration and owner flow, never by editing old files, old_migrations or ledger rows.
---

# Skill: Forward correction for protected migrations

For applied, distributed, unknown or unattested active migrations, never edit,
rename, delete or "seal" the old file. Correct behavior with a new forward
migration and owner review. This is a **distinct semantic-change/owner workflow,
not pure consolidation**; no automatic baseline sealing is implemented. Docs:
[deployment-safety.md](../../../../docs/database/migration-index/deployment-safety.md),
[agent-workflow.md](../../../../docs/database/migration-index/agent-workflow.md),
[native-runner.md](../../../../docs/database/migration-index/native-runner.md).

## Safety gates

- Never inspect/list/open/execute `sql/old_migrations` or archive/nested SQL;
  never use baseline dumps/module SQL as migration corpus.
- Never edit/delete an applied or protected active migration; never edit,
  delete or insert rows in the `migrations` ledger. A realm skips migrations by
  ID; extra/missing ledger rows have startup implications.
- Never execute runtime SQL against real/shared DBs; fixture mode only in
  disposable fixture repos. No self-approval; owner approves changes.
- Active root only: new file directly in `sql/migrations` as
  `YYYYmmddHHMMSS_<world|characters|logon|logs>.sql` after newest active ID, with
  native wrapper/guard format and idempotent/re-runnable SQL semantics.

## Workflow and commands

```sh
MI="python -B tools/migration_index/mi.py"
$MI check                                                        # expect 0
$MI record --database <db> --table <table> --key <col>=<val> --json
$MI column --database <db> --table <table> --column <col> --json
$MI dependencies --migration <old_native_id>_<db> --json
$MI conflicts --severity high --json
# Author a NEW direct active migration file matching the native wrapper format
# and SQL dialect/compatibility rules; do not touch old files or old_migrations.
$MI build                                                        # expect 0
$MI check                                                        # expect 0
$MI table --database <db> --table <table> --json
$MI dependencies --migration <new_native_id>_<db> --json
```

1. Diagnose the wrong behavior from fresh index evidence, source spans and
   (if available) independent verification; confirm scope/target.
2. Create the new forward migration in the correct stream with a new ID after
   the newest active file, preserving wrapper skeleton/guard forms and
   idempotent semantics (MySQL/MariaDB compatibility per repository lint).
   Handle `-- turtle-dump: on top` / converter rules only through the repository's
   existing migration/dump workflow, not this tool.
3. Regenerate/check index (`build` 0, `check` 0), review new operations/dependencies
   with `table`/`record`/`explain`, and run fixture-isolated tool tests if
   applicable; report actual results.
4. Perform required disposable SQL/runtime/startup/in-game verification per
   `docs/turtle-port/verification.md`; record actual observed results, never
   fabricate runtime proof.
5. Owner review/commit/deployment flow per AGENTS.md and port-tortoise skill;
   never delete ledger rows; review native compiled list (CMake reconfigure) and
   fresh vs existing realm upgrade behavior before deploy.

## Expected exit codes

`build`/`check` `0` success; `check` stale/mismatch non-zero or `3`; invalid
args `2`; verification unavailable `5` when running verification.

## Escalation

If safe forward correction is impossible without changing applied ledger state,
if baseline/dump rebuild is proposed (separately authorized project not
implemented here), if SQL dialect/wrapper compatibility is uncertain, or if
unresolved coverage/triggers/dynamic SQL makes behavior unclear.

## Human-readable catalogue

Consult the generated catalogue (`docs/database/migration-index/catalogue/README.md`)
and canonical index before changes. Refresh with `mi.py build` or `mi.py docs generate`
and check with `mi.py docs verify`; never hand-edit generated catalogue files or delete
unowned files. See [catalogue runbook](../../../../docs/database/migration-index/catalogue-runbook.md).
