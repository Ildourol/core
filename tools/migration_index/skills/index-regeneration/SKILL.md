---
name: index-regeneration
description: Rebuild and verify the deterministic migration index after permitted active-migration changes, preserving scope safety and local-only artifact policy.
---

# Skill: Index regeneration

Regenerate canonical generated artifacts and confirm freshness/integrity.
Mutates only `tools/migration_index/generated/` (and local schema catalog);
never active SQL, ledger or history. Docs:
[architecture.md](../../../../docs/database/migration-index/architecture.md),
[agent-workflow.md](../../../../docs/database/migration-index/agent-workflow.md).

## Safety gates

- Only direct `sql/migrations` children are inputs; never inspect/list/open/
  execute `sql/old_migrations`, archive dirs, baseline dumps as corpus, module
  SQL or `*_db_updates.sql`.
- Never hand-edit generated artifacts or fix staleness by modifying manifests/
  hashes. Generated artifacts are local-only (do not commit). The CLI `build`
  also records the initial hash-only snapshot event in `maintenance_history/`
  when the journal does not exist yet.
- Never run `build` concurrently with an active managed transaction; check
  `recovery status`/`history verify` when appropriate.
- Never enable `fixture_mode` in the real Git checkout; fixtures only in temp
  repos with `.migration-index-fixture`.

## Workflow and commands

```sh
MI="python -B tools/migration_index/mi.py"
$MI check                                             # if 0 already fresh; if nonzero (CLI exit 1) -> rebuild
$MI build                                             # expect 0; failed build preserves prior valid index
$MI check                                             # expect 0
$MI stats --json
$MI coverage --json
$MI recovery status                                   # ensure no incomplete managed tx
$MI history verify                                    # expect 0 when history exists
```

1. Run `build`; on failure read stderr/config/scope diagnostics, do not delete
   or corrupt an existing valid index.
2. Run `check`; expect `0`. Non-zero indicates stale/malformed/scope/schema/
   runner inventory mismatch; investigate.
3. Review `stats`/`coverage` for observed counts and unresolved/partial/truncated
   gaps; compare only actual output, never assume totals.
4. For reproducibility, rebuild unchanged inputs and confirm identical canonical
   digests; generated files `manifest.json`, `migrations.jsonl`,
   `operations.jsonl`, `dependencies.jsonl`, `findings.jsonl`, `coverage.json`,
   `lineage.jsonl`, `overrides.jsonl`, `consolidation_candidates.jsonl`,
   `consolidation_report.json`, `schema_catalog.json`, optional `index.sqlite`.
5. After a permitted new migration, also run tests (fixture-isolated):
   `PYTHONPATH=tools/migration_index python -B -m unittest discover -s tools/migration_index/tests -p "test_*.py"`.
6. Report commands/exit codes and diagnostics; never modify SQL or ledger.

## Expected exit codes

`build` `0` success; `check` `0` fresh, `1` failed check (stale/missing/malformed/
mismatch in implemented CLI); query commands needing missing/stale artifacts `3`;
invalid config `2`; blocked/refusal `4`; `5` unavailable (if verification invoked).

## Escalation

Repeated build/check failure, unexpected top-level SQL/symlink in active root,
persistent runner inventor/schema/scope mismatch, missing baseline metadata
undermining key evidence, or drift indicating changes outside authorized work.

## Human-readable catalogue

Consult the generated catalogue (`docs/database/migration-index/catalogue/README.md`)
and canonical index before changes. Refresh with `mi.py build` or `mi.py docs generate`
and check with `mi.py docs verify`; never hand-edit generated catalogue files or delete
unowned files. See [catalogue runbook](../../../../docs/database/migration-index/catalogue-runbook.md).
