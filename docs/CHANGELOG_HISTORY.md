# Turtle WoW VMaNGOS Core (`core`) — Master Change & Import History

> **Single master history file:** Every `core` commit, donor import, fix, and tracking event is recorded here in chronological order with its normalized source author/category. Do not create separate history files.
> **Companion masters:** Plans and status live in [PLANS.md](PLANS.md); donor/provenance audits and import candidates live in [AUDITS.md](AUDITS.md).
> **Reality rule:** State only observed facts. Distinguish source/doc edits from compile, link, SQL, startup, and in-game verification.

## Overview

| Field | Observed state |
| :--- | :--- |
| Target repository | `Ildourol/core` — `github.com/Ildourol/core.git` |
| Branch / HEAD | `main` at `effab2b3d` plus this docs tracking commit, observed 2026-12-19 |
| Fork range | `origin/development..HEAD`: base `5793125fc` (= `vmangos-original-dev` `development`) → `effab2b3d` plus docs commit = **582 commits** |
| Origin/main | `origin/main` = `4d71ae5e7`; `origin/main..HEAD` = **11** local commits (10 Herzeleid port commits + this docs commit) |
| Upstream drift | fetched `origin/development` = `6ac8a74f1`, 4 commits ahead of base; `0b25313bd`, `4caac33c7`, `89a0aefe4` covered, only `6ac8a74f1` unmerged |
| Last history update | 2026-12-19 — Herzeleid `1992010`/`a5b8d75` audit and port, five world migrations, Release build/startup/monitor verification, and preserved 2026-12-18 tracking refresh docs |

### Commits by normalized source category (`origin/development..HEAD`)

| Source category | Commits | Notes |
| :--- | ---: | :--- |
| `TortoiseWoW` (original `1181dev`) | 307 | Explicit `Ported from TortoiseWoW ...` lines in Thorsten-authored port commits |
| `mserajnik` (`pre-hardfork`) | 22 | Explicit donor references in Thorsten-authored port commits (trains/professions, extractors, recurring events, missing spawns, etc.) + local 2026-12-17 adaptations (`6ed03a1f6`, `397cfd339`, `c828cabdd`) |
| `Shyalya` | 6 | Cited in port commit bodies: `ac7674d67`, `64245a9ae`, `cdecd00be`, `c359874a6` |
| `herzeleid1337` | 33 | 11 explicit herzeleid ports `a6717aaa9`–`055bcd9f5` + audit bookkeeping `a9d9584a6`, plus `170cc88e6`–`effab2b3d` (`1992010`/`a5b8d75` 10-commit delta); `85c0cd8b6` is a TortoiseWoW port citing issue #683 reported by herzeleid1337 |
| `Thorsten42` (port/integration series, no donor trailer; includes the 2 local TortoiseWoW checkout commits) | 108 | World dump, integration/series work, guide/ledgers, script conversions; authored by `Thorsten` |
| `Local` (Ildourol fork work + all documentation/bookkeeping commits, no donor trailer) | 106 | Stage A–D stabilization, module hooks, docs, preflight/C++14 fixes, DB fixes, Phase 4 #662 repair, and tracking updates |
| **Total** | **582** | Git authors: `Thorsten` 433, `Ildourol` 149 |

Other donor checkouts (`comfycraft-source-main`, `vmangos-ileboi-playerbots`, `tortoise-wow-T-imothy-playerbots`, `twow-playerbots-Shyalya`) do not appear in commit trailers for the 582-commit range; they are cited in change/plan docs for cross-core audit imports (for example `vmangos-ileboi-playerbots` fixes recorded on 2026-12-14 and `comfycraft-source-main` references in Stage C/audits). See [AUDITS.md](AUDITS.md) for provenance detail.

### Source repository index (observed 2026-12-19)

| Category (author) | Local checkout alias | Remote / branch | Observed HEAD | Role |
| :--- | :--- | :--- | :--- | :--- |
| `Ildourol` (target) | `core` | `github.com/Ildourol/core` — `main` | `effab2b3d` (2026-12-19) plus docs update | Active target |
| `vmangos` (upstream) | `vmangos-original-dev` | `github.com/vmangos/core` — `development` | `5793125fc` | Read-only upstream baseline |
| `TortoiseWoW` (original) | `tortoise-wow-original-dev` | `github.com/tortoise-wow/tortoise-wow` — `1181dev` | `a4972d9` | Read-only custom-content reference / port source |
| `herzeleid1337` | `herzeleid1337-twow-dev` | `github.com/herzeleid1337/tortoise-wow` — `dev` | `a5b8d75` (2026-12-19; prior audits `ac0eb11`, `a42a778`, `803a79f`, `fd7eec0`) | Donor fork |
| `mserajnik` | `mserajnik-twow-pre-hardfork` | `github.com/mserajnik/tortoise-wow` — `pre-hardfork` | `8c836ef` (2026-12-12; audited 2026-12-18; previous head `7b70b45`) | Donor fork |
| `Thorsten42` | `Thorsten42-tortoise-1181` | `github.com/Thorsten42/vmangos` — `tortoise-1181` | `0aa4fc07c` (2026-12-18; older snapshots `c2b2359b2`, `0a21cf37e`) | Donor series source |
| `comfycraft` | `comfycraft-source-main` | `github.com/aloofbit/comfycraft-source` — `main` | `a0889b3` | Cross-core audit donor |
| `T-imothy` | `tortoise-wow-T-imothy-playerbots` | `github.com/T-imothy/tortoise-wow` — `mantech-turtle` | `0fb4d7c3` | Cross-core/playerbots donor |
| `Shyalya` | `twow-playerbots-Shyalya` | `github.com/Shyalya/tortoise-wow` — `playerbots-integration-gh` | `deada5f3` | Cross-core/playerbots donor |
| `ileboi` / `ileboii` | `vmangos-ileboi-playerbots` | `github.com/ileboii/core` — `vmangos-ike3-playerbots` | `27fad4e80` | Cross-core/playerbots donor |

## Timeline (newest first)

### 2026-12-19 - Record local migration-index commit

- **Commit:** `3309be3d9` (`Add migration index V2 and human-readable catalogue tooling`, not pushed) on `main`; includes 7,132 files covering migration-index V2 tooling/tests/docs, human-readable catalogue addendum and generated catalogue, agents/skills, CI workflow, governance/tracking updates and acceptance report. No active SQL/runner/ledger/C++ source changed. MariaDB/CI runtime verification remains unexecuted.

### 2026-12-19 - Catalogue review remediation and final real-corpus verification (uncommitted)

- **Files:** `tools/migration_index/migration_index/documentation.py` (duplicate candidate row pages/anchors, link/fragment-anchor validation with single-pass anchor scan and file-level target cache, README path/escaping fixes); `tools/migration_index/migration_index/storage.py` (stale-safe rollback publish fallback); `tools/migration_index/migration_index/cli.py` (verification-state docs regeneration and stale_docs reporting hooks); `tools/migration_index/.gitignore`; unit/integration regression tests; regenerated `docs/database/migration-index/catalogue/**`; updated manual docs and new `docs/database/migration-index/acceptance-report.md`; tracking masters. No real active SQL, excluded historical directory, native runner, ledger or C++ source changed.
- **Outcome:** A16 independent acceptance review PASS WITH RESIDUAL RISKS (no Critical/High V2 defects); independent catalogue-addendum review initial FAIL findings all resolved and re-verified on the real corpus; acceptance report recorded.
- **Verification:** `docs generate` exit 0 in 1,129.8 s -> 6,951 owned files + manifest (6,952 files, 1,306,863,994 bytes; 1,294 migration reports, 11 category reports, 272 category operation pages, 5,234 migration section pages, 90 candidate pages, 41 supersession pages, 7 top-level reports, 0 transaction pages); `docs verify` exit 0 in 106.7 s (0 errors/warnings); `mi.py check` exit 0 in 48.88 s; full default suite 472 tests OK in 66.971 s (1 skipped slow opt-in test); `verify_docs.py` exit 0; `verify_all.py` 5/5 stages exit 0 in 145.4 s (49/49 docs-tool tests); `git diff --check` exit 0; no SQL/src changes. MariaDB runtime verification and GitHub Actions remain unexecuted (no local MariaDB/Docker); 60-min static-index timeout and 1.31 GB uncommitted catalogue tracking remain residual risks; 89,564 consolidation candidates all blocked/0 eligible, no real migration merged.

### 2026-12-19 - Human-readable migration catalogue addendum (uncommitted)

- **Files:** `tools/migration_index/migration_index/documentation.py`; `tools/migration_index/category_map.json`; CLI docs commands and build/apply/rollback/recovery/plan/verification hooks in `cli.py`; generated catalogue under `docs/database/migration-index/catalogue/**` (6,951 owned files + `generated_manifest.json`); manual `docs/database/migration-index/README.md`, `catalogue-runbook.md`, updated architecture/data-model/usage/maintenance/testing/security-performance/history/owner-runbook/agent-workflow/ADR docs; updated 11 agent roles and 16 skills (new `docs-maintenance`); README/INTERFACES; `.github/workflows/migration-index.yml`; new `tests/unit/test_documentation.py` and `tests/integration/test_documentation_workflow.py`; `verify_docs.py` link-line/target-cache optimization; tracking masters. No real active SQL, source, runner, ledger or excluded historical directory changed.
- **Outcome:** deterministic, owned, atomically published human-readable catalogue derived only from the canonical index, permanent ledger and state metadata, with per-migration reports/paginated sections, category mapping/reports, master catalogue, supersession/duplicate/conflict/consolidation audits, maintenance/rollback history and transaction pages; read-only `docs verify`; stale/ownership/corrupt-ledger guards; build/apply integration reporting stale docs honestly without rewriting history; manual guides preserved.
- **Verification:** `docs generate` exit 0 in 1,023.5 s -> 6,951 owned files + manifest (6,952 files, 1,236,559,199 bytes; 1,294 migration reports, 11 category reports, 272 category operation pages, 5,234 migration section pages, 90 candidate pages, 41 supersession pages, 7 top-level reports, 0 transaction pages); `docs verify` exit 0 in 51.9 s; default suite 468 tests OK in 114.152 s (1 slow opt-in test skipped); `verify_docs.py` exit 0 in 65.7 s; earlier V2 CLI rebuild matched all 12 canonical artifact hashes/sizes byte-for-byte and `mi.py check` exited 0; `git diff --check` exit 0; no SQL/src changes. Independent A16/catalogue reviews and final acceptance report pending; MariaDB and GitHub Actions not executed.

### 2026-12-19 - Migration index V2 implementation and real-corpus build (uncommitted)

- **Files:** `tools/migration_index/**` (implementation, schemas, config, agent roles, skills, tests, benchmark, README, `.gitignore`), `docs/database/migration-index/**` (architecture, data model, audit, native-runner, SQL dialect, usage, limitations, consolidation, editing, history/rollback, testing, maintenance, deployment safety, recovery/owner runbooks, security-performance, decisions, acceptance report pending), `.github/workflows/migration-index.yml`, and tracking updates in `docs/PLANS.md`, `docs/AUDITS.md`, `docs/CHANGELOG_HISTORY.md`. No real active migration SQL, excluded historical directory, runner, ledger, baseline or C++ source changed; work remains uncommitted.
- **Outcome:** implemented the V2 migration intelligence/consolidation/editing/history/rollback/verification system with standard-library Python 3.11+, deterministic canonical artifacts, optional derived SQLite cache, static evidence labels, fail-closed eligibility/owner-digest transaction guardrails, hash-chained maintenance history/recovery and disposable MariaDB verification harness. Fixed audit defects D1-D5 and path/tar/history hardening. Generated real-corpus artifacts are local/git-ignored: 1,294 active files / 61,706,075 bytes; 237,383 operations (225,786 effective, 0 unresolved); 140,131 findings; 81,527 overrides; 89,564 consolidation candidates; 699,373 dependencies; 981,569 lineage entries; 199,697 final assignments; 10.17 GB total artifacts including 5.91 GB optional SQLite.
- **Verification:** full real build completed in 791.6 s (profile stages: parse+refine ~100 s, dependencies 21.4 s, lineage 57.8 s, findings 19.2 s, audit 368.7 s); CLI build/check reported separately after rebuild; `mi.py check` exit 0 with 0 errors/warnings; SQLite `PRAGMA quick_check` ok and row counts match manifest; default unittest discovery 455 tests in 86.925 s OK (1 opt-in slow real-corpus build test skipped); `python -B docs/turtle-port/verify_docs.py` exit 0; `python -B docs/turtle-port/verify_all.py` 5/5 stages (49/49 docs-tool tests); `git diff --check` exit 0; `git status --porcelain -- sql/migrations sql/turtle` empty. MariaDB runtime verification and GitHub Actions were not executed locally (no MariaDB/client/Docker); no runtime/gameplay/DB execution claims. Full `benchmark.py` double rebuild and A16 independent acceptance review pending/completed separately.

### 2026-12-19 - Core agent governance and migration policy revision (uncommitted policy/documentation update)

- **Files:** `AGENTS.md`, `.claude/skills/port-tortoise/SKILL.md`, `.claude/skills/port-tortoise/references/audit-and-port-checklists.md`, `docs/turtle-port/verification.md`, `docs/turtle-port/verify_docs.py`, `docs/turtle-port/test_verify_docs.py`, `docs/database/migration-index/{agent-workflow,maintenance,testing,deployment-safety,owner-runbook}.md`, `tools/migration_index/README.md`, and the three master tracking files. Pre-existing uncommitted work was preserved and integrated.
- **Outcome:** Root policy now states instruction precedence, source authority, evidence/finding classes, parallel ownership and host-pair boundaries; distinguishes strict donor/upstream 1:1 provenance from logical local changes; conditions source fixups while allowing independent forward-only SQL corrections; restricts shared history rewrites and force-push; adds non-recursive tracking and durable SHA identity; records the native per-stream MariaDB runner and the Draft/Immutable/Unknown/Superseded migration lifecycle; preserves dump converter markers and index contract; adds verification/acceptance matrix and expands `verify_docs.py` link checks to skills, nested docs, agent roles and tool skills.
- **Verification:** `python -B docs/turtle-port/verify_docs.py` exit 0; `python -B -m unittest discover -s docs/turtle-port -p test_verify_docs.py` ran 11 tests OK; `git diff --check` exit 0; `python -B tools/migration_index/mi.py check` exit 1 (`stale_missing_manifest`, no build run); `git status --porcelain -- sql/migrations sql/turtle` empty. Read-only evidence only; no SQL/MariaDB, old migrations, persistent databases, builds, commits, history rewrites or remote changes. `sql/migrations/README` and `merge.sh`/`merge.bat` were audited but left untouched.

### 2026-12-19 - Herzeleid class mechanics, pet loot, quest progression, and Alah'Thalas delta (`1992010`, `a5b8d75`)

- **Donor:** pulled `herzeleid1337-twow-dev` `dev` from `ac0eb11` to `a5b8d75`; audited `19920102e37691840fdf4710a958d705fb1c37a4` (23 files) and `a5b8d759690c36d99796f5d5ae2f810ba3d8f1a8` (5 files) against core `4d71ae5e7`.
- **Commits:** `170cc88e6` attributes pet-kill loot to the player owner (`Creature.cpp`, `Unit.cpp`); `0642532d4` restores the High Elf Refugee and Shadowforge Cage escape/respawn (`20261219010000_world.sql`, `random_scripts_1.cpp`, `GameObjectAI.h`); `d7b7ffb98` stops Sap/Blind triggering weapon procs (`SpellEntry.cpp`); `7639f77e5` adds applied-aura effect tracking and Blackjack stealth/debuff fixes (`Spell.cpp/.h`, `Unit.cpp/.h`, `spell_rogue.cpp`); `e2ed0ff9e` syncs Arcane Missiles channel duration for Accelerated Arcana (`Spell.cpp`); `a562edf92` changes fallback gossip to `Greetings, $N.` (`GossipDef.cpp`, `QueryHandler.cpp`, `balor.cpp`, `northwind.cpp`); `64ef39600` restores quest 9259 Bloodsail reputation loss (`20261219010100_world.sql`); `e0dbd40a7` raises Naxxramas spawn 45843 to z 250 (`20261219010200_world.sql`, #522); `10b62183d` restores missing loot references and removes flattened groups (`20261219010300_world.sql`, #484); `effab2b3d` restores missing Taeldras Seastrider 62097 spawn (`20261219010400_world.sql`).
- **Covered/skipped:** Paladin Hands, Intimidating Shout, Arcane Rupture, donor `spell_affect` Accelerated Arcana SQL and 99 of 100 negative-reputation rows were already in core; 14 duplicate Alah'Thalas vendor rows already present from `20261212230900_world.sql` were skipped and only missing 62097 was inserted.
- **Verification:** `python -B docs/turtle-port/verify_all.py` passed 5/5 stages (47/47 tests); five migrations applied twice on disposable and live MariaDB with stable rows; live backup saved at `vmangos-test-builds/herzeleid-world-before-20261219.sql`; `build-server.bat` Release x64 exit 0; live test reached `World initialized.` in 110.0s (`SERVER STARTUP TIME: 1m47s`), monitor exit 0 with only the known unmanaged `RNDBOT541050` Server.log error, clean shutdown exit 0.

### 2026-12-18 - Post-push tracking refresh and donor re-check

- **Docs/ledger only:** recorded the committed Phase 4 tracking update `4d71ae5e7` in the complete fork ledger (571 commits in `origin/development..HEAD`), refreshed observed HEAD/`origin/main`/author counts and source-index donor HEADs (`Thorsten42` at audited `0aa4fc07c`; other donor checkouts unchanged), and confirmed GitHub still lists all 95 TortoiseWoW issues open upstream while the fork classification remains 59 resolved, 16 end-stage decisions, and 20 tracker/meta or out-of-scope.
- **Verification:** documentation-only validation (`python -B docs/turtle-port/verify_docs.py`, `git diff --check`); no source, SQL, config, or build changes.

### 2026-12-18 - Phase 4 GitHub-issue batch (#662 double-encoded text repair)

- **Commit:** `cc84046b6` - `World: repair double-encoded non-English texts (#662)` (`sql/migrations/20261218170500_world.sql`, `-- turtle-dump: on top`): 837 UPDATE statements across 11 tables / 22 columns repairing 791 double-encoded rows (785 text rows across 8 tables + 6 comment rows across 3 tables); `mangos_string` 1177 hand-written to `Aucun modèle de créature trouvé!`; `locales_broadcast_text` untouched (5 E-acute+NBSP false positives).
- **Already resolved before this batch (no commit):** #460 warning check disabled in `ObjectMgr.cpp` (`79c1e87b3`, lines 4145-4153); #508 pool 43525/dead movement rows absent from the 11 December 2026 dump with restored guids 8880/8988/9001/9296 kept; #511 all 19 `creature_template` `loot_id` values already 0.
- **Verification:** `verify_compat.py` passed; local MariaDB applied the migration twice with stable rows; `phase5-verify-utf8.py` confirms 0 remaining double-encoded hits outside excluded `locales_broadcast_text`; repack `build-server.bat` exit 0 with 0 errors (34 warnings); monitored 1,180-bot run ready in 102.1s, medians turn lateness 845 ms / `coreMs` 34 ms / 789 us per turn, exit 0, no crash; `DBErrors.log` only pre-existing runtime lines (spell 14094 rank note, vendor entry 91292 empty item list, EventAI CONDITION 57011 type 9 with pet target). Due-turn load was higher than the prior run (670-843 vs 306-680 due turns); the text-only SQL change adds no bot loop, lock, polling, or memory overhead.
- **Issue counts:** 59 resolved / 16 end-stage decision-required / 20 tracker/meta or out-of-scope (95 total).

### 2026-12-18 - Phase 3 remaining fixes (Frosty, Moonfeather, Totemic Recall cleanup)

- **Commits:** `caf2adebf` - `World: spawn Frosty in five capital cities for Winter Veil (#688)` (`sql/migrations/20261218170200_world.sql`: five verified city spawns and event-2 links; Darnassus/Undercity held); `14bb76fac` - `World: add Moonfeather's missing Farstride spawn (#572)` (`sql/migrations/20261218170300_world.sql`: published marker `(3747.144,-1821.710,7.251)`; donor spawn kept); `a84fffbaf` - `World: remove stray Totemic Recall lessons from non-shaman trainers` (`sql/migrations/20261218170400_world.sql`: removes 26 non-shaman `47340` rows, keeps 12 shaman rows).
- **Verification:** `verify_compat.py` passed; three migrations applied twice on local `mangos` MariaDB with stable rows and pre-image dumped to `vmangos-test-builds/phase4-preimage-tables.sql`; repack `build-server.bat` compiled/linked/deployed Release x64 with 0 errors (`phase4-repack-build.log`); monitored server ready in 123.1s, 1,108 bots, 5 high-population BOTPERF samples (medians turn-late 480 ms, `coreMs` 31 ms, `usPerTurn` 588 us - no slowdown vs prior 1,000+ baselines), graceful exit 0, no crash dump or Application Error event. `DBErrors.log` only known spell 14094 rank-chain note; non-fatal runtime lines were existing categories. In-game visual probes pending; held decisions documented in AUDITS/PLANS.



### 2026-12-18 - Phase 3 content fixes and Hinterlands shutdown crash

- **Commits:** `fbf7acf18` restores the separate `Script` allocation for `go_lards_picnic_basket` in `hinterlands.cpp`, fixing the duplicate owning pointer that caused heap corruption (`0xc0000374`) in `ScriptMgr::~ScriptMgr` on shutdown. `479ddca9f` adds `20261218130000_world.sql` (#681, The Final Cut casts Artisan Gemologist 57550 while keeping Gemology 57551 displayed); `3dac0028b` adds `20261218130100_world.sql` (#620, Cho'Rush priest/shaman/mage equipment templates 12070-12072); `072b6dde1` adds `20261218130200_world.sql` (#554/#579, Ironband spawn rows 8876/8990). `25ec4e90a` limits `darkshore.cpp` beached-sea item creation to the three original quests (#547); `475da9f53` adds Shadowforge Cage cast/credit in `random_scripts_1.cpp` (#556).
- **Verification:** Release rebuild passed; fixed run reached `World initialized.` in 1m36s with 1,128 bots and exited 0 after console shutdown with no new heap-corruption dump (`vmangos-test-builds/shutdown-fix-build.log`, `shutdown-fixed-world.log`). All three migrations applied twice with expected rows. `python -B docs/turtle-port/verify_all.py` passed 5/5 stages (47/47 tests) before commit. In-game content probes (#547/#554/#556/#579/#620/#681) and a matched bot performance baseline remain pending.

### 2026-12-18 - Herzeleid trainer, gossip, and Stormwind patrol SQL ports

- **Donor:** `herzeleid1337-twow-dev` `ac0eb1147c101c134ed5c79b23bda93344ae0ece` (parent `a42a778`), nine world SQL files. Five DeepSeek workers audited conflicts, current-core presence, values, and online evidence; accepted changes were split into eight new on-top migrations and commits:
  - `91041f80c` - correct Pyroblast rank 6 (`13015` 14000 -> 1400, including `1459 Naela Trance`) and Mortal Strike rank 2 (`21555` 200 -> 2000) trainer costs (`sql/migrations/20261218130300_world.sql`).
  - `aa27d266f` - restore 52 trainer rows for Grizzie (`80104`), Mayten (`80105`), Amri (`80107`), Wizette (`80108`) (`20261218130400_world.sql`).
  - `579331349` - restore 23 trainer rows for Raemoran (`80243`), Andalideth (`80244`), Merisa (`80246`), Loriel (`80248`) (`20261218130500_world.sql`).
  - `796d8f419` - restore 474 class-trainer rows across 41 trainers, plus 7 audited gap rows (Searing Shot `52641`/`52643`/`52645` on `377`/`1226`; Shackle Undead `10956` on `63099`); exclude anomalous warrior `47340` (`20261218130600_world.sql`).
  - `1726c6cca` - restore Maris Granger default gossip `(9020,1208)` (`20261218130700_world.sql`).
  - `48459e6f8` - restore Shylamiir/Borgus broadcast and npc text (`550201`/`723201`), conditions `19201`-`19204`, and six gossip rows for Lawrence Schneider, Arnold Leland, Shylamiir, and Borgus Steelhand (`20261218130800_world.sql`).
  - `19dd4ceb0` - replace Stormwind City Guard `79857` 12-point patrol with 4-point out-and-back route (`20261218130900_world.sql`).
  - `abc7aafea` - replace Stormwind City Guard `79859` 12-point patrol with 4-point out-and-back route (`20261218131000_world.sql`).
- **Skipped/decisions:** donor `20261217121300` collided with applied core migration ID `20261217121300` and conflicted on 2,120 rogue-price rows against core `20261217101600` (raw Turtle SQL has 90% values; core intentionally uses full prices; online evidence supports core for Stealth/Parry/Dual Wield) - deferred. Donor `20261217121400` Gennia Faerie Fire (`3064/47329` 6000/30 -> 5000/28) skipped to retain core `20261217101200` consistent across all 16 providers. Kept new text IDs `550201`/`723201` wording verified by Wowpedia.
- **Verification:** `python -B docs/turtle-port/verify_all.py` passed all 5 stages (47/47 tests); eight migrations applied twice cleanly on an isolated copy of the live world DB with stable counts (ledger 1237 -> 1245, trainer +556, gossip_menu 30 -> 37, conditions 0 -> 4, movement 24 -> 8). Backup saved to `vmangos-test-builds/herzeleid-world-before-20261218-15.sql` before applying the same migrations to the live world DB. `build-server.bat` Release x64 build/deploy exited 0; live test reached `World initialized.` in 1m43s with 1,141 bots; `monitor-world-logs.ps1 -TailLines 500 -SampleResources` exited 0 with only two known non-fatal Server.log errors (`RNDBOT541050` unmanaged account, orphan `item_loot` GUID `20197`; DBErrors had pre-existing Spell 14094/Creature 2596321 notes); console shutdown exited 0 with no new crash. Docs-only commits are excluded from this test record.

### 2026-12-18 — Phase 2 fixes (`#529`/`#534`, `#597`, `#82`, `#374`)

- **Core commits:** `4a9bc84be` (`CMake: sanitize legacy -DPREFIX before project() to fix compiler detection (#529, #534)`), `78008db61` (`Scripts: support map-wide SCRIPT_COMMAND_TALK via DoOrSimulateScriptTextForMap (#597)`), `c02756c1c` (`World: restore OfferRewardText and RequestItemsText from TurtleWoW f2f3ee75e (#82)`), `e9a5c2a25` (`Mage: scale Accelerated Arcana cooldowns with cast-speed modifiers (#374)`).
- **Also verified in Phase 2:** `#532` already fixed (`edc76518e`); `#675`/`#676` already source-fixed (`3dbfb58e0`/`556f3b9c7`/`f01223c88`, awaiting `vmaps`/`mmaps` rebuild).
- **Verification:** `20261218122000_world.sql` & `20261218122100_world.sql` applied 2x cleanly on MariaDB; repack `build-server.bat` compiled/deployed cleanly (`build_exit=0`); server ran ~10m with **1,164 live TortoiseBots** (`coreMs=36–53 ms`, zero crashes, `DBErrors.log` clean); all DeepSeek audits passed.

### 2026-12-18 — SQL logs idempotency, dump build guards, and repack verification

- **Commits:** `56849286f` — `SQL: make logs.sql schema idempotent without DROP TABLE` (`sql/logs.sql`); `21c86eaeb` — `World dump: allow main branch and pin input SHA-256s in build_dump.sh` (`sql/turtle/tools/build_dump.sh`, `sql/turtle/README.md`, `docs/turtle-port/verification.md`).
- **Repack build:** `build-server.bat` Release x64 configure/build/deploy succeeded (`vmangos-test-builds/phase2-repack-build2.log`, `[SUCCESS]`, 0 compile/link errors; 287 warnings); deployed `mangosd.exe` (`34,347,008` bytes, 12:50:49) and `realmd.exe` (`397,824` bytes, 12:50:53) to `Server\bin`; embedded revision `11af966af14bff234020 / 2026-12-18 12:38:12` (later two commits are SQL/docs/tooling only).
- **SQL import/state:** all core migrations current — world `mangos` 1234, characters 22, realmd/logon 11, logs 7, 0 missing. Startup applied `mod-twow-item-level-scaling` world SQL `001`–`003` via `[ModuleSQL]`, recorded in world `module_migrations`.
- **Startup/runtime monitoring:** `mangosd.exe` reached `World initialized. SERVER STARTUP TIME: 2 minutes 26 seconds` at 12:53:42 and stayed alive past 5 minutes with bots active; no crash dump or Windows Application Error event (old ISS-001 not reproduced). Observed non-fatal items: known TortoiseBots unmanaged account `RNDBOT541050`; `DBErrors.log` `Spell 14094 ... not first rank (14076)` note; runtime `EscortAI attempt to Start while in combat.` and `Player Hanaa ... attempted to regenerate Item ...` lines.

### 2026-12-18 — Restore core SQL migration auto-update and import Thorsten42 delta

- **Commits:** `087f8a483` — restore `Database.AutoUpdate.Migrations.Enabled` and `Database.AutoUpdate.MigrationsDir` in `Database.{h,cpp}`, `Master.cpp` and `mangosd.conf.dist.in` (defaults `0` and `""`); `65984f57b` — port `TortoiseWoW: Hands do not replace the paladin's Blessing` from Thorsten42 `2ad87e152` (`SpellDefines.h`, `SpellEntry.cpp`, `SpellEntry.h`, authored by Thorsten); `11af966af` — add `-- turtle-dump: on top` markers to `20261214185037_world.sql` and `20261216142401_world.sql`.
- **Thorsten42 force-push audit:** `0aa4fc07c` vs the previously imported tip changes 11 files. Four new SQL migrations (`20261214185037`, `20261216140552`, `20261216141831`, `20261216142401`) were already byte-identical in core via `4cfaf0605`; `20261218110000` is covered by `20261217101100_world.sql` (`ce4d5ada1`); the in-place `20261204135142_world.sql` edit was skipped in favour of `20261216142401`. The Hands fix (`2ad87e152`) was the only missing functional code; README build 7272/5875 note added.
- **Docs:** recorded in `README.md`, `docs/AUDITS.md`, `docs/PLANS.md`, and `docs/CHANGELOG_HISTORY.md`; detailed findings in [AUDITS.md](AUDITS.md).
- **Verification:** per maintainer instruction, no compile, link, SQL execution, or test run was performed; static diff/whitespace check only. Build and runtime verification pending.

### 2026-12-18 — Recover Naxxramas T3 disenchant templates 50/51/52 (`#208` / C10)

- **Commit:** `45ad80b90`, adapted from `herzeleid1337` `5fb00e637` + Turtle WoW 1.17.2 Final Itemization Changelog.
- **Changed:** `sql/migrations/20261218101500_world.sql` (`-- turtle-dump: on top`).
- **Verification:** DeepSeek static audit passed (`ObjectMgr.cpp`, `LootMgr.cpp`, `cleanup.py`, `5fb00e637` 27-item match); no tests/builds run per instruction; DB apply/in-game probe pending.

### 2026-12-18 — Phase 1 critical fixes (`#485`, `#541`, `#339`, `#497`, `#646`, `#373`) & `#538` barbershop

- **Core commits:** `063eddb2a` (`#485`), `9b86e074a` (`#541`), `0b884e127` & `71f46b98e` (`#339`), `4990ce953` (`#497`), `5c5ad4775` & `94ea71b25` & `56cfe1140` (`#646`), `cc67b5617` (`#373`).
- **Companion commits:** `TortoiseBots-extended` (`00d99af2b`, `f98fa47da`, `61e6256ba`) and `mod-twow-barbershop` (`c902ad9`).
- **Verification:** `20261218090000_characters.sql` applied twice cleanly on MariaDB (121 InnoDB tables); repack `build-server.bat` compiled/deployed `mangosd.exe`/`realmd.exe` cleanly; server booted (`2m35s`) and ran ~13.5m with 1,058 active TortoiseBots (`coreMs=21–38 ms`, zero crashes, `DBErrors.log` clean); 4 DeepSeek post-implementation audits passed.

### 2026-12-18 — Phase 0 open-issue verification and fixes

- **Commits:** `d896ff7c2` (`Transmog: keep a replica another item still references`, TortoiseWoW #605 local core fix), `d72361bbf` (`Rogue: restore Blackjack Rank 2 proc event (14094)`, TortoiseWoW #604 restored from TortoiseWoW `20260504214035_world.sql`), `40542f919` (`Touch of Zanzil: complete remaining quest translations`, TortoiseWoW #686), and planning docs `0486122c6`.
- **Changed:** `src/game/ObjectMgr.{h,cpp}`, `src/game/Objects/Item.cpp`, `src/game/TransmogMgr.cpp`; `sql/migrations/20261217130000_world.sql`, `sql/migrations/20261217130100_world.sql`.
- **Phase 0 verification:** all 36 candidates checked against HEAD/source/migrations/dump and disposable DB. 32 candidates have no new source gap; #208 remains partial (C10 disenchant loot rows 50/51/52 absent for 27 Desecrated class-4 items), #609 source fixed but deployed vmaps/mmaps predate the extractor fix, #538 core fixed but duplicate `mod-twow-barbershop` addon hook remains.
- **Verification:** Repack `build-server.bat` (Release x64, static modules, TortoiseBots static, legacy bots off) compiled/linked with 0 errors and deployed `mangosd.exe`/`realmd.exe` to `Server\bin`; log `C:\Users\Admin\AntigravityProfiles\Projects Twow\vmangos-test-builds\phase0-repack-build.log`. Disposable MariaDB port 33471 applied `20261217130000_world.sql` (row 14094: SchoolMask 0, family 8, masks 128/128/128, build 0/5875) and `20261217130100_world.sql` twice with one migration registration each and verified translations. `python -B docs/turtle-port/verify_compat.py` passed; `verify_all.py` run at completion. In-game probes remain pending.

### 2026-12-17 — Restore Herzeleid world spawns and missing trainer lessons

- **Commit:** `4cbd931c1`, adapted from herzeleid1337 `a42a778`.
- **Changed:** `sql/migrations/20261217121300_world.sql`.
- **Verification:** Disposable fresh and upgraded MariaDB replay, repeat application, and spawn collision checks passed. Release repack compile/link passed. Startup and gameplay validation pending.

### 2026-12-17 — TortoiseWoW open-issue evidence dossiers, triage audit, and remediation plan (documentation only)

- **Source:** `tortoise-wow/tortoise-wow` GitHub issue snapshot (471 issues: 95 open / 376 closed; 508 comments) plus read-only local DB/forum/`core` evidence and 5 read-only DeepSeek triage workers.
- **Changed (docs/tracking only, no `core` commit):** added 471 per-issue dossiers + index/priority queue under `tortoise-wow-original-dev/issues` (from the companion evidence-collection task); updated `docs/PLANS.md` (new `Open TortoiseWoW GitHub issue remediation` plan row and prioritized timeline plan), `docs/AUDITS.md` (new audit tracker row, detailed section, and timeline entry), and this history entry. No source, SQL, config, or build output changed in `core`.
- **Plan summary:** 95 open issues classified into Phase 0 verify/close candidates, Phase 1 crash/data-loss/startup-build blockers, Phase 2 core/data blockers + high-impact gameplay, Phase 3 bounded content, and Phase 4 tooling/polish/client/meta/needs-info; route buckets and focus order recorded in PLANS.md and `issues/OPEN_ISSUES.md`.
- **Verification:** documentation-only validation (`python -B docs/turtle-port/verify_docs.py`, `git diff --check`); no compile/link/SQL/startup/in-game claims are made for the triage/plan itself.

### 2026-12-17 — Backfill tracking criticality

- Local documentation update. Backfilled provisional Criticality ratings in PLANS.md and AUDITS.md and documented rating maintenance in AGENTS.md. Verified ratings through the Master Changelog sync.

### 2026-12-17 — Add `Criticality` column to `AUDITS.md` and `verify_docs.py`
- **Source:** local tracking alignment; authored by `Ildourol`.
- **`bb898cc89`** — `docs: add Criticality column to AUDITS.md tables`.
- **`b779de5ea`** — `tools: expect Criticality column in verify_docs.py` (`verify_docs.py`, `test_verify_docs.py`).
- **Verification:** `python -B docs/turtle-port/verify_all.py` passed 5/5 stages (`git diff --check`, 47/47 unit tests, `check_world_snapshot.py`, `verify_docs.py`, `verify_compat.py`).

### 2026-12-17 — C++14 fix, local `verify_compat.py`/checklists, repack build, and CI cleanup
- **Source:** local maintenance + Archive workflow refinement; authored by `Ildourol`.
- **`51763d79c`** — Use C++14 `std::min`/`std::max` in `GetEarthenBulwarkAbsorbPct` (`src/scripts/spells/spell_shaman.cpp`, replacing C++17 `std::clamp`).
- **`fc721d46c`** — docs: add `verify_docs`/`verify_all` preflight and record Herzeleid audit & ports (`AGENTS.md`, `AUDITS.md`, `PLANS.md`, `CHANGELOG_HISTORY.md`, `docs/turtle-port/{verification.md, verify_docs.py, test_verify_docs.py, verify_all.py}`).
- **`1b0283f0d`** — `ci: remove upstream ci-build.yaml that fails on Turtle 1.18.1 pushes`.
- **`a7cada272`** — `tools: add local verify_compat.py and audit-and-port-checklists.md`.
- **`c87c99e51`** — `docs: enforce strict 1:1 commit-by-commit rule in AGENTS.md`.
- **Verification:** `build-eluna-excluded` Release `mangosd.exe` compiled and linked with 0 errors; `Turtle wow server vmangos\build-server.bat` (`build-tortoisebots`, `TortoiseBots` `d6a15c5dd` + 16 active `mod-*` static modules) compiled and deployed `mangosd.exe` and `realmd.exe` with 0 errors; `python -B docs/turtle-port/verify_all.py` passed 5/5 stages (`git diff --check`, 47/47 unit tests, `check_world_snapshot.py`, `verify_docs.py`, `verify_compat.py`). Live MariaDB migration execution and in-game probes remain pending.

### 2026-12-17 — Herzeleid Shaman/Warrior set bonuses & Echoed Thunder tick fix
- **Source:** `herzeleid1337-twow-dev` at `803a79f` (donor commits `a7646cb`, `8219e2a`, `803a79f`); authored by `Ildourol`.
- **`dc754304d`** — Fix Shaman raid and PvP set bonuses (`20261217120000`–`120200_world.sql`; adapted to core VMaNGOS APIs, optional/nullopt, and `spell_template.effectItemType1` migrations).
- **`42c470be6`** — Apply Echoed Thunder damage in the same server tick (`AfterHitActions`/`OnProcWithAfterHit`; adapted to core's `ProcSystemArguments` immediate-proc handling).
- **`055bcd9f5`** — Fix Warrior raid and AQ20 set bonuses (`20261217120300`–`120400_world.sql`; adapted to `SpellModifier::IsAffectedOnSpell`, C++14 syntax, optional/nullopt).
- **Verification:** docs/tracking update; `git diff --check -- docs/` clean. Compile/link and SQL runtime checks for these commits are recorded separately once observed.

### 2026-12-17 — Tracking revamp baseline (documentation only)
- **Source:** local documentation work; read-only DeepSeek baseline audits of core source, SQL, Git/ledgers, TortoiseBots, donor checkouts, and Twow-Master-Changelog.
- **Changed:** recreated `docs/PLANS.md`, `docs/CHANGELOG_HISTORY.md`, and added `docs/AUDITS.md`; deleted old `docs/turtle-port` tracking docs and TSV ledgers (`README.md`, `maintenance-roadmap.md`, `reference-audit.md`, `tortoise_fixes.md`, `herzeleid_commits.tsv`, `tortoise_commits.tsv`, `turtle_hunks.tsv`); preserved helper scripts and `verification.md`; recorded all 497 fork commits and baseline scan findings; updated `AGENTS.md`, `README.md`, `.claude/skills/port-tortoise/SKILL.md`, `modules/README.md`, `sql/turtle/README.md`. No component source, SQL, config, or build outputs changed by this docs work.

### 2026-12-17 — Herzeleid donor audit and ports
- **Source:** `herzeleid1337-twow-dev` (`fd7eec0` audit baseline; current donor HEAD `8219e2a`); authored by `Ildourol`.
- **`a6717aaa9`** — Reject vendor sales that would discard gold at the balance cap (donor `175e6e2`).
- **`82b803fab`** — Handle an offline mail query that cannot be queued (donor `fd6f229`).
- **`528b51619`** — Match Goblin starting area exploration XP to other starting areas (donor `90ab416`; world migration `20261217100000_world.sql`, `on top`).
- **`b5898487e`** — Handle vendor inventory requests that arrive after moving away (donor `7bec3a3`).
- **`a833b7dfb`** — Treat assigning the current group leader as a no-op (donor `87b5aed`).
- **`2c9a8bd8b`** — Guard waypoint resets and invalid-auction item returns (donor `c1890fb`).
- **`d3e9aa831`** — Clarify Touch of Zanzil, keep Rift Tear tradeable, and reopen the Reserve Gate (donor `ab1e407`; migration `20261217100100_world.sql`).
- **`dd31fb562`** — Restore Withered Cross, Zalsu the Wanderer, and Syndicate vendor stock (donor `fd7eec0`; migration `20261217100200_world.sql`).
- **`a9d9584a6`** — Record the Herzeleid donor audit and port dispositions (docs/ledger bookkeeping; ledger later archived into [AUDITS.md](AUDITS.md) during revamp).
- **Verification (recorded in prior history):** 49 pending world migrations applied to the shipped snapshot in disposable MariaDB; three new migrations reapplied cleanly; isolated core-only and static TortoiseBots Release builds linked and reached world initialization with empty DB error logs using on-demand terrain loading; 11 port contract tests passed; world snapshot checker accepted migration registration. Gameplay/runtime probes for new content remain unverified.

### 2026-12-17 — Focused pre-hardfork ports, extractor fixes, module hooks (local-only batch)
- **Source:** `mserajnik` pre-hardfork + local module hooks; 27 commits after `a9d9584a6` (all local on `main`, 28 total ahead of `origin/main`):
  - **`f2ea736c3`** — Port class trainer flags and original spell lists (`20261217101000_world.sql`, adapted from mserajnik `1983056`).
  - **`ce4d5ada1`** — Restore missing trainer and stable master services (`20261217101100_world.sql`, adapted from mserajnik `46aecdc`).
  - **`3055a5bd8`** — Correct trainer spell levels from the donor (`20261217101200_world.sql`, `20261217101500_world.sql`, adapted from mserajnik `bab2dcc`).
  - **`d717ca973`** — Correct trainer costs and Grizzie Plate Mail (`20261217101300_world.sql`, `20261217101600_world.sql`, adapted from mserajnik `2ffa85a`).
  - **`1f87afc8a`** — Add Horde barbershop chairs and mirrors (`20261217101400_world.sql`, adapted from mserajnik `0ebeb9f`).
  - **`03abbfa29`** — Restore the Tonk pet after control ends.
  - **`84b33ed9c`** — Fix vmap extractor archive failure reporting.
  - **`ceb454d75`** — Read `.mdl` gameobject displays in the vmap extractor.
  - **`6a845c60d`** — Emit drawn WMO doodad sets in the vmap extractor (`Doodad::ExtractSet`: set 0 plus placement selected set, set 0 fallback; mserajnik vmap work).
  - **`271986251`** — Publish transmog templates only after the insert succeeds (transmog donor side branch `bc91cd7`).
  - **`a0a4af85e`** — Notify channel modules only for delivered messages (retain trusted server broadcasts and sender-only echo).
  - **`d38fb459c`** — Build revision header in the configured build directory.
  - **`b8241bf3f`** — Handle character-screen idle timer rollover.
  - **`6d360be97`** — Report malformed module configuration lines with file and line.
  - **`1c36cb65a`** — Allow module map scripts to supply instance data (`AllMapScript::GetInstanceData`).
  - **`22319297b`** — Add cancellable module chat hook with world-thread routing (`PlayerScript::CanSendChatMessage`).
  - **`0d2b7e776`** — Route weather changes to map module scripts (`AllMapScript::OnWeatherChange`).
  - **`a729c82bc`** — Fire the gameobject spawn event once per spawn.
  - **`36cc881e0`** — Record pre-hardfork ports, extractor fixes, and module hooks in plans and changelog (docs only).
- **Concurrent commits landed during the revamp (2026-12-17, authored by `Ildourol`):** `6ed03a1f6` restored Duln Ashtotem stable-master service (`sql/migrations/20261217101700_world.sql`, adapted from mserajnik `46aecdc`, `-- turtle-dump: on top`); `397cfd339` dispatched first-login scripts after login scripts (adapted from mserajnik `3085cf8`); `c828cabdd` fired battleground module start/end hooks at match start and end (adapted from mserajnik `ab277c7`); `f94991960` recorded Duln stable service and Eluna hook timing in docs.
- **Verification:** No build/SQL/runtime verification was run for this documentation revamp. Prior docs recorded pre-hardfork runtime validation as pending on disposable schema/probes.

### 2026-12-16 — Stage 1 database reliability, world DB fixes, DB pet save, guild-bank/migration handling
- **`5ed965a4c`** — docs: record Stage 1 database reliability fixes in PLANS and CHANGELOG_HISTORY.
- **Stage 1 fix commits** (`fda856476` and related in `DatabaseMysql.cpp`, `SqlOperations.cpp`, `Database.cpp`, `SqlDelayThread`, `Player.cpp`): connection recovery/null-handle guards, transaction `BEGIN`/commit result handling, worker shutdown drain, `Player::_SaveSpells/_SaveQuestStatus/_SaveSkills` switched to `REPLACE INTO`, `Pet::SavePetToDB` serialized on owner's DB worker and `REPLACE INTO character_pet` (`fda856476`). Prior docs recorded `git diff --check` and out-of-tree Release build in `vmangos-test-builds/build-tortoisebots` succeeded.
- **`b8e69b167`** — World DB fixes migration `20261216165000_world.sql` (`on top`): vendor flags/lists, Dorius Stonetender movement, orphaned quest 6641 script cleanup.
- **`f4751ab42`** — EventAI healing targets and invalid script 478903 cleanup (`20261216171500_world.sql`, `on top`).
- **`3ce01bae8`** — World script fixes/validation (`20261216203500`, `20261216231000`): Seer Wiserunner condition order, Mazthoril rune faction, EventAI cast target flags; prior docs recorded staging MariaDB apply/rerun, Turtle data contract tests, snapshot check and Release build passed; in-game teleport/dialogue/combat verification remains open.
- **`778963b2e`** — Guild-bank audit log persistence + module migration ledger failure reporting (M2/M3).
- Other local 2026-12-16 commits include Stage B fixes (`86fa00712`, `a59cdcf8c`), pet save, and docs updates.

### 2026-12-15 — Stage B/C fixes, MapContinent deadlock, multithreading hardening
- **`eb6cd94c4`** — Guard null `m_continentThreads`, SpellMgr/npcs_special fixes, world migration `20261215110000_world.sql`.
- **`5a4e0c8ab`** — Prevent MapContinent ThreadPool barrier deadlock when maps exceed thread count (`HasDedicatedContinentThreads`).
- **Stage B/C implementation commits** (`86fa00712`, `a59cdcf8c`, `40f9fa24d`, etc.): module hook wiring, ScriptRegistry fixes, atomic concurrency flags, AuthSocket UAF, chat command table mutex, channeled aura guards, Brainwashing/Blood Ring fixes, 6-bit quest counter saturation/batching and redirected-stdin CLI shutdown.
- **Verification (from prior docs):** prior docs record builds/deployments and tests for some 2026-12-15 fixes; no new build was run during the 2026-12-17 docs revamp.

### 2026-12-14 — Multithreading, 1:1 `tortoise-1181` replay, Eluna hooks, cross-core imports
- **Source:** `vmangos-Thorsten42-tortoise-1181`, `vmangos-ileboi-playerbots`, `comfycraft-source-main` (references), local `Ildourol`.
- **145 missing commits** replayed 1:1 from `vmangos-Thorsten42-tortoise-1181` onto `d0b19874b` through `28b44628b` (world dump/quest reconciliation, Turtle 1.18.1 systems, world-thread BG queue mutations).
- **`d0b19874b`** — Multithreading safety, `MapUpdate.Continents.MaxThreads`, continent bounds; **`40f9fa24d`** — folded `tortoise-1181` sync/build guards; **`e8898ea9d`** — thin `ScriptMgr` module hooks for Eluna; **`a0a9a423e`** — one-feature-per-commit rule in AGENTS.
- **Cross-core imports recorded in history:** `vmangos-ileboi-playerbots` fixes (`e817d8da3`, `1819fbcd8`, `610ba39b5`, `15c7099be`, `e97c58998`, `508ddf1bb`, `b81cfd7e2`, `bfbd5a339`, `c608f3cdf`, `767a3859d`, `0188258b1`, `21c0ed1da`, `d3ecbd851`, etc.), legacy `BUILD_PLAYERBOTS` default OFF/conflict guard, Batch 2 concurrency corrections (`b57c0e881`, `b9212b6264`, etc.).

### 2026-12-06 to 2026-12-14 — Initial fork port series
- **Source:** `Thorsten42` port series (432 commits) built on VMaNGOS base `5793125fc`, porting TortoiseWoW 1.18.1 onto VMaNGOS `development`: guide/port skill/ledgers (`dcbb4eaa2`), client/login, races, auras, spell scripts, spell/talent rules, quests/world rules, Turtle systems (titles, challenges, hardcore, transmog, shop, guild bank, group finder, battlegrounds), instance/zone scripts, module system, and world dump/migrations. See the complete ledger below for every commit.

## Complete fork commit ledger (`origin/development..HEAD`)

| Date | Commit | Source category | Subject |
| :--- | :--- | :--- | :--- |
| 2026-12-11 | `dcbb4eaa2` | Thorsten42 | TortoiseWoW 1.18.1 on VMaNGOS: guide, port skill and ledgers |
| 2026-12-11 | `336c1c570` | Thorsten42 | TortoiseWoW's world database: dump, converter and held-back data |
| 2026-12-06 | `a3180a2d0` | Thorsten42 | Suzi Test Object 1: drop the linked trap that is not a trap |
| 2026-12-07 | `1e6de4806` | Thorsten42 | Extractors: read TortoiseWoW's Noggit-edited map files |
| 2026-12-07 | `c66070f0b` | TortoiseWoW | Extractors: TortoiseWoW's patch archives and shallow coast tiles |
| 2026-12-07 | `55ff2cdeb` | TortoiseWoW | Karazhan Crypt: off-mesh links for the flooded shaft (map 800) |
| 2026-12-07 | `af6db4e82` | Thorsten42 | realmd: accept TortoiseWoW 1.18.1 (build 7272) with the 1.12.1 protocol |
| 2026-12-07 | `4a28f0d63` | TortoiseWoW | Addons: answer Tortoise's signed addons with Tortoise's public key |
| 2026-12-07 | `810838e85` | TortoiseWoW | Races: Goblin (9) and High Elf (10) are playable |
| 2026-12-07 | `a4b3d34e1` | TortoiseWoW | Goblin and High Elf start data |
| 2026-12-07 | `da7b1f446` | TortoiseWoW | Goblin and High Elf player models |
| 2026-12-07 | `b6c626005` | Thorsten42 | Realm list: list the realm for TortoiseWoW's login build |
| 2026-12-07 | `8f6f3a5e2` | TortoiseWoW | Goblin and High Elf intro cinematic camera paths |
| 2026-12-07 | `b8f26b862` | Thorsten42 | Factions of the Goblin and High Elf races |
| 2026-12-07 | `188148d6a` | TortoiseWoW | Items: TortoiseWoW's item subclasses |
| 2026-12-07 | `7245a2a7b` | TortoiseWoW | Read TortoiseWoW's challenge mask in CMSG_CHAR_CREATE |
| 2026-12-07 | `7516899aa` | Thorsten42 | Auras: proc handler for SPELL_AURA_AURA_SPELL (192) |
| 2026-12-07 | `308ad7543` | TortoiseWoW | Auras: TortoiseWoW's aura numbers 193 to 226 |
| 2026-12-07 | `09d331e4f` | TortoiseWoW | Auras: TortoiseWoW's damage taken modifiers (194, 197, 198) |
| 2026-12-07 | `29c0dd3b7` | TortoiseWoW | Auras: TortoiseWoW's honor gain modifier (195) |
| 2026-12-07 | `3e8582636` | TortoiseWoW | Auras: TortoiseWoW's healing power from armor (199) |
| 2026-12-07 | `6c9f071e1` | TortoiseWoW | Auras: TortoiseWoW's Spirit Link (193) |
| 2026-12-07 | `3c7a85462` | TortoiseWoW | Auras: TortoiseWoW's mechanic duration modifier (209) |
| 2026-12-07 | `cabd2516b` | TortoiseWoW | Auras: TortoiseWoW's chance to save a reagent (208) |
| 2026-12-07 | `1b73ce57c` | TortoiseWoW | Auras: TortoiseWoW's armor penetration in percent (212) |
| 2026-12-07 | `3d904bdcd` | TortoiseWoW | Auras: TortoiseWoW's spell damage from intellect (213) |
| 2026-12-07 | `59fb6c775` | TortoiseWoW | Auras: TortoiseWoW's mana gain modifier (214) |
| 2026-12-07 | `b9f58cb35` | TortoiseWoW | Auras: TortoiseWoW's damage taken from the caster's pets (220) |
| 2026-12-07 | `ebfd1fdce` | TortoiseWoW | Auras: TortoiseWoW's self-resurrection recovery (210) |
| 2026-12-07 | `6c9e82189` | TortoiseWoW | Auras: TortoiseWoW's faster regeneration ticks (217) |
| 2026-12-07 | `009ad0f28` | TortoiseWoW | Auras: TortoiseWoW's item proc chance modifier (223) |
| 2026-12-07 | `abed106c7` | TortoiseWoW | Auras: TortoiseWoW's block damage and rage from damage (224, 226) |
| 2026-12-07 | `6636dcdff` | TortoiseWoW | Auras: TortoiseWoW's pets scaling from their owner (202-206, 211, 215, 216) |
| 2026-12-07 | `088fa3085` | TortoiseWoW | Auras: TortoiseWoW's attack and spell range (207) |
| 2026-12-07 | `94e6e2a47` | TortoiseWoW | Auras: TortoiseWoW's totem threat transfer and auras on totems (200, 201) |
| 2026-12-07 | `8a3e58896` | TortoiseWoW | Auras: TortoiseWoW's periodic trigger 2 and area attack power (218, 221, 222) |
| 2026-12-07 | `8101ae911` | TortoiseWoW | Auras: TortoiseWoW's gathering item chance (225) |
| 2026-12-07 | `ebe0097ec` | TortoiseWoW | Area auras: a player's owner aura reaches their pet |
| 2026-12-07 | `4bc3b6d68` | TortoiseWoW | Spell scripts: TortoiseWoW's script hooks |
| 2026-12-07 | `d3839eb1e` | Thorsten42 | Spell scripts: TortoiseWoW script API compatibility |
| 2026-12-07 | `d62360815` | TortoiseWoW | Rogue: TortoiseWoW's reactive state after a dodge (Surprise Attack) |
| 2026-12-07 | `8ac200eb0` | TortoiseWoW | Rogue: TortoiseWoW's rogue spell scripts |
| 2026-12-07 | `9f43c29fe` | TortoiseWoW | Spell scripts: more of TortoiseWoW's script API |
| 2026-12-07 | `514f51071` | TortoiseWoW | TortoiseWoW: aura state for a resisted spell |
| 2026-12-07 | `357561cd7` | TortoiseWoW | Warrior: TortoiseWoW's warrior spell scripts |
| 2026-12-07 | `f074f7ca1` | TortoiseWoW | Priest: TortoiseWoW's priest spell scripts |
| 2026-12-07 | `0887f6342` | TortoiseWoW | Mage: TortoiseWoW's mage spell scripts |
| 2026-12-07 | `0d88f6e4f` | TortoiseWoW | TortoiseWoW: class flags of Tortoise's new and changed spells |
| 2026-12-07 | `79e0ab634` | TortoiseWoW | Spell scripts: TortoiseWoW script API for the other classes |
| 2026-12-07 | `e9dbcaf70` | TortoiseWoW | Hunter: TortoiseWoW's hunter spell scripts |
| 2026-12-07 | `cf11eff9a` | TortoiseWoW | Druid: TortoiseWoW's druid spell scripts |
| 2026-12-07 | `85fbda4af` | TortoiseWoW | Paladin: TortoiseWoW's paladin spell scripts |
| 2026-12-07 | `4e74ada78` | TortoiseWoW | Shaman: TortoiseWoW's shaman spell scripts |
| 2026-12-07 | `cc224201c` | TortoiseWoW | Warlock: TortoiseWoW's warlock spell scripts |
| 2026-12-07 | `da6aecda3` | TortoiseWoW | Spell scripts: TortoiseWoW script API for item scripts |
| 2026-12-07 | `d3055bffc` | TortoiseWoW | Items: TortoiseWoW's item spell scripts |
| 2026-12-07 | `475df0554` | TortoiseWoW | Special: TortoiseWoW's special spell scripts |
| 2026-12-07 | `8b1eb91a1` | TortoiseWoW | Spell scripts: TortoiseWoW's spells_turtle.cpp |
| 2026-12-07 | `84e1466cf` | Thorsten42 | Spell scripts: drop VMaNGOS scripts Tortoise replaces under other names |
| 2026-12-07 | `bc03b307c` | Thorsten42 | TortoiseWoW: unregister scripts Tortoise's world never assigns |
| 2026-12-07 | `78a1401ac` | TortoiseWoW | spell_mod: add custom flags instead of replacing spell_template's |
| 2026-12-07 | `2527a8c64` | TortoiseWoW | TortoiseWoW: custom spell flags |
| 2026-12-07 | `fa3b3775c` | TortoiseWoW | TortoiseWoW: non-damaging weapon abilities skip damaging weapon procs |
| 2026-12-07 | `0a794a16e` | TortoiseWoW | TortoiseWoW: aura states for crits, low health and shapeshift |
| 2026-12-07 | `1df97445b` | TortoiseWoW | TortoiseWoW: Plainsrunning |
| 2026-12-07 | `75d27463a` | TortoiseWoW | TortoiseWoW: spell modifiers for proc cooldowns, power gains and charges |
| 2026-12-07 | `5bd7deacc` | TortoiseWoW | TortoiseWoW: weapon totems pass Improved Weapon Totems on |
| 2026-12-07 | `6845761f7` | TortoiseWoW | TortoiseWoW: item change effect checks use and finds a place |
| 2026-12-07 | `0c06a1294` | TortoiseWoW | TortoiseWoW: Reincarnation Mana Bonus |
| 2026-12-07 | `6f050c230` | TortoiseWoW | TortoiseWoW: extra attacks add up to five |
| 2026-12-07 | `9cd96eada` | TortoiseWoW | TortoiseWoW: honor from spells is a tenth of their value |
| 2026-12-07 | `0981e9838` | TortoiseWoW | TortoiseWoW: Winter Veil Gourmet, Polly and the object summon hook |
| 2026-12-07 | `d7183ed74` | TortoiseWoW | TortoiseWoW: Starshards' first ticks are not reduced |
| 2026-12-07 | `ef1498851` | TortoiseWoW | TortoiseWoW: debuff limit categories |
| 2026-12-07 | `f9f49789f` | TortoiseWoW | TortoiseWoW: Die by the Sword |
| 2026-12-07 | `5e8a1f03d` | TortoiseWoW | TortoiseWoW: Seal of Command twisting and Drain Soul fixes |
| 2026-12-07 | `55611c1fe` | TortoiseWoW | TortoiseWoW: Improved Shadowform and Moonclaw |
| 2026-12-07 | `d4943a27c` | TortoiseWoW | TortoiseWoW: weapon-bound resistance auras need the weapon |
| 2026-12-07 | `cc9253ccf` | TortoiseWoW | TortoiseWoW: Ryson's All Seeing Eye is dropped in Alterac Valley |
| 2026-12-07 | `8ebbe81b3` | TortoiseWoW | TortoiseWoW: periodic timers of Flametongue Totem, Ignite and channels |
| 2026-12-07 | `fe3784015` | TortoiseWoW | TortoiseWoW: Frost Blast deals 21% per tick |
| 2026-12-07 | `2cf95346f` | TortoiseWoW | TortoiseWoW: stunned creatures keep facing, Draconic Eruption Rune, feather fall |
| 2026-12-07 | `876e1c687` | TortoiseWoW | TortoiseWoW: shapeshift forms end water walking |
| 2026-12-07 | `4fbf30bd1` | TortoiseWoW | TortoiseWoW: auras hidden client side get no aura slot |
| 2026-12-07 | `177e1afa2` | TortoiseWoW | TortoiseWoW: no mage portals in battlegrounds |
| 2026-12-07 | `bdf38f4aa` | TortoiseWoW | TortoiseWoW: mounts allowed outdoors in Ahn'Qiraj |
| 2026-12-07 | `627afbeb8` | TortoiseWoW | TortoiseWoW: no water walking on shapeshifted or mounted targets |
| 2026-12-07 | `d89aa1754` | TortoiseWoW | TortoiseWoW: Loatheb's fizzle also blocks Holy Shock |
| 2026-12-07 | `992f20814` | TortoiseWoW | TortoiseWoW: chests require their level to open |
| 2026-12-07 | `b8274f176` | TortoiseWoW | TortoiseWoW: humanoids and undead can always be pickpocketed |
| 2026-12-07 | `cf9dd4da3` | TortoiseWoW | TortoiseWoW: Steam Tonk mortar does not hit players |
| 2026-12-07 | `a8f88ab8f` | TortoiseWoW | TortoiseWoW: Irritating Agent |
| 2026-12-07 | `eb5f93e3b` | TortoiseWoW | TortoiseWoW: Stormstrike can proc Windfury Weapon |
| 2026-12-07 | `56698ed58` | TortoiseWoW | TortoiseWoW: Piercing Shots uses no ammo |
| 2026-12-07 | `222e3b135` | TortoiseWoW | TortoiseWoW: damaging paladin spells proc Wrath of Cenarius |
| 2026-12-07 | `85cd7f201` | TortoiseWoW | TortoiseWoW: hidden cooldown for procs that trigger no spell |
| 2026-12-07 | `cfe00816e` | TortoiseWoW | TortoiseWoW: aura stacking rules |
| 2026-12-07 | `745a238e2` | TortoiseWoW | TortoiseWoW: location rules for recalls, big mounts and Winter Veil trees |
| 2026-12-07 | `c985adcaa` | TortoiseWoW | TortoiseWoW: kill and tick procs do not skip hit checks |
| 2026-12-11 | `dda4b5b6d` | TortoiseWoW | Kill procs: the honor or experience check only for the kill itself |
| 2026-12-07 | `46e02257a` | TortoiseWoW | TortoiseWoW: Trueshot Aura is not an aspect |
| 2026-12-07 | `6cd1327f9` | TortoiseWoW | TortoiseWoW: Planning Ahead lengthens spell durations |
| 2026-12-07 | `035196aa5` | TortoiseWoW | TortoiseWoW: Spirit Armor adds shield armor |
| 2026-12-07 | `3422847cd` | TortoiseWoW | TortoiseWoW: Lightning Reflexes adds melee attack power |
| 2026-12-07 | `d4c60ebd5` | TortoiseWoW | TortoiseWoW: honor rules |
| 2026-12-07 | `5a172addd` | TortoiseWoW | TortoiseWoW: talent reset removes the Demonic Sacrifice buffs |
| 2026-12-07 | `6ef513146` | TortoiseWoW | TortoiseWoW: no damage for 2 seconds after a duel |
| 2026-12-07 | `13bb5801b` | TortoiseWoW | TortoiseWoW: no exploration experience for low levels in high zones |
| 2026-12-07 | `6f3f757ab` | TortoiseWoW | TortoiseWoW: 1.18.1 rested experience in taverns |
| 2026-12-07 | `7da6e0f26` | TortoiseWoW | TortoiseWoW: profession bags |
| 2026-12-07 | `fba246df2` | TortoiseWoW | TortoiseWoW: quest-starting items count as quest loot |
| 2026-12-07 | `ce00c76dd` | TortoiseWoW | TortoiseWoW: equipping an off-hand item unequips a two-handed weapon |
| 2026-12-07 | `70df84b4c` | TortoiseWoW | TortoiseWoW: mail unlooted rare roll wins |
| 2026-12-07 | `e44c29c38` | TortoiseWoW | TortoiseWoW: Frostmane Ritual heals stack |
| 2026-12-07 | `3c5dbb0bb` | TortoiseWoW | TortoiseWoW: more DoTs resisted like direct spells |
| 2026-12-07 | `e3505c401` | TortoiseWoW | TortoiseWoW: mounting while morphed |
| 2026-12-07 | `7462273d1` | TortoiseWoW | Quest objectives for casting a spell on a player |
| 2026-12-07 | `a1bb509fe` | TortoiseWoW | Daily quests |
| 2026-12-07 | `8dd974038` | TortoiseWoW | Daily quests Slay the Honorable and Slay the Dishonorable |
| 2026-12-07 | `25817d395` | TortoiseWoW | Timed quests with a special objective do not fail once completed |
| 2026-12-07 | `469dcc643` | TortoiseWoW | Battleground exit: Soul Shards, health and mana, dismount |
| 2026-12-07 | `43c4adbac` | TortoiseWoW | No battleground entry in combat while flagged for PvP |
| 2026-12-07 | `11c6de385` | TortoiseWoW | No leaving a raid through its exit in combat |
| 2026-12-07 | `c24164d73` | TortoiseWoW | Companions with gossip keep following after an option |
| 2026-12-07 | `f61dbf306` | TortoiseWoW | Bloody Mess: effect past first mod on Hemorrhage's third effect |
| 2026-12-07 | `de33415b0` | TortoiseWoW | Spell effects 132-134: raid, owner and pet auras |
| 2026-12-07 | `a544c795e` | TortoiseWoW | Rend and Deep Wounds stack, matched by icon and bleed aura |
| 2026-12-07 | `d51863dba` | TortoiseWoW | Sitting creatures may cast learn spells |
| 2026-12-07 | `4240803d8` | TortoiseWoW | Keyring of 32 slots from level 1 |
| 2026-12-07 | `4abb3bf4f` | TortoiseWoW | Four pet stable slots |
| 2026-12-07 | `0299afab9` | TortoiseWoW | Weapon skill: Tortoise's hit and glancing formulas |
| 2026-12-07 | `3e53cb0bb` | TortoiseWoW | A refreshed HoT or replaced spell specific is removed "by stack" |
| 2026-12-07 | `bd098049a` | TortoiseWoW | Weapon-bound armor and resistance auras follow the main hand |
| 2026-12-07 | `fc4a3f098` | TortoiseWoW | Shaman fire totems: owner's spell hit and crit, range talents |
| 2026-12-10 | `5629276fa` | TortoiseWoW | Survival is a gathering profession |
| 2026-12-10 | `03a91d2fc` | TortoiseWoW | Shatter reads its talent value, partial resists can proc |
| 2026-12-10 | `84c095d3e` | TortoiseWoW | Spiritual Healing, Healing Light and Empowered Recovery |
| 2026-12-10 | `d20d956d3` | TortoiseWoW | A warlock's enslaved demon is treated as a pet |
| 2026-12-11 | `cf83fe6aa` | TortoiseWoW | TortoiseWoW hunter talents: trap damage bonuses and Bestial Precision |
| 2026-12-11 | `8e28fc6ac` | TortoiseWoW | TortoiseWoW warrior: Shield Slam dispels once, Berserker Rage rage |
| 2026-12-11 | `e578032e8` | TortoiseWoW | TortoiseWoW: Two-Handed Weapon Specialization raises weapon skills |
| 2026-12-11 | `9e05916b3` | TortoiseWoW | TortoiseWoW: mount speed from the riding skill |
| 2026-12-07 | `ac7674d67` | Shyalya | MoveSpline: clamp a negative segment instead of asserting |
| 2026-12-07 | `64245a9ae` | Shyalya | VMapManager2: guard the instance tree map with a shared mutex |
| 2026-12-07 | `df48d0c6c` | TortoiseWoW | Battlegrounds: use Tortoise's WorldSafeLocs ids |
| 2026-12-08 | `84f9e6262` | TortoiseWoW | Battlegrounds: Tortoise's level brackets (level 1 alone, 2-9, ..., 60) |
| 2026-12-07 | `4a0ca3ef9` | TortoiseWoW | Chat channels: match built-in channel names whole |
| 2026-12-07 | `9943ce607` | mserajnik | Transports: Tortoise path ids and the client's path length |
| 2026-12-07 | `4ffd7b495` | TortoiseWoW | SkillRaceClassInfo: apply Tortoise's skill_race_class_info_mod |
| 2026-12-09 | `340fe01be` | TortoiseWoW | Character variables and TortoiseWoW's .xp command |
| 2026-12-09 | `f271daa14` | TortoiseWoW | TortoiseWoW's titles and its addon message channel |
| 2026-12-09 | `219db0566` | TortoiseWoW | TortoiseWoW's Cartographer title |
| 2026-12-10 | `af8490c86` | Thorsten42 | TortoiseWoW's leveling challenges |
| 2026-12-10 | `89e8f87ce` | Thorsten42 | TortoiseWoW's condition types |
| 2026-12-10 | `bd415ac93` | TortoiseWoW | Script command TAKE_MONEY (120) |
| 2026-12-10 | `70d2ed780` | TortoiseWoW | TortoiseWoW's hardcore mode |
| 2026-12-10 | `b28646b01` | Thorsten42 | TortoiseWoW's talent specs |
| 2026-12-10 | `f4959fabd` | Thorsten42 | TortoiseWoW's transmogrification |
| 2026-12-10 | `826e90cff` | TortoiseWoW | TortoiseWoW's PvP currency, custom merchants, item restore, raid trade, account binding |
| 2026-12-10 | `ff62fad29` | Thorsten42 | TortoiseWoW's collections: mounts, companions, toys |
| 2026-12-10 | `2f422c8d2` | Thorsten42 | TortoiseWoW's shop |
| 2026-12-10 | `5ebdce3a9` | Thorsten42 | TortoiseWoW's guild bank |
| 2026-12-10 | `ef2d8450a` | Thorsten42 | TortoiseWoW's group finder (LFT) |
| 2026-12-10 | `6405ef70b` | Thorsten42 | TortoiseWoW's battlegrounds Blood Ring and Sunnyglade Valley |
| 2026-12-10 | `6a2ee56b7` | Thorsten42 | TortoiseWoW: Chronoboon Displacer, race and name change tokens |
| 2026-12-10 | `b4595c0eb` | Thorsten42 | TortoiseWoW: scales of single spawns from object_scaling |
| 2026-12-10 | `0c38cfdd4` | Thorsten42 | TortoiseWoW: Blood Ring start points, arena master queue |
| 2026-12-11 | `f9fadd9a0` | TortoiseWoW | TortoiseWoW: spell blacklist for the Blood Ring arena |
| 2026-12-11 | `7b8927517` | TortoiseWoW | TortoiseWoW: experience at the end of a battleground |
| 2026-12-10 | `13b408136` | Thorsten42 | Tortoise: GM addon tickets, mail and whisper limits, open world honor, auto restart |
| 2026-12-10 | `01ea2857b` | TortoiseWoW | TortoiseWoW's honor and rank system: rank points as honor is earned |
| 2026-12-10 | `4c84f1586` | Thorsten42 | Tortoise: Mirage Raceway races (Daisy, Dolores, checkpoints, sheep, speed bonus) |
| 2026-12-11 | `e68c87092` | TortoiseWoW | TortoiseWoW's hardcore mode: spell, damage, duel and logout protections |
| 2026-12-11 | `67137d192` | TortoiseWoW | TortoiseWoW's hardcore mode: creature charms skip hardcore characters |
| 2026-12-11 | `7a6ebaff8` | TortoiseWoW | TortoiseWoW's hardcore mode: gravestones |
| 2026-12-10 | `36a17d470` | Thorsten42 | TortoiseWoW: Crescent Grove, Frostmane Hollow, Windhorn Canyon, Karazhan Crypt scripts |
| 2026-12-10 | `c57e763b6` | Thorsten42 | TortoiseWoW script API: UNIT_STAT_* names, CanCastResult::CAST_OK, EventMap |
| 2026-12-10 | `47c4394e6` | Thorsten42 | TortoiseWoW: Gilneas City, Dragonmaw Retreat, Hateforge Quarry, Emerald Sanctum scripts |
| 2026-12-10 | `2ed7b20f1` | Thorsten42 | Send the formatted text of PMonsterSay/PMonsterYell with a text id |
| 2026-12-10 | `05a42dc1b` | Thorsten42 | TortoiseWoW script API for the Tortoise instances (part 2) |
| 2026-12-10 | `4867049c9` | Thorsten42 | TortoiseWoW: Stormwrought Ruins, Stormwind Vaults, Karazhan halls scripts |
| 2026-12-10 | `99b70d54b` | Thorsten42 | TortoiseWoW script API (part 3): logging, chat, targeting, cast speed |
| 2026-12-10 | `19b141c91` | Thorsten42 | TortoiseWoW: Black Morass and Scarlet Citadel scripts |
| 2026-12-10 | `c1d477eb0` | Thorsten42 | TortoiseWoW script API: MonsterSayToPlayer |
| 2026-12-10 | `b13383ada` | TortoiseWoW | Merge Tortoise's script changes that apply without conflicts |
| 2026-12-10 | `cecb97427` | Thorsten42 | TortoiseWoW script API: UNIT_FLAG_DISABLE_MOVE |
| 2026-12-10 | `869879540` | TortoiseWoW | Merge Tortoise's changes to the zone scripts |
| 2026-12-10 | `273e6728b` | TortoiseWoW | Merge Tortoise's changes to the zone scripts (conflicts) |
| 2026-12-10 | `3788018c6` | Thorsten42 | Tortoise scripts: Eastern Plaguelands and gameobject scripts |
| 2026-12-10 | `b36da5509` | Thorsten42 | TortoiseWoW script API: AbilityTimer, Location overloads, CallsForHelp |
| 2026-12-10 | `349dcca49` | Thorsten42 | Tortoise scripts: Silithus and Field Duty |
| 2026-12-10 | `96a7e8b3e` | Thorsten42 | TortoiseWoW script API: hearing range of scripted text emotes |
| 2026-12-10 | `5eb959397` | Thorsten42 | Tortoise scripts: Ruins of Ahn'Qiraj |
| 2026-12-10 | `dfac63661` | Thorsten42 | Tortoise scripts: Temple of Ahn'Qiraj |
| 2026-12-10 | `e1c3bb91f` | Thorsten42 | Tortoise scripts: Naxxramas |
| 2026-12-10 | `9fa9c7cff` | Thorsten42 | Tortoise scripts: Molten Core |
| 2026-12-10 | `2470f5769` | Thorsten42 | Tortoise scripts: Blackwing Lair |
| 2026-12-10 | `d0476fc34` | Thorsten42 | Tortoise scripts: Zul'Gurub |
| 2026-12-10 | `05dd49053` | Thorsten42 | Tortoise scripts: Stratholme |
| 2026-12-10 | `13a358a80` | Thorsten42 | Tortoise scripts: Shadowfang Keep |
| 2026-12-10 | `0f05bef4f` | Thorsten42 | Tortoise scripts: Blackrock Depths |
| 2026-12-10 | `6bc9705a4` | Thorsten42 | Tortoise scripts: Blackrock Spire |
| 2026-12-10 | `9e4f5ffbd` | Thorsten42 | Tortoise scripts: Dire Maul |
| 2026-12-10 | `b1144e02b` | Thorsten42 | Tortoise scripts: Uldaman |
| 2026-12-10 | `f1421d5da` | Thorsten42 | Tortoise scripts: Deadmines |
| 2026-12-10 | `4e1f92381` | Thorsten42 | Tortoise scripts: Zul'Farrak |
| 2026-12-10 | `51cad8a96` | Thorsten42 | Tortoise scripts: Blackfathom Deeps |
| 2026-12-10 | `16d638060` | Thorsten42 | Tortoise scripts: Scarlet Monastery |
| 2026-12-10 | `250abaafc` | Thorsten42 | Tortoise scripts: Razorfen Downs |
| 2026-12-10 | `c075dac2a` | Thorsten42 | Tortoise scripts: Razorfen Kraul |
| 2026-12-10 | `5d55ed731` | Thorsten42 | Tortoise scripts: Wailing Caverns |
| 2026-12-10 | `2248347be` | Thorsten42 | Gnomeregan: Turtle's Matrix Punchographs as gossip data |
| 2026-12-10 | `cc1336026` | Thorsten42 | Tortoise scripts: Maraudon |
| 2026-12-10 | `7f32d5b32` | Thorsten42 | Tortoise scripts: Onyxia's Lair |
| 2026-12-10 | `3de89a1c4` | Thorsten42 | Tortoise scripts: Scholomance |
| 2026-12-10 | `215e12388` | Thorsten42 | Tortoise scripts: zone scripts Tortoise's world still names |
| 2026-12-10 | `7abc45ad7` | Thorsten42 | Tortoise scripts: world bosses and events from Tortoise's events/ |
| 2026-12-10 | `2021f6d68` | Thorsten42 | Tortoise scripts: battleground and miscellaneous scripts Tortoise's world names |
| 2026-12-10 | `31ee0b85f` | Thorsten42 | Tortoise scripts: random_scripts_1 (Tortoise's quests, events and NPCs) |
| 2026-12-10 | `567fa8b2d` | Thorsten42 | Tortoise scripts: random_scripts_3 (Tortoise's quests, events and NPCs) |
| 2026-12-10 | `a721d6475` | Shyalya | TortoiseWoW: module system and script hooks |
| 2026-12-10 | `75490a829` | TortoiseWoW | Tortoise scripts: Balor explosives, Northwind keg and the first caravan |
| 2026-12-10 | `e70342b7e` | TortoiseWoW | Modules: headless sessions |
| 2026-12-10 | `5e739cb78` | Shyalya | Modules: character creation and read access for modules |
| 2026-12-10 | `cdecd00be` | Shyalya | Modules: chat commands, addon channel text, loot helper |
| 2026-12-10 | `87bcd11d5` | Thorsten42 | TortoiseBots core API: Tortoise-shaped accessors and overloads |
| 2026-12-10 | `d698b06a4` | TortoiseWoW | Imported characters log in at once; the realm is offline while loading |
| 2026-12-10 | `982e5190f` | TortoiseWoW | TortoiseWoW's configuration defaults |
| 2026-12-11 | `476e69a6b` | TortoiseWoW | Spells: drop core cases that Tortoise's spell scripts replace |
| 2026-12-11 | `8db547195` | TortoiseWoW | Player dumps include Tortoise's character tables |
| 2026-12-11 | `d98f69cbf` | TortoiseWoW | Player script hook: a module picks the entrance a released bot revives at |
| 2026-12-11 | `743215fc2` | TortoiseWoW | Shaman: Totem of Tides casts Tidal Wave when Water Shield procs |
| 2026-12-11 | `648187965` | TortoiseWoW | Taxi path nodes can be added or replaced from the table taxipathnode |
| 2026-12-11 | `0f031cf66` | TortoiseWoW | Tortoise scripts: Broodcommander Axelus and Cindarion in Onyxia's Lair |
| 2026-12-11 | `c7e37701f` | TortoiseWoW | Pathfinding: an A* node pool of 8192 for long paths |
| 2026-12-11 | `525165e61` | TortoiseWoW | Quests: .quest complete fills spell-cast objective counters |
| 2026-12-11 | `4a4f05cb5` | TortoiseWoW | Yearly events: count only the leap days after the start |
| 2026-12-11 | `646f2841a` | TortoiseWoW | Dragonmaw Retreat: the Reserve Gate opens when Zuluhed the Whacked dies |
| 2026-12-11 | `198f84775` | mserajnik | Transmog: a loaded dump starts without looks, GM item commands refuse replicas |
| 2026-12-11 | `2d83d2278` | TortoiseWoW | TortoiseWoW's barbershop |
| 2026-12-11 | `3dbfb58e0` | mserajnik | Vmap extractor: placements that share a client id keep their own spawn id |
| 2026-12-11 | `fdeb6d04b` | TortoiseWoW | Vmap extractor: models that share a file name get a file each |
| 2026-12-11 | `556f3b9c7` | mserajnik | Vmap assembler: a model is listed in every map tile it reaches into |
| 2026-12-11 | `400e4c82d` | Thorsten42 | Alah'Thalas Sentinel at Windrunner Pier stands on the deck |
| 2026-12-11 | `f0d18a854` | Thorsten42 | Moon Priestess Amara's patrol no longer crosses the Dolanaar inn's furniture |
| 2026-12-11 | `edc76518e` | Thorsten42 | Warrior: Intimidating Shout makes the selected enemy cower |
| 2026-12-11 | `cc6f78637` | mserajnik | Scripted procs keep their proc cooldown |
| 2026-12-11 | `5db464ca9` | Thorsten42 | Mage: Arcane Rupture raises Arcane Missiles' damage and cost by 20% |
| 2026-12-11 | `e444198f8` | Thorsten42 | Rogue: Blackjack returns the rogue to stealth after Sap |
| 2026-12-11 | `85c0cd8b6` | herzeleid1337 | Armor of Wrath: the three set bonuses work |
| 2026-12-11 | `5bc38f4be` | mserajnik | Premium Fishing Lure gives 125 fishing skill, not Fire Nova Totem |
| 2026-12-11 | `8f7814de0` | TortoiseWoW | Scarlet Citadel: Ardaeus's call for help stays inside his spawn points |
| 2026-12-11 | `47a73d1e4` | TortoiseWoW | Dire Maul: Pusillin's spell timer starts at zero |
| 2026-12-11 | `d1420a0c7` | TortoiseWoW | Black Morass: one An Unknown Entity per instance |
| 2026-12-11 | `dc208cc3a` | Thorsten42 | BroadcastText: the emote warnings name the fields they check |
| 2026-12-11 | `e126e6572` | mserajnik | Quests that cost reputation take it again |
| 2026-12-11 | `2e443b1b6` | mserajnik | Loot: rare world drops no longer fall from every kill |
| 2026-12-11 | `9e8fe9085` | mserajnik | Trainers: professions, Mail and Plate Mail ask for their level again |
| 2026-12-11 | `15070d2df` | TortoiseWoW | Mage: Arcane Potency's critical damage bonus covers every arcane spell |
| 2026-12-12 | `8dc03b9d8` | TortoiseWoW | TortoiseWoW's .queststatuses command: the turned-in quests for the client's addons |
| 2026-12-12 | `082180a89` | TortoiseWoW | TortoiseWoW's .radio command: the client's Everlook Broadcasting Co. stations |
| 2026-12-12 | `c509de93e` | TortoiseWoW | TortoiseWoW's addon whisper: an addon message for one player |
| 2026-12-12 | `bd657933c` | TortoiseWoW | TortoiseWoW's shop tokens: .petname, .guildname and .copy redeem them |
| 2026-12-12 | `f85ec0aa8` | TortoiseWoW | TortoiseWoW's threat list for the TWThreat addon |
| 2026-12-12 | `ccabe7132` | TortoiseWoW | TortoiseWoW's Shellcoin exchange and .shellcoin |
| 2026-12-12 | `5a67d4727` | TortoiseWoW | TortoiseWoW's .account email: a player changes the account's email address |
| 2026-12-12 | `56bda98c0` | Thorsten42 | The 1.18.1 client's clock and challenge requests |
| 2026-12-12 | `cfd678f38` | Thorsten42 | The realm broadcast names the 1.18.1 client |
| 2026-12-12 | `ade196524` | mserajnik | Map extractor: liquid cells the client draws dry are dry |
| 2026-12-12 | `83451dccb` | mserajnik | MoveMapGen: a navmesh that failed to initialize is not used |
| 2026-12-12 | `add6e00d3` | mserajnik | Map extractor: only DBC files in DBFilesClient count as DBC files |
| 2026-12-12 | `f29659e0f` | mserajnik | Extractors: read MPQ list files without reading past their end |
| 2026-12-12 | `c6f28cd6d` | mserajnik | Map extractor: exit with an error when the extraction fails |
| 2026-12-12 | `f01223c88` | mserajnik | Vmap assembler: a WMO placement's bound holds all of its collision |
| 2026-12-12 | `9bb86b0fb` | mserajnik | Vmap extractor: submerged WMO passages hold water |
| 2026-12-12 | `2f3cdc214` | mserajnik | Recurring events run through 2037 |
| 2026-12-12 | `9bd4c53be` | mserajnik | Seven creatures no longer stand inside models |
| 2026-12-12 | `7170fd6f9` | mserajnik | 69 spawns the 1.18.1 world lost come back |
| 2026-12-13 | `be483eac0` | Thorsten42 | Loot groups that TortoiseWoW's loot rebuild overwrote come back |
| 2026-12-13 | `bcb5cf9e4` | Thorsten42 | Teleport: Alah'Thalas and its portal arrive in Alah'Thalas |
| 2026-12-13 | `138ac227b` | Thorsten42 | Fishing in Balor, Northwind, the Grim Reaches, Gilneas and Moonwhisper Coast |
| 2026-12-13 | `3381b2538` | Thorsten42 | Quest and exploration messages tell the experience that was given |
| 2026-12-13 | `b73f81938` | Thorsten42 | Auction house: a bid needs the money it costs |
| 2026-12-13 | `225f1f2fe` | Thorsten42 | Stable: a swap that cannot summon the pet is undone |
| 2026-12-13 | `e8fd3a487` | Thorsten42 | Trade: both sides are saved in one transaction where that is safe |
| 2026-12-13 | `38045ac1d` | Thorsten42 | Mail: a sent mail is saved in one transaction |
| 2026-12-14 | `f75436b16` | Thorsten42 | Gnomeregan rework: fit Turtle's world around it |
| 2026-12-14 | `abc1f805e` | Local | Modules: isolate legacy PlayerBots behind BUILD_PLAYERBOTS and add port verification |
| 2026-12-14 | `67f381603` | Local | Support VMAP_6.0, .mmap transport fallback, and update port docs |
| 2026-12-14 | `233643592` | Local | Auto-apply module SQL migrations when Database.AutoUpdate.Enabled is 1 |
| 2026-12-14 | `dc8c9d9c6` | Local | Port core optimizations, PlayerBots OFF default, and changelog history |
| 2026-12-14 | `d0b19874b` | Local | Harden multithreading safety, add MapUpdate.Continents.MaxThreads, and port Turtle continent bounds |
| 2026-12-14 | `c009b405c` | Thorsten42 | Onu is meditating: one quest at a time |
| 2026-12-14 | `cc9990040` | Thorsten42 | Quest chains: VMaNGOS's current chain data where TortoiseWoW kept 2019's |
| 2026-12-14 | `443e05f69` | TortoiseWoW | Quests: TortoiseWoW's yearly reset flag |
| 2026-12-14 | `8b82db31b` | TortoiseWoW | Core texts: TortoiseWoW's look where the message is the same |
| 2026-12-14 | `63fb7aba1` | Thorsten42 | World dump: drop 16 script names Tortoise has no script for |
| 2026-12-14 | `de0f2b910` | Thorsten42 | Quests: VMaNGOS's corrections since 2019 where TortoiseWoW kept the old data |
| 2026-12-14 | `bbcece31e` | Thorsten42 | World dump: the converter merges VMaNGOS's quest corrections since 2019 |
| 2026-12-14 | `b742dfb55` | TortoiseWoW | TortoiseWoW: illusion items |
| 2026-12-14 | `cc2975693` | TortoiseWoW | TortoiseWoW: GM flight mode and the flying mount aura |
| 2026-12-14 | `eb7b592c6` | TortoiseWoW | TortoiseWoW: skin change tokens |
| 2026-12-14 | `1e6ee2568` | TortoiseWoW | TortoiseWoW: guild houses |
| 2026-12-14 | `56e074255` | Thorsten42 | World dump: VMaNGOS's newer scripts instead of five 2019 copies |
| 2026-12-14 | `d02d2494d` | TortoiseWoW | TortoiseWoW: item scripts |
| 2026-12-14 | `583093e9b` | TortoiseWoW | TortoiseWoW: mounts in Crescent Grove and the Emerald Sanctum |
| 2026-12-14 | `1b42d2178` | TortoiseWoW | TortoiseWoW: Kalimdor's clock runs twelve hours ahead |
| 2026-12-14 | `a46966016` | TortoiseWoW | TortoiseWoW: straight paths on Tel'Abim's beaches |
| 2026-12-14 | `51191f222` | TortoiseWoW | TortoiseWoW: players inside a raid that is reset are sent home |
| 2026-12-14 | `373bfb5d7` | TortoiseWoW | Ruins of Ahn'Qiraj: General Andorov's spawn in TortoiseWoW's world |
| 2026-12-14 | `ba0dc473b` | TortoiseWoW | TortoiseWoW: creatures out of combat heal friends out of combat |
| 2026-12-14 | `e15a09a19` | TortoiseWoW | TortoiseWoW: creatures forget players who leave their sight |
| 2026-12-14 | `ee407631f` | TortoiseWoW | TortoiseWoW: SCRIPT_COMMAND_ATTACK_START with a maximum distance |
| 2026-12-14 | `d2fea6115` | Thorsten42 | Fix a crash when a new auction's bid is above its buyout |
| 2026-12-14 | `91c1bb832` | TortoiseWoW | TortoiseWoW: water level lookups from just above the ground |
| 2026-12-14 | `fd47ec2ae` | Thorsten42 | Guild leader: naming yourself no longer demotes you to officer |
| 2026-12-14 | `3e90aa9a0` | Thorsten42 | Group loot: ignore a loot threshold outside the item qualities |
| 2026-12-14 | `0c500a2bf` | TortoiseWoW | TortoiseWoW: /played shows deaths and completed quests |
| 2026-12-14 | `d02f6fc29` | TortoiseWoW | TortoiseWoW: LocalDefense and WorldDefense speak the racial language |
| 2026-12-14 | `8fe34c386` | TortoiseWoW | TortoiseWoW: falling out of the Black Morass |
| 2026-12-14 | `8343e0ce1` | TortoiseWoW | TortoiseWoW: Mr. Freeze's goods without the vendor flag |
| 2026-12-14 | `e572169d0` | TortoiseWoW | TortoiseWoW: no fatigue by default, no breath timer on transports |
| 2026-12-14 | `51dddf572` | Thorsten42 | Spline: a segment ending before the previous one no longer crashes |
| 2026-12-14 | `46f6f8a06` | Thorsten42 | Spell: cancelling a channel runs once |
| 2026-12-14 | `46a933e3e` | TortoiseWoW | TortoiseWoW: glyph models for druid and shaman forms, Tree of Life Form |
| 2026-12-14 | `3e49235f6` | TortoiseWoW | TortoiseWoW: Intervene and Shield Guard take hits for their target |
| 2026-12-14 | `45ec1ea04` | Thorsten42 | Race change: the old race's racial skill lines go with its spells |
| 2026-12-14 | `c6993a594` | Thorsten42 | Items: removing an item count skips a non-empty equipped bag |
| 2026-12-14 | `b39738a25` | Thorsten42 | Character deletion: online players' friend and ignore lists drop it |
| 2026-12-14 | `c2bad1423` | TortoiseWoW | TortoiseWoW: sold items stay in the buyback list after a logout |
| 2026-12-14 | `50792a9bf` | TortoiseWoW | TortoiseWoW: full quest experience up to 25 levels above the quest |
| 2026-12-14 | `f796346c8` | TortoiseWoW | TortoiseWoW: honor rank discount at the new races' capital vendors |
| 2026-12-14 | `b758d173e` | TortoiseWoW | TortoiseWoW: an item's chance-on-hit spell does not proc while on cooldown |
| 2026-12-14 | `88f87147b` | TortoiseWoW | TortoiseWoW: goblins who die in Venture Camp are released next to it |
| 2026-12-14 | `9a201313d` | TortoiseWoW | TortoiseWoW: a raid member is told why a kill gave no quest credit |
| 2026-12-14 | `af8ede60f` | TortoiseWoW | TortoiseWoW: items bound to an area or a map cannot be banked |
| 2026-12-14 | `143c42c37` | TortoiseWoW | TortoiseWoW: the Petrified Scarab's shield stays when it is unequipped |
| 2026-12-14 | `721273a9a` | TortoiseWoW | TortoiseWoW: hardcore characters are always deleted for good |
| 2026-12-14 | `89fdf3e71` | Thorsten42 | Taxi: continuing a flight on a path without nodes no longer crashes |
| 2026-12-14 | `8d3a81dd9` | TortoiseWoW | TortoiseWoW: spell hit at least one in three, holy never resisted, weapon spells take damage done mods |
| 2026-12-14 | `9490bcf84` | TortoiseWoW | TortoiseWoW: power gains from spells cause threat |
| 2026-12-14 | `fd71be89b` | TortoiseWoW | TortoiseWoW: damage shields take the attacker's damage taken modifiers |
| 2026-12-14 | `00e55fad8` | TortoiseWoW | TortoiseWoW: damage from spells without threat starts no combat |
| 2026-12-14 | `087f55678` | TortoiseWoW | TortoiseWoW: taking a player's insignia is not interrupted |
| 2026-12-14 | `73a81b1ac` | TortoiseWoW | TortoiseWoW: main and off hand may swing together |
| 2026-12-14 | `d3eac1e15` | TortoiseWoW | TortoiseWoW: swim speed auras stack |
| 2026-12-14 | `6717886ae` | TortoiseWoW | TortoiseWoW: line of sight to a unit aims at its collision height |
| 2026-12-14 | `44504370e` | TortoiseWoW | TortoiseWoW: a transformed creature has its new creature type |
| 2026-12-14 | `6ecaeb305` | TortoiseWoW | TortoiseWoW: which shamans and druids creatures treat as casters |
| 2026-12-14 | `5ac5fbbad` | TortoiseWoW | TortoiseWoW: melee leeway for auto attacks only between players |
| 2026-12-14 | `e61f36640` | TortoiseWoW | TortoiseWoW: a wand shot starts the global cooldown |
| 2026-12-14 | `169c31a10` | TortoiseWoW | TortoiseWoW: a charmed creature following its charmer takes its speed |
| 2026-12-14 | `c29d283bd` | TortoiseWoW | TortoiseWoW: Rallying Cry of the Dragonslayer raises ranged attack power |
| 2026-12-14 | `9efbde9c9` | TortoiseWoW | TortoiseWoW: Grace of Air stacks like Strength of Earth |
| 2026-12-14 | `2d6059c15` | TortoiseWoW | TortoiseWoW: debuffs take free buff slots when the debuff slots are full |
| 2026-12-14 | `f64389b64` | TortoiseWoW | TortoiseWoW: Thaumaturgy Channel casts once more as it ends |
| 2026-12-14 | `0911144ea` | TortoiseWoW | TortoiseWoW: the Riding Turtle swims faster with the rider's level |
| 2026-12-14 | `826681a89` | TortoiseWoW | TortoiseWoW: helping a flagged player flags you only on the continents |
| 2026-12-14 | `a3545e3df` | TortoiseWoW | TortoiseWoW: Greater Blessings reach pets of the target's class |
| 2026-12-14 | `4085b81d6` | TortoiseWoW | TortoiseWoW: a missed rage ability refunds its rage like a dodge or parry |
| 2026-12-14 | `23cd88062` | TortoiseWoW | TortoiseWoW: Retaliation's strikes can trigger procs |
| 2026-12-14 | `f863eb640` | TortoiseWoW | TortoiseWoW: no pets, demons, possessed units or critters summoned on transports |
| 2026-12-14 | `8fc1ef470` | TortoiseWoW | TortoiseWoW: mounts are allowed in Booty Bay |
| 2026-12-14 | `41ed5f66e` | TortoiseWoW | TortoiseWoW: Ritual of Summoning's effect may summon the caster |
| 2026-12-14 | `af1bf239f` | TortoiseWoW | TortoiseWoW: a teleporting player keeps single target auras |
| 2026-12-14 | `10fad756c` | TortoiseWoW | TortoiseWoW: in dungeons NPC damage does not cost the players the kill |
| 2026-12-14 | `612718cf6` | TortoiseWoW | TortoiseWoW: passive spells keep the combo points |
| 2026-12-14 | `919f30ce2` | Thorsten42 | Spell: a health cost never leaves a living unit at 0 health |
| 2026-12-14 | `223c7ef03` | TortoiseWoW | TortoiseWoW: a possessed unit follows the rules for player controlled units |
| 2026-12-14 | `f7ffa62d6` | TortoiseWoW | TortoiseWoW: members of one group never fight each other |
| 2026-12-14 | `91a57f82b` | TortoiseWoW | TortoiseWoW: a pet loses the buffs not allowed on its map |
| 2026-12-14 | `536ef7800` | TortoiseWoW | TortoiseWoW: a pet with more spent training points than possible is reset |
| 2026-12-14 | `8d29feb96` | TortoiseWoW | TortoiseWoW: warlock demons summoned at level 50 learn Avoidance |
| 2026-12-14 | `5088ee84e` | TortoiseWoW | TortoiseWoW: a pet does not save auras aimed at the caster's pet |
| 2026-12-14 | `16d29d616` | TortoiseWoW | TortoiseWoW: a pet casts ground targeted spells at its unit target |
| 2026-12-14 | `09ca40702` | TortoiseWoW | TortoiseWoW: members of the group looting a chest may open it too |
| 2026-12-14 | `47412b168` | TortoiseWoW | TortoiseWoW: three boss chests open only for the players present at the kill |
| 2026-12-14 | `c122e8673` | TortoiseWoW | TortoiseWoW: a chest spawned by a spell stays for the next looter |
| 2026-12-14 | `361160ac2` | TortoiseWoW | TortoiseWoW: loot and experience from Darkmaster Gandling within 120 yards |
| 2026-12-14 | `f98f8b4e3` | TortoiseWoW | TortoiseWoW: creatures and objects visible only after a quest |
| 2026-12-14 | `47e59d8f3` | TortoiseWoW | TortoiseWoW: Turtle's dynamic respawn rule |
| 2026-12-14 | `2b2b88b29` | TortoiseWoW | TortoiseWoW: no crash for an object or pet owner without a map |
| 2026-12-14 | `196d1f779` | TortoiseWoW | TortoiseWoW: a pet loses no happiness while its owner flies |
| 2026-12-14 | `bfa7fca5f` | TortoiseWoW | TortoiseWoW: guards notice players not flagged for PvP at half the range |
| 2026-12-14 | `cecea256d` | TortoiseWoW | TortoiseWoW: a pet stops chasing a victim that turns invisible |
| 2026-12-14 | `7cc1b5632` | TortoiseWoW | TortoiseWoW: pets also autocast buffs on the party members' pets |
| 2026-12-14 | `b9ecd2367` | TortoiseWoW | TortoiseWoW: a charmed player is dismounted so that it can attack |
| 2026-12-14 | `e90f594fc` | TortoiseWoW | TortoiseWoW: Karazhan's level 63 bosses are leashed 120 yards from home |
| 2026-12-14 | `23d293032` | TortoiseWoW | TortoiseWoW: a creature finishes its cast before it flees |
| 2026-12-14 | `d33797722` | TortoiseWoW | TortoiseWoW: a disconnected character leaves the world after 20 seconds |
| 2026-12-14 | `8b010ea10` | TortoiseWoW | TortoiseWoW: returned mail arrives at once |
| 2026-12-14 | `2235d4505` | TortoiseWoW | TortoiseWoW: a higher auction deposit for partial stacks |
| 2026-12-14 | `66bee0f76` | TortoiseWoW | TortoiseWoW: dungeon experience rules |
| 2026-12-14 | `bf5294b7a` | Thorsten42 | Names: a character name cannot start with ß |
| 2026-12-14 | `7e8a1ffc2` | Thorsten42 | Dungeons: leaving one with several entrances uses the exit nearest its ghost entrance |
| 2026-12-14 | `73f7219f3` | Thorsten42 | LFG: a queued group keeps its team and area when its members change |
| 2026-12-14 | `d400aee7e` | TortoiseWoW | TortoiseWoW's hardcore mode: meeting stones, guards and PvP quests |
| 2026-12-14 | `f5c78438d` | TortoiseWoW | TortoiseWoW: the team condition also checks a pet's or totem's owner |
| 2026-12-14 | `cb4e8e8c3` | TortoiseWoW | TortoiseWoW: a group with both factions is told that open-world PvP is off |
| 2026-12-14 | `4d84a221b` | TortoiseWoW | TortoiseWoW: the Darkmoon Faire changes sides every week |
| 2026-12-14 | `3710b9799` | TortoiseWoW | TortoiseWoW: Westfall's day and night spawns |
| 2026-12-14 | `effe479fc` | TortoiseWoW | TortoiseWoW: an elemental invasion boss's corpse stays 5 minutes |
| 2026-12-14 | `00889fddb` | TortoiseWoW | TortoiseWoW: the Dragons of Nightmare stay longer after the last dies |
| 2026-12-14 | `1e1e65d2e` | TortoiseWoW | TortoiseWoW: a pet does not pull idle creatures through walls in dungeons |
| 2026-12-14 | `96e1d7e53` | TortoiseWoW | TortoiseWoW: an escort fails when its players died or dropped the quest |
| 2026-12-14 | `a79145439` | TortoiseWoW | TortoiseWoW: Love is in the Air never breaks a heart at the first talk |
| 2026-12-14 | `3b48b9f1b` | TortoiseWoW | TortoiseWoW: Chains of Kel'Thuzad remove Detonate Mana |
| 2026-12-14 | `19447fd9f` | TortoiseWoW | TortoiseWoW: honor from NPCs shows a rank in the kill message |
| 2026-12-14 | `96008f5dd` | TortoiseWoW | TortoiseWoW: Renataki swings his sword as a sword |
| 2026-12-14 | `69fe2147d` | TortoiseWoW | TortoiseWoW: harvesting a crop removes its planter |
| 2026-12-14 | `78216cbde` | Thorsten42 | Reputation: rising back to Neutral clears the at-war flag |
| 2026-12-14 | `80dc5d218` | TortoiseWoW | TortoiseWoW: guild charter signatures and turn-in fixes |
| 2026-12-14 | `71f3a5d48` | TortoiseWoW | TortoiseWoW: Gurubashi Arena PvP rules |
| 2026-12-14 | `09ad6ed6a` | TortoiseWoW | TortoiseWoW: Blood Ring arena rules |
| 2026-12-14 | `1e170889d` | TortoiseWoW | TortoiseWoW: a battleground that ends early goes to the leading side |
| 2026-12-14 | `c9faa9d60` | TortoiseWoW | TortoiseWoW: the start of a battleground is announced at most every two minutes |
| 2026-12-14 | `62a3265df` | TortoiseWoW | TortoiseWoW: Alterac Valley's world bosses hold their ground |
| 2026-12-14 | `8a6fce71c` | TortoiseWoW | TortoiseWoW: Arathi Basin's call to arms doubles each reward |
| 2026-12-14 | `39943cf4b` | TortoiseWoW | TortoiseWoW: Alterac Valley's Blitz and Inactive Tracker |
| 2026-12-14 | `3de1a0603` | TortoiseWoW | TortoiseWoW: battleground queues wait for the whole group and keep the sides even |
| 2026-12-14 | `51a14c3bd` | TortoiseWoW | TortoiseWoW: .reload bgplayers |
| 2026-12-14 | `f4e8f0a61` | TortoiseWoW | TortoiseWoW: leaving a battleground returns players from a flight or a dungeon to a sensible place |
| 2026-12-14 | `8bdce10b7` | TortoiseWoW | TortoiseWoW: any school immunity keeps a player from battleground objects |
| 2026-12-14 | `3b2173628` | TortoiseWoW | TortoiseWoW: entering Dire Maul keeps the Gordok Inner Door Key |
| 2026-12-14 | `ee5d839e5` | TortoiseWoW | TortoiseWoW: Cairne's hoofprint is cast as a triggered spell |
| 2026-12-14 | `c98d3fc59` | TortoiseWoW | TortoiseWoW: other players see a player's scale between 0.5 and 2 |
| 2026-12-14 | `62c4e3fde` | TortoiseWoW | TortoiseWoW's hardcore mode: .pinfo shows the hardcore status |
| 2026-12-14 | `699f85def` | TortoiseWoW | TortoiseWoW: .guild leader |
| 2026-12-14 | `fdb06fe8d` | TortoiseWoW | TortoiseWoW: characters of staff accounts start with the GM tool spells |
| 2026-12-14 | `5a07c2812` | TortoiseWoW | TortoiseWoW: .removecorpses |
| 2026-12-14 | `912027f33` | TortoiseWoW | TortoiseWoW: .cheat norandomdamage and .cheat videomode |
| 2026-12-14 | `8dfc3e371` | TortoiseWoW | TortoiseWoW: April Fools mode |
| 2026-12-14 | `0c0296ba5` | TortoiseWoW | TortoiseWoW: .npc near and .cast custom |
| 2026-12-14 | `7989063a7` | TortoiseWoW | TortoiseWoW: .reload housing |
| 2026-12-14 | `4f9025a80` | Thorsten42 | Battleground: queues change only on the world thread |
| 2026-12-14 | `c359874a6` | Shyalya | TortoiseWoW: Player::BeginTradeWith for modules |
| 2026-12-14 | `28b44628b` | Thorsten42 | World dump: VMaNGOS's version of the quest scripts TortoiseWoW left alone |
| 2026-12-15 | `40f9fa24d` | Local | Sync folded tortoise-1181 fixes and core build/isolation guards |
| 2026-12-15 | `e8898ea9d` | Local | Add thin ScriptMgr module hooks for mod-twow-eluna |
| 2026-12-15 | `a0a9a423e` | Local | docs: enforce one-feature-per-commit rule in AGENTS.md |
| 2026-12-15 | `eb6cd94c4` | Local | fix(core): guard null m_continentThreads, fix SpellMgr/npcs_special, and add 20261215110000 world migration |
| 2026-12-15 | `5a4e0c8ab` | Local | fix(core): prevent MapContinent ThreadPool barrier deadlock when maps exceed thread count |
| 2026-12-15 | `9ca2ed5f7` | Local | fix(anticheat): gate GM chat announcements behind Anticheat.ReportGMs (default 0) |
| 2026-12-15 | `1f1e4a63b` | Local | docs: add unified PLANS.md tracker |
| 2026-12-15 | `5cf07812e` | Local | fix(core): defer non-DB GameEventScript callbacks to world thread and guard Player cast |
| 2026-12-15 | `3f56889a7` | Local | fix(modules): reject unsupported dynamic module linkage on Windows |
| 2026-12-15 | `7bb6e5786` | Local | fix(scripts): wire 7 missing ScriptObjects lifecycle hooks |
| 2026-12-15 | `2523e63c8` | Local | fix(net): synchronize WorldSocket::m_Session and sniff/movement logging |
| 2026-12-15 | `3e7e48ce4` | Local | fix(scripts): guard map/distance and alive controller in alahthalas |
| 2026-12-15 | `1f4732de9` | Local | fix(sql): add trainer spells for entries 6707 and 80856 (20261215120000_world.sql) |
| 2026-12-15 | `ce0472984` | Local | docs: update PLANS.md with Stage B audit status |
| 2026-12-15 | `ee50a69dd` | Local | fix(quest): saturate 6-bit quest slot counters and advance batch totals |
| 2026-12-15 | `1d4be1bac` | Local | fix(cli): cancel synchronous pipe read on Windows redirected-stdin shutdown |
| 2026-12-15 | `e76937221` | Local | docs: record Stage C quest counter and CLI shutdown fixes |
| 2026-12-16 | `86fa00712` | Local | fix(core): Stage B H1-H13, crash boundaries, async query budget, and runtime fixes |
| 2026-12-16 | `a59cdcf8c` | Local | fix(core): Stage B M1-M7, headless anticheat/Warden guards, spline/spell/inventory fixes, and Quest 6641 SQL |
| 2026-12-16 | `778963b2e` | Local | fix(core): persist guild bank audits and report migration ledger failures |
| 2026-12-16 | `9a00f6f16` | Local | fix(db): harden MySQL reconnects, transaction begin/commit, and worker drain |
| 2026-12-16 | `95f0f2fb3` | Local | fix(player): use REPLACE INTO for character_spell, queststatus, and skills |
| 2026-12-16 | `5ed965a4c` | Local | docs: record Stage 1 database reliability fixes in PLANS and CHANGELOG_HISTORY |
| 2026-12-16 | `fda856476` | Local | fix(pet): serialize Pet::SavePetToDB and use REPLACE INTO character_pet |
| 2026-12-16 | `52a03be6d` | Local | docs(readme): add fork intro and current continuation summary |
| 2026-12-16 | `09032bdac` | Local | fix(spell): guard EffectLanguage with SkillRaceClassInfo and drop High Elf Hunter Darnassian |
| 2026-12-16 | `b8e69b167` | Local | fix(db): resolve empty vendor lists, Dorius Stonetender movement, and orphaned quest 6641 scripts |
| 2026-12-16 | `f4751ab42` | Local | fix(db): use EventAI provided target for healing scripts and drop invalid 478903 |
| 2026-12-16 | `4cfaf0605` | Local | Port Turtle world data and continent behavior |
| 2026-12-16 | `3ce01bae8` | Local | Fix world scripts and validate EventAI targets |
| 2026-12-16 | `a4593a2ff` | Local | Guard character skills and defer headless bot logins |
| 2026-12-16 | `fb228b8d7` | Local | Record slow world update phases and hooks |
| 2026-12-17 | `a6717aaa9` | herzeleid1337 | Reject vendor sales that would discard gold at the balance cap |
| 2026-12-17 | `82b803fab` | herzeleid1337 | Handle an offline mail query that cannot be queued |
| 2026-12-17 | `528b51619` | herzeleid1337 | Match Goblin starting area exploration XP to other starting areas |
| 2026-12-17 | `b5898487e` | herzeleid1337 | Handle vendor inventory requests that arrive after moving away |
| 2026-12-17 | `a833b7dfb` | herzeleid1337 | Treat assigning the current group leader as a no-op |
| 2026-12-17 | `2c9a8bd8b` | herzeleid1337 | Guard waypoint resets and invalid-auction item returns |
| 2026-12-17 | `d3e9aa831` | herzeleid1337 | Clarify Touch of Zanzil, keep Rift Tear tradeable, and reopen the Reserve Gate |
| 2026-12-17 | `dd31fb562` | herzeleid1337 | Restore Withered Cross, Zalsu the Wanderer, and Syndicate vendor stock |
| 2026-12-17 | `a9d9584a6` | herzeleid1337 | Record the Herzeleid donor audit and port dispositions |
| 2026-12-17 | `f2ea736c3` | Local | Port class trainer flags and original spell lists |
| 2026-12-17 | `ce4d5ada1` | Local | Restore missing trainer and stable master services |
| 2026-12-17 | `3055a5bd8` | Local | Correct trainer spell levels from the donor |
| 2026-12-17 | `d717ca973` | Local | Correct trainer costs and Grizzie Plate Mail |
| 2026-12-17 | `1f87afc8a` | Local | Add Horde barbershop chairs and mirrors |
| 2026-12-17 | `03abbfa29` | Local | Restore the Tonk pet after control ends |
| 2026-12-17 | `84b33ed9c` | Local | Fix vmap extractor archive failure reporting |
| 2026-12-17 | `ceb454d75` | Local | Read .mdl gameobject displays in the vmap extractor |
| 2026-12-17 | `6a845c60d` | Local | Emit drawn WMO doodad sets in the vmap extractor |
| 2026-12-17 | `271986251` | Local | Publish transmog templates only after the insert succeeds |
| 2026-12-17 | `a0a4af85e` | Local | Notify channel modules only for delivered messages |
| 2026-12-17 | `d38fb459c` | Local | Build revision header in the configured build directory |
| 2026-12-17 | `b8241bf3f` | Local | Handle character-screen idle timer rollover |
| 2026-12-17 | `6d360be97` | Local | Report malformed module configuration lines |
| 2026-12-17 | `1c36cb65a` | Local | Allow module map scripts to supply instance data |
| 2026-12-17 | `22319297b` | Local | Add cancellable module chat hook with world-thread routing |
| 2026-12-17 | `0d2b7e776` | Local | Route weather changes to map module scripts |
| 2026-12-17 | `a729c82bc` | Local | Fire the gameobject spawn event once per spawn |
| 2026-12-17 | `36cc881e0` | Local | Record pre-hardfork ports, extractor fixes, and module hooks in plans and changelog |
| 2026-12-17 | `6ed03a1f6` | mserajnik | Restore Duln Ashtotem stable-master service |
| 2026-12-17 | `397cfd339` | mserajnik | Dispatch first-login scripts after login scripts |
| 2026-12-17 | `c828cabdd` | mserajnik | Fire battleground module hooks at match start and end |
| 2026-12-17 | `f94991960` | Local | docs: record Duln stable service and Eluna hook timing |
| 2026-12-17 | `ca10d22d5` | Local | docs: consolidate plans, audits, and history masters |
| 2026-12-17 | `dc754304d` | herzeleid1337 | Fix Shaman raid and PvP set bonuses |
| 2026-12-17 | `42c470be6` | herzeleid1337 | Apply Echoed Thunder damage in the same server tick |
| 2026-12-17 | `055bcd9f5` | herzeleid1337 | Fix Warrior raid and AQ20 set bonuses |
| 2026-12-17 | `51763d79c` | Local | Use C++14 std::min/std::max in GetEarthenBulwarkAbsorbPct |
| 2026-12-17 | `fc721d46c` | Local | docs: add verify_docs/verify_all preflight and record Herzeleid audit & ports |
| 2026-12-17 | `1b0283f0d` | Local | ci: remove upstream ci-build.yaml that fails on Turtle 1.18.1 pushes |
| 2026-12-17 | `a7cada272` | Local | tools: add local verify_compat.py and audit-and-port-checklists.md |
| 2026-12-17 | `c87c99e51` | Local | docs: enforce strict 1:1 commit-by-commit rule in AGENTS.md |
| 2026-12-17 | `82f156ecb` | Local | docs: record Archive workflow audit and split compat/CI commits |
| 2026-12-17 | `4d502233f` | Local | Fix Gizelton caravan: guard re-adding Cork to a creature group |
| 2026-12-17 | `c2cb40f17` | Local | chore(config,docs): disable GM.CheatGod by default and queue DB cleanup plan |
| 2026-12-17 | `bb898cc89` | Local | docs: add Criticality column to AUDITS.md tables |
| 2026-12-17 | `b779de5ea` | Local | tools: expect Criticality column in verify_docs.py |
| 2026-12-17 | `4cbd931c1` | herzeleid1337 | Restore Herzeleid world spawns and missing trainer lessons |
| 2026-12-18 | `e9a5c2a25` | Local | Mage: scale Accelerated Arcana cooldowns with cast-speed modifiers (#374) |
| 2026-12-18 | `c02756c1c` | TortoiseWoW | World: restore OfferRewardText and RequestItemsText from TurtleWoW f2f3ee75e (#82) |
| 2026-12-18 | `78008db61` | Local | Scripts: support map-wide SCRIPT_COMMAND_TALK via DoOrSimulateScriptTextForMap (#597) |
| 2026-12-18 | `4a9bc84be` | Local | CMake: sanitize legacy -DPREFIX before project() to fix compiler detection (#529, #534) |
| 2026-12-18 | `45ad80b90` | herzeleid1337 | World: recover Naxxramas T3 disenchant templates 50/51/52 (#208) |
| 2026-12-18 | `cc67b5617` | Local | MoveMap: add reentrant navmesh read/write guards and decouple terrain locks (#373) |
| 2026-12-18 | `56cfe1140` | Local | Trade: guarantee atomic pair commit before completion and order bot logout (#646) |
| 2026-12-18 | `94ea71b25` | Local | Database: fence character persistence on failed or ambiguous transactions (#646) |
| 2026-12-18 | `5c5ad4775` | Local | SQL: convert active character persistence tables to InnoDB (#646) |
| 2026-12-18 | `4990ce953` | Local | AuctionHouse: guard auction and item maps against concurrent query/mutation (#497) |
| 2026-12-18 | `71f46b98e` | Local | Player: serialize pet deletion in DeleteFromDB and clean orphan pet rows (#339) |
| 2026-12-18 | `0b884e127` | Local | Pet: validate owner class in Pet::LoadPetFromDB (#339) |
| 2026-12-18 | `9b86e074a` | Local | Combat: preserve pet owner tap across pet death/resummon (#541) |
| 2026-12-18 | `063eddb2a` | Local | CMake: fix Windows OPENSSL_INCLUDE_DIR and include order (#485) |
| 2026-12-18 | `40542f919` | Local | Touch of Zanzil: complete remaining quest translations |
| 2026-12-18 | `d72361bbf` | TortoiseWoW | Rogue: restore Blackjack Rank 2 proc event (14094) |
| 2026-12-18 | `d896ff7c2` | Local | Transmog: keep a replica another item still references |
| 2026-12-18 | `0486122c6` | Local | docs: add TortoiseWoW open-issue remediation plan |
| 2026-12-18 | `087f8a483` | Local | Database: auto-apply core SQL migrations on startup |
| 2026-12-18 | `65984f57b` | Thorsten42 | TortoiseWoW: Hands do not replace the paladin's Blessing |
| 2026-12-18 | `11af966af` | Local | SQL: mark resistance and emote migrations as turtle-dump on top |
| 2026-12-18 | `56849286f` | Local | SQL: make logs.sql schema idempotent without DROP TABLE |
| 2026-12-18 | `21c86eaeb` | Local | World dump: allow main branch and pin input SHA-256s in build_dump.sh |
| 2026-12-18 | `91041f80c` | herzeleid1337 | World: correct Pyroblast and Mortal Strike trainer costs |
| 2026-12-18 | `aa27d266f` | herzeleid1337 | World: restore Grizzie, Mayten, Amri, and Wizette trainer lessons |
| 2026-12-18 | `579331349` | herzeleid1337 | World: restore Alah'Thalas trainer lessons |
| 2026-12-18 | `796d8f419` | herzeleid1337 | World: restore missing class trainer lessons across the world |
| 2026-12-18 | `1726c6cca` | herzeleid1337 | World: restore Maris Granger's default greeting |
| 2026-12-18 | `48459e6f8` | herzeleid1337 | World: restore Stormwind trainer gossip and holiday conditions |
| 2026-12-18 | `19dd4ceb0` | herzeleid1337 | World: shorten Stormwind City Guard 79857 patrol |
| 2026-12-18 | `abc7aafea` | herzeleid1337 | World: shorten Stormwind City Guard 79859 patrol |
| 2026-12-18 | `fbf7acf18` | TortoiseWoW | Scripts: restore separate allocation for Lard's Picnic Basket script |
| 2026-12-18 | `479ddca9f` | TortoiseWoW | World: teach Gemology from The Final Cut reward (#681) |
| 2026-12-18 | `3dac0028b` | TortoiseWoW | World: restore Cho'Rush equipment templates (#620) |
| 2026-12-18 | `072b6dde1` | TortoiseWoW | World: restore Ironband excavation spawns (#554, #579) |
| 2026-12-18 | `25ec4e90a` | TortoiseWoW | Scripts: limit beached sea remains grants to original quests (#547) |
| 2026-12-18 | `475da9f53` | TortoiseWoW | Scripts: credit Shadowforge Cage interaction for quest credit (#556) |
| 2026-12-18 | `caf2adebf` | Local | World: spawn Frosty in five capital cities for Winter Veil (#688) |
| 2026-12-18 | `14bb76fac` | Local | World: add Moonfeather's missing Farstride spawn (#572) |
| 2026-12-18 | `a84fffbaf` | Local | World: remove stray Totemic Recall lessons from non-shaman trainers |
| 2026-12-18 | `6598419b5` | `Local` | docs: record Phase 3 remaining fixes and runtime performance |
| 2026-12-18 | `1bc3cbba4` | `Local` | docs: correct module SQL auto-updater status in port docs |
| 2026-12-18 | `cc84046b6` | `Local` | World: repair double-encoded non-English texts (#662) |

| 2026-12-17 | `47a68e51e` | `Local` | docs: record Criticality column alignment in CHANGELOG_HISTORY.md |
| 2026-12-17 | `a514090f6` | `Local` | fixup! docs: add Criticality column to AUDITS.md tables |
| 2026-12-17 | `01cb44b0d` | `Local` | docs: record Herzeleid world data port and verification |
| 2026-12-18 | `8284438bd` | `Local` | docs: record Phase 0 open-issue verification and fixes |
| 2026-12-18 | `4c2a801d4` | `Local` | docs: record Phase 1 critical fixes, #538 barbershop, and server verification |
| 2026-12-18 | `a43bf8dfd` | `Local` | docs: record #208 / C10 Naxxramas T3 disenchant migration |
| 2026-12-18 | `7577a132f` | `Local` | docs: record Thorsten42 delta import and migration auto-update restore |
| 2026-12-18 | `ca0947a3d` | `Local` | docs: record repack build, SQL state, and startup verification |
| 2026-12-18 | `535824e50` | `Local` | docs: record Phase 2 fixes, repack build, and 1,164-bot verification |
| 2026-12-18 | `adc95b8ae` | `Local` | docs: record Herzeleid trainer, gossip, and patrol SQL ports |
| 2026-12-18 | `83dc5e599` | `Local` | docs: record Phase 3 content fixes and Hinterlands shutdown crash |
| 2026-12-18 | `4d71ae5e7` | `Local` | docs: record Phase 4 GitHub-issue batch and end-stage queue |
2026-12-19 | `170cc88e6` | herzeleid1337 | Core: attribute pet kill loot to the player owner
2026-12-19 | `0642532d4` | herzeleid1337 | World: restore the High Elf Refugee and Shadowforge Cage escape
2026-12-19 | `d7b7ffb98` | herzeleid1337 | Rogue: stop Sap and Blind from triggering weapon procs
2026-12-19 | `7639f77e5` | herzeleid1337 | Rogue: fix Blackjack stealth and debuff application
2026-12-19 | `e2ed0ff9e` | herzeleid1337 | Mage: sync Arcane Missiles duration with Accelerated Arcana
2026-12-19 | `a562edf92` | herzeleid1337 | Core: use the default Greeting, <name>. gossip text
2026-12-19 | `64ef39600` | herzeleid1337 | World: restore Bloodsail reputation loss for quest 9259
2026-12-19 | `e0dbd40a7` | herzeleid1337 | World: raise the outdoor Naxxramas model above Plaguewood (#522)
2026-12-19 | `10b62183d` | herzeleid1337 | World: restore missing loot references and drop probabilities (#484)
2026-12-19 | `effab2b3d` | herzeleid1337 | World: restore Taeldras Seastrider's Alah'Thalas spawn
| 2026-12-19 | `3309be3d9` | `Local` | Add migration index V2 and human-readable catalogue tooling |

## Verification summary (observed records only)

- **2026-12-19 local migration-index commit:** `3309be3d9` records the verified migration-index V2 and catalogue implementation plus acceptance report; prior verification evidence remains current (472 tests OK, docs verify exit 0 in 106.7 s, verify_all 5/5 in 145.4 s, no SQL/src changes). Commit is local, not pushed; MariaDB/CI runtime unexecuted.

- **2026-12-19 catalogue review remediation and final verification:** `docs generate` exit 0 in 1,129.8 s -> 6,951 owned files + manifest (6,952 files, 1,306,863,994 bytes; 1,294 migration reports, 11 category reports, 272 operation pages, 5,234 migration section pages, 90 candidate pages, 41 supersession pages, 7 top-level reports, 0 transactions); `docs verify` exit 0 in 106.7 s; `mi.py check` exit 0 in 48.88 s; full default suite 472 tests OK in 66.971 s (1 skipped slow opt-in); `verify_docs.py` exit 0; `git diff --check` exit 0; no SQL/src changes. A16 PASS WITH RESIDUAL RISKS; catalogue review initial FAIL findings fixed and re-verified; MariaDB/CI runtime unexecuted.

- **2026-12-19 human-readable migration catalogue addendum:** `docs generate` exit 0 in 1,023.5 s produced 6,951 owned files + manifest (6,952 files, 1,236,559,199 bytes; 1,294 migration reports, 11 category reports, 272 operation pages, 5,234 migration section pages, 90 candidate pages, 41 supersession pages, 7 top-level reports, 0 transaction pages); `docs verify` exit 0 in 51.9 s; 468-test default suite OK in 114.152 s (1 skipped slow opt-in test); `verify_docs.py` exit 0 in 65.7 s; `git diff --check` exit 0; no SQL/src changes. Independent reviews pending; MariaDB/CI runtime unexecuted.

- **2026-12-19 Herzeleid 1992010/a5b8d75 port (`170cc88e6`, `0642532d4`, `d7b7ffb98`, `7639f77e5`, `e2ed0ff9e`, `a562edf92`, `64ef39600`, `e0dbd40a7`, `10b62183d`, `effab2b3d`):** audit covered 23 + 5 donor files; five migrations (`20261219010000`-`20261219010400`) applied twice on disposable and live MariaDB with stable rows (quest 9259 -500, gameobject 45843 z 250, 133 reference rows, flattened groups 0, creature 62097 spawn 1, High Elf Refugee near cage 1); backup `vmangos-test-builds/herzeleid-world-before-20261219.sql`; `build-server.bat` Release x64 exit 0; live run reached `World initialized.` in 110.0s (`SERVER STARTUP TIME: 1m47s`), monitor exit 0 with only known `RNDBOT541050` error, clean shutdown exit 0; `verify_all.py` passed 5/5 (47/47 tests) after docs update. Optional in-game content probes remain.

- **2026-12-18 post-push tracking refresh and donor re-check:** documentation-only update; verified ledger coverage, donor HEADs, and 95 open upstream GitHub issues; validation limited to `verify_docs.py` and `git diff --check`; no source/SQL/config/build changes.

- **2026-12-18 Phase 4 GitHub-issue batch (`cc84046b6`):** `verify_compat.py` passed; `20261218170500_world.sql` applied twice on local `mangos` MariaDB (including re-run after deleting the ledger row) with stable rows; 0 double-encoded hits remain outside excluded `locales_broadcast_text` (5 false positives untouched); repack build/link/deploy exit 0 with 0 errors (34 warnings); monitored 1,180-bot run ready in 102.1s with medians turn late 845 ms / core 34 ms / 789 us per turn vs immediate prior 1,108-bot baseline 480/31/588 (flagged as larger-pool load/variance; turn-late and us/turn inside earlier 1,000+ ranges 480-1,099 ms / 588-1,015 us, coreMs 34 inside earlier 21-53 ms observations), exit 0, no crash; `DBErrors.log` only pre-existing runtime lines (spell 14094 rank note, vendor entry 91292 empty item list, EventAI CONDITION 57011 type 9 with pet target). Due-turn load was higher than the prior run (670-843 vs 306-680 due turns); the text-only SQL change adds no bot loop, lock, polling, or memory overhead.

- **2026-12-18 Phase 3 remaining fixes (`caf2adebf`, `14bb76fac`, `a84fffbaf`):** three migrations applied twice on local `mangos` MariaDB (5 Frosty + 5 event links; 2 Moonfeather; 0 non-shaman / 12 shaman 47340); repack build/link/deploy 0 errors; monitored 1,108-bot run ready in 123.1s with median turn-late 480 ms / core 31 ms / 588 us per turn, clean exit 0, no crash; `DBErrors.log` known spell 14094 note only; held items remain documented in PLANS/AUDITS.


- **2026-12-18 Phase 3 content fixes and Hinterlands shutdown crash (`fbf7acf18`, `479ddca9f`, `3dac0028b`, `072b6dde1`, `25ec4e90a`, `475da9f53`):** Release rebuild passed; fixed run reached `World initialized.` in 1m36s with 1,128 bots and exited 0 after console shutdown with no new heap-corruption dump. All three migrations applied twice with expected rows; `verify_all.py` passed 5/5 stages (47/47 tests) before commit. In-game content probes and matched bot performance baseline remain pending.

- **2026-12-18 repack build, SQL state, and startup verification (`21c86eaeb` / binary `11af966af14bff234020`):** Repack `build-server.bat` compiled/linked/deployed Release x64 `mangosd.exe` and `realmd.exe` with 0 errors (`phase2-repack-build2.log`, 287 warnings); core migrations 0 missing (world 1234, characters 22, logon 11, logs 7); module SQL `mod-twow-item-level-scaling` `001`–`003` auto-applied; server reached `World initialized.` (2m26s) and stayed alive >5 minutes with bots active, no crashes/Windows Application Error events. Non-fatal: unmanaged `RNDBOT541050`, known `DBErrors` spell 14094 note, two runtime script/item log lines.
- **2026-12-18 migration auto-update restore, Thorsten42 Hands import & SQL markers (`087f8a483`, `65984f57b`, `11af966af`):** initially source/doc edits only per maintainer instruction; build and startup verification completed afterward (see entry above).

- **2026-12-18 Phase 2 fixes (`4a9bc84be`, `78008db61`, `c02756c1c`, `e9a5c2a25`):** `20261218122000_world.sql` & `20261218122100_world.sql` applied 2x cleanly on MariaDB; repack `build-server.bat` passed (`build_exit=0`); server ran ~10m with 1,164 live TortoiseBots (`coreMs=36–53 ms`, zero crashes); all DeepSeek audits passed; `verify_all.py` run at completion.

- **2026-12-18 Phase 1 critical fixes (`063eddb2a`..`cc67b5617`) & `#538` barbershop (`c902ad9`):** `20261218090000_characters.sql` ran 2x cleanly on MariaDB (121 InnoDB tables); repack `build-server.bat` compiled/deployed cleanly; server ran ~13.5m with 1,058 live TortoiseBots (`coreMs=21–38 ms`, zero crashes); 4 DeepSeek audits passed; `verify_all.py` run at completion.

- **2026-12-18 Phase 0 open-issue verification (`d896ff7c2`, `d72361bbf`, `40542f919`):** repack `build-server.bat` compiled/linked `mangosd.exe`/`realmd.exe` with 0 errors (log `vmangos-test-builds\phase0-repack-build.log`); disposable MariaDB port 33471 applied both new world migrations twice and verified rows/translations; `verify_compat.py` passed; `verify_all.py` run at completion. In-game probes for Phase 0 candidates remain pending; #208 remains partial C10, #609 needs vmaps/mmaps rebuild, #538 has duplicate module hook.

- **2026-12-17 TortoiseWoW open-issue dossiers & remediation plan (documentation only):** evidence collection produced 471 dossiers and 95-issue triage; verification is limited to documentation/link checks and `git diff --check`. No core source/SQL/config changed and no builds were run for this triage/plan.

- **2026-12-17 Repack build & preflight (`51763d79c`–`fc721d46c` + local compat/CI cleanup):** `build-eluna-excluded` Release `mangosd.exe` and `Turtle wow server vmangos\build-server.bat` (`build-tortoisebots` with `TortoiseBots` `d6a15c5dd` + 16 active `mod-*` static modules) both compiled and linked with 0 errors; `python -B docs/turtle-port/verify_all.py` passed all 5 stages (47/47 unit tests). Live MariaDB migration run and in-game probes remain pending.

- **2026-12-17 Herzeleid Shaman/Warrior/Echoed Thunder ports:** `dc754304d`, `42c470be6`, `055bcd9f5` landed; this docs tracking update records `git diff --check -- docs/` clean; compile/link and SQL runtime checks are recorded separately once observed.
- **2026-12-17 docs revamp:** documentation-only change; verification is limited to document/link checks and `git diff --check` (run at completion). No code/SQL/config edits and no builds were run for this revamp.
- **Pre-hardfork / Herzeleid batch records:** prior history records disposable MariaDB application/reapplication, Release builds, 11 port contract tests, and snapshot checker passing; in-game probes remain pending. Do not treat those as fresh verification of later commits.
- **Stage 1 2026-12-16:** `git diff --check` and out-of-tree Release build succeeded per prior docs.
- **World-data `20261216231000`:** staging apply/rerun, data contract tests, snapshot check, Release build passed per prior docs; in-game teleport/dialogue/combat verification open.

## How to update this file

1. After each substantive commit in `core`, prepend a dated entry under `## Timeline` and append a row to the complete ledger with the normalized source category and donor SHA when applicable. Administrative updates that only record an already tracked change may be batched by the integration agent without recursive history entries; record a substantive commit's verified SHA in a follow-up update, never inside the commit itself.
2. If a change implements an audit finding, link the audit ID from [AUDITS.md](AUDITS.md) and update the candidate status.
3. If the commit changes a plan stage, update [PLANS.md](PLANS.md).
4. For donor audits or import scans, append to [AUDITS.md](AUDITS.md); commit landing entries belong here.
