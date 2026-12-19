# Migration index documentation

This directory contains the manually maintained guides for the active migration index and the
generated human-readable migration catalogue. Manual guides here are never modified or deleted by
the documentation generator.

## Start here

- **Generated catalogue:** [catalogue/README.md](catalogue/README.md) — human-readable catalogue,
  per-migration reports, categories, supersession/duplicate/conflict audits, consolidation
  candidates, maintenance history and per-transaction pages. Generated files are owned by
  `catalogue/generated_manifest.json`; do not edit them by hand.
- **Developer runbook:** [catalogue-runbook.md](catalogue-runbook.md) — browse the catalogue, trace
  a correction, inspect candidates and locate rollback evidence.
- **Usage and CLI:** [usage.md](usage.md) — commands, options, exit codes and examples.
- **Architecture:** [architecture.md](architecture.md) — modules, data flow and generator design.
- **Data model:** [data-model.md](data-model.md) — canonical artifacts, lineage/evidence labels and
  generated documentation manifest.
- **Audit and native runner:** [audit.md](audit.md), [native-runner.md](native-runner.md) —
  read-only baseline evidence and VMaNGOS runner semantics.
- **SQL dialect and limitations:** [sql-dialect.md](sql-dialect.md), [limitations.md](limitations.md).
- **Consolidation and editing:** [consolidation.md](consolidation.md), [editing.md](editing.md),
  [deployment-safety.md](deployment-safety.md), [owner-runbook.md](owner-runbook.md).
- **History, rollback and recovery:** [history-and-rollback.md](history-and-rollback.md),
  [recovery-runbook.md](recovery-runbook.md).
- **Maintenance and testing:** [maintenance.md](maintenance.md), [testing.md](testing.md),
  [security-performance.md](security-performance.md), [agent-workflow.md](agent-workflow.md).
- **Acceptance and residual risks:** [acceptance-report.md](acceptance-report.md) - final
  verification evidence, independent review outcomes, and unexecuted/blocked checks.

## Working rules

- Index and document only direct active `*.sql` children of `sql/migrations`; never scan, index,
  modify or link `old_migrations` or archive directories.
- Generated catalogue files are derived from the canonical index and permanent maintenance ledger.
  Regenerate with `python -B tools/migration_index/mi.py docs generate` (or `mi.py build`) and verify
  with `python -B tools/migration_index/mi.py docs verify`.
- Generated documentation is read-only audit/reporting evidence; it never approves a plan, edits
  SQL or claims live database application/deployment.
