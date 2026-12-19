# Migration index data model

This document defines the canonical artifacts, IDs, value/selector objects,
evidence levels, provenance, deterministic serialization rules, derived SQLite
cache, and the separation between the derived index and durable maintenance
history. Field requirements are also expressed in
`tools/migration_index/schemas/*.schema.json`; the frozen module contracts are
in [`INTERFACES.md`](../../../tools/migration_index/INTERFACES.md).

## 1. Canonical serialization and determinism

- **Canonical JSON:** UTF-8 text, sorted object keys, compact separators
  (`","`, `":"`), `ensure_ascii=False`, `allow_nan=False`, numbers never emitted
  as NaN/Infinity. JSONL files are LF-terminated one canonical JSON object per
  line. Digests (`plan_digest`, `event_hash`, fingerprints) hash the canonical
  compact JSON/text.
- **JSON documents** (`manifest.json`, `coverage.json`, `schema_catalog.json`,
  plans, verification evidence, reports) are deterministic sorted-key UTF-8 JSON
  with LF newlines; `write_json_atomic` writes sorted pretty JSON or canonical
  compact JSON.
- **No volatile data in canonical artifacts:** no wall-clock timestamps,
  absolute filesystem paths or machine names. Relative POSIX-style paths are
  used (for example `sql/migrations/20260101000000_world.sql`).
- **Volatile/durable data is separate:** plans and verification evidence carry
  `created_at`/`generated_at` and live in `state/`; the maintenance journal
  carries UTC timestamps and lives in `maintenance_history/`.
- **Atomic writes:** files are written to a temp file in the destination
  directory, flushed/`fsync`ed and atomically replaced (`os.replace`). A failed
  build never replaces a valid index. Journal appends are durable (`fsync`).

## 2. Identifiers

`util.stable_id(prefix, *parts, length=16)` computes
`sha256("\x1f".join(str(part) ...))[:16]` and returns `f"{prefix}_{digest}"`.

| Entity | ID rule | Example shape |
| :--- | :--- | :--- |
| Migration | `<native_id>_<database>` where database is the stream | `20260101000000_world` |
| Operation | `stable_id("op", path, statement_ordinal, operation_ordinal, kind)` | `op_<16 hex>` |
| Finding | `stable_id("find", category, *parts)` | `find_<16 hex>` |
| Consolidation candidate | `stable_id("cand", kind, *parts)` | `cand_<16 hex>` |
| Dependency edge | `stable_id("dep", dep_type, from_operation, to_operation, *parts)` | `dep_<16 hex>` |
| Plan | `plan_<...>` saved at `state/plans/<plan_id>.json` | `plan_...` |
| Event | derived from `seq` + `event_hash` | string |
| Native migration IDs | 14-digit filename prefix; same ID may exist in two streams because ledgers are per database | `20240107103630` |

Content/path/ordinal derivation means IDs are stable across rebuilds as long as
the inputs are unchanged. Native IDs are not globally unique across database
streams; always qualify with the stream/database.

## 3. Value and Selector objects

### Value

```json
{
  "kind": "literal | null | default | expression | variable | unknown",
  "value_type": "number | string | boolean | hex | other | null",
  "value": "<canonical literal text or decoded string> | null",
  "raw": "<original SQL token/expression> | null",
  "ref": "<variable or column name for symbolic values> | null"
}
```

- Numbers keep their literal text; JSON floats are never used for SQL numbers.
- Strings are decoded for comparison using MariaDB backslash and doubled-quote
  escapes; `raw` preserves the original token.
- SQL `NULL` is `kind: "null"`; absent/default is `kind: "default"`;
  arithmetic/functions are `kind: "expression"` with `ref`/`raw`.

### Selector

`selector.type` is the discriminator:

| Type | Meaning and fields |
| :--- | :--- |
| `exact_single_key` | One key column matched by a literal: `table`, `key_columns`, `key_values` (list of `Value`, matching `key_columns` length), `evidence: "schema"`, `key_kind: "primary" | "unique"`, `raw`. |
| `exact_composite_key` | Same as above with more than one `key_columns`. |
| `finite_key_set` | IN-list on a key: `table`, `key_columns`, `value_sets` (bounded list of value lists), `truncated: bool`, `original_count: int`, `raw`, `evidence`. |
| `range` | Key range predicate: `table`, `key_columns`, `predicate_raw`, `evidence`. |
| `predicate` | General WHERE: `table`, `where` (AST or null), `columns`, `raw`, `equality_columns`, `in_values`, `evidence: "where" | "schema"`. |
| `join_derived` | Values depend on joined tables: `table`, `raw`, optional `columns`/`source_tables`. |
| `subquery_derived` | Values depend on a subquery: `table`, `raw`, optional `columns`/`source_tables`. |
| `all_rows` | Full-table write/delete (no narrower selector): `table`, `raw`/`reason`. |
| `unknown` | Insufficient information: `table`, `raw`/`reason`, optional `columns`/`source_tables`. |

Schema refinement rules:

- `exact_single_key` / `exact_composite_key` are assigned only when the WHERE
  clause equals the table's primary or unique key (all key columns with literal
  values) using schema evidence. Keys are never invented from column names.
- An IN-list on a key becomes `finite_key_set` capped by `max_in_values`
  (default 256) with `truncated` and `original_count`.
- Non-key WHERE clauses stay `range`/`predicate`; non-key insert/update sources
  stay `predicate`/`all_rows`/`subquery_derived`/`join_derived`/`unknown` with
  evidence fields.
- INSERT derives `row_keys`/selector when key columns are present and rows are
  not truncated.

## 4. Evidence levels, provenance and conditions

`EVIDENCE_LEVELS` in the model:

| Level | Meaning |
| :--- | :--- |
| `static_exact` | Exact static key/value determined from literal SQL and schema/unique key evidence. |
| `static_conditional` | Static but conditioned on the native ledger guard (and/or other static conditions); not runtime observed. |
| `static_symbolic` | Values or targets involve variables/expressions/symbols not statically resolved. |
| `runtime_observed` | Observed in a runtime verification/execution environment; not produced by static parsing alone. |
| `unresolved` | Syntax/data not resolved statically; preserved with spans and diagnostics. |

- `operation.confidence` uses the static/unresolved subset:
  `static_exact | static_conditional | static_symbolic | unresolved`.
- Every effective stored-procedure body operation is conditional on the native
  ledger guard (`condition: {"type":"ledger_guard","guard_form":...,"ledger_id":...}`)
  and is therefore conditional until runtime observed. `final_assignments` carry
  explicit `static_conditional` evidence, not runtime observation.
- Dependency `provenance` is `proven | possible | unresolved`.
- Lineage `scope` is `proven_record` or `broad`; `broad` writes remain explicit
  coverage gaps.
- Differing values alone never prove a gameplay bug; static evidence is
  decision support, not gameplay proof.

## 5. Generated artifacts (`tools/migration_index/generated/`)

### `manifest.json`

Required/observed fields:

- `schema_version` (const 1), `tool_version` (`0.1.0`), `parser_version`
  (`1.0`), `ordering_policy` (`native_cmake_glob_lexicographic_v1`).
- `config_fingerprint` (sha256 of canonical config fields).
- `input_fingerprint`: active relative path -> SHA-256 for the indexed corpus.
- `corpus_digest`: deterministic digest over sorted active relative paths and
  file SHA-256 values.
- `counts`: `files`, `bytes`, `statements`, `inner_statements`, `operations`,
  `effective_operations`, `unresolved_operations`, `dependencies`, `findings`.
- `streams`: per-stream summary; `scope`: scope/ineligible/ignored/diagnostics
  summary.
- `schema_catalog_sha256`.
- `artifacts`: map of artifact name -> `{sha256, bytes}`, excluding
  `manifest.json` itself and `index.sqlite`.

### `migrations.jsonl`

One record per discovered active migration file. Required fields (from
`migration.schema.json` and model):

`id` (`<native_id>_<database>`), `native_id`, `database` (world|characters|
logon|logs), `stream`, `path` (`sql/migrations/<name>`), `sha256`, `bytes`,
`runner_discovered` (true), `runner_order` (1-based per stream),
`guard_form` (`count_if_v0 | if_not_exists | none | other`), `ledger_ids`,
`markers`, `statement_count`, `inner_statement_count`, `operation_count`,
`effective_operation_count`, `unresolved_count`, `parse_status`
(`parsed | partial | unresolved`), `encoding`, `line_ending`
(`crlf | lf | mixed | none | other`), `has_bom`, `diagnostics`.

### `operations.jsonl`

One record per indexed operation (wrapper, guard, effective body statement,
etc.). Required fields:

`id`, `migration_id`, `path`, `database`, `stream`, `statement_ordinal`
(1-based native top-level statement), `operation_ordinal` (1-based within the
native statement; wrapper ops ordinal 1, inner chunks sequential), `role`
(`preamble | wrapper | guard | effective`), `effective` (bool), `kind`, `table`,
`target_database` (defaults to the migration database; qualified database
overrides), `alias`, `writes`, `reads`, `assignments`, `insert`, `selector`,
`condition`, `parse_status` (`parsed | partial | unresolved`), `confidence`
(`static_exact | static_conditional | static_symbolic | unresolved`),
`raw_excerpt` (max 240 chars), `source`
(`start_line`, `end_line`, `start_offset`, `end_offset`, `statement_sha256`),
`flags` (list), `diagnostics` (list), `ddl` (object or null),
`schema_key_evidence` (filled by schema refinement), `evidence` and
`assignment_values`/`values` where provided.

`kind` vocabulary: `drop_procedure`, `create_procedure`, `call`,
`session_setting`, `control`, `ledger_guard`, `ledger_select`, `ledger_insert`,
`update`, `insert`, `insert_select`, `replace`, `delete`, `create_table`,
`alter_table`, `drop_table`, `truncate`, `create_index`, `drop_index`,
`set_variable`, `prepare`, `execute`, `deallocate`, `transaction`, `other`,
`unresolved`.

Sub-objects:

- `writes`: `[{table, columns, action}]`.
- `reads`: `[{table, columns, source}]`.
- `assignments`: `[{column, value, target_table, ordinal}]` for UPDATE/SET/INSERT
  SET.
- `insert`: `{columns, rows, row_count, rows_truncated, mode, ignore, replace,
  on_duplicate_key_update, select_raw}` or null. Multi-row INSERT expands at
  most `max_insert_rows` (default 256) rows and sets `rows_truncated: true` with
  the actual `row_count`.
- `ddl`: `{action, table, temporary, if_exists, if_not_exists,
  create_table: {columns: [{name, type, nullable, default, auto_increment}],
  primary_key, unique_keys: [{name, columns}], keys: [{name, columns}],
  foreign_keys: [{name, columns, ref_table, ref_columns}]} | null,
  alter_specs: [...]}`.
- `source`: lines are 1-based; offsets index the active file; `statement_sha256`
  binds the span to exact statement bytes.

Multi-table UPDATE is flagged with `multi_table`. Unsupported/unknown SQL
becomes an unresolved operation with preserved source span and diagnostics,
never silently skipped; every discovered file appears even if all statements are
unresolved.

### `dependencies.jsonl`

Edges with fields: `id`, `type`
(`read_after_write | write_after_read | write_after_write | schema_dependency |
foreign_key_possible | subquery_read | trigger_possible`), `from_operation`,
`to_operation`, `from_migration`, `to_migration`, `database`, `table`,
`columns`, `selector`, `provenance` (`proven | possible | unresolved`),
`confidence`, `reason`.

Streams are independent unless a qualified cross-database target/read exists.
Dependency construction scales to the full real corpus by streaming/last-writer
indexes rather than all-pairs comparison.

### `lineage.jsonl`

`build_lineage` returns:

- `entries`: chronological per database/table/record key/column write events,
  with event type (`insert | update | replace | delete`), `migration_id`,
  `operation_id`, `sequence`, `column`, `value`, `action`
  (`set | arithmetic | default | delete | insert`), `scope`
  (`proven_record | broad`), `key_columns`/`key_values`/`key_signature`,
  `condition`, `evidence`, `source`, `notes`. Every intermediate write is
  preserved, including same-value repeats and reinserts.
- `overrides`: adjacent write edges per proven record/column with kinds
  `sequential_override`, `same_value_rewrite`, `possible_override`,
  `delete_reinsert`, `contradictory_write` (only with evidence of a violated
  invariant/expectation); includes `intervening_read` and
  `intervening_read_ops` where applicable.
- `final_assignments`: latest known static write per proven record/column with
  explicit `static_conditional` evidence (not runtime observed).
- `stats` and `diagnostics`; unresolved/broad writes remain explicit coverage
  gaps.

The generated artifact `lineage.jsonl` holds entries; `overrides.jsonl` holds
override records.

### `findings.jsonl`

Findings: `id`, `category`, `severity` (`info | low | medium | high`),
`confidence`, `title`, `explanation`, `involved_operations`,
`involved_migrations`, `source_locations`, `suggested_review`, `suppressed`
(bool), `suppression` (object or null), `database`, `table`, `columns`,
`metadata`.

Categories include `sequential_override`, `same_value_rewrite`,
`repeated_assignment`, `potential_overlap`, `contradictory_write`,
`delete_update_conflict`, `delete_reinsert`, `duplicate_insert`,
`schema_order_hazard`, `unresolved_operation`, `dynamic_sql_unresolved`,
`trigger_possible`, `coverage_gap`.

Suppressions live in `tools/migration_index/suppressions.json`:

```json
{
  "schema_version": 1,
  "suppressions": [
    {
      "finding_id": "find_...",
      "match": {"category": "...", "...": "..."},
      "rationale": "required non-empty text",
      "owner": "required non-empty text",
      "expires": "YYYY-MM-DD or null"
    }
  ]
}
```

Each entry requires either `finding_id` or `match`, plus `rationale` and
`owner`. Suppressed findings remain present and visible with
`suppressed: true`; expired or malformed suppressions produce a diagnostic and
do not suppress. Expiry is evaluated against the build/query date. Never infer
gameplay wrongness from differing values.

### `coverage.json`

Fields: `schema_version` (1), `files` (denominator/numerator coverage),
`statements` (denominators), `operations` (counts), `unresolved` (counts),
`construct_counts` (by kind/construct), `limitations` (list of limitation
records). Coverage distinguishes "no matching rows/operations for the query"
from "index coverage is incomplete" by exposing unresolved/partial operations,
broad/unresolved selectors and truncation counts. If a query returns no match,
check `coverage` and `explain`/`diagnostics` to see whether the data exists but
is unresolved/truncated rather than absent.

### `consolidation_candidates.jsonl` and `consolidation_report.json`

- Candidate record fields: `id` (`cand_<hex>`), `type`
  (`fully_superseded_file | partially_superseded_file | exact_duplicate |
  same_value_rewrite | merge_candidate | correction_chain | manual_review`),
  `classification`, `proof_status` (`proven | unresolved | blocked`), `status`
  (`detected | proven | eligible | blocked | unresolved`), `database`, `table`,
  `key_columns`, `key_values`, `columns`, `files`, `involved_operations`,
  `lineage`, `original_sql`, `proposed_edit` (structured edit operations),
  `source_spans`, `dependency_edges`, `eligibility` (per-file assess result),
  `confidence`, `risks`, `estimated_reduction` (`{files, statements}`),
  `required_verification`, `recommendation`, `blockers`, `reason`.
- `consolidation_report.json` summarizes the candidate audit (candidate
  references, metadata and diagnostics). Do not copy candidate or override
  totals from this document; generate them with `build`/`consolidation audit`
  and read the actual generated report for a given corpus state.

### `schema_catalog.json`

Canonical JSON keyed by database -> table ->
`{name, columns: [{name, type, nullable, default, auto_increment}],
primary_key: [...], unique_keys: [{name, columns}], keys: [...],
foreign_keys: [{name, columns, ref_table, ref_columns}],
source: "baseline" | "migration"}`. Baseline DDL is extracted from
`sql/characters.sql`, `sql/logon.sql`, `sql/logs.sql` and only `CREATE TABLE`
DDL from `sql/turtle/world_full_*.7z`; no baseline rows are stored.

### `index.sqlite`

Optional disposable query cache derived only from the canonical JSONL
artifacts. It is not canonical, not listed in `manifest.json`, normally ignored
and can be deleted/rebuilt deterministically.

## 6. Input manifests and configuration

### `config.toml`

Sections: `[paths]` (`migrations_rel = "sql/migrations"`,
`generated_rel`, `history_rel`, `state_rel`, `schemas_rel`, `eligibility_rel`,
`suppressions_rel`, `schema_catalog_rel`), `[schema]`
(`world_schema_archive_glob`, `baseline_schema_files` for characters/logon/logs),
`[parser]` (`max_insert_rows`, `max_in_values`, `max_display_rows`), `[safety]`
(`fixture_mode = false`). `Config` computes `config_fingerprint` over canonical
non-absolute fields; `fixture_mode = true` is rejected in a Git checkout and
requires `.migration-index-fixture`.

### `eligibility.json`

Fail-closed deployment eligibility manifest. Schema:
`{"schema_version": 1, "migrations": {<active relpath>: {...}}}` with entry
fields `native_id`, `database`, `sha256`, `status`
(`unreleased-confirmed | applied | distributed | unknown`), `evidence`,
`owner_attestation {actor, date, statement}`, `supported_deployment_scope`,
`upgrade_compatibility {checked, starting_points, contains_id,
placement_dependencies}`, `assessed_at`, optional `expires`.

Missing manifest or missing entry means **blocked** (`unknown` assumption). Only
`unreleased-confirmed` with matching SHA-256, valid owner attestation, supported
scope (`solo-gm-realm`), valid dates/expiry and proven upgrade compatibility
(`checked: true`, `contains_id: false`, affirmative `placement_dependencies` such
as `no supported starting point depends on original placement`) is eligible. Any
byte change invalidates the hash binding. There is no force flag. Full reason
codes and validation behavior are documented in
[deployment-safety.md](deployment-safety.md).

## 7. Generated catalogue manifest and reports

The human-readable catalogue lives in `docs/database/migration-index/catalogue/` and is controlled
by `generated_manifest.json`:

- `schema_version`, `generator` (`migration-index-docs`), `generator_version` (`1`),
  `category_map_version`, `category_map_sha256`.
- `input_fingerprint` + `inputs`: canonical binding to index (`corpus_digest`, `config_fingerprint`,
  `input_fingerprint`, parser/tool/schema/ordering), permanent ledger (`present`, journal SHA-256,
  event/transaction counts) and state (`plans`/`verifications` SHA-256 and counts).
- `counts` (`migrations`, `operations`, categories, transactions, generated files), report maps
  (`migration_reports`, `category_reports`, `transaction_reports`, `history_reports`) and
  owned-file `files` map (`sha256`, `bytes`, `kind`). The manifest itself is not listed in `files`;
  every other file under `catalogue/` must be listed for regeneration/verification ownership
  validation. Manual documentation outside `catalogue/` is not owned or touched.
- Report contents derive from canonical evidence labels only; runtime/live-deployment status is not
  invented. Generated reports are read-only recommendations/audit evidence, never approvals.

## 8. Plans, verification evidence and history

### Plan (`state/plans/<plan_id>.json`)

Required fields: `plan_id`, `plan_kind`
(`consolidation | manual-edit | semantic-change | rollback`), `schema_version`,
`tool_version`, `created_at`, `target_head`, `active_corpus_digest`,
`config_fingerprint`, `schema_fingerprint`, `runner_fingerprint`,
`candidate_ids`, `strategy`, `target`, `files` (each `{path, action:
"modify" | "delete" | "create", before_sha256, after_sha256, patch, edits}`),
`affected_paths`, `before_hashes`, `after_hashes`, `intended_effects`,
`expected_differences` (manifest or `[]`), `eligibility_evidence`,
`dependency_analysis`, `verification_requirements`, `verification_required`
(bool), `rollback_feasibility`, `owner_reason`,
`approval_scope: "single-plan-bound"`, `plan_digest`, `created_by`.

`plan_digest = sha256(canonical plan without "plan_digest")`. Any edit to SQL,
eligibility, runner/config/schema or the plan changes the digest. Manual edit
patches use `git diff --no-index`-compatible unified diff from
`editing.build_file_patch` with strict exact context only.

### Verification evidence (`state/verifications/<plan_digest>.json`; active corpus: `active-<corpus_digest>.json`)

Fields: `schema_version`, `tool_version`, `plan_digest`, `verification_digest`,
`verification_kind` (`mariadb-disposable | fixture-synthetic`),
`runtime_verified` (bool), `verified` (bool), `config_fingerprint`,
`active_corpus_digest`, `profile_fingerprint`, `environment`, `mismatches`,
`generated_at`, plus recorded baseline hash, server version, SQL mode,
collation/config, migration checksums and observation granularity where
available. Evidence is bound to the plan/config/corpus/profile; fixture evidence
is only allowed when `fixture_mode` is active, records `runtime_verified: false`
and never counts as MariaDB runtime evidence. Unavailable infrastructure yields
exit 5 and no verified evidence.

### Maintenance journal (`maintenance_history/history.jsonl`)

Append-only hash-chained events. Fields: `seq` (1-based), `event_id`,
`prev_event_hash` (genesis = 64 zeros), `event_hash`, UTC `timestamp`,
`transaction_id`, `event_type` (`initial_snapshot | verified | prepared |
applied | committed | aborted | recovered | rolled_back | observed_drift`),
`actor_label`, `reason`, `plan_digest`, `source_head`,
`before_corpus_digest`, `after_corpus_digest`, `affected_paths`,
`before_blobs`, `after_blobs`, `original_migration_ids`, `new_migration_ids`,
`order`, `candidate_ids`, `verification_digest`, `approval`, `rollback_of`,
history schema/tool version.

`event_hash = sha256(canonical event without event_hash)`; `event_id` is derived
from `seq` + hash; `prev_event_hash` links each event to the previous one.
Blobs are full exact bytes at `maintenance_history/blobs/sha256/<sha>`;
transaction manifests live under `transactions/` and `manifests/`. The initial
snapshot stores manifest hashes only (not all baseline file blobs); every managed
transaction captures exact before/after blobs for affected paths. Missing
preimages are reported honestly as absent.

### History vs index separation

The generated index (`generated/`) is **derived** and regenerable from the
current active corpus and config; deleting it and rebuilding is normal. The
maintenance history (`maintenance_history/`) is **durable evidence** of managed
transactions, drift observations and rollback lineage. History survives index
regeneration and is never replaced by `build`. Plans and verification evidence
in `state/` bind approvals to exact content; stale state does not authorize a
changed plan or corpus. Backups/blobs are never placed inside active
`sql/migrations` (the native runner globs all direct `*.sql` files there).
