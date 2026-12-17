# Turtle WoW VMaNGOS Core (`core`) — Master Implementation & Remediation Plans

> **Single master file:** Every `core` implementation, import, remediation, and verification plan is recorded here. Do not create separate per-plan Markdown files.
> **Companion masters:** Donor/provenance audits and import candidates live in [AUDITS.md](AUDITS.md). Landed commits and change history live in [CHANGELOG_HISTORY.md](CHANGELOG_HISTORY.md).
> **Reality rule:** Record only observed status and evidence. Keep `PLANNED`, `ACTIVE`, `PARTIAL`, `DONE`, `DEFERRED`, and `EXCLUDED` distinct. Never claim build, runtime, database, or in-game verification that was not observed.
> **Read-only reference:** `C:\Users\Admin\AntigravityProfiles\Projects Twow\Turtle wow core\tortoise-wow-original-dev` is strictly read-only for Turtle WoW custom content (spells, talents, items, creatures, quests, encounters). `vmangos-original-dev` is the read-only upstream reference.

## Overview

| Field | Observed state |
| :--- | :--- |
| Target repository | `Ildourol/core` — `github.com/Ildourol/core.git` |
| Working checkout | `core` — branch `main` at `f94991960` (`f94991960` = `docs: record Duln stable service and Eluna hook timing`), 2026-12-17 |
| Upstream base | `origin/development` merge-base `5793125fc` (= `vmangos-original-dev` `development`); fork range `origin/development..HEAD` = 501 commits |
| Origin/main | `origin/main` at `fb228b8d7` (469 fork commits); `origin/main..HEAD` = 32 local commits on 2026-12-17 |
| Upstream drift | fetched `origin/development` at `6ac8a74f1` is 4 commits ahead of base and unmerged: `0b25313bd`, `4caac33c7`, `89a0aefe4`, `6ac8a74f1` |
| Working tree note | A concurrent core commit batch landed during the 2026-12-17 revamp: `6ed03a1f6` restored Duln Ashtotem's stable-master service (`sql/migrations/20261217101700_world.sql`, mserajnik `46aecdc`), `397cfd339` dispatched first-login scripts, `c828cabdd` fired battleground module start/end hooks, and `f94991960` recorded them in docs. The documentation revamp did not author those commits. |
| Last planning update | 2026-12-17 — tracking revamp baseline |

### Source categorization rule

Categorize donor work by the **normalized repository author/owner** from the remote URL/branch, not by the checkout folder name or shared repo slug (`tortoise-wow` is shared by multiple owners; `vmangos` is shared by `Thorsten42` and upstream).

| Normalized author / category | Local checkout aliases | Remote / branch | Observed HEAD (2026-12-17) | Role |
| :--- | :--- | :--- | :--- | :--- |
| `Ildourol` (target) | `core` | `github.com/Ildourol/core` — `main` | `f94991960` | Active target |
| `vmangos` (upstream) | `vmangos-original-dev` | `github.com/vmangos/core` — `development` | `5793125fc` | Read-only upstream baseline |
| `tortoise-wow` (original) | `tortoise-wow-original-dev` | `github.com/tortoise-wow/tortoise-wow` — `1181dev` | `a4972d9` (2026-11-09) | Read-only Turtle custom-content reference |
| `herzeleid1337` | `herzeleid1337-twow-dev` | `github.com/herzeleid1337/tortoise-wow` — `dev` | `8219e2a` (2026-12-17; new commit `Echoed Thunder` — not yet audited against core) | Donor fork; prior audit baseline `fd7eec0` |
| `mserajnik` | `mserajnik-twow-pre-hardfork` | `github.com/mserajnik/tortoise-wow` — `pre-hardfork` | `7b70b45` (2026-12-06) | Donor fork |
| `Thorsten42` | `Thorsten42-updated`, `vmangos-Thorsten42-tortoise-1181` | `github.com/Thorsten42/vmangos` — `tortoise-1181` | `c2b2359b2` (2026-12-16) / older snapshot `0a21cf37e` | Donor branch/series source |
| `comfycraft` | `comfycraft-source-main` | `github.com/aloofbit/comfycraft-source` — `main` | `a0889b3` (2026-12-09) | Cross-core audit donor |
| `T-imothy` | `tortoise-wow-T-imothy-playerbots` | `github.com/T-imothy/tortoise-wow` — `mantech-turtle` | `0fb4d7c3` (2026-09-25) | Cross-core/playerbots donor |
| `Shyalya` | `twow-playerbots-Shyalya` | `github.com/Shyalya/tortoise-wow` — `playerbots-integration-gh` | `deada5f3` (2026-09-11) | Cross-core/playerbots donor |
| `ileboi` / `ileboii` | `vmangos-ileboi-playerbots` | `github.com/ileboii/core` — `vmangos-ike3-playerbots` | `27fad4e80` (2026-10-23) | Cross-core/playerbots donor |

## Plan register

| Plan ID | Status | Scope | Source / donor | Summary and next check |
| :--- | :--- | :--- | :--- | :--- |
| **CORE-P01** | **PARTIAL** — committed, validation pending | Pre-hardfork trainer/stable/barbershop/Tonk/vmap/revision-header/idle-rollover/module-config/transmog/channel batch | `mserajnik` (`1983056`, `46aecdc`, `bab2dcc`, `2ffa85a`, `0ebeb9f`, `bc91cd7`, `3085cf8`, `ab277c7`), vmap candidates, local module hooks | Landed in local commits `f2ea736c3`–`36cc881e0` plus `6ed03a1f6`, `397cfd339`, `c828cabdd`, `f94991960` (2026-12-17). Validate new world migrations on disposable schema and probe trainers, barbershop chairs/mirrors, Tonks, Duln stable service, extractor, and module hooks when runtime verification is authorized. Do not record runtime success without observed evidence. |
| **CORE-P02** | **PARTIAL** — core hooks landed; module follow-up open | Eluna module gaps and generic core hooks | `mod-twow-eluna` + local generic hooks | Core generic hooks landed in `1c36cb65a`, `22319297b`, `0d2b7e776`, `a729c82bc`, `397cfd339`, `c828cabdd`: instance data, cancellable chat/world-thread routing, weather, single GameObject spawn/respawn event, OnFirstLogin dispatch after OnLogin, battleground match start/end hooks. Module-side follow-up remains: OnFirstLogin/GameObjectSpawn hook wiring, map-leave timer release, startup-only `Eluna.Enabled`, map thread-limit clamping, removal of packet bridges. Keep `Eluna.Enabled = 0` until validated. |
| **CORE-P03** | **PARTIAL** — Stage 1–2 DONE, Stage 3 PLANNED | Database reliability, save recovery, transactional storage | Local core fixes + `core` char SQL + `vmangos-ileboi-playerbots` / `T-imothy` / `Shyalya` audit patterns | Stage 1 (connection recovery, transaction guards, `REPLACE INTO` saves) DONE 2026-12-16; Stage 2 (orphan cleanup serialization) DONE in TortoiseBots (`f5e1ac12d`). Next: restored-copy verification at 1,000-bot load and evaluate `MyISAM` → `InnoDB` + bounded deadlock retry; never replay ambiguous lost `COMMIT`. Pet save serialization + `REPLACE INTO character_pet` landed (`fda856476`). |
| **CORE-P04** | **DONE 2026-12-16** | Solo realm maintenance M2/M3 | Local (solo GM realm maintenance) | M2: queue persistence of existing guild-bank unlock audit entry through normal save path (mark dirty on audit entry). M3: treat failed module migration ledger write as startup failure and log that migration SQL already ran. Recorded in history entry `2026-12-16 — Guild-bank audit log and module migration registration`. |
| **CORE-P05** | **PLANNED** | Transaction error-handling save-latency evaluation (C1) | Local | Gate transaction error-handling changes on an isolated baseline and candidate save-latency comparison at usual bot load. Table-engine changes outside this work. |
| **CORE-P06** | **ACTIVE** — audit recorded; residuals pending | Herzeleid donor audit and import | `herzeleid1337` (`herzeleid1337-twow-dev` `dev`; prior baseline `fd7eec0`, current `8219e2a`) | 9 herzeleid-attributed core commits landed (8 ports `a6717aaa9`–`dd31fb562` + audit bookkeeping `a9d9584a6`). Residuals/remaining candidates recorded in [AUDITS.md](AUDITS.md): group-roll award ownership/deferred corpse cleanup, Whitemane/Mograine corpse loot lock (`0ad33b4`), proc probe deltas, trade gold-cap caller-cancel, and other candidates listed there. Re-audit `8219e2a` (2026-12-17) before importing. |
| **CORE-P07** | **PLANNED** | Upstream VMaNGOS sync | `vmangos` `origin/development` (`6ac8a74f1`) | 4 upstream commits ahead of merge-base `5793125fc` are unmerged: `0b25313bd` (creature resistances), `4caac33c7` (bct 4137 emote), `89a0aefe4` (resistance migration compatibility), `6ac8a74f1` (old-patch melee procs). Choose rebase/cherry-pick strategy with maintainer; keep Turtle behavior and world-data policy. |
| **CORE-P08** | **ACTIVE / DEFERRED items** | Held-back world content, module SQL follow-up, Navigation Grid | `tortoise-wow` original, `mserajnik`, local world dump | `sql/turtle/heldback/scripts.sql` currently holds 40 script-name rows (30 creature_template / 4 gameobject_template / 3 spell_template / 3 item_template) + 129 dependent INSERT rows; 35 tracked migrations marked `-- turtle-dump: on top`, 5 `converter`, 45 unmarked (85 tracked Dec 2026 migrations at `f94991960`). Follow-ups: reconcile held-back world content with runtime callers; validate `20261216231000` in game (Seer Wiserunner, Mazthoril teleports, 8 EventAI spells); evaluate module SQL enabled-module filter and file-level transaction design; Navigation Grid (`mserajnik 134e696..7b70b45`) deferred on solo realm (keep Detour default/MMaps/off-mesh links/Tel'Abim fallback). |
| **CORE-P09** | **DONE 2026-12-17** | Tracking documentation revamp | Local documentation work | Replaced old plan/history/ledger presentation with continuous `PLANS.md`, `AUDITS.md`, and `CHANGELOG_HISTORY.md`; preserved raw ledger statistics and audit summaries in [AUDITS.md](AUDITS.md); recorded 501-commit fork ledger with normalized source categories. No code/SQL/config changed by this docs work. |

## Completed plan stages

| Plan ID | Status | Scope | Source / donor | Evidence / notes |
| :--- | :--- | :--- | :--- | :--- |
| **CORE-DONE-A** | **DONE** | Stage A — Core Concurrency, Memory & Correctness (items 1–6) | Local core stabilization (`b57c0e881`, `b81cfd7e2`, `fbc1d8b6a`, `9212b6264`) | Singleton guard, `CoordPair` value return, steep-slope path failure, `noexcept` packet moves, bitwise liquid flags, `Petition::m_team` init, `SkipUpdates` clamp 99999. Prior docs recorded applied/built/deployed. |
| **CORE-DONE-B** | **DONE 2026-12-16** | Stage B — Core, Module Hooks & TWow Audit Remediation (`C2–C5`, `H1–H13`, `M1–M7`) | Local audit remediation (`86fa00712`, `a59cdcf8c`) | Critical/high/medium findings fixed per prior docs; includes 7 ScriptObjects hook dispatches, `ScriptRegistry` fixes, atomic flags, AuthSocket UAF fix, Chat mutex, channeled aura guards, BG/guild-bank fixes. |
| **CORE-DONE-C** | **DONE 2026-12-16** | Stage C — 6-bit quest counter & Windows CLI shutdown hang | Local + references `comfycraft-source-main` `4ef215b`/`c704fb8`, `tortoise-wow-original-dev` `a4972d9` | `Player::PackQuestSlotCounter` saturation/batching; redirected-stdin CLI shutdown via `CancelSynchronousIo`. Mailbox cutoff, pet ordering, WMO/world SQL deferred. |
| **CORE-DONE-D1** | **DONE 2026-12-16** | Stage D Stage 1 — DB connection recovery, transaction guards, idempotent saves | Local | `DatabaseMysql.cpp`, `SqlOperations.cpp`, `Database.cpp`, `SqlDelayThread`, `Player.cpp`; prior docs recorded `git diff --check` and out-of-tree Release build success in `vmangos-test-builds/build-tortoisebots`. |
| **CORE-DONE-M** | **DONE 2026-12-16** | Pre-hardfork focused ports (committed batch) | `mserajnik`, local | Commits `f2ea736c3` through `36cc881e0` in `origin/main..HEAD`; see [CHANGELOG_HISTORY.md](CHANGELOG_HISTORY.md). Runtime validation remains under CORE-P01. |

## Plan timeline (newest first)

### 2026-12-17 — Tracking revamp, Herzeleid audit bookkeeping, pre-hardfork batch and module hooks
- **Source:** read-only DeepSeek baseline audits + local docs work; local core commits at HEAD include `f2ea736c3`–`36cc881e0` plus concurrent commits `6ed03a1f6`, `397cfd339`, `c828cabdd`, `f94991960` (adapted from mserajnik `46aecdc`, `3085cf8`, `ab277c7`).
- **Plans changed:** initialized `CORE-P01`–`CORE-P09`; recorded pre-hardfork batch as committed/validation-pending, Eluna/OnFirstLogin/battleground generic hooks landed with module gaps open, tracking revamp done. Baseline scan captured source/SQL provenance in [AUDITS.md](AUDITS.md).

### 2026-12-16 — Stage 1 database reliability, world DB fixes, guild-bank audit/migration failure
- **Plans changed:** Stage D Stage 1 DONE; M2/M3 DONE; Stage D Stage 3 remains PLANNED; world-data verification `20261216231000` pending. Landed commits: `fda856476`, `5ed965a4c`, `b8e69b167`, `f4751ab42`, `3ce01bae8`, `778963b2e`, `86fa00712`, `a59cdcf8c`, etc.

### 2026-12-15 — Stage B/C fixes, MapContinent deadlock, multithreading hardening
- **Plans changed:** Stage B/C DONE; database/multithread follow-ups queued. Landed commits include `eb6cd94c4`, `5a4e0c8ab`, `e76937221`, `40f9fa24d`.

### 2026-12-14 — Initial VMaNGOS branch, 1:1 Tortoise replay, core stabilization/imports
- **Plans changed:** 145 missing `tortoise-1181` commits replayed 1:1 through `28b44628b`; Eluna hooks, core SQL auto-update experiments, multithreading hardening, and multi-cross-core audit fixes added. Later stages A–D created.

## Plan policy

- When asked to audit a donor checkout (for example `herzeleid1337-twow-dev`, `mserajnik-twow-pre-hardfork`, `Thorsten42-updated`, `comfycraft-source-main`, `T-imothy`, `Shyalya`, `ileboi`, or the original `tortoise-wow-original-dev`), record findings and import candidates in [AUDITS.md](AUDITS.md) and update this plan register for actionable plans/status changes. Only when commits land, append them to [CHANGELOG_HISTORY.md](CHANGELOG_HISTORY.md) and mark the candidate landed in `AUDITS.md`.
- Keep donor attribution by normalized author/category plus local checkout alias, remote/branch, commit SHA, and evidence.
- Follow the project realm policy and commit-series rules in `AGENTS.md` and `.claude/skills/port-tortoise/SKILL.md`; keep all builds in `vmangos-test-builds`; never edit applied migrations.
- Docs-only changes must not modify source, SQL, config, or build outputs. Validate documentation with the relevant checks and `git diff --check`; never claim runtime/build success without observed output.
