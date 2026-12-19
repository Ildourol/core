# Owner runbook

Copyable commands for the maintainer/owner. Run from the repository root unless
noted. All examples use synthetic placeholders (`<...>`) unless explicitly
marked as real-corpus output; do not copy placeholder IDs, digests or fixture
attestations as real approvals. Expected exit codes come from the CLI contract:
`0` ok, `1` check/verification failure, `2` invalid arg/unknown ID, `3`
stale/missing index, `4` blocked/refusal, `5` verification infrastructure
unavailable.

Entry point used throughout:

```sh
MI="python -B tools/migration_index/mi.py"
```

## 0. Prerequisites

- Python 3.11+ (standard library only). Check: `python --version`.
- Optional **MariaDB setup** for real-repository verification/apply:
  - A local MariaDB server reachable only on `127.0.0.1`, `localhost` or
    `::1`; a `mariadb` client executable on `PATH` (or configured in profile).
  - A dedicated local user and password stored in an environment variable
    (never inline in the profile): e.g.
    `export MI_VERIFY_PASSWORD='...'` (POSIX) or
    `$env:MI_VERIFY_PASSWORD = '...'` (PowerShell).
  - Disposable verification creates/uses isolated databases with the enforced
    prefix `mi_verify_`, loads baseline schema/dumps, compares original vs
    candidate corpora, and drops/cleans only its disposable databases. Never
    point it at a production-like database name or remote host; profiles reject
    those before running.
  - Example synthetic profile (TOML; confirm exact field names against the
    verification profile loader if it differs):

    ```toml
    kind = "mariadb-disposable"
    disposable = true
    host = "127.0.0.1"
    port = 3306
    user = "mi_verify"
    password_env = "MI_VERIFY_PASSWORD"
    database_prefix = "mi_verify_"
    client = "mariadb"
    # baseline paths default to the configured schema dumps
    # runner_mode = "client-emulation"   # optional: "mangosd" | "client-emulation"
    ```

  - Preflight is fail-closed: non-local host, production-like DB name,
    `disposable != true`, missing credential env, missing client binary, or a
    non-MariaDB server fails before writing evidence. If infrastructure is
    unavailable the command exits `5` and writes no verified evidence.
- **Fixture verification** (for disposable tests only):
  - Create a temp directory outside the Git checkout, add marker file
    `.migration-index-fixture`, add `tools/migration_index/config.toml` with
    `[safety] fixture_mode = true`, and put only synthetic SQL under its
    `sql/migrations/`. `fixture_mode = true` is refused inside any Git
    checkout.
  - A fixture profile uses `kind = "fixture"` (and `fixture_mode = true` in
    that fixture repo). It performs only static hash/expected-difference checks
    and records `verification_kind: "fixture-synthetic"`,
    `runtime_verified: false`. It is never MariaDB evidence and cannot be used
    for real-repository apply.
- Independent backup: keep repository/Git and database backups before real
  maintenance. History captures exact preimages only for managed transaction
  paths, not the whole baseline corpus.

## Command read-only vs mutating quick reference

| Read-only (no file changes) | Mutating (only within managed/local areas) |
| :--- | :--- |
| `check`, `stats`, `list`, `table`, `record`, `column`, `explain`, `overrides`, `conflicts`, `dependencies`, `coverage` | `build` — writes `generated/` artifacts (and records initial hash-only snapshot in `maintenance_history/` if no journal exists); `build` never edits active SQL |
| `consolidation audit` (unless `--output PATH` is given), `consolidation show` | `consolidation audit --output PATH` — writes the chosen report file |
| `plan show`, `history list/show/diff/verify`, `recovery status` | `consolidation plan`, `edit plan`, `rollback plan` — write `state/plans/` |
| `plan verify`, `verify`, `rollback verify` — write only `state/verifications/` evidence (no active SQL) | `plan apply`, `rollback apply`, `recovery restore` — controlled transaction APIs: active file changes only with all gates/approval; journal/blobs/generated updates; never SQL/ledger edits |

## 1. Find all corrections to a creature (read-only)

Example synthetic target: `world.creature_template` key `entry=1`.

```sh
$MI check                                                        # expect 0 (if nonzero/1: build first)
$MI record --database world --table creature_template --key entry=1 --json
$MI column --database world --table creature_template --column name --json
$MI overrides --database world --json
$MI conflicts --severity high --json
```

Expected: exit `0` and JSON envelope with source spans, lineage entries,
overrides/final assignments (or empty results). `record` reports `result_status`
as `matched`, `no_indexed_match` or `incomplete_coverage` with
`coverage.gaps`; inspect it before concluding there are no correlations. If
`check` fails (exit `1` in the implemented CLI) or a query exits `3` (missing/
stale index/artifact): run `$MI build` (which also records the initial
hash-only history snapshot if no journal exists yet) then repeat. If `coverage`
shows unresolved/partial operations or broad selectors, results may be
incomplete—read `coverage`/`explain` before concluding there are no
corrections. Static differing values are review signals, not proof of a
gameplay bug.

## 2. Delete a fully obsolete eligible file (mutating after approval)

Synthetic fixture scenario; on the real repository every file is blocked until
the owner writes a valid `tools/migration_index/eligibility.json` entry with the
exact SHA-256 and review evidence.

```sh
$MI check                                                        # 0
$MI consolidation audit --candidate-type fully_superseded_file --json
$MI consolidation show <candidate_id>                            # inspect evidence/blockers/eligibility
$MI consolidation plan --candidate <candidate_id> --strategy remove-file \
  --reason "Obsolete: fully superseded; eligibility attested"   # 0 saves plan
$MI plan show <plan_id>                                          # review action: delete, hashes, diff, digest
$MI plan verify <plan_id> --profile <profile.toml>               # 0 verified; 1 mismatch; 5 unavailable
# Owner reviews and supplies the exact plan_digest shown by plan show:
$MI plan apply <plan_id> --approve-digest <owner_exact_plan_digest> --actor <owner-label>
$MI check && $MI history verify && $MI recovery status           # expect 0, 0, no incomplete tx
```

- Read-only: `consolidation audit/show`, `plan show`.
- Mutating: `consolidation plan` writes `state/plans/`; `plan verify` writes
  `state/verifications/`; `plan apply` edits active files/history/generated.
- Blocked/expired/missing eligibility or failed verification refuses with exit
  `4`/`1`; no force option. Deleting an applied migration is never allowed;
  check native runner/ledger/deployment implications before deployment.

## 3. Remove one obsolete statement/assignment retaining four fixes

Synthetic fixture scenario (a partially superseded file whose four other fixes
must remain).

```sh
$MI consolidation audit --candidate-type partially_superseded_file --json
$MI consolidation show <candidate_id>                            # proposed edit and retained statements
$MI consolidation plan --candidate <candidate_id> --strategy prune \
  --reason "Remove obsolete assignment only; keep four fixes"
$MI plan show <plan_id>                                          # verify diff removes only selected text/statement
$MI plan verify <plan_id> --profile <profile.toml>
$MI plan apply <plan_id> --approve-digest <owner_exact_plan_digest> --actor <owner-label>
$MI check                                                        # 0; confirm retained fixes still indexed
```

Lossless rules: BOM/line endings/comments/attribution/unrelated bytes remain;
only selected SET assignments or the obsolete statement/file are removed; patch
uses strict exact context. If the plan diff touches anything besides the
obsolete portion, do not approve—return to audit/manual edit.

## 4. Combine fixes into a target

Synthetic fixture scenario combining eligible fixes into `<target_file>`.

```sh
$MI consolidation audit --candidate-type merge_candidate --json
$MI consolidation show <candidate_id>
$MI consolidation plan --candidate <candidate_id> --strategy combine \
  --target sql/migrations/<target_file>.sql --reason "Combine eligible fixes into target"
$MI plan show <plan_id>                                          # check actions create/modify, hashes, order proof
$MI plan verify <plan_id> --profile <profile.toml>
$MI plan apply <plan_id> --approve-digest <owner_exact_plan_digest> --actor <owner-label>
$MI check && $MI history verify
```

Requirements: eligible source(s) and target, proven native identity/order and
dependency safety, expected differences empty for pure consolidation. Any
uncertain dependency/unresolved coverage blocks or requires manual review.

## 5. Intentionally edit a wrong value (semantic-change path)

Synthetic fixture scenario for an unreleased eligible file. For protected/
applied migrations, use scenario 6 instead; do not force-edit them.

1. Create a unified diff patch with strict exact context (for example from a
   scratch copy via `git diff --no-index`), and a semantic expected-differences
   manifest: a JSON list (or JSONL, or `{"expected_differences": [...]}`) of
   entries such as `{"database":"world","table":"<table>","key":{"<col>":<value>},
   "column":"<col>","value":<new scalar>,"kind":"row_value","side":"candidate",
   "rationale":"<why>"}` (`kind`: `row_value|row_only_original|
   row_only_candidate`; `expected` accepted as alias for `value`; unknown fields
   rejected). Full shape: [editing.md](editing.md#manual-edit-vs-semantic-change).
2. Plan, verify, owner-approve, apply:

```sh
$MI edit plan --file sql/migrations/<eligible_file>.sql \
  --patch <change.patch> --reason "Correct wrong value X to Y" \
  --expected-differences <expected-differences.json>
$MI plan show <plan_id>                                          # plan_kind semantic-change/manual-edit
$MI plan verify <plan_id> --profile <profile.toml>               # must match declared expected differences
$MI plan apply <plan_id> --approve-digest <owner_exact_plan_digest> --actor <owner-label>
$MI check && $MI history verify
```

Pure consolidation cannot declare expected differences; a semantic change
without a correct expected-differences manifest fails comparison or is refused
as unverified. Fixture verification validates static hashes/expected differences
only (`runtime_verified: false`); real apply needs disposable MariaDB evidence.

## 6. Protected migration forward correction

For any applied/distributed/unknown migration (or a file without valid
eligibility), never edit, rename or delete it, and never touch `migrations`
ledger rows:

1. Add a new active migration in the correct stream with a centrally allocated
   14-digit ID that sorts after prerequisites and affected immutable migrations
   for every supported upgrade path, using the native wrapper format observed
   in [native-runner.md](native-runner.md) (`DROP PROCEDURE` / `DELIMITER ??` /
   `CREATE PROCEDURE add_migration()` with guard/ledger registration /
   `CALL` / `DROP PROCEDURE`). Design repeatable effects where technically
   appropriate; distinguish ledger-skip stability from true body rerun safety,
   and where repeatability is unsafe (DDL implicit commit, destructive
   delete/reinsert) document why and test the once-only path and failure
   recovery. Do not use or inspect `sql/old_migrations`. This is a new forward
   migration change governed by repository commit/ownership rules, not pure
   consolidation.
2. Regenerate and check:

   ```sh
   $MI build                                                     # 0
   $MI check                                                     # 0
   $MI table --database <db> --table <table>                     # review new operation evidence
   $MI dependencies --migration <new_native_id>_<db>             # review overlaps/dependencies
   ```

3. Run required SQL/runtime/startup/in-game verification per
   `docs/turtle-port/verification.md` in a disposable environment; report actual
   observed results only.

Future forward correction of protected files is a **distinct semantic-change /
owner workflow**, not pure consolidation. It requires a new migration and owner
review/flow; no automatic baseline sealing or baseline rewrite is implemented.

## 7. Review a batch plan (read-only until owner approval)

```sh
$MI consolidation plan --batch <candidate_id_1> <candidate_id_2> \
  --strategy prune --reason "Batch review of independent prune candidates"
$MI plan show <plan_id>
```

Review `candidate_ids`, `files`/actions, `affected_paths`, `before_hashes`/
`after_hashes`, patches, `intended_effects`, `expected_differences`,
`eligibility_evidence`, `dependency_analysis`, `verification_requirements`,
`rollback_feasibility` and `plan_digest`. Then `plan verify` and owner exact
digest approval before `plan apply`. Any change to candidates/patches changes
the digest and invalidates prior approval. Do not partially apply by hand.

## 8. Check transaction history (read-only)

```sh
$MI history list
$MI history show <transaction_id> --json
$MI history diff <transaction_id> --json
$MI history verify                                                # 0 intact, 1 failure
```

`history verify` validates the hash chain, event hashes, sequence continuity
and blob references. If it fails, stop; do not hand-edit `history.jsonl`; restore
from independent backup and investigate.

## 9. Roll back the latest transaction

```sh
$MI recovery status                                               # read-only; no incomplete tx
$MI history list                                                  # identify latest committed TX
$MI rollback plan <transaction_id>                                # builds/saves rollback plan (linked rollback_of)
$MI plan show <rollback_plan_id>                                  # review exact before/after restoration
$MI rollback verify <rollback_plan_id> --profile <profile.toml>   # fresh bound evidence
$MI rollback apply <rollback_plan_id> --approve-digest <owner_exact_plan_digest> --actor <owner-label>
$MI check && $MI history verify && $MI recovery status
```

Expected: rollback plan kind `rollback`, new linked transaction, restores exact
before bytes, restores deleted files, deletes created-by-tx files only if
unchanged, appends `rolled_back`, rebuilds index; exit `4` if external edits or
other gates block. Rollback never executes SQL or changes ledger rows; SQL
already applied to a database is not undone. Recheck deployment/native runner
impact before deploying.

## 10. Handle an older conflicting rollback (blocked)

```sh
$MI rollback plan <older_transaction_id>
```

If a later transaction overlaps affected paths, migration IDs, tables/
dependencies or schema, expect a blocked conflict report (exit `4`/blocked
status) naming the conflict. Do not bypass or hand-edit. Either roll back the
later overlapping transactions first in LIFO order (each with its own plan,
verification, owner approval) or prepare a compensating forward plan/new
migration. Also blocks if current file hashes differ from the transaction's
after hashes (external edits) or deployed migration identities conflict.

## 11. Recover an interrupted apply

```sh
$MI recovery status                                               # read-only; lists incomplete tx/lock/staging
$MI recovery restore <transaction_id>                             # restores validated exact bytes; idempotent
$MI check && $MI history verify && $MI recovery status
```

`recovery restore` only recovers an incomplete transaction, refuses to overwrite
later external edits, records `recovered`, removes only transaction-created files
when appropriate, rebuilds index. Do not edit active files, staging or journal
manually. If it refuses due to external edits, stop and escalate with the
reported paths.

## 12. Generated catalogue and documentation checks

The human-readable catalogue under `docs/database/migration-index/catalogue/` is generated from the
canonical index, permanent ledger and state verification/plan metadata. Use it to browse migrations,
trace corrections/candidates and locate rollback evidence; see
[catalogue-runbook.md](catalogue-runbook.md).

```sh
$MI docs generate        # regenerate from current index/valid ledger (refuses stale/unowned)
$MI docs verify          # read-only freshness/ownership/hash/link check (exit 0/1)
$MI docs migration <id-or-path>
$MI docs category creatures
$MI docs history
```

`build`, approved apply/rollback and recovery hooks regenerate best-effort. If regeneration fails
after a committed transaction, the CLI reports `stale_docs` with the safe `mi.py docs generate`
remediation and never rolls back committed history. Never hand-edit generated files or place
unowned files in `catalogue/`; manual guides in the parent directory are preserved.

## 13. Troubleshooting

| Symptom | Likely cause | Safe action |
| :--- | :--- | :--- |
| Exit `1` from `check` or exit `3` from a query/plan command: stale/missing/malformed index/artifact | Active SQL/config/corpus changed without rebuild or generated index absent | Run `$MI build` (exit `0`; also records hash-only initial snapshot when journal absent), then `$MI check` (expect `0`); never hand-edit `generated/`. |
| `missing baseline`/schema catalog diagnostic | `sql/characters.sql`, `sql/logon.sql`, `sql/logs.sql` or world `sql/turtle/world_full_*.7z` absent/unreadable or `tar` cannot extract | Not fatal; exact key evidence may be reduced. Verify the baseline path/extraction tool; do not invent keys or treat missing baseline as proof. |
| Protected history / broken journal: `history verify` fails (exit `1`) | Journal chain, event hash, sequence or blob reference tampered/corrupt | Stop; do not edit journal/blobs. Restore from independent backup, then rerun `history verify`; escalate. |
| Parser uncertainty (`unresolved`/`partial`, `trigger_possible`, dynamic SQL, broad selectors) | Construct outside static parser/lineage model or truncated expansion (`rows_truncated`, `truncated`) | Inspect `coverage`, `explain --operation ID`, raw source span. Raise expansion limits in config if appropriate and rebuild, or treat as incomplete/manual-review; never assume absence of writes. |
| Failed comparison/verification (exit `1`) | Observed schema/data differences not in expected-differences manifest, or mismatches in verification evidence | Review `mismatches` and evidence in `state/verifications/<plan_digest>.json`; fix plan/expected differences or abandon. Do not apply. |
| Verification unavailable (exit `5`) | No local MariaDB server/client, profile preflight rejection, credentials env missing | Fix local disposable MariaDB/profile prerequisites; fixture verification is allowed only in a fixture repo and is not runtime evidence. Do not treat unavailable as verified. |
| Apply/rollback blocked (exit `4`) | Digest mismatch, stale eligibility/hash, incomplete transaction, missing/invalid evidence, external edits, older rollback conflict, recovery refusal | Read the reported blockers; refresh index/verification/eligibility through owner review; handle incomplete tx with `recovery`; never bypass or hand-edit. |
| Query returns no rows, but you suspect writes exist | No proven record match, unresolved/partial SQL, broad selector, or truncated expansion | Check `coverage`, `stats`, `explain`, and source line spans; distinguish "no match" from incomplete coverage. |
| `fixture_mode` rejected | Attempted inside a Git checkout or without `.migration-index-fixture` | Fixture mode is for disposable temp repos only; never enable in real checkout. |
