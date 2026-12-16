# Turtle WoW VMaNGOS Core (`core`) — Master Implementation & Remediation Plans

> **Realm scope.** Apply the [solo GM realm policy](../AGENTS.md#solo-gm-realm-scope) when triaging issues for the private Turtle WoW realm with TortoiseBots. Commercial or multi-player-only work and restrictions on intentional GM/PTR features are out of scope.

> **Plan Policy:** All implementation, import, and remediation plans for `core` are maintained in this single unified master file. **Never** create separate `.md` files for individual plans.
> **Read-Only Reference Flag:** `C:\Users\Admin\AntigravityProfiles\Projects Twow\Turtle wow core\tortoise-wow-original-dev` is strictly read-only — zero Turtle WoW custom spells, talents, items, creatures, quests, or encounters are altered.

---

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
