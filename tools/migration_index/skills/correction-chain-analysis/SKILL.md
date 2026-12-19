---
name: correction-chain-analysis
description: Analyze correction chains where later active migrations correct or supersede earlier writes, with evidence levels and safe follow-up options.
---

# Skill: Correction chain analysis

Trace a correction chain across active migrations and explain what later SQL
changes/supersedes, with evidence and unresolved gaps. Read-only analysis (no
automatic merge/edit). Docs:
[consolidation.md](../../../../docs/database/migration-index/consolidation.md),
[data-model.md](../../../../docs/database/migration-index/data-model.md),
[deployment-safety.md](../../../../docs/database/migration-index/deployment-safety.md).

## Safety gates

- Never inspect/list/open/execute `sql/old_migrations` or excluded SQL; only
  direct `sql/migrations` children at cited source spans.
- Never edit active SQL, plans or ledger; no runtime SQL.
- Protected/applied migrations are never edited/consolidated; correcting them
  requires a new forward migration + owner flow (distinct semantic-change
  workflow, not pure consolidation; no auto baseline sealing implemented).
- Evidence labels matter; differing values alone never prove a design bug.

## Workflow and commands

```sh
MI="python -B tools/migration_index/mi.py"
$MI check                                                        # expect 0
$MI consolidation audit --candidate-type correction_chain --json   # actual candidates only
$MI consolidation show <candidate_id>
$MI record --database <db> --table <table> --key <col>=<val> --json
$MI column --database <db> --table <table> --column <col> --json
$MI overrides --database <db> --json
$MI conflicts --severity <level> --json
$MI dependencies --migration <native_id>_<db> --json
$MI explain --operation <op_id> --json
```

1. Confirm freshness and coverage; locate candidate/records for the chain.
2. Order involved writes per database/table/record/column in native stream order;
   cite each migration, operation ID, source span and value/change.
3. Verify key evidence (`exact_*` vs broad/unresolved), ledger guard condition,
   intervening reads, dependencies and possible trigger/dynamic SQL/truncation.
4. Determine whether the chain is statically proven, unresolved, or blocked by
   eligibility/coverage; do not assume every later write is an intentional fix.
5. Recommend disposition: leave as-is (history/documentation), manual review,
   consolidation candidate (only if affected files eligible), or a new forward
   migration for protected files. Owner decides and approves; no self-approval.

## Expected exit codes

`0` success; `2` invalid arg/unknown candidate/op; `check` failure `1` or query
missing/stale index `3` → `build` then retry; `4` blocked if invoking blocked
operations.

## Escalation

Chain spans protected/applied files, coverage unresolved/broad/truncated,
possible trigger/FK/dynamic SQL, semantic intent unclear, or eligibility
missing/expired/hash-mismatched.

## Human-readable catalogue

Consult the generated catalogue (`docs/database/migration-index/catalogue/README.md`)
and canonical index before changes. Refresh with `mi.py build` or `mi.py docs generate`
and check with `mi.py docs verify`; never hand-edit generated catalogue files or delete
unowned files. See [catalogue runbook](../../../../docs/database/migration-index/catalogue-runbook.md).
