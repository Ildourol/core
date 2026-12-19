---
name: transaction-application
description: Apply an owner-approved, digest-bound maintenance plan through the controlled transaction API with all gates verified and post-checks reported.
---

# Skill: Transaction application

Apply a verified saved plan using the controlled transaction API only after all
gates pass and the owner supplies the exact plan digest. Docs:
[history-and-rollback.md](../../../../docs/database/migration-index/history-and-rollback.md),
[owner-runbook.md](../../../../docs/database/migration-index/owner-runbook.md).

## Safety gates

- Never inspect/list/open/execute `sql/old_migrations`; never hand-edit active
  SQL, generated artifacts, plans, evidence, eligibility, journal/blobs or
  ledger rows; no runtime SQL/database access.
- Required gates: exact `approve_digest == plan_digest` (owner-provided), fresh
  eligibility (fail-closed), clean affected paths matching before hashes, no
  incomplete transaction, valid bound verification evidence (real repo requires
  disposable MariaDB evidence; `fixture-synthetic` only allowed in disposable
  fixture repos), exclusive lock, durable journal events, post-apply index
  consistency. There is no force/bypass option.
- An agent may never approve its own destructive/active-SQL plan; owner exact
  digest approval is single-plan-bound. Any change to SQL/plan/config/eligibility
  invalidates approval.
- Failures restore exact preimages or require `recovery restore`; unrelated edits
  on other paths preserved. Rollback changes files only, never database SQL/ledger.

## Workflow and commands

```sh
MI="python -B tools/migration_index/mi.py"
$MI check                                                          # expect 0
$MI recovery status                                                # no incomplete tx
$MI history verify                                                 # expect 0
$MI plan show <plan_id>                                            # confirm plan kind/files/hashes/verification requirements/digest
$MI plan verify <plan_id> --profile <profile.toml>                 # expect 0; evidence bound to plan
# Confirm owner approval message contains exact plan_digest shown above.
$MI plan apply <plan_id> --approve-digest <owner_exact_plan_digest> --actor <owner-label>
$MI check && $MI history verify && $MI recovery status
$MI history show <transaction_id> --json
```

1. Verify all pre-flight gates and that verification evidence matches the exact
   plan digest/config/active corpus and is the correct kind (MariaDB runtime for
   real repo; fixture only in fixture repo).
2. Run the single authorized `plan apply` command; do not retry blindly on
   refusal/failure. Exit `4` means a gate blocked (digest/staleness/eligibility/
   evidence/incomplete tx/external edits); inspect reported blockers.
3. Post-check: `check` `0`, `history verify` `0`, `recovery status` clean, review
   transaction events and diff. Review deployment/native runner changes required
   (CMake migration list, ledger behavior, fresh dumps) and runtime verification
   needs.
4. Report observed transaction ID, digest match, events, file actions, post-check
   results and any errors; state no SQL/ledger modifications occurred.

## Expected exit codes

`0` applied+committed; `1` verification failure; `2` invalid arg/unknown plan; `3`
stale/missing index/artifact; `4` blocked/refused; `5` unavailable.

## Escalation

Missing/vague/mismatched owner approval, any blocked gate, verification
unavailable/failed, external edits/hash mismatch, incomplete tx before apply,
crash/interruption mid-apply (use `recovery status`/`restore`), journal integrity
failure, or post-check inconsistency.

## Human-readable catalogue

Consult the generated catalogue (`docs/database/migration-index/catalogue/README.md`)
and canonical index before changes. Refresh with `mi.py build` or `mi.py docs generate`
and check with `mi.py docs verify`; never hand-edit generated catalogue files or delete
unowned files. See [catalogue runbook](../../../../docs/database/migration-index/catalogue-runbook.md).
