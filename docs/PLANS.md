# Turtle WoW VMaNGOS Core (`core`) — Master Implementation & Remediation Plans

## Pre-hardfork ports and parity follow-up

- Prepared in the working tree for static review. Trainer and stable access, targeted level fixes and armor training, Horde barbershop placements, Tonk pet restoration, vmap extraction fixes, revision header isolation, idle rollover, and module config diagnostics. Validate the new world migrations on a disposable schema and probe trainers, barbershop, and Tonks when runtime verification is authorized.
- Prepared the remaining trainer price and level corrections from Serajnik `bab2dcc` and `2ffa85a`, with the donor's old-value and trainer-class predicates. Check player and bot purchases in the deferred acceptance pass. Restore Duln Ashtotem's stable-master service alongside the envoy role. The WorldScript channel callback now follows delivery eligibility, including trusted server broadcasts.
- Navigation Grid (Serajnik `134e696..7b70b45`). Defer rollout on the solo realm. If pursued, stage the format/reader/search, offline generator, and opt-in server adapter in that order. The existing JSON model slope and Detour stats already cover their standalone donor counterparts. Adapt POSIX-only generator and timing code to Windows-compatible C++14 interfaces, and bridge the current GenericTransport and TileWorker APIs. TortoiseBots directly queries Detour for travel, unsticking, and Commander movement, so keep its MMaps, off-mesh links, and the Tel'Abim fallback. Keep Detour as the default until path contracts and resource costs are measured. Leave optional donor Linux telemetry and off-mesh deletion out of the initial port.
- Eluna. Adapt donor patches 0001 and 0006 together for replacing flagged object processors and freeing Lua references, 0002 for cross-map object validation, 0003 for the non-const InstanceData overrides, and 0005 for thread-safe template metadata and decoder initialization. The module already overrides the current `SpellHit(SpellCaster*, ...)` signature and falls back to native AI when a Lua state is absent. The instance adapter also needs a reachable factory that preserves existing scripted instances. From the newer Tortoise reference, adapt 0008 for GUID-based spell targets, 0009 and `38ef824` for world/map thread ownership, and the missing aura and item null guards from 0010. Keep Lua implementation in `mod-twow-eluna`. Finish the remaining module gaps in the module working tree: OnFirstLogin and GameObjectSpawn dispatch, pre-send cancellable chat dispatch with world-thread chat routing, map-leave timer cleanup, weather routing, startup-only Eluna.Enabled, map thread-limit clamping, and no packet bridges. Only generic core hooks are added where required: `PlayerScript::CanSendChatMessage`, `AllMapScript::OnWeatherChange`, world-thread chat requirement state, and single GameObject spawn/respawn event semantics. Core dispatches OnFirstLogin after OnLogin, and battleground module hooks fire when the match actually starts and ends.
- Vmap extractor candidates. `3a4e67f` is adapted in `Doodad::ExtractSet` to emit set 0 plus the placement's selected doodad set and fall back to set 0 for an out-of-range placement set. The other reviewed candidates (`97e18fb`, `62a28f1`, `e05290f`, `f256d95`, `55aa7c0`, `63eab26`, `72f7544`, `e922155`, `416000f`) are already present or superseded by current VMaNGOS extractor/mmap code and need no patch.
- Module SQL. Retain the existing per-database module/filename ledger, deterministic filename order and explicit ledger-write failure. Filtering disabled modules is a candidate for the existing opt-in updater. Keep the donor's SHA-1 ledger and core SQL updater out of this import. File-level transaction support needs a separate design for DDL and recovery after partial application.
- Held-back world content. Reconcile reachable quest, movement, EventAI, loot, and gossip rows against current runtime callers and the shipped snapshot. Inspect Ryson's Beacon event data together with the existing script and spawned objects. Validate Duln Ashtotem's stable service independently of the envoy gossip. Keep the stock Naxxramas spell alternatives. Treat Scourge Invasion alternatives, Mirage race controls, Noblegarden items and refunds, PTR helpers, the GM loot helper, reward swap, and the spell-test boss as individual feature requests with their own trigger and data requirements.
- Transmog donor side branch. Existing replica replacement, reset-slot checks, dump cleanup, and GM item-command protections cover the donor's corresponding fixes. The port of `bc91cd7` publishes a replica only after its synchronous insert succeeds, allowing the existing caller to preserve the coin and old appearance on failure. Crash consistency across the later coin and item save remains a separate persistence concern.

> **Realm scope.** Apply the [solo GM realm policy](../AGENTS.md#solo-gm-realm-scope) when triaging issues for the private Turtle WoW realm with TortoiseBots. Commercial or multi-player-only work and restrictions on intentional GM/PTR features are out of scope.

> **Plan Policy:** All implementation, import, and remediation plans for `core` are maintained in this single unified master file. **Never** create separate `.md` files for individual plans.
> **Read-Only Reference Flag:** `C:\Users\Admin\AntigravityProfiles\Projects Twow\Turtle wow core\tortoise-wow-original-dev` is strictly read-only — zero Turtle WoW custom spells, talents, items, creatures, quests, or encounters are altered.

---

## Herzeleid donor audit and import

The [commit inventory](turtle-port/herzeleid_commits.tsv) records all 530 donor commit IDs outside the audit baseline on `core/main` (subject `Record slow world update phases and hooks`). The source is `herzeleid1337-twow-dev/dev` at `fd7eec0`. It includes 511 original TortoiseWoW history entries through `48cb227`, five copies of original Tortoise patches, and 14 fork-specific commits after `594e271`. There are 399 non-merges and 131 merges in the full range. Twelve of the 14 fork-specific patches fail an unchanged index-only application against the audit baseline. The two text-clean patches add files under the donor migration layout and still require a schema and behavior check. The inventory uses [the original commit ledger](turtle-port/tortoise_commits.tsv) and [initial upload hunk ledger](turtle-port/turtle_hunks.tsv) for inherited work.

| Donor commit | Disposition in core |
| --- | --- |
| `068e83f`, `6a50b9a`, `8f59218`, `e93c13f`, `594e271` | Covered. Onyxia, Axelus and Cindarion, pet training skill lines, taxi path overrides, Totem of Tides, and bot dungeon resurrection entrances are already implemented. |
| `7643cc3` | Excluded. Core has its own repository policy. |
| `fd6f229` | Ported offline mail enqueue failure handling. Core already caps mail and trade balances per account and keeps its own trade-cancel behavior. |
| `90ab416`, `175e6e2`, `7bec3a3` | Ported Goblin start exploration XP parity, pre-sale balance checks and the moving-merchant inventory response. |
| `72a5690`, `590ae2a`, `4e431d7`, `478f372` | Covered by the spell cast path, Timberling world row, chest guard reaction check, and aura ownership. |
| `87b5aed` | Ported the repeated leader assignment guard. Core already handles duplicate roll votes, referenced quest loot and master-looter membership. Roll award ownership for full bags and deferred corpse cleanup remain pending. |
| `c1890fb` | Ported checked waypoint resets and explicit recovery mail for invalid auctions. Existing dispel checks cover missing caster faction templates. |
| `0ad33b4` | Pending. The Whitemane and Mograine loot lock must compose with core's corpse lifetime, roll completion and raid loot trading. |
| `ab1e407` | Ported Doc Mixilpixil instructions, Rift Tear binding and Dragonmaw gate load order. Armor of Wrath uses core's spell and migration paths. |
| `fd7eec0` | Ported the Withered Cross, Zalsu's spawn, path and greeting, and Anna's stock. Core already corrects the fishing lure and uses a 5,000 ms Adrift Strikes cooldown. Spell-specific proc edge cases need gameplay probes. |

For the remaining loot work, first reproduce a full-bag Greed award and a roll completing during loot-window creation. Use the existing Need reservation and rare-item mail path for Greed. Defer exhausted corpse cleanup until roll iteration and loot-window setup end, preserving the raid-trade hook. Use the Cathedral's encounter state and the existing AI loot gate when evaluating the lock, including corpse expiry and all item and money collection paths. Test both kill orders, Mograine's scripted resurrection, recovery after bags fill, and opening loot with TortoiseBots. For proc parity, compare successful and failed trigger casts, Shadowguard rank changes, and both Ten Storms variants against core's millisecond cooldown API.

Within original history, the ledger retains deliberate exclusions such as bundled Eluna, the donor auto-updater, donor-only build and extractor changes, and the removal of legacy PlayerBots. Two original partials retain VMaNGOS PlayerBots (`f62cd95`) and omit an unused cross-thread LFG accessor (`d2a6e3f`). Git found five manual merge resolutions in the original history. Their dispositions cover the donor README, the headless session boundary, battleground queue ownership, Brewmaster rewards and Rend/Deep Wounds stacking.

## Solo realm maintenance

- **M2:** Queue persistence of the existing guild-bank unlock audit entry through the usual save path.
- **M3:** Treat a failed module migration ledger write as a startup failure and log that the migration SQL already ran.
- **C1:** Gate transaction error-handling changes on an isolated baseline and candidate save-latency comparison at the usual bot load. Table-engine changes are outside this work.

## Plan Status Overview

| Plan / Stage | Status | Scope | Notes |
| :--- | :--- | :--- | :--- |
| **Stage A** — Core Concurrency, Memory & Correctness | **DONE** | `core` (Items 1–6) | Applied, built, and deployed (`5df876bc8`) |
| **Stage B** — Core, Module Hooks & TWow Audit Remediation | **DONE** | `core` (`C2–C5`, `H1–H13`, `M1–M7` DONE) | All `C2–C5`, `H1–H13`, and `M1–M7` fixed (`2026-12-16`) |
| **Stage C** — Critical Conflict-Free Core Fixes | **DONE** | `core` (`Player.h`, `Player.cpp`, `Master.cpp`) | 6-bit quest counter saturation/batching & Windows redirected-stdin CLI shutdown (`2026-12-15`); mailbox cutoff, pet ordering, WMO/world SQL deferred |
| **Stage D** — Database Reliability & Save Recovery | **PLANNED** | `core` + `TortoiseBots-extended` (`Stage 1–2` **DONE**; `Stage 3` **PLANNED**) | Stage 1–2 implemented & built (`2026-12-16`); `Stage 4` removed; replaced by `aiplayerbot.conf.dist.in` login pacing `1000` ms / `10` per interval) |

---

## Stage A — Core Concurrency, Memory & Correctness (`DONE`)

1. **`SingletonImp.h` (`b57c0e881`):** Fix unnamed temporary `Guard();` -> `Guard _guard;` in `MaNGOS::Singleton::Instance()`.
2. **`GridDefines.h` (`b57c0e881`):** Return `CoordPair` by value from `normalize()` to eliminate dangling rvalue-reference UB.
3. **`MoveSplineInit.h` (`b81cfd7e2` / `fbc1d8b6a`):** Enforce `MOVE_EXCLUDE_STEEP_SLOPES` failure (`PATHFIND_NOPATH | PATHFIND_NOT_USING_PATH` -> `SetStop(); return;`).
4. **`ByteBuffer.h` & `WorldPacket.h` (`b57c0e881`):** Mark move constructors and move-assignment operators `noexcept`.
5. **`GridMap.cpp` (`b57c0e881`):** Use bitwise `(status & LIQUID_MAP_*)` in `TerrainInfo::IsSwimmable` and `TerrainInfo::IsInWater`.
6. **`GuildMgr.h` (`b57c0e881`) & `World.cpp` (`9212b6264`):** Initialize `Petition::m_team(TEAM_NONE)` in both constructors; raise `Continents.InactivePlayers.SkipUpdates` upper clamp from `100` to `99999`.


---

## Stage B — Core, Module Hooks & TWow Audit Remediation (`DONE`)

> **Status:** `C2–C5`, `H1–H13`, and `M1–M7` fixed (`2026-12-16`).

### Critical (`DONE`)
1. **`C2` — Dynamic module linking on Windows (`modules/CMakeLists.txt:186-211`, `src/game/CMakeLists.txt:665`, `ScriptMgr.h:750-753`, `DynamicModules.cpp:168-190`):** `game`/`shared`/`framework` are static archives without DLL export/import boundaries, so dynamic module `.dll`s duplicate core singletons and `ScriptRegistry` instances. Reject/disable `dynamic` mode on Windows until shared-library exports exist.
2. **`C3` — Seven `ScriptObjects.h` hooks never dispatched (`ScriptObjects.h:573-627`, `Creature.cpp:305-330`, `GameObject.cpp:162-190`):** `AllCreatureScript::OnCreatureRemoveWorld`, `AllGameObjectScript::{OnGameObjectAddWorld, OnGameObjectRemoveWorld, OnGameObjectUpdate}`, `AllItemScript::{CanItemQuestAccept, OnItemRemove}`, and `WorldObjectScript::OnWorldObjectDestroy` are overridden by `mod-twow-eluna`, `mod-twow-item-level-scaling`, and `mod-twow-QOL-followers` but never called by `core`. Wire all 7 dispatches (matching `tortoise-wow-original-dev` for `Creature` and `GameObject`).
3. **`C4` — `WorldSocket::m_Session` UAF & unsynchronized `QueueBinaryPacket` (`WorldSocket.h:71,119-122`, `WorldSocket.cpp:160-191,513-517`, `WorldSession.cpp:419-426,588-591,1348-1351`):** Synchronize `m_Session` lifetime (`std::weak_ptr<WorldSession>` / close mutex) and defer/lock `m_sniffFile` and `GetCheatData()` off the network thread.
4. **`C5` — Cross-thread `KilledMonster` & broken controller guard in Alah'thalas (`alahthalas.cpp:21-48,122-132`):** Check `pMember->GetMap() == player->GetMap()` and distance in `GOSelect_go_sacred_water`, and pass `true` (alive) when checking `NPC_INVISIBLE_CONTROLLER`.

### High (`DONE`)
5. **`H1` — `ScriptRegistry` ID collision (`ScriptMgr.h:544-585,707-713,753`):** Separate key space/container for non-DB-bound scripts vs DB-bound `scriptId`s (`1..N`).
6. **`H2` — `ScriptMgr::IsScriptObjectBound` omits 6 of 12 DB registries (`ScriptMgr.cpp:63-85,2454-2458`):** Add `ItemScript`, `TransportScript`, `WeatherScript`, `ConditionScript`, `BattlegroundScript`, and `OutdoorPvPScript`.
7. **`H3` — `ScriptRegistry` iteration & duplicate hook registration (`ScriptMgr.h:612-657,715-729`):** Deduplicate hook indices in `RegisterEnabledHooks()` and guard/snapshot against mutation during dispatch.
8. **`H4` — `GameObject` gossip select & use hooks short-circuit `AllGameObjectScript` (`ScriptMgr.cpp:2123-2143,2329-2333`):** Match `Creature` overload pattern (`if (script->On...) return true;`) so `AllGameObjectScript` runs when DB scripts return `false`.
9. **`H5` — `GameEventMgr::StartEvent`/`StopEvent` cross-map mutation from map threads (`GameEventMgr.cpp:95-154,797-870`):** Queue map-thread `StartEvent`/`StopEvent` requests to run on the world thread before `sMapMgr.Update()`.
10. **`H6` — `GameEventScript` defaults to `IsDatabaseBound() == true` (`ScriptObjects.h:734-743`, `World.cpp:3641-3650`):** Document or split `AllGameEventScript` (non-DB) vs `GameEventScript` (DB-bound).
11. **`H7` — Non-atomic concurrency flags & teleport leak:** Convert `World::m_canProcessAsyncPackets` (`World.h:1044`, `World.cpp:2155-2350`), `MapManager::asyncMapUpdating` (`MapManager.h:215`, `MapManager.cpp:268-394`), `ThreadPool::m_status`, and `worker::busy` (`ThreadPool.h:163,195`, `ThreadPool.cpp:53-250`) to `std::atomic`; free previous `ScheduledTeleportData*` on overwrite in `MapManager::ScheduleFarTeleport` (`MapManager.cpp:956-971`).
12. **`H8` — `AuthSocket` session duration timeout UAF (`AuthSocket.cpp:78-97`):** Capture `weak_from_this()` instead of raw `this` in `m_sessionDurationTimeout`.
13. **`H9` — `ChatHandler::getCommandTable()` thread-unsafe static rebuild (`Chat.cpp:1361-1410`):** Guard with a mutex (or build once on startup) and warn on duplicate command names.
14. **`H10` — Channeled aura expiration loop ignores deletion/death (`SpellAuras.cpp:610-619`):** Break if `GetHolder()->IsDeleted()` or `!GetTarget()->IsAlive()` (unless death-persistent).
15. **`H11` — Brainwashing Device allows combat spec swaps (`npcs_turtle.cpp:209-297`):** Re-validate `!IsInCombat()`, `IsAlive()`, and `GetLevel() >= 10` in `GOSelect_go_brainwashing_device`.
16. **`H12` — Blood Ring Arena soft-lock (`BattleGroundBR.cpp:298-302`):** End match when all active/present team members are dead rather than comparing against `GetMaxPlayersPerTeam()`.
17. **`H13` — `guild_bank_money.money` & `guild_bank_log.count` signed `int(11)` (`20261210060000_characters.sql:47,57`, `GuildBank.cpp:293,477,851`):** Add a new idempotent `characters` migration altering both columns to `int(10) unsigned` (or `bigint(20) unsigned`).

### Medium
18. **`M1`** — Add `if (script->IsDatabaseBound())` guard in `GameEventMgr::Update()` (`GameEventMgr.cpp:747-764`).
19. **`M2`** — Bounds-check `m_scripts[id]`, null-check `pProto` in `OnItemUseSpell`, and type-check `pAura->GetTarget()` in `OnAuraDummy` (`ScriptMgr.cpp:1900-2404`).
20. **`M3`** — Document inverted `AllItemScript::CanItemUse` convention (`ScriptObjects.h:625`, `SpellHandler.cpp:134-141`).
21. **`M4`** — Add missing `else` in `spell_item_teresas_copper_coin` (`spells_turtle.cpp:749-771`).
22. **`M5`** — Change `60 * MINUTE * IN_MILLISECONDS` to `60 * MINUTE` in `spell_item_simple_wooden_planter` (`spells_turtle.cpp:242-243`).
23. **`M6`** — Add `player->HasSpell(spellId)` check for `COLLECTION_TOY` in `spell_turtle_collection::OnCheckCast` (`spells_turtle.cpp:1454-1493`).
24. **`M7`** — Leave applied `20260426065508_world.sql` untouched; keep future migration IDs quoted as strings.

---

## Stage C — Critical Conflict-Free Core Fixes (`DONE`)

1. **6-bit quest slot counter corruption (`src/game/Objects/Player.h`, `src/game/Objects/Player.cpp`):** Added `Player::PackQuestSlotCounter` with wide `uint32` saturation to `0x3F` (63) and `counter < QUEST_OBJECTIVES_COUNT` bounds check; widened `Player::SetQuestSlotCounter` to `uint32 count`; and advanced `current += batchCount` across `Player::SendQuestUpdateAddItem` batches while preserving authoritative `m_itemcount`, adjacent counters, and state bits (contrasted with `comfycraft-source-main` `4ef215b`, stock VMaNGOS, and `tortoise-wow-original-dev` `a4972d9`).
2. **Windows redirected-stdin CLI shutdown hang (`src/mangosd/Master.cpp`):** Preserved `WriteConsoleInput` when `STD_INPUT_HANDLE` is a real console, and when `stdin` is redirected (e.g. a pipe) or `WriteConsoleInput` fails, boundedly cancel the CLI thread's synchronous read via `CancelSynchronousIo` (retrying `ERROR_NOT_FOUND` up to 50 × 100ms, logging unexpected errors) while keeping the lifetime `cliThread->join()` (inspired by `comfycraft-source-main` `c704fb8`).
3. **Deferred:** Unverified mailbox client cutoff, pet ordering, and WMO/donor world SQL/other work.

---

## Stage D — Database Reliability & Save Recovery (`PLANNED`)

> **Status:** Planned (`2026-12-16`). Based on the read-only cross-core audit (`vmangos-original-dev`, `tortoise-wow-original-dev`, `tortoise-wow-T-imothy-playerbots`, `twow-playerbots-Shyalya`, `comfycraft-source-main`).
> **Config Pacing Change (`Stage 4` removed):** `TortoiseBots-extended/ai/playerbot/aiplayerbot.conf.dist.in` updated to `AiPlayerbot.RandomBotUpdateInterval = 1000` and `AiPlayerbot.RandomBotsMaxLoginsPerInterval = 10` (10 bots/sec instead of 60 bots/sec), eliminating the need for Stage 4's C++ bot-login DB-queue backpressure.

### Stage 1 — Core Connection Recovery, Transaction Guards & Spell Upsert (`core` — `DONE 2026-12-16`)
1. **Connection recovery & null-handle guards (`src/shared/Database/DatabaseMysql.cpp`):**
   - Add `!mMysql` → `Reconnect()` guard in `MySQLConnection::Execute()` (matching `_Query()`), and bound retry recursion.
   - Guard `if (!mMysql)` in `_TransactionCmd()` (fail cleanly without reconnecting mid-transaction).
   - Check `HandleMySQLError(mysql_stmt_errno(m_stmt))` in `MySqlPreparedStatement::execute()`.
2. **Transaction `BEGIN` & direct commit result (`src/shared/Database/SqlOperations.cpp`, `Database.cpp`):**
   - Abort immediately in `SqlTransaction::Execute()` if `!conn->BeginTransaction()` (never fall through to autocommit), and call `RollbackTransaction()` if `CommitTransaction()` fails.
   - Return the actual `bool` result from `Database::CommitTransactionDirect()` instead of unconditionally returning `true`.
3. **Worker lifecycle & shutdown drain (`src/shared/Database/Database.cpp`, `SqlDelayThread.cpp`):**
   - Port `std::atomic<bool> m_running`, `SqlDelayThread::run()` queue drain before `mysql_thread_end()`, `InitDelayThread` leak fix, and safe `HaltDelayThread()` bounds from `tortoise-wow-T-imothy-playerbots` / `twow-playerbots-Shyalya`.
4. **Duplicate `character_spell` key `1062` fix (`src/game/Objects/Player.cpp`):**
   - Switch `Player::_SaveSpells` (`character_spell`) from `INSERT INTO` to `REPLACE INTO` (matching `Pet::_SaveSpells` and `tortoise-wow-original-dev` / `T-imothy` / `Shyalya`) or `INSERT ... ON DUPLICATE KEY UPDATE active=VALUES(active), disabled=VALUES(disabled)`.
   - Audit `Player::_SaveQuestStatus` (`QUEST_NEW`) and `Player::_SaveSkills` (`SKILL_NEW`) for the same `1062` duplicate-key risk.

### Stage 2 — Bot Orphan-Item Cleanup Serialization (`TortoiseBots-extended` — `DONE 2026-12-16`)
- Key `PlayerbotFactory.cpp:181-189` (`DELETE ii FROM item_instance ii LEFT JOIN character_inventory ci ...`) on `owner_guid`'s serial queue instead of unkeyed `CharacterDatabase.PExecute(...)`, and exclude `mail_items` / `auction` so active mail/auction items are preserved.

### Stage 3 — Restored-Copy Verification & Transactional Storage (`core` + `characters` SQL)
- Build out-of-tree in `vmangos-test-builds` and test **Stage 1 + Stage 2 + `aiplayerbot.conf` pacing (`1000` / `10`)** against a restored copy of the realm DB at 1,000-bot load.
- Evaluate converting save-critical `characters` `MyISAM` tables (`characters`, `character_spell`, `character_inventory`, `character_queststatus`, `character_skills`, `pet_spell`, etc.) to `InnoDB` alongside `tortoise-wow-T-imothy-playerbots`'s `m_transactionalSchema` check (`information_schema.tables`) and bounded `ER_LOCK_DEADLOCK` retry (never replaying an ambiguous lost `COMMIT`). Defer live migration if Stage 1 + Stage 2 + config pacing already keep saves clean and atomic rollback is not yet required.

### World-data follow-up verification

Migration 20261216231000 is staged. Verify Seer Wiserunner dialogue for a character on Rite of Vision and no interaction for a passing pet, both Mazthoril teleport directions for player and bot characters, and the eight EventAI spells with an eligible target and with the target out of reach. Record results before live deployment.
