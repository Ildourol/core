# Testing and verification guide

This guide maps the migration-index testing, reproducibility and CI
requirements (the section 10 / section 22 acceptance scope) to concrete tests
and commands. It distinguishes what was actually executed locally from checks
that require GitHub Actions, a disposable MariaDB server, or the real active
corpus. See [`maintenance.md`](maintenance.md) for operating policy and
[`deployment-safety.md`](deployment-safety.md) for fail-closed maintenance
rules.

All tests use Python 3.11+ standard library `unittest` only. Disposable tests
operate on temporary fixture repositories carrying the
`.migration-index-fixture` marker (and never inside the Git checkout for
`fixture_mode`). Read-only real-corpus checks must never edit `sql/migrations`
or open excluded historical directories.

## 1. Test layout

- [`tools/migration_index/tests/unit/test_reproducibility.py`](../../../tools/migration_index/tests/unit/test_reproducibility.py)
  — deterministic fixture build, canonical artifact hygiene, schema JSON
  parsing, fixture-mode refusal in a Git checkout, workflow static contract,
  and `benchmark.py --help`.
- `tools/migration_index/tests/unit/test_<module>.py` — focused unit suites for
  configuration/discovery/sql splitting/parser/schema/lineage/dependencies/
  findings/eligibility/consolidation/editing/storage/CLI/history/transaction/
  rollback/verification/security, including
  [`test_apply_recovery.py`](../../../tools/migration_index/tests/unit/test_apply_recovery.py)
  and `tests/unit/test_security.py` when present in the checkout.
- [`tools/migration_index/tests/support.py`](../../../tools/migration_index/tests/support.py)
  — shared fixture repository, wrapper generator, CLI invocation and audit
  monitor helpers.
- `tools/migration_index/tests/integration/` — pipeline/CLI integration against
  disposable fixture repositories.
- `tools/migration_index/tests/unit/test_documentation.py` — category map, markdown/Unicode
  escaping, stable identifiers/path safety, deterministic catalogue generation, stale/modified/stale
  index/ownership/cleanup, corrupt ledger/incomplete transaction honesty and CLI docs commands.
- `tools/migration_index/tests/integration/test_documentation_workflow.py` — approved edit
  apply/rollback, remove-file consolidation and synthetic combine transaction documentation with
  preserved historical paths/blobs and `old_migrations` audit monitoring.
- `tools/migration_index/tests/regression/` and
  `tools/migration_index/tests/fixtures/` — regression scenarios and disposable
  fixtures; real-corpus tests are read-only and must not mutate SQL.
- [`tools/migration_index/benchmark.py`](../../../tools/migration_index/benchmark.py)
  — standalone build/query benchmark with deterministic rebuild comparison.
- [`.github/workflows/migration-index.yml`](../../../.github/workflows/migration-index.yml)
  — CI workflow whose static contract is checked by the reproducibility suite.

## 2. Requirement-to-test matrix (section 10 and section 22 acceptance scope)

This matrix maps the migration-index testing/reproducibility requirements
(section 10 acceptance scope) and the CI/workflow/reproducibility delivery
requirements (section 22 acceptance scope) to concrete test files and tests.

| Requirement area | Primary test files / tests | What is verified | Where it runs |
| :--- | :--- | :--- | :--- |
| Deterministic build and byte-stable canonical artifacts | `test_reproducibility.py::ReproducibilityTests.test_deterministic_build_hashes_and_counts`; module storage/lineage tests; CI `Deterministic rebuild check` | Two fixture builds yield identical manifest/JSONL hashes; manifest schema version and file counts; returned manifest equality | Local unit + CI `static-index` |
| Canonical artifacts contain no absolute paths, host names or wall-clock timestamps | `test_reproducibility.py::test_canonical_artifacts_have_no_absolute_paths_or_wall_clock_timestamps` | Temporary repo path forms, hostname and ISO timestamp patterns absent from canonical JSON/JSONL; combined with deterministic byte comparison | Local unit + CI |
| Schema JSON files are valid JSON | `test_reproducibility.py::test_schema_json_files_parse_valid` | Every `tools/migration_index/schemas/*.json` parses to a non-empty object with `$schema`/`type`; key schemas exist | Local unit + CI |
| `fixture_mode` cannot bypass safety in a Git checkout | `test_reproducibility.py::test_fixture_mode_refused_in_git_checkout`; eligibility/verification security tests | `Config(..., fixture_mode=True)` and `load_config` with `fixture_mode = true` raise `ConfigError` when `.git` exists; missing fixture marker rejected | Local unit + CI |
| Workflow safety and trigger contract | `test_reproducibility.py::test_workflow_yaml_static_contract`; CI actual workflow | `name: Migration Index`; PR/push `main` paths limited to active SQL/tooling/docs/workflow; no excluded historical path trigger; `contents: read`; pinned `actions/checkout@v6` and `actions/upload-artifact@v7`; bounded artifact upload excludes `operations.jsonl`, `index.sqlite`, `findings.jsonl`, `overrides.jsonl` and `consolidation_candidates.jsonl`; retention 14 days; no commit/push commands; MariaDB profile markers present; `static-index` timeout 60 minutes and tests run with `MI_SKIP_SLOW=1` | Local static check; real Actions execution requires push/PR |
| Benchmark CLI availability | `test_reproducibility.py::test_benchmark_help_exits_zero` | `python -B tools/migration_index/benchmark.py --help` exits `0` and documents `--repo-root`, `--config`, `--json` | Local unit + CI |
| Benchmark build time, peak memory, artifact sizes, query latency, rebuild determinism | `benchmark.py`; optional integration real-corpus invocation | `tracemalloc` peak, optional `resource` peak RSS, artifact byte/SHA sizes, CLI latencies for `stats`, `list`, `table`, `record`, `column`, `explain`, `overrides`, `conflicts`, `coverage`; deterministic hash compare | Manual/local and optionally CI workspace; not a unit-test gate in the workflow |
| Scope safety: direct active files only; no excluded dirs/symlinks/baseline/dumps/module SQL | discovery/parser/schema/security unit suites; integration/regression suites; `support.py::AuditMonitor` | Discovery ignores nested directories and symlinks without opening them; baseline dumps never indexed as migrations; `*_db_updates.sql` excluded; generated artifacts remain under configured generated dir | Local unit/integration/regression |
| Human-readable catalogue and generated reports | `tests/unit/test_documentation.py` (category map version/rules, markdown/Unicode escaping, stable IDs/path safety, one report per active migration, catalogue-to-index reconciliation, standalone/unknown tables, deterministic generation, stale/modified/missing docs, unowned-file refusal, cleanup of removed migration reports, corrupt ledger/incomplete transaction honesty, failed verification evidence, duplicate candidate ID pagination/anchors, fragment-anchor link validation, Windows swap fallback stale-cleanup/rollback, CLI docs commands); `tests/integration/test_documentation_workflow.py` (edit apply/rollback, remove-file consolidation, synthetic combine ledger reporting, removed historical path/blob links, `old_migrations` audit monitoring, ledger verification, active/failed plan verification state hooks, stale_docs reporting without history rewrite) | Category mapping; per-migration reports and paginated sections; master catalogue; category/cross-audit/history/transaction reports; ownership manifest + atomic publish; stale index/docs detection; read-only `docs verify`; no SQL/ledger/manual-doc mutation | Local fixture unit/integration; CI `docs verify` + catalogue diff |
| Parsing fidelity, unresolved tracking, lineage, dependencies, findings and coverage | `test_parser.py`, `test_sqlsplit.py`, `test_lineage.py`, `test_dependencies.py`, `test_conflicts.py`, `test_schema.py`, storage/coverage tests | Wrapper/guard handling, static-only evidence, unresolved/dynamic SQL diagnostics, bounded inserts/IN lists, deterministic IDs, lineage/override/finding/coverage reports | Local unit/integration; CI `mi.py check` + summary |
| CLI query and reporting surface | CLI tests; integration/regression CLI invocations | Commands and global options, deterministic JSON envelope, pagination/limits, human vs JSON output, exit codes | Local unit/integration; CI build/check |
| Consolidation eligibility and fail-closed approvals | eligibility/consolidation/editing tests; security tests | Default protected-by-default manifest; matching SHA-256 + owner attestation + upgrade compatibility; no force flag; digest-bound plans; strict patch/plan validation; real SQL mutation forbidden in tests | Local unit/integration |
| Managed plan apply, crash recovery, rollback and history integrity | transaction/rollback/history tests; `test_apply_recovery.py`; adversarial tests; CI `History verify` and managed-edit policy | Exact digest approval; crash boundaries restore exact preimages; recovery refuses later edits; rollback is new linked transaction; append-only hash chain; committed evidence matches current blob hashes; never auto-applied | Local unit/integration; CI history/policy steps |
| Verification profiles and synthetic fixture path | verification/security tests | Local-only host, `disposable: true`, `mi_verify_` prefix, `password_env` indirection, MariaDB version check, no secrets logged; fixture verification clearly labeled synthetic/not runtime | Local unit/integration |
| Disposable MariaDB active-corpus verification | CI `mariadb-integration` job; manual command below | Actual SQL execution/import comparison against ephemeral MariaDB using a generated disposable profile | **CI job added; not executed locally; not executed in GitHub Actions at time of writing** |
| Native runner failure/once-only upgrade evidence | Disposable MariaDB verification per `docs/turtle-port/verification.md` route table | Clean install, prior-state upgrade, once-only vs rerun classification, DDL implicit-commit/partial-failure behavior, native ledger handling | **Not executed locally during this revision; remains a required check when authorized** |
| No SQL mutation by tests/build/CI | `test_reproducibility.py` fixture isolation; CI `git diff --exit-code -- sql/migrations sql/turtle`; security/editing tests | Disposable fixture writes only under temp roots; CI proves working tree SQL unchanged after tests/build/check | Local fixture tests; CI step |

## 3. Commands

### Unit tests (matches CI)

```sh
PYTHONPATH=tools/migration_index python -B -m unittest discover -s tools/migration_index/tests -p "test_*.py"
```

PowerShell equivalent:

```powershell
$env:PYTHONPATH = "tools/migration_index"
python -B -m unittest discover -s tools/migration_index/tests -p "test_*.py"
```

The default single-command discovery runs every fixture/unit/integration and
read-only real-corpus regression test except the duration-heavy full rebuild
(`MI_SKIP_SLOW=1` produces the same result explicitly). The full real-corpus
build regression test is opt-in because it rebuilds the complete 1,294-file
corpus (observed ~13 minutes including SQLite publication):

```powershell
$env:PYTHONPATH = "tools/migration_index"
$env:MI_RUN_SLOW = "1"
Remove-Item Env:MI_SKIP_SLOW -ErrorAction SilentlyContinue
python -B -m unittest discover -s tools/migration_index/tests/regression -p "test_real_corpus.py" -v
```

If package-recursive discovery reports `NO TESTS RAN` (for example because a
test directory has no `__init__.py`), the CI test step falls back to running
`unittest discover` directly in each existing directory:
`tools/migration_index/tests/unit`,
`tools/migration_index/tests/integration`, and
`tools/migration_index/tests/regression`.

Single reproducibility module (direct execution, no package initialization
required):

```sh
PYTHONPATH=tools/migration_index python -B -m unittest discover -s tools/migration_index/tests/unit -p "test_reproducibility.py" -v
```

`benchmark.py --help` smoke check:

```sh
python -B tools/migration_index/benchmark.py --help
```

### Integration, regression and real-corpus checks

Run the focused integration/regression directories when present:

```sh
PYTHONPATH=tools/migration_index python -B -m unittest discover -s tools/migration_index/tests/integration -p "test_*.py"
PYTHONPATH=tools/migration_index python -B -m unittest discover -s tools/migration_index/tests/regression -p "test_*.py"
```

Real active-corpus static verification (read-only SQL, writes generated index
under `tools/migration_index/generated/`):

```sh
python -B tools/migration_index/mi.py build
python -B tools/migration_index/mi.py check
python -B tools/migration_index/mi.py coverage
```

Real-corpus benchmark (writes the same generated index; reports build memory,
artifact sizes, deterministic rebuild equality and query latencies):

```sh
python -B tools/migration_index/benchmark.py --repo-root . --config tools/migration_index/config.toml --json
```

Generated documentation catalogue (from a current index and valid ledger; `build` also regenerates it):

```sh
python -B tools/migration_index/mi.py docs generate
python -B tools/migration_index/mi.py docs verify
python -B tools/migration_index/mi.py docs migration 20260101000001_world
python -B tools/migration_index/mi.py docs category creatures
python -B tools/migration_index/mi.py docs history
```

Cross-repository preflight (docs/SQL compatibility checks, separate from the
migration index tests):

```sh
python -B docs/turtle-port/verify_all.py
```

### Disposable MariaDB verification

Prerequisites:

- Python 3.11+ with no third-party packages for the index itself.
- A **local disposable** MariaDB server (`mariadb:10.11` is used in CI) on
  `127.0.0.1` (or `localhost`/`::1`) and client binaries `mariadb` and
  `mariadb-dump` on `PATH` (provided by `mariadb-client`).
- Local baseline inputs expected by configuration: `sql/characters.sql`,
  `sql/logon.sql`, `sql/logs.sql`, and the world schema archive matching
  `sql/turtle/world_full_*.7z`; streaming the `.7z` archive requires `bsdtar`
  (installed in the CI job via `libarchive-tools`).
- No secrets in files: export the disposable password in an environment
  variable referenced by `password_env` (CI uses fixed non-secret
  `MIGRATION_INDEX_CI_MARIADB_PASSWORD`). Never point verification at a real
  realm database or use a production-like database prefix; names must use the
  `mi_verify_` prefix.
- Profile fields: `kind = "mariadb-disposable"`, `disposable = true`,
  `host = "127.0.0.1"`, `port = 3306`, `user = "root"`,
  `password_env = "MIGRATION_INDEX_CI_MARIADB_PASSWORD"`,
  `database_prefix = "mi_verify_"`, `client = "mariadb"`.

Local disposable setup example (Linux/macOS shell; the server/container must
already be running and disposable):

```sh
export MIGRATION_INDEX_CI_MARIADB_PASSWORD='ci-disposable-password'
profile="$(mktemp "${TMPDIR:-/tmp}/mi-profile-XXXXXX.toml")"
cat >"$profile" <<'PROFILE'
kind = "mariadb-disposable"
disposable = true
host = "127.0.0.1"
port = 3306
user = "root"
password_env = "MIGRATION_INDEX_CI_MARIADB_PASSWORD"
database_prefix = "mi_verify_"
client = "mariadb"
PROFILE
python -B tools/migration_index/mi.py build
python -B tools/migration_index/mi.py verify --profile "$profile"
```

Plan-bound verification (when a plan exists; CI does not apply plans):

```sh
python -B tools/migration_index/mi.py verify --profile "$profile" --plan PLAN_ID
```

`kind = "fixture"` is accepted only when `fixture_mode` is valid in a
disposable fixture repository. It performs static plan/fixture checks and must
be recorded as `fixture-synthetic` with `runtime_verified: false`; it is never
MariaDB runtime evidence.

## 4. Failure interpretation

| Observed result | Meaning and action |
| :--- | :--- |
| `unittest` non-zero, or CLI exit `1` | Test/check/logic failure. Read assertions, diagnostics, and source spans; fix the underlying bug, not the assertion. For a deterministic rebuild mismatch run the benchmark to locate the differing artifact. |
| CLI exit `2` | Invalid argument, configuration, or unknown migration/plan/candidate ID. Correct the command or config. |
| CLI exit `3` | Stale, missing, or malformed index/artifact. Rebuild with `mi.py build`, then `mi.py check`; never hand-edit generated JSON/JSONL. |
| CLI exit `4` | Blocked by eligibility, approval, verification, or recovery refusal. This is fail-closed by design; provide the required owner attestation/evidence/approval. Do not look for a force/bypass flag. |
| CLI exit `5` | Verification infrastructure unavailable (missing client/server/credentials/env). No verified evidence is written. Fix infrastructure or leave the check explicitly unrun; never fabricate verified evidence or record fixture-synthetic results as MariaDB runtime evidence. |
| `ConfigError` mentioning `fixture_mode` | `fixture_mode` was enabled in a Git checkout or the `.migration-index-fixture` marker is missing. Use a disposable non-Git temp fixture, never the real checkout. |
| CI managed-edit policy failure | An existing direct active migration was modified/deleted without committed history evidence matching current blob bytes. Additions are allowed; protected edits require a committed owner transaction. |
| CI history verification failure | Journal hash chain, event fields, or blobs are invalid/missing. Stop maintenance; never edit or delete journal entries to silence it. |
| CI MariaDB job skipped | `changes` classified the diff as docs-only/non-runtime. This is intentional; use `workflow_dispatch` when runtime verification is needed. |
| Workflow could not find artifacts | Bounded artifact upload uses `if-no-files-found: ignore`; inspect earlier build/check failure. `operations.jsonl`, `findings.jsonl`, `overrides.jsonl`, `consolidation_candidates.jsonl` and SQLite are intentionally not uploaded. |

## 5. Observed vs unexecuted verification

### Observed locally from this checkout

- `python -B tools/migration_index/benchmark.py --help` exited `0` and printed
  the documented `--repo-root`, `--config`, and `--json` options.
- Direct invocation of the four non-pipeline tests in
  `test_reproducibility.py` passed:
  `test_schema_json_files_parse_valid`,
  `test_fixture_mode_refused_in_git_checkout`,
  `test_workflow_yaml_static_contract`, and
  `test_benchmark_help_exits_zero`.
- The workflow inline Python blocks were syntax-checked and the workflow YAML
  was parsed locally; the managed-edit policy script was also exercised against
  a disposable temporary Git repository simulation (committed evidence pass,
  missing-evidence fail, added-migration pass).
- The parallel integration modules (`parser.py`, `schema.py`, `cli.py`, and
  related modules) are now present in this checkout. The full fixture pipeline
  build, deterministic rebuild tests, and full-corpus benchmark were **not
  re-executed** during the governance revision, so their current pass status is
  not claimed here. Run the commands in section 3 after integration changes and
  record the observed results; the slow real-corpus build regression test is
  opt-in (`MI_RUN_SLOW=1`; skipped when `MI_SKIP_SLOW` is set or by default), so
  run it only for an authorized implementation task or in an isolated staging
  checkout.

### Observed 2026-12-19 — migration-index implementation verification

- **Real active corpus build:** `python -B tools/migration_index/mi.py --json build`
  plus the direct `storage.build_index(cfg, write_sqlite=True)` profiling run
  completed over 1,294 files / 61,706,075 bytes / 237,383 operations; stage
  timings (profile run): parse+refine dominated ~100 s, dependencies 21.4 s,
  lineage 57.8 s, findings 19.2 s, consolidation audit 368.7 s, total build
  791.6 s including artifact/SQLite publication (Windows). Final build result
  was recorded separately after the CLI rebuild completed.
- **Generated artifacts:** `tools/migration_index/generated/` contains
  `manifest.json`, `coverage.json`, `schema_catalog.json`,
  `migrations.jsonl`, `operations.jsonl`, `lineage.jsonl`,
  `final_assignments.jsonl`, `overrides.jsonl`, `dependencies.jsonl`,
  `findings.jsonl`, `consolidation_candidates.jsonl`,
  `consolidation_report.json`, and optional `index.sqlite`.
  `mi.py check` exited `0` with 0 errors/warnings; `index.sqlite` passed
  `PRAGMA quick_check` (`ok`). Canonical artifact totals and SHA-256 values are
  recorded in `manifest.json`; large generated artifacts and bytecode caches
  are git-ignored by `tools/migration_index/.gitignore` and remain local.
- **CLI rebuild determinism:** a full CLI `python -B tools/migration_index/mi.py
  --json build` rebuilt the real corpus and all 12 canonical `.json`/`.jsonl`
  artifacts matched the previous profile build byte-for-byte (identical SHA-256
  and sizes); the build also created the initial hash-only
  `maintenance_history/history.jsonl` snapshot and its manifest.
- **Human-readable catalogue (addendum):** `docs generate` generated 6,951 owned
  Markdown/JSON files plus `generated_manifest.json` (6,952 files, 1,236,559,199
  bytes) for 1,294 migrations / 237,383 operations / 11 categories / 0 recorded
  transactions in 1,023.5 s; `docs verify` passed (exit 0) in 51.9 s with no
  errors/warnings; `docs migration`, `docs category` and `docs history` queries
  completed in ~0.3?0.4 s. Full output is under
  `docs/database/migration-index/catalogue/` (tracked reviewable documentation;
  ownership in `generated_manifest.json`). Generation time and 1.2 GB size are
  documented residual resource costs of complete real-corpus reporting.
- **Full test discovery:** `PYTHONPATH=tools/migration_index
  MI_SKIP_SLOW=1 python -B -m unittest discover -s tools/migration_index/tests
  -p "test_*.py"` ran **468 tests in 114.152 s: OK (skipped=1)** after the final
  addendum edits (includes the catalogue unit/integration suites); `git diff
  --check` exited `0`. The opt-in slow real-corpus rebuild test remains skipped
  by default; the full build itself was run via the CLI/direct build evidence
  above.
- **Post-addendum documentation/tool checks:** after optimizing
  `docs/turtle-port/verify_docs.py` link-line lookup and target caching for the
  larger generated docs set, `python -B docs/turtle-port/verify_docs.py` exited
  `0` in 65.7 s and its focused tests passed (11 tests); `verify_all.py` final
  run result is recorded in the acceptance report.
- **Query smoke (real index):** `stats` 251 ms, `coverage` 243 ms, `explain`
  190 ms (SQLite lookup added after the initial 16.2 s JSONL scan),
  `conflicts --limit 1` 4.59 s, `overrides --database world --limit 1` 18.9 s,
  `record` 53.2 s. The remaining JSONL-backed CLI queries are recorded as a
  performance optimization residual risk, not runtime-database proof.
- **Not executed/replaced:** `benchmark.py` was not run end-to-end (it rebuilds
  twice and takes ~26+ minutes on this host); exact fixture benchmark unit
  coverage and the observed manual timings above are reported instead. The
  opt-in slow regression test was not rerun after the 600 s timeout fix (the
  full build itself was completed separately via `build_index`/CLI); fixture
  tests cover its streaming count logic. No MariaDB or GitHub Actions runtime
  execution was performed.

### Not executed in this environment

- **GitHub Actions execution of `.github/workflows/migration-index.yml`** was
  not run (no push/PR and no Actions runner locally). Workflow behavior is
  verified only by static contract tests unless Actions logs are later
  observed.
- **Disposable MariaDB active-corpus verification** (`mariadb-integration` job
  and manual `mi.py verify --profile ...`) was not executed locally: no
  MariaDB server/client runtime verification was performed, and neither CI nor
  local runtime evidence is claimed. The job skeleton, profile template and
  binary/help checks are static only.
- **Full real-corpus benchmark** was not executed as part of unit tests (unit
  tests use a small fixture only). Run the command in section 3 to obtain
  observed timings, peak memory, artifact sizes and query latencies; do not
  fabricate those numbers.
- **Real-corpus integration/regression suites** are not replaced by fixture
  unit tests; any unexecuted or skipped real-corpus check remains explicitly
  unverified.
- **Native runner execution** (`mangosd`/`realmd` applying SQL) is out of scope
  for this tool and was not executed here; see
  [`native-runner.md`](native-runner.md).
