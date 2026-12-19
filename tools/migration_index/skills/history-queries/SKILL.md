---
name: history-queries
description: Inspect and verify the append-only maintenance journal, transactions, diffs and blob integrity using read-only history commands.
---

# Skill: History queries

Query and verify maintenance history read-only. Never edit history/blobs or run
SQL. Docs:
[history-and-rollback.md](../../../../docs/database/migration-index/history-and-rollback.md),
[owner-runbook.md](../../../../docs/database/migration-index/owner-runbook.md).

## Safety gates

- Never inspect/list/open/execute `sql/old_migrations`; never modify active SQL,
  journal/blobs, plans, generated artifacts, eligibility or ledger rows.
- History is append-only hash-chained; do not hand-edit `history.jsonl` or blobs.
- `history verify` failure is a stop condition: escalate, do not run apply/
  rollback/recovery until resolved from independent backup.
- No runtime SQL/database behavior is changed or undone by history operations.

## Workflow and commands

```sh
MI="python -B tools/migration_index/mi.py"
$MI check                                              # expect 0 (fresh index)
$MI history list --json                               # events/transactions in sequence
$MI history show <transaction_id> --json              # events, plan/digests, blobs, approvals
$MI history diff <transaction_id> --json              # before/after file changes recorded
$MI history verify                                    # expect 0; 1 = integrity failure
$MI recovery status --json                            # read-only incomplete tx/lock/staging state
```

1. Run `history verify` first; if exit `1`, report chain/hash/blob/sequence
   errors and stop.
2. Use `history list`/`show`/`diff` to inspect transaction types
   (`initial_snapshot`, `verified`, `prepared`, `applied`, `committed`,
   `aborted`, `recovered`, `rolled_back`, `observed_drift`), actor/reason,
   plan digest, `rollback_of` links, before/after corpus digests, affected paths
   and blob references.
3. Note initial snapshot is hash-only (no baseline blobs); managed transaction
   paths have full before/after blobs; missing preimages are reported honestly as
   absent. Drift events record observed external changes.
4. Report observed timeline/fields; never invent totals or claim SQL application
   from journal events alone. History survives index regeneration; generated
   index is derived and separate.

## Expected exit codes

`0` success / chain intact; `1` verification failure; `2` invalid arg/unknown
transaction; `3` stale/missing artifact where applicable; `4` blocked; `5`
unavailable.

## Escalation

Broken hash chain/event hash/sequence/blob reference, missing preimages,
unexpected drift, transaction state inconsistent with `recovery status`, or
journal tampering suspicion. Restore only from independent backup with owner
involvement.

## Human-readable catalogue

Consult the generated catalogue (`docs/database/migration-index/catalogue/README.md`)
and canonical index before changes. Refresh with `mi.py build` or `mi.py docs generate`
and check with `mi.py docs verify`; never hand-edit generated catalogue files or delete
unowned files. See [catalogue runbook](../../../../docs/database/migration-index/catalogue-runbook.md).
