# Synthetic migration_index test fixtures

All files here are tiny synthetic fixtures created for tests. They are **not**
real migration SQL and must never be executed against a database.

Layout:
- `schemas/`: baseline fixture schemas (`characters.sql`, `logon.sql`, `logs.sql`,
  `world_schema.sql`). `world_schema.sql` is wrapped as synthetic migration
  `20200101000000_world.sql` so key evidence is proven from migration DDL.
- `golden/correction_chain/`: three world migrations setting `creature_template.level`
  for entry 1001 to 20 -> 25 -> 30, with `expected.json`.
- `golden/lineage_variant/`: three world migrations setting entry 1001 level
  5000 -> 4500 -> 4800 (final 4800) used for lineage override checks.
- `partial_unrelated/`: one superseded level write in a file that also has
  unrelated health/loot fixes.
- `insert_created/`: rows created by INSERT then updated by later migration.
- `conditional_counterexample/`: later conditional write `WHERE level = 20`
  that is not a proven unconditional override.
- `arithmetic_update/`: later `level = level + 5` arithmetic write.
- `delete_reinsert/`: DELETE then REPLACE / INSERT ... ON DUPLICATE KEY UPDATE.
- `composite_null/`: composite primary key, SQL NULL assignment, NULL predicate,
  and a no-primary-key table (keys are never invented from column names).
- `intermediate_read/`: write A, then migration B reads the value, then write C;
  removing A is unsafe because B's read would change.
- `dynamic_unresolved/`: PREPARE/EXECUTE dynamic SQL and session variable.
- `unsupported_opaque/`: opaque statement and malformed SQL (spans preserved).
- `malformed/`: raw malformed inputs (runner-ineligible filename, uppercase stream,
  non-UTF8 bytes, non-SQL file). Tests copy them into temp fixture repos.
- `scope_excluded/`: sentinel SQL copied only into temporary excluded layouts
  (`sql/old_migrations`, archive dirs, nested dirs, unrelated roots) so tests can
  prove those paths are never opened/scanned. No `old_migrations` directory is
  stored in this fixture tree.

Fixture repositories are created only under `tempfile.TemporaryDirectory` with a
`.migration-index-fixture` marker and `fixture_mode = true` config.
