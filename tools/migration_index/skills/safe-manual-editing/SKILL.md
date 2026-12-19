---
name: safe-manual-editing
description: Create lossless unified-diff manual edit or semantic-change plans for eligible active migrations with expected differences, verification and owner digest approval.
---

# Skill: Safe manual editing

Prepare and apply a lossless manual edit or declared semantic change through a
digest-bound plan. Never hand-edits active SQL. Docs:
[editing.md](../../../../docs/database/migration-index/editing.md),
[consolidation.md](../../../../docs/database/migration-index/consolidation.md).

## Safety gates

- Only canonical direct `sql/migrations` children; reject traversal, nested dirs,
  `old_migrations`, archive dirs, `*_db_updates.sql`, non-SQL, symlinks.
- Never edit applied/distributed/unknown or unattested files via this path;
  eligibility must be fresh and exact-hash eligible. Correct protected files with
  a new forward migration + owner flow (distinct semantic-change workflow, not
  pure consolidation; no auto baseline sealing).
- Lossless: preserve BOM, CRLF/LF, comments, attribution, unrelated bytes;
  strict exact-context unified diff only; no backup files in active migrations.
- Semantic change requires explicit expected-differences manifest; behavior-
  preserving edits expect empty differences. Never self-approve; no force flag.

## Workflow and commands

```sh
MI="python -B tools/migration_index/mi.py"
$MI check                                                       # expect 0
# Create unified diff patch from scratch copy (outside active root), strict context:
git diff --no-index -- <original> <candidate> > change.patch
$MI edit plan --file sql/migrations/<eligible_file>.sql \
  --patch change.patch --reason "Describe intent" \
  [--expected-differences expected-differences.json]
$MI plan show <plan_id>                                         # inspect diff/hashes/kind/digest
$MI plan verify <plan_id> --profile <profile.toml>              # expect 0
# Owner supplies exact plan_digest:
$MI plan apply <plan_id> --approve-digest <owner_exact_plan_digest> --actor <owner-label>
$MI check && $MI history verify && $MI recovery status
```

1. Confirm eligibility for the exact current SHA; if blocked, stop (forward
   correction path for protected migrations).
2. Generate strict-context patch touching only intended bytes/statements; verify
   comments/formatting/fixes unaffected.
3. Plan with clear reason and expected differences for semantic changes; review
   `plan show` output (kind `manual-edit`/`semantic-change`, action, hashes,
   patch, expected differences, digest).
4. Verify with disposable MariaDB evidence on real repo; fixture synthetic only
   in fixture repos (`runtime_verified: false`); handle exit `5` as unavailable.
5. Obtain owner exact digest approval; controlled apply; post-checks and
   deployment/native runner review. Rollback is a separate linked transaction.

## Expected exit codes

`0` success; `1` check/verification failure (including `check` on stale/missing
manifest); `2` invalid arg/patch; `3` stale/missing index/artifact required by a
query/plan command; `4` blocked; `5` verification infrastructure unavailable.

## Escalation

Protected/ineligible file, context mismatch/stale patch, unintended diffs,
undeclared semantic differences, pytest/fixture misuse in real checkout,
missing verification evidence, or need to edit an applied migration (do not).

## Human-readable catalogue

Consult the generated catalogue (`docs/database/migration-index/catalogue/README.md`)
and canonical index before changes. Refresh with `mi.py build` or `mi.py docs generate`
and check with `mi.py docs verify`; never hand-edit generated catalogue files or delete
unowned files. See [catalogue runbook](../../../../docs/database/migration-index/catalogue-runbook.md).
