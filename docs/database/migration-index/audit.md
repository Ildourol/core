# A01 Repository and Scope Audit

Read-only audit of the active `sql/migrations` corpus and repository tooling conventions for the migration-index assignment. Scope was limited to top-level regular files directly under `sql/migrations` plus the referenced source, build, docs, skill, and test files. `sql/old_migrations` was treated as an excluded sibling directory and was not enumerated, opened, parsed, or executed. No SQL was run against any database.

## 1. Repository identity, initial state, and tooling

| Field | Observed |
| :--- | :--- |
| Repository root | `C:\Users\Admin\AntigravityProfiles\Projects Twow\Turtle wow core\core` |
| Remote | `origin` = `https://github.com/Ildourol/core.git` (fetch and push) |
| Branch | `main` |
| HEAD | `2ae2161153a7e2dd4a95d4bcae09ae5182f73e4e` |
| HEAD commit | `docs: record Herzeleid 1992010/a5b8d75 audit and ports` (`Ildourol`, 2026-12-19T02:35:45+01:00) |
| Initial git status | `## main...origin/main [ahead 11]` from `git status --short --branch`; `git status --porcelain=v1` was empty (clean working tree) before any audit work |
| Ahead/behind | `git rev-list --count origin/main..HEAD` = `11` |
| Python | `Python 3.12.10` (`python --version`) |

### Observed tooling conventions

- **Database migration model:** `AGENTS.md:100-118` describes a full dump followed by `sql/migrations` applied once each in name order; world, characters, logon, and logs databases exist; an applied migration is never edited and corrections use a new file; migrations should be safe to run twice. `AGENTS.md:20-31` points to `docs/turtle-port/verify_all.py`, including `verify_compat.py` and `docs/turtle-port/compatibility.json`.
- **Port skill and checklist:** `.claude/skills/port-tortoise/SKILL.md:150-154` specifies `sql/migrations/YYYYmmddHHMMSS_<world|characters|logon|logs>.sql` and self-registration in `migrations`; `.claude/skills/port-tortoise/SKILL.md:56-57` forbids editing applied migrations. `.claude/skills/port-tortoise/references/audit-and-port-checklists.md:86-100` documents the timestamp/suffix naming, `-- turtle-dump: on top` marker, `add_migration` wrapper, and the two guard forms; lines 109-114 describe the compatibility checks and disposable-database replay expectation.
- **Fast preflight:** `docs/turtle-port/verify_all.py:11-39` runs, in order, `git diff --check`, `python -B -m unittest discover -s docs/turtle-port -p test_*.py`, `check_world_snapshot.py`, `verify_docs.py`, and `verify_compat.py`. Tests use standard-library `unittest` classes and focused test methods (`docs/turtle-port/test_verify_docs.py:52-154`; `docs/turtle-port/test_verify_compat.py:55-375`).
- **Compatibility checker:** `docs/turtle-port/verify_compat.py:1-12` checks changed/untracked C++ and migration SQL; it resolves the default base to `origin/main` when available (`977-982`), collects tracked changes plus untracked files (`930-944`), and selects migration paths with `is_migration_path` (`65-72`) and filename regex `^([0-9]{14})_(world|characters|logon|logs)\.sql$` (`26`). Migration lint requires the `add_migration` wrapper and guard (`826-870`), balanced SQL quotes (`904-905`), and runs an in-memory SQLite sanity check on SQLite-compatible pure DDL/DML (`630-823`, `910-911`).
- **Docs verifier and verification guide:** `docs/turtle-port/verify_docs.py:13-20` validates links in documented Markdown files (`77-107`) and the master-doc layout lock (`282-307`); `docs/turtle-port/verification.md:44-65` documents the snapshot check and disposable-database migration replay. `docs/turtle-port/check_world_snapshot.py:12-51` parses `migrations` ledger inserts and enforces 14-digit `_world.sql` IDs (`77-109`).
- **CI SQL workflow:** `.github/workflows/pr-sql-check.yaml:1-50` exists for SQL changes and uses a `mysql:5.6` service container plus `.github/scripts/` preparation/export scripts. The scripts were not executed or audited here.
- **Generated migration list:** `CMakeLists.txt:197-198` includes `cmake/generators/migrations_list.h.cmake`; that generator uses `file(GLOB ... "${CMAKE_SOURCE_DIR}/sql/migrations/*.sql")` and writes `src/shared/migrations_list.h` (`cmake/generators/migrations_list.h.cmake:1-31`). `src/shared/migrations_list.h` exists (26,198 bytes), is ignored by `.gitignore:117-119` (`git check-ignore -v` matched `.gitignore:119`), is not tracked (`git ls-files --error-unmatch` failed), and is present in `git ls-files --others --ignored --exclude-standard`. It is generated and must not be treated as a tracked source file.
- **Migration authoring helpers:** `sql/make_migration.py`, `sql/make_migration.ps1`, `sql/make_migration.bat`, and `sql/touch_migration.sh` exist under `sql/` and generate the `add_migration` wrapper template; they target `migrations/<timestamp>_world.sql`. They were not executed.

### Commands and method observed

- Identity/state: `git status --short --branch`, `git status --porcelain=v1`, `git rev-parse HEAD`, `git branch --show-current`, `git remote -v`, `git log -1 --format=...`, `git rev-list --count origin/main..HEAD`, `python --version`.
- Header/git checks: `git ls-files --error-unmatch src/shared/migrations_list.h`, `git check-ignore -v src/shared/migrations_list.h`, `git ls-files --others --ignored --exclude-standard -- src/shared/migrations_list.h`.
- File inspection: `Get-Content`, `Get-ChildItem`, and `rg -n` on `AGENTS.md`, `src/shared/Database/Database.cpp`, `src/shared/Database/Database.h`, `src/mangosd/Master.cpp`, `src/realmd/Main.cpp`, `src/mangosd/mangosd.conf.dist.in`, `CMakeLists.txt`, `cmake/generators/migrations_list.h.cmake`, `docs/turtle-port/`, `.claude/skills/port-tortoise/`, `.github/workflows/pr-sql-check.yaml`, `.gitignore`, and active `sql/migrations/` files.
- Inventory/content checks: read-only inline Python 3.12.10 scripts run with `python -B -` (some with `-X utf8`) using `os.scandir`/`pathlib` on `sql/migrations` only. These counted bytes, encodings, BOMs, line endings, names, duplicate IDs/hashes, header arrays, and token/signal matches; they did not modify files or query a database.

## 2. Active corpus inventory: `sql/migrations` only

The top-level directory contains 1,297 entries: **1,297 regular files**, 0 subdirectories, and 0 other entry types.

| Metric | Observed value |
| :--- | :--- |
| Top-level files / SQL / non-SQL | 1,297 / 1,294 / 3 |
| Non-SQL files | `README`, `merge.sh`, `merge.bat` |
| Total bytes (all top-level files) | 61,707,884 |
| SQL bytes | 61,706,075 |
| Non-SQL bytes | 1,809 |
| SQL size | min 459, max 4,915,732, average 47,686.3, median 4,550.5 bytes |
| Empty files | 0 |
| Filename pattern | `^([0-9]{14})_(world|characters|logon|logs)\.sql$` for SQL; 0 malformed SQL names; all 1,294 IDs are 14 digits |
| Duplicate filenames (case-insensitive) | 0 |
| Exact duplicate content groups (SHA-256) | 0 |

Per-database native migration counts:

| Stream | Files |
| :--- | ---: |
| `world` | 1,254 |
| `characters` | 22 |
| `logon` | 11 |
| `logs` | 7 |
| **Total** | **1,294** |

### Duplicate native ID across streams

- **1** duplicate native ID across streams: `20240107103630` exists as both `sql/migrations/20240107103630_world.sql` (1,047 bytes) and `sql/migrations/20240107103630_logon.sql` (1,401 bytes).
- There are 0 duplicate IDs within a single stream. The duplicate is not a collision in the runtime runner because each database has its own array/`migrations` table, but a bare-ID index key would collide.
- The `logon` file defines `rbac_*` tables; the `world` file is a separate world migration with the same timestamp.

### Encoding and line endings

- **Encoding:** all 1,297 files (1,294 SQL + 3 non-SQL) decode as strict UTF-8. UTF-8 BOM count: **0**. Non-UTF-8 count: **0**. NUL-containing text count: **0**.
- **Line endings** were measured from raw bytes without universal-newline conversion:
  - SQL (1,294): **1,246 CRLF-only**, **46 LF-only**, **2 mixed**.
  - Non-SQL (3): **3 CRLF-only**.
  - All files (1,297): **1,249 CRLF-only**, **46 LF-only**, **2 mixed**, **0 no-newline**, **0 bare-CR-only**.
- Mixed-ending files:
  - `20210628233951_world.sql`: 62 CRLF + 1 LF.
  - `20261216231000_world.sql`: 1 CRLF + 40 LF.

### Largest files

| File | Bytes |
| :--- | ---: |
| `20221107183131_world.sql` | 4,915,732 |
| `20230318055341_world.sql` | 4,322,272 |
| `20220610151831_world.sql` | 3,114,268 |
| `20230428142729_world.sql` | 2,961,652 |
| `20210805151355_world.sql` | 2,895,722 |
| `20260719070919_world.sql` | 2,882,857 |
| `20230319062327_world.sql` | 2,528,812 |
| `20230325122106_world.sql` | 1,817,268 |
| `20230125042234_world.sql` | 1,048,641 |
| `20221016093616_world.sql` | 1,042,540 |

### Non-SQL files and README discrepancies

| File | Bytes | Role/content observed |
| :--- | ---: | :--- |
| `sql/migrations/README` | 473 | Format notes; lines 5-18 require `YYYYmmddHHMMSS_database.sql` and say the first line must be `INSERT INTO migrations`; line 10 lists only `characters`, `world`, `logon`, omitting `logs` |
| `sql/migrations/merge.sh` | 328 | Defines `merge()` and writes `<prefix>_db_updates.sql` by concatenating `*_${prefix}.sql`; invokes `merge` for `characters`, `logon`, `logs`, `world`; deletes zero-size files (not executed) |
| `sql/migrations/merge.bat` | 1,008 | Appends `*_world.sql`, `*_characters.sql`, `*_logon.sql`, `*_logs.sql` into `*_db_updates.sql` files (not executed) |

The repository's current wrapper convention differs from `README`'s stated first-line rule: `sql/migrations/README:16-18` says the first line must be `INSERT INTO migrations`, whereas all 1,294 active SQL files have `add_migration` wrapper markers (the registry insert is inside the procedure body, e.g. `20260524000947_world.sql:1-8`), and `verify_compat.py:826-837` requires that wrapper. The README's stream list also omits `logs`, which has 7 active files and runtime support.

## 3. Native runner discovery cross-check

`src/shared/migrations_list.h` was parsed as four `static const char *` arrays. Disk-to-list comparison:

| Stream | Disk files | List entries | Set difference | Order match | List duplicates |
| :--- | ---: | ---: | :--- | :--- | ---: |
| `MIGRATIONS_CHARACTERS` (`characters`) | 22 | 22 | None | Exact | 0 |
| `MIGRATIONS_WORLD` (`world`) | 1,254 | 1,254 | None | Exact | 0 |
| `MIGRATIONS_LOGON` (`logon`) | 11 | 11 | None | Exact | 0 |
| `MIGRATIONS_LOGS` (`logs`) | 7 | 7 | None | Exact | 0 |
| **Total** | **1,294** | **1,294** | **None** | **Exact** | **0** |

- All 1,294 SQL files in the active root are runner-discovered and appear in the generated header in the same lexicographic filename/ID order as disk. The 3 non-SQL files are not runner-discovered.
- The header is ignored/untracked and generated (`CMakeLists.txt:197-198`, `cmake/generators/migrations_list.h.cmake:1-31`). Its arrays contain the cross-stream duplicate `20240107103630` once in `MIGRATIONS_WORLD` and once in `MIGRATIONS_LOGON`, matching disk.
- The generator's `file(GLOB ...)` has no `CONFIGURE_DEPENDS`; a new SQL file requires a CMake configure (or equivalent regeneration) to refresh `src/shared/migrations_list.h` even though the current header matches disk.

### Runtime checker source observations

- `src/shared/Database/Database.cpp:694-731` (`CollectMigrationDiff`) reads `SELECT * FROM migrations` into a `std::set<std::string> appliedMigrations`, compares each `char const**` list entry, records missing IDs, and returns remaining applied IDs as `extraMigrations`. `src/shared/Database/Database.h:280-281` declares `CheckRequiredMigrations` and `GetMissingRequiredMigrations`.
- `Database.cpp:734-747` `GetMissingRequiredMigrations` returns missing IDs in sorted order (from the `std::set`); `Database.cpp:749-777` `CheckRequiredMigrations` logs missing IDs and returns false (`758-766`), and logs a warning for extra IDs while returning true (`768-776`).
- `src/mangosd/Master.cpp:699-711` resolves the migrations directory from `Database.AutoUpdate.MigrationsDir` or candidates `sql/migrations`, `../sql/migrations`, `../../sql/migrations`; `713-724` maps `World` -> `world`, `Character` -> `characters`, `Login` -> `logon`, `Logs` -> `logs`.
- `Master.cpp:781-842` auto-applies missing migrations when `Database.AutoUpdate.Migrations.Enabled` is enabled: it iterates sorted missing IDs, opens `<migrationsDir>/<id>_<suffix>.sql` (`802-810`), splits with `SplitSqlStatements` (`814`; definition `518-696`), executes each statement with `DirectExecute` (`817-826`), and records the ID using `INSERT IGNORE INTO migrations` (`828-836`). It then calls `CheckRequiredMigrations` (`844`). `Master.cpp:847-860` invokes this for all four databases (`MIGRATIONS_WORLD`, `MIGRATIONS_CHARACTERS`, `MIGRATIONS_LOGON`, `MIGRATIONS_LOGS`).
- `SplitSqlStatements` (`Master.cpp:518-696`) handles an optional UTF-8 BOM (`525-531`), line/block comments, conditional comments (`533-571`, `637-668`), quoted strings with escapes/doubled quotes (`574-594`), and line-start `DELIMITER` directives (`597-635`), plus delimiter splitting (`678-686`).
- `src/realmd/Main.cpp:451-456` calls `CheckRequiredMigrations(MIGRATIONS_LOGON)` for the login database (no auto-apply loop there). `src/mangosd/mangosd.conf.dist.in:3483-3497` documents the auto-update switch and migration directory configuration, with both migration settings defaulting to disabled/empty.

## 4. Content-signal inventory (approximate, regex-based)

Method: all counts are over the 1,294 active SQL files. A comment/string masker blanked `--` and `#` line comments, `/* ... */` block comments, and single/double-quoted literals while preserving newlines and backticks. "Code-masked" means tokens found in that masked text (still including the `add_migration` wrapper and registry boilerplate). "Payload" additionally removes the standard bookkeeping: `INSERT ... INTO migrations ... VALUES (...);`, legacy guard `SET v = (SELECT COUNT(*) FROM migrations ...);`, `IF NOT EXISTS (SELECT 1 FROM migrations ...) THEN`, the `add_migration` procedure lifecycle statements, and `DELIMITER` lines. Raw-unmasked comparisons below show why masking matters. These are token/regex approximations, not a SQL parser; dynamic SQL string contents are intentionally masked and handled separately.

### Aggregate signal table

| Signal | Code-masked files / occurrences | Payload files / occurrences | Representative observed file(s) / note |
| :--- | ---: | ---: | :--- |
| `INSERT` (any) | 1,294 / 28,112 | 836 / 26,818 | `20260524000947_world.sql:11`; payload excludes 1,294 registry inserts |
| `INSERT IGNORE` | 10 / 30 | 10 / 30 | `20261217101300_world.sql:10-12` |
| `REPLACE` (any token/function) | 94 / 284 | 94 / 284 | `20261207043000_world.sql:15`; broader than `REPLACE INTO` |
| `REPLACE INTO` | 90 / 262 | 90 / 262 | `20261207043000_world.sql:15-19` |
| `UPDATE` (any) | 923 / 178,639 | 923 / 178,639 | `20241016091345_world.sql:11` |
| `DELETE` | 755 / 17,583 | 755 / 17,583 | `20220405061736_world.sql:12` |
| `INSERT ... SELECT` (same statement before `;`/5,000 chars) | 26 / 96 | 26 / 96 | `20261218130700_world.sql:9-13` |
| `ON DUPLICATE KEY UPDATE` | 0 / 0 | 0 / 0 | none observed |
| `CREATE TABLE` (optional `TEMPORARY`) | 28 / 39 | 28 / 39 | `20230904190328_world.sql:13-19` |
| `ALTER TABLE` | 61 / 144 | 61 / 144 | `20260426145511_logon.sql:11`; dynamic ALTERs hidden in strings are listed separately below |
| `DROP TABLE` (optional `TEMPORARY`) | 11 / 28 | 11 / 28 | `20260826140914_logs.sql:12` |
| `CREATE PROCEDURE` | 1,294 / 1,294 | 0 / 0 | wrapper `add_migration` only (e.g. `20260524000947_world.sql:3`) |
| `CALL` (any) | 1,294 / 1,294 | 0 / 0 | wrapper `CALL add_migration();` only (e.g. `20260524000947_world.sql:17`) |
| `DELIMITER` | 1,294 / 2,588 | n/a | wrapper directives; exactly 2 per file (`DELIMITER ??` and `DELIMITER ;`; e.g. `20260524000947_world.sql:2,16`) |
| `SET @user_var` | 289 / 2,081 | 289 / 2,081 | `20240620151038_world.sql:13-19` (`SET @NPC := 51835;`) |
| `SET @@system_var` | 0 / 0 | 0 / 0 | none observed |
| `PREPARE` | 1 / 92 | 1 / 92 | `20261218090000_characters.sql:16`; 92 includes 46 `PREPARE` statements and 46 `DEALLOCATE PREPARE` tokens |
| `EXECUTE` | 1 / 46 | 1 / 46 | `20261218090000_characters.sql:17` and repeated blocks |
| `DEALLOCATE PREPARE` | 1 / 46 | 1 / 46 | `20261218090000_characters.sql:18` and repeated blocks |
| Dynamic SQL proxy (`PREPARE` or `EXECUTE`) | 1 / 138 | 1 / 138 | only `20261218090000_characters.sql` (46 prepared `ALTER TABLE` command strings; 15,040 bytes) |
| Subquery (`(SELECT`) | 1,294 / 2,489 | 137 / 1,195 | payload example `20261218130700_world.sql:11-13`; all files contribute guard subqueries before payload stripping |
| `EXISTS (SELECT ...)` | 45 / 122 | 17 / 81 | `20261218130700_world.sql:11-13` |
| `JOIN` | 6 / 20 | 6 / 20 | `20261218170400_world.sql:10-14` |
| `STRAIGHT_JOIN` | 0 / 0 | 0 / 0 | none observed |
| Temporary table (`TEMPORARY TABLE`) | 1 / 9 | 1 / 9 | `20261206233000_world.sql:136-137, 158-161, 235-239, 257` |
| Explicit transaction (`START TRANSACTION`/`COMMIT`/`ROLLBACK`) | 1 / 2 | 1 / 2 | `20261215114000_world.sql:9,20` (`START TRANSACTION;` and `COMMIT;`) |
| `START TRANSACTION` | 1 / 1 | 1 / 1 | `20261215114000_world.sql:9` |
| `COMMIT` | 1 / 1 | 1 / 1 | `20261215114000_world.sql:20` |
| `ROLLBACK` | 0 / 0 | 0 / 0 | none observed |
| `SET autocommit` | 0 / 0 | 0 / 0 | none observed |
| `INSERT INTO migrations` registry | 1,294 / 1,294 | 0 / 0 | one per file, inside each `add_migration` body |
| `CALL add_migration()` | 1,294 / 1,294 | 0 / 0 | one per file |

Notes on definitions and observed edge cases:

- `BEGIN` is not counted as a transaction signal because stored-procedure bodies use `BEGIN`; explicit `START TRANSACTION`/`COMMIT`/`ROLLBACK` were counted instead. The sole explicit transaction example is `20261215114000_world.sql:9,20`; `BEGIN` appears throughout wrapper procedure bodies.
- `REPLACE` (94 files/284) is broader than `REPLACE INTO` (90 files/262), so 4 files/22 occurrences contain the token without `REPLACE INTO` (the broader row includes any REPLACE token/function).
- `20261218090000_characters.sql:15-18` and repeated blocks assign dynamic `ALTER TABLE ... ENGINE=InnoDB ...` SQL to `@sql`, then `PREPARE`/`EXECUTE`/`DEALLOCATE`; direct repetition counts in this 252-line file are 46 `SET @sql = ...` assignments, 46 `ALTER TABLE` strings, 46 `PREPARE stmt`, 46 `EXECUTE stmt`, and 46 `DEALLOCATE PREPARE stmt`. Because those statements sit inside string literals, the masked `ALTER TABLE` count does not include these 46 dynamic ALTERs. The file is the only observed dynamic-SQL/PREPARE user.
- `20261206233000_world.sql` is the only file with `TEMPORARY TABLE` tokens (9 occurrences) and also contributes payload subquery/JOIN-style work around temporary setup.
- There are no `/*! ... */` conditional executable comments in the active corpus (0 files); the masker treated `/* ... */` as comments generally.

### Raw regex false positives versus code-masked counts (verification samples)

| Signal | Raw files / occurrences | Code-masked files / occurrences | Sample masked-out false-positive hit |
| :--- | ---: | ---: | :--- |
| `PREPARE` | 14 / 124 | 1 / 92 | `20230326192729_world.sql:26` (`Prepare yourselves!` in text); quest prose in `20210712122654_world.sql:41` |
| `EXECUTE` | 7 / 72 | 1 / 46 | `20250526172904_world.sql:16` (`-- Bloodthirt and Execute`) |
| Dynamic SQL proxy | 20 / 196 | 1 / 138 | same prose/comment files as above |
| `JOIN` | 20 / 78 | 6 / 20 | `20230317162803_world.sql:1384` (`/join WorldEN` inside a localized string) |
| Transaction trio | 9 / 16 | 1 / 2 | URL path `/commit/` in comments at `20220224185216_world.sql:266` and `20220917141705_world.sql:840` |
| `REPLACE` (any) | 106 / 300 | 94 / 284 | `20230623091047_world.sql:18` (`-- Replace existing ...`) |
| `ALTER TABLE` | 62 / 190 | 61 / 144 | `20261218090000_characters.sql:15` dynamic SQL string literal; its DDL is intentionally hidden by masking and flagged via dynamic SQL instead |
| Other `CALL` (not `add_migration`) | 40 / 271 | 0 / 0 | all 40 files are prose/string hits, e.g. `20210619111607_world.sql:138` (`call themselves`), `20220224185216_world.sql:4024` (`Call to Arms: Alterac Valley`) |
| `INSERT` (any) | 1,294 / 28,134 | 1,294 / 28,112 | 22 comment/string occurrences removed by masking |
| `DELETE` | 757 / 17,689 | 755 / 17,583 | 2 files with comment/string occurrences removed |
| `UPDATE` (any) | 926 / 178,897 | 923 / 178,639 | 3 files with comment/string occurrences removed |

### Wrapper and guard observations

- All 1,294 files contain at least one `DROP PROCEDURE IF EXISTS add_migration`, one `CREATE PROCEDURE add_migration()`, one `CALL add_migration();`, two `DELIMITER` tokens, and one `INSERT INTO migrations` registry statement.
- `DROP PROCEDURE IF EXISTS add_migration` total occurrences are **2,586** across 1,294 files: 1,292 files have two occurrences, while **two files have only one** and omit the trailing drop: `20261212185117_world.sql` (lines 1-19; ends at `CALL add_migration();`) and `20261212194137_world.sql` (lines 1-19; same pattern). This is a direct observation from token counts, not a full `verify_compat.py` pass.
- Guard form distribution: `IF NOT EXISTS (SELECT 1 FROM migrations ...)` appears in **41** files (e.g. `20261217101300_world.sql:7-14`); legacy `DECLARE v`/`SET v = (SELECT COUNT(*) FROM migrations ...)` appears in **1,253** files (e.g. `20260524000947_world.sql:5-8`). The counts sum to 1,294; the two sets are disjoint (0 files have both, 0 have neither).
- `-- turtle-dump: on top` marker is present in **68** SQL files (e.g. `20261211150000_world.sql`, `20261212230700_world.sql`); this marker is documented in `.claude/skills/port-tortoise/references/audit-and-port-checklists.md:86-92` and `docs/turtle-port/compatibility.json:49-50,68-70`.

## 5. Scope and exclusions

- Non-recursive listing of `sql/` (only immediate entries; `old_migrations` was not entered) showed directories `custom`, `migrations`, `old_migrations`, `translations`, and `turtle`; top-level SQL files `characters.sql` (38,588 bytes), `logon.sql` (8,494), `logs.sql` (9,110); helper files `make_migration.bat`, `make_migration.ps1`, `make_migration.py`, `touch_migration.sh`. These are outside the active `sql/migrations` root for this audit.
- `sql/old_migrations` exists as an excluded sibling directory; it was not enumerated, opened, parsed, or executed. Data under `sql/custom`, `sql/turtle`, `sql/translations`, and top-level schema files were not included in the indexing inventory.
- `sql/migrations/merge.sh` and `merge.bat` generate `*_db_updates.sql` bundle files (e.g. `world_db_updates.sql`) that do not match the `<14-digit>_<stream>.sql` discovery pattern and are not runner-discovered. `.gitignore:112-115` explicitly ignores the four `<stream>_db_updates.sql` paths under `sql/migrations`. No such generated files were present in the active-root inventory; the scripts were not run.
- No active-root SQL file was missing from the runner list. Only the 3 non-SQL files (`README`, `merge.sh`, `merge.bat`) are runner-ineligible/inert for SQL discovery.

## 6. Prioritized risks and open questions for implementation

1. **High — dynamic SQL hidden in string literals.** `20261218090000_characters.sql` contains 46 dynamic `ALTER TABLE ... ENGINE=InnoDB` commands built in `@sql` and run via `PREPARE`/`EXECUTE`/`DEALLOCATE PREPARE` (`20261218090000_characters.sql:15-18` and repeated blocks). A comment/string-masked static scanner sees only 1 file / 46 EXECUTEs and 92 PREPARE tokens (including DEALLOCATE PREPARE), not the 46 DDL operations; the index design must either flag `dynamic_sql` or explicitly document that object-level static inventory is incomplete here.
2. **High — corpus scale and line endings.** 61.7 MB across 1,294 SQL files, with a 4.9 MB / 17,643-line largest file and 2 mixed-ending files (`20210628233951_world.sql`, `20261216231000_world.sql`). Streaming reads and byte/newline-aware parsing are required; repeated whole-corpus regex rescans are expensive and risk timeout/memory issues.
3. **Medium — wrapper/bookkeeping dominates raw token counts.** Every file contains `INSERT INTO migrations`, `CALL add_migration()`, `DELIMITER`, and guard subqueries; raw `INSERT` hits 1,294 files but payload INSERT hits 836, and guard subqueries account for all 1,294 raw subquery files versus 137 payload files. The index must separate wrapper/registry/guard metadata from payload DML/DDL and handle both guard forms (1,253 legacy + 41 `IF NOT EXISTS`).
4. **Medium — generated header is uncoupled from source control and CMake glob has no auto-reconfigure.** `src/shared/migrations_list.h` is ignored/untracked and generated by `file(GLOB ...)` without `CONFIGURE_DEPENDS` (`cmake/generators/migrations_list.h.cmake:1-4`); it currently matches disk exactly, but adding/removing migrations can leave a stale header unless CMake reconfigures. Tooling must not require the header to be committed or index it as source.
5. **Medium — duplicate ID across streams.** `20240107103630` exists in both `world` and `logon`; index keys should include the stream database or full filename, not the bare 14-digit ID. Runtime behavior is safe per-database because each database has separate arrays and `migrations` tables, but cross-stream reports can misjoin.
6. **Medium — wrapper exceptions and convention drift.** Two active files omit the trailing `DROP PROCEDURE IF EXISTS add_migration` (`20261212185117_world.sql`, `20261212194137_world.sql`), while `verify_compat.py:826-837` expects it for changed files. `README:16-18` also describes an obsolete first-line registry insert and omits the `logs` stream. Tools should follow actual wrapper/runtime conventions and report specific files rather than assuming every historical file is fully canonical.
7. **Low/medium — masking is mandatory for signal accuracy.** Raw regex without comment/string masking produced 13 false-positive files for `PREPARE`, 6 for `EXECUTE`, 14 for `JOIN`, 8 for transaction `COMMIT` URLs, and 40 files/271 hits for `CALL` in text; conversely masking hides dynamic DDL. Any implementation should distinguish raw, code-masked, and payload-level counts and label them as approximate until a real SQL parser is landed.
8. **Low — non-SQL bundle helpers in active root.** `merge.sh`/`merge.bat` and `README` are not runner SQL files; generated `*_db_updates.sql` files are ignored and runner-ineligible. Ensure indexing filters on the 14-digit stream pattern (and excludes generated bundle files) while retaining non-SQL file counts if inventory reporting requires them.

### Open questions

- Confirm whether the migration index scope should treat `logs` as a first-class fourth stream (observed active files and runtime support) despite the omission in `sql/migrations/README:10`.
- Decide how much dynamic SQL detail to expose: file-level `PREPARE`/`EXECUTE` flags only, or extraction of prepared statement targets/DDL from string expressions (not done by this audit).
- Should the index record local-only metadata such as `-- turtle-dump: on top` (present in 68 SQL files) and wrapper/guard style (legacy vs `IF NOT EXISTS`) as first-class fields?
- Should the two files with one `DROP PROCEDURE` be reported as warnings or treated as legacy data to preserve untouched? No historical migration was modified by this audit.
- For future parser validation, decide whether `verify_compat.py` changed-file linting (plus MySQL 5.6 CI) is the baseline compatibility oracle, or whether full-corpus lint/replay on disposable MariaDB is required. This audit ran no database replay and no full-corpus lint pass.

## Files written

- `docs/database/migration-index/audit.md` (this file only). No existing migration SQL, source, config, workflow, or other repository files were edited.
