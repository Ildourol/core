# Turtle WoW VMaNGOS Core (`core`) — Master Implementation & Remediation Plans

> **Single master file:** Every `core` implementation, import, remediation, and verification plan is recorded here. Do not create separate per-plan Markdown files.
> **Companion masters:** Donor/provenance audits and import candidates live in [AUDITS.md](AUDITS.md). Landed commits and change history live in [CHANGELOG_HISTORY.md](CHANGELOG_HISTORY.md).
> **Reality rule:** Record only observed status and evidence. Keep `PLANNED`, `ACTIVE`, `PARTIAL`, `DONE`, `DEFERRED`, and `EXCLUDED` distinct. Never claim build, runtime, database, or in-game verification that was not observed.
> **Read-only reference:** `C:\Users\Admin\AntigravityProfiles\Projects Twow\Turtle wow core\tortoise-wow-original-dev` is strictly read-only for Turtle WoW custom content (spells, talents, items, creatures, quests, encounters). `vmangos-original-dev` is the read-only upstream reference.

## Overview

| Field | Observed state |
| :--- | :--- |
| Target repository | `Ildourol/core` — `github.com/Ildourol/core.git` |
| Working checkout | `core` — branch `main` at `055bcd9f5` (`055bcd9f5` = `Fix Warrior raid and AQ20 set bonuses`), 2026-12-17 |
| Upstream base | `origin/development` merge-base `5793125fc` (= `vmangos-original-dev` `development`); fork range `origin/development..HEAD` = 505 commits |
| Origin/main | `origin/main` at `fb228b8d7` (469 fork commits); `origin/main..HEAD` = 36 local commits on 2026-12-17 |
| Upstream drift | fetched `origin/development` at `6ac8a74f1` is 4 commits ahead of base: `0b25313bd`, `4caac33c7`, `89a0aefe4` are covered; only `6ac8a74f1` remains unmerged |
| Working tree note | Concurrent commits landed during the 2026-12-17 revamp: `6ed03a1f6` restored Duln Ashtotem's stable-master service (`sql/migrations/20261217101700_world.sql`, mserajnik `46aecdc`), `397cfd339` dispatched first-login scripts, `c828cabdd` fired battleground module start/end hooks, `f94991960` recorded them, `ca10d22d5` consolidated the initial tracking masters, and `dc754304d`, `42c470be6`, `055bcd9f5` ported the Herzeleid Shaman/Warrior set bonuses and Echoed Thunder tick fix. The current working tree carries uncommitted docs edits to AGENTS.md and docs/PLANS.md, docs/AUDITS.md, and docs/CHANGELOG_HISTORY.md with plain names, Progress/Linked commits tracking, Port Candidates, and the Authors dashboard. The docs revamp did not author code/SQL/config changes. |
| Last planning update | 2026-12-17 — full donor re-audit and Herzeleid Shaman/Warrior/Echoed Thunder ports |

### Source categorization rule

Categorize donor work by the **normalized repository author/owner** from the remote URL/branch, not by the checkout folder name or shared repo slug (`tortoise-wow` is shared by multiple owners; `vmangos` is shared by `Thorsten42` and upstream).

| Normalized author / category | Local checkout aliases | Remote / branch | Observed HEAD (2026-12-17) | Role |
| :--- | :--- | :--- | :--- | :--- |
| `Ildourol` (target) | `core` | `github.com/Ildourol/core` — `main` | `055bcd9f5` (2026-12-17) | Active target |
| `vmangos` (upstream) | `vmangos-original-dev` | `github.com/vmangos/core` — `development` | `5793125fc` | Read-only upstream baseline |
| `tortoise-wow` (original) | `tortoise-wow-original-dev` | `github.com/tortoise-wow/tortoise-wow` — `1181dev` | `a4972d9` (2026-11-09) | Read-only Turtle custom-content reference |
| `herzeleid1337` | `herzeleid1337-twow-dev` | `github.com/herzeleid1337/tortoise-wow` — `dev` | `803a79f` (2026-12-17; prior audit baseline `fd7eec0`) | Donor fork |
| `mserajnik` | `mserajnik-twow-pre-hardfork` | `github.com/mserajnik/tortoise-wow` — `pre-hardfork` | `7b70b45` (2026-12-06) | Donor fork |
| `Thorsten42` | `Thorsten42-updated`, `vmangos-Thorsten42-tortoise-1181` | `github.com/Thorsten42/vmangos` — `tortoise-1181` | `c2b2359b2` (2026-12-16) / older snapshot `0a21cf37e` | Donor branch/series source |
| `comfycraft` | `comfycraft-source-main` | `github.com/aloofbit/comfycraft-source` — `main` | `a0889b3` (2026-12-09) | Cross-core audit donor |
| `T-imothy` | `tortoise-wow-T-imothy-playerbots` | `github.com/T-imothy/tortoise-wow` — `mantech-turtle` | `0fb4d7c3` (2026-09-25) | Cross-core/playerbots donor |
| `Shyalya` | `twow-playerbots-Shyalya` | `github.com/Shyalya/tortoise-wow` — `playerbots-integration-gh` | `deada5f3` (2026-09-11) | Cross-core/playerbots donor |
| `ileboi` / `ileboii` | `vmangos-ileboi-playerbots` | `github.com/ileboii/core` — `vmangos-ike3-playerbots` | `27fad4e80` (2026-10-23) | Cross-core/playerbots donor |

## Current plan

Validate the landed pre-hardfork content on a disposable schema and in game. Finish the Eluna module gaps and keep Eluna disabled pending verification. Review save recovery at the 1,000-bot load target. The 2026-12-17 full donor re-audit landed three Herzeleid ports (`dc754304d`, `42c470be6`, `055bcd9f5`; C6/C15 covered), leaving 13 Herzeleid candidates plus cross-core/playerbot candidates from `Shyalya`, `T-imothy`, `comfycraft`, and `ileboi` to resolve. Mserajnik has two residuals (`c0b8ad8`, `f7bc230`), VMaNGOS has one unmerged upstream commit (`6ac8a74f1`), and held-back world SQL still needs reconciliation. Navigation Grid remains deferred.

## Plan tracker

| Plan | Status | Progress | Port / Source | Scope | Linked commits | Next step | Criticality |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | --- |
| Pre-hardfork content batch & runtime validation | In progress | 70% | mserajnik | Pre-hardfork trainer/stable/barbershop/Tonk/vmap/revision-header/idle-rollover/module-config/transmog/channel batch | `f2ea736c3`, `ce4d5ada1`, `3055a5bd8`, `d717ca973`, `1f87afc8a`, `03abbfa29`, `84b33ed9c`, `ceb454d75`, `6a845c60d`, `271986251`, `a0a4af85e`, `d38fb459c`, `b8241bf3f`, `6d360be97`, `1c36cb65a`, `22319297b`, `0d2b7e776`, `a729c82bc`, `6ed03a1f6`, `397cfd339`, `c828cabdd`, `36cc881e0` | Validate new world migrations on disposable schema and probe trainers, barbershop chairs/mirrors, Tonks, Duln stable service, extractor, and module hooks when runtime verification is authorized; do not record runtime success without observed evidence. | Medium |
| Eluna module integration & core hooks | In progress | 60% | TortoiseWoW | Eluna module gaps and generic core hooks | `1c36cb65a`, `22319297b`, `0d2b7e776`, `a729c82bc`, `397cfd339`, `c828cabdd` | Finish `mod-twow-eluna` gaps (OnFirstLogin/GameObjectSpawn wiring, map-leave timer, startup-only Eluna.Enabled, thread clamp, remove packet bridges) and validate; keep Eluna.Enabled = 0 until validated. | Medium |
| Database reliability & save recovery | In progress | 65% | Local | Database reliability, save recovery, transactional storage; Stage 1 core fixes and pet save landed; TortoiseBots Stage 2 orphan-cleanup serialization done | `9a00f6f16`, `95f0f2fb3`, `fda856476` | Restored-copy verification at 1,000-bot load; evaluate MyISAM to InnoDB and bounded deadlock retry; never replay an ambiguous lost COMMIT. | High |
| Guild-bank audit persistence & module migration registration | Done | 100% | Local | Persist guild-bank unlock audit entries through normal save; treat failed module migration ledger writes as startup failures | `778963b2e` | — | Medium |
| Transaction error-handling latency check | Planned | 0% | Local | Benchmark transaction error-handling save latency under isolated baseline and candidate load | — | Benchmark baseline vs candidate save latency before enabling. | Medium |
| Herzeleid1337 donor import | In progress | 74% | herzeleid1337 | Herzeleid donor audit and import | `a6717aaa9`, `82b803fab`, `528b51619`, `b5898487e`, `a833b7dfb`, `2c9a8bd8b`, `d3e9aa831`, `dd31fb562`, `a9d9584a6`, `dc754304d`, `42c470be6`, `055bcd9f5` | Resolve 13 remaining candidates in AUDITS.md. | Medium |
| VMaNGOS upstream sync | Planned | 0% | vmangos | Upstream sync of unmerged VMaNGOS commit `6ac8a74f1` ahead of merge-base `5793125fc`; `0b25313bd`, `4caac33c7`, `89a0aefe4` already covered | `6ac8a74f1` | Choose rebase/cherry-pick for `6ac8a74f1`. | Medium |
| Held-back world content & Navigation Grid | In progress | 20% | TortoiseWoW | Held-back world content, module SQL follow-up, Navigation Grid | `336c1c570`, `b8e69b167`, `f4751ab42`, `3ce01bae8`, `4cfaf0605` | Reconcile held-back SQL with runtime, validate 20261216231000 in game, keep Navigation Grid deferred. | Medium |
| Tracking docs revamp | Done | 100% | Local | Continuous PLANS/AUDITS/CHANGELOG_HISTORY masters, Port Candidates, and plain-name progress tracking | `ca10d22d5` | — | Medium |
| Herzeleid dungeon and world-data delta | In progress | 100% | herzeleid1337 | Adapted world SQL from `a42a778` | `4cbd931c1` | MariaDB replay and repack compile/link passed. Verify the four patrols, Moonfeather, quest handoff and trainer UI in game. | Medium |

## Completed plans

| Plan | Status | Progress | Port / Source | Scope | Linked commits | Outcome / evidence | Criticality |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | --- |
| Core concurrency, memory & correctness | Done | 100% | Local | Core concurrency, memory, and correctness fixes (Stage A items 1-6) | `dc8c9d9c6` | Singleton guard, CoordPair value return, steep-slope path failure, noexcept packet moves, bitwise liquid flags, Petition::m_team init, SkipUpdates clamp 99999. Prior docs recorded applied/built/deployed; Stage A changes are folded into `dc8c9d9c6`. | Medium |
| Core, module hooks & TWow audit remediation | Done | 100% | Local | Core, module hooks, and TWow audit remediation (Stage B) | `86fa00712`, `a59cdcf8c` | Critical/high/medium findings fixed per prior docs; includes 7 ScriptObjects hook dispatches, ScriptRegistry fixes, atomic flags, AuthSocket UAF fix, Chat mutex, channeled aura guards, BG/guild-bank fixes. | Medium |
| 6-bit quest counter & Windows CLI shutdown hang | Done | 100% | Local | Quest packet counter saturation and redirected-stdin CLI shutdown (Stage C) | `ee50a69dd`, `1d4be1bac` | Player::PackQuestSlotCounter saturation/batching; redirected-stdin CLI shutdown via CancelSynchronousIo. Mailbox cutoff, pet ordering, WMO/world SQL deferred. | Medium |
| DB connection recovery, transaction guards & idempotent saves | Done | 100% | Local | Database connection recovery, transaction guards, idempotent saves (Stage D Stage 1) | `9a00f6f16`, `95f0f2fb3` | DatabaseMysql.cpp, SqlOperations.cpp, Database.cpp, SqlDelayThread, Player.cpp; prior docs recorded git diff --check and out-of-tree Release build success in vmangos-test-builds/build-tortoisebots. | Medium |
| Pre-hardfork focused ports | Done | 100% | mserajnik | Pre-hardfork focused ports (committed batch) | `f2ea736c3`, `ce4d5ada1`, `3055a5bd8`, `d717ca973`, `1f87afc8a`, `03abbfa29`, `84b33ed9c`, `ceb454d75`, `6a845c60d`, `271986251`, `a0a4af85e`, `d38fb459c`, `b8241bf3f`, `6d360be97`, `36cc881e0` | Committed batch in origin/main..HEAD; see CHANGELOG_HISTORY.md. Runtime validation remains under Pre-hardfork content batch & runtime validation. | Medium |

## Plan timeline (newest first)

### 2026-12-17 — Herzeleid dungeon and world-data delta

- **Scope and priority:** Medium. Adapt only the outstanding world data from `a42a778`. Existing dungeon and service coverage is listed in [AUDITS.md](AUDITS.md).
- **Establish the baseline:** Restore the shipped Turtle archive and apply core migrations in name order on disposable MariaDB under the prescribed test workspace. Compare against original Turtle, the donor before and after the change, and stock VMaNGOS. Save a before-image for each changed row and related reference.
- **Resolve spawn ownership:** Match all 91 Loch Modan records by GUID, entry, coordinates and movement. For any equivalent relocated spawn or occupied GUID, preserve current ownership. Restore the 53 original Turtle waypoint rows for the four patrols and validate movement, pooling and spawn conditions. Restore Moonfeather only after checking her template, map position, current presence and nearby rare respawn range.
- **Resolve quest and trainer behavior:** Confirm quest 1501 can be offered to a goblin warlock after 41201, preserving alternate paths. Verify the effective prerequisite list and probe at least one non-goblin Horde warlock at level 10. Compare the direct and inherited trainer lists for named NPCs and affected spells, including build windows, class restrictions, rank gates and prices. Keep existing service corrections. Review any proposed change to stock-only rows with the maintainer.
- **Stage the port:** Use new idempotent on-top world migration SQL for approved residuals, keeping the import attributable to the single donor SHA. Preserve applied migration files. Present the exact row diff and remaining decisions before any commit.
- **Verify:** Compare fresh and upgraded disposable worlds. Apply the migration twice and compare row sets, counts, migration tracking and startup logs. Probe Loch Modan movement, Moonfeather, the goblin breadcrumb, and representative trainers in game at the affected level thresholds. Record observed results in the masters after implementation.
- **Implementation and verification:** `4cbd931c1` adds `20261217121300_world.sql`. Disposable MariaDB replay and repack compile/link passed. In-game verification is pending.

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
