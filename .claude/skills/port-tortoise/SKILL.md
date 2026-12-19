---
name: port-tortoise
description: Port TortoiseWoW 1.18.1 code or world data onto this VMaNGOS fork, and rebase the tortoise-1181 branch on VMaNGOS development. Use for any work on tortoise-1181 - porting a Tortoise commit or feature, adding a Turtle world DB change, fixing a startup error with Turtle's data, translating Turtle enums or IDs, or rebasing on upstream.
---

# Porting TortoiseWoW to VMaNGOS

`tortoise-1181` is VMaNGOS `development` plus TortoiseWoW 1.18.1
(https://github.com/tortoise-wow/tortoise-wow), as a series of commits that
each build and each hold one feature. The branch has
to stay rebaseable on `development` like any other fork, and the server has to
start without errors. Discover the actual branch and HEAD before applying any
series rule: this maintainer checkout may be on `main` (which carries the same
port history and local commits) and `tortoise-1181` may not exist locally.
Never treat `main`, `tortoise-1181` and `development` as interchangeable:
`development` stays upstream VMaNGOS and is never rewritten as a port branch.
Wrapper-only steps such as `./control.sh fold_fixups` require the maintainer
wrapper; report them as unavailable in a standalone core checkout.

Use the [verification runbook](../../../docs/turtle-port/verification.md)
to choose checks for a docs edit, focused correction, world migration, or
rebase, and to record which compile, link, database, startup, runtime, and
gameplay checks ran. The
[audit and port checklists](references/audit-and-port-checklists.md) collect
the 9-step core audit, row-level SQL port recipe, 9-facet playerbots review,
and finding-classification/proof notation for `docs/AUDITS.md`.

The [master audit file](../../../docs/AUDITS.md) records the original
TortoiseWoW/VMaNGOS reference checkouts, donor audits, and candidate
dispositions. The continuous plan and history masters are
[PLANS.md](../../../docs/PLANS.md) and
[CHANGELOG_HISTORY.md](../../../docs/CHANGELOG_HISTORY.md).

## Ground rules

- `development` stays identical to upstream `vmangos/core`. Work only on the
  active Turtle port branch (the current maintainer branch `main` in this
  checkout, or `tortoise-1181` when present) or on feature branches off it.
  Discover the actual branch and HEAD before any operation.
- Source authority is subsystem-specific (see `AGENTS.md`): original
  TortoiseWoW 1.18.1 for intentional custom gameplay and content; stock
  VMaNGOS for shared Vanilla mechanics and infrastructure where Turtle does
  not intentionally differ; TortoiseBots and approved local extensions for bot
  behavior; explicit maintainer requirements for solo-realm customization.
  Community forks and pull requests are candidate implementations, not
  authority. Do not assume newer is better, and never overwrite verified
  Turtle-specific behavior with stock behavior to simplify an import.
- A logical change goes in VMaNGOS's style and layout (east const, current
  folders, VMaNGOS's spell script system, its migrations). Never paste Tortoise
  files over VMaNGOS ones. Where Turtle changed gameplay on purpose (classes,
  talents, spells, balance), Turtle's behaviour wins. Where only shared stock
  code differs, VMaNGOS's structure and newer implementation stay; reconcile a
  VMaNGOS fix of the same shared code as shared infrastructure rather than
  dropping verified Turtle-specific behavior or intentional divergence. Say
  so in the commit message. Keep strict 1:1 donor/upstream commit provenance:
  never squash multiple donor commits into a bulk import; preserve donor SHA,
  repository, branch and original subject, and document adaptations,
  skipped/partial ports and reasons. A logical local change may include its
  related C++, SQL, tests, migration files, index entries and required docs.
- "Turtle's behaviour wins" means its design, not its bugs. Code that does
  not do what its tooltip or its own rule says, loses a player's progress or
  items, or can crash is fixed in the feature's commit even though
  TortoiseWoW has it too, and is recorded for Tortoise's maintainers under
  the relevant audit entry in `docs/AUDITS.md`. Where the intent is unclear,
  keep Tortoise's behaviour and ask the maintainer. Decide trainer and spell
  discrepancies from effective data after migrations: inherited templates,
  build/phase restrictions, acquisition methods and field-specific evidence,
  not raw SQL alone.
- Commit message: first what the change does and why, then
  `Ported from TortoiseWoW <sha> (<original authors>)`. Tortoise is AGPL-3.0,
  so the branch as a whole is AGPL-3.0, and attribution is required.
- A source-only fix to something the branch added may be folded into that
  feature's commit when safe: `git commit --fixup=<feature commit>`, build and
  test, then only the designated integration agent folds it (for example
  `./control.sh fold_fixups` when the wrapper is available). Forward-only SQL
  corrections, schema-dependent fixes and fixes that depend on a later commit
  may remain independent commits named after what they do; never fold a
  correction before a dependency or before a supported historical state where
  it would be invalid. Workers may propose fixups but must not execute shared
  autosquash, rebase, reset, filter-branch or other history rewrites.
  `AGENTS.md` has the rules for the series, tracking identities and publishing.
- A bug that is VMaNGOS's own (it happens without Turtle) goes on a separate
  branch off `development` as an upstream candidate, then gets cherry-picked
  onto the active Turtle port branch.
- A migration that a realm has applied, published, distributed or sealed is
  immutable: never edit, rename, delete or reorder it; correct it with a new
  forward-only migration. Unknown status is treated as immutable until
  positively established otherwise; application to a throwaway test database
  does not seal a draft if that database is rebuilt before retesting. Draft
  edits/consolidation require dependency checks and the owner-gated
  migration-index workflow. See `AGENTS.md` for the full lifecycle.
- Nothing is pushed or sent upstream without the maintainer's explicit
  approval. Never force-push, delete recovery refs or rewrite shared history
  during routine work.

## Where Turtle's changes are

TortoiseWoW has three layers:

1. **The initial upload** `818b386`, a single squashed commit on the
   VMaNGOS split point `a5c746a5c` (2019-12-10). Record its donor range,
   reference cutoff, and candidate dispositions in `docs/AUDITS.md`; a part
   left for later ("comes later" in a commit message) is added to
   `docs/PLANS.md` remaining work at once (Turtle's riding-skill mount speed
   waited from phase 3 to the final review that way). The upload holds
   Turtle's changes and the VMaNGOS changes up to mid-2024 that Turtle synced
   in by hand. To see Turtle's own part of a file, diff `a5c746a5c..818b386`
   and leave out what `development` already has. Hunks that are identical on
   both sides are VMaNGOS code, not Turtle's. Per function, list Turtle's
   added lines that the branch still lacks (base `a5c746a5c` → Tortoise
   `origin/main`, compared without whitespace and `const`), and separately
   scan for 4-6 digit spell, item and creature ids in Tortoise's file that
   neither the base nor the branch has: those are almost always Turtle's.
   Many other per-function gaps are old VMaNGOS code that `development` has
   rewritten since; check before porting. Also check `git log -S` on Tortoise
   main: code that first appears in a later commit is ported with that commit.
2. **The commits after the upload.** These are normal commits; port them one
   at a time, in order. Track each donor commit/range and its disposition
   (`candidate`, `prepared`, `landed`, `covered`, `pending`, `deferred`,
   `excluded`, `in-dump`, `superseded`) in `docs/AUDITS.md` with the donor
   SHA and evidence; landed imports are recorded in
   `docs/CHANGELOG_HISTORY.md`. SQL-only commits under `sql/wip_updates` are
   already in Tortoise's database, so in the dump. Many "open" code commits
   turn out to be in the fork already (often via the upload port): list the
   added lines still missing before porting. Tortoise's development branch
   `1181dev` runs ahead of `main`. When the maintainer asks for it, port
   from there the same way and record the donor `--until origin/1181dev`
   range/head in `docs/AUDITS.md`. Its world updates are not in the
   maintainer's realm yet, so not in the source world either: move
   `tortoise_ahead` in `sql/turtle/tools/build_dump.sh` to the ported
   Tortoise commit and rebuild the dump, and the build applies them to its
   copy of Tortoise's world (ported so far: up to `a4972d9`, 2026-11-09).
   Do not hand-translate such an update into a migration. Its Eluna
   commits are deferred with the rest of Eluna.
   Tortoise's open pull requests are a third source, again only when the
   maintainer asks (`gh pr list -R tortoise-wow/tortoise-wow`; fetch a
   head with `git fetch origin pull/N/head:refs/remotes/pr/N` in the
   Tortoise checkout). Check first whether the fork has the problem at
   all: the port often solved it already, or VMaNGOS never had it. A port
   is a commit of its own after the `1181dev` ports and ends with `Ported
   from TortoiseWoW <sha> (<author>), pull request #N, not merged there
   yet.`, and is recorded in `docs/CHANGELOG_HISTORY.md` / `docs/AUDITS.md`;
   when Tortoise merges something else, redo the port from the merged commit.
   Many of these fix code VMaNGOS has too: say so in the message and add
   the audit/candidate row to `docs/AUDITS.md`'s upstream-fix notes. Record
   verdicts on reviewed pull requests/issues there as well (prior review:
   2026-12-11: #494 to #680 and 94 open issues). Read a pull request's
   comments too: a reviewer may have a better fix (#679's navmesh gap is
   fixed in the assembler, as a comment there proposed). Reproduce a report on the test realm before and
   after the fix, and look for the cause in the port too: an issue led to
   the unread `spell_affect` table and to the seconds-as-milliseconds proc
   cooldowns. A fix is a commit of its own that names the issue, and the
   closed pull request's commit when a contributor had one. A fix of
   Turtle's data that Tortoise's world does not have is a migration marked
   `-- turtle-dump: on top` (see the converter's rules).
3. **TortoiseBots**, a module in its own repository. It needs the module
   loader (ported, see "Module system and hooks"), so it comes last.

The continuous porting plans, audit/candidate register, and landed history
are `docs/PLANS.md`, `docs/AUDITS.md`, and `docs/CHANGELOG_HISTORY.md` in
this repository. A wrapper-level `PLAN.md` in `1.18.1_Turtle/vmangos/` (if
present in the maintainer's wrapper) is reference-only; keep the repository
masters authoritative.

## Fixes TortoiseWoW can take back

For TortoiseWoW's maintainers, record under the relevant audit/upstream-fix
section in `docs/AUDITS.md` every problem that Tortoise's own core, world or
extractors still have and this branch fixes: a bug found while porting (say
"Tortoise has the same bug" in the commit message), a Tortoise issue fixed
here, an unmerged Tortoise pull request taken in, a fix taken from another
Tortoise fork. Include the problem in Tortoise's terms, the commit's subject,
and issue/PR or source. Not listed: VMaNGOS's own fixes, and differences that
are only VMaNGOS's structure. Remove the entry when Tortoise fixes it
upstream. Record the landed commit in `docs/CHANGELOG_HISTORY.md`.

## Porting a change

1. **Read the Tortoise change** and decide what it is for: a feature, a fix
   or content. Look for later Tortoise commits that touch the same thing.
2. **Check whether VMaNGOS already has it**, maybe under another name or done
   differently. Search `development`'s history, not only its current tree.
3. **Rewrite it for current VMaNGOS.** Translate every enum value and ID that
   crosses the two codebases (next section). Look up each `case`, flag and
   table column in VMaNGOS's own source; don't assume.
4. **Data goes into migrations.** World, character, logon and log changes go in
   `sql/migrations/YYYYmmddHHMMSS_<world|characters|logon|logs>.sql`, in
   VMaNGOS's migration format (each file registers itself in that database's
   `migrations` table under its guarded wrapper). Final filenames are allocated
   centrally using the actual native runner ordering; do not rely on wall-clock
   time alone or assume a global cross-stream order, and ensure the new ID sorts
   after prerequisites and affected immutable migrations for every supported
   upgrade path.
5. **Build, then start the server with Turtle's world** (next sections) and
   compare the logs with the start before your change. A new error line means
   the port isn't finished.
6. **Test in game** with the 1.18.1 client (or a protocol probe) on a test
   realm.
7. **Check what Tortoise gets away with.** Several map threads run at once:
   a `static` container in a script needs a lock (released before casting,
   since a cast can re-enter the script), and a delayed lambda
   (`m_Events.AddLambdaEventAtOffset`) may hold a raw pointer only to the
   object whose event queue it sits on; anything else goes in by guid. GM
   tool spells check the account level. Tortoise has these patterns too, so
   a faithful copy is not enough. Gossip and AI updates run on the NPC's
   map thread, while battleground queues and other world managers belong
   to the world thread: hand such a request over through a small
   mutex-guarded queue that the manager's `Update` drains (the arena
   master's `BattleGroundMgr::ScheduleArenaQueueJoin`). State that only one
   map's scripts touch (the Mirage Raceway's) needs no lock.
8. **Check what the two cores do differently around the code**, because a
   faithful copy of one function can still be wrong here (all found in the
   2026-12-11 review):
   - The thread. VMaNGOS handles guild, party, raid, whisper and channel
     chat on the async packet thread (`GetChatPacketProcessingType`), which
     must not touch maps; Tortoise handles addon messages and more opcodes
     on the world thread. Compare the handler's `PACKET_PROCESS_*` stage
     with Tortoise's before porting code that it calls.
   - Direct and queued queries. A `PQuery` followed by a queued `PExecute`
     lets a second packet in the same update read the old row; where
     Tortoise writes with `DirectPExecute` after reading, keep it.
   - Guards next to a shared helper. Tortoise widened helpers and then
     added a check at some callers (`CanBeTraded() || IsSoulBound()` in the
     mail and auction handlers). After porting a helper, compare each of
     its callers with Tortoise's.
   - Numbers from the client. Requests from Turtle's addons carry slots,
     bags and counts that Tortoise mostly trusts: check each against what
     the player really holds before using it.

## Known differences between the two cores

Check this list whenever a value moves between Tortoise data or code and
VMaNGOS. Add to it when you find a new one.

| What | Turtle / Tortoise | VMaNGOS | Handling |
| --- | --- | --- | --- |
| Script target types (`target_type`, summon `dataint3`, threat command `datalong`, `creature_spells.castTarget_N`) | values from 6 up | `HOSTILE_NEAREST`/`FARTHEST` inserted at 6 and 7 | Turtle value + 2 if > 5 |
| Movement generator types (`SCRIPT_COMMAND_MOVEMENT` datalong) | `MAX_DB_MOTION_TYPE` = 3 | `CYCLIC_MOTION_TYPE` inserted at 3 | Turtle value + 1 if >= 3 |
| Script commands only Turtle has | 93 `TAKE_MONEY` | none | Turtle-only range from 120 up (`SCRIPT_COMMAND_TAKE_MONEY` = 120, past `SCRIPT_COMMAND_MAX`; `Map::CallScriptCommand` dispatches it) |
| Condition types only Turtle has | 59 BG event active, 60 stand state, 61 lunatic | none | 120, 121, 122 (`Conditions.h`); `GetConditionTargets()` in `Conditions.cpp` answers for them, never index `ConditionTargets[]` directly |
| Condition type 11 | Turtle's variable check | saved variable condition | `value1=30050`, Turtle's values move one place right |
| Cast flags in scripts | `0x200` ignore LOS, `0x400` ignore hardcore targets | unknown, line skipped | `0x200` is `CF_IGNORE_LOS` on the branch (`Spell::SetIgnoreLineOfSight`), `0x400` is `CF_IGNORE_HARDCORE_TARGETS` (`Creature::TryToCast`); higher bits are held back |
| Item bonding 6 | bind to account | invalid before phase 4 | `BIND_ACCOUNT`, server-side flag `ITEM_DYNFLAG_BOA` (0x40000); `IsSoulBound()` includes it, mail allows it within one account (`CanBeTraded(true)`) |
| Item extra flag `0x08` | created broken | invalid before phase 4 | `ITEM_EXTRA_CREATE_BROKEN`, `Item::Create` sets durability 0 |
| Item subclasses (consumable, container, trade goods, recipe, junk) | Turtle's full set plus its own | commented out pre-TBC | enabled on the branch |
| Quest `SpecialFlags` | 4 daily, 0x80/0x400 hardcore, 0x100 yearly reset, 0x200 reward swap | 1 and 2 only | 4 (`DailyQuestHandler`) and 0x80/0x400 (hardcore) ported; 0x100 and 0x200 held back in `quest_flags.sql` |
| Quest objectives from `quest_cast_objective` | dummy kill credits: the player's guid, or quest id + 10 x index | the loader zeroes unknown creature ids | the converter's cleanup zeroes them, `LoadQuestSpellCastObjectives` sets them again after quests load |
| Content phase | `Progression.ContentPhase` 0..4 and `required_phase` columns | `WowPatch` and patch columns | 0 to 0, 1 to 4, 2 to 7, 3 to 9, else 10 |
| Spell IDs | up to 61001 (the maintainer's local features use ids above 460000) | some columns and code paths are 16 bit (`creature_spells.spellId_N`, `npc_trainer.spell`) | check width before using a Turtle spell ID there |
| Pool IDs | above 65535 in the data | `uint16` | renumbered |
| Text in database scripts | negative `script_texts` IDs | `broadcast_text` IDs only | copied to `broadcast_text` from 9000000 |
| `creature_template.pet_spell_list_id` | | names a `pet_spell_data` row (CreatureSpellData.dbc), not `creature_spells` | |
| Script name `'0'` | means none | looked up as a script | becomes empty |
| Class mask bits (`CF_*`) | new spells use free bits, mostly in the second word; priest 28, paladin 22 and 32 reused | 1.12's | Turtle's added to `SpellClassMask.h`, reused bits get Turtle's name next to VMaNGOS's |
| Aura states | 6 hunter crit, 12 below 35%, 13 spell resisted, 14 target dodged, 15 pet crit, 16 shapeshifted (custom) | end at 11 | same numbers on the branch, all implemented |
| Spell `customFlags` / `Custom` | 0x1000 persistent no stack, 0x2000 death dungeon persistent, 0x8000 trigger weapon procs, 0x4000 and 0x10000-0x800000 its own | 0x1000 separate aura per caster, 0x2000 trigger weapon procs | the converter moves Turtle's 0x1000/0x2000 to 0x1000000/0x2000000 and 0x8000 to 0x2000, and adds VMaNGOS's 0x1000 from its rows; the others keep their numbers; `spell_mod.Custom` is ORed in (Turtle's has nothing above 0xFFF) |
| Proc cooldowns | `spell_proc_event.Cooldown` and proc cooldown spell mods (29) in seconds | milliseconds | the converter multiplies Turtle's values below 1000 by 1000; the spell mod is applied in seconds. `AuraScript::OnProc` gets the cooldown in milliseconds: start it with `SpellCaster::AddProcCooldown(spellId, cooldown)` and never with Tortoise's `AddSpellCooldown(id, 0, time(nullptr) + cooldown)`. A script that answers in `OnProc` replaces the default handler and has to check and start the cooldown itself |
| Spell mods | 21 named `CASTING_TIME_OLD`; 26 proc chance, 29 proc cooldown, 30 power gain, 31/32 custom values, 33 chance not to consume | 21 global cooldown, no 26 or 29-33 | 26 and 29-33 added with Turtle's numbers (`MAX_SPELLMOD` 34); 21 stays VMaNGOS's global cooldown mod |
| Aura types | 193-226 are Turtle's (Spirit Link, pet scaling, mechanic duration, ...) | ends at 192 | same numbers on the branch, all implemented (one commit per feature) except 196 flying (waits for mounts) and 219 (unused in Turtle too) |
| Spell effects 132-134 | 132 area aura raid (Tranquility), 133 area aura owner (hunter pet talents), 134 aura on the pet (46 warlock pet talents) | 132 and 133 defined, but the handler table ended at 131 (a null handler call, upstream bug) | all three go to `EffectApplyAreaAura`; 134 is `SPELL_EFFECT_APPLY_AURA_PET`, an owner area aura |
| Hard-coded DBC ids | Turtle's DBCs renumber rows: `WorldSafeLocs.dbc` (174 rows; BG graveyards 76-133, Horde fallback 9), `TaxiPath` ids (ships 117, 122, zeppelin 295; 293 and 303 are flight paths) | 1.12's ids in the core | check every literal DBC id in ported or VMaNGOS code against the extracted DBC (`5875/dbc/` in the game volume) |
| Transport paths | the client reads a path only from consecutive `TaxiPathNode` records (path 122 keeps nodes 20-21 elsewhere) | read by node index | the generator stops at the first non-consecutive record; `transports.period` in the dump is the core's computed value (`TRANSPORT_PERIODS` in `sql/turtle/tools/cleanup.py`) |
| `skill_race_class_info_mod` | overrides SkillRaceClassInfo.dbc fields (-1 keeps the DBC value; Dual Wield min level 1) | DBC only | `SpellMgr::GetSkillRaceClassInfo` applies it; the DBCStores lookup is gone |
| `spell_affect` | class masks of modifiers, target triggers and class scripts, overriding Spell.dbc's 32-bit `EffectItemType` | no such table since 2024: the mask is `spell_template.effectItemTypeN` (64 bit) | the converter folds Turtle's rows into `spell_template` by Tortoise's load rule; a new or changed Tortoise `spell_affect` row arrives with the next dump. Turtle's one hard-coded exception (Arcane Potency, by icon) is in `SpellModifier::IsAffectedOnSpell` |
| Battleground brackets | `battleground_template.min_level` 0 for WSG and AB: 8 brackets (level 1 alone, 2-9, 10-19, ..., 60) | 6 brackets from the min level, AB shifted by one, AV hard-coded 51-61 | Tortoise's bracket functions; the honor tables are Turtle's (a tenth of the blizzlike values) |
| Chat type `0x5E` | hardcore chat | none (`MAX_CHAT_MSG_TYPE` 0x5E) | `CHAT_MSG_HARDCORE`, `MAX_CHAT_MSG_TYPE` 0x5F |
| Player extra flag `0x0400` | GM social off | city protector | Turtle's `0x1000` hardcore chat off kept as `PLAYER_EXTRA_DISABLE_HC_CHAT` |
| `customFlags` (characters) | Turtle's per-character flags | none | `custom_flags`, Turtle's values (`CustomPlayerFlags`) |
| `mangos_string` | Turtle's texts at ids VMaNGOS later used for its own | the core formats them with its arguments | VMaNGOS's text wins; Turtle's held back in `mangos_string.sql` for renumbering |
| Loot table keys | `gameobject_loot_template` (entry, item) and `item_loot_template` (entry, item, patches): an item can stand in one group only; Tortoise's loot rebuild lost 88 rows that way | the same keys | the branch adds `groupid` to both keys (migration `20261213150848`), as `creature_loot_template` has it. Check `SHOW CREATE TABLE` before writing rows that differ only in a non-key column: `add_migration` records the id before the body runs |

## Turtle's world database

The world database is not written by hand. A converter builds it from
Tortoise's world (`tw_world`), VMaNGOS's world of the same date and the 2019
VMaNGOS world at the split point. It lives on this branch in `sql/turtle`
(paths below are relative to it; its README has the details):
`tools/build_dump.sh` runs `tools/convert.py` and `tools/cleanup.py` and
writes the full dump `world_full_DD_month_YYYY.7z` there, the way VMaNGOS
ships its own world. Everything after the dump is a migration on this
branch. The folder is one commit of the series ("TortoiseWoW's world
database: dump, converter and held-back data"): a converter change or a
rebuilt dump (remove the old `.7z`, the branch holds one) is an ordinary
logical commit unless the designated integration agent confirms a safe fold;
no dump rebuild, baseline sealing or archival without separate maintainer
approval. The dump has VMaNGOS's migrations up to its date applied and
registered, so upstream's later world migrations run on it unchanged. A
rebuilt dump gets a new name; the wrapper's `update_db` (and so `update`)
then replaces the world database with it, keeps the server's saved state
(`variables`, `daily_quest_timer`) and leaves characters and accounts alone.
The converter's rules:

- Columns both cores have keep Turtle's values. Columns only VMaNGOS has get
  VMaNGOS's value for the same row, or the default. Where VMaNGOS replaced a
  model (creature stats, flags, displays), a three-way check against the 2019
  world decides whether Turtle changed the row.
- **Hold back, don't drop.** Turtle data for a feature the core doesn't have
  yet is taken out of the dump into `heldback/<feature>.sql`, which restores
  it. The commit that ports the feature turns that file (or its part of it)
  into a migration. Today's files: `scripts` (script names without C++ in the
  core, their waypoints, rows only those scripts use),
  `quest_flags` (Turtle bits other than 0x80/0x400), `mangos_string`.
- **The maintainer's own changes are not Turtle's.** The source world is
  the maintainer's Tortoise realm, whose checkout has local commits
  (`git log origin/main..main` there). Before a rebuild, check that list
  for new ones and give each a rule in `cleanup.py`: a fix of Turtle's data
  stays and gets its own commit here (the Alah'Thalas Sentinel on
  Windrunner Pier); a local-only feature leaves the dump and comes back in
  a "Local only:" commit at the end of the series, as a migration whose
  file contains `-- turtle-dump: on top` (the dump build neither
  applies nor registers such a migration, so every realm runs it after the
  dump; a fix of Turtle's data that Tortoise's world lacks carries the
  same marker, because the converter would register an unmarked migration
  as contained in Turtle's data and the fix would be gone after the next
  rebuild); a change to VMaNGOS's own data which Turtle never touched is the
  maintainer's call: a kept one is a commit of its own with a normal
  migration, and its `cleanup.py` rule takes the rows from `vm`, which has
  this branch's migrations applied (Moon Priestess Amara's patrol around
  the Dolanaar inn, with the `creature_movement.straight_path` column:
  Tortoise's base rows were VMaNGOS's). The VMaNGOS backports among those
  commits need nothing: they set values VMaNGOS has itself.
- **Mirror the core's load checks.** Where VMaNGOS skips a row or corrects a
  value at load, the converter does the same in the data, with a rule that
  names the check it mirrors. The data then behaves exactly as before, and the
  log stays empty.

Characters and accounts move once, when the realm leaves TortoiseWoW, with
the wrapper's `tools/convert_characters.py` and `./control.sh
import_characters`; after that only migrations change them. The import
takes shared columns only. Turtle's extra character and account columns and its
character-side tables (hardcore, titles, transmog, PvP currency, shop,
TortoiseBots) go to a private `heldback.sql` next to the wrapper's backups,
never into a repository, because it is account data. A ported system adds its
columns or tables as a `characters`/`logon` migration, and the maintainer
restores its part from that file.

When a ported feature needs data, look in `heldback/` (world) or the
character `heldback.sql` first. `./control.sh restore_heldback DIR
[TABLE[.COLUMN]]` (wrapper `tools/restore_heldback.py`) puts back what the
schema has by now: `UPDATE` lines only for existing columns, whole tables
through a scratch database with `REPLACE` on the shared columns. Name a
Turtle column the same as Tortoise where possible; otherwise add it to the
tool's `COLUMN_MAP` (already there: `customFlags` -> `custom_flags`,
`extraBonusTalentCount` -> `extra_bonus_talent_count`, `item_instance`
`transmogrifyId` -> `transmogrify_id`). Turtle-only tables keep Tortoise's
name and columns (`character_spell_dual_spec`, `character_transmogs`,
`item_transmogs`), so the converter moves them directly.

## Turtle's client data (maps, vmaps, mmaps)

The extractors in `contrib/` are VMaNGOS's, with commits on the branch for
what Turtle's client does differently. Turtle's map files are edited with
Noggit and break assumptions that hold for Blizzard's:

- Different placements share a unique id (a building here, a doodad
  elsewhere), and one placement's position differs in the last digits
  between the tiles that list it. The extractor's `GenerateUniqueObjectId`
  therefore keys on id, model and position within half a yard.
- Patches add models with a stock model's file name in another folder
  (`world\custom\farm\farm.wmo`). `Buildings/` is flat, so
  `AddCollisionSuffix` gives such models a file of their own. Every place
  that builds a flat model name has to call it.
- A building is not listed in every tile it stands on (Stormwind.wmo in 6
  of 16). The assembler lists each model in every tile its bounds reach.

A change to an extractor, the assembler or MoveMapGen does nothing until
the data is extracted again: `./control.sh build_core`, then
`./control.sh extract_data [CLIENT_DIR]` (about an hour, nearly all of it the mmaps; it works in
`/tmp` and replaces the realm's data only at the end). Try the vmap part
alone first, it takes minutes: run `VMapExtractor` and `VMapAssembler`
from `data/core/bin/Extractors` in the extractor image on an unpacked
client in scratch, and compare `Buildings/dir_bin` and the `.vmtile` lists
with the previous run (placements per id, tiles per placement). In game,
`.gps` gives the highest surface at a spot (`GroundZ`, with a building
that has collision it is the roof) and `.mmap loc` says whether the spot
has a navmesh polygon.

## Turtle's systems in the port (phase 4)

- Character state Turtle keeps outside the usual columns goes to
  `character_variables` (`PlayerVariables` in `Player.h`,
  `GetPlayerVariable`/`SetPlayerVariable`), as on Tortoise.
- Turtle's client addons talk through addon messages in guild chat,
  "PREFIX\tmessage": requests arrive in
  `WorldSession::HandleTurtleAddonMessage` (`ChatHandler.cpp`), replies go
  out with `Player::SendAddonMessage(prefix, message)`. New `TW_*` prefixes
  belong in that handler, matched with `HasAddonPrefix` (the start of the
  message up to the tab; Tortoise searches the whole message, so another
  addon's text can trigger a handler there). `WorldSession::QueuePacket`
  sends every `LANG_ADDON` chat packet to the world thread, so these
  handlers (and the modules' `OnAddonMessage` hook) may use the player and
  the map. Whisper, party, guild and channel chat goes there too once a
  module enables the `PlayerScript` chat hook for it; without one VMaNGOS
  handles it on the async packet thread, which Tortoise does not have.
- The client also asks with player commands: `.queststatuses` (the quests
  turned in, answered as `TWQUEST` addon messages of at least 2000
  characters each and a shorter last one, which the addons read as the end)
  and `.radio`. The shop's tokens are redeemed with `.petname`,
  `.guildname` and `.copy`, as their item descriptions say. A typed name
  runs the first table entry it abbreviates, so `queststatuses` sits after
  `quest` in `Chat.cpp` and `petname` after `pet`; check that before adding
  a top-level command. ClassicAPI sends `.queststatuses` as guild chat in
  the universal language at login: `HandleChatMessageOpcode` runs a command
  in that language and still refuses chat in it.
- `TW_CHAT_MSG_WHISPER<Name>` in the addon handler passes an addon message
  to one player (Inspect's talents and transmogs, tooltips of linked
  spells); the receiver sees the sender, and an invisible game master is
  not found.
- Also in the addon handler: `TWT_UDTSv4` in party or raid chat (the
  threat list for the TWThreat addon,
  `ThreatManager::SendDetailedThreatSituation`), `TW_TIME` (the client's
  clock) and `TW_UI` (a nearby player's leveling challenges as a bit mask
  in the client's order, answered with the prefix
  `RESPONSE_PLAYER_CHALLENGES`). The last two Tortoise does not answer;
  their format comes from the client's patch-9 interface code. Player
  commands `.shellcoin` (the exchange is `ShellCoinMgr`, the NPC
  `npc_carlos_matos`) and `.account email`.
- Not answered on purpose: `TW_ARENA` and `TW_BG` (Turtle's arenas and
  custom battlegrounds, which Tortoise does not have), `TW_BUFF` (nothing
  in the client reads the answer: the target frame listened for
  `TW_Debuff`, and only up to patch-7), `.lft listing delete` (only
  patch-8's group finder sends it).
- Titles: `character_titles` and `PlayerTitles`; the active title is the
  byte `PLAYER_BYTES_3` offset 2 (`PLAYER_BYTES_3_OFFSET_CITY_PROTECTOR_TITLE`).
- Challenges: a character takes part while it knows the challenge's spell
  (`Player::HasChallenge`). Hardcore is `characters.mortality_status`
  (`HardcoreStatus`); interactions go through
  `Player::HandleHardcoreInteraction` and `Group::HandleHardcoreInteraction`,
  offline characters through `PlayerCacheData::uiHardcoreStatus`. A
  death leaves a gravestone: a gameobject template made at runtime
  (`ObjectMgr::AddRuntimeGameObjectTemplate`, kept apart from the loaded
  templates under a lock, entries from `RUNTIME_GAMEOBJECT_ENTRY_START`).
- Talent specs: `character_spell_dual_spec` (spec 1 to 4), tabs in
  `PlayerVariables::UnlockedSpecTabs`, free resets in `FreeTalentResets`,
  bonus points in `characters.extra_bonus_talent_count`; the menu is the
  `go_brainwashing_device` gameobject script. benilla's probe cannot use a
  questgiver-type gameobject, so that gossip is not tried in game.
- Transmog (`TransmogMgr`): a replica item template per transmogged item,
  numbered above the highest item entry (`ObjectMgr::GetItemPrototype` falls
  back to the replicas only above that), saved in `item_transmogs`. When the
  world gains item entries above existing replicas,
  `LoadItemTransmogrifyTemplates` renumbers those at the start, in
  `item_transmogs`, `item_instance` and `guild_bank`; a new table that
  stores a replica id has to join that list. The item
  keeps it in `item_instance.transmogrify_id`, which the item queries append
  as their last column (`Item::LoadTransmogrification` after the other
  fields, so no caller's indexes move). The look shows through
  `Item::GetVisibleEntry`.
- PvP currency (`HonorMgr`): spendable honor and conquest points in
  `character_pvp_currency` (Tortoise's table), weekly cap `WeeklyHonorCap`.
  Turtle's rank system: every honorable gain adds ten rank points at once
  (capped per level by `HonorMgr::MaximumRpAtLevel`), ranks have Turtle's
  bounds (`RankPointBounds`), and the weekly maintenance only decays rank
  points; there is no standing. Conquest points give no rank points
  (Tortoise grants them only through an unused flag). Rank numbers count
  the 4 negative ranks first: stored rank 5 is rank 1.
- Custom merchants (`CustomMerchantMgr`, addon prefix `TW_Merchant`): the
  `custom_merchant` table with `itemextendedcost`, answered as JSON. The fork
  has no gossip-target GUID, so the merchant is the player's selection.
- Item restore (`UNIT_NPC_FLAG_ITEMRESTORE` 0x40000000, shown to the client
  as vendor): destroyed items that `Item::CanBeRestored` accepts go to
  `character_destroyed_items` for 30 days. The fork has no `IsQuestItem`, so
  quest items are told by class and bonding.
- Raid soulbound trade: rare-or-better non-stacking raid loot (any loot of a
  world boss) can be traded for 10 minutes to group members who were in the
  same instance when it was looted (Tortoise: present at the death, which
  this core does not track). Not saved; the bound flag is hidden from the
  client while it lasts (`Object.cpp` item branch); enchanting such an item
  is refused.
- Collections (`CollectionMgr`): `collection_mount`, `collection_pet` and
  `collection_toy` map an item to the spell its use teaches (spells 46499,
  46498, 46003/46096 with `spell_turtle_*_collection`).
- Shop (`ShopMgr`, prefix `TW_SHOP`): coins and purchases live in the logon
  DB (`shop_coins`, `shop_logs`), so they are per account across realms.
  Purchases run synchronously (`DirectPExecute`) so coins cannot be spent
  twice: the `shop_logs` row is written first, as refunded, and one
  statement takes the coins and makes it a purchase, so neither happens
  alone. Log ids start at 1000000 × (realm id + 1). Refunds go through
  `npc_shop_refund` within `Shop.RefundWindow` seconds, or `.shop refund`;
  `.shop coins` is a local GM addition to grant coins for tests.
- Guild bank (`Guild/GuildBank.cpp`, prefix `TW_GUILDBANK`): one bank per
  guild plus one for its Inferno (HC60) characters (`Guild::GetBank`, loaded
  on first use), only next to the seven banker entries listed in
  `HandleAddonMessages`. It saves after each message (Tortoise: once a
  minute), and the character's inventory and money right after it in the
  character's own serialized transaction, as VMaNGOS does after a trade. An item put into the bank is deleted from the character, so
  its look replica and item text are detached first and stay with the bank
  row; `CloneItem` restores them on withdrawal. Tortoise has no guilds, so
  there is nothing to restore from its characters.
- Group finder (`LFT/`, prefix `TW_LFG`): listings in the characters DB's
  `lft_user_groups` (Tortoise: world DB), alive while the creator is online;
  queueing always starts a role check, even solo. The TortoiseBots hooks
  are stubs (`LFTIsBotManaged`, `LFTGetBotRoles` in `LFTMgr.h`): wire them
  to the module loader when phase 6 ports it.
- Item scripts: the core has no item script hook, so Tortoise's item
  scripts become spell scripts on the item's use spell. The converter's
  `ITEM_SCRIPT_SPELLS` in `tools/cleanup.py` maps the item script name to
  the spell script and sets it on `spell_template` (add new pairs there).
  A script that destroys or swaps the cast item calls
  `spell->ClearCastItem()` first, or the spell is interrupted.
- Battlegrounds: Turtle's start texts are `mangos_string` ids (VMaNGOS's
  are broadcast texts), so a battleground marks its texts as such
  (`SendStartMessage`); five Turtle strings whose ids VMaNGOS uses sit at
  11101-11105 (the dump renumbers them). Battlegrounds spawn extra
  creatures with Tortoise's `AddCreature`/`DelCreature`/`GetBGCreature`.
  Start points missing from WorldSafeLocs.dbc (Blood Ring 9000/9001) are
  hardcoded in `BattleGroundMgr`, as in Tortoise.
- Limits (`World::CanSendMailThisHour`, `CanWhisperTarget`): per account in
  memory under one mutex; `AutoRestart.*` is off by default because the
  process only comes back with a container restart policy.
- Turtle's own NPC scripts of these systems live in
  `src/scripts/world/npcs_turtle.cpp` (event scripts in their own files,
  e.g. `world/mirage_raceway.cpp`). Their script names come into the dump
  with the next `build_dump.sh` run; until then set them by hand on the test
  server.

## Turtle's content scripts (phase 5)

- Tortoise keeps instance scripts in `src/scripts/dungeons/<name>`; the
  fork sorts them by zone like VMaNGOS. Find the zone from the entrance
  in `AreaTrigger.dbc` (`5875/dbc/` in the game volume) and
  `AreaTable.dbc`; `docs/PLANS.md` and `docs/CHANGELOG_HISTORY.md` record where each one went.
- A Turtle-only folder is copied, then added to `src/scripts/CMakeLists.txt`
  (block "TortoiseWoW instances and zones (phase 5)" at the end of
  `SCRIPTS_SRCS`) and to `ScriptLoader.cpp` (declarations and calls in
  blocks of the same name after `AddSC_warrior_spell_scripts`).
- Every `AddSC_` a ported or restored file defines must be called from
  `ScriptLoader.cpp`, also for scripts that live in `src/game` (Tortoise
  registers `generic_spell_ai` there; forgetting it left 38 creatures
  without their AI). The converter's `known_script_names` only counts names of
  called `AddSC_` functions, so a forgotten call shows up as a held-back
  name, not as a startup error.
- Missing script API goes into the core in its own commit marked
  "TortoiseWoW script API", not into the scripts. Already there:
  `UNIT_STAT_*` aliases of `UNIT_STATE_*` (`TortoiseUnitStateNames`),
  `CanCastResult::SPELL_CAST_OK`, `EventMap`, `Chat.h` and `Group.h` in
  `scriptPCH.h`, `GenericSpellAI` (`src/game/AI`; casts `Creature::m_spells`,
  the charm spells that replace the template's spell1-4), `PMonsterEmote`,
  `MonsterSendTextToZone`, `MonsterSay/Yell(std::string)`,
  `GetPointBehindObject`, `isFacing`, `GetRandomPlayerInRange`,
  `GetNearestVictimInRange(range, min, includeCreatures)`, `CastStop`,
  `FindLowestHpHostileUnit`, `GetTemplateMeleeDamage`, `sLog.outError`
  and the other `out*` printf wrappers, `UNIT_STATE_CANT_ROTATE`
  (0x40000000), `CF_IGNORE_LOS`, `MonsterSayToPlayer`,
  `UNIT_FLAG_DISABLE_MOVE`, `AbilityTimer` (`AI/AbilityTimer.h`),
  `MovePoint` and `SummonCreature` taking a `Movement::Location`,
  `Creature::SetCallsForHelp`.
- Turtle's changes to scripts VMaNGOS also has: Turtle's copy of a VMaNGOS
  file is partly older VMaNGOS code that Turtle never updated (it forked in
  2019 and synced by hand until 2024). Never take Turtle's whole file, and
  never take a Turtle hunk only because a 3-way merge offers it. Check
  each one with `docs/turtle-port/legacy_check.py FORK_PATH TURTLE_PATH
  --ref development`: a Turtle line found in an older VMaNGOS version of
  the file is old code and VMaNGOS's newer code stays (texts as broadcast
  ids, `SpellCaster*` signatures, newer fixes); lines VMaNGOS never had,
  and removals of lines VMaNGOS already had in 2019, are Turtle's own
  changes and are ported into VMaNGOS's file. VMaNGOS's renames of the
  old French identifiers make many hunks look different that are not.
  A Turtle line that matches only VMaNGOS versions older than the 2019
  fork point can still be Turtle's (Kel'Thuzad's Blood Tap 18 s, Chains
  60-90 s, with "from classic logs" comments): compare with
  `git show $(git rev-list -1 --before=2019-12-01 development):FILE`.
  legacy_check also counts Turtle's comment and capitalisation edits,
  `static_cast`, `MAP_*` written as numbers and Turtle's older spell
  script registration style as "turtle" lines: read the hunks, don't
  apply them all. Port changes by hand into VMaNGOS's code where that is
  clearer, marking changed values `// Turtle (VMaNGOS: ...)`.
- `apply_turtle.py` (scratchpad tool) skips brace-only hunks; when a
  content hunk opens a block whose closing brace was in a skipped hunk,
  the braces end up unbalanced. Always read `git diff` after it.
- A script VMaNGOS deleted comes back only if Turtle's world DB still
  names it (its `UPDATE ... script_name` line is in
  `sql/turtle/heldback/scripts.sql`); one no DB row uses is dropped (`npc_guardian`,
  `npc_boss_vam`). Where VMaNGOS moved an event to another object
  (Darrowshire: creature 14495 to GO 177526), VMaNGOS's version stays and
  the dump cleanup removes Turtle's old data for it.
- Turtle's `miscellaneous/random_scripts_0.cpp` is the fork's
  `world/npcs_special.cpp` and `gameobject_scripts.cpp` is
  `world/go_scripts.cpp`. Turtle's `GetContentPhase()` checks become
  `sWorld.GetWowPatch()`: content phase 1 = `WOW_PATCH_104`, 2 =
  `WOW_PATCH_109`, 3 = patch 9 (1.11). Turtle's `SpellHit(WorldObject*`
  or `(Unit*` overrides take `SpellCaster*` (`ToUnit()` where a unit is
  needed).
- Differences the scripts must respect: template health is restored with
  `InitStatsForLevel()` (Tortoise's `health_min/max` fields don't exist);
  `ApplyCastTimePercentMod` is a factor kept on the unit, reset on respawn
  but not on evade, so a script that applies it calls
  `ResetCastTimePercentMod()` in `Reset`.
- Delayed lambdas (`DoAfterTime`, `m_Events`) that keep a pointer to
  anything but their own queue's owner take a guid and look it up on the
  map (`GetMap()->GetUnit(guid)`) when they run. For whole files,
  `docs/turtle-port/guardlambdas.py FILE` does it (run `--dry` first; read
  what it reports), then `unguard_unused.py FILE` drops the lookups of
  captures the body never uses. AI members that outlive one update (a `Player*` of
  the player on the quest) become guids too.
- Scripts VMaNGOS replaced with database data (EventAI, spell lists,
  event scripts) while Turtle's world still names the old script: use
  VMaNGOS's data through a converter cleanup rule
  (`vmangos_migration(vmangos_src, 'ID')`) only when the migration is
  still in `sql/migrations` (not `old_migrations`), `migclash.py` finds
  no key it inserts over Turtle's rows, it needs no rows Turtle lacks
  (conditions, waypoints, `creature_ai_events`: check the test DB), and
  the logs stay clean after applying it. Otherwise the C++ comes back
  (`git show COMMIT -- FILE | git apply -R --3way`). When Turtle's copy
  of the old script is VMaNGOS's code unchanged and a rule works, the
  rule wins. A VMaNGOS rework whose migration clashes gets its C++ part
  reverted (Deadmines `a28c51476`, BFD `77e24ddcd`, WC `6a1409d03`):
  expect conflicts when upstream touches those files again.
- Never delete a row of `migrations`, even for a reverted rework: the
  core refuses to start when any migration id is missing, and the dump
  records them all. To try a migration on the test DB, run only its body
  (`cleanup.vmangos_migration()`); the file's own procedure skips ids
  that are already recorded.
- Tortoise script API that maps to something else here: `GetContentPhase()
  < CONTENT_PHASE_2` → `GetWowPatch() < WOW_PATCH_109`; `VIRTUAL_ITEM_SLOT_0/1`
  → `BASE_ATTACK`/`OFF_ATTACK`; `newscript->GOOpen` → `pGOOpen`;
  `SendPlaySpellVisual` → `SendPlaySpellVisualKit`; `sLog.out(LOG_X, ...)`
  → `sLog.Out(LOG_BASIC, LOG_LVL_..., ...)` or `sLog.Player(...)`;
  `SELECT_FLAG_NO_PET` does not exist (and check the argument order of
  `SelectAttackingTarget`: the third is a spell id or entry, flags come
  fourth); `GetFarthestVictimInRange` has no `includeCreatures`;
  `GameObject::Deactivate(sec)`, `Pet::IsEnabled`, `canSeeVendorList` and
  `GameObjectAI::GetDebugInfo` are Tortoise's only. Added to the core:
  `AnyPlayerInObjectRangeCheck(obj, range, 3d, check_alive)`,
  `ReputationMgr::SetSingleReputation`. Tortoise's `ScriptObjects.h`
  (`PlayerScript`, `AreaTriggerScript`, `AllGameObjectScript`) belongs to
  its Eluna layer and is not in the core: leave such hooks out with a
  comment and a `docs/PLANS.md` / `docs/AUDITS.md` note. The core builds as
  C++14: no structured bindings or `if (init; cond)`.
- Removing scripts from a big Turtle file (already ported elsewhere, item
  scripts, names Turtle's DB never assigns): `dropreg.py FILE NAMES` for
  the registrations (it handles `RegisterSelf(false)`), then `dropdefs.py
  FILE FUNCTIONS` for the functions they pointed to; the compiler finds
  the helpers left behind. In zsh, word lists in a variable do not split:
  run such loops in `bash`.
- Script names of new scripts are held back in
  `sql/turtle/heldback/scripts.sql` until the dump is rebuilt. To test before that,
  pick the `UPDATE ... script_name` lines (and `script_waypoint` rows) for
  the names the new folders register and run them on the test DB:
  `docs/turtle-port/heldback_for.py FOLDER... | <test DB client>` (folders
  below `src/scripts`).
- Test an instance by teleporting the probe in (`.go xyz x y z map`, the
  coordinates of one of the instance's creature spawns) and check that the
  zone loads and the logs are unchanged. Map 45 (Scarlet Citadel) has no
  terrain or Map.dbc row in the 1.18.1 client.

## Module system and hooks (phase 6)

- `src/game/ScriptObjects.h` (Tortoise's, without Eluna) and the
  `ScriptRegistry` at the end of `ScriptMgr.h`. VMaNGOS's scripts still
  register through `ScriptLoader.cpp`; the registry only holds modules and
  Turtle's script objects. DB-bound script objects (`CreatureScript`,
  `AreaTriggerScript`, ...) count as known names in the missing-script check,
  and `ScriptMgr`'s dispatch falls back to them. Script objects keyed by
  entry or guid (`AllGameObjectScript`, `PlayerScript`) have no script name:
  look for them in Tortoise's script files, not in the world DB
  (`balor.cpp`, `northwind.cpp`, `moonwhisper_coast.cpp`).
- A Tortoise hook call goes to the matching place in the fork:
  `docs/turtle-port/hookport.py REPO REF TPATH [FPATH]` places what it can
  find by context and lists the rest; review every placement (variable
  names, a different function, order against the neighbouring hooks).
  `strip_eluna.py` drops Tortoise's `ENABLE_ELUNA` blocks.
- Where the cores differ: `CanPacketReceive` sees the client's raw packet,
  which `QueueBinaryPacket` keeps on the `ClientPacket` only while a module
  hooks it (`ScriptRegistry<ServerScript>::HasEnabledHook`);
  `CanPacketSend` is in both `SendPacket` overloads. The damage and heal
  modifiers work on whole numbers and replace the core's float result only
  when a module changed it. `TransportScript` takes a `GenericTransport`.
- Not ported: Eluna (kept opt-in and isolated, `Eluna.Enabled = 0`). The module SQL auto-updater is implemented (`[ModuleSQL]` in `Master.cpp` applies and registers module migrations in `module_migrations`); item scripts dispatch through the item's use spell. `module_string` comes with the dump.
- Headless sessions (`Server/SessionTransport.h`,
  `Server/HeadlessSessionMgr.*`, `Handlers/PlayerLoginQueryHolder.*`): a
  module's character session without a socket, owned by the manager in
  `World` (`sWorld.StartHeadlessSession`/`Stop…`/`GetHeadlessSessionState`).
  They live next to VMaNGOS's PlayerBots, which stay `Network` sessions
  without a socket (`GetBot()`), so `!GetSocket()` does not mean headless:
  ask `IsHeadless()` or `HasNetworkTransport()`. A headless session may
  queue chat in `LANG_UNIVERSAL` (Tortoise takes it from anyone; VMaNGOS
  only for AFK and DND messages). Its packets never go to the async stage
  (`World::ProcessAsyncPackets` walks the client sessions only):
  `QueuePacket` puts them on the world stage, which the manager's update
  runs. Every login carries a
  request token checked in the callback; a client logging in to a headless
  character cancels a pending one or reclaims the live Player. Headless
  sessions never write `account.online`. The fork has no pdump character
  lock, so Tortoise's `IsCharacterLocked` checks have no counterpart.
- Character creation (`Handlers/CharacterCreation.*`) runs on VMaNGOS's
  `Player::SaveNewPlayer`, which writes rows without building a Player:
  `PlayerScript::OnCreate` has nothing to pass and is not called. The
  module form commits directly (`SaveNewPlayer(..., true)`); the packet
  handler goes through the same function with its own session.
- Module read accessors live next to VMaNGOS's own names (VMaNGOS
  `GetTargetWithIcon(RaidTargetIcon)` beside Tortoise's
  `GetTargetIcon(uint8)`). Check which thread owns a structure before
  exposing it: VMaNGOS's LFG queue runs on its own thread, Tortoise's does
  not. The LFT (group finder) module API came with the LFT port itself.
- Tortoise's channel hooks moved out of `Channel::Say` into `AsyncSay`
  because Tortoise delivers channel messages on a broadcaster thread.
  VMaNGOS has no broadcaster: `Say` runs on the caller's thread, so the
  hooks stay in `Say` after its delivery checks. A module command is a
  `ChatCommand` with `ModuleHandler` (a free function) instead of the
  member `Handler`.
- Don't edit sources while a build runs: Ninja keeps an object compiled
  from the old text when the edit lands during its compile (the output is
  newer than the input). If it happened, `touch` the changed files.

## TortoiseBots on the fork (phase 6, step 5)

- The module is its own checkout in `modules/TortoiseBots` (gitignored by
  the fork), branch `vmangos`. Its core differences live in the module, not
  in the core: `TortoiseBots.cmake` detects VMaNGOS (`class GenericTransport`
  in `Transports/Transport.h`) and sets `TORTOISEBOTS_CORE_VMANGOS`, C++17 for
  the module target (the core stays C++14) and the include path of
  `vmangos-compat/`. `VmangosCompat.h` maps renamed enums, members and
  functions; `VmangosSessionHandlers.h` (generated by
  `vmangos-compat/gen_session_handlers.py <core root>`) wraps the raw packet
  the module builds into the typed packet each VMaNGOS handler takes.
  Regenerate it after a rebase that changes a handler's signature.
- Core side (`TortoiseBots core API` commit): Tortoise-shaped accessors and
  overloads only (`CanStoreItem` with an `Item*`, `GetCombatReach(Unit*)`,
  `Map::GetTransports`, `WorldSession::QueuePacket(WorldPacket*)`, ...).
  Types shared between the C++14 core and the C++17 module must not change
  layout with the standard: `nonstd::shared_mutex` is
  `std::shared_timed_mutex` outside MSVC for that reason. The module reaches
  `sLog` through `Log::Instance()`, the one singleton instantiation.
- Threading: channels have no locks and are handled in the packet stage, so
  a bot joins and talks in a channel by queueing `CMSG_JOIN_CHANNEL` and
  `CMSG_MESSAGECHAT` on its session (`TbSayInChannelAsClient`), not by calling
  `Channel` directly. The LFG queue has its own thread: ask
  `Player::IsInLFG()`. A map's transports are fixed after map creation.
- Turtle's content phase is the fork's patch (phase 2/3/4 =
  `WOW_PATCH_109`/`111`/`112`); `areatrigger_teleport.required_phase` became
  patch columns in the converter. Without a VMaNGOS counterpart:
  `PLAYER_EXTRA_GM_DISABLE_SOCIAL` (no-op), `unit_flags` when spawning
  (passed as 0).
- The world tables and rows come with the converter's dump (made from
  TortoiseWoW's migrated world DB); the wrapper's `apply-updates.sh` applies
  only the module's character migrations, tracked in
  `characters.tortoisebots_migrations` (the fork's `migrations` table holds
  ids only). Two are recorded as skipped: `20261018120000_char.sql`
  (Tortoise's `playerBytes`) and `20261108120000_char.sql` (Tortoise's updater
  table). A new character migration that touches a core table needs the
  same check against the fork's schema.
- VMaNGOS stops the server (`ASSERT` in `HandleMySQLError`) on an unknown
  column or table, a parse error or any other unhandled SQL error, where
  Tortoise only logs. The module's raw SQL on core tables names the columns
  through `runtime/CoreSqlColumns.h` (`TB_COL_*`: `deleted_time` for
  Tortoise's `deleteDate`, `guild_id`, `owner_guid`, `item_guid`, ...; the
  content phase read back from the converted `patch` columns). Before using
  a module update, compare its SQL with the fork's schema (list the columns
  of both databases from `information_schema`, then search the module's
  string literals for names only Tortoise has).
- Compat proxies that stand in for CMaNGOS storages must be cheap:
  `sGOStorage.GetMaxEntry()` is a loop bound over Turtle's 7 million
  gameobject ids, so it caches its bound (`CmangosMapUpperBoundCache`).
- The recruiters (`creature_template` 95000-95067,
  `tortoise_mercenary_hire`) keep their script name because the converter's
  `known_script_names` also reads `modules/` and script objects named in
  their constructor (`CreatureScript("...")`). A dump built without the
  module checkout holds them back.
- `tools/verify_penqle_host_contract.sh --core` passes except its legacy
  PlayerBots check, which fails by design (`BUILD_PLAYERBOTS` is `OFF` by
  default so `TortoiseBots-extended` is isolated safely; pass
  `-DBUILD_PLAYERBOTS=ON` only for `build-core-only` without TortoiseBots). Keep
  local test builds and staging in
  `../../vmangos-test-builds` (`build-tortoisebots`, `build-core-only`).
- Hire test (probe): `.bot hire priest heal` with `HireAnywhere`, then
  `.bot roster`, `.bot action follow`, `.bot uninvite <name>`. The companion
  logs in headless, joins and talks in the party, and its character is
  deleted when it leaves.

## Startup errors: keep them at zero

The server with Turtle's world starts with no lines in `DBErrors.log` and no
`ERROR` lines in `Server.log`, apart from this list of known lines. Each one
is either VMaNGOS's own, or Turtle data that Tortoise reports the same way:

| Line | Why it stays |
| --- | --- |
| `Loaded reputation_reward_rate, table is empty!` | VMaNGOS's own world gives it too |
| `Script registering but script_name … is not assigned` (4: `spell_huhuran_wyvern_sting`, `npc_res_fixes`, `npc_korrak_the_bloodrager`, `mob_stone_keeper`) | VMaNGOS scripts that Turtle's data (or VMaNGOS's own 1.12 data) no longer assigns |
| Quests 41361, 41362 `RequiredSkill = 750` | Turtle's jewelcrafting skill, not in the server DBC; ported with jewelcrafting |
| Quest 41633 `ZoneOrSort = 1075` | Turtle data, quest log heading only |
| GO 181056 (Naxxramas transport) TaxiPath 436 | Path not in Turtle's DBC; Tortoise skips the transport too |
| GO 210287 (Dimensional Portal) spell 0 | Turtle data |
| Spell 25918 in `spell_threat` redundant | Comes from the spell chain; Tortoise logs it too |

Any other line after your change is a bug in the port, not noise:

- If the data is wrong for VMaNGOS, fix the converter or add a migration.
- If the core lacks a Turtle feature, port it or hold the data back.
- Never silence a check in the core to get a clean log.

To read the logs, start mangosd until "World initialized" and collect
`DBErrors.log` and the `ERROR` lines of `Server.log`. The wrapper's
`./control.sh mangos_foreground` runs it in a terminal.

The start is not the whole check: many checks run only when something
spawns, moves or talks near a player. After a change to data or to code that
players reach, log in on the test realm and play a little: create a character,
enter the world, look around, use the changed feature. The maintainer's
benilla client does this unattended (a probe account on the test realm, a
screenshot, GM commands, Lua in the live UI, and probes for battlegrounds
(`WOW_PROBE_BG`, Alliance only: it uses the Stormwind battlemasters) and
trainers (`InteractUnit` plus the trainer API)); then read the logs again.
Probe pitfalls: the probe Lua starts about 10 s after login, so give the
run at least 20 s; it runs again after every world entry (a cross-map
teleport), so guard it with a global (`if Done then return end Done=true`);
a GM command applies to the current target, so `ClearTarget()` first (or
`TargetUnit("player")` for commands such as `.quest remove` that need
one); a bind-on-use item waits for `ConfirmBindOnUse()` before the
client sends anything; a GM command sent right after a cross-map `.go` is
lost in the teleport; Turtle's addon channels answer `SendAddonMessage(prefix,
msg, "GUILD")` without a guild (`CHAT_MSG_ADDON`, arg1 prefix, arg2 text).
To let a probe character die (hardcore tests), run with `WOW_GOD=off
WOW_GM=off`: the client otherwise re-arms `.cheat god on`, which holds the
character at 1 health. A fall after a GM teleport deals no damage, and
`.die`/`.damage` refuse hardcore characters: `.go xyz` next to monsters far
above the character's level instead. `.revive` does nothing on a hardcore
character (one life), so a dead test character needs `mortality_status` 0
in the database first, then `.revive`, then `.toggleinferno` with itself
selected. A ghost cannot `/say`: send GM commands with
`SendChatMessage(cmd, "GUILD")`. What the client received is in
`benilla-config/cache/<realm>/gameobjectcache.bin` of the run's `/tmp/benilla-run-*`
folder (a gravestone's name, for one).
More pitfalls: a command sent in the frame of a `TargetByName` still
applies to the old target, so leave a second between the two; a raid
instance lets a lone character in only in GM mode (`WOW_GM=off`, then
`.gm on`, `.go xyz …`, `.gm off`); `.damage N` without a school calls
`DealDamage` directly and skips a script's `DamageTaken`, `.damage N 1`
goes through it; a flight master with a gossip menu needs
`SelectGossipOption(1)` on `GOSSIP_SHOW` before `TAXIMAP_OPENED`, and a
flight needs money (`.modify money`; `RUST_LOG=info,benilla_app::ui_taxi=debug`
shows the server's reply code); console-only commands (`character erase`)
go through `script -qc "docker compose -p <project> attach --sig-proxy=false
mangos" /dev/null` with the line and then Ctrl-p Ctrl-q on its input.
The logs live in tmpfs and vanish when mangosd dies: for a crash, run it
under gdb in a throwaway container (`docker compose run` of the mangos
service with gdb installed, `DEBIAN_FRONTEND=noninteractive`) and repeat
the probe; the release build keeps function names. Known lines that come up
while playing:

| Line | Why it stays |
| --- | --- |
| `GameEventMgr: [Dragons of Nightmare] instance 0 of map N not found!` every two minutes | VMaNGOS's own: the event looks for its dragons on continents nobody has loaded yet (upstream backlog) |
| `Player::AddCooldown> Spell(2457) ... already existing cooldown?` on a new warrior's first login | VMaNGOS's own (upstream backlog) |

## Editing the source

Some files use CRLF line endings (`src/game/Objects/Unit.cpp` among them).
Keep each file's endings: a script that reads and writes text without
`newline=''` turns the whole file into a one-line-per-line diff. Two aura
table lines next to each other end up in one diff hunk: when splitting work
into commits, check that each commit's table only names handlers that commit
defines.

Tortoise's functions often sit elsewhere in VMaNGOS. Where to put a hunk:

| Tortoise | VMaNGOS |
| --- | --- |
| `WorldObject::` spell and damage bonus functions (`Object.cpp`) | `SpellCaster::` (`SpellCaster.cpp`) |
| `WorldObject::MeleeSpellMissChance` and `Unit::MeleeMissChanceCalc` | one function, `SpellCaster::GetMeleeMissChance` |
| `Unit::IsSpellCrit` (chance part) | `Unit::GetSpellCritChance` |
| `Pet::UpdateStats`, `Pet::UpdateMaxHealth`, `Pet::UpdateMaxPower` | `Creature::` versions with `IsPet()` checks |
| `Unit::GetCombatReach(Unit const*, bool, float)` | `Unit::GetCombatReachToTarget` |
| `getPetType()` | `GetPetType()` |
| `GetSpellCooldownMap()` loops that remove cooldowns | `Player::RemoveSomeCooldown(lambda)` |
| `ProcDamageAndSpell(victim, flags, ...)` | `ProcDamageAndSpell(ProcSystemArguments(victim, flags, ...))` |
| `CalculateSpellDamage(target, spell, eff, bp)` (effect value) | `CalculateSpellEffectValue` |
| `AddSpellAndCategoryCooldowns(spell, itemId)` | `AddCooldown(spell, itemProto)` |
| `UI64LIT(x)`, `UNIT_STAT_*`, `SPELL_ATTR_NEGATIVE` | `uint64(x)`, `UNIT_STATE_*`, `SPELL_ATTR_AURA_IS_DEBUFF` |
| `sLog.outError`/`outString`, `DEBUG_LOG` | `sLog.Out(LOG_BASIC, LOG_LVL_ERROR/MINIMAL/DEBUG, ...)` |
| `PMonsterEmote(fmt, ...)` | `MonsterTextEmote(text)` |
| `WorldObject::DealHeal` | `SpellCaster::DealHeal` |
| `Channel::AsyncSay` | `Channel::Say` |
| `ObjectMgr::IsConditionSatisfied` | free `IsConditionSatisfied` (`Conditions.cpp`) |
| `WorldSession::ProcessChatMessageAfterSecurityCheck` | `SanitizeChatMessageAndProcessCommand` |
| `WorldSocket::OnSocketOpen`/`OnSocketClose` | `WorldSocket::Start`/destructor |
| `Transport` (script hooks) | `GenericTransport`; waypoint via `GetCurrentWaypointId()` |
| `GetSpeedRatePersistance(...)` as `UpdateSpeed` ratio | plain `UpdateSpeed(type, false)` (Tortoise never sets it) |

### Spell scripts

`src/scripts/spells/*.cpp` and `spells_turtle.cpp` are TortoiseWoW's files
(taken from its origin/main), under VMaNGOS's license header. VMaNGOS scripts
the Tortoise file lacks are appended after a `// VMaNGOS scripts that
TortoiseWoW does not have` line, but only where Turtle has no script of its
own on those spells (check `spell_template.script_name` in Tortoise's
`tw_world`). Rules when porting or updating them:

- The core is C++14: `optional`/`nullopt` (nonstd), no `if (init; cond)`.
- Tortoise's script API is mostly in place (hooks in `ScriptMgr.h`, the
  overloads and getters marked "TortoiseWoW script API"). Add what a script
  still needs to the core, in a commit of its own, rather than rewriting the
  script.
- `DealDamage` takes Tortoise's `addThreat` as its last parameter.
  Tortoise's `CastCustomSpell` has an `addThreat` before `originalCaster`
  that VMaNGOS does not: a ninth `true`/`false` argument would silently
  become the original caster GUID, so drop it.
- Aura `m_amount` is `float` in VMaNGOS and `int32` in Tortoise:
  `std::max(0, m_amount)` needs a cast.
- A name may be registered only once over all of `src/scripts`
  (`grep` the `Register*Script("…"`/`->Name = "…"` names for duplicates):
  VMaNGOS moved some generic ones into boss files.
- Every registered name must be assigned in the world database, or the start
  logs `Script registering but script_name … is not assigned`. The converter
  takes the core's names from `->Name = "…"` and every `Register…("…"`
  helper; rebuild the dump after adding or removing script names. Turtle
  often scripts a spell under another name than VMaNGOS (`spell_item_…`):
  then VMaNGOS's script is never assigned and is dropped or unregistered
  with a comment naming Turtle's script.
- Scripts that need a Turtle system the core lacks stay out (listed in a
  comment above `AddSC_turtle_spell_scripts`); their names stay held back.
- When Tortoise moved a spell into a script it also deleted the core case;
  VMaNGOS's core still has it, so both may run. The script hook comes
  first for effects (`OnEffectExecute` returning false skips the core),
  and an aura's `OnProc` decides unless it returns `nullopt`. In other
  places the core case runs first or on top: `Aura::TriggerSpell`'s
  per-spell cases return before `OnPeriodicTrigger`, `PeriodicTick`'s
  per-spell tick math runs next to `OnPeriodicDamageCalculateAmount`,
  `CalculateDotDamage`, `SpellHealingBonusTaken` and
  `CalculateCustomCoefficient` add on top of a script's bonus. After a
  rebase or a new class commit, run `tools/missing.py --removed` in the
  wrapper and check each hit on a scripted spell: remove the core case if
  it doubles or blocks the script (with a comment naming the script), and
  leave VMaNGOS code the script already overrides.

## Rebasing on development

Only the designated integration agent performs a shared history rewrite; a
reviewed plan, recoverable reference and relevant checks are required, and
workers must not independently rebase, reset, switch or rewrite the shared
branch. On a rebase:

1. Fast-forward `development` to `upstream/development`; it must have no
   local commits. Do not treat `development` and the Turtle port branch as
   interchangeable.
2. `git rebase development` on the active Turtle port branch (the current
   maintainer branch is `main` in this checkout; `tortoise-1181` may exist in
   other clones). The wrapper's `./control.sh update_source` does this when
   available and stops on conflicts; it also moves TortoiseBots' local `main`
   to `origin/main` and rebases `vmangos` onto it, and reports a
   `VmangosSessionHandlers.h` that no longer matches the core's handlers.
3. Resolve each conflict in the spirit of the commit: keep VMaNGOS's new
   structure and put Turtle's behaviour back into it. If upstream now fixes
   what a local commit fixed, drop the local commit only where verified
   Turtle-specific behavior is not lost. Record old-to-new commit mappings
   and tree/migration-integrity checks for any rewrite.
4. Check upstream's new code against the differences table above: new enum
   values, new load checks, new 16-bit fields.
5. Build, apply the new migrations to Turtle's world, start the server, and
   compare the logs with the start before the rebase. New errors usually mean
   a new upstream check or migration that Turtle's data trips over: fix them
   in the converter, or with a migration on the branch.
   Upstream's new world migrations pick ids that are free in VMaNGOS's world,
   which Turtle's world may already use: run them first on a scratch copy of
   the world (`mariadb-dump mangos` into a new database, the body without the
   procedure wrapper through `mariadb --force` lists every duplicate key).
   Move Turtle's rows with a migration named one second before upstream's,
   with all their references. Then start the server: rows upstream adds for
   spawns that Turtle holds under other guids (Turtle renumbered many of
   VMaNGOS's 30xxxx spawns; match them by position in VMaNGOS's world) and
   VMaNGOS conditions Turtle's world lacks show up as load errors. A
   migration one second after upstream's gives those spawns VMaNGOS's guids
   back and adds the missing rows (both in "Gnomeregan rework: fit Turtle's
   world around it").
6. After a module update, check its new SQL on core tables against the
   fork's schema (see "TortoiseBots on the fork") before starting: VMaNGOS
   stops on an unknown column.
7. Run the wrapper's tests (`bash tests/control-update-rebase.sh`,
   `bash tests/fold-fixups.sh`) when the wrapper is available.

The wrapper's `./control.sh update` does all of it for a running realm:
backup, rebase, build, world dump and migrations, restart. A conflict stops
it at step 2 with everything else untouched. TortoiseBots lives at
https://gitlab.com/tortoisebots/TortoiseBots (it left GitHub on 2026-12-11).
When its remote cannot be reached, the module stays at its local `main` and
the update goes on. Force-push, destructive operations, deletion of recovery
references and publication require explicit maintainer approval.

## Migration index before SQL edits

Before inspecting, adding or correcting SQL under `sql/migrations`, consult the
offline migration index: read `tools/migration_index/README.md` and
`docs/database/migration-index/agent-workflow.md`, run
`python -B tools/migration_index/mi.py check` (read-only; run `build` if stale
for an implementation task, but read-only audits must not run mutating index
commands merely to refresh) and use
`record`/`column`/`overrides`/`conflicts`/`dependencies` for existing lineage
and overlaps. Active root is direct `sql/migrations` children only: never
inspect or use `sql/old_migrations`. Direct manual editing of active SQL is
prohibited: only positively established Draft migrations may be edited through
the owner-gated index workflow; Immutable/Unknown/Superseded migrations are
corrected with a new forward-only migration (which may be an independent commit
when folding would violate dependency/history order). Never change `migrations`
ledger rows, never hand-edit generated artifacts, and never treat the index as
runtime/gameplay proof. Fixture verification is synthetic only; real
maintenance apply requires fail-closed eligibility, disposable MariaDB
verification evidence and the owner's exact plan-digest approval
(`docs/database/migration-index/owner-runbook.md`). Read-only audits update
only the mandatory master tracking files; do not trigger unrelated builds or
live SQL.
