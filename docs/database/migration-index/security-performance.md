# Migration index security and performance review

Review date: 2026-12-19
Scope: `tools/migration_index` (all modules under `tools/migration_index/migration_index/`, CLI, schemas, tests) against the active-migration index, consolidation, verification, transaction, history and rollback contracts in `INTERFACES.md` and ADR 0001.
Reviewer: A15 (security and performance review). This document records observed behaviour and concrete defects; it does not modify SQL, migrations, schema files or other agents' modules.

## 1. Threat model and trust boundaries

The tool is an offline, standard-library-only maintainer utility that reads active migration SQL and writes derived artifacts plus maintenance state.

- **Inside the trust boundary:** the local maintainer operating the CLI, local repository configuration (`tools/migration_index/config.toml` and explicit `--config`/`--profile` files), the local Git checkout, and the local history/state directories. Profiles and config are *trusted operator input*: they can name local executables (`client`, `dump_client`, `runner_command`), baseline files and state directories. They are therefore not an unauthenticated remote input surface.
- **Untrusted-by-design inputs:** SQL text in active migration files (parsed, never executed by static commands), plan/patch artifacts that may be generated from candidate data, JSON/JSONL artifacts that may be corrupted or edited, eligibility/suppression manifests, and any candidate data derived from SQL. These must be validated defensively; corrupted or hostile content must fail closed rather than being executed or silently accepted.
- **Explicitly excluded data:** direct `old_migrations`/`migrations_old`/`archive`/`archives` subtrees, nested directories under the active root, symlinks, `*_db_updates.sql` merge files, baseline dumps as index inputs, and baseline row data. Baseline DDL only is extracted into `schema_catalog.json`.
- **Out of scope / not provided:** authentication or signing of approval digests, protection against a privileged attacker who can rewrite all local state (journal, blobs, manifests and evidence), network services, concurrent-writer locking beyond the exclusive lock file, and MariaDB runtime availability (not installed on the review host).

## 2. SQL execution isolation

Observed controls:

- No module contains `shell=True`, `os.system`, `os.popen`, `eval`, `exec`, `pickle`, socket, `urllib` or HTTP code. Searches across `migration_index/*.py` return only the documentation line in `verification.py:12` stating that `shell=True` is never used.
- Static parsing/index paths treat migration SQL as text only. `storage.build_index`, `storage.check_index`, parser, schema, lineage, dependency, conflict and consolidation paths spawn no process and make no network calls for a fixture corpus (verified by tripwire test `test_static_pipeline_never_spawns_process_or_network`).
- The only subprocess users are:
  - `schema.py:1224-1273` (`tar -tf` / `tar -xOf` on the world schema archive; `shell` is not enabled; `stdin`/`stdout` pipes only; `-xOf` streams to stdout, no files extracted).
  - `consolidation.py:230` (`git rev-parse HEAD`, fixed argv, `timeout=15`, `shell` not enabled, only when `repo_root/.git` exists).
  - `verification.py:160-165, 838-916, 1228-1306, 2820-2903` (MariaDB client, tar stream, mangosd runner) using argument lists and explicit `shell=False`. SQL is passed as a single `-e` argument or stdin, never interpolated into a shell command.
- `verification.run_client` requires a MariaDB-disposable profile to have a non-empty credential from the named environment variable before running (`verification.py:859-865`), passes credentials only via the child `MYSQL_PWD` environment (`verification.py:818-827`), scrubs inherited `MYSQL_PWD`/`MARIADB_PWD`, and never puts the password in argv.
- `verification._query_version` requires `SELECT VERSION()` output to contain `mariadb`; non-MariaDB servers are refused with exit code 4 (`verification.py:919-946`). `_server_environment` repeats the check (`verification.py:3201-3226`).
- Verification database names must start with `mi_verify_`, be safe identifiers and not be production-like (`verification.py:569-628`); all created/dropped databases are validated before each command.

Residual/hardening observations:

- `verification._apply_side_mangosd` writes the DB password into a temporary `mangosd.conf` and attempts `chmod 0600` (`verification.py:2798-2817, 2855-2861`). The temp directory and `finally` unlink reduce exposure, but on Windows `chmod` does not restrict ACLs; a privileged local user could read the temp file while the runner is active. Prefer environment/config indirection if the runner supports it.
- `verification._resolve_executable` (`verification.py:650-661`) and `_resolve_input_path` (`verification.py:643-647`) accept absolute or repo-relative paths from the trusted profile. Treat profiles as trusted; do not accept untrusted profile files from other users.
- Static schema baseline extraction runs `tar` without a `--` option terminator and passes an archive member name chosen from the listing (`schema.py:1250-1273`). A crafted archive with an option-like SQL member name could be parsed as a tar option by GNU tar even without a shell. Add `--` before the archive/member and reject member names beginning with `-`. The same `--` hardening applies to `verification.py:1233, 1245`.
- Crash injection is deliberately read from the environment (`MIGRATION_INDEX_CRASH_AT`, `transaction.py:240-242`). This is a test hook, not a bypass, but an accidental environment value can abort an apply at a crash point.

## 3. Secret handling

- Passwords are never accepted inline in profiles: `_find_inline_password_keys` rejects inline password/secret fields, printing only field names, not values (`verification.py:283-299, 433-441`). Environment variable names must match `_ENV_NAME` (`verification.py:1051-1058`).
- Client/runner diagnostics pass through `_sanitize_output`/`_redact_message` (`verification.py:750-773`), which replaces the exact secret value and masks `password=`, `MYSQL_PWD=`, `MARIADB_PWD=` patterns. `_validate_evidence_shape` defensively rejects canonical evidence containing `MYSQL_PWD=`/`MARIADB_PWD=` (`verification.py:3017-3023`).
- Evidence stores only profile fingerprints, environment names/metadata and hashes, not the password (`verification.py:738-741, 3111-3161`).
- Tests verify secret scrubbing in client errors (`test_verification_client_uses_arg_lists_and_scrubs_secret`) and preflight messages (`test_preflight_refuses_unsafe_profiles_and_non_mariadb_server`). The existing adversarial suite also checks CLI/evidence outputs.
- Residual: redaction relies on the exact secret from the current profile's `password_env`; if a user pastes another secret into a non-password field of a profile/baseline file, or the secret is already encoded/truncated in client output, exact-value replacement may miss it. `_sanitize_output` limits diagnostic text to 500 characters, which helps.

## 4. Filesystem and path safety

- `util.validate_active_relpath` rejects empty, absolute/drive paths, traversal, excluded directory names in any position (case-insensitive), nested directories, non-`.sql`, and `*_db_updates.sql` merge files (`util.py:78-102`). `assert_no_symlink_components` rejects symlink components from `repo_root` to the target (`util.py:113-128`).
- `discovery.discover` uses `os.scandir` only on the active root, checks `entry.is_symlink()` before any open, never descends into directories (including `old_migrations`/archive), ignores merge files, and reports symlinks/ineligible files without opening targets (`discovery.py:69-216`). Test `test_excluded_dirs_never_opened_and_merge_file_ignored` hooks opens/scandir and confirms excluded canaries, symlink targets and merge files are not opened during discovery, build and check.
- `parser.parse_migration` re-validates the active relpath, requires the resolved parent to equal the active root, checks symlink components and rejects a descriptor whose `path` points at a canary outside the active root without reading it (`parser.py:5109-5157`; test `test_parser_and_validators_reject_escaped_or_symlink_paths`).
- `editing.validate_plan_files`/`materialize_plan` reject traversal, excluded, absolute and merge paths, detect case-insensitive duplicate plan paths, verify symlink components and apply strict exact-context unified patches whose `---`/`+++`/`diff --git` headers must match the target path (`editing.py:187-354, 474-758`; tests `test_untrusted_plan_patch_and_id_paths_rejected`).
- `transaction.validate_plan_active_path`, `_read_active_file`, `_write_active_file`, `_delete_active_file` validate active paths and reject symlinks before any read/write/delete (`transaction.py:173-216, 572-577`). Active-file writes use atomic temp-file replace (plus fsync) inside the active root.
- `consolidation._safe_active_target` similarly rejects symlink components and uses `validate_active_relpath` (`consolidation.py:204-222`). `rollback._generate_patch` and rollback planning go through transaction path validators.
- Plan, transaction, blob and manifest identifiers are pattern/hex validated before path construction: `_PLAN_ID_RE`, `_TX_ID_RE`, `History.transaction_dir`, `blob_path`, `manifest_path` (`transaction.py:73-76, 367-399`; `history.py:323-336`; `editing.py:474-505`; `consolidation.py:2803-2830`). Tests cover traversal plan IDs and history IDs/blobs.
- `cli._validate_output_path` refuses `--output` inside the active migrations directory or excluded directory names after resolving the path (`cli.py:1300-1319`; test covers active/old_migrations refusal and reported output path).
- Baseline extraction retains only `CREATE TABLE` DDL blocks and discards `INSERT` blocks without accumulating row data (`schema.py:1099-1194, 1197-1326`; test `test_baseline_rows_not_indexed_and_excluded_baseline_paths_refused` confirms a row sentinel never appears in `schema_catalog.json`).
- Baseline/config input paths in verification reject paths with `old_migrations`/`migrations_old` components (`verification.py:636-641, 668-706, 714-735`), and the test confirms `baseline_scope_rejected`/`config_input_scope_rejected` with exit code 4.

### Path/scope defects and gaps

1. **Config path fields are not validated (`migration_index/config.py:135-184`, `Config.__post_init__` at `54-69`).** `load_config` copies `paths.*`, `schema.baseline_schema_files` and `world_schema_archive_glob` without rejecting absolute paths, `..` traversal, or excluded directory names. A local config could set `migrations_rel = "sql/old_migrations"` (discovery would scan direct children of that root and read excluded files before downstream validation rejects their relpaths) or point `state_rel`/`generated_rel` outside the repo. Config is operator-trusted, but validating these fields in `Config` (relative only, inside repo, no excluded parts) would enforce the "old_migrations never opened" invariant regardless of config edits. *Suggested fix:* validate/resolve all path fields in `load_config`/`Config.__post_init__`.
2. **Fixture-mode Git check is root-only (`migration_index/config.py:60-69`).** `_validate_fixture_mode` checks only `repo_root/.git`. A fixture directory created inside an existing Git worktree subdirectory (with its own `.migration-index-fixture` marker and no local `.git`) passes fixture mode. *Suggested fix:* walk ancestors for `.git` (or require an explicit non-repo temp root outside any Git work tree) in addition to the marker.
3. **Rollback journal transaction ID path (`migration_index/rollback.py:80-88`).** `_load_tx_plan_artifact` builds `history_dir/transactions/<tx_id>/plan.json` directly from `tx_id` supplied by journal-derived conflicts/rollback data without re-validating `_TX_ID_RE` or calling `History.transaction_dir`; `History.verify` does not validate the character set of `transaction_id` on journal events (`history.py:568-697`). A forged local journal event could cause a read outside the transactions directory (no write). *Suggested fix:* route through `History.transaction_dir`/`_TX_ID_RE` and validate `transaction_id` shape in `History.verify`.
4. **Plan-controlled `migrations_rel` in editing (`migration_index/editing.py:458-460, 678-758`).** `materialize_plan` validates paths against `plan.get("migrations_rel")` instead of the configured `cfg.migrations_rel`. Current callers pass a `read_current` callback that independently validates against `cfg`, so no escape was observed through verification/transaction, but direct callers passing a filesystem callback could be redirected. *Suggested fix:* require `migrations_rel` to be absent or equal `cfg.migrations_rel` in the plan/validator.
5. **Verification baseline/config input paths may escape the repository (`migration_index/verification.py:643-647, 668-735`).** Only excluded directory-name components are rejected; absolute paths outside the repo and symlinked inputs are accepted. Profiles are trusted operator input, so this is a hardening gap rather than a remote boundary failure. *Suggested fix:* require resolved inputs to be within `cfg.repo_root` and reject symlink components (as schema extraction already does for `is_within`/symlink checks).

## 5. Approval, eligibility and history integrity

Implemented controls observed:

- Eligibility is fail-closed: missing/malformed/symlink manifests or entries, non-`unreleased-confirmed` status, hash mismatch, unsupported scope, missing/future attestation, unproven placement compatibility, invalid/future `assessed_at`, expired `expires`, and duplicate/case-colliding/excluded paths all block (`eligibility.py:157-356, 380-576`; tested in `test_adversarial.py` and extended path tests here). No force/override/bypass parameter exists in `eligibility.py` or the CLI parser; `test_no_force_cli_flags_and_actor_or_digest_bypass_blocked` enumerates all parser options and asserts none expose force/bypass/override/skip-verification/yes.
- `apply_plan`/`apply_rollback` require exact equality between `approve_digest` and the plan's recomputed canonical digest (`transaction.py:1182-1196`; validation at `transaction.py:411-568`). Plan artifacts are re-read under the exclusive lock and the digest is rechecked before mutation (`transaction.py:1263-1283`). Wrong digests and obvious automated/system/agent/bypass actor labels are rejected before any file mutation (exit 4).
- Plan digest binds canonical plan payload (including file list, before/after hashes, expected differences, config/schema/runner fingerprints). Config fingerprint mismatch and schema catalog hash mismatch are rejected (`transaction.py:458-479`). Current corpus digest must match the plan's `active_corpus_digest` before apply (`transaction.py:1326-1341`), and file before-hashes must match current bytes (`transaction.py:1343-1393`).
- Verification evidence is keyed by plan digest and validated for schema shape, plan/config/corpus binding, kind/runtime flags and empty `mismatches` (`verification.py:2963-3069`; `transaction.py:608-703`). Fixture-synthetic evidence is accepted only when `cfg.fixture_mode` is true and still labels `runtime_verified=false` (`transaction.py:643-663`; `verification.py:3045-3088`).
- Recovery (`transaction.recovery_status`/`recovery_restore`) refuses non-incomplete/committed transactions, ambiguous multiple incomplete transactions, corrupt locks, missing/corrupt preimage blobs and external edits that match neither before nor after hashes (`transaction.py:1946-2549`). Rollback rechecks original transaction state, blob integrity, later-transaction conflicts, external edits and eligibility before creating/applying a linked rollback plan (`rollback.py:393-782, 785-850`).
- History journal is append-only JSONL with per-event SHA-256 hash chain, sequence continuity and event-id derivation; manifests and blobs are content-addressed and rehashed; `verify` reports malformed JSON, sequence/hash mismatch, missing manifests, digest mismatches, missing/corrupt blobs, invalid transitions and protocol errors (`history.py:106-114, 513-1080`). Corrupt journal, blob and plan artifact tests pass (`test_verification_evidence_corpus_plan_and_blob_binding`, `test_corrupt_plan_artifact_and_tampered_digest_detected`).

### Confirmed approval/eligibility defects

1. **D1 — Eligibility gate can be redirected by plan-supplied `eligibility_paths` (High).**
   - Evidence: `transaction.py:779-796` `_default_eligibility_pairs` prefers a non-empty `plan["eligibility_paths"]` list over the plan's actual `files`, and `_assess_eligibility` (`transaction.py:799-831`) simply passes those pairs to `eligibility.assess_paths`. `validate_plan_structure` (`transaction.py:411-568`) neither requires nor validates `eligibility_paths`, nor checks that its paths/hashes cover the actual plan files.
   - Demonstrations: `probe_defects.py` (temp fixtures) built a plan targeting ineligible migration B (not in eligibility manifest) plus `eligibility_paths` naming eligible migration A; fixture verification returned `ok=True`, and `transaction.apply_plan` returned `ok=True,status=committed` and mutated B. Reproduced as expected-failure test `test_eligibility_gate_must_assess_plan_files_not_plan_supplied_paths`.
   - Impact: an ineligible (e.g., applied/distributed/unknown, unattested, expired) migration can be modified through a plan carrying an unrelated eligible decoy. Owner digest approval is still required, but the declared fail-closed eligibility gate is bypassed and the decoy can be hidden in plan metadata.
   - Suggested fix: derive eligibility pairs exclusively from `plan["files"]` and reject/ignore plan-supplied `eligibility_paths`; if rollback needs explicit hashes (original before-hash vs current file before-hash), validate every explicit pair against the plan's affected paths and expected hashes, require exact set equality, and fail closed when any plan file is absent from assessed pairs.
2. **D2 — Apply accepts verification evidence with `static_vs_runtime_mismatches` (Medium).**
   - Evidence: `transaction.validate_verification_evidence` (`transaction.py:608-703`) checks `verification_kind`, `runtime_verified`, `verified`, config/corpus digests, `mismatches` and field types, but never checks `static_vs_runtime_mismatches` or `observed_differences`, and never recomputes `verification_digest` or calls `verification.verification_is_valid_for` (`verification.py:3045-3108`, which explicitly rejects non-empty `static_vs_runtime_mismatches`). Also `_load_verification_evidence` (`transaction.py:581-605`) falls back to raw `read_json` if the verification module/loader import fails, skipping `_validate_evidence_shape` entirely (fail-open).
   - Demonstration: probe/test `test_apply_rejects_evidence_with_static_runtime_mismatches` modified sealed fixture evidence to add `static_vs_runtime_mismatches=[] -> [{"kind":"probe_static_mismatch"}]` and recomputed the unkeyed `verification_digest`; `apply_plan` returned `ok=True,status=committed`.
   - Impact: evidence that records static-vs-runtime discrepancies can be accepted; the validator relies on producer invariants instead of rejecting contradictory evidence itself. The fallback path weakens tamper checks further if verification imports fail.
   - Suggested fix: call `verification.verification_is_valid_for(evidence, plan, cfg)` from transaction validation (or duplicate its checks), require empty `static_vs_runtime_mismatches` (and appropriate `observed_differences` checks) and shape/digest recomputation, and replace the fallback raw-JSON read with a fail-closed error.

### History tamper-evidence limits

The journal hashes (`event_hash`, `prev_event_hash`), evidence `verification_digest`, plan digests and blob SHA-256 are unkeyed local hashes. They detect accidental corruption and naive modifications, but not a privileged attacker who can rewrite journal entries, recompute the chain, replace blobs/manifests/evidence and update state consistently. There is no signature/HMAC, no external timestamping/append-only OS protection, and no trusted witness. Approval/actor labels are self-declared strings (CLI requires an explicit `--actor`, but module APIs default to `"owner"` and any caller can compute a plan digest). Treat these as procedural/audit controls, not cryptographic authorization against a local administrator or a malicious process running as the same user.

## 6. Denial-of-service, resource bounds and measured performance

Designed bounds exist for parser expansion (`max_insert_rows=256`, `max_in_values=256`, display limits), error budgets in `check_index`, atomic staging/swap, and verification timeouts. However, the real corpus exposes severe scaling defects and large output amplification.

### Measured environment and commands

- Host: Windows, Python 3.12.10, repo `C:\Users\Admin\AntigravityProfiles\Projects Twow\Turtle wow core\core`.
- Real active corpus: 1,294 discovered migrations, 61,707,075 bytes (`discovery.discover(cfg)` measured with `python -B -c "...discovery.discover(cfg)..."`), discovery wall time **0.713 s**.
- A timed real `storage.build_index(cfg, write_sqlite=True)` run (`python -B C:\Users\Admin\AppData\Local\Temp\opencode\real_smoke.py`) did **not complete within 600 s**; process reached ~812 s CPU and ~1.0 GB working set before being terminated. It had written only `schema_catalog.json` (359,902 bytes) into a staging directory. No real `tools/migration_index/generated` index was published, no real `maintenance_history` was created, and no SQL was modified (`git status --porcelain -- sql` empty; history/generated absent after the run). A prior/parallel staging directory existed from other agents' work and was not touched; only this review's own staging directory was removed.
- Real-corpus query latencies (`stats`, `list`, `table`, `record`, `explain`, `conflicts`, `coverage`) could not be measured because no real index build completed. The query surface is blocked on the build defects below; fixture pipelines complete normally.
- Diagnostic subset measurements used temporary scripts under `C:\Users\Admin\AppData\Local\Temp\opencode\` (`per_mig.py`, `stages.py`, `probe_defects.py`) reading the real corpus read-only and writing only temp fixtures; `stages.py` monkeypatched `schema.SchemaState._database_digest`/`snapshot_digest` to a constant *for diagnostics only* to isolate downstream stage cost (no source modules were edited). Other agent processes were running concurrently on the host during measurements, so wall times are conservative/approximate.

### Measured bottlenecks

1. **D3 — Per-operation full-schema canonical JSON digesting (Critical for real-corpus usability).**
   - Code: `migration_index/schema.py:3706-3723` (`_database_digest`, `snapshot_digest` canonicalize the entire database/all databases) called for every operation in `schema.py:3754-3758` `apply_operation`, even for DML where schema did not change.
   - Measurement (cProfile on 141 operations from `sql/migrations/20210623174520_world.sql`): `refine_operation`+`apply_operation` **1.244 s** total; **282 calls** to `_database_digest` consumed **1.219 s cum**, canonical JSON encoding alone **1.162 s**, i.e. ~8.2 ms per operation from two full-schema digests. This scales with operation count × schema size (the catalog grows as migrations add tables/columns), making the 225k-operation real corpus effectively quadratic.
   - Subset evidence: 40 world migrations (4.76 MB, 7,115 operations) take ~35 s in per-migration parse+refine where refine is dominated by these digests; with the digest bypassed only for diagnostics the same 40-migration pipeline had `parse=4.153 s`, `refine=0.275 s`. On the real 1,294-file build this explains the >600 s stall before downstream stages.
   - Suggested fix: cache database/snapshot digests per `(database, version)` and only recompute when a DDL changes schema (`_mark_changed`); for DML reuse the last digest, or compute a lazy digest once at end of the build/for operations that actually changed schema. Avoid serializing the entire catalog twice per operation.

2. **D4 — Consolidation candidate grouping is O(C²) and deep-copies chain/dependencies per candidate (Critical for memory/time).**
   - Code: `migration_index/consolidation.py:2685-2703` `_group_candidates` computes `touch` at line 2699 but then runs all pairs `for i ... for j in i+1 ... candidate_overlaps(candidates[i], candidates[j])`; `candidate_overlaps` (`consolidation.py:2672-2682`) recomputes `_candidate_touch_keys` for both candidates on every call (each call builds sets/normalizes paths), discarding the precomputed `touch`. `_candidate_touch_keys` is `consolidation.py:2644-2669`.
   - Code: `consolidation.py:1952` `chain_events = [event_dict(rec) for rec in pair["chain_events"]]` deep-copies the *entire* chain group for every adjacent pair (groups store all events; `pair_results` built at `1464-1482`), giving O(group²) deep copies; `original_sql_for` (`1552-1574`) and `dep_edges_for` (`1576-1585`) deep-copy sources/dependency edges into every candidate. `consolidation.py:1809` rebuilds `pair_by_earlier` over all `pair_results` inside the per-file loop (`1791`), O(files × pairs).
   - Measurements:
     - 2 world migrations (314 operations, 3,791 candidates): `audit_candidates` **20.759 s** wall; cProfile **76.232 s**, with `_group_candidates` 46.1 s cum, **7,183,945** `candidate_overlaps` calls, **14,221,887** `_candidate_touch_keys` calls, **11,568,686** deepcopy calls (21.8 s); `dep_edges_for` 10.3 s.
     - 10 world migrations (1,064 operations, 18,431 findings, 23,927 lineage entries, 17,003 overrides): stage timings `parse=1.168 s`, `refine(digest bypass)=0.045 s`, `deps=0.089 s`, `lineage=1.845 s`, `conflicts=1.454 s`; `audit_candidates` **did not finish within 60 s** and process reached **1.89 GB RSS** before termination.
     - 40 world migrations (7,115 operations, 44,989 findings, 86,434 lineage entries, 37,549 overrides): `parse=4.153 s`, `refine(digest bypass)=0.275 s`, `deps=0.400 s`, `lineage=4.516 s`, `conflicts=3.136 s`; `audit_candidates` **did not finish within 120 s** and process reached **~6.38 GB RSS** (6,380,773,376 bytes working set) before termination.
   - Suggested fix: replace all-pairs grouping with inverted indexes from file path and edit statement/operation keys to candidate indices, union only intersecting buckets (use the already-computed `touch` keys); move `pair_by_earlier` out of the file loop; reference/share chain events instead of deep-copying per candidate (or cap candidate lineage context to a bounded summary); index/cap `dep_edges_for` results.

3. **D5 — Output amplification: findings/lineage/overrides/final assignments grow to multi-GB on the real corpus.**
   - Code: `conflicts.py:2768-2858` emits up to a bounded recent window (4 per table) of `potential_overlap` findings per broad write/table target, so findings scale with operations/tables; lineage emits one entry per assignment/write and overrides per adjacent pair (`lineage.py` build path; measured counts below); consolidation creates one `manual_review` candidate per unresolved pair (`consolidation.py:1947-2041`).
   - Measurements for 2 world migrations (314 operations): canonical artifact bytes (`canonical_json` + newline per record):
     - `operations.jsonl`: 314 rows, **1,427,470 bytes**
     - `dependencies.jsonl`: 309 rows, **177,453 bytes**
     - `lineage.jsonl`: 6,866 rows, **7,955,044 bytes**
     - `overrides.jsonl`: 3,492 rows, **5,786,339 bytes**
     - `final_assignments.jsonl`: 6,342 rows, **8,997,184 bytes**
     - `findings.jsonl`: 3,911 rows, **7,696,372 bytes**
     - Total for 314 ops: **~32.0 MB** (≈102 KB per operation). Linear extrapolation to the real ~225k operations is tens of GB; even sublinear growth would produce multi-GB JSONL artifacts and huge SQLite caches. This is a projection from a 2-migration subset, not a completed real-corpus measurement.
   - 10 migrations: 18,431 findings; 40 migrations: 44,989 findings (linear-ish ~4–7 findings/op on early world migrations).
   - Suggested fix: cap/compact repeated findings per table/column or aggregate `potential_overlap` findings; store repetitive lineage/override details compactly or on demand; paginate/partition generated artifacts; do not store full chain/finding context in every candidate; enforce artifact size budgets and document expected counts in coverage.

4. **Pipeline stage timings (diagnostic subset, schema digests bypassed):**

   | Stage | 10 world migrations (1,064 ops) | 40 world migrations (7,115 ops) |
   | :--- | ---: | ---: |
   | parse | 1.168 s | 4.153 s |
   | refine/apply (digest bypassed) | 0.045 s | 0.275 s |
   | dependencies | 0.089 s | 0.400 s |
   | lineage | 1.845 s | 4.516 s |
   | conflicts | 1.454 s | 3.136 s |
   | consolidation audit | >60 s (1.89 GB RSS) | >120 s (~6.38 GB RSS) |

   No super-linear behaviour was identified in dependencies/lineage/conflicts at this scale; their cost is dominated by output volume rather than all-pairs loops. `discovery.discover` (1,294 files, 61.7 MB, 0.713 s) and `storage.check_index` fixtures are fast.

## 7. Test coverage delivered

`tools/migration_index/tests/unit/test_security.py` (standard library only, temporary fixture repos, LF/UTF-8):

- `StaticExecutionIsolationTests`:
  - static pipeline process/network tripwire with shell-metacharacter SQL (discovery/build/check/query/parser);
  - `run_client` argument-list/no-shell/secret-env/secret-scrubbing and missing-credential refusal;
  - preflight refusal of non-local host, non-disposable profile, bad database prefix, production-like database name, inline password, fixture profile outside fixture mode, missing credential env, and non-MariaDB version.
- `FixtureModeConfigTests`: fixture mode requires marker; refuses `.git` directory and `.git` file; TOML `fixture_mode=true` refusal and type validation.
- `ScopeAndPathSafetyTests`:
  - open/scandir hook asserting excluded `old_migrations`/archive/nested canaries, symlink target, and merge file are never accessed during discovery/build/check;
  - parser rejects escaped descriptor path and symlink without reading canary; validators reject traversal/excluded/absolute/merge paths; eligibility rejects excluded and case-colliding manifest keys;
  - baseline DDL extraction drops row sentinel data; verification refuses excluded baseline and extra config paths;
  - untrusted unified patch headers/paths, plan traversal/excluded/merge paths, case-insensitive duplicate plan paths, plan/history IDs, blob paths and CLI `--output` into active/excluded trees are rejected.
- `ApprovalIntegrityAndEvidenceTests`:
  - CLI option inventory has no force/bypass/override/skip-verification/yes flags; actor-label blacklist unit checks; wrong digest, bad actor and `MIGRATION_INDEX_FORCE`/`BYPASS` environment under fixture mode block with exit 4 and leave active files untouched;
  - tampered plan artifacts/digests, corrupt plan JSON and stale config fingerprint detected; no committed event;
  - verification evidence plan/config/corpus binding, tampered evidence rejection, journal/blob hash verification and corruption detection;
  - two expected-failure tests documenting confirmed defects D1 (eligibility_paths decoy) and D2 (`static_vs_runtime_mismatches` accepted at apply). Remove `@unittest.expectedFailure` once the lead fixes them.

Command and result (observed):

```
PYTHONPATH=tools/migration_index python -B -m unittest discover -s tools/migration_index/tests/unit -p test_security.py -v
```

Result: **13 tests run in ~1.37 s, OK (expected failures=2)** (11 passing tests + 2 documented expected failures for D1/D2). `git diff --check` on the new test file reported no whitespace errors; `git status --porcelain -- sql` remained empty; `tools/migration_index/generated` and `tools/migration_index/maintenance_history` were not created by this review.

## 8. Known residual risks and recommendations

1. Fix D1 (eligibility pairs must be derived/validated from plan files) and D2 (fail-closed verification evidence validation; remove raw JSON fallback; check `static_vs_runtime_mismatches`/`observed_differences` and digest validity).
2. Fix D3 (memoize schema digests and avoid per-DML full-catalog serialization), D4 (indexed candidate grouping, no per-pair whole-chain deep copies, hoist per-file map build) and D5 (cap/aggregate findings/lineage artifacts and set size budgets) before running on the real corpus. Re-run the full real build and query latency smoke once fixed; current real build/query timings are unmeasured because the build cannot complete.
3. Harden path handling: validate config path fields; reject absolute/escaping/symlinked baseline and config inputs; add `--` to tar invocations and reject option-like archive member names; validate journal transaction IDs in `History.verify`/rollback; reject plan-supplied `migrations_rel` mismatch in editing.
4. Treat approval/actor labels as procedural audit metadata. If stronger authorization is required, add keyed signatures/HMACs or external owner credentials for approval digests/evidence; do not rely on SHA-256 hashes alone against a local privileged attacker.
5. Keep verification profiles operator-trusted; consider restricting `runner_command`/client paths to allowlisted locations and document temp-file ACL exposure for `mangosd.conf`.
6. Residual TOCTOU risk remains in `discovery.sha256_file` after symlink checks and in other check-then-open sequences; acceptable for single-maintainer local operation but worth noting for hardened deployments.

## 9. Remediation verification and final real-corpus measurements (2026-12-19)

This section records the follow-up implementation outcomes after the original review above. Historical findings are retained; the lead fixed D1–D5 and the hardening items before the final build.

### Resolved findings

- **D1 fixed:** transaction eligibility pairs are derived exclusively from `plan["files"]`; plan-supplied `eligibility_paths` no longer redirects the gate, and rollback uses the restored/original hash for modified/deleted files. `test_security.py` D1 regression now passes with `@unittest.expectedFailure` removed.
- **D2 fixed:** `transaction.validate_verification_evidence`/loader validates evidence against the plan/config/corpus, rejects non-empty `static_vs_runtime_mismatches`, and uses fail-closed validation (no raw-JSON fallback). D2 regression passes with `@unittest.expectedFailure` removed.
- **D3 fixed:** schema database/snapshot digests are cached by version/schema state rather than re-serializing the full catalog for every DML operation.
- **D4 fixed:** candidate grouping uses inverted indexes and bounded chain/dependency context; merged-lineage/dependency duplication was removed and compact mode bounds candidate payloads, blockers and diagnostics. Real-corpus consolidation audit now completes instead of throwing `MemoryError`.
- **D5 partially mitigated with residual risk:** compact persistent mode aggregates broad overlap findings, bounds blockers/dependency edges/candidate SQL excerpts, caps insert row expansion (`max_insert_rows = 64`), and records truncation in `coverage.json` (425 operations hit configured bounds). The canonical corpus still produces multi-GB detailed artifacts (10.17 GB total with optional SQLite; 5.91 GB SQLite) because the real corpus has 237,383 operations / 140,131 findings / 981,569 lineage entries; large generated artifacts are intentionally local and git-ignored. Query latency for `record`/`overrides`/`conflicts` remains JSONL-load-bound (see below); `explain` was optimized to SQLite lookup (16.2 s → 0.19 s).
- **Hardening implemented:** config path fields validated (relative, inside repo, excluded roots rejected; empty `world_schema_archive_glob` remains an explicit disable for fixtures); fixture mode rejects any `.git` ancestor; baseline/config inputs validated; tar invocations use option terminators and reject option-like members; rollback/history validate transaction IDs; editing rejects plan-supplied `migrations_rel` mismatches; managed plan updates use strict context-limited patches and stale preimage checks; publish has an atomic-per-file fallback with rollback for Windows directory-rename denials.

### Real-corpus build evidence (observed 2026-12-19)

Command: direct profile script running `storage.build_index(cfg, write_sqlite=True)` on the active checkout, followed by `python -B tools/migration_index/mi.py --json build` for CLI determinism; `python -B tools/migration_index/mi.py check` exited `0` (0 errors, 0 warnings).

- Counts: 1,294 active SQL files, 61,706,075 bytes; 5,211 native statements, 230,878 inner statements, 237,383 operations (225,786 effective; 0 unresolved; 0 partial); 699,373 dependencies; 140,131 findings (992 high, 6,956 medium, 93,719 low, 38,464 info; 0 suppressed); 81,527 overrides (45,177 delete_reinsert, 22,551 sequential_override, 13,097 same_value_rewrite, 702 possible_override); 981,569 lineage entries; 199,697 final assignments; 89,564 consolidation candidates.
- Coverage: 1,294/1,294 files parsed/indexed; streams world 1,254 / characters 22 / logon 11 / logs 7; schema baseline catalog tables world 221 / characters 55 / logon 11 / logs 15; key resolution 223,302 selectors with schema key evidence vs 14,081 without; 28,827 unproven selectors; 1 diagnostic (`duplicate_id_across_streams` for `20240107103630` in independent logon/world streams).
- Stage timings (profile run): parse+refine ~100 s, dependencies 21.4 s, lineage 57.8 s, findings 19.2 s, consolidation audit 368.7 s, total build 791.6 s including publication and SQLite.
- Artifact sizes: `consolidation_candidates.jsonl` 1,326,190,215 B; `consolidation_report.json` 2,206,636 B; `coverage.json` 5,211 B; `dependencies.jsonl` 394,443,505 B; `final_assignments.jsonl` 322,949,087 B; `findings.jsonl` 304,224,253 B; `index.sqlite` 5,912,834,048 B; `lineage.jsonl` 762,384,689 B; `manifest.json` 166,373 B; `migrations.jsonl` 748,862 B; `operations.jsonl` 725,990,877 B; `overrides.jsonl` 418,585,254 B; `schema_catalog.json` 359,902 B; total 10,171,088,912 B.
- SQLite `PRAGMA quick_check`: `ok`; row counts match manifest (migrations 1,294; operations 237,383; findings 140,131; overrides 81,527; dependencies 699,373; lineage 981,569; final assignments 199,697; candidates 89,564).
- CLI query latencies (single cold/warm smoke run): `stats` 251 ms; `coverage` 243 ms; `explain` 190 ms (after SQLite fast path); `conflicts --limit 1` 4.59 s; `overrides --database world --limit 1` 18.9 s; `record ...` 53.2 s. `record`/`overrides`/`conflicts` still materialize large JSONL artifacts in the CLI layer; this is a documented residual optimization candidate, not a correctness failure.

### Verification status and residual risks

- **Executed locally:** 455-test default suite passed in 86.925 s (1 skipped slow test), `verify_docs.py` exit 0, `verify_all.py` 5/5 stages, `git diff --check` exit 0, real `build_index` + CLI build/check, SQLite integrity, query smoke. No SQL under `sql/migrations` or `sql/old_migrations` was modified; old migrations were never opened.
- **Not executed / blocked:** real disposable MariaDB verification (`mi.py verify --profile ...`, CI `mariadb-integration`) remains unexecuted because this host has no MariaDB server/client or Docker; GitHub Actions workflow was not run. Full `benchmark.py` run (double rebuild) was not executed; timings above are from the single profile/CLI runs.
- **Residual:** multi-GB canonical artifacts/local disk footprint; JSONL-backed CLI query latency; unkeyed local history hashes and trusted operator profiles remain procedural controls; file-level publish fallback is tested in fixtures and was exercised on Windows real build. No runtime/gameplay claims are made.

## 10. Human-readable catalogue addendum measurements (2026-12-19)

The supplementary catalogue extension (`documentation.py`, versioned `category_map.json`,
`docs generate|verify|migration|category|history`, ownership manifest and CI checks) was
implemented and exercised against the real canonical index/ledger:

- **Real-corpus generation command/timing:** `python -B tools/migration_index/mi.py --json docs
  generate` exited `0` in **1,023.5 s** on Windows. It produced **6,951 owned Markdown/JSON files**
  plus `generated_manifest.json` (6,952 files, **1,236,559,199 bytes**) covering 1,294 migration
  reports, 11 category reports, 272 category operation pages, 5,234 per-migration section pages,
  90 candidate detail pages, 41 supersession detail pages and 7 top-level history/audit reports
  (0 transaction pages because the permanent ledger currently contains only the initial hash-only
  snapshot event from `build`).
- **Verification and queries:** `mi.py docs verify` (read-only; freshness, ledger, ownership,
  hashes/sizes, reconciliation and all generated relative links) passed with exit `0` in **51.9 s**
  after replacing per-link filesystem checks with a target cache. `docs migration`, `docs category`
  and `docs history` queries returned in ~0.39/0.40/0.39 s.
- **Tests:** default fixture suite ran **468 tests in 114.152 s: OK (skipped=1)** including new
  catalogue unit/integration tests (category mapping, deterministic generation, stale/modified/
  missing docs, ownership cleanup, corrupt ledger/incomplete transaction honesty, edit/remove/
  rollback workflow and old_migrations audit monitoring). `verify_docs.py` passed in 65.7 s after
  optimizing line lookup and caching target existence for the larger documentation set.
- **Residual resource cost:** generation takes ~17 minutes and the complete human-readable corpus
  is ~1.24 GB on disk (sharded deterministically with linked pages; no payload rows silently
  omitted). This is tracked/reviewable generated documentation rather than a local-only index
  cache; lightweight `docs verify` verifies ownership/hashes/links without loading the large
  findings/overrides/candidates/final-assignment maps. MariaDB/CI execution remains unexecuted.

## 11. Catalogue review remediation and final real-corpus re-verification (2026-12-19)

An independent catalogue-addendum review initially returned **FAIL** on five findings; all were fixed and re-verified against the real corpus:

- **HIGH - duplicate candidate IDs collapsed pagination:** candidate rows sharing an ID overwrote each other across pages. Fixed with per-row `_row_index` ordering, unique page/anchor assignment (`cand-{id}-r{row_index}`), row-specific links in candidate/migration/duplicate reports, and regression tests.
- **MEDIUM - Windows publish fallback could leave stale or mixed files:** rewritten backup-intact file swap removes stale old files only after all new files install and restores all old files (removing newly installed files) on failure; fixture test covers success and rollback.
- **MEDIUM - verification state writes could leave docs stale or hide `stale_docs`:** state-digest hooks now regenerate documentation after active/plan/rollback verification writes (including failed verification evidence) and report `stale_docs` with remediation without rolling back evidence or committed history; integration test covers both paths.
- **LOW - README category operation-page path and over-escaped Markdown links/labels:** corrected and asserted in documentation tests.
- **Anchor validation added to `docs verify`:** generated relative links are checked against explicit `<a id=...>` anchors and heading-derived slugs. The anchor scan is single-pass and the link target cache is keyed by file path (not full fragment), reducing real-catalogue verification to **106.7 s**.

Final real-corpus regeneration after fixes: `python -B tools/migration_index/mi.py --json docs generate` exited `0` in **1,129.8 s** and produced **6,951 owned files plus `generated_manifest.json`** (**6,952 files, 1,306,863,994 bytes**; 1,294 migration reports, 11 category reports, 272 category operation pages, 5,234 migration section pages, 90 candidate pages, 41 supersession pages, 7 top-level reports, 0 transaction pages). `python -B tools/migration_index/mi.py --json docs verify` exited `0` in **106.7 s** (0 errors/warnings); `mi.py --json check` exited `0` in 48.88 s; default fixture suite **472 tests OK in 66.971 s** (1 skipped slow opt-in test); `verify_docs.py` exit `0`; `verify_all.py` 5/5 stages exit `0` in 145.4 s (49/49 docs-tool tests); `git diff --check` exit `0`. No active SQL, excluded historical directory, native runner, ledger or C++ source changed.

**Independent review outcomes:** A16 acceptance review returned **PASS WITH RESIDUAL RISKS** (no Critical/High V2 defects); catalogue-addendum review initial FAIL findings fixed and re-verified. Residual/unexecuted items: disposable MariaDB runtime verification and GitHub Actions execution remain blocked by missing local MariaDB/Docker/runtime (MariaDB integration and workflow unexecuted); full `benchmark.py` double rebuild unexecuted; 1.25 GB generated catalogue is intentionally reviewable documentation but remains unignored/uncommitted pending maintainer publication policy; `static-index` CI still has a 60-minute timeout risk after removing duplicate docs generation; JSONL-backed query latency and multi-GB local index artifacts remain documented optimization candidates. Full details in [acceptance-report.md](acceptance-report.md).
