# Maintenance history, transactions and rollback

The maintenance history is a durable, separate record of managed changes to
active migration files. It is not the generated index and never lives inside
the active migration root.

## 1. Journal, hash chain and blobs

Location (configured by `history_rel`):
`tools/migration_index/maintenance_history/`:

- `history.jsonl` — append-only journal, one canonical JSON event per line,
  flushed and `fsync`ed per append.
- `blobs/sha256/<sha>` — content-addressed full exact file bytes.
- `transactions/`, `manifests/` — transaction and manifest records.

Each event contains: `seq` (1-based sequence), `event_id` (derived from
`seq` + `event_hash`), `prev_event_hash` (previous event's hash; genesis is 64
zeros), `event_hash`, UTC `timestamp`, `transaction_id`, `event_type`,
`actor_label`, `reason`, `plan_digest`, `source_head`,
`before_corpus_digest`, `after_corpus_digest`, `affected_paths`,
`before_blobs`, `after_blobs`, `original_migration_ids`, `new_migration_ids`,
`order`, `candidate_ids`, `verification_digest`, `approval`, `rollback_of`, and
history schema/tool version fields.

Hash chain rules:

- `event_hash = sha256(canonical event JSON without "event_hash")`.
- `prev_event_hash` links each event to the previous event's `event_hash`.
- Events are never edited, reordered or deleted. `history verify` recomputes and
  validates sequence continuity, previous-hash links, event hashes and blob
  references; integrity failure exits non-zero (verification failure `1`).
- Event types: `initial_snapshot`, `verified`, `prepared`, `applied`,
  `committed`, `aborted`, `recovered`, `rolled_back`, `observed_drift`.
- Do not hand-edit the journal or blobs. If the chain is broken, stop,
  investigate from backups, and escalate.

Blobs:

- `put_blob(data)` stores exact bytes under their SHA-256; `get_blob`/`has_blob`
  read/check by hash. Full before/after blobs for **every affected path** are
  captured before each managed transaction, so recovery and rollback restore
  exact bytes.
- Blobs/history live under `maintenance_history/`, never under `sql/migrations`.
  Never place backups in the active migration root (the native CMake glob and
  runner see direct `*.sql` files there).

### Initial snapshot hash-only policy

`ensure_initial_snapshot` records the initial active corpus manifest hashes
(relative path -> SHA-256) in an `initial_snapshot` event; it does **not** copy
the entire baseline corpus as blobs (for example ~61 MB of existing SQL). This
keeps history small and avoids duplicating baseline files. Consequences:

- Blobs exist only for paths captured by managed transactions (or drift
  observations that record them). Pre-existing unchanged files are represented by
  hashes only.
- When a plan/rollback expects a preimage blob that was never captured, the
  missing preimage is reported honestly as absent; the tool must not pretend it
  can restore bytes it does not have. For a pre-existing file, a rollback after
  a managed transaction uses that transaction's captured before blob; files never
  touched by a managed transaction have only their initial hash.
- Always keep repository/Git history and database backups as the independent
  recovery mechanism; history is an audit/transaction journal, not a full backup
  system.

## 2. Drift observation

`History.record_drift(cfg, discovery)` detects/appends an `observed_drift` event
when the active corpus hashes differ from the recorded history/manifest
expectation outside a managed transaction (for example manual edits or external
changes). Drift recording is evidence, not a repair; it does not overwrite
history or files. `check`, `history verify`, and transaction/rollback gates rely
on current hashes; drift can cause apply/rollback gates to block until resolved.
History survives index regeneration: rebuilding `generated/` never rewrites or
deletes `maintenance_history/`.

## 3. Managed transaction lifecycle

`transaction.apply_plan(plan_id, approve_digest, cfg, actor_label, reason)`
performs a crash-safe managed apply:

1. Verify `plan_digest` matches `approve_digest` **exactly** (caller supplies the
   owner-approved digest; no agent approval).
2. Re-check fresh eligibility for every affected file.
3. Verify every affected path is clean and matches the plan's `before_sha256`;
   reject scope/symlink issues.
4. Refuse if any incomplete transaction exists.
5. Require valid bound verification evidence for this plan digest/config/active
   corpus/profile. On the real repository this means `mariadb-disposable`
   evidence; `fixture-synthetic` evidence is accepted only when `cfg.fixture_mode`
   is active in a disposable fixture repo. Unverified plans cannot apply.
6. Acquire the active lock at `state/lock` (exclusive create).
7. Stage files under `state/staging`; store full before/after blobs in history.
8. Append durable `prepared`, apply controlled replacements/deletions only for
   planned affected paths, append `applied`.
9. Regenerate the canonical index and verify corpus digest, runner inventory and
   history consistency; append `committed`, or roll back and append `aborted`.
   On failure restore exact preimages, remove only files created by this
   transaction, rebuild the index and append failure evidence. Unrelated edits
   on other paths are preserved.

### Crash recovery

- Tests can inject crashes via `MIGRATION_INDEX_CRASH_AT` at boundaries
  `after_prepare`, `mid_apply`, `after_apply_before_commit`,
  `after_commit_before_cleanup`, raising `SystemExit(90)`.
- `recovery status` is read-only: it reports incomplete transactions, lock and
  staging state, and whether a restore is eligible.
- `recovery restore TRANSACTION_ID` restores validated exact bytes only for an
  incomplete transaction; it refuses to overwrite later external edits, is
  idempotent, records a `recovered` event and rebuilds the index. Never edit
  staging/journal/active files by hand to "fix" an interrupted apply.

## 4. Rollback

Rollback is a **new linked transaction** (`rollback_of: TX`), never deletion or
rewriting of history.

1. `rollback plan TX` builds and saves a rollback plan under `state/plans/`
   with `plan_kind: "rollback"`, capturing exact affected paths/hashes and
   rollback feasibility. The target transaction must be committed (not
   incomplete; use recovery for incomplete transactions).
2. `rollback verify PLAN_ID --profile PROFILE` obtains fresh verification
   evidence bound to the rollback plan/config/corpus/profile (real repository
   requires disposable MariaDB evidence; fixture only in fixture repos).
3. `rollback apply PLAN_ID --approve-digest DIGEST --actor LABEL` requires the
   owner's exact digest approval, fresh evidence, current hashes matching the
   target transaction's after hashes, and no external edits to affected paths.
   It restores exact before bytes, restores files deleted by the transaction,
   and removes files created by the transaction **only if unchanged** since the
   transaction. It appends `rolled_back` events, rebuilds the index and records
   the new linked transaction.

### LIFO default and older conflicting rollback

- **LIFO default:** roll back the most recent applicable transaction first.
- **Older transaction:** allowed only when no later transaction overlaps its
  affected paths, migration IDs, tables/dependencies or schema. Otherwise the
  tool blocks (exit `4`/blocked) with a conflict report and recommends either
  rolling back intervening transactions in order or using a compensating
  forward patch/plan. Never bypass a conflict by hand-editing files.
- Conflicts also block when deployed migration identities conflict, external
  edits happened after the transaction, or required preimages are missing.
- Rollback never executes SQL. Restoring active migration files does not undo
  SQL already applied to any database; it changes what existing/fresh
  environments will see when the native runner or dump build runs. Review
  [deployment-safety.md](deployment-safety.md) and
  [native-runner.md](native-runner.md) before deploying a rolled-back corpus.

## 5. Deployment recheck after any managed change or rollback (no SQL)

Before deploying active migration changes:

- Reconfigure/build the native CMake migration list (`src/shared/migrations_list.h`
  is generated at configure time) so compiled `MIGRATIONS_*` arrays match the
  new active files. A compiled ID without a file or ledger row breaks startup;
  removed files/renamed IDs change missing/extra ledger behavior.
- Never delete rows from the `migrations` table. Existing realms keep applied
  IDs (extra IDs only warn); new consolidated/forward IDs are missing and will
  run on existing and fresh environments, so new bodies must be safe on
  already-migrated data and on fresh dumps. The wrapper guard only skips its own
  ID; SQL identity is the ID string (no checksum column).
- Check whether baseline dumps/CI merge workflows or converter rules depend on
  specific native IDs or wrapper forms (`merge.sh`/`*_db_updates.sql` are
  generated helper outputs and must not be treated as active migrations).
- Run the repository's actual SQL/runtime/startup/in-game verification in a
  disposable environment as required by `docs/turtle-port/verification.md`;
  fixture-synthetic and static checks are not runtime evidence.
- For protected/applied migrations that need behavioral correction, prefer a
  new forward migration over rollback/editing; rollback only restores active
  files and cannot remove an ID from realms that already recorded/executed it.

## 6. Generated history and rollback reports

`mi.py docs generate` renders read-only human-readable reports from the permanent ledger:
`docs/database/migration-index/catalogue/CONSOLIDATION_HISTORY.md`,
`ROLLBACK_HISTORY.md`, `MIGRATION_HISTORY.md` and one
`by-transaction/<transaction-id>.md` page per recorded transaction (with affected paths,
before/after SHA-256, preserved blob/manifest links and rollback evidence). Generated documentation
never mutates the ledger/blobs and may be deleted/regenerated without losing rollback capability.
See [catalogue-runbook.md](catalogue-runbook.md).

## 7. Backup and integrity requirements

- Keep independent backups (Git history, repository copies, database backups)
  before real maintenance. History captures only paths touched by managed
  transactions (plus hash-only initial snapshot); it is not a whole-corpus
  backup.
- Never store backups or temp SQL files in `sql/migrations` or
  `sql/old_migrations`; staging is under `state/staging`, blobs under
  `maintenance_history/blobs/`.
- Never modify `sql/old_migrations` or use it for recovery; it is excluded from
  discovery and from all safe workflows.
- If `history verify` fails, stop and escalate; do not hand-edit
  `history.jsonl` or blobs. Restore from an independent backup and document the
  incident.
- All commands label read-only vs mutating in
  [owner-runbook.md](owner-runbook.md); mutating commands are the managed
  transaction/rollback/recovery APIs, never direct SQL or hand edits.
