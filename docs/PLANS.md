# Turtle WoW VMaNGOS Core (`core`) — Master Implementation & Remediation Plans

> **Single master file:** Every `core` implementation, import, remediation, and verification plan is recorded here. Do not create separate per-plan Markdown files.
> **Companion masters:** Donor/provenance audits and import candidates live in [AUDITS.md](AUDITS.md). Landed commits and change history live in [CHANGELOG_HISTORY.md](CHANGELOG_HISTORY.md).
> **Reality rule:** Record only observed status and evidence. Keep `PLANNED`, `ACTIVE`, `PARTIAL`, `DONE`, `DEFERRED`, and `EXCLUDED` distinct. Never claim build, runtime, database, or in-game verification that was not observed.
> **Read-only reference:** `C:\Users\Admin\AntigravityProfiles\Projects Twow\Turtle wow core\tortoise-wow-original-dev` is strictly read-only for Turtle WoW custom content (spells, talents, items, creatures, quests, encounters). `vmangos-original-dev` is the read-only upstream reference.

## Overview

| Field | Observed state |
| :--- | :--- |
| Target repository | `Ildourol/core` — `github.com/Ildourol/core.git` |
| Working checkout | `core` — branch `main` at `4d71ae5e7` (+ uncommitted tracking refresh), 2026-12-18 |
| Upstream base | `origin/development` merge-base `5793125fc` (= `vmangos-original-dev` `development`); fork range `origin/development..HEAD` = 571 commits |
| Origin/main | `origin/main` = `4d71ae5e7`; `origin/main..HEAD` = 0 (the three 2026-12-18 local commits `1bc3cbba4`, `cc84046b6`, `4d71ae5e7` are pushed) |
| Upstream drift | fetched `origin/development` at `6ac8a74f1` is 4 commits ahead of base: `0b25313bd`, `4caac33c7`, `89a0aefe4` are covered; only `6ac8a74f1` remains unmerged |
| Working tree note | 2026-12-19: Herzeleid `1992010`/`a5b8d75` delta ported as 10 code commits and five migrations (`20261219010000`-`20261219010400`); 2x disposable/live MariaDB replay, Release build, live startup/monitor, and clean shutdown verified; includes the 2026-12-18 tracking refresh and Mserajnik Navigation Grid follow-up audit notes. |
| Last planning update | 2026-12-19 — Herzeleid `1992010`/`a5b8d75` class mechanics, pet loot, quest progression, and Alah'Thalas port; #522 and #556 resolved in source/data pending in-game probes |

### Source categorization rule

Categorize donor work by the **normalized repository author/owner** from the remote URL/branch, not by the checkout folder name or shared repo slug (`tortoise-wow` is shared by multiple owners; `vmangos` is shared by `Thorsten42` and upstream).

| Normalized author / category | Local checkout aliases | Remote / branch | Observed HEAD (2026-12-18) | Role |
| :--- | :--- | :--- | :--- | :--- |
| `Ildourol` (target) | `core` | `github.com/Ildourol/core` — `main` | `effab2b3d` (2026-12-19) plus docs update | Active target |
| `vmangos` (upstream) | `vmangos-original-dev` | `github.com/vmangos/core` — `development` | `5793125fc` | Read-only upstream baseline |
| `tortoise-wow` (original) | `tortoise-wow-original-dev` | `github.com/tortoise-wow/tortoise-wow` — `1181dev` | `a4972d9` (2026-11-09) | Read-only Turtle custom-content reference |
| `herzeleid1337` | `herzeleid1337-twow-dev` | `github.com/herzeleid1337/tortoise-wow` - `dev` | `a5b8d75` (2026-12-19; previous reviewed heads `ac0eb11`, `a42a778`, `803a79f`) | Donor fork |
| `mserajnik` | `mserajnik-twow-pre-hardfork` | `github.com/mserajnik/tortoise-wow` — `pre-hardfork` | `8c836ef` (2026-12-12; audited 2026-12-18; previous head `7b70b45`) | Donor fork |
| `Thorsten42` | `Thorsten42-tortoise-1181` | `github.com/Thorsten42/vmangos` — `tortoise-1181` | `0aa4fc07c` (2026-12-18; older snapshots `c2b2359b2`, `0a21cf37e`) | Donor branch/series source |
| `comfycraft` | `comfycraft-source-main` | `github.com/aloofbit/comfycraft-source` — `main` | `a0889b3` (2026-12-09) | Cross-core audit donor |
| `T-imothy` | `tortoise-wow-T-imothy-playerbots` | `github.com/T-imothy/tortoise-wow` — `mantech-turtle` | `0fb4d7c3` (2026-09-25) | Cross-core/playerbots donor |
| `Shyalya` | `twow-playerbots-Shyalya` | `github.com/Shyalya/tortoise-wow` — `playerbots-integration-gh` | `deada5f3` (2026-09-11) | Cross-core/playerbots donor |
| `ileboi` / `ileboii` | `vmangos-ileboi-playerbots` | `github.com/ileboii/core` — `vmangos-ike3-playerbots` | `27fad4e80` (2026-10-23) | Cross-core/playerbots donor |

## Current plan

Phase 3 and the conflict-free Phase 4 GitHub-issue batch are in place. The new on-top migration `20261218170500_world.sql` (#662) runs 837 UPDATE statements over 11 tables / 22 columns (19 text columns + 3 comment columns) repairing 791 double-encoded rows (785 text rows in 8 tables + 6 comment rows in 3 tables) and hand-writes `mangos_string` 1177; `locales_broadcast_text` is intentionally excluded. #460 (spell-category warning) is already disabled in `ObjectMgr.cpp` (`79c1e87b3`); #508 (pool 43525 and dead movement rows) and #511 (19 stray `loot_id` values) are already resolved in the 11 December 2026 dump, with restored Loch Modan guids 8880/8988/9001/9296 preserved. Open-issue classification (95 total): 61 resolved (including #522 and #556 after the 2026-12-19 Herzeleid port), 14 in the end-stage decision-required / needs-special-attention bucket, and 20 tracker/meta or out-of-scope (not to be solved); GitHub still lists all 95 as open upstream as of 2026-12-18. Repack compiled with 0 errors and the monitored 1,180-bot run started cleanly (ready 102.1s; only the pre-existing unmanaged-bot ERROR, no crash), sampled median turn lateness 845 ms, `coreMs` 34 ms and 789 us/turn, and exited 0. Performance is flagged: vs the immediate prior 1,108-bot baseline (480 ms / 31 ms / 588 us) this run had 72 more bots and higher due-turn load, while staying inside earlier 1,000+ bot recorded ranges except coreMs 34 vs prior 31-32 (earlier phase range 21-53); the change is text-only SQL with no bot-loop, lock or memory change, so the difference is attributed to larger-pool load/variance. On 2026-12-19 the Herzeleid donor moved to `a5b8d75` and its two new commits `1992010` and `a5b8d75` were audited and ported as ten commits: `170cc88e6` (pet kill loot attributed to player owner), `0642532d4` (High Elf Refugee restore and Shadowforge Cage escape/respawn, #556), `d7b7ffb98` (Sap/Blind stop weapon procs), `7639f77e5` (Blackjack applied-effect tracking/stealth/debuff fixes), `e2ed0ff9e` (Arcane Missiles channel duration sync), `a562edf92` (Greeting, <name>. fallback text), `64ef39600` (quest 9259 Bloodsail reputation sign), `e0dbd40a7` (Naxxramas elevation #522), `10b62183d` (loot references/probabilities #484), and `effab2b3d` (missing Taeldras Seastrider 62097 spawn). Paladin Hands, Intimidating Shout, Arcane Rupture, the donor's `spell_affect` Accelerated Arcana SQL and 99 reputation rows were already covered; 14 duplicate Alah'Thalas vendor spawns were skipped. Five new on-top migrations applied twice on disposable and live MariaDB; Release build exited 0; live server reached `World initialized.` in 110.0s, monitor exited 0 with only the known unmanaged-bot error, and shutdown exited 0. In-game probes for the landed content fixes remain optional.

## Plan tracker

| Plan | Status | Progress | Port / Source | Scope | Linked commits | Next step | Criticality |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | --- |
| Pre-hardfork content batch & runtime validation | In progress | 70% | mserajnik | Pre-hardfork trainer/stable/barbershop/Tonk/vmap/revision-header/idle-rollover/module-config/transmog/channel batch | `f2ea736c3`, `ce4d5ada1`, `3055a5bd8`, `d717ca973`, `1f87afc8a`, `03abbfa29`, `84b33ed9c`, `ceb454d75`, `6a845c60d`, `271986251`, `a0a4af85e`, `d38fb459c`, `b8241bf3f`, `6d360be97`, `1c36cb65a`, `22319297b`, `0d2b7e776`, `a729c82bc`, `6ed03a1f6`, `397cfd339`, `c828cabdd`, `36cc881e0` | Validate new world migrations on disposable schema and probe trainers, barbershop chairs/mirrors, Tonks, Duln stable service, extractor, and module hooks when runtime verification is authorized; do not record runtime success without observed evidence. | Medium |
| Eluna module integration & core hooks | In progress | 60% | TortoiseWoW | Eluna module gaps and generic core hooks | `1c36cb65a`, `22319297b`, `0d2b7e776`, `a729c82bc`, `397cfd339`, `c828cabdd` | Finish `mod-twow-eluna` gaps (OnFirstLogin/GameObjectSpawn wiring, map-leave timer, startup-only Eluna.Enabled, thread clamp, remove packet bridges) and validate; keep Eluna.Enabled = 0 until validated. | Medium |
| Database reliability & save recovery | In progress | 85% | Local | Database reliability, save recovery, transactional storage; Stage 1 core fixes and pet save landed; InnoDB character-table conversion + transaction fencing landed (`20261218090000_characters.sql`); TortoiseBots Stage 2 orphan-cleanup serialization done | `9a00f6f16`, `95f0f2fb3`, `fda856476`, `5c5ad4775`, `94ea71b25`, `56cfe1140` | Remaining: long-uptime profile and optional MyISAM→InnoDB deadlock-retry tuning; restored-copy checks already exercised by the 1,058- and 1,164-bot runs. | High |
| Guild-bank audit persistence & module migration registration | Done | 100% | Local | Persist guild-bank unlock audit entries through normal save; treat failed module migration ledger writes as startup failures | `778963b2e` | — | Medium |
| Transaction error-handling latency check | Planned | 0% | Local | Benchmark transaction error-handling save latency under isolated baseline and candidate load | — | Benchmark baseline vs candidate save latency before enabling. | Medium |
| Herzeleid1337 donor import | In progress | 74% | herzeleid1337 | Herzeleid donor audit and import | `a6717aaa9`, `82b803fab`, `528b51619`, `b5898487e`, `a833b7dfb`, `2c9a8bd8b`, `d3e9aa831`, `dd31fb562`, `a9d9584a6`, `dc754304d`, `42c470be6`, `055bcd9f5`, `4cbd931c1`, `45ad80b90`, `91041f80c`, `aa27d266f`, `579331349`, `796d8f419`, `1726c6cca`, `48459e6f8`, `19dd4ceb0`, `abc7aafea`, `170cc88e6`, `0642532d4`, `d7b7ffb98`, `7639f77e5`, `e2ed0ff9e`, `a562edf92`, `64ef39600`, `e0dbd40a7`, `10b62183d`, `effab2b3d` | Resolve the 11 remaining C1–C15 candidates in AUDITS.md (C10 landed `45ad80b90`; C11 addressed by `c02756c1c`). | Medium |
| VMaNGOS upstream sync | Planned | 0% | vmangos | Upstream sync of unmerged VMaNGOS commit `6ac8a74f1` ahead of merge-base `5793125fc`; `0b25313bd`, `4caac33c7`, `89a0aefe4` already covered | `6ac8a74f1` | Choose rebase/cherry-pick for `6ac8a74f1`. | Medium |
| Held-back world content & Navigation Grid | In progress | 20% | TortoiseWoW | Held-back world content, module SQL follow-up, Navigation Grid | `336c1c570`, `b8e69b167`, `f4751ab42`, `3ce01bae8`, `4cfaf0605` | Reconcile held-back SQL with runtime, validate 20261216231000 in game, keep Navigation Grid deferred; 3 new mserajnik follow-ups `39151eb`/`94a5ffa`/`8c836ef` audited and deferred (`39151eb` behavior covered by `16251fe28`, no self-contained Detour/mmap port). | Medium |
| Tracking docs revamp | Done | 100% | Local | Continuous PLANS/AUDITS/CHANGELOG_HISTORY masters, Port Candidates, and plain-name progress tracking | `ca10d22d5` | — | Medium |
| Open TortoiseWoW GitHub issue remediation | In progress | 64% | TortoiseWoW | All 95 open `tortoise-wow/tortoise-wow` issues: Phases 0-3 implemented/verified (57 resolved, 1 partial #688 in end-stage queue); Phase 4 #662 double-encoded text repair committed; #460/#508/#511 verified already resolved; 61 resolved, 14 end-stage decision-required, 20 tracker/meta or out-of-scope | `d896ff7c2`, `d72361bbf`, `40542f919`, `063eddb2a`, `9b86e074a`, `0b884e127`, `71f46b98e`, `4990ce953`, `5c5ad4775`, `94ea71b25`, `56cfe1140`, `cc67b5617`, `45ad80b90`, `4a9bc84be`, `78008db61`, `c02756c1c`, `e9a5c2a25`, `fbf7acf18`, `479ddca9f`, `3dac0028b`, `072b6dde1`, `25ec4e90a`, `475da9f53`, `caf2adebf`, `14bb76fac`, `a84fffbaf`, `cc84046b6`, `170cc88e6`, `0642532d4`, `d7b7ffb98`, `7639f77e5`, `e2ed0ff9e`, `a562edf92`, `64ef39600`, `e0dbd40a7`, `10b62183d`, `effab2b3d` | Decide the 14 end-stage items (Darnassus/Undercity floors #688, #423/#555 client DBC, #609/#675/#676 vmaps/mmaps rebuild, #304 long-uptime profile, and 8 needs-info/RFC issues); close the 20 tracker/meta or out-of-scope items as housekeeping; in-game probes for landed fixes (#522, #556, #547/#554/#579/#620/#681, #374/#532/#604) remain optional; the unmanaged bot account remains open. | High |
| Herzeleid dungeon and world-data delta | In progress | 100% | herzeleid1337 | Adapted world SQL from `a42a778` | `4cbd931c1` | MariaDB replay and repack compile/link passed. Verify the four patrols, Moonfeather, quest handoff and trainer UI in game. | Medium |
| Core SQL migration auto-update & Thorsten42 delta import | Done | 100% | Multiple | Restore `Database.AutoUpdate.Migrations.Enabled`/`MigrationsDir`; port Thorsten42 Hands fix; mark resistance/emote migrations on top | `087f8a483`, `65984f57b`, `11af966af`, `7577a132f` | Verified 2026-12-18: repack build/link 0 errors; core migrations 0 missing; module SQL `001`–`003` auto-applied; `World initialized.` in 2m26s; >5 min alive with bots, no crash. | Medium |
| Repack logs schema & dump build guards | Done | 100% | Local | Idempotent `sql/logs.sql` import without `DROP TABLE`; `build_dump.sh` main-branch allowance and pinned input SHA-256 checks | `56849286f`, `21c86eaeb` | Repack build/startup passed 2026-12-18; no separate SQL re-import or world dump rebuild was run. | Low |
| Herzeleid trainer, gossip, and patrol SQL delta | Done | 100% | herzeleid1337 | Nine world SQL files from donor `ac0eb11`: trainer price/lessons, gossip/conditions, Stormwind guard patrols | `91041f80c`, `aa27d266f`, `579331349`, `796d8f419`, `1726c6cca`, `48459e6f8`, `19dd4ceb0`, `abc7aafea` | Ported as migrations 20261218130300-20261218131000: Pyroblast/Mortal Strike costs, 556 trainer rows (549 donor + 7 audited gaps), gossip/conditions, 2 patrols; skipped 12121300 rogue rounding and Gennia 47329. verify_all, 2x MariaDB replay, repack build, startup/monitor, shutdown passed; optional in-game spot checks remain. | Medium |

## Completed plans

| Plan | Status | Progress | Port / Source | Scope | Linked commits | Outcome / evidence | Criticality |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | --- |
| Core concurrency, memory & correctness | Done | 100% | Local | Core concurrency, memory, and correctness fixes (Stage A items 1-6) | `dc8c9d9c6` | Singleton guard, CoordPair value return, steep-slope path failure, noexcept packet moves, bitwise liquid flags, Petition::m_team init, SkipUpdates clamp 99999. Prior docs recorded applied/built/deployed; Stage A changes are folded into `dc8c9d9c6`. | Medium |
| Core, module hooks & TWow audit remediation | Done | 100% | Local | Core, module hooks, and TWow audit remediation (Stage B) | `86fa00712`, `a59cdcf8c` | Critical/high/medium findings fixed per prior docs; includes 7 ScriptObjects hook dispatches, ScriptRegistry fixes, atomic flags, AuthSocket UAF fix, Chat mutex, channeled aura guards, BG/guild-bank fixes. | Medium |
| 6-bit quest counter & Windows CLI shutdown hang | Done | 100% | Local | Quest packet counter saturation and redirected-stdin CLI shutdown (Stage C) | `ee50a69dd`, `1d4be1bac` | Player::PackQuestSlotCounter saturation/batching; redirected-stdin CLI shutdown via CancelSynchronousIo. Mailbox cutoff, pet ordering, WMO/world SQL deferred. | Medium |
| DB connection recovery, transaction guards & idempotent saves | Done | 100% | Local | Database connection recovery, transaction guards, idempotent saves (Stage D Stage 1) | `9a00f6f16`, `95f0f2fb3` | DatabaseMysql.cpp, SqlOperations.cpp, Database.cpp, SqlDelayThread, Player.cpp; prior docs recorded git diff --check and out-of-tree Release build success in vmangos-test-builds/build-tortoisebots. | Medium |
| Pre-hardfork focused ports | Done | 100% | mserajnik | Pre-hardfork focused ports (committed batch) | `f2ea736c3`, `ce4d5ada1`, `3055a5bd8`, `d717ca973`, `1f87afc8a`, `03abbfa29`, `84b33ed9c`, `ceb454d75`, `6a845c60d`, `271986251`, `a0a4af85e`, `d38fb459c`, `b8241bf3f`, `6d360be97`, `36cc881e0` | Committed batch (now pushed to origin/main); see CHANGELOG_HISTORY.md. Runtime validation remains under Pre-hardfork content batch & runtime validation. | Medium |
| Hinterlands script shutdown heap corruption | Done | 100% | TortoiseWoW | Restore separate `Script` allocation for `go_lards_picnic_basket` | `fbf7acf18` | Confirmed duplicate owning pointer in `ScriptMgr::~ScriptMgr`; Release rebuild, startup (1m36s, 1,128 bots), and clean shutdown passed with no new corruption dump. | High |
| Herzeleid `1992010`/`a5b8d75` class mechanics, pet loot, quest progression, and Alah'Thalas fixes | Done | 100% | herzeleid1337 | Audited two donor commits; ported pet loot recipient, Shadowforge Cage/refugee, Blackjack/Sap/Blind, Arcane Missiles channel sync, greeting text, quest 9259 reputation, #522 Naxxramas elevation, #484 loot references, Taeldras 62097 spawn | `170cc88e6`, `0642532d4`, `d7b7ffb98`, `7639f77e5`, `e2ed0ff9e`, `a562edf92`, `64ef39600`, `e0dbd40a7`, `10b62183d`, `effab2b3d` | Paladin Hands, Intimidating Shout, Arcane Rupture, donor Accelerated Arcana SQL and 99 reputation rows were covered; 14 duplicate vendor spawns skipped. Five on-top migrations verified 2x on disposable and live MariaDB; build/startup/monitor/shutdown passed (110.0s ready, monitor exit 0, only known unmanaged-bot ERROR); in-game probes remain optional. | High |

## Plan timeline (newest first)

### 2026-12-19 — Herzeleid class mechanics, pet loot, quest progression, and Alah'Thalas delta port

- **Scope and priority:** High. Audited donor checkout at `a5b8d75` (two commits `1992010` and `a5b8d75`) against core `4d71ae5e7`; ported ten accepted fixes.
- **Landed commits:** `170cc88e6`, `0642532d4`, `d7b7ffb98`, `7639f77e5`, `e2ed0ff9e`, `a562edf92`, `64ef39600`, `e0dbd40a7`, `10b62183d`, `effab2b3d`; migrations `20261219010000`-`20261219010400` with wrappers, `-- turtle-dump: on top`, and unique IDs after `20261218170500`.
- **Decisions:** covered/skipped Paladin Hands, Intimidating Shout, Arcane Rupture, donor `spell_affect` Accelerated Arcana SQL and 99 negative-reputation quests; ported only the missing quest 9259 sign; skipped 14 duplicate Alah'Thalas vendor spawns already present from `20261212230900` and added only missing 62097; retained core's audited Accelerated Arcana cooldown script while adding channel-duration sync.
- **Verification:** `verify_all.py` 5/5 stages (47/47 tests); five migrations applied twice on disposable and live MariaDB with stable counts; backup saved at `vmangos-test-builds/herzeleid-world-before-20261219.sql`; Release build exit 0; live startup `World initialized.` in 110.0s (`SERVER STARTUP TIME: 1m47s`), monitor exit 0 with only known unmanaged-bot Server.log error, clean shutdown exit 0. In-game probes remain optional.

### 2026-12-18 — Mserajnik Navigation Grid follow-up delta audit

- **Scope:** read-only audit of the three new `mserajnik-twow-pre-hardfork` commits above `7b70b45` (`39151eb`, `94a5ffa`, `8c836ef`) against core `4d71ae5e7`.
- **Outcome:** all touch donor-only Navigation Grid generator files absent in core; `39151eb` behavior is already covered by target `contrib/mmap/src/TileWorker.cpp:83-91` (`16251fe28`), and `94a5ffa`/`8c836ef` depend on the deferred Navigation Grid architecture. No code, SQL, or config changes made; keep Detour/MMaps/off-mesh/Tel'Abim and Navigation Grid deferred.
- **Verification:** documentation-only; no source, SQL, config, or build changes.

### 2026-12-18 — Tracking refresh after Phase 4 and donor re-check

- **Docs only:** refreshed observed HEAD (`4d71ae5e7`), fork range (571 commits), `origin/main` (at HEAD; 0 unpushed commits), source-index donor HEADs (`Thorsten42` at audited `0aa4fc07c`; other donor checkouts unchanged), and audit count. Confirmed GitHub still lists all 95 TortoiseWoW issues open upstream while the fork classification is 59 resolved, 16 end-stage decisions, and 20 tracker/meta or out-of-scope.
- **Verification:** documentation-only validation (`python -B docs/turtle-port/verify_docs.py`, `git diff --check`); no source, SQL, config, or build changes.

### 2026-12-18 - Phase 4 GitHub-issue batch and end-stage decision queue
- **Landed:** `cc84046b6` adds `sql/migrations/20261218170500_world.sql` (`-- turtle-dump: on top`): 837 UPDATE statements over 11 tables / 22 columns repair 791 double-encoded rows (785 text rows in 8 tables + 6 comment rows in 3 tables) and hand-fix `mangos_string` 1177; `locales_broadcast_text` is intentionally untouched.
- **Verified already resolved (no code/SQL change):** #460 spell-category warning already disabled in `ObjectMgr.cpp` (`79c1e87b3`); #508 dead pool 43525 / movement rows absent from the 11 December dump and restored guids kept; #511 all 19 `loot_id` values already 0.
- **Counts (mutually exclusive, 95 total):** 59 resolved (35 Phase 0, 6 Phase 1, 6 Phase 2, 8 Phase 3, 4 Phase 4); 16 end-stage decision-required / needs-special-attention (including partials #688 and #556); 20 tracker/meta or out-of-scope (19 meta + #684).
- **Verification:** `verify_compat.py` passed; `20261218170500_world.sql` applied twice on local `mangos` MariaDB with stable rows; repack `build-server.bat` compiled/linked/deployed with 0 errors (34 warnings); monitored 1,180-bot run reached `World initialized.` in 102.1s, median turn lateness 845 ms, median `coreMs` 34 ms, median 789 us/turn vs immediate prior 1,108-bot baseline 480/31/588 (flagged as larger-pool load/variance; inside earlier 1,000+ bot ranges for turn lateness and us/turn), exited 0 cleanly with no crash. Due-turn load was higher than the prior run (670-843 vs 306-680 due turns); the text-only SQL change adds no bot loop, lock, polling, or memory overhead.

### 2026-12-18 - Phase 3 remaining fixes (Frosty, Moonfeather, Totemic Recall cleanup)

- **Scope and priority:** Medium. Add only the conflict-free fixes verified by the read-only DeepSeek conflict audits; hold decisions with missing client/floor/refugee data.
- **Landed commits:** `caf2adebf` adds Frosty (`50661`) at Alah'Thalas, Ironforge, Stormwind, Thunder Bluff, and Orgrimmar with `game_event_creature` event 2 rows (`20261218170200_world.sql`, 5/7 cities); `14bb76fac` adds the published Moonfeather marker at `(3747.144, -1821.710, 7.251)` (`20261218170300_world.sql`); `a84fffbaf` removes 26 stray `npc_trainer` spell `47340` rows from non-shaman trainers while preserving 12 shaman rows (`20261218170400_world.sql`).
- **Verification:** Repack `build-server.bat` compiled/linked/deployed with 0 errors. All three on-top migrations applied twice on local `mangos` MariaDB with stable rows (5 Frosty + 5 event links, 2 Moonfeather, 0 non-shaman 47340, 12 shaman 47340). Monitored Release server reached `World initialized.` in 123.1s, ran with 1,108 bots and 5 high-population BOTPERF samples (median/avg turn lateness 480/541 ms, median/avg `coreMs` 31/33 ms, median `usPerTurn` 588 us vs 761-1,015 us in prior 1,000+ bot baselines), and exited 0 cleanly with no crash dump/Event Viewer failure. `DBErrors.log` only had known `Spell 14094 ... not first rank`; non-fatal runtime lines were pre-existing categories. In-game visual/interaction probes remain pending.
- **Held:** Darnassus (Z unresolved) and Undercity (surface vs underground floor) for #688; #556 refugee release; #423/#555 server+client DBC pairing; Loch Modan ~62-68-row residual drift; unspawned 61640; new-text translations; Phase 4 needs-info/meta queue.

### 2026-12-18 - Phase 3 content fixes and Hinterlands shutdown crash

- **Scope and priority:** High shutdown crash fix; Medium Phase 3 content fixes for #547, #554, #556, #579, #620, and #681.
- **Landed commits:** `fbf7acf18` (separate `Script` allocation for `go_lards_picnic_basket`), `479ddca9f` (`20261218130000_world.sql`, #681), `3dac0028b` (`20261218130100_world.sql`, #620), `072b6dde1` (`20261218130200_world.sql`, #554/#579), `25ec4e90a` (Darkshore script, #547), `475da9f53` (Shadowforge Cage script, #556).
- **Verification:** Release rebuild passed; fixed run reached `World initialized.` in 1m36s with 1,128 bots and exited 0 after console shutdown without a new heap-corruption dump. All three migrations applied twice with expected rows; `verify_all.py` passed 5/5 stages (47/47 tests) before commit. In-game content probes and a matched bot performance baseline remain pending.

### 2026-12-18 - Herzeleid ac0eb11 trainer, gossip, and patrol SQL port

- **Scope and priority:** Medium. Audited donor commit `ac0eb1147c101c134ed5c79b23bda93344ae0ece` (nine world SQL files) and ported the accepted changes as eight separate migrations.
- **Landed commits:** `91041f80c`, `aa27d266f`, `579331349`, `796d8f419`, `1726c6cca`, `48459e6f8`, `19dd4ceb0`, `abc7aafea`; migrations `20261218130300`-`20261218131000` with wrappers, unique post-`20261218130200` IDs, and `-- turtle-dump: on top`.
- **Decisions:** skipped `12121300` rogue rounding (ID collision with applied `20261217121300_world.sql` and 2,120 conflicting rows against core `20261217101600`); skipped Gennia `3064/47329` (core keeps 6000/30 across all providers); updated Pyroblast `13015`->1400 including Naela Trance `1459` and Mortal Strike `21555`->2000; included 7 audited trainer-gap rows (`52641`/`52643`/`52645` at `377`/`1226`; `10956` at `63099`); kept donor-recorded Shylamiir/Borgus wording verified by Wowpedia.
- **Verification:** `python -B docs/turtle-port/verify_all.py` passed all 5 stages (47/47 tests); eight migrations applied cleanly twice on an isolated MariaDB copy with stable counts; live world backup saved; repack `build-server.bat` exit 0; live startup `World initialized.` in 1m43s with 1,141 bots; monitor script exit 0 (known non-fatal unmanaged-bot and orphan item_loot errors only); console shutdown exit 0. Optional in-game spot checks pending.

### 2026-12-18 — Repack build, startup verification, logs schema and dump build guards

- **Scope and priority:** Medium. Verify the restored migration auto-update/Hands/marker work through a full repack build and live startup, and record the concurrent `sql/logs.sql` and `build_dump.sh` changes.
- **Commits:** `56849286f` makes `sql/logs.sql` idempotent by removing `DROP TABLE` statements; `21c86eaeb` lets `build_dump.sh` run from `main` or `tortoise-1181` and validates VMaNGOS/v1.9 dump SHA-256 pins (`sql/turtle/README.md`, `docs/turtle-port/verification.md` updated).
- **Build/deploy:** `build-server.bat` Release x64 compiled/linked/deployed `mangosd.exe` and `realmd.exe` with 0 errors (`vmangos-test-builds/phase2-repack-build2.log`, `[SUCCESS]`, 287 warnings); embedded revision `11af966af14bff234020`.
- **Database/startup:** core migrations 0 missing across `mangos` (1234), `characters` (22), `realmd` (11), `logs` (7); startup applied `mod-twow-item-level-scaling` world SQL `001`–`003`; `World initialized. SERVER STARTUP TIME: 2 minutes 26 seconds`; alive >5 minutes with bots active, no crash/Windows Application Error events. Non-fatal observed items: unmanaged `RNDBOT541050`, known DBErrors spell 14094 note, runtime `EscortAI attempt to Start while in combat.` and `Player Hanaa ... attempted to regenerate Item ...`.

### 2026-12-18 — Core SQL migration auto-update restore and Thorsten42 delta import

- **Scope and priority:** Medium. Restore the lost `Database.AutoUpdate.Migrations.Enabled` / `Database.AutoUpdate.MigrationsDir` feature and apply the audited Thorsten42 force-push delta without adding redundant SQL.
- **Commits:** `087f8a483` restores automatic core migration application on startup (`Database.{h,cpp}`, `Master.cpp`, `mangosd.conf.dist.in`; defaults `0` and `""`, auto-detect `sql/migrations`, `../sql/migrations`, `../../sql/migrations`). `65984f57b` imports `TortoiseWoW: Hands do not replace the paladin's Blessing` from Thorsten42 `2ad87e152` (`SpellDefines.h`, `SpellEntry.cpp`, `SpellEntry.h`). `11af966af` marks `20261214185037_world.sql` and `20261216142401_world.sql` as `-- turtle-dump: on top`.
- **Covered/skipped:** `20261214185037`, `20261216140552`, `20261216141831`, and `20261216142401` were already byte-identical in core via `4cfaf0605`; `20261218110000` is covered by `20261217101100_world.sql` (`ce4d5ada1`); in-place `20261204135142_world.sql` edit skipped in favour of `20261216142401`. README build 7272/5875 note added; details in [AUDITS.md](AUDITS.md).
- **Verification:** no compile, link, SQL apply, or test run was performed per maintainer instruction; static diff/whitespace check only. Build/runtime verification is the next step when authorized.

### 2026-12-18 — Phase 2 fixes (`#529`/`#534`, `#597`, `#82`, `#374`) & `#532`/`#675`/`#676` verification

- **Core commits (4):** `4a9bc84be` (`#529`/`#534` CMake `-DPREFIX` fix), `78008db61` (`#597` `SCRIPT_COMMAND_TALK` map-wide via `DoOrSimulateScriptTextForMap`), `c02756c1c` (`#82` `20261218122100_world.sql` 1,422 quests / 1,886 fields), `e9a5c2a25` (`#374` `spell_mage_accelerated_arcana` `5.0f` + `20261218122000_world.sql` Arcane mask `0x671525FC00`).
- **Also verified:** `#532` covered by `edc76518e`; `#675`/`#676` source-fixed by `3dbfb58e0`/`556f3b9c7`/`f01223c88` (stale `2026-09-13` `vmaps`/`mmaps` rebuild deferred).
- **Verification:** `20261218122000_world.sql` & `20261218122100_world.sql` applied 2x cleanly on MariaDB; repack `build-server.bat` passed (`build_exit=0`); live server booted (`2m26s`) and ran ~10m with **1,164 live TortoiseBots** (`coreMs=36–53 ms`, zero crashes, `DBErrors.log` clean aside from pre-existing `#604` rank-14094 note); all 5 DeepSeek audits passed.

### 2026-12-18 — Recover Naxxramas T3 disenchant templates 50/51/52 (`#208` / C10)

- **Commit:** `45ad80b90` (`World: recover Naxxramas T3 disenchant templates 50/51/52 (#208)`).
- **Changed:** `sql/migrations/20261218101500_world.sql` (`-- turtle-dump: on top`).
- **Details:** Inserts `disenchant_loot_template` entries `50` (`22376` Wartorn Cloth Scrap 7–15), `51` (`22373` Wartorn Leather Scrap 5–10 + `22375` Wartorn Plate Scrap 5–10), and `52` (`22374` Wartorn Chain Scrap 7–15 + `22373` 1–5 + `22375` 1–5) per the 1.17.2 Final Itemization Changelog, and restores `disenchant_id` on all 27 Desecrated class-4 tokens from `herzeleid1337` `5fb00e637`. DeepSeek audit passed; runtime DB apply/in-game probe pending.

### 2026-12-18 — Phase 1 critical fixes (`#485`, `#541`, `#339`, `#497`, `#646`, `#373`) & `#538` barbershop

- **Core commits (9):** `063eddb2a` (`#485`), `9b86e074a` (`#541`), `0b884e127` & `71f46b98e` (`#339`), `4990ce953` (`#497`), `5c5ad4775` & `94ea71b25` & `56cfe1140` (`#646`), `cc67b5617` (`#373`).
- **Companion commits:** `TortoiseBots-extended` (`00d99af2b`, `f98fa47da`, `61e6256ba`) and `mod-twow-barbershop` (`c902ad9` for `#538` duplicate hook + Stormwind/Orgrimmar/Undercity `105180` chair support).
- **Verification:** `20261218090000_characters.sql` ran twice cleanly on MariaDB (121 InnoDB character tables); full repack `build-server.bat` compiled/deployed `mangosd.exe`/`realmd.exe` with 0 errors; live server booted (`2m35s`) and ran ~13.5m with 1,058 active TortoiseBots (`coreMs=21–38 ms`, zero crashes, `DBErrors.log` clean aside from pre-existing `#604` rank-14094 note); 4 DeepSeek post-implementation audits returned `PASS`.
- **Remaining / unresolved:** `#304` (long-uptime profiling open), `#208` (C10 disenchant loot 50/51/52, resolved by `45ad80b90`), `#609` (rebuilt `vmaps`/`mmaps`), and Phases 2–4 (52 issues).

### 2026-12-18 — Phase 0 open-issue verification and remaining fixes

- **Scope and priority:** High. Verify all 36 Phase 0 already-fixed candidates and fix any concrete gap before Phase 1.
- **Outcome:** 32 candidates were confirmed covered, fixed and/or absent in current `core`/world data; three gaps were fixed in separate commits: `d896ff7c2` (transmog replica deletion guard and ID exhaustion guard, TortoiseWoW #605), `d72361bbf` (Blackjack Rank 2 `spell_proc_event` 14094, TortoiseWoW #604) and `40542f919` (remaining Touch of Zanzil quest 2608 translations, TortoiseWoW #686). Residuals: #208 remains partial pending C10 loot rows 50/51/52 for 27 Desecrated class-4 items; #609 source is fixed but deployed vmaps/mmaps predate the extractor fix; #538 core is fixed but the duplicate `mod-twow-barbershop` addon hook remains in the static-module deployment.
- **Verification:** Repack `build-server.bat` (Release x64, static modules, TortoiseBots static, legacy bots off) compiled/linked `mangosd.exe` and `realmd.exe` with 0 errors and deployed them to `Server\bin`. `20261217130000_world.sql` and `20261217130100_world.sql` applied twice on disposable MariaDB port 33471 with one registration each and verified rows/translations. In-game probes remain pending per issue.
- **Tracking:** planning documentation committed as `0486122c6`; this entry is recorded in the three masters.

### 2026-12-17 — Herzeleid dungeon and world-data delta

- **Scope and priority:** Medium. Adapt only the outstanding world data from `a42a778`. Existing dungeon and service coverage is listed in [AUDITS.md](AUDITS.md).
- **Establish the baseline:** Restore the shipped Turtle archive and apply core migrations in name order on disposable MariaDB under the prescribed test workspace. Compare against original Turtle, the donor before and after the change, and stock VMaNGOS. Save a before-image for each changed row and related reference.
- **Resolve spawn ownership:** Match all 91 Loch Modan records by GUID, entry, coordinates and movement. For any equivalent relocated spawn or occupied GUID, preserve current ownership. Restore the 53 original Turtle waypoint rows for the four patrols and validate movement, pooling and spawn conditions. Restore Moonfeather only after checking her template, map position, current presence and nearby rare respawn range.
- **Resolve quest and trainer behavior:** Confirm quest 1501 can be offered to a goblin warlock after 41201, preserving alternate paths. Verify the effective prerequisite list and probe at least one non-goblin Horde warlock at level 10. Compare the direct and inherited trainer lists for named NPCs and affected spells, including build windows, class restrictions, rank gates and prices. Keep existing service corrections. Review any proposed change to stock-only rows with the maintainer.
- **Stage the port:** Use new idempotent on-top world migration SQL for approved residuals, keeping the import attributable to the single donor SHA. Preserve applied migration files. Present the exact row diff and remaining decisions before any commit.
- **Verify:** Compare fresh and upgraded disposable worlds. Apply the migration twice and compare row sets, counts, migration tracking and startup logs. Probe Loch Modan movement, Moonfeather, the goblin breadcrumb, and representative trainers in game at the affected level thresholds. Record observed results in the masters after implementation.
- **Implementation and verification:** `4cbd931c1` adds `20261217121300_world.sql`. Disposable MariaDB replay and repack compile/link passed. In-game verification is pending.

### 2026-12-17 — TortoiseWoW open-issue remediation plan (95 open issues)

- **Goal and scope:** Fix all **95 open** issues from `tortoise-wow/tortoise-wow` (of **471** captured: 95 open / 376 closed, 508 comments), starting with the most crucial. Evidence dossiers: `tortoise-wow-original-dev/issues/issue-<number>.md` with master index/queue in `issues/OPEN_ISSUES.md`, `issues/INDEX.md`, and `issues/data/issues-index.json`. Planning inputs: 38,840 read-only local `mangos` DB queries, 22,155-thread forum archive, current `core` source/migration search, and 5 read-only DeepSeek triage workers. No core source, SQL, or config was changed by this planning pass.
- **Priority scale:** `P0` critical crash/data loss/security/startup-login-build blocker; `P1` high major broken progression/content or broad correctness; `P2` medium bounded gameplay/tooling defect; `P3` low tracker/meta or polish. **Phase order:** Phase 0 verify/close fixed candidates → Phase 1 stability/data-loss/startup-build → Phase 2 core/data blockers + high-impact gameplay → Phase 3 bounded content → Phase 4 tooling/polish/client/meta/needs-info.
- **Phase distribution:** 0=36; 1=7; 2=8; 3=12; 4=32. **Route distribution:** core-code=35; world-SQL=24; tracker-or-meta=20; needs-info-or-design=8; core+SQL=6; client-DBC-or-assets=2.
- **Verification gate:** Phase 0 candidates have source/migration/dump evidence but still require current-build and disposable-DB/runtime verification before closure; all fixes follow `docs/turtle-port/verification.md`, the solo-realm scope in `AGENTS.md`, and the 1:1 feature/change commit rule.

#### Open-issue priority, phase and fixability summary

| Priority | Meaning | Count |
| :--- | :--- | :--- |
| P0 | Critical: crash, data loss/corruption, security, startup/login/build blocker | 3 |
| P1 | High: major broken progression/content or broad correctness impact | 8 |
| P2 | Medium: bounded gameplay/tooling defect | 49 |
| P3 | Low: tracker/meta or low-impact polish | 35 |

| Phase | Focus | Count | Issues |
| :--- | :--- | :--- | :--- |
| Phase 0 — Verify already-fixed / close candidates | Verify apparent fixes already in core/world data, then close or narrow the remaining gap. | 36 | #245, #530, #533, #650, #60, #89, #208, #484, #538, #559, #565, #589, #591, #593, #600, #604, #605, #607, #609, #612, #639, #645, #663, #664, #672, #673, #677, #683, #685, #686, #461, #502, #506, #515, #558, #626 |
| Phase 1 — Stability, data-loss & startup/build blockers | Crashes, data loss/corruption, startup/login/build blockers; fix first. | 7 | #373, #497, #646, #339, #485, #541, #304 |
| Phase 2 — Core/data blockers & high-impact gameplay | Core correctness, data integrity, and broad high-impact gameplay defects. | 8 | #82, #374, #529, #532, #534, #597, #675, #676 |
| Phase 3 — Content, quests, NPCs, items & spells | Bounded quest/NPC/item/spell/zone content fixes; batch small world SQL. | 12 | #571, #237, #423, #547, #554, #556, #572, #579, #620, #681, #688, #555 |
| Phase 4 — Tooling, polish, client data, meta & needs-info | Tooling/logging/polish, client DBC/assets, design decisions, trackers, and needs-info items. | 32 | #146, #231, #288, #662, #73, #77, #147, #148, #149, #150, #151, #153, #154, #155, #157, #170, #190, #238, #239, #240, #241, #327, #328, #460, #477, #508, #511, #522, #599, #669, #682, #684 |

| Route / solvability | Meaning | Count | Issues |
| :--- | :--- | :--- | :--- |
| `core-code` | Core C++ / scripts | 35 | #245, #533, #650, #60, #89, #538, #559, #589, #591, #593, #604, #605, #609, #612, #639, #663, #672, #461, #502, #515, #558, #626, #373, #497, #339, #485, #541, #374, #529, #532, #534, #597, #675, #676, #460 |
| `world-SQL` | World DB SQL migration | 24 | #530, #208, #484, #565, #607, #664, #673, #677, #686, #506, #82, #571, #237, #547, #554, #572, #579, #620, #681, #688, #662, #508, #511, #522 |
| `tracker-or-meta` | Issue tracker / meta thread | 20 | #73, #77, #147, #148, #149, #150, #151, #153, #154, #155, #157, #170, #190, #238, #239, #240, #241, #327, #328, #684 |
| `needs-info-or-design` | Needs info or design decision | 8 | #304, #146, #231, #288, #477, #599, #669, #682 |
| `core+SQL` | Core + world SQL | 6 | #600, #645, #683, #685, #646, #556 |
| `client-DBC-or-assets` | Client DBC / assets / data | 2 | #423, #555 |

#### Focus first — Phase 0 verification candidates (verify & close before new fixes)

| Focus | Issue | Title | Priority | Route | First action | Evidence / why |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | #245 | ## Fix for MySQL 8 syntax error caused by `rank` column in `realmd` | P1 | `core-code` | Verify realmd AuthSocket query on MySQL 8 strict mode; close if login succeeds. | Current src/realmd/AuthSocket.cpp account query omits the unescaped rank column and backticks identifiers; file was touched by 86fa00712; MySQL 8 syntax error appears already addressed. |
| 2 | #530 | [QUEST/REPUTATION] Desolace Gelkis and Magram clans reputation bug | P1 | `world-SQL` | Verify migration 20261211150000_world.sql applied; test quest 40624 Protecting the Weak and Bloodsail reputation signs. | Migration 20261211150000_world.sql explicitly negates RewRepValue for quest 40624/604 and peers citing TortoiseWoW issue #530; verify in game/DB. |
| 3 | #533 | According to vmangos' latest algorithm, the algorithm of the function ApplySpellMod needs to be modified. | P1 | `core-code` | Regression-check flat+pct spell mods for ApplySpellMod; close if formula matches. | Current Player.cpp ApplySpellMod has ((basevalue + totalflat) * totalpct / 100) + totalflat from commit 320c2268a; verify semantics match report. |
| 4 | #650 | [CRASH]  .npc delete on a Lua-scripted creature crashes the server | P1 | `core-code` | Retest .npc delete on Lua-scripted creature (14428) with Eluna enabled; confirm null guard prevents crash. | Current mod-twow-eluna ElunaCreatureAI.h null-checks GetEluna() in UpdateAI; runtime retest advisable with Eluna enabled. |
| 5 | #60 | Missing SpellModOp enums | P2 | `core-code` | Verify SpellModOp 26/29-33 enum definitions and data semantics; close if wired. | SpellDefines.h defines SPELLMOD_PROC_CHANCE(26), PROC_COOLDOWN(29), POWER_GAIN(30), CUSTOM_VALUE_1/2(31/32), CHANCE_TO_NOT_CONSUME(33); only runtime semantic audit remains. |
| 6 | #89 | Client expects shop data in a new format | P2 | `core-code` | Verify TW_SHOP addon protocol and ShopMgr shop_categories/shop_items handling with target client data; close if compatible. | ShopMgr.cpp/h implement TW_SHOP and new shop table loading; verify the client-side new format expectation and supplied shop data. |
| 7 | #208 | World | P2 | `world-SQL` | Apply `20261218101500_world.sql` (`45ad80b90`) on realm DB and verify zero `DBErrors.log` warnings + Wartorn Scrap disenchants in-game. | Fixed in `45ad80b90`: recovers `disenchant_loot_template` 50/51/52 (Wartorn Scraps per 1.17.2 changelog) and restores `disenchant_id` on all 27 Desecrated class-4 items (C10); DeepSeek audit passed. |
| 8 | #484 | [NPC] Rares always drop from some normal mobs | P2 | `world-SQL` | `fixed-verified-db` | Existing `20261211160000_world.sql` restored flattened chances; new `10b62183d` (`20261219010300_world.sql`) restores 8 missing reference templates and parent rows and removes flattened groups; applied twice with stable rows; verify affected drop tables in game. |
| 9 | #538 | Barbershop chair opens no window | P2 | `core-code` | Verify Barbershop chair window/addon flow and Horde chairs; close if window opens. | 2d83d2278 barbershop implementation (BarbershopMgr, GameObject.cpp) and 1f87afc8a Horde chairs migration exist; verify live client behavior. |
| 10 | #559 | [SPELL] Arcane Rupture not correctly modifying arcane missiles | P2 | `core-code` | Verify Arcane Rupture modifies Arcane Missiles correctly; close if fixed. | Core commit 5db464ca9 addresses Arcane Rupture/Arcane Missiles; verify in-game. |
| 11 | #565 | [SPELL] Reshift lacking level requirement at trainer. | P2 | `world-SQL` | Verify migration 20261211170000 sets Reshift (47380) reqlevel 60 and profession trainer requirements; close. | Migration 20261211170000_world.sql explicitly cites TortoiseWoW issue #565 and sets Reshift/profession reqlevel; commit 9e8fe9085. |
| 12 | #589 | [NPC] Ardaeus's call for help sometimes summons nothing (entry 0) | P2 | `core-code` | Verify Ardaeus call-for-help spawn script; close after code check. | Commit 8f7814de0 fixes urand(0, MAX_SPAWN_POINTS) out-of-bounds and references issue #589. |
| 13 | #591 | [NPC] Pusillin sometimes never casts and only melees | P2 | `core-code` | Verify Pusillin casts spells in Dire Maul East; close after script check. | Commit 47a73d1e4 initializes Pusillin uiGlobalCD and references issue #591. |
| 14 | #593 | Black Morass: two An Unknown Entity on the same spot in a new instance | P2 | `core-code` | Verify Black Morass new instance spawns one An Unknown Entity; close. | Commit d1420a0c7 guards duplicate instance Initialize and references issue #593. |
| 15 | #600 | Onyxia's Lair | P2 | `core+SQL` | Verify Axelus, Cindarion, Flame Child/Inciter and new Onyxia phases in-game; close if names/mechanics match. | Commits 0f031cf66/7f32d5b32 port Tortoise 1.18.1 Onyxia scripts; dump has 50143/Cindarion/Inciters data; issue names may be approximate. |
| 16 | #604 | [TALENT] [Rogue] Blackjack fails to restore Stealth after a successful Sap | P2 | `core-code` | `fixed-pending-ingame` | `e444198f8` restores Stealth after Sap; `7639f77e5` adds applied-effect tracking, avoids stealth on full DR, handles Blind slow/dispel, and `d7b7ffb98` stops Sap/Blind weapon procs; verify in game. |
| 17 | #605 | [ITEM] [Core] Dynamic item template IDs can collide with normal items and leave invalid references | P2 | `core-code` | Verify dynamic item template ID allocator/collision guards and persistence cleanup; optionally add reference guard to DeleteItemTransmogrifyTemplate. | Commits 198f84775/9d2593136/271986251 allocate dynamic IDs above item entries, renumber displaced replicas, guard lookup, and publish after insert; verify no collision remains. |
| 18 | #607 | [NPC] Anna Lacroix, Syndicate Quartermaster and her Reputation items | P2 | `world-SQL` | Verify Anna Lacroix (80946) Syndicate quartermaster stock; close. | Commit dd31fb562 / migration 20261217100200_world.sql restores Anna Lacroix Syndicate reputation stock. |
| 19 | #609 | [Tools] vmap extractor merges models that share a file name causing collision/pathing issues | P2 | `core-code` | Verify vmap extractor handles same-named models without collisions; close after extractor/rebuild check. | Commit fdeb6d04b gives models that share a file name distinct files; verify extractor output/pathing. |
| 20 | #612 | Yearly events start one day late | P2 | `core-code` | Verify recurring yearly event start dates with leap-day test; close if on time. | Commit 4a4f05cb5 counts only leap days after event start in GameEventMgr; 2f3cdc214 extends recurring events; test leap-day/event boundaries. |
| 21 | #639 | Error when logging in | P2 | `core-code` | Test login on MySQL 8 strict mode (only_full_group_by); close if no account_ip_logins/login_count error. | Current core has no account_ip_logins/login_count reference for the reported failing login query; likely already fixed/removed. |
| 22 | #645 | [SQL] Table 'tw_char.character_inventory_copy' doesn't exist | P2 | `core+SQL` | Start server/disposable schema and verify no TRUNCATE character_inventory_copy error; close if stale query is gone. | No character_inventory_copy table/query reference remains in core src/sql/modules; database updater query appears obsolete. |
| 23 | #663 | [SPELL] Several scripted procs ignore their proc cooldown (and Adrift Strikes has the cooldown set too long) | P2 | `core-code` | Verify proc cooldowns for Adrift Strikes, Shadowguard, Lightning Shield, Magic Absorption; close. | Commit cc6f78637 adds AddProcCooldown to all four scripted proc spells and fixes Adrift 5000ms cooldown; references issue #663. |
| 24 | #664 | [QUEST NPC] Zalsu the Wanderer missing | P2 | `world-SQL` | Verify Zalsu the Wanderer (62726) spawn, gossip, and quest 41811; close. | Commit dd31fb562 / migration 20261217100200_world.sql restores Zalsu Wanderer rows/greeting. |
| 25 | #672 | [ITEM] Premium Fishing Lure -> Learns spell "Fire Nova Totem" | P2 | `core-code` | Equip Premium Fishing Lure and verify +125 fishing with no Fire Nova Totem learned; close. | Commit 5bc38f4be corrects enchant 267 spell to 51388 in DBCStores.cpp and references issue #672. |
| 26 | #673 | [QUEST] "After All This Time" Northwind Quest End Missing | P2 | `world-SQL` | Verify gob 2020241 spawn/turn-in for quest 41859 in Elwynn; close. | Commit dd31fb562 / migration 20261217100200_world.sql restores quest 41859 end-object/gob rows. |
| 27 | #677 | [DUNGEON] Dragonmaw Retreat: Reserve Gate stays shut after Zuluhed the Whacked dies | P2 | `world-SQL` | Kill Zuluhed the Whacked and verify Dragonmaw Retreat Reserve Gate opens/reloads; close. | Commit 646f2841a opens Reserve Gate on boss death/load; d3e9aa831 fixes saved-state reopen; verify in dungeon. |
| 28 | #683 | [ITEM] Armor of Wrath set bonuses not working | P2 | `core+SQL` | Verify Armor of Wrath 3/5/8-piece bonuses in game; close. | Commit 85c0cd8b6 and migration 20261211180000_world.sql explicitly fix TortoiseWoW issue #683 (proc family mask, all weapon skills, Whirlwind targets). |
| 29 | #685 | Rift Tear Enchant | P2 | `core+SQL` | Enchant another player's 1H weapon with Rift Tear and verify no soulbound; close. | Commit d3e9aa831 clears ENCHANTMENT_CAN_SOULBOUND on Rift Tear (enchant 449) in DBCStores.cpp; cross-player behavior needs runtime verification. |
| 30 | #686 | The Touch Of Zanzil | P2 | `world-SQL` | Run Touch of Zanzil (2607) /lay down sequence at Doc Mixilpixil; close. | Migration 20261217100100_world.sql / d3e9aa831 clarifies Touch of Zanzil EventAI /lay targeting and locales; verify quest sequence. |
| 31 | #461 | DungeonReset logs routine, expected misses as "unknown instance" | P3 | `core-code` | Verify boot log for DungeonReset unknown-instance noise; close if gone. | Current ScheduleReset path does not contain the reported unknown-instance message; likely already resolved. |
| 32 | #502 | BroadcastText emote warnings name the wrong column | P3 | `core-code` | Verify BroadcastText emote warning column names on clean boot; close. | Current ObjectMgr.cpp prints EmoteId1/2/3 validation warnings with corrected columns. |
| 33 | #506 | sound_entries missing rows for custom Naxxramas boss lines 60443/60444 | P3 | `world-SQL` | Verify sound_entries rows 60443 Dukedread1 and 60444 Dukedread2 in shipped world dump/clean boot; close if present. | Local DB snapshot already contains rows 60443/60444; upstream comments say PR #632 fixed; verify dump/boot warning is gone. |
| 34 | #515 | errors.log cannot be split per run, so old warnings read as current | P3 | `core-code` | Verify per-run DBErrors.log timestamp behavior for errors.log warnings; close. | Current logging code applies LogFile.TimeStamp to DBErrors.log (src/shared/Log.cpp) and config option exists; verify behavior. |
| 35 | #558 | [TALENT] Hunter Pet - Young Arctic Fox | P3 | `core-code` | Test training Bite 2/3 on Young Arctic Fox; verify custom family 36 resolves its skill line and close. | Current Pet.cpp reads CreatureFamilyEntry::skillLine[0] (same as original 959feeb fix), so custom family 36 should resolve; old switch was the cause. |
| 36 | #626 | .gm fly command missing | P3 | `core-code` | Smoke-test .gm fly command; close if present. | Current src/game/Chat/Chat.cpp gmCommandTable maps fly -> HandleCheatFlyCommand. |

#### Focus first — Phase 1 critical stability / data-loss / startup-build queue

| Focus | Issue | Title | Priority | Route | Verification | First action | Evidence / why |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 37 | #373 | [CRASH] `mangosd` dies with SIGSEGV inside Detour. | P0 | `core-code` | `fixed-pending-ingame` | Stress-test map/grid unload with 1,000+ bots and verify zero Detour SIGSEGV/deadlocks. | Fixed in `cc67b5617` (`NavMeshReadGuard` reentrant read lock + `shared_ptr<MMapData>` + decoupled `TerrainInfo` locks) and `TortoiseBots-extended` `61e6256ba`; repack-compiled and booted with 1,058 bots cleanly. |
| 38 | #497 | [CRASH] SIGSEGV in Item::GetProto() from BuildListAuctionItems during auction house search | P0 | `core-code` | `fixed-pending-ingame` | Optional minor hardening: guard `Player::_LoadInventory` `GetAItem` lookup (`Player.cpp:17141`); stress AH search in-game. | Fixed in `4990ce953` (`AuctionHouseObject::GetLock()` before `ItemsMutex`) + `TortoiseBots-extended` `00d99af2b`, `f98fa47da`; repack-compiled and booted cleanly. |
| 39 | #646 | Character persistence can continue after failed BEGIN or lost transactions, and trade halves commit independe… | P0 | `core+SQL` | `fixed-pending-ingame` | Run in-game trade/fault-injection probe; monitor 1,000-bot InnoDB save latency. | Fixed in `5c5ad4775` (121 InnoDB character tables, `ROW_FORMAT=DYNAMIC`, verified 2x on MariaDB), `94ea71b25` (DB fatal fence + deadlock retry), `56cfe1140` (atomic trade commit + bot `online=0` ordering). |
| 40 | #339 | Gorilla Pet automatically added for some new toons | P1 | `core-code` | `fixed-pending-ingame` | Run in-game character delete + GUID reuse probe. | Fixed in `0b884e127` (`Pet::LoadPetFromDB` owner class validation) and `71f46b98e` (`Player::DeleteFromDB(lowGuid)` serialization + orphan pet cleanup). |
| 41 | #485 | Windows: mangosd.exe needs libcrypto-3-x64.dll/libssl-3-x64.dll, which nothing deploys | P1 | `core-code` | `fixed-verified-build` | Closed for local Windows build; verify on clean machine if upgrading OpenSSL 1.0.2k->1.1.1s later. | Fixed in `063eddb2a` (`OPENSSL_INCLUDE_DIR` -> `dep/windows/include` placed first in all targets + `modules`); repack compiled & started cleanly. |
| 42 | #541 | Mob tags broken when pet dies during combat and is resummoned (Warlock) | P1 | `core-code` | `fixed-pending-ingame` | Run in-game Warlock pet death/resummon/loot probe. | Fixed in `9b86e074a` (`m_lootRecipientPetOwnerGuid` preserves tap across pet death/resummon while keeping pet-only no-loot invariant). |
| 43 | #304 | This is a common Turtle WoW issue — after running for 1–2 days, latency for all 20–30 players spikes to sever… | P2 | `needs-info-or-design` | `profiling-active` | Capture 24–72h Windows `Perf.log` + `BOTPERF` trace on the Phase 1 build; optionally log `m_visibilityDistance` reduction in `Map.cpp`. | `Perf.log` + `BOTPERF` active (`coreMs=21–38 ms` at 1,058 bots in 13.5m smoke run); long-uptime profiling remains open. |

#### Remaining open queue (Phases 2–4)

**Phase 2 — Core/data blockers & high-impact gameplay (8)**

| Focus | Issue | Title | Priority | Route | Verification | First action |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 44 | #82 | Quest Text Issues | P2 | `world-SQL` | `fixed-verified-db-boot` | Fixed in `c02756c1c` (`20261218122100_world.sql`, 1,422 quests / 1,886 fields restored from `f2f3ee75e`, applied 2x cleanly). |
| 45 | #374 | [TALENT] Accelerated Arcana - Cooldown Reduction is not based on cast speed modifiers | P2 | `core-code` | `fixed-pending-ingame` | Fixed in `e9a5c2a25` (`spell_mage_accelerated_arcana` 5.0f+haste% + `20261218122000_world.sql` Arcane mask `0x671525FC00` on `51979`/`51980`); `e2ed0ff9e` adds Arcane Missiles channel-duration sync; DB applied 2x + booted cleanly. |
| 46 | #529 | Doesn't build without specifying extra variables on Ubuntu 26.04 | P2 | `core-code` | `fixed-pending-linux` | Fixed in `4a9bc84be` (sanitizes `-DPREFIX` before `project(MaNGOS)` so `CMakeCompilerIdDetection` is uncorrupted; Windows build passed). |
| 47 | #532 | [SPELL] Intimidating Shout fails to freeze primary target | P2 | `core-code` | `covered-edc76518e` | Already fixed in `edc76518e` (`spell_warrior.cpp:513-523` keeps `EFFECT_INDEX_0` cower `20511` on primary target). |
| 48 | #534 | -DPREFIX breaks compiler detection on Linux | P2 | `core-code` | `fixed-pending-linux` | Fixed in `4a9bc84be` (same root cause as `#529`; deprecated `-DPREFIX` translated & unset before `project()`, `options.cmake` updated). |
| 49 | #597 | SCRIPT_COMMAND_TALK cannot announce map-wide while the speaker's grid is unloaded | P2 | `core-code` | `fixed-pending-ingame` | Fixed in `78008db61` (`talk.speakerEntry`/`talk.mapWide` -> `DoOrSimulateScriptTextForMap`, preserving `CHAT_MSG_MONSTER_*`). |
| 50 | #675 | [ZONE] NPC pathing issues in the Slag Pit (Searing Gorge) | P2 | `core-code` | `source-fixed-assets-stale` | Source already fixed (`556f3b9c7`, `f01223c88`, `3dbfb58e0`, `67f381603`); deployed `Server/data/vmaps`/`mmaps` (2026-09-13) need rebuild when authorized. |
| 51 | #676 | [ZONE] Evading mobs outside of Windhorn Canyon / Inside Windhorn Caverns | P2 | `core-code` | `source-fixed-assets-stale` | Source already fixed (`3dbfb58e0`, `556f3b9c7`, `f01223c88`); deployed `Server/data/vmaps`/`mmaps` (2026-09-13) need rebuild when authorized. |

**Phase 3 — Content, quests, NPCs, items & spells (12)**

| Focus | Issue | Title | Priority | Route | Verification | First action |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 52 | #571 | [QUEST] Goblin Voidwalker breadcrumb "Dabbling in Darkness" does not chain into "Creature of the Void" | P1 | `world-SQL` | `covered in source` | Verify the existing chain-only breadcrumb for Goblin and non-Goblin Horde warlocks. |
| 53 | #237 | Tower of Azora NPC spawns | P2 | `world-SQL` | `covered in dump` | Verify Tower of Azora spawns and hand-ins; the shipped dump includes all four entries. |
| 54 | #423 | [ITEM] Plans: Shinning Copper Cuffs. (70117). It learns, but can't craft the item. | P2 | `client-DBC-or-assets` | `client data pending` | Coordinate the server recipe row with a matching client SkillLineAbility.dbc row. |
| 55 | #547 | [QUEST] Some quests involving finding the remains of sea creatures in Darkshore. | P2 | `world-SQL` | `fixed-pending-ingame` | Verify the six later Darkshore quests each grant one correct source item after `25ec4e90a`. |
| 56 | #554 | Zone: Ironband's Excavation Site is empty. | P2 | `world-SQL` | `fixed-pending-ingame` | Verify the two Ironband spawn corrections from `072b6dde1` in game. |
| 57 | #556 | [QUEST] No Mercy For The Wicked (41906) | P2 | `core+SQL` | `fixed-pending-ingame` | Fixed in `475da9f53` plus `0642532d4` (`20261219010000_world.sql` high elf refugee 80209 spawn and escape/despawn/respawn); verify cage credit and refugee behavior in game. |
| 58 | #572 | [NPC] Rare creature Moonfeather has no spawn | P2 | `world-SQL` | `second-spawn-fixed-pending-ingame` | Verify both Farstride spawns after `14bb76fac` adds the missing published marker; keep the existing donor spawn unchanged. |
| 59 | #579 | [ZONE] Loch Modan has missing Troggs on the island in the lake | P2 | `world-SQL` | `fixed-pending-ingame` | Confirm island coverage and the two Ironband spawn corrections from `072b6dde1` in game. |
| 60 | #620 | Cho'Rush the Observer always holds the mage staff: equipment entries 12070-12072 have no rows | P2 | `world-SQL` | `fixed-pending-ingame` | Verify the three staff entries in MariaDB and on all three encounter variants after `3dac0028b`. |
| 61 | #681 | Problems in the branch of gemology in jewelry processing | P2 | `world-SQL` | `fixed-pending-ingame` | Verify the teaching wrapper on reward and on login for a previously rewarded character after `479ddca9f`. |
| 62 | #688 | Winter Veil Vale | P2 | `world-SQL` | `five-of-seven-fixed-pending-ingame` | Verify the five city spawns/event links from `caf2adebf`; confirm Darnassus Z and the Undercity floor before adding the held two cities. |
| 63 | #555 | [ITEM] Gloomweed Bindings | P3 | `client-DBC-or-assets` | `client data pending` | Coordinate revised skill-up thresholds in server data and the client DBC. |

**Phase 4 — Tooling, polish, client data, meta & needs-info (32)**

| Focus | Issue | Title | Priority | Route | Verification | First action |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 64 | #146 | Raid: Timbermaw Hold | P2 | `needs-info-or-design` | `needs-info` | Check world dump/maps/scripts for Turtle Timbermaw Hold raid data; request the missing raid data from reporter. |
| 65 | #231 | Raid: Upper Karazhan | P2 | `needs-info-or-design` | `needs-info` | Locate Tortoise Upper Karazhan raid data/maps/scripts and define missing content scope. |
| 66 | #288 | Sub Raid: Ezzel Darkbrewer | P2 | `needs-info-or-design` | `needs-info` | Locate Ezzel Darkbrewer BWL script/spawn data (check closed #518/Tortoise reference); request concrete details. |
| 67 | #662 | [SQL] Many non-English texts are UTF-8 encoded twice | P2 | `world-SQL` | `fixed-verified-db` | Fixed in `cc84046b6` (`20261218170500_world.sql`, `-- turtle-dump: on top`): 837 UPDATEs over 11 tables / 22 columns repair 791 double-encoded rows (785 text rows + 6 comment rows; `mangos_string` 1177 hand-fixed); `locales_broadcast_text` excluded (5 false positives). Applied twice on local MariaDB with stable rows; 0 remaining hits outside the excluded table. Non-English client render probe note only. |
| 68 | #73 | Roadmap | P3 | `tracker-or-meta` | `meta` | Split remaining roadmap deltas into concrete tracked issues. |
| 69 | #77 | NPC Issue Tracker | P3 | `tracker-or-meta` | `meta` | Use as issue template; triage concrete NPC reports individually. |
| 70 | #147 | Spawn NPCs | P3 | `tracker-or-meta` | `meta` | Hold with parent #146 until raid data is provided. |
| 71 | #148 | Validate NPC Size and melee range | P3 | `tracker-or-meta` | `meta` | Defer with parent #146. |
| 72 | #149 | Validate NPC spell behavior | P3 | `tracker-or-meta` | `meta` | Defer with parent #146. |
| 73 | #150 | Validate NPC Attack Power Stat | P3 | `tracker-or-meta` | `meta` | Defer with parent #146. |
| 74 | #151 | Refine NPC Placement and Movemewnt | P3 | `tracker-or-meta` | `meta` | Defer with parent #146. |
| 75 | #153 | Class: Hunter | P3 | `tracker-or-meta` | `meta` | Triage concrete Hunter child issues (e.g. #558 Young Arctic Fox). |
| 76 | #154 | Class: Mage | P3 | `tracker-or-meta` | `meta` | Triage concrete Mage child issues (e.g. #374 Accelerated Arcana). |
| 77 | #155 | Class: Paladin | P3 | `tracker-or-meta` | `meta` | Triage concrete Paladin child issues before action. |
| 78 | #157 | Class: Rogue | P3 | `tracker-or-meta` | `meta` | Triage concrete Rogue child issues (e.g. #604 Blackjack). |
| 79 | #170 | Verify Class Quests | P3 | `tracker-or-meta` | `meta` | Obtain specifics or deduplicate against #190. |
| 80 | #190 | Verify Class Quests | P3 | `tracker-or-meta` | `meta` | Deduplicate/close as duplicate tracker of #170. |
| 81 | #238 | Validate NPC Size and melee range | P3 | `tracker-or-meta` | `meta` | Defer with parent #231. |
| 82 | #239 | Validate NPC spell behavior | P3 | `tracker-or-meta` | `meta` | Defer with parent #231. |
| 83 | #240 | Validate NPC Attack Power Stat | P3 | `tracker-or-meta` | `meta` | Defer with parent #231. |
| 84 | #241 | Refine NPC Placement and Movement | P3 | `tracker-or-meta` | `meta` | Defer with parent #231. |
| 85 | #327 | Raid Update: Molten Core | P3 | `tracker-or-meta` | `meta` | Ask reporter for concrete MC changes/diffs against Tortoise reference. |
| 86 | #328 | Raid Update: Blackwing Lair | P3 | `tracker-or-meta` | `meta` | Ask reporter for concrete BWL changes/diffs; note Ezzel gap #288. |
| 87 | #460 | [ITEM] Item spell category warning fires on valid, in-use categories | P3 | `core-code` | `covered-source` | Already fixed: `ObjectMgr::LoadItemPrototypes` spell-category warning check is commented out (`79c1e87b3`, `src/game/ObjectMgr.cpp:4145-4153`); latest full startup log has 0 such warnings. No item behavior change needed. |
| 88 | #477 | [NPC] Flame of Dagnoth - Needs updated stats and scale | P3 | `needs-info-or-design` | `needs-info` | Pull intended Flame of Dagnoth stats/scale from Turtle/capy references and update creature_template 62585. |
| 89 | #508 | creature_movement/pool_creature carry 304 boot warnings for 15 dead creature guids | P3 | `world-SQL` | `covered-in-dump` | Already resolved in shipped 11 December 2026 dump: pool 43525 and dead movement/addon rows are absent; restored guids 8880/8988/9001/9296 are legitimate spawns kept with valid rows; latest full startup log has 0 `does not exist. Skipping` warnings. |
| 90 | #511 | 19 creature_template entries have a stray non-zero loot_id but are not combat targets | P3 | `world-SQL` | `covered-in-dump` | Already resolved in shipped 11 December 2026 dump: all 19 listed `creature_template` entries already have `loot_id = 0`; latest full startup log has 0 unused-loot-id warnings. |
| 91 | #522 | [GAMEOBJECT] Naxxramas. Incorrect height above the ground | P3 | `world-SQL` | `fixed-pending-ingame` | Fixed in `e0dbd40a7` (`20261219010200_world.sql` gameobject 45843 position_z 139 -> 250); verify in game. |
| 92 | #599 | RFC: Make custom classes addable via modules | P3 | `needs-info-or-design` | `needs-info` | Review custom-class RFC/fork commits and decide module API design; request maintainer feedback. |
| 93 | #669 | [QUEST] Cant summon Dagun the Ravenous | P3 | `needs-info-or-design` | `needs-info` | Ask reporter to retry with 30s+ wait while existing Dagun spawn script runs; close if no repro. |
| 94 | #682 | [QUEST] Regarding the issue of non-Chinese translation of NPC names and item names | P3 | `needs-info-or-design` | `needs-info` | Decide Chinese locale source/process for new custom content; not a core defect alone. |
| 95 | #684 | [CRASH] Server crashes when more than 1 AoE spell active | P3 | `tracker-or-meta` | `meta` | Redirect/close as T-imothy/ManTech fork issue; not this core project. |


#### End stage — decision-required / needs-special-attention bucket (16)

Held for the maintainer's decision or external input at the end stage; none of these were changed beyond the 2026-12-19 Herzeleid port. One is a partial fix whose remaining behavior is undecided (#688). #554/#579 have a residual Loch Modan drift (~62-68 rows plus unspawned 61640) that is noted but not double-counted here.

| Issue | Title | Why held / status | Decision or input needed |
| :--- | :--- | :--- | :--- |
| #688 | Winter Veil Vale | Partial: 5 of 7 Frosty city spawns fixed (`caf2adebf`); Darnassus Z and Undercity/Tirisfal floor height unconfirmed | Confirm Darnassus Z and Undercity surface/underground Z for the last two Frosty spawns |
| #423 | Plans: Shinning Copper Cuffs (70117) | Server recipe row needs a paired client `SkillLineAbility.dbc` row (server id 7211) | Authorize client DBC edit and delivery |
| #555 | Gloomweed Bindings | Skill-up threshold fix needs a paired client `SkillLineAbility.dbc` row | Authorize client DBC edit and delivery |
| #609 | vmap extractor merges models sharing a file name | Source fixed (`fdeb6d04b`); deployed `Server/data/vmaps`/`mmaps` dated 2026-09-13 predate the fix | Authorize vmap/mmaps extraction and deployment |
| #675 | NPC pathing issues in the Slag Pit | Source fixed (`556f3b9c7`, `f01223c88`, `3dbfb58e0`, `67f381603`); same stale vmaps/mmaps | Authorize vmap/mmaps extraction and deployment |
| #676 | Evading mobs in Windhorn Canyon/Caverns | Source fixed (`3dbfb58e0`, `556f3b9c7`, `f01223c88`); same stale vmaps/mmaps | Authorize vmap/mmaps extraction and deployment |
| #304 | Latency spikes after 1-2 days uptime | Anecdotal Windows-only report; short smoke runs show normal `coreMs`; needs long-uptime capture | Approve 24-72h `Perf.log` + `BOTPERF` profiling run |
| #146 | Raid: Timbermaw Hold | No concrete raid data or reproduction from reporter | Await reporter data or mark won't-fix |
| #231 | Raid: Upper Karazhan | Missing raid scope/data | Await reporter data or define scope |
| #288 | Sub Raid: Ezzel Darkbrewer | Missing script/spawn details | Await reporter data |
| #477 | Flame of Dagnoth | No authoritative stats/scale source | Confirm intended stats/scale for `creature_template` 62585 |
| #599 | RFC: Make custom classes addable via modules | Module API design decision | Maintainer RFC decision |
| #669 | Cant summon Dagun the Ravenous | Maintainer cannot reproduce; needs retry with 30s+ wait while spawn script runs | Reporter reproduction |
| #682 | Non-Chinese translation of NPC/item names | Locale source/process decision | Choose locale source/process |

#### Not-to-be-solved / tracker-meta and out-of-scope (20)

These are tracker/meta umbrella threads or belong to another fork; no code change is planned in this remediation.

- **Tracker/meta umbrella threads (19):** #73 Roadmap, #77 NPC Issue Tracker, #147 Spawn NPCs, #148 Validate NPC Size and melee range, #149 Validate NPC spell behavior, #150 Validate NPC Attack Power Stat, #151 Refine NPC Placement and Movemewnt, #153 Class: Hunter, #154 Class: Mage, #155 Class: Paladin, #157 Class: Rogue, #170 Verify Class Quests, #190 Verify Class Quests, #238 Validate NPC Size and melee range, #239 Validate NPC spell behavior, #240 Validate NPC Attack Power Stat, #241 Refine NPC Placement and Movement, #327 Raid Update: Molten Core, #328 Raid Update: Blackwing Lair.
- **Out of scope (1):** #684 [CRASH] Server crashes when more than 1 AoE spell active — T-imothy/ManTech fork report, not this core project.

#### Working rules and tracking

- **Phase 0:** inspect the cited core commit/migration/dump evidence, verify on current build/disposable DB/in-game where relevant, then close upstream issue with evidence; if a gap remains, convert it into the appropriate Phase 1–4 route instead of assuming fixed.
- **Phase 1 next:** reproduce each crash/data-loss/build issue, make the smallest scoped fix, compile/link and run focused SQL/boot/runtime checks, and preserve solo-realm GM/bot behavior. Do not bundle unrelated changes; follow the 1:1 commit rule.
- **Phases 2–4:** apply core/data corrections and bounded content batches; queue minor world-DB cleanups into the next batched `world` migration (never edit applied migrations), and keep client DBC/asset or design-decision items separate from server fixes.
- **Per-fix tracking:** update the issue dossier/index (`issues/OPEN_ISSUES.md`, `issues/INDEX.md`, `issues/data/issues-index.json`), the `Open TortoiseWoW GitHub issue remediation` tracker row (Status/Progress/Linked commits/Next step), and [CHANGELOG_HISTORY.md](CHANGELOG_HISTORY.md) only when commits land; record observed verification levels distinctly. Meta/tracker issues close when dependent concrete issues are verified.

### 2026-12-17 — Ported Herzeleid Shaman/Warrior set bonuses and Echoed Thunder tick fix
- **Source:** `herzeleid1337-twow-dev` donor head `803a79f` (donor commits `a7646cb`, `8219e2a`, `803a79f`); landed in core commits `dc754304d`, `42c470be6`, `055bcd9f5`.
- **Plans changed:** Herzeleid1337 donor import updated with the 3 ports and C6/C15 coverage (13 candidates remain); VMaNGOS upstream sync reduced to `6ac8a74f1` only; Mserajnik re-audit leaves residuals `c0b8ad8` and `f7bc230`; cross-core/playerbot candidates recorded in [AUDITS.md](AUDITS.md).
- **Verification:** docs-only tracking update; compile/link and SQL runtime checks for the 3 port commits are recorded separately once observed.

### 2026-12-17 — Tracking revamp, Herzeleid audit bookkeeping, pre-hardfork batch and module hooks
- **Source:** read-only DeepSeek baseline audits + local docs work; local core commits at HEAD include `f2ea736c3`–`36cc881e0` plus concurrent commits `6ed03a1f6`, `397cfd339`, `c828cabdd`, `f94991960` (adapted from mserajnik `46aecdc`, `3085cf8`, `ab277c7`).
- **Plans changed:** initialized the plan tracker and completed plans; recorded the pre-hardfork content batch as committed/validation-pending, Eluna module integration/core hooks landed with module gaps open, tracking revamp done. Baseline scan captured source/SQL provenance and the Port Candidates table in [AUDITS.md](AUDITS.md).

### 2026-12-16 — Stage 1 database reliability, world DB fixes, guild-bank audit/migration failure
- **Plans changed:** Stage D Stage 1 DONE; M2/M3 DONE; Stage D Stage 3 remains PLANNED; world-data verification `20261216231000` pending. Landed commits: `fda856476`, `5ed965a4c`, `b8e69b167`, `f4751ab42`, `3ce01bae8`, `778963b2e`, `86fa00712`, `a59cdcf8c`, etc.

### 2026-12-15 — Stage B/C fixes, MapContinent deadlock, multithreading hardening
- **Plans changed:** Stage B/C DONE; database/multithread follow-ups queued. Landed commits include `eb6cd94c4`, `5a4e0c8ab`, `e76937221`, `40f9fa24d`.

### 2026-12-14 — Initial VMaNGOS branch, 1:1 Tortoise replay, core stabilization/imports
- **Plans changed:** 145 missing `tortoise-1181` commits replayed 1:1 through `28b44628b`; Eluna hooks, core SQL auto-update experiments, multithreading hardening, and multi-cross-core audit fixes added. Later stages A–D created.

## Plan policy

Criticality backfill: provisional ratings use recorded impact. High covers documented stability or data-integrity risks, Low covers minor or documentation work, and Medium is the working estimate for bounded or less clearly described changes. Reassess provisional ratings when reviewing implementation evidence.

- When asked to audit a donor checkout (for example `herzeleid1337-twow-dev`, `mserajnik-twow-pre-hardfork`, `Thorsten42-updated`, `comfycraft-source-main`, `T-imothy`, `Shyalya`, `ileboi`, or the original `tortoise-wow-original-dev`), record findings and import candidates in [AUDITS.md](AUDITS.md) and update this plan tracker for actionable plans/status changes. Only when commits land, append them to [CHANGELOG_HISTORY.md](CHANGELOG_HISTORY.md) and mark the candidate landed in `AUDITS.md`.
- Keep donor attribution by normalized author/category plus local checkout alias, remote/branch, commit SHA, and evidence.
- Follow the project realm policy and commit-series rules in `AGENTS.md` and `.claude/skills/port-tortoise/SKILL.md`; keep all builds in `vmangos-test-builds`; never edit applied migrations.
- Docs-only changes must not modify source, SQL, config, or build outputs. Validate documentation with the relevant checks and `git diff --check`; never claim runtime/build success without observed output.

### 2026-12-17 — Queued World DB Cleanup
- **Pending:** Bundle `Creature 2570990 (Entry: 60786)` (`UNIT_NPC_FLAG_VENDOR` with empty `npc_vendor` list) into the next batched `world` SQL migration alongside other minor DB cleanups.
