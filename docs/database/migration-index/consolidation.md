# Consolidation workflow

Consolidation identifies active migration statements/files whose effects are
superseded, duplicated, or safely mergeable, and turns owner-approved candidates
into digest-bound, verified plans. It is **fail-closed**: every active migration
is protected by default, nothing changes without eligibility, verification and
the owner's exact plan-digest approval, and there is no force/bypass flag.

**Never trust totals from this document.** Candidate/override/finding counts
depend on the current active corpus and suppressions. Run `build` and
`consolidation audit`, or read the generated
`tools/migration_index/generated/consolidation_candidates.jsonl` and
`consolidation_report.json` for the actual corpus state.

## 1. Candidate taxonomy

Candidates are derived from operations, lineage, dependencies, findings and
eligibility. Every candidate carries `id` (`cand_<hex>`), `type`,
`classification`, `proof_status` (`proven | unresolved | blocked`), `status`
(`detected | proven | eligible | blocked | unresolved`), `database`, `table`,
`key_columns`, `key_values`, `columns`, `files`, `involved_operations`,
`lineage`, `original_sql`, `proposed_edit`, `source_spans`,
`dependency_edges`, `eligibility` (per-file assessment), `confidence`, `risks`,
`estimated_reduction` (`{files, statements}`), `required_verification`,
`recommendation`, `blockers`, `reason`.

Candidate types:

| Type | Meaning |
| :--- | :--- |
| `fully_superseded_file` | Every effective effect of a file is later superseded/rewritten with no remaining unique contribution (per proven lineage/dependencies). |
| `partially_superseded_file` | Some statements/assignments in a file are obsolete, while other statements/fixes remain necessary; pruning must preserve the remaining fixes. |
| `exact_duplicate` | A file/statement duplicates another with the same effect/evidence. |
| `same_value_rewrite` | A later write sets the same value again (review signal; not necessarily removable without checking guards/dependencies). |
| `merge_candidate` | Multiple eligible files/statements can be combined into a target while preserving native order/identity assumptions. |
| `correction_chain` | A later file corrects/supersedes an earlier value in a traceable chain; useful for review and semantic-change/consolidation planning. |
| `manual_review` | Evidence is incomplete/ambiguous (unresolved/partial/broad/triggers/dynamic SQL) and requires human review rather than an automated plan. |

`proof_status: "proven"` requires static exact/conditional evidence with no
blocking gaps; `unresolved` means coverage is incomplete; `blocked` means
eligibility/dependency/upgrade checks failed.

## 2. Eligibility (fail-closed)

Every active file is blocked unless the owner has added a fresh entry to
`tools/migration_index/eligibility.json` for that exact active path and exact
SHA-256 with:

- `status: "unreleased-confirmed"` (`applied`, `distributed` and `unknown` all
  block);
- non-empty `evidence` and `owner_attestation` (`actor`, `date` not in the
  future, `statement`);
- `supported_deployment_scope: "solo-gm-realm"` (the documented private realm
  scope);
- `upgrade_compatibility` with `checked: true`, `contains_id: false`,
  `starting_points` and an affirmative `placement_dependencies` proof such as
  `no supported starting point depends on original placement` (any
  unknown/unproven/pending wording fails);
- valid `assessed_at` (not in the future) and optional `expires` date not before
  today.

Missing manifest/entry or malformed manifest fails closed. Any byte change to
the file invalidates the SHA binding and requires re-review. There is no
force/override/skip flag or environment bypass. Full schema and reason codes are
in [deployment-safety.md](deployment-safety.md).

Consequences:

- Only unreleased, owner-confirmed files that are safe for every supported
  starting point can be removed/merged/edited by consolidation.
- Protected/applied/distributed/unknown files cannot be consolidated; the
  remediation for a wrong applied migration is a **new forward migration**
  (owner flow), not editing the old file. This is a distinct workflow from pure
  consolidation/semantic-change; no automatic baseline sealing is implemented.
- Never delete or edit the `migrations` ledger; old ledger IDs become warnings on
  existing databases once compiled out, while new consolidated IDs must run
  safely on already-migrated data and fresh dumps. Plan verification must cover
  the expected upgrade/starting-point behavior.

## 3. Plan strategies

`consolidation plan` saves a canonical plan under
`state/plans/<plan_id>.json` (see [data-model.md](data-model.md#plan-stateplansplan_idjson)).
Strategies:

| Strategy | When to use | Requirements |
| :--- | :--- | :--- |
| `prune` | Remove selected obsolete SET assignments or statements from an eligible file while retaining other fixes (`partially_superseded_file`). | Lossless removal of only selected assignments/statements; remaining statements preserve effects/order; per-file before/after hashes and unified patch recorded. |
| `remove-file` | Delete an eligible fully obsolete file (`fully_superseded_file`/duplicate). | File fully superseded on proven evidence; eligibility eligible; upgrade compatibility across supported starting points; plan records `action: "delete"` and exact before hash. |
| `combine` | Merge eligible sources into an existing/target file (`--target FILE`). | Target and sources eligible as required; native identity/order proof; dependencies preserved; resulting file uses native wrapper/stream naming; expected differences empty for pure consolidation. |
| `split` | Move part of a file into a new eligible file (`--new-id ID`). | New native ID/filename after newest in stream; order/dependency safety proven; both resulting files eligible and verified. |
| Batch (`--batch IDs...`) | Review multiple candidates as one bounded plan. | All listed candidates validated together; combined effects/dependencies and hashes recorded; approval is still bound to the single resulting plan digest. |

Plan properties:

- Required plan fields include `plan_kind` (`consolidation`), `plan_id`,
  `target_head`, `active_corpus_digest`, `config_fingerprint`,
  `schema_fingerprint`, `runner_fingerprint`, `candidate_ids`, `strategy`,
  `target`, `files` (each with `path`, `action` modify/delete/create,
  `before_sha256`, `after_sha256`, `patch`, `edits`), `affected_paths`,
  `before_hashes`/`after_hashes`, `intended_effects`, `expected_differences`,
  `eligibility_evidence`, `dependency_analysis`,
  `verification_requirements`/`verification_required`, `rollback_feasibility`,
  `owner_reason`, `approval_scope: "single-plan-bound"`, `plan_digest`,
  `created_by`.
- `expected_differences` is `[]` for pure consolidation (behavior-preserving
  changes). If a change intentionally alters resulting data, it is not pure
  consolidation; use the semantic-change path (for an eligible file) with an
  explicit expected-differences manifest (see [editing.md](editing.md)).
- Patches are `git diff --no-index`-compatible unified diffs generated by
  `editing.build_file_patch`; materialization enforces strict exact context and
  preserves BOM/line endings/comments/attribution/unrelated bytes.
- `plan_digest = sha256(canonical plan without "plan_digest")`. Any change to
  SQL bytes, eligibility, runner/config/schema or the plan changes the digest;
  an earlier approval no longer matches.

## 4. Approval and apply workflow

1. **Audit:** run `build` (if stale) and `consolidation audit` with optional
   filters (`--database`, `--table`, `--key`, `--file`, `--candidate-type`,
   `--output`). Review actual candidates; do not assume categories/counts.
2. **Inspect evidence:** `consolidation show CANDIDATE_ID`; read `source_spans`,
   `lineage`, `dependency_edges`, `risks`, `blockers`, `eligibility` and
   `required_verification`. Verify the cited SQL and evidence labels in the index
   directly. Unresolved/broad/trigger/dynamic-SQL gaps must be resolved or
   explicitly escalated; never infer safety from missing findings alone.
3. **Eligibility check:** confirm the per-file eligibility assessment is
   `eligible` for the current exact SHA-256. Only the owner can attest; agents
   must not fabricate attestations or mark files unreleased.
4. **Create plan:** `consolidation plan --candidate ... --strategy ...` (or
   `--batch ...`) with a concrete `--reason`; save under `state/plans/`.
   Review `plan show PLAN_ID` including diff and digest.
5. **Verify:** `plan verify PLAN_ID --profile PROFILE` (or `verify --profile
   PROFILE --plan PLAN_ID`). On the real repository, apply requires disposable
   MariaDB verification evidence (`kind: "mariadb-disposable"`) bound to the
   plan digest/config/active corpus/profile. Fixture verification (`kind:
   "fixture"`) is allowed only in a disposable fixture repo, is labeled
   `fixture-synthetic`/`runtime_verified: false`, and never satisfies real
   MariaDB runtime requirements. Infrastructure unavailable exits `5`.
   Mismatches/expected-difference violations fail verification (exit `1`).
6. **Owner approval:** the owner reviews the plan/diff and supplies the exact
   `plan_digest` as `--approve-digest`. No agent may approve its own
   destructive/active-SQL plan; the approval is single-plan-bound.
7. **Apply:** `plan apply PLAN_ID --approve-digest DIGEST --actor LABEL` runs
   the controlled transaction: exact digest match, fresh eligibility, clean
   affected-path hashes, no incomplete transaction, valid bound verification
   evidence, exclusive lock, staging, journal `prepared`/`applied`/`committed`
   (or `aborted` with preimage restoration), post-apply index regeneration and
   consistency checks. Failure/refusal exits `4` without leaving partial edits
   (or recovers per [history-and-rollback.md](history-and-rollback.md)).
8. **Post-checks and deployment review:** `check`, `history verify`,
   `recovery status`; record the transaction and review native runner/deployment
   implications (compiled list/ledger behavior, fresh vs existing realms) before
   deployment. The tool never executes SQL or changes ledger rows.

## 5. Examples from the contract and fixture tests (synthetic, no totals)

These scenarios describe fixture-tested shapes; identifiers, counts and output
are placeholders, not real-corpus data.

- **Fully obsolete eligible fixture file:** a synthetic unreleased file whose
  only writes are later overwritten by another fixture migration, with eligible
  owner attestations and no dependent reads, yields a `fully_superseded_file`
  candidate; `remove-file` plan deletes it with a recorded before hash, fixture
  verification compares static hashes/expected differences (empty), and applying
  with the exact digest records a transaction and rollback can restore it.
- **Partially superseded file retaining fixes:** a synthetic file with several
  `UPDATE` statements where one assignment is later superseded and the others
  are unique fixes yields a `partially_superseded_file` candidate; `prune`
  removes only selected assignment text while preserving the remaining
  statements and exact formatting, and the plan records the per-file patch.
- **Combining fixes into a target:** synthetic eligible files with a declared
  target file (`combine --target`) require native identity/order proof and
  preserved dependencies; the plan records create/modify actions and hashes, and
  pure consolidation expects no runtime data differences.
- **Protected/default-blocked file:** with the default empty eligibility
  manifest, every candidate is blocked with `missing_manifest_entry`; planning
  refuses (exit `4`). An expired or hash-mismatched attestation likewise blocks.
- **Manual-review candidate:** SQL using dynamic SQL, triggers or broad
  predicates yields unresolved/possible coverage gaps and either
  `manual_review`/`unresolved` candidates or explicit blockers rather than an
  auto-eligible consolidation plan.
- **Fixture verification vs real apply:** a fixture repo (`fixture_mode = true`
  with `.migration-index-fixture`) can run `kind = "fixture"` verification and
  apply only inside the fixture; the real checkout refuses fixture mode and
  requires disposable MariaDB evidence plus owner digest approval.

## 6. Failure modes and escalating

- Eligibility blocked or expired: stop; only owner review/re-attestation (new
  exact hash) can unblock.
- Verification unavailable (exit `5`), mismatches/check failure (exit `1`) or
  query/assets missing/stale (exit `3`): do not apply. Regenerate/verify or
  escalate.
- Overlap/dependency/unresolved coverage: do not prune/combine/delete based on
  absence of findings; create a manual-review plan or keep the migration.
- Protected/applied migration needs correction: do not try consolidation/force;
  plan a new forward migration with its own new ID and owner review. Correcting
  protected files is a distinct semantic-change/owner workflow and does not
  rewrite or seal the baseline automatically.
