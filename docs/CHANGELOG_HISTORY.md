# Turtle WoW VMaNGOS Core (`core`) — Change & Import History

## 2026-12-17 ? Second pre-hardfork batch

- Confirm the transmog replica insert before exposing the new ID. A failed insert leaves the existing appearance and Fashion Coin intact.
- Notify WorldScript channel listeners only when the message passes delivery checks, while retaining trusted server broadcasts and the existing sender-only echo.
- Reconcile remaining Turtle class-trainer prices and levels from the donor's guarded rules, including the Reshift price. The Plate Mail row remains in the earlier migration.
- Complete the remaining Eluna module gaps in mod-twow-eluna: OnFirstLogin/GameObjectSpawn hooks, cancellable pre-send chat dispatch with world-thread chat routing, map-leave timer release, weather dispatch, startup-only Eluna.Enabled, map thread-limit clamping, and removal of packet bridges. Generic core hooks: `PlayerScript::CanSendChatMessage`, `AllMapScript::OnWeatherChange`, world-thread chat requirement, and single GameObject spawn/respawn event semantics.
- Adapt mserajnik vmap extractor doodad-set selection in `Doodad::ExtractSet` (set 0 plus placement set, set 0 fallback). The other reviewed extractor/mmap candidates are already present or superseded in core.
- Restore Duln Ashtotem's stable-master service in the on-top world migration.
- Dispatch first-login scripts after login scripts and fire battleground module start/end hooks at match start and end.

## 2026-12-17 ? Focused pre-hardfork ports

- Restore five class-trainer flags and their original spell lists, Elder Krasheen's mage training, Horsekeeper Geringt's riding service, four stable-master flags, five training-level corrections, Mayten Boomrifle's Mail, and Grizzie the Enforcer's Plate Mail. Preserve build ranges on copied trainer rows. Add four Horde barbershop chairs and four mirrors without replacing existing spawn GUIDs.
- Restore a temporarily dismissed pet after Tonk control ends. Let the vmap extractor process `.mdl` displays and report unreadable listed archives as failures.
- Generate the revision header in the configured build directory, handle character-screen idle timer rollover, and report malformed module settings with file and line.

> **Read-Only Reference Flag:** `C:\Users\Admin\AntigravityProfiles\Projects Twow\Turtle wow core\tortoise-wow-original-dev` is strictly read-only and serves as the reference flag for Turtle WoW custom content (spells, talents, items, creatures, quests, encounters). No Turtle WoW custom content was altered.

---

## 2026-12-17 ? Herzeleid donor audit and ports

- Add a [commit-by-commit inventory](turtle-port/herzeleid_commits.tsv) and record donor coverage and remaining work in the [master plan](PLANS.md#herzeleid-donor-audit-and-import).
- Reject vendor sales that would lose proceeds at the account's gold cap and suppress the generic merchant error when an otherwise valid merchant moves out of range.
- Clean up rejected offline mail queries, skip repeated group-leader assignments, guard missing waypoints, and recover auction items when the originating auction house is invalid.
- Restore Black Ash Coalpits exploration parity, Doc Mixilpixil's instructions, Rift Tear's tradeable enchantment, and the Dragonmaw Reserve Gate when it loads before the saved boss.
- Restore the Withered Cross quest turn-in and grave props, Zalsu the Wanderer's route and greeting, and Anna Lacroix's Syndicate reputation stock.
- Applied 49 pending world migrations to the shipped snapshot in disposable MariaDB. Reapplied the three new migrations and verified quest bindings, new rows, exploration level, vendor stock and the existing five-second cooldown. The isolated core-only and static TortoiseBots Release builds linked and both reached world initialization with empty database error logs. These startup probes used on-demand terrain loading. All 11 port contract tests passed, and the world snapshot checker accepted the migration registration.

## 2026-12-16 — World DB Fixes: EventAI Healing Targets & Fallenroot Rogue `SET_INST_DATA`

- **`sql/migrations/20261216171500_world.sql`** (`-- turtle-dump: on top`):
  - Switched `creature_ai_scripts` `6278902` (Blackroot Shaman), `6280701` (Lunarclaw Elder), and `6293002` (Fallen One Seer) from `target_type = 17` (`TARGET_T_FRIENDLY_INJURED`) to `target_type = 0` (`TARGET_T_PROVIDED_TARGET`) so `EVENT_T_FRIENDLY_HP` heals the triggered target instead of logging `FindScriptTargets` failures.
  - Deleted invalid `creature_ai_events` / `creature_ai_scripts` `478903` (Fallenroot Rogue `SCRIPT_COMMAND_SET_INST_DATA` on open-world Map 1).

## 2026-12-16 — World DB Fixes: Vendor Lists, Dorius Stonetender Movement, and Orphaned Quest 6641 Scripts

- **`sql/migrations/20261216165000_world.sql`** (`-- turtle-dump: on top`):
  - Removed erroneous `UNIT_NPC_FLAG_VENDOR` (`4`) from `creature_template` `2834` (Myizz Luckycatch, Fishing Trainer) and `80933` (Gizzix Grimegurgle, Questgiver).
  - Populated `npc_vendor` with the 19-weapon inventory for `62571` (Grexx `<Weapons>` in Stormbreaker Point, Balor).
  - Ensured `creature` `guid = 6823` (`id = 8284`, Dorius Stonetender) has `movement_type = 0, wander_distance = 0`.
  - Deleted unreferenced `quest_start_scripts` `6641` and `generic_scripts` `66410` (superseded by C++ `npc_muglash` + `20261216111500_world.sql`).

## 2026-12-16 — Serialize `Pet::SavePetToDB` & Idempotent `character_pet` Save

- **`src/game/Objects/Pet.cpp` (`Pet::SavePetToDB`):** Passed `ownerLow` to `CharacterDatabase.BeginTransaction(ownerLow)` so pet saves serialize on the owner's DB worker, and switched `INSERT INTO character_pet` to `REPLACE INTO character_pet` to prevent duplicate-key (`1062`) errors.

## 2026-12-16 — Stage 1: Database Connection Recovery, Transaction Guards & Idempotent Character Saves

- **MySQL Connection Recovery & Null-Handle Guards (`src/shared/Database/DatabaseMysql.cpp`):**
  - Guarded `mysql_close(mMysql)` in `MySQLConnection::HandleMySQLError`, added `!mMysql` → `Reconnect()` in `MySQLConnection::Execute`, and replaced unbounded error recursion in `_Query` and `Execute` with a 2-attempt loop.
  - Added `if (!mMysql) return false;` in `MySQLConnection::_TransactionCmd` and called `HandleMySQLError` on `mysql_query` failure without re-executing mid-transaction.
  - Added `mysql_stmt_errno(m_stmt)` → `HandleMySQLError` cleanup on `MySqlPreparedStatement::execute` failure.
- **Transaction `BEGIN`/Commit Guards & Worker Shutdown Drain (`src/shared/Database/SqlOperations.cpp`, `Database.cpp`, `SqlDelayThread.h/.cpp`):**
  - Checked `if (!conn->BeginTransaction()) return false;` in `SqlTransaction::Execute`, added `RollbackTransaction()` on failed `CommitTransaction()`, and returned the actual `bool` from `Database::CommitTransactionDirect`.
  - Ported `std::atomic<bool> m_running`, `SqlDelayThread::run()` queue drain before `mysql_thread_end()`, `InitDelayThread` leak fix, safe `HaltDelayThread()` bounds, and `std::unique_ptr` prepared-statement ownership in `SqlConnection::GetStmt` (preserving `core`'s `Query("SELECT 1")` ping fix).
- **Idempotent Character Save Statements (`src/game/Objects/Player.cpp`):**
  - Switched `Player::_SaveSpells` (`character_spell`), `Player::_SaveQuestStatus` (`character_queststatus`), and `Player::_SaveSkills` (`character_skills`) from `INSERT INTO` to `REPLACE INTO` to prevent duplicate-key (`1062`) transaction aborts.
- **Verification:** `git diff --check` passed; out-of-tree Release build (`mangosd.exe`, `realmd.exe`) succeeded in `vmangos-test-builds/build-tortoisebots`.

## 2026-12-16 ? Solo GM realm maintenance scope

- Documented the private solo GM deployment target in [AGENTS.md](../AGENTS.md#solo-gm-realm-scope), the master plan, and the maintenance roadmap. Preserve intentional GM/PTR features and bot gameplay.

## 2026-12-16 ? Guild-bank audit log and module migration registration

- Mark guild-bank unlock history dirty after adding the audit entry so the normal save writes it.
- Stop startup and report which module SQL file ran when its migration record cannot be written.

## 2026-12-15 — 6-Bit Quest Counter & Windows Redirected-Stdin CLI Shutdown Fixes

- **6-Bit Quest Slot Counter Saturation & Batch Total (`src/game/Objects/Player.h`, `src/game/Objects/Player.cpp`):**
  - **Root Cause:** `Player::SetQuestSlotCounter` accepted `uint8 count` and shifted it into `PLAYER_QUEST_LOG_1_1 + slot*MAX_QUEST_OFFSET + QUEST_COUNT_STATE_OFFSET` without clamping to 6 bits (`0x3F`), corrupting adjacent objective counters and quest state bits when counts exceeded `63` (or wrapping via `uint8` at `>= 256`). Additionally, `Player::SendQuestUpdateAddItem` did not advance `current` across 63-item packet batches, overwriting earlier batches' progress.
  - **Fix:** Added `Player::PackQuestSlotCounter` with `counter < QUEST_OBJECTIVES_COUNT` guard and wide `uint32` saturation to `0x3F` before packing; widened `Player::SetQuestSlotCounter` to `uint32 count`; and advanced `current += batchCount` in `Player::SendQuestUpdateAddItem` while keeping authoritative `m_itemcount` and packet batch totals intact (stock VMaNGOS candidate; contrasted with `comfycraft-source-main` `4ef215b` and `tortoise-wow-original-dev` `a4972d9`).
- **Windows Redirected-Stdin CLI Shutdown Hang (`src/mangosd/Master.cpp`):**
  - **Root Cause:** On Windows, `Master::Run()` unblocked `CliRunnable` on shutdown with `::WriteConsoleInput`, which fails when `stdin` is redirected (e.g. a pipe), leaving `CliRunnable` blocked in `fgets` and hanging `cliThread->join()`.
  - **Fix:** Kept `::WriteConsoleInput` for real consoles (`FILE_TYPE_CHAR` + `GetConsoleMode`), and on redirected `stdin` (or `WriteConsoleInput` failure) boundedly cancelled the CLI thread's synchronous read via `::CancelSynchronousIo` (retrying `ERROR_NOT_FOUND` up to 50 × 100ms, logging unexpected failures) before the lifetime `cliThread->join()` (stock VMaNGOS candidate; referenced `comfycraft-source-main` `c704fb8`).

---

## 2026-12-15 — `MapContinent` ThreadPool Barrier Deadlock Fix

- **`MapManager::HasDedicatedContinentThreads()` & `Map::Update()` Barrier Guard:**
  - **Root Cause:** When `MapUpdate.Continents.MaxThreads` (`0` = `hardware_concurrency()`, e.g., 12 threads) capped `m_continentThreads` below `continentsUpdaters.size()` (`i_maxContinentThread`), the first `N` continent tasks occupied all `N` `MapContinent` worker threads and blocked inside `Map::Update()` on `MapManager::waitContinentUpdateFinishedUntil(...)` waiting for `i_continentUpdateFinished == i_maxContinentThread`. Remaining continent tasks stayed queued in `m_continentThreads` with no free worker threads, deadlocking all `MapContinent` workers and `WorldRunnable` (`continents.wait()`).
  - **Fix:** Added `MapManager::HasDedicatedContinentThreads()` (`src/game/Maps/MapManager.h`, `src/game/Maps/MapManager.cpp`) and guarded the in-task `waitContinentUpdateFinishedUntil(...)` barrier loop in `Map::Update()` (`src/game/Maps/Map.cpp`) so continent tasks only barrier-wait when every continent task has a dedicated thread (`m_continentThreads->size() >= i_maxContinentThread`).

---

## 2026-12-14 — Multi-Account Audit, Stability/Performance Imports & Legacy Bot Isolation

### 1. Deadlock, Crash & Memory Safety Fixes (from `vmangos-ileboi-playerbots`)
- **`e817d8da3` — DB Delay Thread Deadlock Fix:** Removed `m_dbEngine->Ping()` from `SqlDelayThread::run()` in `src/shared/Database/SqlDelayThread.cpp` so the delay thread only pings its own connection (`SELECT 1`) instead of locking all pool connections.
- **`1819fbcd8` — `HandleSellItemOpcode` Null Player Guard:** Added `if (!player || !player->IsInWorld() || !packet.itemGuid) return;` in `src/game/Handlers/ItemHandler.cpp`.
- **`610ba39b5` — `HandleChatMessageOpcode` Null Player Guard:** Added `if (!GetPlayer()) return;` in `src/game/Handlers/ChatHandler.cpp` (preserving `IsHeadless()` universal-language handling).
- **`15c7099be` — Duplicate Corpse & `FindSocial()` Guards:**
  - `src/game/ObjectMgr.cpp`: Skips duplicate corpses for the same owner in `ObjectMgr::LoadCorpses()`.
  - `src/game/Objects/Player.cpp`: Added `if (!GetSession()) return nullptr;` in `Player::FindSocial()`.
- **`15c7099be` / `e97c58998` — Uninitialized Member Fixes:**
  - `src/game/Movement/WaypointMovementGenerator.h`: Initialized `i_path(nullptr)`.
  - `src/game/Movement/spline/MoveSplineInitArgs.h`: Initialized `FacingInfo() : target(0) {}`.
  - `src/game/UnitEvents.h`: Initialized `iHostileReference` and `iFValue(0.0f)` in `ThreatRefStatusChangeEvent`.
  - `src/shared/Database/Database.h`: Initialized `m_port(0), m_use_socket(false)` in `SqlConnection`.
  - `src/shared/Database/SqlPreparedStatement.h`: Initialized `m_nIndex(0), m_nArguments(0)` in `SqlStatementID`.
  - `src/game/HonorMgr.h`: Default-initialized `m_lastWeekCP`..`m_standing` and `m_owner` (preserving Turtle's `m_spendableHonor` fields).
  - `src/game/Objects/CreatureDefines.h`: Initialized `instanciatedContinentInstanceId = 0`.
  - `src/game/Objects/GameObjectDefines.h`: Default-initialized `GameObjectData` fields.

### 2. Spell, Pathfinding & Map Performance Fixes
- **`508ddf1bb` — Prevent Premature Spell Casts:** Added `m_lastUpdateTime` to `SpellEvent` in `src/game/Spells/Spell.h` and `src/game/Spells/Spell.cpp` so spells started mid-tick advance by `std::min(p_time, elapsed)`.
- **`b81cfd7e2` — Steep-Slope Navmesh Exclusions:** Preserved `m_filter.getExcludeFlags() & ~allowedFlags` in `PathInfo::getPolyByLocation` (`src/game/Maps/PathFinder.cpp`).
- **`bfbd5a339` — Eliminate Full-Map Cell Bitset Scan:** Added `marked_cell_ids` in `src/game/Maps/Map.h` and `src/game/Maps/Map.cpp`, sorted once in `UpdateActiveCellsAsynch`, and iterated only marked cells in `UpdateActiveCellsCallback`.
- **`c608f3cdf`, `767a3859d`, `0188258b1`, `21c0ed1da` — Inactive Player Update Fixes:** Preserved `IsTaxiFlying()`, `HasPendingItemUpdates()` (`src/game/Objects/Player.h`), `PACKET_PROCESS_SELF_ITEMS`, and staggered per-player `updateCycle` slots in `Map::UpdatePlayers()`.
- **`HeadlessSessionMgr` Hash Containers:** Switched `m_sessions` and `m_pendingSessions` from `std::map` to `std::unordered_map` in `src/game/Server/HeadlessSessionMgr.h`.

### 3. New Features & Build System Hardening
- **`d3ecbd851` — `Auction.OfflineExpire` & Shutdown Uptime Persistence:**
  - Added `CONFIG_BOOL_AUCTION_OFFLINE_EXPIRE` (`Auction.OfflineExpire`, default `1`) in `src/game/World.h`, `src/game/World.cpp`, and `src/mangosd/mangosd.conf.dist.in`.
  - Persists final `uptime` in `World::Shutdown()` via `LoginDatabase.DirectPExecute(...)` and pauses `auction.expire_time` across downtime when `Auction.OfflineExpire = 0`.
- **Legacy `BUILD_PLAYERBOTS` Default `OFF` & Conflict Guard:**
  - Flipped `BUILD_PLAYERBOTS` default from `ON` to `OFF` in `cmake/options.cmake`.
  - Added `Legacy PlayerBots` status line in `cmake/showoptions.cmake`.
  - Added CMake `FATAL_ERROR` guard in `modules/CMakeLists.txt` when `BUILD_PLAYERBOTS=ON` is combined with `TortoiseBots`.
  - Updated `docs/turtle-port/test_bot_isolation.py`, `docs/turtle-port/maintenance-roadmap.md`, and `.claude/skills/port-tortoise/SKILL.md`.
- **Agent Rules:** Updated `AGENTS.md` to enforce `tortoise-wow-original-dev` as a read-only custom-content reference flag.

### 4. Batch 2 Core Concurrency, Memory & Correctness Imports
- **`b57c0e881` — `Singleton::Instance()` Locking Fix:** Fixed unnamed temporary `Guard();` to `Guard _guard;` in `src/framework/Policies/SingletonImp.h`.
- **`b57c0e881` — `CoordPair::normalize()` Value Return:** Changed `CoordPair& normalize()` to `CoordPair normalize()` in `src/game/Maps/GridDefines.h` to eliminate dangling rvalue-reference UB.
- **`b81cfd7e2` / `fbc1d8b6a` — `MOVE_EXCLUDE_STEEP_SLOPES` Path Failure Guard:** Enforced `SetStop(); return;` when `PATHFIND_NOPATH | PATHFIND_NOT_USING_PATH` occurs with `MOVE_EXCLUDE_STEEP_SLOPES` in `src/game/Movement/spline/MoveSplineInit.h`.
- **`b57c0e881` — `noexcept` Packet Move Semantics:** Marked `ByteBuffer` (`src/shared/ByteBuffer.h`) and `WorldPacket` (`src/game/Server/WorldPacket.h`) move constructors and move-assignment operators `noexcept`.
- **`b57c0e881` — Bitwise Liquid Flags:** Switched `TerrainInfo::IsSwimmable` and `TerrainInfo::IsInWater` to bitwise `(status & LIQUID_MAP_*)` in `src/game/Maps/GridMap.cpp`.
- **`b57c0e881` & `9212b6264` — `Petition::m_team` & SkipUpdates Cap:** Initialized `m_team(TEAM_NONE)` in both `Petition` constructors (`src/game/Guild/GuildMgr.h`) and raised `Continents.InactivePlayers.SkipUpdates` upper clamp from `100` to `99999` (`src/game/World.cpp`).

---

## 2026-12-14 / 2026-12-15 — Multithreading Hardening, 1:1 `tortoise-1181` Replay, Eluna Hooks & Core SQL Auto-Update

### 1. `d0b19874b` — Multithreading Safety, `MapUpdate.Continents.MaxThreads` & Continent Bounds
- **Continent Thread Pool Cap:** Added `MapUpdate.Continents.MaxThreads` in `src/game/World.h`, `src/game/World.cpp`, `src/game/Maps/MapManager.cpp`, and `src/mangosd/mangosd.conf.dist.in`.
- **Thread-Safety Hardening:** Added `m_logsMutex` / safe copy APIs in `ShopMgr`, `loadedMMaps_lock` / `tilesLoading_lock` / atomic `loadedTiles` in `MoveMap`, `m_mutex` / `m_refMutex` unload locks in `GridMap`, `m_scheduledNewInstancesMutex` + guards in `MapManager`, and `s_playerNameLock` / `s_masterNameLock` in `ObjectAccessor`.
- **Turtle Continent Borders:** Ported Eastern Kingdoms instance borders and Balor / Windhorn Caverns bounding boxes in `src/game/Maps/MapManager.cpp`.

### 2. Full 1:1 Replay of Missing `tortoise-1181` Commits (`145` Commits + `40f9fa24d`)
- Replayed all 145 missing commits from `vmangos-Thorsten42-tortoise-1181` 1:1 onto `d0b19874b` (through `28b44628b` *World dump: VMaNGOS's version of the quest scripts TortoiseWoW left alone*), covering world-dump/quest reconciliation (`quest_merge.py`, 16 SQL migrations), Turtle 1.18.1 systems (illusions, GM flight, skin tokens, guild houses, `item_template.script_name`, `phase_quest_id`, Kalimdor +12h `time_offset`, Tree of Life & glyph models, April Fools, GM commands), and world-thread BG queue mutations.
- **`40f9fa24d` — Sync Folded `tortoise-1181` Fixes & Build/Isolation Guards:** Synced folded `HasHCImmunity()`, `WasPlayerPresentAtDeath`, `case 5023` (SV), `m_skippedTime`, `docs/turtle-port/` ledgers, and `#ifdef BUILD_PLAYERBOTS` in `Player.cpp`.

### 3. `e8898ea9d` — Thin `ScriptMgr` Module Hooks for `mod-twow-eluna`
- Wired `AllBattlegroundScript`, `AllItemScript::CanItemUse`, hook-filtered `PlayerScript`, `GroupScript`, `GuildScript`, `UnitScript::OnSummoned`, `AllGameObjectScript::OnGameObjectSpawn`, and `AllAreaTriggerScript` / global gossip & quest fallbacks in `src/game/ScriptObjects.h`, `src/game/ScriptMgr.h`, and `src/game/ScriptMgr.cpp`.

### 4. `a0a9a423e` — `AGENTS.md` One-Feature-Per-Commit Rule
- Documented the strict 1:1 / one-feature-per-commit import policy in `AGENTS.md`.

### 5. Pending (`Database.AutoUpdate.Migrations.Enabled` & `MigrationsDir`)
- Extracted `Database::CollectMigrationDiff` and added `Database::GetMissingRequiredMigrations` in `src/shared/Database/Database.h` / `Database.cpp`.
- Added `SplitSqlStatements` and `StartDB()` auto-apply support in `src/mangosd/Master.cpp` (`world`, `characters`, `logon`, `logs`).
- Added `Database.AutoUpdate.Migrations.Enabled = 0` and `Database.AutoUpdate.MigrationsDir = ""` in `src/mangosd/mangosd.conf.dist.in`.

### 2026-12-16 — Focused world-data corrections

Migration 20261216231000 makes Seer Wiserunner check for a player before evaluating Rite of Vision, restores the Turtle donor faction for the two Mazthoril runes, and suppresses expected missing-target errors for eight direct melee EventAI casts. The migration preserves the rune spells and radius, the quest and dialogue action, and the cast, target and retry data. The forward Gnomeregan correction remains the sole change to broadcast text 4137. Staging MariaDB application and rerun, Turtle data contract tests, snapshot check and Release build passed. In-game teleport, dialogue and combat verification remain open.
