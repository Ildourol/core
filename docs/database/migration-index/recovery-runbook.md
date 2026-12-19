# Migration index maintenance recovery runbook

This runbook documents the **future operator procedures** for the controlled
maintenance engine of `tools/migration_index`. Nothing in this runbook is an
instruction to edit, delete, or reorder real SQL under `sql/migrations` today.
The tool never executes SQL against a live database, never replaces MariaDB or
the native migration ledger, and **does not reverse SQL that was already
applied to a database**. Database disaster recovery (restoring dumps, binlogs,
and the `migrations` ledger tables) is a separate database-operator procedure
outside this tool.

## Scope labels used in this document

- **[REAL — future operator use]**: a command intended for the real
  repository only after an owner-approved maintenance transaction exists and
  the operator has read this runbook. Read-only inspection commands are safe at
  any time; mutating commands (`plan apply`, `recovery restore`,
  `rollback apply`) require owner approval and are not to be run against the
  real repository during tool development or testing.
- **[SYNTHETIC — fixture only]**: a command that must only be run inside a
  disposable, non-Git temporary fixture directory containing the marker file
  `.migration-index-fixture` and a fixture `config.toml` with
  `[safety] fixture_mode = true`. Never enable `fixture_mode` in a Git
  checkout and never point fixture commands at the real repository.

## Prerequisites

- Python 3.11 or newer, standard library only; run commands from the repository
  root (`C:\Users\Admin\AntigravityProfiles\Projects Twow\Turtle wow core\core`
  on the maintained Windows host).
- The tool entry point is `python -B tools/migration_index/mi.py ...`
  (equivalent to setting `PYTHONPATH=tools/migration_index` and running
  `python -B -m migration_index ...`).
- An owner-approved plan whose exact `plan_digest` is known, and verification
  evidence bound to the same plan digest, config fingerprint, and active corpus
  digest. Real-repository applies and rollbacks require **MariaDB disposable
  verification evidence** from a local disposable MariaDB instance; synthetic
  `fixture-synthetic` evidence is accepted only in fixture mode.
- A current backup of `tools/migration_index/maintenance_history`,
  `tools/migration_index/state`, and any plans/verification evidence outside
  the active migration root. Never place backups or plans under
  `sql/migrations`.
- Do not open, traverse, or modify `sql/old_migrations` or any archive
  directory. No recovery step requires doing so.
- Never copy or edit a migration file by hand as a substitute for recovery,
  rollback, or database disaster recovery. Fix forward on the database with a
  reviewed, owner-approved migration when SQL already reached a database.

## Exit codes

All CLI and module operations use these exit codes:

| Code | Meaning |
| :--- | :--- |
| `0` | Success / check passed. |
| `1` | Check or verification failure (e.g. mismatches or failed validation). |
| `2` | Invalid argument, invalid configuration, or unknown ID. |
| `3` | Stale or missing index or artifact. |
| `4` | Blocked: eligibility, approval, verification, lock, conflict, or recovery refusal. |
| `5` | Verification infrastructure unavailable (e.g. required MariaDB client/server missing). |
| `90` | Crash injection only (`MIGRATION_INDEX_CRASH_AT` in tests); never used as a normal result. |

A blocked response (`4`) is fail-closed: no active migration file is changed
and no `committed` event is recorded.

## 1. Recovery status (read-only)

[REAL — future operator use] [read-only]

```powershell
python -B tools/migration_index/mi.py recovery status --json
```

`recovery status` is strictly read-only: it does not modify files, locks,
journal, blobs, or the index. It reports incomplete transactions (prepared or
applied without a terminal `committed`/`aborted`/`recovered`/`rolled_back`
event), locks, and transaction artifacts. `incomplete_transactions` contains
the transaction IDs that require recovery.

## 2. Inspecting an incomplete transaction

[REAL — future operator use] [read-only]

Use the journal and transaction artifacts; nothing here edits active SQL.

```powershell
python -B tools/migration_index/mi.py history verify --json
python -B tools/migration_index/mi.py history list --json
python -B tools/migration_index/mi.py history show <TX_ID> --json
python -B tools/migration_index/mi.py history diff <TX_ID> --json
```

Artifact locations under the repository root:

- Journal: `tools/migration_index/maintenance_history/history.jsonl`
- Full before/after blob store (content-addressed):
  `tools/migration_index/maintenance_history/blobs/sha256/<sha256>`
- Transaction artifacts: `tools/migration_index/maintenance_history/transactions/<TX_ID>/`
- Corpus manifests (hash-only snapshots):
  `tools/migration_index/maintenance_history/manifests/<sha256>.json`
- Runtime state and lock: `tools/migration_index/state/`
- Staging area: `tools/migration_index/state/staging/`
- Plans: `tools/migration_index/state/plans/<plan_id>.json`
- Verification evidence: `tools/migration_index/state/verifications/<plan_digest>.json`

If the CLI cannot read a damaged journal, inspect the raw JSONL events
read-only with a Python one-liner:

```powershell
python -B -c "import json,pathlib; p=pathlib.Path('tools/migration_index/maintenance_history/history.jsonl'); [print(e.get('seq'), e.get('event_type'), e.get('transaction_id'), e.get('plan_digest'), e.get('affected_paths')) for e in (json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip())]"
```

List transaction artifacts and staging contents (these directories are not the
active migration root):

```powershell
Get-ChildItem tools\migration_index\maintenance_history\transactions -Recurse
Get-ChildItem tools\migration_index\state\staging -Recurse
Get-ChildItem tools\migration_index\state\plans
Get-ChildItem tools\migration_index\state\verifications
```

For a transaction identified as incomplete, confirm from the journal events
and `history diff <TX_ID>` that its intended active paths, before/after hashes,
and plan digest match the operator's approval record. If the journal chain is
already broken, stop and follow section 8.

## 3. Crash points and expected pre-recovery state

Crash injection is a test facility (`MIGRATION_INDEX_CRASH_AT`) that raises
`SystemExit(90)` at a boundary. It must **never** be set in the real
repository; [SYNTHETIC — fixture only]. The boundaries are:

| `MIGRATION_INDEX_CRASH_AT` | Journal state | Active migration files | Recovery expectation |
| :--- | :--- | :--- | :--- |
| `after_prepare` | `prepared` appended; no `applied`/`committed` | Unchanged (staged work may exist under `state/staging`) | `recovery restore` restores preimages/no-op, records recovery, cleans staging/lock. |
| `mid_apply` | `prepared`; `applied` not yet appended | Partially applied (some replacements/deletions/creations may have happened) | `recovery restore` restores exact before bytes and removes only files created by the transaction. |
| `after_apply_before_commit` | `prepared` and `applied`; no `committed` | Fully edited, but transaction is not committed | `recovery restore` restores exact before bytes, removes created files, rebuilds index; no `committed` ever appears. |
| `after_commit_before_cleanup` | `prepared`, `applied`, `committed` present | Committed replacement bytes | Recovery must **refuse to restore** the committed transaction. Do not roll back via crash recovery; use a rollback plan only if an owner approves one (section 7). |

For the first three crash points, the journal must retain every durable
`prepared`/`applied` event, must never gain a `committed` event, and the journal
hash chain and referenced blobs must remain intact.

## 4. Restoring an interrupted (uncommitted) apply

[REAL — future operator use] [mutating; owner/operator authorization required]

1. Confirm the transaction is incomplete and has no `committed` event:
   `recovery status --json` and `history show <TX_ID> --json`.
2. Confirm no other maintenance operation should be running and no affected
   path has been edited externally (section 6).
3. Run:

   ```powershell
   python -B tools/migration_index/mi.py recovery restore <TX_ID>
   ```

   The command restores byte-identical preimages from content-addressed blobs,
   removes files created by that transaction only if they still match the
   transaction's expected post-image, preserves unrelated paths, appends a
   `recovered` event to the hash-chained journal, and rebuilds the index.
   Repeating the same `recovery restore <TX_ID>` is idempotent.

4. A transaction that already has a `committed` event is refused with exit
   code `4`; recovery never silently undoes a commit.

## 5. Verifying the restored corpus, index, and history

[REAL — future operator use] [read-only]

```powershell
python -B tools/migration_index/mi.py check --json
python -B tools/migration_index/mi.py history verify --json
python -B tools/migration_index/mi.py recovery status --json
python -B tools/migration_index/mi.py history show <TX_ID> --json
```

Acceptance criteria:

- `check` exits `0` and reports the index fresh/valid for the restored active
  corpus.
- `history verify` exits `0` (`ok: true`), with no journal chain errors,
  no missing blobs, and no incomplete transactions.
- `recovery status` shows no remaining incomplete transaction or stale lock for
  `<TX_ID>`.
- Active files match the pre-transaction hashes recorded in the transaction's
  before manifest/blobs; unrelated paths that existed before the crash and any
  unrelated concurrent edits are preserved.

## 6. Refusing to overwrite later external edits

If an affected path changed after the transaction wrote (or deleted/created)
it, `recovery restore` must refuse with exit code `4` and leave the external
edit untouched. There is no force flag and no bypass environment variable.

What to do:

1. Do not delete or rewrite the external edit to force recovery.
2. Compare the external state with the recorded transaction state:
   `history diff <TX_ID> --json` and `history show <TX_ID> --json`.
3. Save the external edit outside the active migration root (for example a
   timestamped operator backup under `tools/migration_index/state/` or an
   external backup location) if the owner wants to keep it.
4. Only after owner review, choose one of:
   - **Keep external edit / abandon automatic recovery**: reconcile manually
     with a new owner-approved plan from the current corpus; keep the incomplete
     transaction documented and do not run `recovery restore` until resolved.
   - **Discard external edit deliberately**: after the saved copy is verified,
     restore the affected path to the exact state recorded for the transaction
     (using the content-addressed blob whose SHA-256 matches the recorded hash),
     then re-run `recovery restore <TX_ID>`. Recovery still validates every
     hash before writing; if anything differs it remains blocked.

Never manually edit the journal to hide a conflict.

## 7. Rollback plan versus crash recovery

These are different operations:

- **Crash recovery (`recovery restore <TX_ID>`)** applies only to an
  **uncommitted/incomplete** transaction (crash before commit). It restores the
  transaction's exact preimages without a new approval plan and records a
  `recovered` event. It refuses any transaction with a `committed` event.
- **Rollback (`rollback plan`, `rollback verify`, `rollback apply`)** reverses
  an already **committed** transaction as a new linked transaction
  (`rollback_of`). It requires:
  - a rollback plan saved under `state/plans/`:
    `python -B tools/migration_index/mi.py rollback plan <TX_ID>`;
  - fresh verification evidence for the rollback plan digest:
    `python -B tools/migration_index/mi.py rollback verify <PLAN_ID> --profile <PROFILE_PATH>`
    (fixture profile only in fixture mode; real repository requires disposable
    MariaDB evidence);
  - exact digest approval and an owner (non-agent, non-blank) actor label:
    `python -B tools/migration_index/mi.py rollback apply <PLAN_ID> --approve-digest <PLAN_DIGEST> --actor <OWNER_LABEL>`;
  - eligibility/deployment-status recheck and current hashes matching the
    transaction's post-image. If a file was externally edited or eligibility
    now indicates deployed/applied status, rollback is blocked with exit `4`.
  - LIFO behavior: an older rollback that overlaps a later transaction is
    refused with a conflict report; roll back the latest overlapping
    transaction first (or prepare an owner-approved compensating change).
- Rollback appends `rolled_back` journal events and rebuilds the index; it
  never deletes history, blobs, or the original `committed` events.
- Neither operation executes SQL against a live database. If the committed
  change was already applied to MariaDB, database rollback/compensation is a
  separate owner/database decision.

## 8. Handling a broken journal manually from verified bundles/blobs

This is a last-resort operator procedure when `history verify` fails due to a
damaged or truncated journal line. Stop all maintenance operations first.

1. Preserve the damaged state outside active migrations:

   ```powershell
   New-Item -ItemType Directory -Force tools\migration_index\state\journal-preserved | Out-Null
   Copy-Item tools\migration_index\maintenance_history\history.jsonl tools\migration_index\state\journal-preserved\history.jsonl.broken
   ```

2. Read the verification errors:

   ```powershell
   python -B tools/migration_index/mi.py history verify --json
   ```

3. Determine the last valid journal prefix. A journal is an append-only hash
   chain; never rewrite earlier valid events or fabricate hashes. Verify each
   line's `event_hash` against its canonical payload using the tool's own
   read-only helper (PowerShell here-string; read-only):

   ```powershell
   @'
   import json, pathlib, sys
   sys.path.insert(0, "tools/migration_index")
   from migration_index.history import compute_event_hash, derive_event_id

   path = pathlib.Path("tools/migration_index/maintenance_history/history.jsonl")
   prev = "0" * 64
   last_valid = 0
   seq = 0
   for raw in path.read_text(encoding="utf-8").splitlines():
       if not raw.strip():
           continue
       seq += 1
       event = json.loads(raw)
       ok = (
           event.get("seq") == seq
           and event.get("prev_event_hash") == prev
           and event.get("event_hash") == compute_event_hash(event)
           and event.get("event_id") == derive_event_id(seq, event.get("event_hash"))
       )
       print(seq, "OK" if ok else "BROKEN", event.get("event_type"), event.get("transaction_id"))
       if not ok:
           break
       prev = event["event_hash"]
       last_valid = seq
   print("last_valid_seq", last_valid)
   '@ | python -B -
   ```

4. If only a trailing partial/corrupt line is damaged, keep the preserved copy
   and truncate the journal to the last verified full line (ending with a
   newline). Do not delete or reorder valid lines. If an interior event is
   broken or the chain cannot be trusted, do not patch it manually: restore the
   maintenance history from an operator backup and verify the chain, or stop
   and escalate to the owner.

   The command below is read-only until the final `path.write_bytes(...)` line
   is uncommented after you have reviewed `last_valid_seq`/`valid_bytes` and
   confirmed the preserved copy exists (PowerShell here-string):

   ```powershell
   @'
   import json, pathlib, sys
   sys.path.insert(0, "tools/migration_index")
   from migration_index.history import compute_event_hash, derive_event_id

   path = pathlib.Path("tools/migration_index/maintenance_history/history.jsonl")
   raw = path.read_bytes()
   prev = "0" * 64
   valid_end = 0
   last_valid = 0
   seq = 0
   for line in raw.splitlines(keepends=True):
       if not line.strip():
           valid_end += len(line)
           continue
       seq += 1
       event = json.loads(line)
       ok = (
           event.get("seq") == seq
           and event.get("prev_event_hash") == prev
           and event.get("event_hash") == compute_event_hash(event)
           and event.get("event_id") == derive_event_id(seq, event.get("event_hash"))
       )
       if not ok:
           break
       prev = event["event_hash"]
       valid_end += len(line)
       last_valid = seq
   print("last_valid_seq", last_valid, "valid_bytes", valid_end, "total_bytes", len(raw))
   # Review the printed values and keep the preserved copy from step 1 first.
   # Then truncate only the trailing damaged bytes:
   # path.write_bytes(raw[:valid_end])
   '@ | python -B -
   ```

   Do not synthesize journal events from blobs or manifests. Transaction
   bundles under `maintenance_history/transactions/<TX_ID>/` (`plan.json`,
   `approval.json`, `diff.json`, `verification.json`) and manifests under
   `maintenance_history/manifests/` are the authoritative references for which
   paths/hashes and blobs belong to an incomplete or recovered transaction.

5. Restore missing/corrupt blobs from verified backups or transaction bundles.
   A blob file name is its SHA-256; verify the bytes before and after copying:

   ```powershell
   Get-FileHash tools\migration_index\maintenance_history\blobs\sha256\<SHA256> -Algorithm SHA256
   python -B -c "import hashlib,pathlib; p=pathlib.Path(r'tools/migration_index/maintenance_history/blobs/sha256/<SHA256>'); print(hashlib.sha256(p.read_bytes()).hexdigest())"
   ```

   The printed digest must equal `<SHA256>` (lowercase). Never store a blob
   whose content does not hash to its name. Extract a blob only to a temporary
   location for comparison/inspection (or let `recovery restore` read it from
   the verified blob store); never copy an unverified blob directly over an
   active migration. If the journal is repaired but an incomplete transaction
   still lacks `prepared` evidence, recover it from backup rather than
   fabricating event lines.

6. Re-run `history verify --json`, then `check --json`, then
   `recovery status --json`. Only when history verification is clean should
   incomplete-transaction recovery proceed as in section 4. If recovery was
   already completed and only the audit trail was restored from backup, verify
   that the active corpus matches the last recorded manifest before continuing.

## 9. Lock cleanup

The maintenance lock lives at `tools/migration_index/state/lock` (a JSON file
created with exclusive create; metadata includes transaction ID, plan ID, PID
and lock token) and blocks a second apply while held. A stale lock can remain
after a crash; prefer recovering the incomplete transaction first, which
adopts/releases the lock and removes staging through the normal recovery path.
A committed transaction that crashed before cleanup leaves a stale terminal
lock; the next `plan apply` may clean such a terminal lock automatically only
when history verification passes and no incomplete transaction exists.

Before removing a lock manually:

1. Verify no `migration_index` maintenance process is running (no parallel
   apply, rollback, or recovery restore).
2. Run `recovery status --json`; if an incomplete transaction is reported,
   recover it first (section 4) rather than deleting the lock out from under an
   unfinished transaction. A corrupt lock (`state` = `corrupt`) is refused by
   recovery; inspect and preserve a copy before removing it.
3. If a committed transaction crashed before cleanup and `recovery status`
   confirms no incomplete transaction (only `lock.state = stale_terminal` plus
   stale staging), remove only the stale lock:

   ```powershell
   # Inspect the lock file JSON and staging directory first.
   Get-Content tools\migration_index\state\lock
   Get-ChildItem tools\migration_index\state\staging -Recurse
   # Remove only after confirming no operator/process is running:
   Remove-Item tools\migration_index\state\lock -Force
   ```

Never remove the lock while another apply/recovery/rollback is active. After
cleanup, run `recovery status --json` and start a fresh, freshly verified plan;
do not reuse an approximate digest. Leftover staging directories for terminal
or unknown transactions may be removed only after confirming no incomplete
transaction references them and preserving any needed copies outside the
active migration root.

## 10. Disk and staging write failures

Writes are staged under `tools/migration_index/state/staging` and committed via
atomic per-file replacement; a failure during staging must leave active files
unchanged and no committed event.

1. Read the error and check `recovery status --json`.
2. Free disk space / fix permissions; ensure the repository and history/state
   volumes have room for full before/after blobs.
3. If the failure happened before active files changed, the transaction should
   be `aborted`; verify with `history verify --json` and `check --json`.
4. If the failure left an incomplete transaction (prepared/applied without a
   terminal event), follow section 4 exactly. Do not copy files out of
   `state/staging` into `sql/migrations`.
5. Leftover `.tmp` files in `state/` or `state/staging/` may be removed only
   after confirming no incomplete transaction and no active lock. Never delete
   blobs or journal lines to "clean up" a failed write.

## 11. Backups and database disaster recovery

- `maintenance_history` stores the append-only journal, content-addressed full
  before/after blobs for managed transactions, and hash-only initial snapshot
  manifests. It is an audit and rollback source for **file maintenance**, not
  a database backup and not a replacement for MariaDB backups.
- Back up `tools/migration_index/maintenance_history`, `state/plans`,
  `state/verifications`, and your database dumps separately, outside
  `sql/migrations` and outside excluded directories.
- If MariaDB already applied a migration or a manual SQL change failed
  partway, use the database backup/binlog recovery procedure; this tool will
  not undo SQL on a live database and must not be presented as doing so.
- The native runner has no automatic per-file SQL rollback; validate schema
  and data effects in a disposable MariaDB copy before owner-approved
  deployment.

## 12. Synthetic fixture-only commands (never the real repository)

[SYNTHETIC — fixture only] Create a disposable non-Git temp directory with the
marker file `.migration-index-fixture`, fixture migrations under
`<FIXTURE>/sql/migrations`, and `<FIXTURE>/tools/migration_index/config.toml`
containing `[safety] fixture_mode = true`. Example fixture verification
profile JSON (`fixture_profile.json`):

```json
{"kind": "fixture", "disposable": true}
```

Example crash-recovery walkthrough on a fixture (PowerShell; run from the
repository root with `<FIXTURE>` replaced by the temp directory path):

```powershell
# Build and inspect a fixture only.
python -B tools/migration_index/mi.py --repo-root <FIXTURE> --json build
python -B tools/migration_index/mi.py --repo-root <FIXTURE> --json check

# Crash injection is test-only. It raises SystemExit(90).
$env:MIGRATION_INDEX_CRASH_AT = "after_apply_before_commit"
python -B tools/migration_index/mi.py --repo-root <FIXTURE> --json plan apply <PLAN_ID> --approve-digest <PLAN_DIGEST> --actor owner
$env:MIGRATION_INDEX_CRASH_AT = $null

# Recovery and verification in the fixture.
python -B tools/migration_index/mi.py --repo-root <FIXTURE> --json recovery status
python -B tools/migration_index/mi.py --repo-root <FIXTURE> --json recovery restore <TX_ID>
python -B tools/migration_index/mi.py --repo-root <FIXTURE> --json history verify
python -B tools/migration_index/mi.py --repo-root <FIXTURE> --json check
```

POSIX shells use `MIGRATION_INDEX_CRASH_AT=after_apply_before_commit python -B ...`
for the crash line and `unset MIGRATION_INDEX_CRASH_AT` afterward. Fixture
verification must never be labeled MariaDB runtime evidence; non-fixture
configurations reject `fixture-synthetic` evidence and require disposable
MariaDB verification.
