# SQL Dialect & Parser Requirements Report (A03)

## Scope, provenance, and method

- Repository: `C:\Users\Admin\AntigravityProfiles\Projects Twow\Turtle wow core\core`, branch `main`, HEAD `2ae2161153a7e2dd4a95d4bcae09ae5182f73e4e`.
- Read-only corpus swept: **only top-level `*.sql` files directly under `sql/migrations`**.
  - 1,294 active `.sql` files; 61,706,075 bytes total.
  - Suffixes: `world` 1,254; `logon` 11; `characters` 22; `logs` 7.
  - No `old_migrations` directory, dump, archive, module SQL, or live database was read, listed recursively, or executed.
  - Non-SQL entries under `sql/migrations` (`merge.sh`, `README`, etc.) were not treated as part of the SQL corpus.
- Tools: Python 3.12.10, standard library only. Analysis scripts were streamed through `python -` (PowerShell here-strings); only this report was written. No database connection was made.
- Two different analyses were used and are kept separate throughout this report:
  1. **Native top-level split**: a byte-oriented Python port of `SplitSqlStatements` in `src/mangosd/Master.cpp:518-697`, matching its state machine, `TrimSqlWhitespace`, BOM skip, comment stripping, conditional-comment preservation, quote/escape handling, and `DELIMITER` directive recognition. Counts labelled **native** come from this port.
  2. **Inner-body lexical inventory**: a separate SQL lexer (not native core code) that extracts the body between the guard's `THEN` and the final `END IF`, splits on `;` only outside strings/backticks/comments, removes comments for classification, and tokenizes keywords/strings/backticks/numbers/operators. Counts labelled **inner/effective** come from this lexer.

### Native splitter behaviours confirmed by the corpus

- Requires the delimiter directive to begin on a line containing only whitespace before it, when no partial statement is pending; `delimiter`/`DELIMITER` is case-insensitive; the directive line is consumed and never emitted as a statement.
- Strips `-- ...` line comments (requiring whitespace/control after `--`), `# ...` line comments, and non-conditional `/* ... */` block comments from emitted native statement text; block comments are replaced by a single space. Conditional `/*! ... */` comments are retained verbatim and delimiters inside them are ignored (none exist in this corpus).
- Understands `'...'`, `"..."`, and `` `...` `` quoting; backslash escapes next byte for `'` and `"` but not for backtick; doubled quote characters are retained inside the quote.
- Does not parse SQL grammar: with `DELIMITER ??`, each whole `CREATE PROCEDURE ... END??` body is one native statement. Comments stripped by the native splitter are therefore absent from its emitted statement spans; comment/marker inventory must use the raw bytes or a comment-preserving lexer.

---

## 1. Wrapper/guard forms, prelude, markers, delimiters, and statement counts

### 1.1 Outer wrapper and native statement counts

Every file is wrapped in the same stored-procedure idempotency pattern:

```sql
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??   -- exact casing varies
CREATE PROCEDURE `add_migration`()
BEGIN
...guard + bookkeeping INSERT + migration statements...
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;   -- missing in 2 files
```

- Exact wrapper spellings observed:
  - `DROP PROCEDURE IF EXISTS add_migration;`: **2,586** occurrences = 1,294 leading + 1,292 trailing.
  - `CALL add_migration();`: **1,294** occurrences.
  - `CREATE PROCEDURE \`add_migration\`()`: **1,294** occurrences, single exact header form.
  - Terminating `END??`: **1,294** occurrences (one per file).
- **Native `SplitSqlStatements` port on full files: 5,211 native statements.**
  - Per-file count distribution: **4 statements = 1,255 files**; **5 statements = 37 files**; **3 statements = 2 files**.
  - Native statement class breakdown:
    - `CREATE PROCEDURE ...`: 1,294
    - `CALL add_migration()`: 1,294
    - `DROP PROCEDURE IF EXISTS add_migration`: 2,586
    - Top-level prelude `SET NAMES ...`: 35
    - Top-level trailing `DROP TABLE IF EXISTS logs_behavior`: 2
    - Sum: 5,211.
  - Files with 5 native statements are:
    - 35 files with prelude `SET NAMES` before the first `DROP PROCEDURE`.
    - 2 logs files with trailing top-level `DROP TABLE IF EXISTS logs_behavior;` after the final `DROP PROCEDURE` (`20220523001700_logs.sql:23`, `20220601082200_logs.sql:48`).
  - Files with 3 native statements (**missing trailing `DROP PROCEDURE`**): `20261212185117_world.sql`, `20261212194137_world.sql`.
- **Largest native statement:** 4,915,532 bytes, the whole `CREATE PROCEDURE` in `sql/migrations/20221107183131_world.sql` starting at line 4.

### 1.2 Guard variants and bookkeeping `migrations` INSERT

All 1,294 files guard the body by checking the filename timestamp ID in `migrations`. All guard/bookkeeping IDs matched the filename timestamp (0 mismatches).

| Variant | Files | Body guard / bookkeeping placement |
| --- | ---: | --- |
| Old style A: `DECLARE v INT DEFAULT 1;` + quoted `SET v = (SELECT COUNT(*) FROM \`migrations\` WHERE \`id\`='<ID>');` + `IF v=0 THEN` + immediate `INSERT INTO \`migrations\` VALUES ('<ID>');` | 668 | Bookkeeping insert first thing after `THEN`; example `20210615223353_world.sql:5-8` |
| Old style B: same as A but `IF v = 0 THEN` | 585 total | 584 quoted-ID files + 1 unquoted-ID file; bookkeeping insert immediately after `THEN` |
| New style C: no `DECLARE`/`SET v`; `IF NOT EXISTS (SELECT 1 FROM \`migrations\` WHERE \`id\` = '<ID>') THEN`; bookkeeping `INSERT INTO \`migrations\` (\`id\`) VALUES ('<ID>');` at the **end** of the body immediately before `END IF` | 41 | Example `20261216231000_world.sql:6`, `:36` |

- Old-style total: 1,253 files (668 `IF v=0` + 584 quoted `IF v = 0` + 1 special).
- **Unquoted ID anomaly (1 file):** `20260426065508_world.sql:6,8`:
  - line 6: `SET v = (SELECT COUNT(*) FROM \`migrations\` WHERE \`id\`=20260426065508);`
  - line 8: `INSERT INTO \`migrations\` VALUES (20260426065508);`
- **Only transaction-wrapped migration (1 file):** `20261215114000_world.sql:9,10,20`:
  - line 9 `START TRANSACTION;` before line 10 `INSERT INTO \`migrations\` VALUES ('20261215114000');`
  - line 20 `COMMIT;` after the `-- End of migration.` comment and before `END IF;`.
  - No other `START TRANSACTION`, `COMMIT`, `ROLLBACK`, `BEGIN WORK`, or `SET AUTOCOMMIT` statements exist in the corpus.
- Marker comments:
  - `-- Add your query below.` occurs in 1,248 files. Missing in 46 files: the 41 new-style files plus 5 old-style files (`20220913193700_logs.sql`, `20230921171542_world.sql`, `20240925160750_world.sql`, `20240930062809_world.sql`, `20241004165522_world.sql`).
  - `-- End of migration.` occurs in 1,252 files. Missing in 42 files: the 41 new-style files plus old-style `20240930062809_world.sql`.
  - `20240930062809_world.sql` lacks both markers; `20261215114000_world.sql` has the End marker before `COMMIT;` so its final body segment is whitespace-only.

### 1.3 Prelude `SET NAMES` and inner-body `SET NAMES`

- **Total raw occurrences:** 85 statements across 37 distinct files.
  - **Top-level prelude (native statements):** 35 files / 35 statements, always on line 1 before the leading `DROP PROCEDURE`:
    - 33 × `SET NAMES utf8;`
    - 2 × `SET NAMES 'utf8';` (`20240403010836_world.sql:1`, `20241023190300_world.sql:1`)
  - **Inside the procedure body (effective-body statements):** 50 statements / 34 files:
    - 30 × `SET NAMES utf8;`
    - 20 × `SET NAMES 'utf8';`
    - 32 files have one inner occurrence; `20230118140947_world.sql` and `20230118142203_world.sql` each have 9 inner occurrences (lines start at 12; e.g. 20230118140947 lines 12, 780, 1989, 2209, 2227, 2300, 2630, 2671, 2693; 20230118142203 lines 12, 1468, 4185, 4267, 4284, 4317, 4428, 4461, 4499).
  - Overlap: 32 files have both top-level and inner `SET NAMES`; the two 9-occurrence files have inner only; total distinct files 37.

### 1.4 `turtle-dump` markers

- 73 files contain exactly one `-- turtle-dump: ...` comment line (73 lines total, all plain `--` comments stripped by native splitting):
  - `-- turtle-dump: on top`: 68 files
  - `-- turtle-dump: converter`: 5 files
- Positions:
  - 50 of the `on top` markers are on **line 1** before the leading `DROP PROCEDURE` (prelude).
  - 18 of the `on top` markers are inside the procedure body after the bookkeeping `INSERT` (line 11 or 12; e.g. `20261211150000_world.sql:12`).
  - All 5 `converter` markers are inside the body after the bookkeeping `INSERT` (line 11; e.g. `20261214115543_world.sql:11`).
- Example files: `20261215114000_world.sql:1` (`on top`), `20261211150000_world.sql:12` (`on top`), `20261214115543_world.sql:11` (`converter`).

### 1.5 `DELIMITER` directives (exact observed variants)

Only two delimiter tokens were used: `??` and `;`, in the sequence `??` then `;` in every one of the 1,294 files. Exact raw directive-line pairs (including line endings/trailing space) were:

| Files | First directive | Second directive |
| ---: | --- | --- |
| 664 | `delimiter ??\r\n` | `delimiter ; \r\n` (trailing space after `;`) |
| 4 | `delimiter ??\r\n` | `delimiter ;\r\n` |
| 579 | `DELIMITER ??\r\n` | `DELIMITER ;\r\n` |
| 47 | `DELIMITER ??\n` | `DELIMITER ;\n` |

- Lowercase pairs: 668 files; uppercase pairs: 626 files; no mixed-case pair observed.
- All directives satisfy the native parser's start-of-line + whitespace-only-prefix rule. The trailing space after `;` in 664 files is trimmed/ignored by the directive token parser. No other delimiter value, quoting, or `DELIMITER` directive occurred.

### 1.6 Native wrapper anomalies / edge cases (summary)

- Missing trailing `DROP PROCEDURE`: `20261212185117_world.sql`, `20261212194137_world.sql` (both still have leading DROP, guard, `END IF;`, `END??`, `DELIMITER ;`, `CALL`).
- Trailing top-level DDL after final `DROP PROCEDURE`: `20220523001700_logs.sql:23`, `20220601082200_logs.sql:48` (`DROP TABLE IF EXISTS logs_behavior;`).
- New guard style with late bookkeeping INSERT: the 41 files listed by the `IF NOT EXISTS` variant; first is `20261216231000_world.sql`, last is `20261219010400_world.sql`.
- Files with no final newline: `20220812141955_world.sql`, `20241002145910_world.sql` (both end `EDURE IF EXISTS add_migration;`).
- Mixed CRLF/LF within one file: `20210628233951_world.sql` (62 CRLF, 1 LF-only line 63) and `20261216231000_world.sql` (1 CRLF, 40 LF-only lines; 1 CRLF line is line 41/blank region).
- No BOM in any file; all 1,294 files are valid UTF-8; no unclosed quote/comment was found by the lexical scanner (0 unclosed).

---

## 2. Construct inventory (inner effective body)

**Definition used here:** inner body = bytes after the guard line's `THEN` through immediately before the final `END IF`; effective statements = non-empty code segments excluding the one bookkeeping `INSERT INTO \`migrations\` ...` per file. This is the migration SQL payload; wrapper statements are reported separately in section 1.

### 2.1 Statement kind totals (inner effective)

| Kind | Statements | Files | Notes |
| --- | ---: | ---: | --- |
| `UPDATE` | 178,639 | 923 | all have top-level `WHERE` |
| `DELETE` | 17,583 | 755 | all have top-level `WHERE` |
| `INSERT` | 26,818 | 836 | excludes 1,294 bookkeeping `migrations` INSERTs |
| `REPLACE` | 262 | 90 | all `REPLACE INTO ... (cols) VALUES` |
| `SET` | 2,131 | 322 | 2,081 `SET @var` in 289 files + 50 inner `SET NAMES` in 34 files |
| `ALTER` | 144 | 61 | all `ALTER TABLE` |
| `CREATE` | 39 | 28 | 36 tables + 3 temporary tables |
| `DROP` | 26 | 11 | 20 tables + 6 temporary tables |
| `TRUNCATE` | 2 | 2 | `TRUNCATE \`locales_item\`` and `TRUNCATE TABLE \`transports\`` |
| `START` | 1 | 1 | `START TRANSACTION` |
| `COMMIT` | 1 | 1 | `COMMIT` |
| `PREPARE` | 46 | 1 | dynamic SQL |
| `EXECUTE` | 46 | 1 | dynamic SQL |
| `DEALLOCATE` | 46 | 1 | dynamic SQL |
| **Total effective** | **225,784** | 1,294 | every file has at least 1 effective statement |

- **Inner raw semicolon segments (between guard `THEN` and final `END IF`): 228,372**
  - Effective code statements: 225,784
  - Bookkeeping `INSERT INTO \`migrations\``: 1,294
  - Comments-only trailing segments: 1,251 (all trailing; `-- End of migration.` comment after the last statement)
  - Whitespace-only trailing segments: 43 (41 new-style files + `20240930062809_world.sql` which lacks the End marker + `20261215114000_world.sql` whose End marker precedes `COMMIT;`)
  - Non-trailing comments-only or whitespace-only segments: **0**
  - Control-only inner statements: **0** (see 2.10)
- The smallest effective body is **1 statement** in `20210618144718_world.sql` (`UPDATE gameobject_template ...`); the largest is **38,412 effective statements** in `20220610151831_world.sql`.
- **Comments within the guard-body bytes:** 94,192 `--` line comments in 1,287 files; 1,611 `/* ... */` block comments in 58 files; 0 `#` comments; 0 conditional `/*! ... */` comments. (Full-file scan including prelude comments: 94,267 dash comments in 1,294 files; the extra 75 are outside the guard body, mainly 50 prelude `turtle-dump` markers and wrapper comments.) Native splitting strips all non-conditional comments from emitted statement text.
- **Multi-line effective statements:** 15,324 statements in 756 files contain a newline.
- **Backtick-quoted identifiers:** 1,107,417 backtick tokens in a full-file lexical scan across all 1,294 files; no doubled-backtick escape observed.

### 2.2 `UPDATE`

- Total 178,639 statements / 923 files; **importantly, this is token-first-word count, not raw regex count**. A naive raw regex over the corpus found 178,897 `UPDATE` occurrences across 926 files because it also matched words inside comments/strings/block comments; the lexer count excludes strings/comments and bookkeeping.
- Single-table vs multi-table/joined:
  - Multi-table/joined: **4 statements in 2 files**.
    - Comma-separated multi-table with aliases (3 statements): `20240926142033_world.sql:19-21`:
      - `UPDATE \`spell_template\` T1, \`spell_affect\` T2 SET T1.\`effectItemType1\` = T2.\`SpellFamilyMask\` WHERE (T1.\`entry\` = T2.\`entry\`) && (T1.\`build\` BETWEEN T2.\`build_min\` AND T2.\`build_max\`) && (T2.\`effectId\` = 0);`
      - Lines 20 and 21 use the same comma-join pattern for `effectItemType2`/`effectItemType3` and `effectId` 1/2.
    - Explicit `JOIN` with aliases (1 statement): `20261216231000_world.sql:14-20`:
      - `UPDATE \`creature_ai_events\` e JOIN \`conditions\` c ON ... SET e.\`condition_id\` = 298402 WHERE ...;`
  - All other 178,635 statements are single-table updates.
- **Alias** (heuristic: top-level `AS` or adjacent table+alias token in target clause): 4 statements / 2 files, exactly the four multi-table statements above (`T1,T2`, `e,c`).
- **`ORDER BY` in UPDATE:** 0; **`LIMIT` in UPDATE:** 0.
- **Assignments:** 267,031 column assignments across 178,639 statements (split at top-level commas in the `SET` clause).
- **Arithmetic/expression assignments:** 2,972 statements / 69 files have an arithmetic or bitwise operator (`+ - * / % | & ^ << >>`) in an assignment RHS; 912 statements / 19 files have a column/function reference RHS; 3,840 statements / 76 files have any non-simple expression RHS; 865 statements / 6 files have parenthesized/function-call expressions; 20,315 statements / 192 files have a unary negative literal (`-num`). Examples:
  - `20210824083919_world.sql:13-14`:
    - `UPDATE \`creature_template\` SET \`mechanic_immune_mask\` = \`mechanic_immune_mask\` | 1073741824 WHERE (\`mechanic_immune_mask\` & 2147483648);`
    - line 14 uses `& ~2147483648` (bitwise NOT).
  - `20211103112507_world.sql:13-14`:
    - `UPDATE \`spell_proc_event\` SET \`procEx\` = \`procEx\` | 0x0020000 WHERE (\`procEx\` & 0x0080000);`
    - line 14 uses `\`procEx\` - 0x0080000`.
  - `20261211150000_world.sql:23-25`: `UPDATE \`quest_template\` SET \`RewRepValue1\` = -\`RewRepValue1\` WHERE \`RewRepValue1\` > 0 AND \`entry\` IN (...);` (multi-line statement; negative of column, not negative literal).
  - `20261216231000_world.sql:31-34`: `UPDATE \`creature_ai_scripts\` SET \`data_flags\` = \`data_flags\` | 16 WHERE ...;`
  - `20230921171542_world.sql:10-19`: multi-line `UPDATE \`mangos_string\` SET \`content_loc1\` = CONCAT(\`content_loc1\`, ' '), ... WHERE \`entry\` IN (...);`
- **`SET` variables in UPDATE:** 0 assignments whose LHS is a user variable (`@var`); 0 `:=` assignments in UPDATE. Standalone `SET @var` statements are covered in 2.8.
- **Repeated assignments of the same LHS within one UPDATE:** **2 statements / 1 file**:
  - `20210515110157_world.sql:13`: `UPDATE \`creature_template\` SET \`faction\` = 21, \`base_attack_time\` = 2000, \`base_attack_time\` = 2000, \`dmg_school\` = 5 WHERE \`entry\` = 10389;`
  - `20210515110157_world.sql:16`: same duplicate `\`base_attack_time\` = 2000, \`base_attack_time\` = 2000` with `dmg_school = 4` and `entry = 10388`.
- **Subquery RHS in UPDATE:** 0.
- **`WHERE`:** all 178,639 have a top-level `WHERE`; 0 missing-WHERE UPDATE; 0 `WHERE 1=1`/`TRUE` trivial-WHERE UPDATE.

### 2.3 `DELETE`

- Total 17,583 statements / 755 files; raw regex count was 17,689 matches / 757 files because of comments/strings.
- Single-table `DELETE FROM ... WHERE ...`: 17,582 statements / 754 files. Example: `20210515110157_world.sql:56`: `DELETE FROM \`creature_movement\` WHERE (\`id\` = 14480);`
- Multi-table/join `DELETE`: **1 statement / 1 file** (`20261218170400_world.sql:10-14`):
  ```sql
  DELETE t
  FROM `npc_trainer` AS t
  JOIN `creature_template` AS ct ON ct.`entry` = t.`entry`
  WHERE t.`spell` = 47340
    AND ct.`trainer_class` <> 7;
  ```
  This is counted as both multi-table and join in the inventory (1 statement each).
- Subquery in DELETE: 173 statements / 78 files; e.g. `20210619173040_world.sql:112`:
  `DELETE FROM \`gameobject\` WHERE \`guid\` IN (SELECT \`guid\` FROM \`game_event_gameobject\` WHERE \`event\` = 4);`
  followed by line 113 `DELETE FROM \`game_event_gameobject\` WHERE \`event\` = 4;`.
- **`ORDER BY` / `LIMIT` in DELETE:** 0 / 0.
- **`WHERE`:** all 17,583 have top-level `WHERE`; 0 missing-WHERE DELETE; 0 `WHERE 1=1`/`TRUE` trivial-WHERE DELETE.

### 2.4 `INSERT` (effective migration statements; excludes bookkeeping `migrations` INSERT)

- Total 26,818 statements / 836 files.
- Form breakdown:
  - `INSERT ... VALUES` total: 26,722 statements / 821 files.
    - With explicit column list: 22,859
    - Without column list: 3,863 statements / 11 files; example `20220316220003_world.sql:11`:
      `INSERT INTO \`conditions\` VALUES (7715, 11, 30056, 1, 0, 0, 0);`
  - Explicit column-list statements overall (including SELECT form with columns): 22,930 statements / 832 files.
  - `INSERT ... SELECT` form: **96 statements / 26 files**; examples:
    - `20210620150858_world.sql:305`: `INSERT INTO \`game_event_gameobject\` SELECT gameobject.guid, 7 FROM \`gameobject\` WHERE gameobject.guid BETWEEN @LUNAR_FESTIVAL_OGUID+1 AND @LUNAR_FESTIVAL_OGUID+286;`
    - `20261216231000_world.sql:10-12`: `INSERT INTO \`conditions\` (\`condition_entry\`, \`type\`, ...) SELECT 298402, -1, 85, 772, 0, 0, 0 WHERE NOT EXISTS (SELECT 1 FROM \`conditions\` WHERE \`condition_entry\` = 298402);`
  - Multi-row `VALUES`: 10,540 statements / 593 files; 146,367 total rows in multi-row statements; single-row: 16,182 statements / 624 files.
  - Largest multi-row INSERT: **17,620 rows**, 4,915,255 bytes, `20221107183131_world.sql:15-17635` (into `locales_item`).
- `INSERT IGNORE`: **30 statements / 10 files**; examples:
  - `20210727201033_world.sql:49`: `INSERT IGNORE INTO \`game_event_gameobject\` (\`guid\`, \`event\`) SELECT guid, @LUNAR_FESTIVAL_EVENT FROM gameobject WHERE id=180867;`
  - `20261215120000_world.sql:13-16` and `:19-22`: `INSERT IGNORE INTO npc_trainer (entry, spell, ...) SELECT ... FROM npc_trainer WHERE entry = 80855;` (and entry 3401).
- `INSERT ... SET col=val`: **0**.
- `INSERT ... ON DUPLICATE KEY UPDATE`: **0**.
- `INSERT ... SELECT ... WHERE`: 95 statements / 26 files contain a top-level `WHERE` (one `INSERT ... SELECT` lacks a top-level WHERE but includes nested subquery? The 96 SELECT-form count is the reliable total).
- Plain `INSERT INTO ... (cols) VALUES` example: `20210515110157_world.sql:30`:
  `INSERT INTO \`creature\` (\`guid\`, \`id\`, \`position_x\`, ...) VALUES ...;` (multi-row, starting line 30).

### 2.5 `REPLACE`

- Total **262 statements / 90 files**; all are `REPLACE INTO ... (columns) VALUES ...`.
- Single-row: 243 statements / 79 files; multi-row: 19 statements / 16 files; largest multi-row statement: **527 rows** at `20220224185216_world.sql:2541` (`REPLACE INTO \`npc_trainer_greeting\` ...`).
- No `REPLACE ... SET` or `REPLACE ... SELECT` form observed.
- Examples: `20210515110157_world.sql:1137` (`REPLACE INTO \`creature_spells\` ...`), `20210619111607_world.sql:13` (`REPLACE INTO \`npc_text\` ...`).

### 2.6 DDL inside the effective body

- **`ALTER TABLE`:** 144 statements / 61 files. Action clauses (a statement can contain multiple clauses; 65 statements are CHANGE-only, 46 ADD-COLUMN-only, 14 DROP-COLUMN-only, and 19 combine multiple action kinds):

| ALTER action kind | Clauses | Statements | Files | Verified example (file:line) |
| --- | ---: | ---: | ---: | --- |
| `ADD COLUMN` | 67 | 54 | 38 | `20211130215953_world.sql:13`; `20211223173746_world.sql:13` |
| `DROP COLUMN` | 43 | 15 | 9 | `20210615223353_world.sql:30`; `20210830151515_logon.sql:11`; `20220102005704_logs.sql:13`; `20220610151831_world.sql:225-228` |
| `CHANGE COLUMN` | 165 | 71 | 18 | `20220610151831_world.sql:229-232,249-252,263-265`; `20220613183352_world.sql:13` |
| `MODIFY COLUMN` | 2 | 2 | 1 | `20261216103000_characters.sql:13-14` (`guild_bank_money.money`), `:16-17` (`guild_bank_log.count`) |
| `ADD` key/constraint (`PRIMARY KEY`, etc.) | 11 | 11 | 10 | `20220102173737_world.sql:13-16`; `20220925023354_world.sql:124-126`; `20231116054516_world.sql:12-14` |
| `DROP` key/constraint (`PRIMARY KEY`, etc.) | 9 | 9 | 8 | same files/lines as above (`DROP PRIMARY KEY`) |
| `ALTER ... SET DEFAULT` | 1 | 1 | 1 | `20220826100652_logon.sql:11`: `ALTER TABLE \`uptime\` ALTER \`revision\` SET DEFAULT 'VMangos';` |

Selected exact DDL snippets:
- `20220102173737_world.sql:13-16`: `ALTER TABLE \`game_event_creature_data\` ADD COLUMN \`patch\` ... AFTER \`guid\`, DROP PRIMARY KEY, ADD PRIMARY KEY (\`guid\`, \`event\`, \`patch\`);`
- `20220925023354_world.sql:121-126`: adds `patch_max` column at line 121-122, then `ALTER TABLE \`game_graveyard_zone\` DROP PRIMARY KEY, ADD PRIMARY KEY (\`id\`, \`ghost_zone\`, \`patch_max\`) USING BTREE;`
- `20231116054516_world.sql:12-14`: `ALTER TABLE \`spell_proc_event\` DROP PRIMARY KEY, ADD PRIMARY KEY (\`entry\`, \`build_min\`, \`build_max\`);`
- `20220610151831_world.sql:225-228`: drops `dmg_min`, `dmg_max`, `dmg_multiplier`; `:229-232` adds `damage_multiplier`, `damage_variance` and renames/changes `dmg_school`→`damage_school`; `:249-252` changes resist columns; `:263-265` changes `gold_min`/`gold_max`.
- `20210830151515_logon.sql:11-...`: multi-column DROP on `account` (11+ columns dropped in one ALTER).
- `20220102005704_logs.sql:13-14`: `ALTER TABLE \`logs_characters\` DROP COLUMN \`clientHash\`;`

- **`CREATE TABLE`:** 36 statements / 27 files; 33 of 36 carry `IF NOT EXISTS` (observed; examples: `20220610151831_world.sql:13` `CREATE TABLE IF NOT EXISTS \`creature_classlevelstats\` ...`, `20210731083000_world.sql:15` `CREATE TABLE \`warden_scans\` ...`, `20210731110900_logs.sql:14` `CREATE TABLE \`system_fingerprint_usage\` ...`, `20220601082200_logs.sql:21` `CREATE TABLE \`logs_player\` ...`).
- **`CREATE TEMPORARY TABLE`:** 3 statements / 1 file (`20261206233000_world.sql:137,161,239` for `turtle_race_item`, `turtle_race_spell`, `turtle_race_action`); followed by `INSERT INTO ... VALUES`, `INSERT ... SELECT ... WHERE EXISTS (...)`, and `DROP TEMPORARY TABLE`.
- **`DROP TABLE`:** 20 statements / 10 files (e.g., `20210731083000_world.sql:12-13,123`; `20210731110900_logs.sql:12`; `20220523001700_logs.sql:13`; `20220601082200_logs.sql:12-20`; `20240926142033_world.sql:24` `DROP TABLE \`spell_affect\`;`).
- **`DROP TEMPORARY TABLE`:** 6 statements / 1 file (`20261206233000_world.sql:136,158,160,...`).
- **`TRUNCATE`:** 2 statements / 2 files: `20221107183131_world.sql:13` `TRUNCATE \`locales_item\`;`; `20250530110153_world.sql:17` `TRUNCATE TABLE \`transports\`;`.
- **`CREATE INDEX` / `CREATE VIEW` / `CREATE TRIGGER` / `CREATE PROCEDURE` / `CREATE FUNCTION` / `RENAME TABLE` inside effective bodies:** **0**. No DDL other than the `ALTER TABLE` action kinds above, `CREATE TABLE`, `CREATE TEMPORARY TABLE`, `DROP TABLE`, `DROP TEMPORARY TABLE`, and `TRUNCATE`.
- **Dynamic DDL caveat:** The 46 `ALTER TABLE ... ENGINE=InnoDB` fragments inside `SET @sql = IF(...)` in `20261218090000_characters.sql` are **string literals**, not executed DDL text at parse time; the lexical DDL count excludes them. A raw regex `ALTER TABLE` sweep finds 190 line matches across 62 files vs 144 actual ALTER TABLE statements across 61 files — the 46 dynamic strings are the difference.

### 2.7 Transactions

- `START TRANSACTION`: 1 statement / 1 file (`20261215114000_world.sql:9`).
- `COMMIT`: 1 statement / 1 file (`20261215114000_world.sql:20`).
- `ROLLBACK`: 0. `BEGIN WORK`: 0. `SET AUTOCOMMIT`: 0. `SAVEPOINT`: 0.
- Raw regex `COMMIT` hits occurred in 9 files / 15 lines, but all except `20261215114000_world.sql:20` are commit URLs or text inside comments/string literals (lexer-confirmed).

### 2.8 `SET`, user variables, and `SET NAMES`

- Total `SET` effective statements: 2,131 / 322 files.
  - `SET NAMES` (inside body): 50 statements / 34 files (see 1.3).
  - **`SET @variable` assignments:** **2,081 statements / 289 files**:
    - `=` form: 1,623 statements / 229 files.
    - `:=` form: 458 statements / 65 files.
    - Both forms occur in 5 files (229 + 65 − 289 = 5).
    - Multiple assignments in one `SET` statement: **0** observed (one variable assignment per SET).
    - Examples: `20210620150858_world.sql:13-14` (`SET @LUNAR_FESTIVAL_OGUID = 22202;`, `SET @LUNAR_FESTIVAL_POOL_TEMPLATE = 521;`); `20220224185216_world.sql:1840-1841` (`SET @CREATURE_0 := 6838;`, `SET @CREATURE_1 := 6839;`); `20260426065508_world.sql:11,13-14` (`SET @CGUID := 18809;`, `SET @MOVID=@CGUID;`, `SET @CGUID=@CGUID+1;`).
    - Common variable names include `@PTEMPLATE`, `@OGUID`, `@GGUID`, `@NPC`, `@MOVID`, `@POINT`, `@CGUID`, `@sql`; all 46 `@sql` assignments are the dynamic-SQL statements in `20261218090000_characters.sql`.
- Note: `SET NAMES`/`SET @var` are statement-initial inside the procedure body; they are not `UPDATE` assignments (0 user variables assigned in UPDATE).

### 2.9 Dynamic SQL (`PREPARE` / `EXECUTE` / `DEALLOCATE`)

- **Files with dynamic SQL: 1** — `sql/migrations/20261218090000_characters.sql` (15,040 bytes, 253 lines).
- Counts: **46 `PREPARE stmt FROM @sql;`**, **46 `EXECUTE stmt;`**, **46 `DEALLOCATE PREPARE stmt;`**, and 46 `SET @sql = IF(COALESCE((SELECT ...), ...), 'ALTER TABLE ...', 'DO 0');` statements = **184 dynamic-related effective statements**.
- Pattern repeats 46 times at 5-line spacing (examples lines 15-18 and 242-245):
  ```sql
  SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'characters'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `characters` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
  PREPARE stmt FROM @sql;
  EXECUTE stmt;
  DEALLOCATE PREPARE stmt;
  ```
- Each `SET @sql` contains an `IF(...)` expression, a `COALESCE`/subquery against `information_schema.TABLES`, string literals containing DDL (`ALTER TABLE ... ENGINE=InnoDB ROW_FORMAT=DYNAMIC`) and `'DO 0'`; these spans must be preserved as dynamic/opaque. No other file has actual `PREPARE`/`EXECUTE`/`DEALLOCATE` statements (raw regex hits in 13 other files are all words in comments/strings, e.g. quest text containing "prepare"/"Execute").

### 2.10 Conditionals/control statements inside body beyond guard

- **0** effective statements begin with or form control/compound statements (`IF`, `ELSE`, `ELSEIF`, `END IF`, `CASE`, `WHEN`, `WHILE`, `REPEAT`, `LOOP`, `BEGIN`, `END`, `DECLARE`, `RETURN`, `SIGNAL`, `CALL`, etc.).
- The only actual SQL `IF` outside the wrapper guard is the **`IF()` scalar function** inside the 46 `SET @sql = IF(...)` statements in `20261218090000_characters.sql` (e.g., line 15). It is an expression, not a stored-procedure control branch.
- The wrapper itself has one guard `IF ... THEN ... END IF` per file (old `IF v[ =] 0` or new `IF NOT EXISTS`); no nested `IF`/`ELSE` blocks exist.
- Control-only inner statements = **0**; comments-only inner segments = 1,251 (all trailing `-- End of migration.`); whitespace-only trailing segments = 43.

### 2.11 Quoted strings, escapes, Unicode, comments, and backticks

All counts below are from the effective-body lexical scan unless noted.

- **Strings:** 494,329 string-literal tokens total:
  - Single-quoted: 488,203 across 833 files.
  - Double-quoted: 6,126 across 66 files (treated as SQL string literals; no `ANSI_QUOTES`-style identifier parsing is consistent with the corpus). Examples: `20210628233951_world.sql:15-16` uses `"With alchemy..."` and `""` in `INSERT ... VALUES`; `20241023190300_world.sql:102` uses `"Ich habe bisher..."` in `UPDATE ... SET ...="..."`.
  - 2,319 strings contain a semicolon inside the string (affecting 2,260 statements across 44 files); e.g. `20210619111607_world.sql:134` (`'Master Carevin,\r\n\r\n... $g himself : herself; ...'`) and HTML/CSS text in later locale strings.
  - 16,432 strings contain a backslash (199 files); 30,005 backslash-escape sequences observed inside strings; e.g. `20210515110157_world.sql:363` `'Officer\'s Door'`; `20210619111607_world.sql:134` has `\r\n` escape text.
  - 4,127 single-quoted strings contain SQL-standard doubled quotes `''`; e.g. `20210805151355_world.sql:16` (`'Oui, j''ai senti ...'`, also French text with `n''est-ce pas`); double-quoted `""` was also observed (e.g. `20210628233951_world.sql:16`).
  - 158,050 strings contain non-ASCII bytes across 39 files; all files are valid UTF-8 with 0 BOM. Examples: Korean `20230428142729_world.sql:3429`; French/German text `20230428142729_world.sql:3430-3431`; Cyrillic in `20210628233951_world.sql:16`.
  - Multiline string literals: 51 strings in 2 files (`20230318055341_world.sql`, e.g. lines 6336/6343 Korean text; `20241004165522_world.sql`, e.g. lines 271/287/477 German HTML with actual CRLF inside quotes).
- **Comments (guard-body bytes):** 94,192 `--` comments across 1,287 files; 1,611 `/* ... */` block comments across 58 files; **0** `#` comments; **0** `/*! ... */` conditional comments. Block comments can contain SQL-looking text/URLs; e.g. `20210731083000_world.sql:30` `/*Data for the table \`warden_scans\` */`; `20220224185216_world.sql:5328` contains a long block comment with copied quest SQL/URLs. Raw regex over the corpus found 573 `#` occurrences in 41 files, but all are inside strings or `--` comment bodies, not `#` line comments.
- **Backticks:** 1,107,417 backtick identifier tokens in a full-file scan; present in all 1,294 files; no doubled-backtick token observed (plain `` `name` `` identifiers; e.g., `\`migrations\``, `\`creature_template\``).
- **Backslash vs doubled quote semantics:** both `\'` and `''` appear; the same German text is written with single quotes in `20230428142729_world.sql:3431` and with double quotes in `20241023190300_world.sql:102` after single-quote escaping; value comparison/audit must unescape/normalize quote syntax, while span preservation must keep the original bytes.

### 2.12 File-size and statement-length extremes

- Total corpus size: 61,706,075 bytes across 1,294 files.
- Smallest file: `20260826140914_logs.sql` — 459 bytes, 21 lines; smallest effective body: `20210618144718_world.sql` — 1 statement.
- Largest file: `20221107183131_world.sql` — 4,915,732 bytes, 17,644 lines (also contains the largest native and inner statements); second largest: `20230318055341_world.sql` — 4,322,272 bytes; `20220610151831_world.sql` — 3,114,268 bytes, 38,690 lines, **38,412 effective statements**.
- Largest native statement: 4,915,532 bytes (`20221107183131_world.sql`, `CREATE PROCEDURE` starting line 4).
- Largest effective inner statement: **4,915,255 bytes**, `20221107183131_world.sql:15-17635` — a single 17,620-row `INSERT INTO \`locales_item\` ... VALUES ...`.
- Next largest inner statements (bytes / file:line):
  - 206,669 — `20220613183352_world.sql:22` (`INSERT INTO creature_template ...`)
  - 148,894 — `20210623174520_world.sql:334` (`INSERT INTO gameobject ...`)
  - 143,204 — `20211215111415_world.sql:1811` (`INSERT INTO gameobject ...`)
  - 114,596 — `20211215111415_world.sql:3077` (`INSERT INTO pool_gameobject ...`)
  - 114,438 — `20210727201033_world.sql:1335` (`INSERT INTO gameobject ...`)
- Longest statement with comments stripped? The lexer spans above include internal whitespace; no statement exceeds 100 KB except these 6 (all mega-INSERTs; 6 statements ≥100 KB).

---

## 3. Parsing difficulty classification and required tests

### 3.1 Difficulty by construct

| Construct | Difficulty | Why / parser requirement |
| --- | --- | --- |
| Wrapper / guard / bookkeeping extraction | Straightforward with line-oriented + quote-aware scanning | Three guard forms; bookkeeping insert can be first after `THEN` (old) or last before `END IF` (new, 41 files); unquoted ID in 1 file; missing trailing DROP in 2 files; top-level SET NAMES/DROP TABLE prelude/postlude; transaction-wrapped insert in 1 file. Do not assume fixed line numbers. |
| `DELIMITER` directives | Straightforward but line-state sensitive | Only `??` then `;`; case variants; trailing space; CRLF/LF; directives must be recognized only at start of line with no partial statement; native splitter must be reproduced exactly for top-level counts. |
| Single-table DML (`UPDATE`/`DELETE`/`INSERT`/`REPLACE`) | Straightforward once tokenized | Multi-row values, nested function parentheses, arithmetic/bitwise expressions, strings with `;`, comments, double quotes, backslash escapes; split SET commas only at parenthesis depth 0; `&&`/`||` logical operators appear (e.g. `20240926142033_world.sql:19-21` uses `&&`). |
| Multi-table UPDATE/DELETE, joins, subqueries | Needs dialect-aware tokenizer | 4 UPDATE multi-table/join statements and 1 `DELETE t FROM ... JOIN ...`; aliases and qualified columns (`T1.\`effectItemType1\``); `DELETE ... WHERE guid IN (SELECT ...)` (173 statements); `INSERT ... SELECT ... WHERE EXISTS/NOT EXISTS`; parenthesis-depth tracking is mandatory. |
| Expressions, assignment parsing | Needs tokenizer; not regex | 267,031 assignments; bitwise `&`, `\|`, `~`, shifts, `-column`, `CONCAT(...)`, `-num`; `&&`; strings containing commas/parentheses/keywords; alias heuristic is approximate (report alias defensively). |
| DDL `ALTER TABLE` / CREATE / DROP / TRUNCATE | Straightforward with clause-aware tokenizer | Multi-action ALTER (one statement can contain ADD COLUMN + DROP PRIMARY + ADD PRIMARY + CHANGE); `CHANGE COLUMN old new ..., MODIFY COLUMN ..., ALTER ... SET DEFAULT`; `CREATE TABLE` with ENUM/COMMENT strings; `CREATE/DROP TEMPORARY TABLE`; `TRUNCATE [TABLE]`; 0 CREATE INDEX/VIEW/TRIGGER/routine inside effective body. |
| `SET @var` / `SET NAMES` / transactions | Straightforward tokenizer | 2,081 standalone `SET @` statements; `=` and `:=` forms; one assignment per SET; `SET NAMES` both top-level and inside body (50 inner); only 1 transaction file (`START TRANSACTION`/`COMMIT`). |
| Dynamic SQL (`SET @sql`, `PREPARE`, `EXECUTE`, `DEALLOCATE`) | **Dynamic / opaque; preserve spans** | Only 1 file (`20261218090000_characters.sql`), 46 repeats; DDL payload lives inside string literals of `IF(COALESCE(..., 'ALTER TABLE ...', 'DO 0'))`; parser must not classify embedded DDL as static DDL; must preserve full statement and string token spans; count 46 of each keyword. |
| Conditional/control statements beyond guard | Straightforward: none exist | 0 inner control statements; need to distinguish `IF()` scalar function (46 occurrences in dynamic SET) from an `IF ... THEN` statement; no inner `BEGIN/END`, loops, CASE, CALL. |
| Strings/comments/quotes/Unicode | **Needs dialect-aware tokenizer** | 2,319 semicolon strings; 16,432 backslash strings; 4,127 doubled-quote strings; 6,126 double-quoted strings in 66 files; 51 multiline strings; 158,050 non-ASCII strings; 1,611 SQL-like block comments; native splitter strips comments while inner audit needs comments/markers; all UTF-8 valid. |
| Repeated LHS assignments / correction chains / broad writes | Depends on correct tokenization; no single regex | Duplicate LHS within one UPDATE (2 statements, `20210515110157:13,16`); semantically equal values across quote styles (`20230428142729:3431` vs `20241023190300:102`); chain detection needs timestamp ordering and quote/escape normalization; catch-all detection needs top-level `WHERE` and `WHERE` predicate classification (0 missing-WHERE writes, but broad predicates exist). |
| Malformed/edge file handling | Straightforward validation + explicit anomaly reporting | 2 missing trailing DROPs; 2 no final newline; 2 mixed EOL; 1 unquoted ID; 41 new guard; 5 old files missing Add marker; 1 old missing End marker; 2 trailing top-level DROP TABLE; 0 invalid UTF-8; 0 unclosed strings/comments. |

### 3.2 What regex-only parsing would get wrong in this corpus (observed evidence)

1. **Keywords in comments/strings/block comments:** raw regex counts `UPDATE` 178,897 / 926 files vs lexical 178,639 / 923; `DELETE` 17,689 / 757 vs 17,583 / 755; `PREPARE` 14 files/124 lines vs only 1 actual file/46 statements; `COMMIT` 9 files/15 lines vs 1 actual statement; `ALTER TABLE` 190 lines/62 files vs 144 statements/61 files because 46 dynamic `ALTER TABLE` strings in `20261218090000_characters.sql` are inside quotes. `#` has 573 raw matches but 0 actual hash comments.
2. **Semicolons in strings:** 2,319 strings contain `;` (2,260 effective statements across 44 files). A naive split at `;` would break multi-line statements such as `20210619111607_world.sql:134` and HTML/CSS strings.
3. **Escaped/doubled quotes and backslashes:** 16,432 strings with backslashes, 4,127 with `''`; e.g. `'Officer\'s Door'` (`20210515110157:363`), `'Oui, j''ai senti...'` (`20210805151355:16`), Windows/HTML escapes `\r\n` in `20210619111607:134`. A regex `'[^']*'` or splitting on `'` fails; a tokenizer must handle both backslash escape and doubled quote, and treat backtick as non-backslash-escaped (doubled backtick only; none observed).
4. **Double-quoted strings:** 6,126 strings across 66 files use `"..."` as values (not identifiers), including empty `""` in `20210628233951:16` and `"..."` in `20241023190300:102`. A parser assuming ANSI_QUOTES would misparse table/column vs string; default MariaDB semantics must be configured.
5. **Unicode and multiline strings:** valid UTF-8 strings include Cyrillic, Korean, German/French, HTML with CRLF inside quotes (`20241004165522:271,287,477`), Korean multiline (`20230318055341:6336,6343`). Byte-oriented scanning avoids corrupting multibyte characters; string state must persist across newlines.
6. **Comments stripped vs preserved:** native `SplitSqlStatements` drops comments (94,192 line comments + 1,611 block comments in body; only a single space remains for block comments); marker `-- turtle-dump` and trailing `-- End of migration.` are invisible in native emitted statements. A parser needing comments/markers must retain raw spans; a parser using native output cannot recover them.
7. **`IF()` vs `IF` statement:** 46 scalar `IF(COALESCE(...), 'ALTER TABLE ...', 'DO 0')` expressions inside `SET @sql` are not stored-procedure control statements; a regex `\bIF\b` or line-start `IF` heuristic would misclassify them or miss multi-line control syntax.
8. **Commas/parentheses in assignment and value lists:** multi-row `VALUES` with nested parentheses/functions and 267,031 UPDATE assignments require depth-aware splitting; regex comma splitting fails on function calls, `CONCAT(...)`, subqueries, and values containing commas in strings.
9. **Alias/multi-table grammar:** `UPDATE t1 T1, t2 T2 SET T1.col = T2.col` and `DELETE t FROM npc_trainer AS t JOIN creature_template AS ct ...`; regex parsing of table names/SET/WHERE breaks on aliases, `JOIN`, `USING`, and newlines.
10. **Delimiter/line-state rules:** native splitter recognizes `DELIMITER` only at line start with whitespace-only pending statement and requires space/tab after keyword; trailing spaces after `;` occur in 664 files; 47 uppercase pairs are LF-only and others CRLF; a naive `split(';')` cannot handle `??`-delimited procedure bodies at all (the procedure body is 14.5%+ of corpus bytes in individual rows; 5,211 native vs 228,372 inner segments).

### 3.3 Proposed synthetic fixtures / tests (do not modify migration SQL)

1. **Native splitter parity fixtures** (compare Python port byte-for-byte with expected native output):
   - BOM prefix; CRLF/LF; `delimiter ??`, `DELIMITER ??`, `delimiter ; ` trailing space, directive not at line start, directive after partial statement, directive with no following space/tab.
   - `??` delimiter with `;` inside procedure body; semicolon in `'...'`, `"..."`, `` `...` ``, backslash-escaped quote, doubled quote, block comment, `--` comment, `#` comment; `/*! ... */` preserved; `--` without following whitespace not a comment; block comment containing `*/` end; statement that is only comment/whitespace (must not emit native statement).
2. **Wrapper/guard fixtures:** each of the 3 guard variants; quoted vs numeric ID; old bookkeeping immediately after `THEN` vs new bookkeeping immediately before `END IF`; missing trailing `DROP PROCEDURE`; prelude `SET NAMES`; trailing top-level `DROP TABLE`; `START TRANSACTION`/`COMMIT` around bookkeeping; turtle comment line 1 vs body; missing Add/End markers; mixed EOL; no final newline.
3. **Inner lexer fixtures:** comment-only trailing segment (`-- End of migration.`); whitespace-only trailing; string with `;`, `\'`, `''`, `\r\n`, `\"`, actual newline, Unicode; backtick containing `;`; `#` inside string/`--` comment vs actual hash comment; `/*` inside string; nested parentheses/commas in `INSERT ... VALUES` and `UPDATE SET a = CONCAT(...), b = ...`; `&&`/`||`; multi-line `ALTER TABLE` with multiple clauses; dynamic `SET @sql = IF(COALESCE((SELECT ...), 'InnoDB') <> 'InnoDB', 'ALTER TABLE ...', 'DO 0'); PREPARE ...; EXECUTE ...; DEALLOCATE ...;` preserving spans and not splitting on `;` inside quoted DDL.
4. **Construct classifier fixtures:**
   - UPDATE: single, comma-joined, JOIN, alias, ORDER BY/LIMIT (0 cases negative), duplicate LHS same value, arithmetic/bitwise, `-column`, `-num`, expression with function, subquery (0 cases); assert counts/overlaps.
   - DELETE: single, multi-table join (`DELETE t FROM ... JOIN`), subquery, no-WHERE (assert 0 in real corpus), ORDER/LIMIT (assert 0).
   - INSERT/REPLACE: with/without columns, single/multi-row, IGNORE, SELECT, SET form (assert 0 real), ON DUPLICATE KEY UPDATE (assert 0 real), REPLACE multi-row.
   - DDL: `ALTER TABLE` each action and mixed-action statement; `CREATE TABLE [IF NOT EXISTS]`, `CREATE TEMPORARY TABLE`, `DROP [TEMPORARY] TABLE`, `TRUNCATE [TABLE]`; dynamic DDL string must not count as DDL.
   - Control vs function: `IF()` in SET must not count as control; wrapper guard must not count as effective migration statement; `SET NAMES` top-level vs inner counted separately; `SET @var` `=` and `:=`, no multi-assignment.
5. **Audit/diff fixtures:** repeated same-value LHS in one UPDATE (`base_attack_time` twice); same table/key/column/value in two migrations; correction chain sorted by timestamp (`pool_template.entry=1090.max_limit` sequence); single vs double quoted equivalent values (`20230428142729:3431` vs `20241023190300:102`); conditional guard predicates; broad-predicate UPDATE without key; ensure no-WHERE catch-all classified distinctly; DDL column/key before/after; ensure dynamic/opaque statement spans survive and old_migrations is never indexed.

---

## 4. Audit examples: repeated writes, correction chains, conditionals, catch-alls, DDL changes

All examples are audit evidence only; no SQL was edited.

### 4.1 Repeated same-value assignments

- **Duplicate LHS with identical value inside one UPDATE:**
  - `20210515110157_world.sql:13`: `... SET \`faction\` = 21, \`base_attack_time\` = 2000, \`base_attack_time\` = 2000, \`dmg_school\` = 5 WHERE \`entry\` = 10389;`
  - `20210515110157_world.sql:16`: same duplicate assignment of `base_attack_time = 2000` for `entry = 10388`.
- **Identical UPDATE statements repeated within one file:** 977 duplicate-statement groups (same normalized statement repeated in one file); most concentrated in `20230118142203_world.sql` (e.g. 16 copies of statements at lines 1469, 1541, 1613, 1685, 1757, 1829, 1901, 2317, ...; repeated locale updates).
- **Same table/key/column/value repeated across migrations:**
  - `gameobject_template.entry=181207.size=2`: `20210515110157_world.sql:19` (`UPDATE \`gameobject_template\` SET \`size\` = 2, \`data0\` = 1634, \`data1\` = 18015 WHERE \`entry\` = 181207;`) and `20210619111607_world.sql:123` (`UPDATE \`gameobject_template\` SET \`size\`=2 WHERE \`entry\`=181207;`).
  - `quest_template.entry=2479.SrcSpell=0`: `20210515110157_world.sql:787` (`SET \`SrcSpell\`= 0 WHERE \`entry\` = 2479`) and `20261214115543_world.sql:238` (`SET \`SrcSpell\` = 0 WHERE \`entry\` = 2479`).
  - Broad repeated update: `UPDATE \`creature\` SET \`wander_distance\`=0 WHERE \`movement_type\` = 2;` in `20260417132047_world.sql:955` and `20260426065508_world.sql:2505`.
  - There are 4,212 grouped `(table, WHERE key, column, value)` groups with ≥2 simple single-table UPDATE writes across the corpus; these are representative exact examples, not an exhaustive listing.

### 4.2 Correction chains (same table/key/column written by later migrations)

- **Clear numeric chain — `pool_template.entry=1090.max_limit` (6 migrations, values 19 → 2224 → 24 → 15 → 10 → 1):**
  - `20220501213609_world.sql:4905`: `UPDATE \`pool_template\` SET \`max_limit\`=19 WHERE \`entry\`=1090;`
  - `20220829174011_world.sql:687`: `UPDATE \`pool_template\` SET \`max_limit\`=2224 WHERE \`entry\`=1090;`
  - `20220918154102_world.sql:788`: `UPDATE \`pool_template\` SET \`max_limit\` = 24 WHERE \`entry\` = 1090;` (comment at line 787: `-- Correct max limit for pool 1090`)
  - `20241214084907_world.sql:252`: `UPDATE \`pool_template\` SET \`max_limit\` = 15 WHERE \`entry\`=1090;`
  - `20250216202539_world.sql:552`: `UPDATE \`pool_template\` SET \`max_limit\` = 10 WHERE \`entry\` = 1090;`
  - `20250504105856_world.sql:123`: `UPDATE \`pool_template\` SET \`max_limit\` = 1 WHERE \`entry\` = 1090;`
- **Quote-style normalization matters in chains — `locales_quest.entry=2747.RequestItemsText_loc3`:**
  - `20210805151355_world.sql:1582`: `UPDATE \`locales_quest\` SET \`RequestItemsText_loc3\`='', ... WHERE ...` (entry 2747)
  - `20230426074021_world.sql:368`: later German text (single-quoted)
  - `20230428142729_world.sql:3431`: `UPDATE \`locales_quest\` SET \`RequestItemsText_loc3\` = 'Ich habe bisher nur sehr wenige Eier ...' WHERE \`entry\`=2747;`
  - `20241023190300_world.sql:102`: same German text with **double-quoted** value: `UPDATE \`locales_quest\` SET \`RequestItemsText_loc3\`="Ich habe bisher nur sehr wenige Eier ..." WHERE \`entry\` = 2747;`
  - A raw byte comparison sees the last two as different; an unquoted/unescaped semantic comparator sees the same value.
- **Other observed chain families:** `locales_quest.entry=2747..2750/4381..4386/4801` request text changes, `pool_template.entry=329/325` max_limit changes, and 17,207 grouped chain candidates in the simple single-table UPDATE parser; the examples above are verified exact paths/lines.

### 4.3 Conditional writes

- `20261215114000_world.sql:14`: updates `spell_template.script_name` only when `entry=26180` and `(\`script_name\` = '' OR \`script_name\` IS NULL OR \`script_name\` = 'spell_hunter_wyvern_sting')`; `:17` updates `item_template.script_name` only when `entry=100035` and old value is `''`/`NULL`.
- `20261211150000_world.sql:23-25` (and 26-35 etc.): `UPDATE \`quest_template\` SET \`RewRepValue1\` = -\`RewRepValue1\` WHERE \`RewRepValue1\` > 0 AND \`entry\` IN (1367, 1368, 1382, 9266, 9267, 9268, 40184, 40259);` — arithmetic write conditioned on current value sign and entry list.
- `20261216231000_world.sql:10-12`: `INSERT INTO \`conditions\` ... SELECT ... WHERE NOT EXISTS (SELECT 1 FROM \`conditions\` WHERE \`condition_entry\` = 298402);` — idempotent conditional insert.
- `20261216231000_world.sql:31-34`: `UPDATE \`creature_ai_scripts\` SET \`data_flags\` = \`data_flags\` | 16 WHERE \`id\` IN (...) AND \`command\` = 15 AND \`target_type\` = 4 AND \`delay\` = 0 AND \`data_flags\` = 8;` — read-modify conditional guard.
- `20261215120000_world.sql:13-16` and `:19-22`: `INSERT IGNORE INTO npc_trainer (...) SELECT ... FROM npc_trainer WHERE entry = 80855;` (clone/conditional source row).

### 4.4 Catch-all DELETE/UPDATE

- **Zero syntactically catch-all statements:** 0 UPDATE and 0 DELETE lack a top-level `WHERE`; 0 have `WHERE 1=1`/`WHERE TRUE` (token-level verified: 178,639/178,639 UPDATE and 17,583/17,583 DELETE have top-level WHERE).
- Broad-predicate examples that are the closest observed catch-all forms (still conditional, but not keyed by a single primary key):
  - `20260417132047_world.sql:955` and `20260426065508_world.sql:2505`: `UPDATE \`creature\` SET \`wander_distance\`=0 WHERE \`movement_type\` = 2;` (all creatures of movement type 2; repeated in two migrations).
  - `20210515110157_world.sql:347`: `DELETE FROM \`creature_loot_template\` WHERE \`item\` = 18266;` (no entry/guid key; deletes all rows for that item).
- Catch-all DDL (full-table replacement/clear, not DML):
  - `20221107183131_world.sql:13`: `TRUNCATE \`locales_item\`;`
  - `20250530110153_world.sql:17`: `TRUNCATE TABLE \`transports\`;`

### 4.5 DDL changing columns/keys

- **Add column:** `20211130215953_world.sql:13` (`ALTER TABLE \`creature_template\` ADD COLUMN \`spawn_spell_id\` ...`); `20211223173746_world.sql:13` (`ALTER TABLE \`item_template\` ADD COLUMN \`wrapped_gift\` ...`); `20220103002502_world.sql:13` (`ALTER TABLE \`creature_ai_scripts\` ADD COLUMN \`priority\` ...`).
- **Drop column:** `20210615223353_world.sql:30` (`ALTER TABLE \`transports\` DROP COLUMN \`guid\`;`); `20210830151515_logon.sql:11-...` (many `DROP COLUMN` clauses on `account`); `20220102005704_logs.sql:13-14` (`ALTER TABLE \`logs_characters\` DROP COLUMN \`clientHash\`;`); `20220610151831_world.sql:225-228` (`DROP COLUMN \`dmg_min\`, \`dmg_max\`, \`dmg_multiplier\``).
- **Change/rename/retype column:** `20220610151831_world.sql:229-232` (`ADD COLUMN damage_multiplier/damage_variance` and `CHANGE COLUMN dmg_school damage_school TINYINT(4) ...`); `:249-252` (`CHANGE COLUMN holy_res/fire_res/... SMALLINT(5) ...`); `:263-265` (`CHANGE COLUMN gold_min/gold_max MEDIUMINT(8) ...`); `20220613183352_world.sql:13` (`CHANGE COLUMN detection_range ... FLOAT ...`); `20240926142033_world.sql:13-16` (`ALTER TABLE spell_template CHANGE COLUMN effectItemType1/2/3 ... BIGINT UNSIGNED ...`).
- **Modify column:** `20261216103000_characters.sql:13-14` (`ALTER TABLE \`guild_bank_money\` MODIFY COLUMN \`money\` int(10) unsigned NOT NULL DEFAULT 0;`); `:16-17` (`ALTER TABLE \`guild_bank_log\` MODIFY COLUMN \`count\` int(10) unsigned NOT NULL;`).
- **Add/drop keys and constraints:** `20220102173737_world.sql:13-16` (`ADD COLUMN patch`, `DROP PRIMARY KEY`, `ADD PRIMARY KEY (guid, event, patch)`); `20220925023354_world.sql:121-126` (`ADD patch_max` then `DROP PRIMARY KEY, ADD PRIMARY KEY (id, ghost_zone, patch_max) USING BTREE`); `20231116054516_world.sql:12-14` (`ALTER TABLE spell_proc_event DROP PRIMARY KEY, ADD PRIMARY KEY (entry, build_min, build_max)`).
- **Table create/drop:** `20210731083000_world.sql:12-15` (`DROP TABLE IF EXISTS warden_checks/warden_scans` then `CREATE TABLE warden_scans`); `20210731110900_logs.sql:12-14`; `20220601082200_logs.sql:12-21` (drop old log tables/create `logs_player`); `20240926142033_world.sql:24` (`DROP TABLE spell_affect`); `20261206233000_world.sql:136-162` (temporary table create/populate/drop sequence).

---

## 5. Actual required count summary

| Metric | Value |
| --- | ---: |
| Active top-level `.sql` migrations | 1,294 |
| Total bytes | 61,706,075 |
| Native top-level statements (`SplitSqlStatements` port) | 5,211 |
| Native statement count distribution | 4:1,255; 5:37; 3:2 files |
| Inner raw semicolon segments | 228,372 |
| Effective inner code statements | 225,784 |
| Bookkeeping `INSERT INTO migrations` segments | 1,294 |
| Inner comments-only segments | 1,251 (all trailing) |
| Inner whitespace-only trailing segments | 43 |
| Inner control-only statements | 0 |
| Files with dynamic SQL | 1 (`20261218090000_characters.sql`) |
| Dynamic statement counts | 46 `SET @sql`, 46 `PREPARE`, 46 `EXECUTE`, 46 `DEALLOCATE` |
| Files with `SET @var` statements | 289 (2,081 statements; `=` 1,623 / `:=` 458) |
| Files with DDL in effective body | 61 ALTER TABLE; 28 CREATE; 11 DROP |
| Largest native statement | 4,915,532 bytes (`20221107183131_world.sql`, from line 4) |
| Largest effective inner statement | 4,915,255 bytes (`20221107183131_world.sql:15-17635`, 17,620 rows) |
| Largest file | `20221107183131_world.sql` (4,915,732 bytes, 17,644 lines) |
| Smallest file | `20260826140914_logs.sql` (459 bytes, 21 lines) |
| Largest effective-statement count file | `20220610151831_world.sql` (38,412 statements) |
| Smallest effective-statement count file | `20210618144718_world.sql` (1 statement) |
| Files with unclosed quote/comment | 0 |
| Files invalid UTF-8 / with BOM | 0 / 0 |
| Files missing trailing `DROP PROCEDURE` | 2 |
| Files with trailing top-level `DROP TABLE` | 2 |
| Files with no final newline | 2 |
| Files with mixed CRLF/LF | 2 |
| Files with unquoted guard ID | 1 |
| New guard style files | 41 |
| Old guard style files | 1,253 (668 `IF v=0`, 585 `IF v = 0`) |
| Top-level prelude `SET NAMES` files/statements | 35 / 35 |
| Inner-body `SET NAMES` files/statements | 34 / 50 |
| Turtle marker files/lines | 73 / 73 (68 on top, 5 converter) |

### Files written

- `docs/database/migration-index/sql-dialect.md` (this file only).
- No migration SQL, source, build, or other file was modified. No commit/push/deploy was performed.
