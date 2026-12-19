---
name: full-partial-supersession
description: Audit fully or partially superseded migration files, confirm remaining fixes and eligibility, and recommend remove-file or prune plans without applying them.
---

# Skill: Full and partial supersession

Determine whether a file is fully or partially superseded, prove what remains
necessary, and recommend the correct consolidation strategy. Read-only audit;
planning/apply requires separate owner-approved workflow. Docs:
[consolidation.md](../../../../docs/database/migration-index/consolidation.md),
[deployment-safety.md](../../../../docs/database/migration-index/deployment-safety.md).

## Safety gates

- Never inspect/list/open/execute `sql/old_migrations`; never edit active SQL or
  ledger rows; no runtime SQL.
- Eligibility is fail-closed: default blocked. Only owner-attested
  `unreleased-confirmed` exact-SHA file (`solo-gm-realm`, provenance/upgrade
  compatibility proven) can be consolidated. Never fabricate attestations.
- A partially superseded file must retain all still-needed statements/fixes;
  removing only selected assignments/statements must be lossless (BOM/line
  endings/comments/unrelated bytes preserved, strict exact-context patch).
- No agent approves its own plan; owner exact plan digest required for apply.

## Workflow and commands

```sh
MI="python -B tools/migration_index/mi.py"
$MI check                                                                    # expect 0
$MI coverage --json                                                          # unresolved/broad/truncated gaps
$MI consolidation audit --candidate-type fully_superseded_file --json
$MI consolidation audit --candidate-type partially_superseded_file --json
$MI consolidation show <candidate_id>
$MI record --database <db> --table <table> --key <col>=<val> --json
$MI column --database <db> --table <table> --column <col> --json
$MI overrides --database <db> --json
$MI dependencies --migration <native_id>_<db> --json
$MI explain --operation <op_id> --json
```

1. Confirm freshness/coverage and inspect candidate evidence/blockers.
2. For `fully_superseded_file`: verify every effective effect/write is later
   superseded or redundant, no remaining dependents/reads, no unresolved/broad/
   possible gaps, and upgrade compatibility across supported starting points.
3. For `partially_superseded_file`: enumerate obsolete vs still-needed
   statements/assignments; verify proposed `prune` preserves remaining fixes,
   wrapper/guards and exact formatting; check dependencies/schema/triggers.
4. Check eligibility per affected file; any blocked/missing/expired/hash
   mismatch blocks planning. Note ledger/deployment impact (old IDs become extra
   warnings; new consolidated IDs must be safe on already-migrated data).
5. Recommend strategy (`remove-file` for full, `prune` for partial) and
   verification/owner-review needs without applying or self-approving. If only
   protected files are involved, recommend forward migration instead.

## Expected exit codes

`0` success; `2` invalid arg/unknown candidate; `check` failure `1` or query
missing/stale index `3` → build/retry; `4` blocked if an operation refuses due
to eligibility/approval.

## Escalation

Coverage gaps, possible trigger/FK/dynamic effects, suspicious removal of
retained fixes, protected/applied file, eligibility missing/expired/hash mismatch,
or uncertain upgrade compatibility across starting points.

## Human-readable catalogue

Consult the generated catalogue (`docs/database/migration-index/catalogue/README.md`)
and canonical index before changes. Refresh with `mi.py build` or `mi.py docs generate`
and check with `mi.py docs verify`; never hand-edit generated catalogue files or delete
unowned files. See [catalogue runbook](../../../../docs/database/migration-index/catalogue-runbook.md).
