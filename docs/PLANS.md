# Turtle WoW VMaNGOS Core (`core`) — Master Implementation & Remediation Plans

> **Plan Policy:** All implementation, import, and remediation plans for `core` are maintained in this single unified master file. **Never** create separate `.md` files for individual plans.
> **Read-Only Reference Flag:** `C:\Users\Admin\AntigravityProfiles\Projects Twow\Turtle wow core\tortoise-wow-original-dev` is strictly read-only — zero Turtle WoW custom spells, talents, items, creatures, quests, or encounters are altered.

---

## Plan Status Overview

| Plan / Stage | Status | Scope | Notes |
| :--- | :--- | :--- | :--- |
| **Stage A** — Core Concurrency, Memory & Correctness | **DONE** | `core` (Items 1–6) | Applied, built, and deployed (`5df876bc8`) |

---

## Stage A — Core Concurrency, Memory & Correctness (`DONE`)

1. **`SingletonImp.h` (`b57c0e881`):** Fix unnamed temporary `Guard();` -> `Guard _guard;` in `MaNGOS::Singleton::Instance()`.
2. **`GridDefines.h` (`b57c0e881`):** Return `CoordPair` by value from `normalize()` to eliminate dangling rvalue-reference UB.
3. **`MoveSplineInit.h` (`b81cfd7e2` / `fbc1d8b6a`):** Enforce `MOVE_EXCLUDE_STEEP_SLOPES` failure (`PATHFIND_NOPATH | PATHFIND_NOT_USING_PATH` -> `SetStop(); return;`).
4. **`ByteBuffer.h` & `WorldPacket.h` (`b57c0e881`):** Mark move constructors and move-assignment operators `noexcept`.
5. **`GridMap.cpp` (`b57c0e881`):** Use bitwise `(status & LIQUID_MAP_*)` in `TerrainInfo::IsSwimmable` and `TerrainInfo::IsInWater`.
6. **`GuildMgr.h` (`b57c0e881`) & `World.cpp` (`9212b6264`):** Initialize `Petition::m_team(TEAM_NONE)` in both constructors; raise `Continents.InactivePlayers.SkipUpdates` upper clamp from `100` to `99999`.
