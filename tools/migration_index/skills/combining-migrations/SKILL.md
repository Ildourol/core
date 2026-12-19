---
name: combining-migrations
description: Prepare and review safe combination of eligible migration fixes into a target file with native identity/order proof, dependency safety and owner approval gates.
---

# Skill: Combining migrations

Combine eligible fixes/migrations into a target file only through a digest-bound
plan with dependency/order proof, verification and owner approval. Docs:
[consolidation.md](../../../../docs/database/migration-index/consolidation.md),
[editing.md](../../../../docs/database/migration-index/editing.md),
[native-runner.md](../../../../docs/database/migration-index/native-runner.md).

## Safety gates

- Never inspect/list/open/execute `sql/old_migrations`; never edit active SQL by
  hand, touch ledger or execute runtime SQL.
- `combine` requires eligible source(s) and target (`unreleased-confirmed`,
  exact SHA attestation, `solo-gm-realm`, proven upgrade compatibility). Never
  fabricate attestations; default is blocked.
- Preserve native wrapper/stream identity/order and dependencies; lossless
  formatting (BOM/line endings/comments/attribution/unrelated bytes) via strict
  exact-context unified diff. Pure consolidation expects no data differences.
- No self-approval; real-repo apply needs disposable MariaDB verification
  evidence + owner exact plan digest. Fixture synthetic verification only in
  fixture repos (`runtime_verified: false`).

## Workflow and commands

```sh
MI="python -B tools/migration_index/mi.py"
$MI check                                                        # expect 0
$MI consolidation audit --candidate-type merge_candidate --json
$MI consolidation show <candidate_id>
$MI dependencies --migration <native_id>_<db> --json
$MI record/column ...                                            # verify affected records/columns
$MI coverage --json
# Plan creation (writes state/plans only) when authorized:
$MI consolidation plan --candidate <candidate_id> --strategy combine \
  --target sql/migrations/<target_file>.sql --reason "<reason>"
$MI plan show <plan_id>
$MI plan verify <plan_id> --profile <profile.toml>               # expect 0
# Owner reviews diff/digest; then owner-approved apply only:
$MI plan apply <plan_id> --approve-digest <owner_exact_plan_digest> --actor <owner-label>
$MI check && $MI history verify && $MI recovery status
```

1. Verify freshness/coverage and candidate eligibility/dependencies before
   planning.
2. Check combine proof: target/sources in same stream logically ordered; no
   intermediate migration depends on original placement; combined body preserves
   wrappers/guards/IDs/order and all fixes; no backup files in active root.
3. Review plan files/actions/hashes/patch/diff, `intended_effects`,
   `expected_differences` (empty for pure consolidation), verification
   requirements and rollback feasibility.
4. Verification: `plan verify` with disposable MariaDB profile on real repo
   (fixture only fixture repo; unavailable exits `5`).
5. Owner supplies exact digest; controlled operator applies; post-check index/
   history/recovery and deployment implications (compiled list/ledger/fresh dumps).

## Expected exit codes

`0` success; `1` check/verification failure; `2` invalid arg; `3` stale/missing
index/artifact required by a query/plan command; `4` blocked (eligibility/
approval/gate refusal); `5` verification unavailable.

## Escalation

Ineligible/blocked file, unresolved dependency/ordering/trigger/dynamic SQL/FK
risk, native order/identity unproven, unexplained runtime differences, missing
preimages/rollback concern, or protected-file correction (use new forward
migration instead).

## Human-readable catalogue

Consult the generated catalogue (`docs/database/migration-index/catalogue/README.md`)
and canonical index before changes. Refresh with `mi.py build` or `mi.py docs generate`
and check with `mi.py docs verify`; never hand-edit generated catalogue files or delete
unowned files. See [catalogue runbook](../../../../docs/database/migration-index/catalogue-runbook.md).
