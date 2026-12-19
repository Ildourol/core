# Manual editing, semantic changes and batch plans

The tooling can prepare lossless patches for active migration files, but it
never edits active SQL directly: every change is materialized from a saved,
digest-bound plan after verification and the owner's exact digest approval.
Scope protection and eligibility are enforced fail-closed.

## 1. Lossless patch and format rules

`editing.py` and `consolidation.build_edit_plan` enforce:

- **Byte-exact preservation:** BOM presence, CRLF/LF line endings, comments,
  attribution and all unrelated bytes are preserved. Edits change only the
  selected text/statements/files.
- **Unified diff format:** `editing.build_file_patch(path, before, after)`
  produces a `git diff --no-index`-compatible unified diff. `apply_unified_patch`
  applies patch text with **strict exact context only** (no fuzzy matching, no
  whitespace-insensitive matching).
- **Scoped removal:** `editing.prune_assignment_text(sql_bytes, operation_source,
  assignment_ordinals)` removes only selected `SET` assignments; deleting a
  whole obsolete statement or file removes only that span/file. Removing one
  assignment from a multi-assignment `UPDATE` must leave the others syntactically
  and semantically intact (including commas, clauses and wrapper/guard/ledger
  structure).
- **Plan validation:** `editing.validate_plan_files` checks scope, symlinks and
  before hashes before materialization; `materialize_plan` computes target bytes
  from the recorded patch/edits and verifies after hashes. A mismatch blocks.
- **No backup files in active migrations:** staging files live under
  `tools/migration_index/state/staging`; never place `.bak`, backup copies or
  historical files inside `sql/migrations` (the native CMake glob and runner
  would see direct `*.sql` files there; nonmatching files would still be noise).

## 2. Scope and symlink protection

Active migration paths must be canonical direct children of the configured
active root (`validate_active_relpath`):

- Only `sql/migrations/<filename>.sql` direct children are accepted.
- Rejected: absolute paths, drive-letter paths, `..`/`.`/empty segments,
  backslash traversal to non-canonical paths, nested directories, any path
  component named `old_migrations`/`migrations_old`/`archive`/`archives`,
  `*_db_updates.sql` generated merge files, non-`.sql` files.
- Symlinks anywhere from the repository root through the target path are
  rejected (`assert_no_symlink_components`); discovery also rejects symlink
  entries without opening targets.
- The tool never scans, reads, lists or edits `sql/old_migrations`, baseline
  dumps or module SQL.
- No command modifies the native `migrations` ledger or executes SQL against a
  database (except the opt-in disposable verification harness).

## 3. Manual edit plan

Command:

```sh
python -B tools/migration_index/mi.py edit plan \
  --file sql/migrations/<active_file>.sql \
  --patch <path/to/change.patch> \
  --reason "Explain the intended change" \
  [--expected-differences <manifest.json>]
```

- `--patch` is a unified diff (for example produced by `git diff --no-index` or
  from a proposed edit in a candidate). It must apply exactly to the current
  file bytes; stale/mismatched context is refused.
- The plan is saved under `state/plans/<plan_id>.json` with `plan_kind:
  "manual-edit"` (or `"semantic-change"` when an expected-differences manifest
  is provided / semantic intent is declared; see below), the before/after
  hashes, patch, edits, affected paths, eligibility evidence and
  `owner_reason`.
- The optional `--expected-differences` manifest is accepted in addition to the
  base CLI example (recorded deviation in
  [ADR 0001](decisions/0001-migration-index.md)) because semantic manual
  corrections must declare expected differences for verification.

### Manual edit vs semantic change

- **Behavior-preserving manual edit** (format/comment-only or provably
  equivalent refactor): expected differences are empty. Verification must show
  no schema/data difference for the affected comparison.
- **Semantic change** (intentionally changing a value/behavior): you must supply
  an explicit expected-differences manifest describing the intended difference.
  The manifest is a JSON list (or JSONL list, or `{"expected_differences":
  [...]}` wrapper) whose entries have the canonical shape:

  ```json
  {
    "database": "world",
    "table": "example_table",
    "key": {"entry": 1},
    "column": "name",
    "value": "NEW_SYNTHETIC_VALUE",
    "kind": "row_value",
    "side": "candidate",
    "rationale": "Synthetic example of an intended correction"
  }
  ```

  `kind` is one of `row_value` (default), `row_only_original`,
  `row_only_candidate`; `side` is `original` or `candidate` (default);
  `expected` is accepted as an alias for `value`; unknown fields are rejected.
  Verification compares observed differences against the manifest and records
  mismatches; an undeclared observed difference fails comparison, and
  missing/invalid expected-differences blocks meaningful semantic verification.
  A semantic change must not be described as a pure consolidation.
- **Eligibility still applies:** a plan may only affect active files that pass
  fresh eligibility (unreleased-confirmed, exact SHA-256 attestation, supported
  scope `solo-gm-realm`, proven upgrade compatibility; see
  [deployment-safety.md](deployment-safety.md)). Applied, distributed or
  unknown files are protected: do not edit them through this path. Correct a
  protected/applied migration with a **new forward migration** (new 14-digit ID,
  native wrapper, owner review), which is a distinct semantic-change/forward
  correction workflow. No automatic baseline sealing/replacement is implemented.

## 4. Verification, approval and apply

1. `plan show PLAN_ID` — inspect diff, before/after hashes, expected differences
   and `plan_digest`.
2. `plan verify PLAN_ID --profile PROFILE` — on the real repository requires
   disposable MariaDB evidence (`kind: "mariadb-disposable"`) bound to the plan
   digest/config/active corpus/profile; fixture verification is only allowed in
   a disposable fixture repo (`fixture_mode = true` with
   `.migration-index-fixture`), is labeled `fixture-synthetic` with
   `runtime_verified: false`, and never counts as MariaDB runtime evidence.
   Unavailable infrastructure exits `5`.
3. Owner supplies exact `plan_digest` approval. No agent may approve its own
   destructive or active-SQL plan.
4. `plan apply PLAN_ID --approve-digest DIGEST --actor LABEL` — controlled
   transaction with fresh eligibility, clean affected hashes, no incomplete
   transaction, valid bound evidence, exclusive lock, staging, journal events and
   post-apply index consistency. Failures restore exact preimages or require
   `recovery restore` (see [history-and-rollback.md](history-and-rollback.md)).
5. Post-check: `check`, `history verify`, `recovery status`, and review
   deployment implications (native runner compiled list/ledger, fresh dumps).

## 5. Batch plan rules

- `consolidation plan --batch ID1 ID2 ...` combines candidate changes into one
  bounded plan; `candidate_ids` lists all included candidates.
- All candidates must be individually validated and non-conflicting; per-file
  before/after hashes, patches/edits and aggregate `affected_paths` are recorded.
- A batch is still approved by one exact `plan_digest` with
  `approval_scope: "single-plan-bound"`; adding/removing a candidate or editing
  any patch changes the digest and invalidates prior approval.
- Verification covers the aggregate result; expected differences are empty for
  pure consolidation batches, or explicitly declared for semantic changes.
- If any batch item is blocked/unresolved or has unknown eligibility, the plan
  must fail closed or exclude the item; never partially apply a batch by hand.
  Apply is atomic at the transaction level; crash recovery restores exact
  preimages for the whole transaction.

## 6. Safety checklist

- [ ] Index is fresh (`check` exit `0`).
- [ ] Only direct active `sql/migrations` children are touched; no symlinks;
      `old_migrations`, baseline dumps, module SQL and ledger untouched.
- [ ] Eligibility for every affected file is current and exact-hash bound;
      owner attestations are real (never invented by an agent).
- [ ] Patch applies with strict exact context; formatting/BOM/line endings and
      unrelated statements/fixes preserved.
- [ ] Expected differences declared and verified for semantic changes; empty
      for pure consolidation.
- [ ] Bound verification evidence exists for the same plan/config/corpus
      (MariaDB disposable for real repo apply).
- [ ] Owner reviewed the diff and supplied the exact `plan_digest`; no
      self-approval, no force flag.
- [ ] Post-apply `check`/`history verify`/`recovery status` pass and deployment
      impact is reviewed.
