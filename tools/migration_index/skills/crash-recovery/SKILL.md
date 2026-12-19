---
name: crash-recovery
description: Inspect and recover an interrupted managed migration transaction using read-only recovery status and validated exact-byte restore.
---

# Skill: Crash recovery

Diagnose an interrupted managed apply/rollback and restore validated exact
preimages through the recovery API. Docs:
[history-and-rollback.md](../../../../docs/database/migration-index/history-and-rollback.md),
[owner-runbook.md](../../../../docs/database/migration-index/owner-runbook.md).

## Safety gates

- Never inspect/list/open/execute `sql/old_migrations`; never edit active files,
  staging, journal/blobs, ledger or run runtime SQL by hand.
- `recovery status` is read-only. `recovery restore TX` only recovers an
  incomplete transaction; it restores validated exact bytes, refuses to overwrite
  later external edits, deletes only transaction-created files as allowed, is
  idempotent, records `recovered`, rebuilds index.
- Do not use recovery for a committed transaction (use rollback plan/verify/
  apply with owner approval). Do not bypass refusal due to external edits.
- Test crash injection uses `MIGRATION_INDEX_CRASH_AT` boundaries
  (`after_prepare`, `mid_apply`, `after_apply_before_commit`,
  `after_commit_before_cleanup`, raising `SystemExit(90)`) in disposable test
  fixtures only; never inject crashes on the real checkout.

## Workflow and commands

```sh
MI="python -B tools/migration_index/mi.py"
$MI recovery status --json                                    # read-only: incomplete tx/lock/staging/eligibility
$MI history verify                                            # expect 0; stop if broken
$MI history show <transaction_id> --json                      # inspect prepared/applied/aborted/etc.
$MI recovery restore <transaction_id>                         # restore validated exact bytes (idempotent)
$MI check && $MI history verify && $MI recovery status
```

1. Inspect `recovery status` and journal events to identify the incomplete
   transaction and boundary state (`prepared`/`applied` without `committed`).
2. Confirm no later external edits to affected paths; if recovery refuses,
   stop and escalate with reported paths—do not force or manually copy files.
3. Run `recovery restore TX`; verify it succeeds (exit `0`) and records recovery
   evidence.
4. Post-check: `check` exits `0`, `history verify` exits `0`, `recovery status`
   shows no incomplete transaction/lock; confirm unrelated paths were preserved.
5. Report observed transaction ID, events, restored paths/hashes and post-checks.
   Never claim SQL execution or database state was rolled back.

## Expected exit codes

`0` restored/clean; `1` verification failure; `2` invalid arg/unknown TX; `3`
stale/missing artifact; `4` blocked/refusal (for example later external edits);
`5` unavailable if verification invoked.

## Escalation

Recovery refuses due to external edits, multiple/inconsistent incomplete
transactions, missing blobs/preimages, broken journal hash chain, lock not
owned/removable safely, or failure mid-restore. Restore from independent backup
with owner involvement; never hand-edit transaction files.

## Human-readable catalogue

Consult the generated catalogue (`docs/database/migration-index/catalogue/README.md`)
and canonical index before changes. Refresh with `mi.py build` or `mi.py docs generate`
and check with `mi.py docs verify`; never hand-edit generated catalogue files or delete
unowned files. See [catalogue runbook](../../../../docs/database/migration-index/catalogue-runbook.md).
