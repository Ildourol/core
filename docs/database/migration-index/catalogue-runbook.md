# Migration catalogue developer runbook

This is the short operational guide for the generated human-readable migration catalogue. See
[README.md](README.md), [usage.md](usage.md) and the generated
[catalogue/README.md](catalogue/README.md) for the full structure.

## Browse the catalogue

1. Open [catalogue/README.md](catalogue/README.md) for navigation and corpus counts.
2. Open [catalogue/MIGRATION_CATALOGUE.md](catalogue/MIGRATION_CATALOGUE.md) for all active
   migrations grouped by database stream in native execution order. Each row links to the source SQL
   and its detailed `by-migration/<stable-id>.md` report.
3. Use category reports (`by-category/<CATEGORY>.md`, e.g. `CREATURES.md`, `SPELLS.md`,
   `OTHER.md`, `SCHEMA.md`) to see overlapping gameplay categories; unknown tables are listed under
   `OTHER.md` under **Uncategorized tables**. Cross-migration audit reports include
   `SUPERSEDED_MIGRATIONS.md`, `DUPLICATE_MIGRATIONS.md` and `CONFLICTING_MIGRATIONS.md`.
4. Use the CLI for targeted lookups (JSON output is available with global `--json`):

```sh
python -B tools/migration_index/mi.py docs migration 20260101000001_world
python -B tools/migration_index/mi.py docs migration sql/migrations/20260101000001_world.sql
python -B tools/migration_index/mi.py docs category creatures
python -B tools/migration_index/mi.py docs history
python -B tools/migration_index/mi.py docs verify
```

A bare native ID can be ambiguous when the same 14-digit ID exists in two independent streams; the
CLI reports `ambiguous_migration` and lists the stable IDs/paths to choose from.

## Trace a correction or value lineage

1. Find the earlier migration in the catalogue or by record/operation query.
2. In its report open **Value lineage** and **Supersession**. Each override row shows earlier/later
   operation IDs, values, whether the edge is proven or possible, intervening reads and the reason.
3. Follow the linked later migration report and its **Value lineage** / **Final effective** columns.
4. Use [catalogue/SUPERSEDED_MIGRATIONS.md](catalogue/SUPERSEDED_MIGRATIONS.md) for the complete
   override-edge audit with full/partial supersession summaries, or
   [catalogue/MIGRATION_HISTORY.md](catalogue/MIGRATION_HISTORY.md) for execution-order chronology.
5. Static lineage labels are evidence labels, not runtime proof. Use `mi.py record`/`explain` and
   disposable MariaDB verification for stronger evidence.

## Inspect consolidation candidates

1. Open [catalogue/CONSOLIDATION_CANDIDATES.md](catalogue/CONSOLIDATION_CANDIDATES.md) and its
   complete candidate pages under `catalogue/consolidation/candidates-*.md`.
2. Candidate status (`blocked`/`unverified`/`candidate`) is separate from plan status
   (`none`/`draft`/`verified`/`applied`). No candidate is an approval.
3. Inspect a candidate and plan with existing tooling:

```sh
python -B tools/migration_index/mi.py consolidation show <candidate_id>
python -B tools/migration_index/mi.py consolidation plan --candidate <candidate_id> \
  --strategy prune --reason "reviewed rationale"
python -B tools/migration_index/mi.py plan verify <plan_id> --profile <profile>
```

4. Actual consolidation/editing requires fresh fail-closed eligibility, bound verification
   (disposable MariaDB on the real repository) and owner exact-digest approval as described in
   [consolidation.md](consolidation.md), [editing.md](editing.md) and
   [owner-runbook.md](owner-runbook.md).

## Locate maintenance and rollback evidence

1. Open [catalogue/CONSOLIDATION_HISTORY.md](catalogue/CONSOLIDATION_HISTORY.md) for the permanent
   ledger transaction table and [catalogue/ROLLBACK_HISTORY.md](catalogue/ROLLBACK_HISTORY.md) for
   recorded rollback transactions.
2. Follow the linked `catalogue/by-transaction/<transaction-id>.md` page for:
   - plan ID/kind/strategy/digest, actor, reason, verification digest and approval metadata;
   - affected paths with before/after SHA-256 and links to preserved content-addressed blobs and
     manifests;
   - rollback links/evidence. A rollback is a new linked transaction and never erases the original.
3. A migration removed by an approved transaction has no active per-migration report, but its
   historical path and preserved blobs remain in the transaction and consolidation history pages.
4. Source-file rollback and live database rollback are different; this catalogue never claims live
   database rollback. Use `mi.py rollback plan <tx>` / `rollback verify` / `rollback apply` and the
   owner approval workflow for source-file rollback.

## Regenerate and verify

`mi.py build` refreshes the index and regenerates the generated catalogue automatically. After
approved edits/consolidation/rollback or state verification changes, the CLI regenerates the
catalogue as part of the workflow; if regeneration fails after a committed transaction, the CLI
reports `stale_docs` and prints the safe remediation command without rolling back history.

```sh
python -B tools/migration_index/mi.py docs generate   # requires a current index and valid ledger
python -B tools/migration_index/mi.py docs verify     # read-only freshness/ownership/hash/link check
```

- `docs generate` refuses a stale/invalid index (`stale_index`, exit `3`), a corrupt ledger
  (`invalid_ledger`), or an existing generated catalogue containing unowned files
  (`unowned_generated_file`, exit `4`). It publishes atomically through a staging directory.
- `docs verify` returns exit `0` when fresh/integrity-valid and exit `1` with actionable error
  codes (`stale_index`, `stale_docs`, `modified_generated_doc`, `missing_generated_doc`,
  `unexpected_generated_doc`, `broken_generated_link`, `catalogue_migration_mismatch`, etc.) when
  any generated or input state is stale, missing, modified or inconsistent. It is read-only.
- Manual guides in `docs/database/migration-index/` are outside the generated `catalogue/`
  directory and are never deleted. Never hand-edit generated files or place unowned files inside
  `catalogue/`; clean stale generated reports by regenerating, not manual deletion.
- `old_migrations` and archive directories are never scanned, indexed, linked or opened by the
  generator; only canonical index artifacts, active source paths and the permanent maintenance
  ledger are used.

## Category mapping

Category classification comes from the explicit versioned
[`tools/migration_index/category_map.json`](../../../tools/migration_index/category_map.json)
loaded by `documentation.py`. Multiple categories per operation/migration are allowed; category
totals may overlap. Tables with no matching rule are reported under `Other` → **Uncategorized
tables** rather than disappearing.
