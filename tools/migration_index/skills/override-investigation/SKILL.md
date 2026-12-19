---
name: override-investigation
description: Investigate override findings and write chains for a table/record/column, distinguishing proven patterns from review signals and coverage gaps.
---

# Skill: Override investigation

Determine whether later migrations override/rewrite an earlier write and what
the static evidence actually supports. Read-only. Docs:
[data-model.md](../../../../docs/database/migration-index/data-model.md),
[limitations.md](../../../../docs/database/migration-index/limitations.md).

## Safety gates

- Never inspect/list/open/execute `sql/old_migrations` or excluded SQL.
- Never edit SQL, findings, suppressions, plans or ledger; no runtime SQL.
- Differing values alone never prove a gameplay bug or required change.
- Index must be fresh (`check` `0`) before trusting findings.

## Workflow and commands

```sh
MI="python -B tools/migration_index/mi.py"
$MI check                                                        # expect 0
$MI coverage --json                                              # unresolved/broad/truncated gaps
$MI overrides --database <db> --json
$MI conflicts --severity <info|low|medium|high> --json
$MI explain --operation <op_id> --json
$MI record --database <db> --table <table> --key <col>=<val> --json
$MI column --database <db> --table <table> --column <col> --json
$MI dependencies --migration <native_id>_<db> --json
```

1. Confirm freshness and target scope; inspect coverage gaps.
2. Identify override kind: `sequential_override`, `same_value_rewrite`,
   `possible_override`, `delete_reinsert`, `contradictory_write` (only with
   invariant/expectation evidence), plus `intervening_read`/ops.
3. Verify each side's source span, selector type/key evidence, `parse_status`,
   `confidence`, `condition` (ledger guard), operation `kind` and values.
4. Cross-check dependencies (reads/writes/schema/FK/triggers), stream
   independence and possible dynamic SQL/truncation.
5. Classify: proven static override/review signal/incomplete coverage/false
   positive candidate; explain whether later migration intentionally corrects
   (correction chain) or overwrites.
6. Recommend next step (lineage analysis, forward migration, consolidation
   audit, owner review, MariaDB verification) without executing edits.

## Expected exit codes

`0` success; `2` invalid arg/unknown op; `check` failing with `1` (non-zero) or
query missing/stale index `3` → `build` then retry.

## Escalation

Unresolved/broad/truncated evidence, delete/reinsert or contradictory writes,
possible trigger/dynamic SQL effects, uncertain gameplay intent, or protected
migration correction needing owner/forward-migration flow.

## Human-readable catalogue

Consult the generated catalogue (`docs/database/migration-index/catalogue/README.md`)
and canonical index before changes. Refresh with `mi.py build` or `mi.py docs generate`
and check with `mi.py docs verify`; never hand-edit generated catalogue files or delete
unowned files. See [catalogue runbook](../../../../docs/database/migration-index/catalogue-runbook.md).
