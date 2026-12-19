# Native migration runner audit (read-only)

## Scope and state

- Checkout: `C:\Users\Admin\AntigravityProfiles\Projects Twow\Turtle wow core\core`; branch `main`; `git rev-parse HEAD` = `2ae2161153a7e2dd4a95d4bcae09ae5182f73e4e`; `git status --short` was empty at the start of this audit.
- `src/shared/migrations_list.h` exists locally and is ignored by Git (`.gitignore:119`, `git check-ignore -v` reports `.gitignore:119:migrations_list.h src/shared/migrations_list.h`). It was read as an observed generated artifact, not edited.
- No file under `sql/old_migrations` was opened, read, parsed, listed recursively, or executed. No live database, SQL statement, build, CMake configure, or server runtime was started or tested. All findings below are from static source inspection plus read-only counting/reading of direct `sql/migrations/*.sql` files and tracked metadata.
- Local command availability observed: Python `3.12.10` is available; `Get-Command mysql,mariadb,mariadb-dump,docker,cmake,python -ErrorAction SilentlyContinue` returned only `python.exe`. Runtime SQL/database/build claims are therefore not made.

## 1. CMake migration-list generation

- Top-level `CMakeLists.txt:197-198` includes `cmake/generators/migrations_list.h.cmake` once at configure time, after the revision/progression generation and before `add_subdirectory(src)` (`CMakeLists.txt:329`).
- Generator `cmake/generators/migrations_list.h.cmake:1-4`:
  - `file(GLOB migrations RELATIVE "${CMAKE_SOURCE_DIR}/sql/migrations" "${CMAKE_SOURCE_DIR}/sql/migrations/*.sql")` is **non-recursive** and matches only direct `*.sql` files in `sql/migrations`.
  - There is no explicit `list(SORT ...)` in the generator and no `CONFIGURE_DEPENDS`; the generator consumes the order returned by `file(GLOB)` and the generated header is rewritten with `file(WRITE ...)` on each CMake configure.
- Grouping (`cmake/generators/migrations_list.h.cmake:6-10`):
  - Regex `^(.*)_(.*)\.sql$` is applied to each relative filename; `CMAKE_MATCH_1` is the migration id and `CMAKE_MATCH_2` is the suffix. Because the first `.*` is greedy, a multi-underscore filename splits at its last underscore.
  - For suffix `s`, the generator appends `\n\t"<id>",` to CMake variable `migrations_${CMAKE_MATCH_2}`. There is no validation that the suffix is one of the four known streams and no validation that the id is a 14-digit timestamp.
- Emitted header (`cmake/generators/migrations_list.h.cmake:12-31`):
  - Generated at `src/shared/migrations_list.h`; include guard `MIGRATIONS_LIST_H`; includes `<cstddef>`.
  - Emits exactly four arrays: `MIGRATIONS_CHARACTERS[]`, `MIGRATIONS_WORLD[]`, `MIGRATIONS_LOGON[]`, `MIGRATIONS_LOGS[]`, each terminated by `NULL`.
  - Suffixes other than `characters`, `world`, `logon`, `logs` accumulate in variables such as `migrations_updates` or `migrations_` and are never emitted or consumed.
- Consumers:
  - `src/mangosd/Master.cpp:68` includes `migrations_list.h`; `Master::_StartDB` (`src/mangosd/Master.cpp:847-867`) passes `MIGRATIONS_WORLD`, `MIGRATIONS_CHARACTERS`, `MIGRATIONS_LOGON`, `MIGRATIONS_LOGS` to `StartDB` in that order.
  - `src/realmd/Main.cpp:39` includes `migrations_list.h`; `StartDB` (`src/realmd/Main.cpp:451`) passes only `MIGRATIONS_LOGON` to `CheckRequiredMigrations`.
- Observed generated header (`src/shared/migrations_list.h`, read-only):
  - `MIGRATIONS_CHARACTERS[]`: 22 entries; `MIGRATIONS_WORLD[]`: 1,254 entries; `MIGRATIONS_LOGON[]`: 11 entries; `MIGRATIONS_LOGS[]`: 7 entries; total 1,294 entries.
  - All four arrays were in ascending lexicographic id order as observed. A read-only Python comparison found exact set equality with the 1,294 active direct files in `sql/migrations` (22 `characters`, 1,254 `world`, 11 `logon`, 7 `logs`), with no header-only or active-only ids at audit time.
  - Generator has no dependency declaration on `sql/migrations/*.sql`; adding/removing files changes the compiled list only when CMake configures again. `cmake` was not available locally, so no regeneration was run.

## 2. Runtime configuration and migration-directory resolution

- Documented defaults in `src/mangosd/mangosd.conf.dist.in:3472-3497`:
  - `Database.AutoUpdate.Enabled = 0` — module SQL auto-applier, tracking in `module_migrations`.
  - `Database.AutoUpdate.ModulesDir = ""` — module directory, auto-detected as `modules`, `../modules`, `../../modules`.
  - `Database.AutoUpdate.Migrations.Enabled = 0` — core SQL migration auto-applier, tracking in `migrations`.
  - `Database.AutoUpdate.MigrationsDir = ""` — core `sql/migrations` path.
- Core migration driver: `src/mangosd/Master.cpp:727-845` (`StartDB(const std::string&, DatabaseType&, char const**)`).
  - Gate is `sConfig.GetBoolDefault("Database.AutoUpdate.Migrations.Enabled", false)` at `src/mangosd/Master.cpp:781`.
  - Directory resolution `ResolveMigrationsDir()` at `src/mangosd/Master.cpp:699-711`:
    - If `Database.AutoUpdate.MigrationsDir` is non-empty, it returns that path only if `IsDirectory(configured)` is true; otherwise it returns an empty string and does **not** fall back to relative candidates.
    - If the config value is empty, it checks relative candidates in order: `sql/migrations`, `../sql/migrations`, `../../sql/migrations`, returning the first existing directory.
    - `IsDirectory` is defined at `src/mangosd/Master.cpp:482-491` (`GetFileAttributesA`/`FILE_ATTRIBUTE_DIRECTORY` on Windows; `stat`/`S_ISDIR` elsewhere). It checks existence only; it does not check readability or resolve a canonical path.
  - Suffix mapping `MigrationSuffixForDatabase(name)` at `src/mangosd/Master.cpp:713-724`: `"World"` -> `"world"`, `"Character"` -> `"characters"`, `"Login"` -> `"logon"`, `"Logs"` -> `"logs"`, anything else -> empty.
  - `Master::_StartDB` (`src/mangosd/Master.cpp:847-867`) calls `StartDB` for World, Character, Login, Logs in that order and fails startup if any returns false. `mangosd` starts together with these core migrations (`Master::Run` calls `_StartDB` at `src/mangosd/Master.cpp:168-172` and returns 1 on failure).
- Module SQL runner distinction:
  - `src/mangosd/Master.cpp:869-1227` is guarded by `sConfig.GetBoolDefault("Database.AutoUpdate.Enabled", false)` (`line 869`), resolves modules via `Database.AutoUpdate.ModulesDir` / relative `modules`, `../modules`, `../../modules` (`lines 1069-1081`), skips module `TortoiseBots` (`lines 1136-1137`), reads `modules/<module>/data/sql/{world|character|realmd|logs}` subdirectories (`lines 1095-1100, 1133-1152`), creates `module_migrations` with primary key `(module, filename)` (`lines 1107-1113`), and records files with `INSERT IGNORE INTO module_migrations` (`lines 1205-1207`).
  - It uses a separate local splitter lambda (`src/mangosd/Master.cpp:947-1067`) with BOM handling, `--`/`#`/`/* */` comments, quote/backslash/doubled-quote handling, and simple `;` splitting; it has no `DELIMITER` directive support and does not track `/*! */` as a conditional comment. This is not the core `sql/migrations` runner and does not write the core `migrations` table.

## 3. Core ledger semantics and `CollectMigrationDiff`

- Baseline schemas observed in tracked SQL dumps:
  - `sql/characters.sql:784-788`, `sql/logon.sql:151-155`, `sql/logs.sql:202-206` each define `migrations` as `id varchar(255) NOT NULL`, `PRIMARY KEY (id)`, `ENGINE=MyISAM DEFAULT CHARSET=utf8`.
  - The world baseline dump is not in this repository, so the world `migrations` table DDL was not observed directly here; runtime code assumes a `migrations` table whose first selected column is the id string (`SELECT * FROM migrations`, `Fetch()[0].GetString()`).
  - `PRIMARY KEY (id)` makes ids unique within one database's `migrations` table; ids are only strings and there is no stream/name/checksum/body column in these observed schemas. Because an id is only stored in its database's ledger, the same id can occur in two different databases (observed: `20240107103630` exists in both `20240107103630_logon.sql` and `20240107103630_world.sql`; 1,293 unique ids across 1,294 active files).
- Diff calculation `src/shared/Database/Database.cpp:692-731` (`CollectMigrationDiff`, anonymous namespace):
  - Executes `SELECT * FROM migrations` (`line 700`); if query fails, returns false (`lines 702-703`).
  - Inserts each row's first field `GetString()` into `std::set<std::string> appliedMigrations` (`lines 705-708`).
  - Walks the compiled NULL-terminated migration array (`lines 710-720`): an id not in `appliedMigrations` is inserted into `missingMigrations`; a found id is erased from `appliedMigrations`; remaining applied ids are swapped into `extraMigrations` (`line 722`). Thus **missing** = compiled-array id absent from the database ledger; **extra** = ledger id not present in the compiled array.
  - Also queries `SELECT DATABASE()` for the log name (`lines 724-729`); failure returns false.
  - Both `missingMigrations` and `extraMigrations` are `std::set`, so iteration and report order are lexicographic string order, independent of CMake array order.
- `Database::GetMissingRequiredMigrations` (`src/shared/Database/Database.cpp:734-747`) clears its output vector, calls `CollectMigrationDiff`, and copies `missingSet.begin()` to `missingSet.end()` into the vector: lexical order. It discards extra ids and returns false only if the diff query failed.
- `Database::CheckRequiredMigrations` (`src/shared/Database/Database.cpp:749-777`):
  - Calls `CollectMigrationDiff`; query failure returns false (`lines 755-756`).
  - If `missingMigrations` is non-empty, logs `Database \`<db>\` is missing the following migrations:` and each id, then **returns false** (`lines 758-766`): startup fails.
  - If `extraMigrations` is non-empty, logs `WARNING! Database \`<db>\` has the following extra migrations:` and each id, but still **returns true** (`lines 768-776`): extras are warning-only and startup succeeds.
- Startup gate in `StartDB` (`src/mangosd/Master.cpp:781-844`):
  - Auto-update disabled (default false): the entire auto-apply block is skipped, and `StartDB` returns `database.CheckRequiredMigrations(migrations)` (`line 844`). Missing ids fail startup; extra ids only log and startup continues.
  - Auto-update enabled:
    1. Calls `GetMissingRequiredMigrations` (`line 784`); inspection failure logs and returns false (`lines 785-787`).
    2. If there are missing ids, resolves directory and suffix (`lines 790-793`); either empty logs `Database.AutoUpdate.Migrations.Enabled is set, but no core migrations directory was found...` and returns false (`lines 794-800`).
    3. Iterates `missingMigrations` in lexical order (`line 802`). For each id, constructs `migrationsDir + "/" + migrationId + "_" + suffix + ".sql"` (`line 804`), opens it binary (`lines 805-810`); open failure logs `Could not open ...` and returns false.
    4. Reads the whole file into a string (`lines 812-813`), calls `SplitSqlStatements` (`line 814`), and executes statements one by one with `database.DirectExecute(stmt)` (`lines 816-826`). A statement failure logs `Failed applying <path> (<db name>): <first 160 chars>` and returns false (`lines 819-824`).
    5. Only after all statements succeed, escapes the id with `database.escape_string(escapedId)` (`lines 828-829`) and calls `database.DirectPExecute("INSERT IGNORE INTO migrations (id) VALUES ('%s')", escapedId.c_str())` (`line 830`). Failure logs `Could not record <id> (<db name>). SQL ran but registration failed.` and returns false (`lines 832-835`).
    6. Logs `>> [MigrationSQL] Applied <id>_<suffix>.sql (<db name>, <n> statements)` (`lines 838-839`), then continues to the next missing id. After the loop, calls `CheckRequiredMigrations(migrations)` (`line 844`).
  - The runner only reads ids already in the compiled array; it never scans the directory for additional migration files, never uses the CMake array order for execution, and never deletes extra ledger rows.
- `realmd` behavior (`src/realmd/Main.cpp:401-459`, called from `Main.cpp:173-174`):
  - `StartDB()` reads `LoginDatabaseInfo` (`line 404`), initializes `LoginDatabase` (`lines 444-449`), and immediately calls `LoginDatabase.CheckRequiredMigrations(MIGRATIONS_LOGON)` (`line 451`).
  - There is no `Database.AutoUpdate.Migrations.Enabled` or directory/config lookup, and no `DirectExecute` auto-apply code in `realmd`. If the check returns false, it halts the delay thread and returns false (`lines 451-456`); missing logon ids fail `realmd` startup, while extra ledger ids only warn and succeed via the same `CheckRequiredMigrations` behavior. `realmd` consumes only the logon stream.

## 4. `SplitSqlStatements` exact behavior

Implementation: `src/mangosd/Master.cpp:518-697`; whitespace trimming helper `TrimSqlWhitespace` at `src/mangosd/Master.cpp:493-502`; case-insensitive prefix helper at `src/mangosd/Master.cpp:504-516`.

- Input/BOM:
  - `content` is the raw binary read of the migration file (`std::ifstream(..., std::ios::in | std::ios::binary)`, `Master.cpp:805`).
  - Only a leading UTF-8 BOM (`EF BB BF`) is skipped by starting at index 3 (`SplitSqlStatements`, `lines 525-531`). No charset conversion or other BOM handling exists.
- Output:
  - Returns `std::vector<std::string>` of statements; statements are `TrimSqlWhitespace(current)` (leading/trailing ASCII whitespace removed via `std::isspace`), and empty statements are not pushed (`lines 680-684, 692-695`).
- State handling while scanning (`lines 533-690`):
  - **Line comments `--`**: recognized only when `--` is followed by end-of-input or one of space, tab, CR, LF (`lines 637-644`). `--foo` without that whitespace/control is not a comment and is treated as normal SQL text. While in a line comment (`lines 543-552`), comment characters are discarded; when `\n` is reached the newline itself is appended to `current` and comment mode ends. Because the newline is retained, preceding and following tokens remain separated by whitespace.
  - **Line comments `#`**: any `#` outside a quote/comment starts a line comment (`lines 646-651`); same discard-until-newline behavior, with the terminating newline appended.
  - **Block comments `/* ... */`**: outside quotes, `/*` followed by `!` enters conditional-comment mode (`lines 653-668`); any other `/*` enters ordinary block-comment mode and **appends one space** to `current`, then discards all comment content through the closing `*/` (`lines 554-572, 653-668`).
  - **Conditional comments `/*! ... */`**: flagged when the third character after `/*` is `!`. `/*` is appended to `current`, and while in conditional mode every character is appended verbatim including the closing `*/` (`lines 554-572, 653-660`). The splitter does not parse or evaluate version/conditional guards inside `/*! ... */`; semicolons, delimiters, quotes, and comments inside a conditional comment are not interpreted by the splitter, and the text is sent to the server as part of the statement. Thus conditional execution is a server-side `mysql_query` matter, not a splitter decision.
  - **Quotes**: `'`, `"`, and `` ` `` start quote mode and are appended (`lines 670-676`). Inside a quote (`lines 574-595`): every character is appended; a backslash escapes the next character (appends both, skips two) when the quote is `'` or `"` and not a backtick, so a backslash escapes quotes, delimiters, newlines, etc.; backslash is not special inside backticks; when the current character equals the opening quote, a doubled quote (`''`, `""`, or doubled backtick) appends the second quote and remains in quote mode, otherwise closes quote mode. No SQL mode (`NO_BACKSLASH_ESCAPES`) is consulted. Comment and delimiter recognition is suspended inside quotes.
  - **`DELIMITER` directive** (`lines 597-635`): recognized only when all of these hold:
    - current character is `d` or `D` and `StartsWithCaseInsensitive(content, i, "delimiter")`;
    - `TrimSqlWhitespace(current).empty()` (no pending partial statement, i.e. only whitespace/empty current);
    - every character from the preceding line start to `i` is `std::isspace` (whitespace-only line prefix; the keyword must start the line after optional whitespace);
    - the character immediately at `i + 9` (the character after the 9-letter keyword) is a space or tab (`content[afterKeyword] == ' ' || content[afterKeyword] == '\t'`). CR/LF/EOF immediately after the keyword does not trigger the directive.
    - It takes the rest of the line up to the first `\r` or `\n`, trims it, then truncates at the first space or tab; if the resulting directive token is non-empty it replaces `delimiter`. It then clears `current` (even if the directive token was empty), skips the newline/CRLF, and continues. It does not treat a non-line-start `DELIMITER`, or one with pending SQL, as a directive; such text falls through as ordinary SQL.
  - **Delimiter match** (`lines 678-686`): whenever not in a quote or comment, the exact current delimiter bytes are matched by `content.compare(i, delimiter.size(), delimiter) == 0`. There is no requirement for whitespace before or after the delimiter and matching can occur in the middle of a token. On match, trimmed `current` is pushed if non-empty, `current` is cleared, and the delimiter bytes are consumed. Default delimiter is `;` (`line 522`); a delimiter match is not recognized inside quotes/comments/conditional comments; an empty delimiter is not matched due to the `!delimiter.empty()` guard.
  - **Everything else** is appended one byte at a time (`lines 688-689`).
  - **Trailing statement**: after the loop, any non-whitespace remainder is pushed as a final statement (`lines 692-695`). Comments at EOF without content are dropped; an unterminated block comment consumes the remainder; an unterminated quote remains inside `current` and becomes part of a trailing statement.
- Consequence for procedure wrappers: inside `DELIMITER ??` ... `DELIMITER ;`, the entire `CREATE PROCEDURE `add_migration`() BEGIN ... END` body is one statement because internal `;` bytes are not the current delimiter; the `END??` terminator is consumed by the `??` delimiter match. After `DELIMITER ;`, the `CALL add_migration();` and trailing `DROP PROCEDURE IF EXISTS add_migration;` split on `;`. Therefore DML inside the procedure is not executed at `CREATE PROCEDURE` time; it executes only when the separate `CALL add_migration();` statement runs, under the procedure's guard. Observed example: `sql/migrations/20210515110157_world.sql:1-11` and tail `:1144-1148`; newer example `sql/migrations/20261219010400_world.sql:1-30`.

## 5. Statement execution, failure, transactions, and ledger-integrity consequences

- `DirectExecute` (`src/shared/Database/Database.h:160-167`):
  - Returns false immediately if `!m_pAsyncConn || IsWriteFenced()`.
  - Otherwise takes `SqlConnection::Lock` on `m_pAsyncConn` and calls `guard->Execute(sql)`. It bypasses the async delay queue and does not call `BeginTransaction`/`CommitTransaction`/`RollbackTransaction`.
  - `DirectPExecute` (`src/shared/Database/Database.cpp:515-533`) vsnprintf-formats into `char szQuery[MAX_QUERY_LEN]`; null format or `vsnprintf` returning `-1` logs/truncates and returns false; otherwise calls `DirectExecute(szQuery)`.
  - `Database::escape_string` (`src/shared/Database/Database.cpp:322-334`) uses the first query connection's escape function for the ledger id; the runner builds `INSERT IGNORE INTO migrations (id) VALUES ('%s')` with the escaped id (`Master.cpp:828-830`).
- `MySQLConnection::Execute` (`src/shared/Database/DatabaseMysql.cpp:329-356`):
  - Calls `mysql_query(mMysql, sql.c_str())`; on error, logs the SQL and `[errno] error`, calls `HandleMySQLError(lErrno)`, and retries once if the error was handled/reconnected; otherwise returns false. Returns true only after `mysql_query` succeeds.
  - `HandleMySQLError` (`src/shared/Database/DatabaseMysql.cpp:192-248`) treats connection-lost errors as reconnectable (unless inside a transaction), returns false for deadlock/lock/duplicate/wrong-value errors, and for `ER_BAD_FIELD_ERROR`, `ER_NO_SUCH_TABLE`, `ER_PARSE_ERROR`, and default unhandled errors logs and calls `ASSERT(false)` (`lines 233-246`). The runner's caller treats a false return as fatal startup (`Master.cpp:819-824`). `OpenConnection` (`DatabaseMysql.cpp:101-174`) calls `mysql_autocommit(mMysql, 1)` (`lines 139-154`) and sends `SET NAMES utf8` / `SET CHARACTER SET utf8` (`lines 162-163`). `mysql_real_connect` passes flags `0` (`lines 129-130`), so each `mysql_query` sends one statement; the splitter is what makes multi-statement files execute statement-by-statement.
- Transaction/atomicity facts:
  - The native runner has **no transaction wrapper** around a migration file or around the whole run: `StartDB` only calls `DirectExecute` per statement and `DirectPExecute` for the ledger row (`Master.cpp:802-840`). No `BeginTransaction`, `CommitTransaction`, `RollbackTransaction`, `SAVEPOINT`, or `ROLLBACK` appears in the runner.
  - Connection autocommit is set to 1 (`DatabaseMysql.cpp:150`). Thus SQL executed before a failing statement remains applied; DDL statements implicitly commit in MySQL/MariaDB, and the observed ledger tables in `characters.sql`/`logon.sql`/`logs.sql` are MyISAM (non-transactional). There is no rollback path in the runner when statement `k` fails: `StartDB` returns false immediately, leaving statements `1..k-1` applied and leaving the rest of the file and later missing migrations unattempted. The runner's own ledger row for that migration is not inserted (`lines 819-824` return before `lines 828-835`).
  - If all statements execute successfully but the final runner ledger insert fails (`DirectPExecute` returns false), the SQL changes remain applied while registration failed; the log explicitly says `SQL ran but registration failed.` and `StartDB` returns false (`lines 830-835`).
  - If a migration file is applied through the active wrapper, the wrapper itself contains an `INSERT INTO migrations` inside the stored procedure (`legacy`: before body; `IF NOT EXISTS`: after body), so the wrapper can record the id during `CALL` before the runner's own `INSERT IGNORE` runs. The runner's `INSERT IGNORE` is idempotent when the id is already present. Conversely, if `CALL` fails after the wrapper inserted the ledger id (legacy registration-before-body shape, or explicit transaction constraints), the runner has no rollback code and the ledger may already contain the id; this is a ledger/body consistency risk to account for when auditing application or consolidating migrations. Only `sql/migrations/20261215114000_world.sql:9-20` among active files wraps its body with explicit `START TRANSACTION;` and `COMMIT;`; the runner adds no transaction of its own.
  - Async transactions are explicitly disabled during startup and enabled only after `_StartDB` returns: `Database::AllowAsyncTransactions` (`src/shared/Database/Database.h:289-292`) is called for Character/World/Login/Logs in `Master::Run` (`src/mangosd/Master.cpp:212-217`), after `_StartDB()` at `Master.cpp:168`.

## 6. Actual active wrapper format and format documentation discrepancies

Observed with read-only scanning of direct `sql/migrations/*.sql` only (1,294 files; no `*_db_updates.sql` present; no subdirectories observed):

- Filename streams: 22 `_characters.sql`, 1,254 `_world.sql`, 11 `_logon.sql`, 7 `_logs.sql`; all 1,294 names match `YYYYmmddHHMMSS_<world|characters|logon|logs>.sql` with 14-digit timestamps.
- Every active file has the wrapper skeleton:
  - a leading `DROP PROCEDURE IF EXISTS add_migration;`, `DELIMITER ??`, `CREATE PROCEDURE `add_migration`()`, `BEGIN ... END??`, `DELIMITER ;`, `CALL add_migration();`, and trailing `DROP PROCEDURE IF EXISTS add_migration;`.
  - All 1,294 have both `DELIMITER ??` and `DELIMITER ;` (case varies but exact delimiter tokens are `??` and `;`); all 1,294 have a `CALL ... add_migration()`; zero files lack `CREATE PROCEDURE add_migration()`; zero files use the README's "first line `INSERT INTO migrations`" format.
- Two guard forms actually used:
  1. **Legacy `DECLARE v` + count guard**, 1,253 files: `DECLARE v INT DEFAULT 1; SET v = (SELECT COUNT(*) FROM migrations WHERE id='<id>'); IF v = 0 THEN ... END IF;`. Registration uses `INSERT INTO migrations VALUES ('<id>');` without a column list in 1,253 files (1,252 of these place this INSERT as the first body SQL immediately after `IF v = 0 THEN`, before the data body; one file, `20261215114000_world.sql`, places `START TRANSACTION;` before the registration INSERT and `COMMIT;` before `END IF`). Example `sql/migrations/20210515110157_world.sql:1-11,1144-1148`.
  2. **`IF NOT EXISTS` guard**, 41 files: `IF NOT EXISTS (SELECT 1 FROM migrations WHERE id = '<id>') THEN <body> INSERT INTO migrations (id) VALUES ('<id>'); END IF;`. All 41 put the body before the registration INSERT and use the explicit `(id)` column list. Example `sql/migrations/20261216231000_world.sql:1-31` and `sql/migrations/20261219010400_world.sql:1-30`.
- Anomalies observed:
  - `sql/migrations/20260426065508_world.sql:6-8` uses unquoted numeric literals for the id: `WHERE `id`=20260426065508` and `INSERT INTO `migrations` VALUES (20260426065508);` (1 of 1,294 files; all other 1,293 registration INSERTs quote the id).
  - `20240107103630` appears as both `20240107103630_logon.sql` and `20240107103630_world.sql`; this is valid across separate per-database ledgers, but global filename-id uniqueness is not a property of the active directory (1,293 unique ids over 1,294 files).
  - No active wrapper uses `INSERT IGNORE`; all 1,253 legacy registrations have no column list, and all 41 `IF NOT EXISTS` registrations have `(id)`.
- Template/doc discrepancies:
  - `sql/make_migration.py:1-32` generates only a `world` file (`FPATH = f"migrations/{DATE}_world.sql"`), using UTC `time.gmtime()` (`line 4`), the legacy `DECLARE v`/`SET COUNT`/`IF v = 0` guard, `DELIMITER ??`, registration before body, and `-- Add your query below.` / `-- End of migration.` comments; it matches the majority legacy form.
  - `sql/migrations/README:5-20` specifies `YYYYmmddHHMMSS_database.sql`, lists `'characters', 'world' or 'logon'` (omits `logs`), and says the first line must be `INSERT INTO migrations VALUES ('YYYYmmddHHMMSS');`. Active files do not follow that first-line format; all use the stored-procedure wrapper, and `logs` is implemented and consumed by runtime (`Master.cpp:721-722,860`) and active files exist.
  - External preflight linting in `docs/turtle-port/verify_compat.py:826-870` checks the wrapper skeleton and either guard form; filename validation at `docs/turtle-port/verify_compat.py:873-884` requires `YYYYmmddHHMMSS_<world|characters|logon|logs>.sql`. `docs/turtle-port/compatibility.json:51-55` records the two guard forms. This lint was not run during this audit.
  - `-- turtle-dump: on top` markers (for example `sql/migrations/20261219010400_world.sql:1`) are SQL comments to `SplitSqlStatements` (dropped before statement execution); their dump-build/snapshot meaning is external to the native runner, described in `sql/turtle/README.md:34-45` and `docs/turtle-port/verification.md:52-56,61-63`. The native runner has no special handling for the marker.

## 7. CI helper `merge.sh` / `merge.bat` (not the native runner)

- `sql/migrations/merge.sh:1-16`:
  - Defines `merge prefix` with output `${prefix}_db_updates.sql`; removes an existing output (`line 7`); runs `find . -type f -name "*_${prefix}.sql" | sort -n | xargs -I f cat f >> $file_path` (`line 8`). This is **recursive** `find .` (unlike the CMake glob), uses `sort -n` on whole path names, and concatenates files without adding separators.
  - Calls `merge` for `characters`, `logon`, `logs`, `world` (`lines 11-14`), then `find . -type f -size 0 -delete` (`line 16`).
  - It is an external MySQL-client preparation helper, not C++ native-runner code: it does not run `SplitSqlStatements`, does not compute missing ids, does not write `migrations` itself except through wrapper contents included in the concatenated files, and combines all files regardless of ledger state.
- `sql/migrations/merge.bat:1-41`:
  - Non-recursive `for %%a in (*_world.sql)`, `*_characters.sql`, `*_logon.sql`, `*_logs.sql` loops in the current directory (e.g. `lines 5,15,25,35`); for each file appends a `/* * filename */` header and copies the file into `*_db_updates.sql` (`lines 5-11` etc.). It does not delete zero-size files and does not add SQL delimiters beyond what the files contain.
- CI use: `.github/scripts/prepare-sql-test-environment.sh:73-92` creates `realmd`, `characters`, `mangos`, `logs` schemas (`lines 74-76`), imports `sql/logon.sql`, `sql/logs.sql`, the downloaded world dump, and `sql/characters.sql` (`lines 79-82`), runs `./merge.sh` from `sql/migrations` (`lines 84-87`), then applies `world_db_updates.sql`, `characters_db_updates.sql`, `logon_db_updates.sql`, and `logs_db_updates.sql` through the `mysql` client in Docker (`lines 89-92`; `apply_migration_file` `lines 39-47`, `import_sql_file` `lines 33-37`).
- `.github/workflows/pr-sql-check.yaml:21-33` uses service image `mysql:5.6`; `.github/workflows/development-db-dump.yaml:29-33` also uses `mysql:5.6`; both invoke `.github/scripts/prepare-sql-test-environment.sh` (e.g. `pr-sql-check.yaml:39-42`, `development-db-dump.yaml:46-49`). CI therefore tests SQL through the MySQL 5.6 `mysql` command-line client and merged `*_db_updates.sql` files, not through the native `mangosd` runtime runner described above.
- Exclusion requirement: `.gitignore:112-115` ignores `sql/migrations/characters_db_updates.sql`, `logon_db_updates.sql`, `logs_db_updates.sql`, and `world_db_updates.sql`. They are generated helper outputs, are not active migrations, are currently absent (read-only count returned 0), and must remain excluded from any active-migration index/corpus. If physically left in `sql/migrations` during a CMake configure, the glob would still see them as `*.sql`, but the greedy regex splits `world_db_updates.sql` at its last underscore into suffix `updates`, which is not one of the four emitted arrays; they still must not be treated as active migrations.

## 8. Ordering, identity, and upgrade/consolidation implications

- Order is per-stream filename/id lexical order:
  - CMake generator arrays are observed in ascending lexicographic id order across active files; no explicit sort exists in the generator and array order is not used by `StartDB` for execution.
  - Runtime execution order for auto-apply is `missingMigrations` from `std::set<std::string>`, lexicographic string order (`Database.cpp:734-746`, `Master.cpp:802`). Because all active ids are fixed-width 14-digit timestamps, lexical order matches timestamp order for those files; no runtime timestamp parsing exists.
  - Each database stream has its own compiled array, own `migrations` table, and own pass. `_StartDB` calls `StartDB` for World, Character, Login, Logs sequentially (`Master.cpp:857-860`), but there is no global ordering or cross-database synchronization between streams; `realmd` independently checks only logon (`Main.cpp:451`).
  - Auto-update does not use a "highest applied id" watermark: it computes set membership and applies every compiled id missing from the ledger, even if its timestamp sorts before already-applied ids. New files are normally named with a later timestamp (`SKILL.md:150-154`), but the code's actual selection is missing-set lexical order.
- Upgrade compatibility:
  - A compiled id absent from the ledger causes startup failure when auto-update is disabled (`Master.cpp:844` -> `CheckRequiredMigrations` false). With auto-update enabled, absence triggers file lookup `<dir>/<id>_<suffix>.sql`; missing directory/suffix/file also fails startup (`Master.cpp:790-810`). Extra ledger ids only log a warning and startup succeeds (`Database.cpp:768-776`).
  - Deleting or renaming an active migration file, changing its id, or changing its filename stream without updating ledger/compiled expectations breaks the missing-file/missing-id path for realms/dumps that need it. An applied migration's SQL body is skipped by the wrapper guard and its file is not reopened by the native runner once the id is in the ledger; correcting applied SQL requires a new migration id, not editing the old file (`SKILL.md:56-57,568-572`; `docs/turtle-port/verification.md:61-63`).
  - Never delete a `migrations` row (`SKILL.md:568-570`): a removed ledger row becomes a missing required migration (startup failure unless auto-update can find and replay the compiled file, and wrapper/body replay may have side effects); a dump/ledger extra id is only a warning as long as the compiled list no longer contains it, but maintaining ledger rows is the safe invariant. There is no checksum/body hash recorded in the observed ledger schemas, so identity is the id string alone.
  - For consolidation: if old files are removed and CMake reconfigured, old ledger ids become extras (warning-only) on existing databases, while any new consolidated id is missing and will run on those databases; because existing ids/bodies are not replayed automatically and wrappers guard only their own ids, consolidation must account for both existing ledgers and fresh dumps, must keep new bodies safe to apply to already-migrated data, and must never rely on rewriting/deleting ledger history. If old compiled ids remain compiled after files are removed, startup fails by missing file/ledger id. The duplicate cross-stream id `20240107103630` also means any consolidation/index keyed only by id must qualify the stream/database.
  - `-- turtle-dump: on top` files are intentionally registered only by realms/dumps per external tools (`sql/turtle/README.md:34-45`); the native runner itself applies any compiled missing file regardless of that comment, since the splitter discards the comment.

## 9. Observed database/version references and local availability limits

- Observed repository references (not runtime claims by this audit):
  - CI uses `mysql:5.6` (`.github/workflows/pr-sql-check.yaml:21-33`, `.github/workflows/development-db-dump.yaml:29-33`); `README.md:109` calls the development database snapshot "Latest MySQL 5.6 development database snapshot".
  - `sql/turtle/README.md:86-87` says the dump build runs in a "throwaway MariaDB container"; `docs/turtle-port/verification.md:52` says "A disposable MariaDB import verifies SQL execution and row contents"; `.claude/skills/port-tortoise/SKILL.md:906-907` mentions `mariadb-dump mangos` and `mariadb --force`.
  - Build lookup `cmake/find/FindMySQL.cmake:20-23` searches both `mysql_config` and `mariadb_config`; `src/shared/Database/DatabaseMysql.cpp:42` uses `MARIADB_VERSION_ID >= 100200` in connection-lost error handling; `src/shared/Database/DatabaseMysql.h:35` checks `MYSQL_VERSION_ID >= 80000`; bundled Windows headers `dep/windows/include/mysql/mysql_version.h:14,18` report MySQL server/client version `5.5.62` (`MYSQL_VERSION_ID 50562`).
  - `docs/turtle-port/verification.md:67` also records that module SQL auto-applies on startup via `[ModuleSQL]` into `module_migrations` (separate from the core `migrations` ledger); this audit did not execute or verify runtime behavior.
- Local limits observed:
  - Python 3.12.10 is present; `mysql`, `mariadb`, `mariadb-dump`, `docker`, and `cmake` were not found in PATH in this shell.
  - No SQL was executed against any database, no MariaDB/MySQL server/client was invoked, no CMake configure/build was run, and no `mangosd`/`realmd` process was started. All runtime behavior above is derived from the quoted source and SQL files; it is not a runtime test result.

## 10. Open questions / risks for the index and consolidation

1. The world `migrations` DDL is not present in the checkout (only `characters`/`logon`/`logs` baseline schemas were observed); runtime code only relies on `SELECT *` first column and `INSERT IGNORE INTO migrations (id)`.
2. The old-style wrapper registers its id before the body (`1,252` of `1,253` legacy files; one adds `START TRANSACTION` before registration and `COMMIT` after); combined with MyISAM ledger tables/autocommit, a failed `CALL` can leave the id recorded or partial DML applied. Runtime behavior was not tested; index/consolidation tooling should not assume wrapper registration implies complete application.
3. `20260426065508_world.sql` uses an unquoted numeric id in both guard and INSERT (`WHERE id=20260426065508`, `VALUES (20260426065508)`); index tooling that only recognizes quoted id literals could misclassify it.
4. `20240107103630` is duplicated across `_logon.sql` and `_world.sql` by design of per-database ledgers; any index should key by stream plus id rather than id alone.
5. The active directory contains no `*_db_updates.sql` now, but `merge.sh`/CI generate them in place and they are gitignored; index/corpus tooling must exclude them. `merge.sh` also deletes zero-size `*_<prefix>.sql` files in its working directory (CI checkout), an external helper behavior not part of the native runner.
6. `src/shared/migrations_list.h` is a generated ignored file; its arrays matched active files at audit time, but it is refreshed only at CMake configure, and the local environment has no `cmake` for validating generation.
7. The native preflight lint (`docs/turtle-port/verify_compat.py`) and SQL snapshot checker were not executed in this read-only audit; their expected rules are cited from source only.

## Files written

- `docs/database/migration-index/native-runner.md` (this file only). No source, SQL, config, migration, or existing workflow files were edited, created, renamed, or deleted.
