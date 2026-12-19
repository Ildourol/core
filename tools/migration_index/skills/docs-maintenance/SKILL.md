---
name: docs-maintenance
description: Browse, regenerate and verify the human-readable migration catalogue from the canonical index and permanent ledger without touching SQL, excluded directories or unowned documentation.
---

# Skill: Catalogue and documentation maintenance

Maintain the generated human-readable migration catalogue under
`docs/database/migration-index/catalogue/` as deterministic, read-only
reporting derived from the canonical index and permanent maintenance ledger.
Docs: [catalogue runbook](../../../../docs/database/migration-index/catalogue-runbook.md),
[usage](../../../../docs/database/migration-index/usage.md),
[maintenance](../../../../docs/database/migration-index/maintenance.md),
[testing](../../../../docs/database/migration-index/testing.md).

## Safety gates

- Only direct active `sql/migrations` children are documented; never inspect,
  scan, link or index `old_migrations`, archive directories, baseline dumps or
  module SQL.
- Generated catalogue files are owned by
  `docs/database/migration-index/catalogue/generated_manifest.json`. Never
  hand-edit generated Markdown/JSON, never delete unowned files in
  `catalogue/`, and never overwrite manual guides in the parent
  `docs/database/migration-index/` directory.
- `docs generate` requires a fresh canonical index and valid ledger; it refuses
  stale/invalid inputs or unowned existing catalogue files. `docs verify` is
  read-only. Neither command edits SQL, approves plans or mutates the ledger.
- Category mappings in `tools/migration_index/category_map.json` are versioned
  data; unknown tables must remain visible under Other's Uncategorized tables,
  not disappear.

## Workflow and commands

```sh
MI="python -B tools/migration_index/mi.py"
$MI check                                              # expect 0 before docs generate
$MI docs generate                                      # regenerate catalogue atomically
$MI docs verify                                        # expect 0; read-only freshness/ownership/link check
$MI docs migration 20260101000001_world                # by stable id, SQL path or filename
$MI docs category creatures                            # category report
$MI docs history                                       # history report paths + transaction pages
$MI build                                              # refreshes index and regenerates catalogue
```

1. Consult `docs/database/migration-index/catalogue/README.md`,
   `MIGRATION_CATALOGUE.md`, per-migration/category reports and audit reports
   before database changes; read the runbook for tracing corrections and
   candidates.
2. After authorized index refresh or managed edit/combine/removal/rollback,
   `build`/apply hooks regenerate the catalogue; if regeneration fails after a
   committed transaction, report `stale_docs` and run `$MI docs generate`
   without rewriting history or rolling back the committed change.
3. Run `$MI docs verify` and the documentation/tests checks; resolve stale,
   missing, modified, unowned or broken-link errors by fixing inputs and
   regenerating, never by manual editing.
4. Report observed counts/paths/commands; never claim runtime/live-database
   application from generated documentation.

## Expected exit codes

`docs verify`: `0` fresh/valid, `1` stale/inconsistent/modified/missing/broken
link (`docs verify` returns check failure exit `1`); `docs generate`: `0` success,
`3` stale/invalid index or changed input during generation, `4` unowned
generated file/blocked publication; query commands: `0` success, `2` unknown or
ambiguous identifier/category, `3` missing/modified generated report.

## Escalation

Stale index that cannot be refreshed within authorization, corrupt ledger,
unowned files inside `catalogue/`, broken generated links, unexpected migration
count reconciliation, or missing/corrupt preserved blob/manifest references.
