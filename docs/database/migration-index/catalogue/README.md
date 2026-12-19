# Migration catalogue

> **Generated document collection.** Do not edit generated files by hand; regenerate with `python -B tools/migration_index/mi.py docs generate` and verify with `docs verify`. Ownership is tracked by [`generated_manifest.json`](generated_manifest.json). Manual guides remain in the parent `docs/database/migration-index/` directory and are never modified or deleted by this generator.

## Start here

- [Master migration catalogue](MIGRATION_CATALOGUE.md) — all 1294 active migration(s) in native per-stream execution order with categories, tables, status flags, consolidation eligibility and links.
- [Migration history](MIGRATION_HISTORY.md) — execution-order chronology and correction/value-lineage links.
- [Superseded migrations](SUPERSEDED_MIGRATIONS.md) — full/partial supersession and exact override edges.
- [Duplicate migrations](DUPLICATE_MIGRATIONS.md) — textual duplicates, semantic redundancy candidates and row-level duplicate inserts.
- [Conflicting migrations](CONFLICTING_MIGRATIONS.md) — confirmed incompatible/hazard findings and potential overlaps.
- [Consolidation candidates](CONSOLIDATION_CANDIDATES.md) — read-only candidate recommendations and links to plan tooling.
- [Consolidation history](CONSOLIDATION_HISTORY.md) — permanent ledger transaction history and per-transaction pages.
- [Rollback history](ROLLBACK_HISTORY.md) — recorded rollback transactions and source-file rollback availability notes.
- Manual guides: [usage](../usage.md), [catalogue runbook](../catalogue-runbook.md), [maintenance](../maintenance.md), [testing](../testing.md), [security/performance](../security-performance.md).

## Categories

Categories may overlap; totals across categories can exceed corpus totals. Unknown tables appear under the Other report's Uncategorized tables section.

- [Creatures](by-category/CREATURES.md) — 548 migration(s), 95453 effective operation(s)
- [Spells](by-category/SPELLS.md) — 185 migration(s), 1189 effective operation(s)
- [Trainers](by-category/TRAINERS.md) — 27 migration(s), 1531 effective operation(s)
- [Quests](by-category/QUESTS.md) — 157 migration(s), 12135 effective operation(s)
- [Items](by-category/ITEMS.md) — 57 migration(s), 13327 effective operation(s)
- [Loot](by-category/LOOT.md) — 63 migration(s), 1033 effective operation(s)
- [GameObjects](by-category/GAMEOBJECTS.md) — 429 migration(s), 12668 effective operation(s)
- [Spawns](by-category/SPAWNS.md) — 580 migration(s), 38440 effective operation(s)
- [Scripts](by-category/SCRIPTS.md) — 319 migration(s), 7907 effective operation(s)
- [Schema](by-category/SCHEMA.md) — 86 migration(s), 213 effective operation(s)
- [Other](by-category/OTHER.md) — 1294 migration(s), 81108 effective operation(s)

## Coverage limitations

This catalogue is generated from static index analysis. It does not execute SQL or observe a live database. Unresolved/dynamic SQL, broad predicates, missing baseline key evidence and bounded insert/IN-list expansion remain limitations; see the master catalogue limitations and parent [limitations](../limitations.md). Runtime verification requires the separate disposable MariaDB workflow.

## Navigation files

- Per-migration reports: `by-migration/<stable-id>.md` (all 1294 indexed migrations, including migrations with unsupported or unresolved SQL).
- Category operation detail pages: `by-category/<CATEGORY>.operations-*.md`.
- Candidate detail pages: `consolidation/candidates-*.md`.
- Transaction pages: `by-transaction/<transaction-id>.md` (present when the permanent ledger records transactions).
- Ownership and input fingerprint: [`generated_manifest.json`](generated_manifest.json).

## Regenerate and verify

```sh
python -B tools/migration_index/mi.py build            # refreshes index + generated catalogue
python -B tools/migration_index/mi.py docs generate    # regenerate from a current index/ledger
python -B tools/migration_index/mi.py docs verify      # read-only freshness/ownership/link check
python -B tools/migration_index/mi.py docs migration <migration-id-or-path>
python -B tools/migration_index/mi.py docs category <category>
python -B tools/migration_index/mi.py docs history
```

Generated Markdown may be deleted and regenerated; the permanent ledger and blobs remain the source of truth for transactions and rollback.
