# Rollback history

> **Generated document.** Derived from the permanent maintenance ledger. Do not edit by hand; regenerate with `mi.py docs generate`.

A rollback is a **new linked transaction** (`rollback_of` the original); the original transaction and its preserved blobs are never erased. This report covers **source-file transactions** recorded in the ledger; it does not execute or claim live database rollback. Source-file rollback restores exact file bytes; live database rollback/equivalence requires the separate disposable MariaDB verification and deployment process.

[Consolidation history](CONSOLIDATION_HISTORY.md) · [Migration history](MIGRATION_HISTORY.md) · [Catalogue](MIGRATION_CATALOGUE.md) · [Catalogue index](README.md)

## Recorded rollback transactions

No rollback transactions are recorded in the permanent ledger.

## Rollback availability notes

No committed transactions are recorded, so there are no rollback candidates in the ledger.
