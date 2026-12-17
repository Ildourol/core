# Turtle WoW VMaNGOS Core (`core`) — Master Audits & Import Findings

> **Single master file:** Every donor audit, cross-core review, provenance scan, and import-candidate list for `core` is maintained here. Do not create separate audit `.md` files.
> **Companion masters:** Active and completed plans live in [PLANS.md](PLANS.md). Landed commits and history live in [CHANGELOG_HISTORY.md](CHANGELOG_HISTORY.md).
> **Workflow rule:** An audit is read-only unless the maintainer authorizes implementation. Record candidates with status `candidate`, `prepared`, `landed`, `covered`, `pending`, `deferred`, or `excluded`, with file/commit evidence. When a candidate lands, update both this file and `CHANGELOG_HISTORY.md`.
> **Reality rule:** Never invent counts, dispositions, or verification. Separate source review from compile/link, SQL, startup, and in-game evidence.

## Overview

| Field | Observed state |
| :--- | :--- |
| Last audit update | 2026-12-17 |
| Baseline | `core` branch `main` at `f94991960`; fork range `origin/development..HEAD` = 501 commits (432 Thorsten / 69 Ildourol); `origin/main..HEAD` = 32 local commits |
| Registered audits | 5 (`CORE-AUD-001`–`CORE-AUD-005`) |
| Landed herzeleid-attributed commits | 9 (`a6717aaa9`–`dd31fb562` ports + `a9d9584a6` audit bookkeeping); re-audit `8219e2a` (2026-12-17) pending |
| Landed mserajnik-adapted commits | 19 explicit in fork history; local 2026-12-17 batch includes `f2ea736c3`, `ce4d5ada1`, `3055a5bd8`, `d717ca973`, `1f87afc8a`, `6ed03a1f6`, `397cfd339`, `c828cabdd` plus prior ports |
| Open/deferred candidates | Herzeleid residual loot/proc/trade candidates and others listed below; `mserajnik` Navigation Grid deferred; 4 unmerged VMaNGOS upstream commits; held-back SQL content and untracked/branch drift tracked in PLANS |
| Archived ledger statistics | Preserved below in `CORE-AUD-002`/`CORE-AUD-005` because old `docs/turtle-port` ledgers were deleted in the 2026-12-17 tracking revamp |

### Source repository index (observed 2026-12-17)

| Category (author) | Local checkout alias | Remote / branch | Observed HEAD | Role |
| :--- | :--- | :--- | :--- | :--- |
| `Ildourol` (target) | `core` | `github.com/Ildourol/core` — `main` | `f94991960` | Active target |
| `vmangos` (upstream) | `vmangos-original-dev` | `github.com/vmangos/core` — `development` | `5793125fc` | Read-only upstream baseline |
| `tortoise-wow` (original) | `tortoise-wow-original-dev` | `github.com/tortoise-wow/tortoise-wow` — `1181dev` | `a4972d9` (2026-11-09) | Read-only custom-content reference / port source |
| `herzeleid1337` | `herzeleid1337-twow-dev` | `github.com/herzeleid1337/tortoise-wow` — `dev` | `8219e2a` (2026-12-17; prior audit baseline `fd7eec0`) | Donor fork |
| `mserajnik` | `mserajnik-twow-pre-hardfork` | `github.com/mserajnik/tortoise-wow` — `pre-hardfork` | `7b70b45` (2026-12-06) | Donor fork |
| `Thorsten42` | `Thorsten42-updated`, `vmangos-Thorsten42-tortoise-1181` | `github.com/Thorsten42/vmangos` — `tortoise-1181` | `c2b2359b2` (2026-12-16) / `0a21cf37e` | Donor branch/series source |
| `comfycraft` | `comfycraft-source-main` | `github.com/aloofbit/comfycraft-source` — `main` | `a0889b3` (2026-12-09) | Cross-core audit donor |
| `T-imothy` | `tortoise-wow-T-imothy-playerbots` | `github.com/T-imothy/tortoise-wow` — `mantech-turtle` | `0fb4d7c3` (2026-09-25) | Cross-core/playerbots donor |
| `Shyalya` | `twow-playerbots-Shyalya` | `github.com/Shyalya/tortoise-wow` — `playerbots-integration-gh` | `deada5f3` (2026-09-11; 3 behind remote) | Cross-core/playerbots donor |
| `ileboi` / `ileboii` | `vmangos-ileboi-playerbots` | `github.com/ileboii/core` — `vmangos-ike3-playerbots` | `27fad4e80` (2026-10-23; 16 behind remote) | Cross-core/playerbots donor |

## Audit register

| Audit ID | Date | Target / normalized source | Scope | Status | Outcome summary |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **CORE-AUD-001** | 2026-12-17 | `core` working tree (`src/`, `contrib/`, `sql/`, `modules/`) | Baseline source/SQL provenance scan (read-only) | Recorded | Scanned `src/` 1,175 + `contrib/` 74 + `sql/` 2,763 files at `f94991960`: 873 TortoiseWoW annotation lines/209 files; 85 Dec migrations (35 on top, 5 converter, 45 unmarked); held-back SQL and marker/table stats captured; no code changed. Details below. |
| **CORE-AUD-002** | 2026-12-17 | `core` Git (`origin/development..HEAD`) + local donor checkouts + old `docs/turtle-port` ledgers | Git history, donor-ledger, and checkout audit | Recorded | 501 fork commits (432 Thorsten / 69 Ildourol); source-category counts; archived raw ledger counts; upstream drift 4 unmerged; donor checkout HEADs captured (including herzeleid drift to `8219e2a`). |
| **CORE-AUD-003** | 2026-12-17 (prior audit snapshot) | `herzeleid1337` (`herzeleid1337-twow-dev`, `dev` `fd7eec0`) | Full 530-commit donor audit | Recorded; ports partially landed | 530/530 commits accounted for; 428 verified complete/represented; 87 excluded/deferred; 15 remaining candidates listed below. Re-audit current `8219e2a` before further imports. |
| **CORE-AUD-004** | 2026-12-17 (prior audit snapshot) | `mserajnik` (`pre-hardfork` `7b70b45`, fix branch), `mod-twow-eluna`, upstream references | Pre-hardfork/transmog/Eluna/upstream audit | Recorded; local batch landed | Mserajnik unique delta 63 audited (22 landed/covered, 9 prepared, 11 extractor unclassified, 20 Navigation Grid deferred, 1 excluded); Eluna donor audit/blocks; pre-hardfork batch landed in core commits. |
| **CORE-AUD-005** | 2026-12-17 | Old `docs/turtle-port` ledgers (`tortoise_commits.tsv`, `turtle_hunks.tsv`, `herzeleid_commits.tsv`) | Ledger statistics archive before deletion | Archived / deleted | Exact row/status/column counts preserved here; files deleted per tracking revamp; replaced by continuous master docs. |

## CORE-AUD-002 — Git history, donor ledger & checkout audit

### Branch baseline and drift

- **Target:** `core` on branch `main`; remote `https://github.com/Ildourol/core.git`.
- **Fork base / merge-base:** `5793125fc` (*Correction to 2 spell packets*, 2026-12-13, ratkosrb) = `vmangos-original-dev` HEAD.
- **Fork range:** `origin/development..HEAD` (after concurrent commits landed during audit): **501 commits**; `origin/main` at `fb228b8d7` contains 469 fork commits; local-only `origin/main..HEAD` = **32 commits** (all authored by Ildourol, 2026-12-17).
- **Upstream drift:** fetched `origin/development` = `6ac8a74f1` (2026-12-17) is **4 commits ahead** of base and unmerged:
  - `0b25313bd` (2026-12-14) — Correct resistances of some creatures.
  - `4caac33c7` (2026-12-15) — Unassign emote from bct 4137.
  - `89a0aefe4` (2026-12-15) — Make sure resistance update migration is compatible with progressive changes.
  - `6ac8a74f1` (2026-12-17) — Fix some melee ability procs in old patches.
- **Git authors (501-commit range):** Thorsten 432, Ildourol 69 (after the concurrent 2026-12-17 commits).
- **Branch-name note:** docs/skills historically referred to branch `tortoise-1181`; the active checkout is `main`. `verification.md` notes `origin/development` is the available comparison ref in this checkout.

### Explicit donor attribution in commit bodies (Thorsten's 432 commits baseline, before +3 mserajnik local)

| Inferred source | Commits | Evidence |
| :--- | ---: | :--- |
| `tortoise-wow` original | 301 | Explicit `Ported from TortoiseWoW ...` body lines; first `c66070f0b`, last `7989063a7` |
| `mserajnik` pre-hardfork | 16 (+3 local adaptations on 2026-12-17 = 19 explicit refs) | Donor references in bodies; new local commits `6ed03a1f6`, `397cfd339`, `c828cabdd` say `Adapts mserajnik-twow-pre-hardfork ...` |
| `Shyalya` (inside TortoiseWoW history) | 4 | `ac7674d67`, `64245a9ae`, `cdecd00be`, `c359874a6` |
| `Thorsten42` local TortoiseWoW checkout | 2 | `400e4c82d` (`d04ac4b`), `f0d18a854` (`2bc8287`) — not in TortoiseWoW upstream |
| `herzeleid1337` | 8 explicit ports + 1 audit bookkeeping = 9 | Explicit `Ported from herzeleid1337-twow-dev <sha> (herzeleid1337)` bodies plus `a9d9584a6`; `85c0cd8b6` is a TortoiseWoW port citing issue #683 reported by herzeleid1337 |
| `Thorsten42` integration/port series (no donor trailer) | 108 | Guide/ledgers, world dump, client/races, auras, spell scripts, systems, modules, script conversions |
| `Ildourol` local work (no donor trailer) | 58 (was 57 before concurrent docs commit `f94991960`) | Stage A–D stabilization, module hooks, docs, DB fixes; 29 before `origin/main`, 29 local-only after `origin/main` (plus 3 mserajnik adaptations) |

Cross-core donor names `comfycraft-source-main`, `vmangos-ileboi-playerbots`, `tortoise-wow-T-imothy-playerbots`, `twow-playerbots-Shyalya` do not appear as trailers in the 497/501 core commit messages; they are cited in change/plan docs or audits, so attribute only where documented and do not infer extra commits.

### Donor checkout metadata (observed 2026-12-17; all clean)

| Category | Checkout | Remote / branch | HEAD | Latest commit |
| :--- | :--- | :--- | :--- | :--- |
| `herzeleid1337` | `herzeleid1337-twow-dev` | `herzeleid1337/tortoise-wow` — `dev` | `8219e2a` (was `fd7eec0` at audit baseline) | 2026-12-17 — *Apply Echoed Thunder damage (Ench Shaman T2 set bonus) in the same server tick* |
| `mserajnik` | `mserajnik-twow-pre-hardfork` | `mserajnik/tortoise-wow` — `pre-hardfork` | `7b70b45` | 2026-12-05 — *Remove every off-mesh connection* |
| `Thorsten42` | `Thorsten42-updated` | `Thorsten42/vmangos` — `tortoise-1181` | `c2b2359b2` | 2026-12-16 — *World dump: the line VMaNGOS added to an applied Gnomeregan migration* |
| `Thorsten42` (older snapshot) | `vmangos-Thorsten42-tortoise-1181` | same remote/branch | `0a21cf37e` | 2026-12-14 — *World dump: VMaNGOS's version of the quest scripts TortoiseWoW left alone* |
| `comfycraft` | `comfycraft-source-main` | `aloofbit/comfycraft-source` — `main` | `a0889b3` | 2026-12-09 — *Source as deployed from 1587bc92* |
| `tortoise-wow` original | `tortoise-wow-original-dev` | `tortoise-wow/tortoise-wow` — `1181dev` | `a4972d9` | 2026-11-09 — merge PR #665 |
| `vmangos` upstream | `vmangos-original-dev` | `vmangos/core` — `development` | `5793125fc` | 2026-12-13 — *Correction to 2 spell packets.* |
| `T-imothy` | `tortoise-wow-T-imothy-playerbots` | `T-imothy/tortoise-wow` — `mantech-turtle` | `0fb4d7c3` | 2026-09-25 — *Preserve queued bot events...* |
| `Shyalya` | `twow-playerbots-Shyalya` | `Shyalya/tortoise-wow` — `playerbots-integration-gh` | `deada5f3` | 2026-09-11 — merge `penqle/main` |
| `ileboi` | `vmangos-ileboi-playerbots` | `ileboii/core` — `vmangos-ike3-playerbots` | `27fad4e80` | 2026-10-23 — *Internal: Fix crash on bot sending an empty chat message* |

### Unpushed local commits (`origin/main..HEAD` at 36cc881e0 snapshot; later concurrent commits noted)

All 2026-12-17, authored by `Ildourol`, ahead of `origin/main`: 8 explicit herzeleid ports (`a6717aaa9`, `82b803fab`, `528b51619`, `b5898487e`, `a833b7dfb`, `2c9a8bd8b`, `d3e9aa831`, `dd31fb562`), audit bookkeeping (`a9d9584a6`), pre-hardfork batch (`f2ea736c3`, `ce4d5ada1`, `3055a5bd8`, `d717ca973`, `1f87afc8a`, `03abbfa29`, `84b33ed9c`, `ceb454d75`, `6a845c60d`, `271986251`, `a0a4af85e`, `d38fb459c`, `b8241bf3f`, `6d360be97`, `1c36cb65a`, `22319297b`, `0d2b7e776`, `a729c82bc`, `36cc881e0`), and concurrent commits `6ed03a1f6`, `397cfd339`, `c828cabdd`, `f94991960` (adapted from mserajnik `46aecdc`, `3085cf8`, `ab277c7`).

## CORE-AUD-001 — Baseline source & SQL provenance scan

### Source tree markers (read-only scan at `f94991960`)

- **Scope:** `src/` 1,175 files + `contrib/` 74 files + `sql/` 2,763 files inspected; no files modified, no builds run.
- **`TortoiseWoW` annotations:** **873 lines / 209 files** (580 leading `// TortoiseWoW:`, 190 inline `//`, 71 SQL `--`, 15 `#`, 8 block `*`, 9 non-comment tool/README). Area split: `src/` 782, `sql/` 86, `contrib/` 5. Mostly landed comments beside ported source/data.
- **`Turtle WoW` / `Turtle` proper-name references:** 407 comment lines / 158 files (249 in `src/`, 158 in `sql/`); not a literal donor-repo tag.
- **`VMaNGOS` baseline references:** 399 exact-case lines / 82 files (72 `src/`, 325 `sql/`, 2 `contrib/`); case-insensitive 484 / 115.
- **`mserajnik` / Michael Serajnik:** 18 lines / 12 files — 8 `-- Adapted from mserajnik-twow-pre-hardfork <sha>` migration headers (`20261217101000`–`20261217101700`, all `on top`) + 10 other Serajnik attribution lines; other `Serajnik` issue/cause references in migrations.
- **Tortoise local/maintainer changes:** 3 local SHAs (`afa4e48`, `2bc8287`, `d04ac4b`) in `sql/turtle/tools/cleanup.py` and cleanup rules/migrations.
- **Inherited baseline/third-party headers:** CMaNGOS 76 exact lines / 76 files; TrinityCore 150 / 54; Light's Hope 179 / 49; Nostalrius/Elysium/ScriptDev2/0 headers; AzerothCore 5 / 4 (`ScriptObjects.h:2-3`, `ScriptMgr.h:490`); TortoiseBots integration 5 / 5 (`Log.h:186`, `shared_mutex.hpp:9`, `Master.cpp:826`, `convert.py:81`, `cleanup.py:98`); third-party credits TartanLlama (`optional.hpp`, `expected.hpp`), Haeniken/FairyCore, Capybara Paradise. Copyright/license comment lines 1,697 / 741 files.
- **Absent as genuine donor markers in `src/`/`contrib/`/`sql/`:** `herzeleid1337`, `Thorsten42`, `comfycraft`, `T-imothy`, `Shyalya`, `ileboi`, `vmangos-original` — attribution for these lives in Git commit messages/docs; `herzeleid` hits are incidental localization text.
- **Marker types:** `turtle-dump` 50 lines / 44 files (35 migration files `-- turtle-dump: on top` + 5 `converter` after `20261217101700` landed, plus 10 tool/doc references); explicit port/adapt headers: 2 source (`DailyQuestHandler.cpp:2`, `mirage_raceway.cpp:2-3`) + 8 adapted mserajnik migration headers; commit/PR URL comments 58 (53 old migrations, 5 current); `TODO` 273 comment lines / 137 files; `FIXME` 16 / 11; `pending` 24 / 16; `not implemented` 13 comment lines.
- **Explicit pending/not-ported comments surfaced:** `src/scripts/world/mirage_raceway.cpp:11-12` — Tortoise's `npc_car_controller` intentionally not ported (nothing spawns creatures 50529/50531); `src/scripts/world/random_scripts_2.cpp:1-3` — `npc_quest_reward_swap` not ported (no quest in Turtle data has reward-swap flag 0x200); `src/game/Spells/SpellAuras.cpp:260` — only `not implemented` comment tagged `TortoiseWoW`. `Player.cpp:3207` has an approximate formula note.
- **Largest `TortoiseWoW` annotation clusters:** player state/hardcore/challenges/titles/Chronoboon/economy (`Player.cpp` 75 lines, `Player.h` 38, `Unit.cpp` 51, `Unit.h` 12, ShopMgr/TransmogMgr/ShellCoinMgr/CustomMerchantMgr); script/module API and AzerothCore-derived objects (`ScriptMgr.h` 34, `ScriptObjects.h:2-3`, hook comments across Player/Unit/Spell/Object/World/Conditions/Creature); spells/auras/combat formulas (`SpellAuras.cpp` 74, `Spell.cpp` 31, `SpellEffects.cpp` 23, `SpellMgr.cpp` 15, `SpellClassMask.h` 12, `SpellCaster.cpp` 26); battlegrounds/PvP/honor/Blood Ring/AV (`BattleGroundMgr.cpp` 12, `HonorMgr.cpp` 5, BG scripts); quests/daily/phasing/conditions/world clock (`DailyQuestHandler.*`, `QuestDef.h`, `Conditions.*`, `Maps/Map.h`, `World.*`); content scripts (25 lines across `ScriptLoader.cpp`, `mirage_raceway.cpp`, `npcs_turtle.cpp`, `random_scripts_2.cpp`, `spells_turtle.cpp`, `boss_buru.cpp`).
- **Explicit source-example findings:** `DailyQuestHandler.cpp:2` and `mirage_raceway.cpp:2-3` ("ported from TortoiseWoW"); `ScriptObjects.h:2-3` derived from AzerothCore ScriptObject classes; `SpellEffects.cpp:808` TortoiseWoW/Turtle vs VMaNGOS replaced `npc_polly`; `UnitDefines.h:62` `ATTACK_DISPLAY_DELAY 1` (VMaNGOS: 200); `BattleGroundMgr.cpp:681` TortoiseWoW 1 vs VMaNGOS 2 players; `HonorMgr.cpp:23` Tortoise `7c67018`; `razorfen_downs.cpp:39` VMaNGOS `bcf515426`; `boss_omen.cpp:151` VMaNGOS `4ee22bb33`; `contrib/mmap/mmap_extract.py` VMaNGOS blob refs.

### SQL and world-data provenance (detailed)

- **Tracked `sql/migrations/202612*` files at `f94991960`:** **85** tracked total (84 observed before `20261217101700_world.sql` committed as `6ed03a1f6`).
  - `-- turtle-dump: on top`: **35 tracked** (`20261217101700` included).
  - `-- turtle-dump: converter`: **5** (`20261214111511`, `20261214115543`, `20261214124402`, `20261214124900`, `20261214182827`).
  - Unmarked tracked: **45**.
- **Migration commit authors:** Thorsten 53, Ildourol 25, ratkosrb 4, schell244 1, Aladanth 1 for the original 84 tracked; `20261217101700` is an additional local Ildourol commit (`6ed03a1f6`).
- **Provenance partition of tracked 84 at audit time (plus 1 new `mserajnik` adaptation):**
  - VMaNGOS upstream preserved author commits: 6.
  - VMaNGOS-derived branch migrations by Thorsten/Ildourol: 8.
  - `mserajnik-twow-pre-hardfork`: 10 at audit time (3 commit-body ports + 7 `L2` “Adapted from mserajnik...” migrations), now 11 after `20261217101700`; 8 files carry explicit `Adapted from mserajnik-twow-pre-hardfork` header.
  - `herzeleid1337-twow-dev`: 3 (`20261217100000`–`20261217100200`).
  - Maintainer's local TortoiseWoW checkout (`Thorsten42`): 2 (`20261211120000`, `20261211140000`).
  - TortoiseWoW upstream explicit body refs: 21; TortoiseWoW-derived features/scripts (subject/comment only): 11.
  - Local fixes / Tortoise data corrections citing Tortoise issues/community: 9 (`20261211150000`/`160000`/`170000`/`180000`, `20261212194137`, `20261213150848`–`50`, `20261206225711`).
  - First-party branch fixes / “Port Turtle world data” with no named donor repo: 14.
  - `comfycraft` / `T-imothy` / `Shyalya` / `ileboi`: 0 SQL matches.
- **Held-back SQL:** `sql/turtle/heldback/scripts.sql` currently has **169 statements** (40 `UPDATE` script-name rows + 129 dependent `INSERT` rows + 2 header comments; 171 lines). Breakdown: `creature_template` 30 rows (23 unique names: `npc_quest_reward_swap`, `npc_necrotic_shard`, `npc_ghoul_berserker`, `npc_shadow_of_doom`, `npc_cultist_engineer`, `npc_spectral_soldier`, `npc_skeletal_shocktrooper`, `npc_flameshocker`, `naxx_event_rewards_giver`, `npc_necropolis_relay`, `npc_necropolis_proxy`, `npc_spectral_apparition`, `npc_faint_necrotic_crystal`, `npc_spectral_spirit`, `npc_skeletal_trooper`, `npc_horror_pallid_spawn_point`, `npc_flameshocker_spawn_point`, `ptr_npc_keklord`, `ptr_npc_vendor`, `npc_car_controller`, `npc_egg_hunter`, `boss_custom_spell`, `npc_loothelper`); `gameobject_template` 4; `spell_template` 3; `item_template` 3 (`item_summer_vestment`, `item_sword_of_truth`, `item_easter_egg`). 129 INSERTs span 11 tables (gameobject_loot 50, generic_scripts 37, creature_ai_scripts 13, creature_movement_scripts 12, quest_end_scripts 6, creature_loot 4, gossip_menu_option 2, battleground_events 2, creature_ai_events 1, gossip_menu 1, reference_loot 1).
  - Initial `336c1c570` `scripts.sql` had 127 `UPDATE` rows; `build_report.txt:132` still says 127 (stale vs current 40). `443e05f69` deleted `heldback/quest_flags.sql`; `8b82db31b` deleted `heldback/mangos_string.sql`.
- **`sql/turtle` notes:** dump/converter/held-back folder; `TORTOISE_AHEAD` pinned in `tools/build_dump.sh` to `a4972d9a8e4e6a6233cf7292becb6997e3335aa5` (1181dev 2026-11-09); `convert.py` registers migrations up to `contained_until` except `on top`; `quest_merge.py` documents three-way VMaNGOS quest merge migrations; `build_report.txt` is from initial commit `336c1c570` and holds stale held-back counts (127 script names; 1166 migrations registered; converter contained `NULL`).
- **SQL follow-up list:** validate `20261216231000` in-game (Seer Wiserunner, Mazthoril teleports, 8 EventAI spells); reconcile held-back script names/rows with runtime; evaluate module SQL enabled-module filter/file-level transactions; 35 tracked `on top` migrations apply after the dump.

## CORE-AUD-003 — Herzeleid donor audit (prior full audit; baseline `fd7eec0`)

- **Donor range:** `herzeleid1337-twow-dev` (`dev`) at `fd7eec0b4f4`; 530 commits (511 original TortoiseWoW history, 5 original patch copies, 14 fork-only); 399 non-merges / 131 merges. Old ledger `herzeleid_commits.tsv` had 530 rows: `original-ledger-in-dump` 149, `original-merge` 125, `original-ledger-dropped` 75, `original-ledger-ported` 73, `original-ledger-covered` 65, `original-ledger-superseded` 13, `covered` 9, `ported` 6, `original-merge-resolved` 5, `original-ledger-partial` 2, `original-documentation` 2, `partial` 2, `original-root` 1, `original-upload` 1, `excluded` 1, `pending` 1. Fork-only 14 breakdown: ported 6, covered 4, partial 2, pending 1, excluded 1.
- **Full follow-up audit result:** 530/530 mapped; 428 verified complete/represented in core; 87 excluded/deferred; **15 remaining candidates** (recorded below). 125 original-merge rows are automatic merges with no unique content; 4 of 5 merge-resolved rows complete. Optional notes: `206ddd294` dead Sweeping Strikes fallback cleanup only; `9a765d340` revision-header hygiene already handled; `068e83f3f` orphan movement rows absent; verify proc 53203 masks.
- **Prior ledger corrections:** `7e67f727d` row `ported` → `partial`; residual notes for `fd6f229a`, `ab1e4079a`, `fd7eec0b4`; record in-dump divergences for rows 38, 49, 108, 145, 148; `f34c2e352` donor `WorldSession` defect repaired by `c025c6818`.

| Candidate | Donor commit | Target area / what could be added | Status |
| :--- | :--- | :--- | :--- |
| C1 | `a59061f4b` (source `7e67f727d`) | World-thread BG invite reminder (`QueueRequestType::InviteReminder`, `ScheduleQueueInviteReminder`, `ProcessQueueInviteReminder`; `BattleGroundMgr.h/.cpp`) | Candidate; low risk; mark `7e67f727d` partial |
| C2 | `fd6f229a4` | Trade gold-cap failure only cancels caller; use `_player->TradeCancel(true)` with core `GetMaxMoney()` checks (`TradeHandler.cpp`) | Candidate; low risk |
| C3 | `87b5aedf4` | Group roll award safety (StoreNewItem before marking looted, `roll->isValid()` recheck, Greed lootOwner); `Creature::ScheduleLootRelease/ClearLoot` deferred corpse cleanup; `CountSingleLooterRoll` (`Group.cpp`, `Creature.*`, `LootHandler.cpp`) | Candidate; medium risk; coordinate with C4 |
| C4 | `0ad33b49f` | Whitemane/Mograine corpse loot lock (`m_corpseLootLocked`, decay/respawn, loot/money/master-give/SendLoot gates, `OnCreatureDeath`; `Creature.*`, `LootHandler.cpp`, `Player.cpp`, `instance_scarlet_monastery.cpp`) | Candidate; medium risk; depends on C3 |
| C5 | `fd7eec0b4` | Remaining proc script deltas: Ten Storms (23551 no cooldown; 27635 cast-success/cooldown), Shadowguard (shared EffectTriggerSpell[0] cooldown key, cast-success), Adrift Strikes (aura-id check, cast-success; `spell_item.cpp`, `spell_priest.cpp`, `spell_warrior.cpp`; keep ms AddProcCooldown, never copy SQL Cooldown=5) | Candidate; low risk; core notes part ported/partial |
| C6 | `ab1e4079a` | Armor of Wrath 5-piece does not raise weapon skills learned while 52322 active; `Player.*`, `SpellAuras.cpp`, `SpellAuraDefines.h`, new on-top migration; verify proc 53203 masks | Candidate/partial |
| C7 | `a5e2b4cba` | Trainers 61277 (Todd Bolder) and 61438 (Cassie Copperlight) still `trainer_type=0/npc_flags=19`; add trainer_type=2 on-top migration | Candidate; likely covered by landed trainer batch — verify |
| C8 | `f0358da29` | 13 `npc_vendor` rows still `maxcount=2` vs intended 1 (958/954; 1316/1711,2290; 1669/4788; 2805/954,1711,2290; 3682/4766; 4878/1711; 9551/11304; 14847/4421,4424,13443; exclude absent 14846/13456) | Candidate; low risk |
| C9 | `45939710f` | 34 quest-chain fields across 26 quests due to `quest_merge.py` preferring VMaNGOS values (exclude 5 TAKE_REVIEWED quests 1442,2851,2852,2858,2859 and superseded 60007); on-top migration after `20261214111511/15543` or policy change | Candidate; decision required |
| C10 | `5fb00e637` | 27 class-4 items have `disenchant_id=0` because disenchant_loot_template 50/51/52 absent; recover loot rows then restore IDs; 7 class-15 items intentionally stripped/excluded | Candidate; data source needed |
| C11 | `f2f3ee75e` | Quest `OfferRewardText/RequestItemsText` divergence: 1,644 raw fields/1,209 quests (1,959 effective/1,486 after pending migrations; 834 whitespace-equivalent) from `quest_merge.py` taking VMaNGOS text | Candidate; high effort/policy decision |
| C12 | `c90a3c03e` | SOAP rank reads startup cache; query account_access fresh (`gmlevel RealmID IN (-1, realm)`; `AccountMgr.*`, `MaNGOSsoap.cpp`) | Candidate; low priority (`SOAP.Enabled=0`) |
| C13 | `08abac0ff` | SOAP live account_banned check, auth before body read, request size cap via soap.fparse/recv_maxlength/transfer_timeout; same files | Candidate; low priority |
| C14 | `5d7948633` | SOAP stack promise/raw pointer shutdown hang; shared state, poll `World::IsStopped()`, timeouts; `MaNGOSsoap.cpp/.h`; keep out of concurrently modified Master.cpp | Candidate; low priority |
| C15 | `d1ac7efab` | Optional module config error reasons/invalid INI/missing section; `Config.cpp/.h` | Candidate; high conflict (concurrently modified) |

**Landed herzeleid fork-only ports recorded:** 6 fork-only `ported` (`fd6f229`, `90ab416`, `175e6e2`, `7bec3a3`, `c1890fb`, `ab1e407`), 4 `covered` (`72a5690`, `590ae2a`, `4e431d7`, `478f372`), 2 `partial` (`87b5aed`, `fd7eec0`), 1 excluded (`7643cc3` AGENTS.md), 1 pending (`0ad33b4`). Core landed 8 explicit commits on 2026-12-17 (`a6717aaa9`–`dd31fb562`) plus audit bookkeeping (`a9d9584a6`). **New donor HEAD `8219e2a` (2026-12-17)** adds *Apply Echoed Thunder damage (Ench Shaman T2 set bonus) in the same server tick* — not yet audited.

## CORE-AUD-004 — Mserajnik pre-hardfork / Eluna / upstream audit summary

- **Mserajnik unique delta 63** beyond `origin/main`: 22 landed/covered (15 pre-hardfork: 5 gameplay + 10 extractor/water; 7 unique transmog), 9 prepared (8 pre-hardfork: 6 trainer/stable/barbershop/Tonk + 2 extractor; plus `bc91cd7` transmog insert check), 11 extractor/mmap commits unclassified (`97e18fb`, `3a4e67f`, `62a28f1`, `e05290f`, `f256d95`, `55aa7c0`, `63eab26`, `f7bc230`, `72f7544`, `e922155`, `416000f`), 20 Navigation Grid commits deferred (`134e696..7b70b45`), 1 off-mesh removal excluded (`7b70b45`). Fix branch after main 33: 25 inherited original-1181dev commits (6 ported/covered, 5 merges, 14 Eluna-named handled in module) plus 8 unique transmog — not double-counted.
- **Prepared batch now committed (2026-12-17):** trainer/stable/barbershop/Tonk/extractor/transmog/channel/revision/idle/module config in `f2ea736c3`–`36cc881e0`; additional mserajnik adaptations `6ed03a1f6`, `397cfd339`, `c828cabdd`; Duln Ashtotem stable flag (`46aecdc`) committed in `20261217101700_world.sql`. Need maintainer decisions noted in prior audit: `46aecdc` Duln stable flag (now landed), `c0b8ad8` gameobject display same-name guard, `f7bc230` MoveMapGen error flag; Navigation Grid deferred (keep Detour/MMaps/off-mesh/Tel'Abim).
- **Eluna donor audit:** 40 Eluna commits, only 4 smoke-test `.lua` files, 0 gameplay `.lua`/`.ext` files, 0 gameplay SQL; engine/API/docs/tooling only. Module working tree adapts donor patches 0001–0010 in 16 files; isolated opt-in build linked 0 errors; excluded build has no Eluna/lualib references. Remaining module gaps: OnFirstLogin hook wiring, GameObjectSpawn, chat hooks/world-thread handling, map-leave timer cleanup, weather, startup-only `Eluna.Enabled`, map thread-limit clamping, no packet bridges; core generic hooks landed (`1c36cb65a`, `22319297b`, `0d2b7e776`, `a729c82bc`, `397cfd339`, `c828cabdd`). `Eluna.Enabled = 0` per prior audit; `mod-twow-eluna` repo current HEAD `a2fa9e8` (2026-12-17, clean).
- **TortoiseWoW/Herzeleid prior ledger rates (archived):** TortoiseWoW ledger 306/397 resolved (77.1%) with 2 partial and 89 dropped; hunk ledger 21,645/25,718 resolved (84.2%); Herzeleid 315/396 applicable resolved (79.5%), 4 partial + 1 pending, 76 excluded, 130 merges and 4 metadata; Thorsten42 147-batch resolved (145 replayed 1:1 + 2 newer data ports); updated branch 444 commits, 432 exact subject matches. The old TSV ledgers were deleted in the 2026-12-17 revamp; see CORE-AUD-005 for preserved raw counts.

## CORE-AUD-005 — Archived old `docs/turtle-port` ledger statistics

Deleted during the 2026-12-17 tracking revamp (replaced by this master file and the other two masters):

- **`tortoise_commits.tsv`:** 397 data rows, 10 columns (`sha,date,author,kind,plus,minus,subject,status,commit,note`). Status counts: `in-dump` 149; `dropped` 89; `ported` 78; `covered` 66; `superseded` 13; `partial` 2. Kind: code 184, sql 152, both 61. Date range 2025-12-16 → 2026-11-09. 27 distinct raw author strings (top: Penqle 232, pjerra 55, Flerp 19, Piotr Zadka 13, shyalya 11, Rundao Lu 9, kalistoking 9, Shyalya 7, etc.). 83 rows had a fork commit recorded.
- **`turtle_hunks.tsv`:** 25,718 data rows, 17 columns (`id,file,dev_file,area,feature,kind,old_start,old_len,new_start,new_len,added,removed,share,status,decision,commit,note`). Normalized status: `in-vmangos` 9,169; `superseded` 6,235; `dropped` 3,837; `db` 3,527; `ported` 2,705; `backlog` 234; `covered` 9; `partial` 1; `report` 1. 6,115 distinct files; top areas: game 4,149; scripts 3,705; dep 3,702; sql 3,527; objects 3,374; spells 1,848; maps 1,016; handlers 929; mangosd 437; battlegrounds 422. Feature populated for 1,221 rows (top anticheat 309, discord 233, modules 147, hardcore 115, bots 70, perfmon 57, transmog 54, battlegrounds-turtle 35, races 27).
- **`herzeleid_commits.tsv`:** 530 data rows, 6 columns (`donor_sha,date,provenance,core_disposition,evidence,subject`); provenance: original-history 511, fork-only 14, original-patch-copy 5; disposition distribution recorded under CORE-AUD-003.
- **Old tracking prose removed:** `docs/turtle-port/README.md`, `maintenance-roadmap.md`, `reference-audit.md`, `tortoise_fixes.md`. Helper scripts (`legacy_check.py`, `guardlambdas.py`, `unguard_unused.py`, `heldback_for.py`, `migclash.py`, `dropreg.py`, `dropdefs.py`, `hookport.py`, `strip_eluna.py`, `check_world_snapshot.py`, test files) and `verification.md` were kept.

## Audit timeline (newest first)

### 2026-12-17 — Baseline provenance, SQL, Git/ledger, and checkout audit (`CORE-AUD-001`, `CORE-AUD-002`)
- Read-only DeepSeek audit workers scanned source tree (1,227 files), SQL/world data (84 tracked Dec migrations), Git history/ledgers, local donor checkouts, and Twow-Master-Changelog. Recorded counts, markers, drift, and follow-ups; no code/SQL/config edits by the audit. Concurrent core commits `6ed03a1f6`, `397cfd339`, `c828cabdd`, `f94991960` landed during the revamp and were included in updated history/plan state.

### 2026-12-17 — Archived old ledgers and prior Herzeleid/Mserajnik audits (`CORE-AUD-003`, `CORE-AUD-004`, `CORE-AUD-005`)
- Preserved audit outcomes, candidate lists, and ledger row/status counts before deleting old `docs/turtle-port` files.

### 2026-12-16 — Prior donor/availability audit context
- Original audits recorded T-imothy/Shyalya/ileboi/comfycraft references in plan/history docs; core commits + change history captured them separately from fresh provenance scan.

## Audit policy

- Record each new audit as `CORE-AUD-NNN` with date, normalized source/author, checkout alias, exact HEAD/range, scope, status, findings table, and evidence. Append an entry to the timeline above.
- When the maintainer asks for an audit (for example of a donor checkout or a new core/branch), update this file with what commits/behaviours can be imported/changed and from where, and update [PLANS.md](PLANS.md) if action is planned. After commits land, update [CHANGELOG_HISTORY.md](CHANGELOG_HISTORY.md) and mark the candidate landed here.
- Keep counts derived from observed commands only; state the scope and date of every scan.
