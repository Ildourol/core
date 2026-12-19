---
name: rollback
description: Plan, verify and apply a controlled rollback of a committed managed file transaction with LIFO/conflict checks, fresh verification and owner digest approval.
---

# Skill: Rollback

Rollback is a new linked file transaction (`rollback_of`), never history
deletion and never SQL execution. Docs:
[history-and-rollback.md](../../../../docs/database/migration-index/history-and-rollback.md),
[owner-runbook.md](../../../../docs/database/migration-index/owner-runbook.md).

## Safety gates

- Never inspect/list/open/execute `sql/old_migrations` or excluded SQL; never
  edit active files, journal/blobs, ledger or run runtime SQL.
- Only committed transactions can be rolled back; use `recovery status`/`recovery
  restore` for incomplete transactions.
- LIFO default. Older rollback allowed only when no later transaction overlaps
  affected paths, migration IDs, tables/dependencies or schema; otherwise
  blocked (exit `4`) with conflict report. Never bypass or hand-edit.
- Rollback requires fresh bound verification evidence (real repo disposable
  MariaDB; fixture synthetic only in fixture repos) and owner's exact plan-digest
  approval. No self-approval/no force.
- Rollback restores active migration files only; it does **not** undo SQL already
  applied to any database or modify the `migrations` ledger. Recheck deployment
  (native compiled list, ledger behavior, fresh/existing realms).

## Workflow and commands

```sh
MI="python -B tools/migration_index/mi.py"
$MI check                                                       # expect 0
$MI history verify                                              # expect 0
$MI recovery status                                             # no incomplete tx
$MI rollback plan <transaction_id>                              # saves rollback plan (state/plans/)
$MI plan show <rollback_plan_id>                                # review rollback_of, actions, hashes, digest
$MI rollback verify <rollback_plan_id> --profile <profile.toml> # expect 0
# Owner supplies exact plan_digest:
$MI rollback apply <rollback_plan_id> --approve-digest <owner_exact_plan_digest> --actor <owner-label>
$MI check && $MI history verify && $MI recovery status
$MI history show <rollback_tx> --json
```

1. Verify journal/chain/recovery state and identify target committed transaction;
   inspect before/after blobs/feasibility.
2. Build rollback plan; inspect file actions/restoration, current hashes vs
   transaction after hashes, external edits (block), missing preimages (block),
   conflict report for older TX.
3. Obtain fresh verification evidence bound to rollback plan digest/config/
   active corpus/profile (`5` unavailable → do not apply).
4. Owner reviews and supplies exact digest; controlled apply verifies digest,
   hashes, evidence, restores exact before bytes/restores deleted files/deletes
   created-by-tx files only if unchanged, appends `rolled_back` events, rebuilds
   index.
5. Post-check consistency and deployment recheck; report observed results.

## Expected exit codes

`0` success; `1` verification failure; `2` invalid arg/unknown TX/plan; `3`
stale index; `4` blocked (conflict/hash/evidence/approval/recovery refusal); `5`
verification unavailable.

## Escalation

Older-transaction overlap conflict, external edits after TX, missing preimages,
deployed migration identity conflict, incomplete transaction (use recovery),
verification unavailable/failed, or expectation that rollback should change
database SQL/ledger (out of scope).

## Human-readable catalogue

Consult the generated catalogue (`docs/database/migration-index/catalogue/README.md`)
and canonical index before changes. Refresh with `mi.py build` or `mi.py docs generate`
and check with `mi.py docs verify`; never hand-edit generated catalogue files or delete
unowned files. See [catalogue runbook](../../../../docs/database/migration-index/catalogue-runbook.md).
