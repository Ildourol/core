# Frozen module contracts (lead-approved)

Schema/artifact version: `SCHEMA_VERSION = 1`, tool `0.1.0`, parser `1.0`.
Ordering policy: `native_cmake_glob_lexicographic_v1`.
Canonical JSON is sorted/compact UTF-8, LF JSONL; canonical artifacts contain
no timestamps, absolute paths or machine names.

All modules under `tools/migration_index/migration_index/` use only the Python
3.11+ standard library and never touch `sql/old_migrations`, baseline dumps as
index inputs, or real migration SQL during read-only operations.

## Shared types and paths

`config.Config` (lead-owned) fields: `repo_root`, `migrations_rel`,
`generated_rel`, `history_rel`, `state_rel`, `schemas_rel`, `eligibility_rel`,
`suppressions_rel`, `schema_catalog_rel`, `baseline_schema_files`,
`world_schema_archive_glob`, `max_insert_rows`, `max_in_values`,
`max_display_rows`, `fixture_mode`, `config_fingerprint`.

`discovery.discover(cfg) -> DiscoveryResult` with `.migrations` (ordered
streams), `.streams`, `.ineligible`, `.ignored`, `.diagnostics`, `.corpus_digest()`.
`ordering.flatten_order(result)` is deterministic stream-then-order.

`util` helpers: `canonical_json`, `pretty_json`, `sha256_bytes/text/file`,
`stable_id`, `write_json_atomic`, `write_jsonl_atomic`, `read_json`,
`read_jsonl`, `iter_jsonl`, `append_jsonl_durable`, `validate_active_relpath`,
`assert_no_symlink_components`, `ScopeError`, `ConfigError`.

`sqlsplit` helpers: `split_native(text)` (faithful native splitter returning
`Statement` with text/offsets/lines), `split_inner_statements(text,start,end)`,
`mask_sql_comments(text)`, `LineIndex`.

Exit codes (all CLI/modules): `0` ok, `1` check/verification failure,
`2` invalid argument/config/unknown ID, `3` stale/missing index or artifact,
`4` blocked (eligibility/approval/verification/recovery refusal),
`5` verification infrastructure unavailable.

## Value and selector objects

`Value` (JSON object):
```
{"kind":"literal"|"null"|"default"|"expression"|"variable"|"unknown",
 "value_type":"number"|"string"|"boolean"|"hex"|"other"|null,
 "value":"<canonical literal text/decoded string>"|null,
 "raw":"<original SQL token/expression>"|null,
 "ref":"<variable or column name for symbolic values>"|null}
```
Numbers keep their literal text (never JSON floats). Strings are decoded
MariaDB escapes for comparison; `raw` preserves original token. SQL NULL is
`kind:"null"`, absent/default is `kind:"default"`, arithmetic/functions are
`kind:"expression"` with `ref`/`raw`.

`Selector` (JSON object):
- `exact_single_key`: `table`, `key_columns`, `key_values` (list[Value],
  matching key_columns length), `evidence:"schema"`, `key_kind:"primary"|"unique"`,
  `raw`.
- `exact_composite_key`: same with >1 `key_columns`.
- `finite_key_set`: `table`, `key_columns`, `value_sets` (bounded list of
  value lists), `truncated:bool`, `original_count:int`, `raw`, `evidence`.
- `range`: `table`, `key_columns`, `predicate_raw`, `evidence`.
- `predicate`: `table`, `where` (AST or null), `columns`, `raw`,
  `equality_columns`, `in_values`, `evidence:"where"|"schema"`.
- `join_derived`, `subquery_derived`, `all_rows`, `unknown` with `table`,
  `raw`/`reason`, optional `columns`/`source_tables`.

## `parser.py` (owner A06)

```
def parse_migration(migration: DiscoveredMigration, cfg: Config,
                    schema: Any = None) -> dict
```
Reads the one active file, returns:
```
{"migration": {guard_form, ledger_ids, markers, encoding, has_bom,
   line_ending, statement_count, inner_statement_count, operation_count,
   effective_operation_count, unresolved_count, parse_status, diagnostics},
 "operations": [Operation, ...], "diagnostics": [...]}
```
Operation required keys: `id` (use `model.operation_id(path, statement_ordinal,
operation_ordinal, kind)`), `migration_id`, `path`, `database`, `stream`,
`statement_ordinal` (1-based native top-level), `operation_ordinal` (1-based
within native statement; wrapper ops ordinal 1; inner chunks sequential),
`role` (`preamble|wrapper|guard|effective`), `effective` (bool), `kind`,
`table`, `target_database` (default migration database; qualified db
overrides), `alias`, `writes`, `reads`, `assignments`, `insert`, `selector`,
`condition`, `parse_status` (`parsed|partial|unresolved`), `confidence`
(`static_exact|static_conditional|static_symbolic|unresolved`), `raw_excerpt`
(<=240 chars), `source` (`start_line,end_line,start_offset,end_offset,
statement_sha256`), `flags` (list), `diagnostics` (list), `ddl` (dict|null),
`schema_key_evidence` (filled by schema).

`kind` vocabulary: `drop_procedure`, `create_procedure`, `call`,
`session_setting`, `control`, `ledger_guard`, `ledger_select`,
`ledger_insert`, `update`, `insert`, `insert_select`, `replace`, `delete`,
`create_table`, `alter_table`, `drop_table`, `truncate`, `create_index`,
`drop_index`, `set_variable`, `prepare`, `execute`, `deallocate`,
`transaction`, `other`, `unresolved`.

Required behavior:
- Wrapper statements are indexed as non-effective ops; every native statement
  gets at least one op. The CREATE PROCEDURE body is split with
  `split_inner_statements`; guard/ledger/control chunks are non-effective ops,
  actual body SQL statements are `role:"effective", effective:true` with
  condition `{"type":"ledger_guard","guard_form":..., "ledger_id":...}`.
- Every discovered file appears in output even when all statements are
  unresolved; unknown/unsupported SQL produces an unresolved op with preserved
  source span and diagnostic, never silently skipped.
- Parse UPDATE (SET assignments, WHERE, ORDER/LIMIT, aliases, multi-table
  flagged `multi_table`), DELETE, INSERT/INSERT IGNORE/INSERT SELECT/REPLACE/
  ON DUPLICATE KEY UPDATE, DDL CREATE TABLE/ALTER/DROP/TRUNCATE/INDEX, SET
  vars/NAMES, PREPARE/EXECUTE/DEALLOCATE dynamic SQL, transactions, other.
  Multi-row INSERT expands at most `cfg.max_insert_rows` rows and sets
  `insert.rows_truncated=true`, `insert.row_count` actual count; IN lists cap
  at `cfg.max_in_values` with `truncated=true`.
- `writes`: `[{table,columns,action}]`; `reads`:
  `[{table,columns,source}]`; `assignments`: `[{column,value,target_table,
  ordinal}]` for UPDATE/SET/INSERT SET; `insert`: `{columns,rows,row_count,
  rows_truncated,mode,ignore,replace,on_duplicate_key_update,select_raw}` or
  null; `selector` raw shape as above (schema refines exactness).
- DDL `ddl` structure: `{action, table, temporary, if_exists, if_not_exists,
  create_table:{columns:[{name,type,nullable,default,auto_increment}],
  primary_key, unique_keys:[{name,columns}], keys:[{name,columns}],
  foreign_keys:[{name,columns,ref_table,ref_columns}]}|null,
  alter_specs:[...]}`.
- Strings: MariaDB backslash escapes and doubled quotes; backticks; `--` with
  whitespace, `#`, block comments, executable comments flagged; handles
  semicolons in strings/comments reliably (not regex-only).

## `schema.py` (owner A04)

```
def build_schema_catalog(cfg: Config) -> dict
def load_schema_catalog(cfg: Config, *, rebuild: bool=False) -> dict
class SchemaState:
    @classmethod
    def from_catalog(cls, catalog: dict) -> "SchemaState"
    def for_database(self, database: str) -> "SchemaState"
    def refine_operation(self, op: dict) -> None
    def apply_operation(self, op: dict) -> None
    def resolve_key(self, database: str, table: str) -> dict | None
    def snapshot_digest(self) -> str
```
Catalog is canonical JSON keyed by database (`world|characters|logon|logs`) ->
tables -> `{name, columns:[{name,type,nullable,default,auto_increment}],
primary_key:[...], unique_keys:[{name,columns}], keys:[...],
foreign_keys:[{name,columns,ref_table,ref_columns}], source:"baseline"|"migration"}`.
Baseline extraction: parse `sql/characters.sql`, `sql/logon.sql`,
`sql/logs.sql`; for world stream `sql/turtle/world_full_*.7z` via `tar -xOf`
with only `CREATE TABLE` DDL parsed (no baseline rows kept/indexed); missing
baseline yields diagnostics, not a fatal error. Never record data rows.
`refine_operation` sets exact selectors when WHERE equals the table primary or
unique key (all columns, literal values), finite key sets for IN on key, range
otherwise predicate; for INSERT derives `row_keys`/selector when key columns
present and rows not truncated; keeps non-key selectors `predicate`/`all_rows`/
`subquery_derived`/`join_derived` with evidence fields. Never invent keys from
column names without schema evidence. `apply_operation` updates schema for
CREATE/DROP/ALTER/TRUNCATE DDL and records `schema_version`/diagnostics.

## `lineage.py` (owner A07)

```
def build_lineage(operations: list[dict], dependencies: list[dict] | None = None,
                  cfg: Config | None = None) -> dict
```
Returns `{"entries":[...], "overrides":[...], "final_assignments":[...],
"stats":{...}, "diagnostics":[...]}`. Entries are chronological per
database/table/record key/column with event type (`insert|update|replace|
delete`), `migration_id`, `operation_id`, `sequence`, `column`, `value`,
`action` (`set|arithmetic|default|delete|insert`), `scope` (`proven_record|
broad`), `key_columns/key_values/key_signature`, `condition`, `evidence`,
`source`, `notes`. Preserve every intermediate write (including same-value
repeats and reinserts). Overrides are adjacent write edges per proven
record/column with kinds `sequential_override`, `same_value_rewrite`,
`possible_override`, `delete_reinsert`, `contradictory_write` only with
evidence of violated invariant/expectation; attach `intervening_read` and
`intervening_read_ops`. `final_assignments` gives latest known static write
per proven record/column and explicit evidence (`static_conditional`, not
runtime observed). Unresolved/broad writes remain explicit coverage gaps.

## `dependencies.py` (owner A09)

```
def build_dependencies(operations: list[dict], schema_catalog: dict | None = None,
                       cfg: Config | None = None) -> dict
```
Returns `{"dependencies":[...], "diagnostics":[...], "stats":{...}}`.
Edge fields: `id`, `type` (`read_after_write|write_after_read|write_after_write|
schema_dependency|foreign_key_possible|subquery_read|trigger_possible`),
`from_operation`, `to_operation`, `from_migration`, `to_migration`,
`database`, `table`, `columns`, `selector`, `provenance`
(`proven|possible|unresolved`), `confidence`, `reason`. Streams are
independent unless a qualified cross-database target/read exists. Must scale to
~225k real operations using streaming/last-writer indexes (no all-pairs blowup).

## `conflicts.py` (owner A08)

```
def load_suppressions(cfg: Config) -> dict
def build_findings(operations: list[dict], lineage: dict,
                   dependencies: list[dict] | list[dict]?,
                   cfg: Config, *, today: str | None = None) -> list[dict]
```
Findings fields: `id` (`model.finding_id`), `category`, `severity`
(`info|low|medium|high`), `confidence`, `title`, `explanation`,
`involved_operations`, `involved_migrations`, `source_locations`,
`suggested_review`, `suppressed` (bool), `suppression` (object|null),
`database`, `table`, `columns`, `metadata`. Categories include
`sequential_override`, `same_value_rewrite`, `repeated_assignment`,
`potential_overlap`, `contradictory_write`, `delete_update_conflict`,
`delete_reinsert`, `duplicate_insert`, `schema_order_hazard`,
`unresolved_operation`, `dynamic_sql_unresolved`, `trigger_possible`,
`coverage_gap`. Suppressions file `tools/migration_index/suppressions.json`
(`{"schema_version":1,"suppressions":[{"finding_id"|"match":{...},
"rationale","owner","expires"}]}`). Suppressed findings remain present and
visible with `suppressed:true`; expired/malformed suppression is a diagnostic
and does not suppress. Never infer gameplay wrongness from differing values.

## `eligibility.py` (owner A19)

```
def load_eligibility(cfg: Config) -> dict
def validate_eligibility(data: dict, cfg: Config) -> list[str]
def assess_file(relpath: str, sha256: str, cfg: Config, data: dict | None = None,
                *, today: str | None = None) -> dict
def assess_paths(paths: list[tuple[str,str]], cfg: Config) -> dict
```
Eligibility manifest `tools/migration_index/eligibility.json`, schema
`{"schema_version":1,"migrations":{relpath:{native_id,database,sha256,status:
"unreleased-confirmed"|"applied"|"distributed"|"unknown",evidence,
owner_attestation:{actor,date,statement},supported_deployment_scope,
upgrade_compatibility:{checked:bool,starting_points:[...],
contains_id:bool,placement_dependencies:str},assessed_at,expires?}}}`.
Default/missing entry => blocked (`unknown`). Only `unreleased-confirmed` with
matching SHA-256, valid owner attestation, and proven upgrade compatibility
(`checked:true, contains_id:false, placement_dependencies` proving no
supported start depends on original placement) is eligible. No force/override
flag. Expired or hash-mismatched attestations block. `assess_file` returns
`{"eligible":bool,"status":...,"reasons":[...],"evidence":{...},
"attested_sha256":...}`.

## `consolidation.py` and `editing.py` (owner A17)

`consolidation.py`:
```
def audit_candidates(operations, lineage, dependencies, findings, cfg, *,
                     eligibility=None, filters=None) -> dict
def build_candidate(...) helpers
def build_plan_from_candidates(candidate_ids, strategy, cfg, *, target=None,
                               new_id=None, reason=None, expected_differences=None,
                               actor_label=None) -> dict
def build_edit_plan(relpath, patch_text_or_path, reason, cfg, *,
                    expected_differences=None) -> dict
def plan_digest(plan: dict) -> str
def load_plan(plan_id, cfg) -> dict
def save_plan(plan, cfg) -> Path   # state_dir/plans/<plan_id>.json
```
Candidate fields: `id` (`model.candidate_id`), `type` (`fully_superseded_file`,
`partially_superseded_file`, `exact_duplicate`, `same_value_rewrite`,
`merge_candidate`, `correction_chain`, `manual_review`), `classification`,
`proof_status` (`proven|unresolved|blocked`), `status` (`detected|proven|
eligible|blocked|unresolved`), `database`, `table`, `key_columns`,
`key_values`, `columns`, `files`, `involved_operations`, `lineage`,
`original_sql`, `proposed_edit` (structured edit ops), `source_spans`,
`dependency_edges`, `eligibility` (per-file assess result), `confidence`,
`risks`, `estimated_reduction` {files, statements}, `required_verification`,
`recommendation`, `blockers`, `reason`. Strategies: `prune`, `remove-file`,
`combine` (`--target`), `split` (`--new-id`), batch candidate list. Plan fields:
```
{plan_id, plan_kind:"consolidation"|"manual-edit"|"semantic-change"|
 "rollback", schema_version, tool_version, created_at, target_head,
 active_corpus_digest, config_fingerprint, schema_fingerprint,
 runner_fingerprint, candidate_ids, strategy, target, files:[{path,action:
 "modify"|"delete"|"create", before_sha256, after_sha256, patch, edits}],
 affected_paths, before_hashes, after_hashes, intended_effects,
 expected_differences (manifest or []), eligibility_evidence,
 dependency_analysis, verification_requirements, verification_required:
 bool, rollback_feasibility, owner_reason, approval_scope:"single-plan-bound",
 plan_digest, created_by}
```
`plan_digest = sha256(canonical plan without "plan_digest")`. Any edit to SQL,
eligibility, runner/config/schema or plan changes digest. `save_plan` writes
under `state_dir/plans/<plan_id>.json` (rollback plans same dir with plan_kind
rollback). Manual edits use patch format `git diff --no-index`-compatible
unified diff from `editing.build_file_patch`; strict exact context only.

`editing.py`:
```
def build_file_patch(path: str, before: bytes | None, after: bytes | None) -> str
def apply_unified_patch(path: str, before: bytes, patch_text: str) -> bytes
def materialize_plan(plan: dict, read_current) -> dict[str, bytes | None]
def validate_plan_files(plan, cfg) -> list[dict]  # scope/symlink/hash checks
def prune_assignment_text(sql_bytes: bytes, operation_source: dict,
                          assignment_ordinals: list[int]) -> bytes
```
Lossless edits preserve BOM, CRLF/LF, comments, attribution, and unrelated
bytes. Remove only selected SET assignments or whole obsolete statements/files;
combine/split require eligible target/source and native identity/order proof.
No real SQL may be edited by tests except inside temp fixture repos.

## `history.py`, `transaction.py`, `rollback.py` (owner A18)

`history.py`:
```
class History:
    def __init__(self, cfg: Config)
    journal_path, blobs_dir, transactions_dir, manifests_dir
    def ensure_initial_snapshot(cfg, discovery, *, actor_label="system") -> dict | None
    def append_event(event_type, **fields) -> dict
    def events() -> list[dict]
    def verify() -> dict  # {"ok":bool,"errors":[...],"events":int,...}
    def transaction(tx_id) -> dict | None
    def put_blob(data: bytes) -> str; get_blob(sha) -> bytes; has_blob
    def record_drift(cfg, discovery) -> dict | None
```
Journal `maintenance_history/history.jsonl`, append-only hash chain: `seq`
(1-based), `event_id`, `prev_event_hash`, `event_hash`, UTC `timestamp`,
`transaction_id`, `event_type` (`initial_snapshot`, `verified`, `prepared`,
`applied`, `committed`, `aborted`, `recovered`, `rolled_back`,
`observed_drift`), `actor_label`, `reason`, `plan_digest`, `source_head`,
`before_corpus_digest`, `after_corpus_digest`, `affected_paths`,
`before_blobs`, `after_blobs`, `original_migration_ids`, `new_migration_ids`,
`order`, `candidate_ids`, `verification_digest`, `approval`, `rollback_of`,
history schema/tool version. `event_hash = sha256(canonical event without
event_hash)`; event_id derived from seq+hash; genesis prev = 64 zeros. Blobs
content-addressed full exact bytes under `blobs/sha256/<sha>`. Initial snapshot
stores manifest hashes (not all 61MB blobs); full before/after blobs are
captured for every affected path before each managed transaction. Missing
preimages are reported honestly as absent. History survives index regeneration;
never place backups in active migrations.

`transaction.py`:
```
def apply_plan(plan_id, approve_digest, cfg, *, actor_label="owner",
               reason=None) -> dict
def recovery_status(cfg) -> dict
def recovery_restore(transaction_id, cfg, *, actor_label="owner") -> dict
```
`apply_plan`: verifies plan digest equals `approve_digest` exactly (no agent
approval; caller-supplied owner approval label required), fresh eligibility,
clean affected paths matching before hashes, no incomplete transaction, valid
bound verification evidence (fixture synthetic accepted only when
`cfg.fixture_mode`; otherwise MariaDB disposable evidence required), active
lock (`state_dir/lock` exclusive create), stages files under
`state_dir/staging`, stores full before/after blobs, appends durable
`prepared`, applies controlled replacements/deletions, appends `applied`,
regenerates canonical index and verifies corpus digest/runner inventory/history
consistency, appends `committed` or rolls back and appends `aborted`.
Crash injection is supported for tests via `MIGRATION_INDEX_CRASH_AT`
(`after_prepare`, `mid_apply`, `after_apply_before_commit`,
`after_commit_before_cleanup`) raising `SystemExit(90)` at the boundary. On
failure restore exact preimages, remove only files created by tx, rebuild
index, append failure evidence. Unrelated edits on other paths are preserved.
Recovery refuses to overwrite later external edits; `recovery_restore` only
recovers an incomplete transaction and restores validated exact bytes;
idempotent; `recovery_status` is read-only.

`rollback.py`:
```
def build_rollback_plan(transaction_id, cfg) -> dict  # saves plan via consolidation.save_plan
def apply_rollback(plan_id, approve_digest, cfg, *, actor_label="owner") -> dict
```
Rollback is a new linked transaction (`rollback_of`), LIFO default; older
transaction allowed only when no later transaction overlaps affected paths,
migration IDs, tables/dependencies/schema; otherwise blocked with conflict
report and ordered-rollback/compensating-patch recommendation. Restores exact
before bytes, restores deleted files, deletes created-by-tx files only if
unchanged, verifies current hashes match tx after hashes, blocks if external
edits or deployed migration identities conflict, requires fresh verification
evidence and exact digest approval, records journal `rolled_back` events, and
rebuilds index. Never executes SQL against a database.

## `verification.py` (owner A10)

```
def load_profile(path, cfg) -> dict
def preflight_profile(profile, cfg) -> list[str]  # errors; fail closed
def verify_plan(plan, profile_path, cfg) -> dict   # writes bound evidence; exit semantics via exceptions/result
def verify_active_corpus(profile_path, cfg) -> dict
def load_verification(plan_digest, cfg) -> dict | None
```
Profile TOML/JSON: `kind:"mariadb-disposable"|"fixture"`, `disposable:true`,
`host` local only (`127.0.0.1|localhost|::1`), port, user, `password_env` (env
var name; never inline password), database prefix `mi_verify_` enforced,
baseline paths (default schema dumps in cfg), client executable `mariadb`
(default) and optional `runner_mode:"mangosd"|"client-emulation"`.
Reject non-local host, production-like DB names, `disposable != true`, missing
credentials env, missing client binary, MySQL server (must `SELECT VERSION()`
contain MariaDB). Never shell=True; never log secrets. `kind:"fixture"` is
allowed only when `cfg.fixture_mode`; records `verification_kind:
"fixture-synthetic"`, `runtime_verified:false`, validates static plan hashes/
expected differences only and must NEVER be labeled MariaDB runtime evidence.
MariaDB harness loads baseline into two isolated databases, applies original
and candidate active corpus (native order/checksums), compares canonical schema
and row multisets/keys/constraints/triggers/routines/events/auto-increment,
checks expected-differences manifest (empty for pure consolidation), records
baseline hash/JVMs?/server version/SQL mode/collation/config/migration
checksums/observation granularity, captures static-vs-runtime mismatches.
Writes `state_dir/verifications/<plan_digest>.json` (atomic) bound to
`plan_digest`, `verification_digest`, `config_fingerprint`,
`active_corpus_digest`, profile/env fingerprint, `verified`, evidence. On
unavailable infrastructure returns clear error and nonzero exit (5), never
writes verified evidence.

## `storage.py` (owner A05)

```
def build_index(cfg: Config, *, write_sqlite: bool = True,
                rebuild_schema: bool = False) -> dict
def load_index(cfg: Config) -> dict   # validates manifest + loads JSONL lazily
def check_index(cfg: Config) -> dict  # stale/malformed/scope/drift; no writes
def coverage_report(cfg: Config) -> dict
def query_* helpers used by CLI or generic sqlite/jsonl access
```
Pipeline: discover -> parse each migration (per stream, schema evolves in
native order using `schema.SchemaState`) -> build dependencies -> lineage ->
findings -> coverage -> manifest/artifacts atomically. Artifacts under
`cfg.generated_dir`: `manifest.json`, `migrations.jsonl`, `operations.jsonl`,
`dependencies.jsonl`, `findings.jsonl`, `coverage.json`, optional
`lineage.jsonl`, `overrides.jsonl`, `consolidation_candidates.jsonl`,
`consolidation_report.json`, `schema_catalog.json`, `index.sqlite` (derived
cache, normally ignored). `manifest.json` includes input fingerprint
(path->sha256), corpus digest, config/ordering/parser fingerprints, counts,
scope diagnostics, artifacts sha256/bytes (excluding manifest itself and
sqlite), and `schema_catalog_sha256`. Failed build never replaces a valid
index (write to temp/staging and swap after validation). `check_index` detects
stale active file hashes/new/missing eligible files, malformed JSON/JSONL,
schema mismatch, runner inventory mismatch, scope violations (nested excluded
files are not read) and returns `{"ok":bool,"errors":[...],"warnings":[...]}`.
SQLite is a disposable query cache only; rebuild deterministically from JSONL.

## `cli.py`, `reporting.py` (owner A11)

Single entry point: `python -B tools/migration_index/mi.py ...` or
`PYTHONPATH=tools/migration_index python -B -m migration_index ...`.
Implement all section 8 + section 17 commands:
`build`, `check`, `stats`, `list --database`, `table --database --table`,
`record --database --table --key col=val ... [--column] [--limit --offset]`,
`column --database --table --column`, `explain --operation ID`,
`overrides --database`, `conflicts [--severity]`, `dependencies --migration ID`,
`coverage`, `verify --profile PATH [--plan ID]`,
`consolidation audit [--output PATH] [--database/--table/--key/--file/
--candidate-type]`, `consolidation show CANDIDATE_ID`,
`consolidation plan --candidate ID --strategy prune|remove-file|combine|split
[--target FILE] [--new-id ID] [--expected-differences PATH] [--reason TEXT]
[--batch IDs...]`, `edit plan --file FILE --patch PATCH --reason TEXT`,
`plan show PLAN_ID`, `plan verify PLAN_ID --profile PROFILE`,
`plan apply PLAN_ID --approve-digest DIGEST [--actor LABEL]`,
`history list`, `history show TX`, `history diff TX`, `history verify`,
`rollback plan TX`, `rollback verify PLAN_ID --profile PROFILE`,
`rollback apply PLAN_ID --approve-digest DIGEST [--actor LABEL]`,
`recovery status`, `recovery restore TX`.
Global options `--config PATH`, `--repo-root PATH`, `--json`; human output
default. JSON envelope `{"schema_version":1,"command":..., ...}`; stable
ordering; pagination/limits; clear errors on stderr; exit codes above. `plan
apply`/`rollback apply`/`recovery restore` mutate only via assigned APIs and
must show plan/diff and require exact digest. `check` never modifies files.

## `documentation.py` (human-readable catalogue generator)

```
def load_category_map(path=None) -> dict
def generate_docs(cfg, *, verify_index=True, category_map_path=None) -> dict
def verify_docs(cfg, *, category_map_path=None) -> dict
def query_docs_migration(cfg, query) -> dict
def query_docs_category(cfg, category) -> dict
def query_docs_history(cfg) -> dict
```

Read-only consumer of canonical index artifacts, permanent maintenance ledger
and state plan/verification metadata; never parses SQL independently, never
scans active directories directly and never opens excluded historical
directories. Writes deterministic Markdown under
`docs/database/migration-index/catalogue/` with `generated_manifest.json`
(ownership + input fingerprint over index/ledger/state/category map). Refuses
stale index (`stale_index`, exit 3), invalid ledger (`invalid_ledger`) and
unowned files in the generated directory (`unowned_generated_file`, exit 4);
publishes via staging + tested swap and never modifies SQL, manual docs or the
ledger. `verify_docs` is read-only and returns errors for stale inputs,
modified/missing/unexpected generated files, migration/category/transaction
reconciliation mismatches and broken links. CLI subcommands:
`docs generate`, `docs verify`, `docs migration <ID_OR_PATH>`,
`docs category <CATEGORY>`, `docs history`. Category mapping lives in
[`category_map.json`](category_map.json).

## Tests (all owners + A13/A20)

`tools/migration_index/tests/` with `unittest` (stdlib). Each module owner
writes focused `tests/unit/test_<module>.py`; A13 owns `tests/support.py`,
`tests/integration/`, `tests/regression/`, `tests/fixtures/`; A20 owns
`tests/unit/test_apply_recovery.py` and adversarial approval/rollback tests;
A15 owns `tests/unit/test_security.py`; A12 owns workflow/benchmark and
reproducibility test. Run with:
`PYTHONPATH=tools/migration_index python -B -m unittest discover -s tools/migration_index/tests -p "test_*.py"`.
Real-corpus tests must never mutate `sql/migrations`; fixtures use temp dirs
with `.migration-index-fixture` + `tools/migration_index/config.toml`
(`fixture_mode = true`) or construct `Config(repo_root=tmp, fixture_mode=True)`.
