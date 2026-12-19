# Migration index limitations and non-claims

The index is static decision support. It helps a reviewer see what active
migrations write, in what order, with which evidence, and what remains
uncertain. It is not a SQL execution engine, not a database simulator, not a
MariaDB replacement, and not proof of gameplay correctness. Every limitation
below is intentional and must be reflected when interpreting results.

## 1. Parse gaps and unsupported syntax

- The parser recognizes the documented SQL statement vocabulary (`update`,
  `insert`, `insert_select`, `replace`, `delete`, DDL, `SET`, `PREPARE`/
  `EXECUTE`/`DEALLOCATE`, transactions, procedure wrapper/guard/ledger/control
  statements) and stores all other statements as `other` or `unresolved` with
  preserved source spans, raw excerpts and diagnostics.
- Unsupported or partially recognized syntax produces `parse_status: "partial"`
  or `"unresolved"` and `confidence: "unresolved"`. It is never silently
  skipped: every discovered file and statement remains accounted for in
  `operations.jsonl`, `coverage.json` and diagnostics. A `parse_status` of
  `unresolved` or `partial` means the affected operation's details are
  incomplete, not that the SQL is absent or harmless.
- The splitter mirrors the native `SplitSqlStatements` exactly rather than
  being a full MySQL/MariaDB grammar: it does not evaluate SQL mode
  (for example `NO_BACKSLASH_ESCAPES`), does not interpret `/*! ... */`
  executable comments (they are preserved and flagged), and treats `DELIMITER`
  conditions as the native runner does. Syntax that relies on server-side SQL
  modes or executable-comment evaluation can therefore be mis-split or
  unresolved relative to a particular server configuration.
- Multi-table UPDATEs are flagged (`multi_table`), aliases and qualified
  databases get limited handling, and complex expressions/functions are kept
  symbolic (`expression`/`variable`/`unknown`) rather than evaluated.
- `coverage.json` lists counts and limitation records so incomplete coverage is
  visible. A query result that returns nothing may simply mean the relevant
  operation is unresolved, partial, broad or truncated (see
  [usage.md](usage.md#no-match-vs-incomplete-coverage)).

## 2. Truncated expansion

- Multi-row INSERT expansion is capped by `parser.max_insert_rows` (default
  256). When the source has more rows, only the first bounded rows are expanded;
  `insert.rows_truncated` is `true` and `insert.row_count` records the actual
  source row count. Lineage, overrides, dependencies and findings may therefore
  under-represent rows beyond the cap.
- IN-lists on keys are capped by `parser.max_in_values` (default 256) in
  `finite_key_set` selectors with `truncated: true` and `original_count`.
- Row keys/selectors are derived for INSERT only when key columns are present
  and rows are not truncated, so truncated inserts cannot be treated as proven
  per-row writes.
- Display pagination (`max_display_rows`, `--limit`/`--offset` on `record`) is
  separate from these parser caps and only affects displayed rows.

## 3. Static conditional predictions

- Effective SQL inside the stored-procedure body executes only when the wrapper
  guard permits it. Static operations are modeled as conditional on the native
  ledger guard
  (`condition: {"type":"ledger_guard","guard_form":...,"ledger_id":...}`) and
  carry conditional/symbolic confidence rather than runtime observation.
- `final_assignments`, lineage, overrides and dependencies are static
  predictions of what the SQL would do under those guards. They do not prove
  what any realm's database currently contains, whether a migration's ledger row
  exists, or whether a guard/body actually ran.
- The two observed wrapper forms register the ledger ID before the body (legacy
  `count_if_v0`) or after the body (`if_not_exists`); the native runner adds no
  transaction. A failed `CALL` can leave partial DML and/or a ledger row
  depending on the wrapper form and storage engine. The index reports the
  statements, not the runtime outcome.
- `static_exact` selectors depend on schema/unique-key evidence from the catalog
  and replay of DDL in native stream order. If schema metadata is missing,
  altered by unmodeled DDL, or differs at runtime, selectors become
  predicate/broad/symbolic/unresolved rather than exact.
- Streams are independent; there is no global cross-database ordering. A
  dependency or override is proven only within the modeled stream/table/columns
  and evidence level; `possible`/`unresolved` provenance must be treated as
  requiring review.

## 4. Triggers, cascades, dynamic SQL and unmodeled database behavior

- Database triggers are not executed or interpreted. Dependency edges can flag
  `trigger_possible` where schema/operations suggest trigger involvement, but
  trigger bodies and their writes are not modeled as lineage.
- Foreign-key cascades (`ON DELETE`/`ON UPDATE`), stored routines/events,
  generated columns, session state, SQL-mode effects and server-side
  conditional comments are not simulated; dependency edges may be
  `foreign_key_possible`, `possible` or `unresolved`.
- Dynamic SQL (`PREPARE`/`EXECUTE`/`DEALLOCATE` and similar) is recorded as its
  own kind and flagged (`dynamic_sql_unresolved`; unresolved coverage gaps) but
  the dynamically constructed SQL text, targets and values are not resolved
  statically.
- Non-key WHERE predicates, joins and subqueries produce
  `range`/`predicate`/`join_derived`/`subquery_derived`/`all_rows`/`unknown`
  selectors rather than exact record keys; those writes remain broad coverage
  gaps and cannot be used to prove absence of other row changes.
- Cross-database qualified targets/reads are limited to what static SQL text
  exposes; module SQL, baseline dumps and `old_migrations` are outside scope and
  are never analyzed.

## 5. Schema baseline metadata caveats

- `schema_catalog.json` is auxiliary metadata for key/type evidence. It is built
  from baseline `CREATE TABLE` DDL in `sql/characters.sql`, `sql/logon.sql`,
  `sql/logs.sql` and from `sql/turtle/world_full_*.7z` (extracted via `tar -xOf`
  and parsed for only `CREATE TABLE` DDL). No baseline rows are read, stored or
  indexed; the world dump is not indexed as migration content.
- Missing baseline files/archive or unsupported extraction produce diagnostics,
  not a fatal error. Missing or incomplete baseline metadata can cause key
  information to be absent, so exact selectors are omitted rather than
  invented from column names.
- The shipped world dump is a snapshot with migrations applied up to its date;
  replaying later DDL in stream order refines the in-memory `SchemaState`, but
  DDL forms not parsed by the schema module, runtime schema differences, or
  MySQL-vs-MariaDB DDL nuances can leave catalog metadata stale or incomplete.
  The catalog is never a substitute for `SHOW CREATE TABLE` or a live database.
- The catalog carries `source: "baseline" | "migration"`; treat baseline-derived
  key assumptions as metadata evidence, not runtime proof.

## 6. Suppression expiry and malformed suppressions

- `tools/migration_index/suppressions.json` documents deliberate suppressions.
  Suppressed findings remain in `findings.jsonl` and query results with
  `suppressed: true` and the `suppression` object; they are not hidden.
- Expiry is evaluated against the build/query date. An expired suppression, an
  invalid/expired date, or a malformed suppression entry produces a diagnostic
  and **does not suppress** the finding. Suppressions never hide findings from
  history or audit; they only mark them.
- Per ADR 0001, the suppressions digest is recorded separately from canonical
  inputs; suppression changes should be reviewed explicitly rather than assumed
  to rewrite evidence. A suppression is an owner/reviewer rationale, not proof
  the underlying SQL is safe.

## 7. MariaDB runtime verification is separate and not executed by default

- The disposable MariaDB harness (`kind = "mariadb-disposable"`) is implemented
  but was not executed on the maintainer machine during this work: the
  environment audit observed no `mariadb`/`mysql` client or server. Any claim of
  real-repository verification requires an actual run with a local disposable
  MariaDB profile and saved evidence bound to the plan digest; absent that,
  treat runtime behavior as unverified.
- The fixture verification path (`kind = "fixture"`) is allowed only in
  disposable fixture repos (`fixture_mode = true` + `.migration-index-fixture`,
  refused in Git checkouts). It validates static hashes/expected differences
  and records `verification_kind: "fixture-synthetic"`,
  `runtime_verified: false`. It must **never** be labeled MariaDB runtime
  evidence.
- Unavailable verification infrastructure returns exit code `5` and writes no
  verified evidence. Existing CI jobs use a MySQL 5.6 container with merged
  `*_db_updates.sql` files through the `mysql` client, not the native C++ runner
  with compiled arrays/per-database ledgers/wrapper guards; CI passing does not
  prove native-runner or MariaDB behavior.
- Verification compares schemas/rows/constraints/etc. at the granularity the
  harness records, not gameplay behavior or client-visible outcomes.

## 8. No gameplay correctness proof

- The index can show that later SQL writes different values, repeats a write,
  inserts over an existing key, or has a schema/order hazard. It cannot decide
  whether the value is wrong for the game, whether the designer intended it, or
  whether a player-visible bug results. Differing values alone never prove a
  gameplay bug.
- `conflicts`, `overrides`, `final_assignments` and candidate recommendations
  are review signals with evidence labels and source spans. A reviewer/owner
  must inspect the SQL, schema, dependencies and runtime verification evidence
  (when actually run) and decide.
- `static_conditional`/`static_symbolic`/`unresolved` claims are not proof; a
  clean `check` only proves index integrity and freshness, not SQL correctness.

## 9. No ledger changes and no automatic SQL edits

- The tool never inserts, updates or deletes rows in any database's
  `migrations` table, and never executes SQL against a database as part of
  indexing, planning, history, apply or rollback. Only the opt-in disposable
  MariaDB verification harness talks to isolated `mi_verify_` databases.
- Never delete a `migrations` row (the native runner refuses to start when a
  compiled migration ID is missing). Consolidation/removal changes what existing
  and fresh realms need at startup; see [deployment-safety.md](deployment-safety.md)
  and [history-and-rollback.md](history-and-rollback.md) for deployment rechecks.
- Active migration SQL is never edited automatically. Manual/consolidation/
  rollback edits happen only through a saved digest-bound plan, bound
  verification evidence and the owner's exact digest approval. There is no force
  flag. Agents never approve their own destructive plan.
- Rollback of a managed file transaction does **not** undo SQL already applied
  to a realm's database; it restores active migration files and records linked
  history only.
- `sql/old_migrations` is never inspected, listed, opened, indexed or executed
  by this tool or by agents using it. Baseline dumps, module SQL and generated
  `*_db_updates.sql` merge files are outside the indexed corpus.
- No automatic baseline sealing/edit path for protected/applied migrations is
  implemented; correcting them requires a separate forward-correction workflow
  (new migration file and owner review), not pure consolidation.
