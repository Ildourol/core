# TortoiseWoW 1.18.1 on VMaNGOS (branch `tortoise-1181`)

> **About this fork (`Ildourol/core`):** A maintained Turtle WoW 1.18.1 server core built on VMaNGOS `development`, featuring static module loading (`TortoiseBots` + 17 `mod-twow-*` modules) and ongoing concurrency, crash-boundary, and database reliability hardening.

This branch is current VMaNGOS `development` plus the
[TortoiseWoW](https://github.com/tortoise-wow/tortoise-wow) core (version
1.18.1), ported onto VMaNGOS's code. It runs a realm for the 1.18.1 client
(build 7272) that the Tortoise core serves. Everything below "Progressive
Vanilla" is VMaNGOS's own README.

## What was done

- **A commit series, one commit per feature** (about 260), rebased on
  VMaNGOS `development`:
  - the Tortoise core's client and login support, the Goblin and High Elf
    races;
  - its classes, talents, auras and spell scripts, and spell and quest rules;
  - its systems: titles, challenges and hardcore mode, transmog, shop,
    guild bank, group finder, battlegrounds, barbershop;
  - its instance and zone scripts;
  - a module loader for [TortoiseBots](https://gitlab.com/tortoisebots/TortoiseBots).

  Tortoise's code was rewritten into VMaNGOS's structure, not copied over it.
  Where Tortoise changed gameplay on purpose, Tortoise's behaviour wins.
  Fixes of bugs VMaNGOS has too are separate commits.
- **Tortoise's world as a VMaNGOS database** in `sql/turtle`: a full dump,
  the converter that builds it from TortoiseWoW's world, and the data that
  waits for features not ported yet. Later changes are migrations in
  `sql/migrations`, as in VMaNGOS.
- **Continuous tracking masters:** `docs/PLANS.md` holds active/completed
  plans and the plan timeline; `docs/AUDITS.md` holds donor/provenance audits,
  source-repository categories, import candidates, and audit timelines; and
  `docs/CHANGELOG_HISTORY.md` holds the continuous commit/import history and
  complete fork commit ledger. They replace the former `docs/turtle-port`
  ledgers and per-event plan/history files.
- **TortoiseWoW's open pull requests and issues were reviewed** (December
  2026). Fixes that apply here are ported, each naming its pull request or
  issue; dispositions are tracked in `docs/AUDITS.md`.
- **Fixes TortoiseWoW can take back** are recorded with the relevant audit
  entries in `docs/AUDITS.md`, with the commit and the issue or pull request
  of each.
- **The server starts with Tortoise's world without new errors**: only the
  known log lines that `.claude/skills/port-tortoise/SKILL.md` lists. Each
  feature was tested in game on a test realm.

Not ported (yet): Eluna, Tortoise's anticheat extensions, its web and Discord
services.

## Building and running

1. Build as VMaNGOS does, with the extractors
   (`cmake -DBUILD_EXTRACTORS=ON ...`).
2. The bots are the module
   [TortoiseBots](https://gitlab.com/tortoisebots/TortoiseBots), checked out
   as `modules/TortoiseBots`. Support for this core is being added to it
   together with its author; until then, build without the module.
3. Extract the DBCs, maps, vmaps and mmaps with the built extractors from a
   1.18.1 client (build 7272).
4. Create the databases from `sql/logon.sql`, `sql/characters.sql` and
   `sql/logs.sql`. Load the world from `sql/turtle/world_full_*.7z`, then
   apply `sql/migrations` in name order.
5. The client reports build 7272 to the login server and 5875 to the world
   server, because it is still a 1.12.1 client underneath. So the core is
   built for 5875 (the default), names 5875 in its logs and reads the
   extracted data from a `5875` folder, and mangosd adds 7272 to the
   realm's builds on start.

`sql/turtle/README.md` explains the world dump, and `AGENTS.md` the rules
of the commit series.
See the [master plans](docs/PLANS.md), [master audits](docs/AUDITS.md), and
[verification guide](docs/turtle-port/verification.md) for future VMaNGOS
updates, Turtle fixes, donor dispositions, and verification choices.

## License

VMaNGOS is GPL-2.0 (`LICENSE`). TortoiseWoW is AGPL-3.0, and this branch
contains its code, so the branch as a whole is distributed under AGPL-3.0.
Ported commits name their TortoiseWoW commit and authors.

---

[![CI Build](https://github.com/vmangos/core/actions/workflows/ci-build.yaml/badge.svg)](https://github.com/vmangos/core/actions/workflows/ci-build.yaml)


# Progressive Vanilla
This project is an independent continuation of the Elysium / LightsHope codebases, focused on delivering the most complete and accurate content progression system possible, including support for the patch appropriate game clients.

### Currently supported builds
- 1.12.1.5875+
- 1.11.2.5464
- 1.10.2.5302
- 1.9.4.5086
- 1.8.4.4878
- 1.7.1.4695
- 1.6.1.4544
- 1.5.1.4449
<!--- 1.4.2.4375
- 1.3.1.4297
- 1.2.4.4222-->

### Project guidelines
- Accuracy: The point of an emulator is to recreate the functionality of that which it is emulating as closely as possible. Therefore any custom behaviour should be behind a config option and off by default.
- DB Scripting: Content should be separate from the core itself, so hardcoding scripts should be avoided where possible. When database scripting functionality is insufficient, we simply expand it.
- Full progression: The ultimate goal of this project is to have complete progression starting from patch 1.2 through 1.12. This means every piece of data must be marked with the patch in which it was added or changed to it's current state.
- Tools are great: Content creation should not require programming knowledge. We hope to eventually provide tools that allow for user-friendly editing of database scripts and content, with all data presented in human-readable form.

### Downloads
- [![Development Release](https://github.com/vmangos/core/actions/workflows/development-release.yaml/badge.svg)](https://github.com/vmangos/core/releases/tag/latest) Latest development build (Linux, macOS, and Windows)
- [![Development Database Dump](https://github.com/vmangos/core/actions/workflows/development-db-dump.yaml/badge.svg)](https://github.com/vmangos/core/releases/tag/db_latest) Latest MySQL 5.6 development database snapshot; no updates required

### Useful Links
- [Wiki](https://github.com/vmangos/wiki)
- [Discord](https://discord.gg/x9a2jt7)
- [Script Editor](https://github.com/brotalnia/scripteditor)
- [Script Converter](https://github.com/vmangos/ScriptConverter)

---

## Current Continuation & Active Work

This repository is actively maintained as a continuation of the VMaNGOS + Turtle WoW 1.18.1 port (`Ildourol/core`). Current work focuses on stabilizing high-bot-count solo GM realms: hardening MySQL reconnect and transaction `BEGIN`/commit handling, making character and pet persistence idempotent, isolating static module builds, and tracking open plans and changelogs in [`docs/PLANS.md`](docs/PLANS.md) and [`docs/CHANGELOG_HISTORY.md`](docs/CHANGELOG_HISTORY.md).
