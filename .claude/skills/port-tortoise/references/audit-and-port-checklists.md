# Audit and port checklists

Adapted for `core` from the lightweight workflow checklists in
`Archive Projects\Turtle wow`. Use these with
[SKILL.md](../SKILL.md), [verification.md](../../../docs/turtle-port/verification.md),
and the three master files in `docs/`.

## 9-step core audit checklist

1. **Scope and donor context.** Read the donor commit, pull request, or issue
   (message, discussion, linked sniffs). Record the donor SHA/branch and the
   normalized Port / Source category. Decide whether it is a feature, fix, or
   content change.
2. **Target presence and prior port.** Search the current `core` tree, its
   history (`git log -S`, `git grep`), and the master audits/plans. Check
   whether VMaNGOS already fixed it differently or the branch already ported
   it. Assign a proof verdict (see below) before writing code.
3. **File and symbol mapping.** Confirm the target paths exist (`src/game`,
   `src/shared`, `src/scripts`, `modules/`, `sql/migrations`). Map Tortoise
   names, enums, IDs, and hooks through
   [Known differences between the two cores](../SKILL.md#known-differences-between-the-two-cores).
   Inspect the surrounding target code and callers, not just the donor hunk.
4. **Invariants and Turtle behavior.** Preserve Turtle's intent for races,
   classes, auras, spells, talents, quests, and systems; keep custom IDs and
   `spell_template.effectItemTypeN` masks intact. Check solo GM realm scope in
   `AGENTS.md` (preserve GM/PTR privileges and bot boosts; skip commercial or
   many-human-player-only changes). Enforce C++14: no `std::clamp`,
   `std::optional`, `std::string_view`, structured bindings, or
   `if (init; cond)`; use `nonstd::optional`/`nonstd::nullopt` and
   `std::min`/`std::max`.
5. **Cross-core behavior differences.** Check the thread stage
   (`PACKET_PROCESS_*`, async packet thread vs map/world thread), `PQuery` +
   queued `PExecute` vs `DirectPExecute`, guards next to shared helpers and all
   their callers, client-supplied slots/counts, and cross-thread handoff via a
   mutex-guarded queue. For procs, `AuraScript::OnProc` receives milliseconds:
   start cooldowns with `SpellCaster::AddProcCooldown(spellId, milliseconds)`,
   never Tortoise's `AddSpellCooldown(id, 0, time(nullptr) + cooldown)`.
6. **Data and SQL impact.** Decide world, characters, logon, or logs ownership.
   Use the row-level SQL port recipe below. Never edit an applied migration;
   use a new file with the right idempotency guard and, when required,
   `-- turtle-dump: on top`.
7. **Playerbots and module review.** If the change reaches bots or modules,
   walk the 9-facet playerbots review checklist below. Keep module SQL on its
   own migration path and check it against the fork's schema.
8. **Verification ladder.** Pick the route in
   [verification.md](../../../docs/turtle-port/verification.md): diff review,
   `python -B docs/turtle-port/verify_all.py` (runs `verify_compat.py`), an
   incremental compile/link in `../../vmangos-test-builds`, disposable-database
   SQL checks, zero-new-error startup logs, and an in-game or probe run when
   players can observe the behavior. Keep each evidence level distinct.
9. **Record the outcome.** Update `docs/AUDITS.md` (`Target / Evidence` with a
   proof verdict), `docs/PLANS.md`, and `docs/CHANGELOG_HISTORY.md` under the
   3-master Layout Lock. Land one feature/one upstream commit per commit with
   donor attribution; record verification in history and update linked commit
   SHAs and progress in place.

## Row-level SQL port recipe

1. **Read and restate the donor SQL.** State the intended row-level behavior
   and which database owns it (world, characters, logon, or logs). Do not copy
   donor DDL blindly: core's schema and VMaNGOS migration style differ.
2. **Run a `SELECT` pre-check.** On the current schema (or a disposable copy of
   the world dump / test database), run a `SELECT` with the exact predicate and
   record the preimage (primary keys and columns that will change) plus the
   expected row count. Confirm columns with `SHOW CREATE TABLE` or existing
   migrations; never infer a column from donor DDL. Design rollback from the
   preimage.
3. **Translate values and tables.**
   - `spell_affect` does not exist in core's world: use
     `spell_template.effectItemType1` (and `effectItemType2`/`effectItemType3`
     for the matching effect slot, 64-bit masks) instead. The converter folds
     Tortoise's rows into `spell_template`; a new/changed Tortoise row arrives
     with the next dump, while local fixes go in a migration.
   - Proc cooldowns are milliseconds in core (`spell_proc_event.Cooldown` and
     proc cooldown spell mod 29). In scripts use
     `SpellCaster::AddProcCooldown(spellId, milliseconds)`, never
     `AddSpellCooldown(id, 0, time(nullptr) + cooldown)`; a script answering in
     `OnProc` replaces the default handler and must check/start its cooldown.
   - `spell_proc_event` has 13 columns:
     `entry`, `SchoolMask`, `SpellFamilyName`, `SpellFamilyMask0`,
     `SpellFamilyMask1`, `SpellFamilyMask2`, `procFlags`, `procEx`, `ppmRate`,
     `CustomChance`, `Cooldown`, `build_min`, `build_max`. Write explicit
     column lists.
   - Translate other enums, IDs, masks, phases, and widths through the known
     differences table in `SKILL.md`.
4. **Name and mark the migration.** Use
   `sql/migrations/YYYYmmddHHMMSS_<world|characters|logon|logs>.sql`, with the
   timestamp after the newest existing migration. Put `-- turtle-dump: on top`
   on the first line for a local-only feature or a fix of Turtle's data that
   TortoiseWoW's world does not have (the dump build neither applies nor
   registers it; an on-top migration must not appear registered in the dump).
   Normal migrations omit the marker. Never edit an applied migration; correct
   it with a new file in the same feature commit.
5. **Wrap it in `add_migration` with an idempotency guard.** Include the
   wrapper (`DROP PROCEDURE IF EXISTS add_migration;`, `DELIMITER ??`,
   `CREATE PROCEDURE \`add_migration\`()`, `BEGIN` ... `END??`, `DELIMITER ;`,
   `CALL add_migration();`, `DROP PROCEDURE IF EXISTS add_migration;`) and one
   of the guard forms:
   - `IF NOT EXISTS (SELECT 1 FROM \`migrations\` WHERE \`id\` = '<id>') THEN ... INSERT INTO \`migrations\` (\`id\`) VALUES ('<id>'); END IF;`
   - `DECLARE v INT DEFAULT 1; SET v = (SELECT COUNT(*) FROM \`migrations\` WHERE \`id\`='<id>'); IF v = 0 THEN ... INSERT INTO \`migrations\` VALUES ('<id>'); ... END IF;`
   The file must be re-runnable: the guard records the id once and a second
   pass changes nothing.
6. **Keep statements narrow and safe.** Prefer `UPDATE` with explicit columns
   and `DELETE` + `INSERT` (or `REPLACE` only when the key/cascade behavior is
   safe). Do not use `spell_affect` or forbidden progressive columns
   (`patch_min`/`patch_max`). Avoid broad `REPLACE`/`UPDATE` that overwrites
   unrelated rows; check the `SELECT` predicate matches only intended rows.
7. **Check and apply on disposable data.** Run
   `python -B docs/turtle-port/verify_all.py` (its `verify_compat.py` lints
   changed migrations, including `spell_affect`, unbalanced quotes,
   `add_migration` wrapper/guard, and an in-memory SQLite sanity check for
   SQLite-compatible pure DDL/DML while skipping MySQL-only
   `DELIMITER`/`CREATE PROCEDURE` wrappers). Then apply to a disposable
   database, verify row counts/values, run the migration pass again, and
   confirm registration and affected data are stable. Test rollback/preimage
   where relevant.
8. **Record evidence.** Note the donor SHA, migration id/filename, preimage
   and expected/observed rows, apply/rerun result, and rollback in the commit
   message/history, and update the master docs.

## 9-facet playerbots review checklist

1. **Socketless and headless sessions.** Bots use `Network` sessions without a
   socket (`GetBot()`); headless module sessions use `IsHeadless()` /
   `HasNetworkTransport()`. Never assume `GetSocket()` is non-null or
   dereference it for bots/headless characters.
2. **Strategy and registration.** Verify new actions, triggers, and strategies
   are registered in the module config/factories; script names are unique
   across `src/scripts` and modules; module SQL stays on its own migration
   path and matches the fork's schema.
3. **Classic/Vanilla scope.** Exclude TBC/WotLK spells, death knights, arenas,
   flying, later opcodes, and expansion data. Keep Turtle's 1.18.1 content
   only where the ported feature owns it.
4. **Turtle race and class parity.** Handle Goblin and High Elf racials and
   Turtle custom class/talent adjustments with core's actual enums, masks, and
   spell IDs.
5. **Null, corpse, and template guards.** Guard null targets, despawned
   corpses, missing templates, pets, and stale GUIDs; re-resolve GUIDs after
   delayed work instead of keeping raw pointers.
6. **Tick performance.** Keep per-bot AI work bounded; avoid full-world scans
   or allocations in the AI tick; cache bounds (for example large storage
   loops) and respect map update budgets.
7. **Thread safety.** Respect map-thread, world-thread, and async-packet-thread
   ownership; hand cross-thread requests through a small mutex-guarded queue
   drained by the owner; do not hold locks across callbacks/casts that can
   re-enter scripts.
8. **Memory and resource lifecycle.** Check ownership, allocations, event and
   lambda lifetimes, session teardown, and character/bot cleanup for leaks or
   use-after-free.
9. **Fast verification.** Run `python -B docs/turtle-port/verify_all.py`
   (includes `verify_compat.py`), compile the affected module targets in
   `../../vmangos-test-builds` (for example `build-tortoisebots` and
   `build-core-only`), run `test_bot_isolation.py`, check startup logs stay at
   zero new errors, and probe the player-visible behavior.

## Proof and divergence verdict notation (`AUDITS.md` `Target / Evidence`)

Use one uppercase verdict token at the start of the `Target / Evidence` cell
(alongside the candidate's fixed Status vocabulary such as `Candidate`,
`Ported`, `Covered`, `Not Ported`, `Superseded`):

| Verdict | Meaning | Evidence to record |
| --- | --- | --- |
| `BUG_PRESENT` | The defect or missing behavior is confirmed in `core` at the audited SHA. | Target file/line and call path, reproduction or static proof, and the fix/port plan or commit. |
| `ALREADY_FIXED` | `core` already contains the fix or behavior, possibly by another port or VMaNGOS's own code. | Target file/line and the commit/SHA that provides it; mark candidate Covered/Ported as appropriate. |
| `NOT_APPLICABLE` | Not relevant to this core or deployment: TBC/WotLK, Eluna, docs/CI-only, commercial/many-human-player-only, dead-end incompatibility, or architectural mismatch. | Concrete reason and the target/core rule that excludes it. |
| `TURTLE_INTENTIONAL_DIVERGENCE` | `core` intentionally differs to preserve Turtle behavior or VMaNGOS architecture. | The rule/known-differences row or intentional design, plus observed target behavior; do not "fix" it into donor behavior. |
| `UNCERTAIN` | Evidence is insufficient to prove or disprove the finding (runtime-only, missing DBC/donor/context, unclear intent). | What was checked, the missing evidence/check, and the follow-up; keep Tortoise's behavior and ask the maintainer when intent is unclear. |

Examples: `BUG_PRESENT — src/game/Spells/SpellMgr.cpp:...; reproduced ...`,
`ALREADY_FIXED — covered by <subject> (<short sha>)`,
`NOT_APPLICABLE — Eluna-only script layer`, `TURTLE_INTENTIONAL_DIVERGENCE —
spell_affect folded into spell_template.effectItemTypeN`,
`UNCERTAIN — needs test-realm proc reproduction`.
