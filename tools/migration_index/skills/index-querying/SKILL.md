---
name: index-querying
description: Query the read-only migration index for migrations, tables, records, columns, operations, overrides, conflicts, dependencies and coverage; use before any migration analysis.
---

# Skill: Index querying

Safely query the active-migration index. Read-only; never edits SQL, ledger or
history. Docs: [usage.md](../../../../docs/database/migration-index/usage.md),
[limitations.md](../../../../docs/database/migration-index/limitations.md).

## Safety gates

- Scope is direct `sql/migrations` children only; never inspect, list, open or
  execute `sql/old_migrations`, baseline dumps, module SQL or merge files.
- Never edit active SQL by hand or touch the `migrations` ledger.
- No runtime SQL. Static index results are not gameplay proof.
- Verify freshness first: `check` exits `0` when valid and `1` when validation fails (including missing/stale manifest); rebuild before trusting results. Query commands needing a missing/stale index exit `3`.

## Workflow and commands

Run from repo root (`MI="python -B tools/migration_index/mi.py"`):

```sh
$MI check                                         # expect 0; if 1/nonzero -> $MI build then re-check
$MI stats --json                                  # corpus/index summary
$MI coverage --json                               # unresolved/partial/truncation limits
$MI list --database world --json                  # migrations in a stream
$MI table --database <db> --table <table> --json
$MI record --database <db> --table <table> --key <col>=<val> [--column <col>] [--limit N --offset N] --json
$MI column --database <db> --table <table> --column <col> --json
$MI explain --operation <op_id> --json
$MI overrides --database <db> --json
$MI conflicts [--severity high] --json
$MI dependencies --migration <native_id>_<db> --json
```

## Expected exit codes

`0` success; `1` check/verification failure (including `check` on stale/missing
manifest); `2` invalid arg/unknown ID/unknown operation; `3` stale/missing
index/artifact required by a query command (build then retry); `4` blocked; `5`
verification unavailable.

## Interpretation

- Open cited `source` spans in the direct active file to confirm claims.
- Check `parse_status`, `confidence`, `selector.type`, `flags`, `diagnostics`,
  `rows_truncated`, `selector.truncated` and coverage: an empty result may mean
  no match or incomplete coverage, not absence.
- Evidence levels: `static_exact` (schema key), `static_conditional` (ledger
  guard), `static_symbolic`/`unresolved` (not resolved); differing values alone
  never prove a gameplay bug.
- JSON envelope is `{"schema_version":1,"command":...,...}`; errors on stderr.

## Human-readable catalogue

Consult the generated catalogue (`docs/database/migration-index/catalogue/README.md`)
and canonical index before changes. Refresh with `mi.py build` or `mi.py docs generate`
and check with `mi.py docs verify`; never hand-edit generated catalogue files or delete
unowned files. See [catalogue runbook](../../../../docs/database/migration-index/catalogue-runbook.md).
