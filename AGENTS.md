# Agents on the tortoise-1181 branch

## Solo GM realm scope

The maintained Turtle WoW 1.18.1 VMaNGOS realm is a private solo-play server for the maintainer, who plays as GM alongside TortoiseBots. Treat this as the deployment target when triaging issues and planning work.

- Skip issues and changes whose sole purpose is commercial launch, supporting many human players, restricting intended gameplay permissions, or preventing an advantage over other human players. Preserve intentional GM and PTR privileges and bot boosts used for solo play.
- Prioritize stability, save and recovery integrity, and fidelity to TurtleWoW custom content. Preserve bot reaction speed, combat, questing, travel, gearing, and progression. Keep maintenance changes isolated from those behaviors.
- Continue to address defects that affect this solo realm, including unintended authority crossing the realm's trust boundary, data loss, and crashes.

See the [workspace policy](../../AGENTS.md) for cross-project triage.

This branch ports TortoiseWoW 1.18.1 onto VMaNGOS.
Before you port Tortoise code or data, fix a startup error with Turtle's
world, or rebase on `development`, read
`.claude/skills/port-tortoise/SKILL.md`. It holds the rules, the known
differences between the two cores, and the zero-errors check. Claude Code loads
it as the `port-tortoise` skill.

For plans, follow-ups, and verification choices, use the continuous master
files: [master plans](docs/PLANS.md), [master audits](docs/AUDITS.md), and
[the verification guide](docs/turtle-port/verification.md). Landed commits and
donor imports are recorded in [master change history](docs/CHANGELOG_HISTORY.md).

When a change reaches Turtle gameplay or data, compare `core` with the
original TortoiseWoW and stock VMaNGOS references recorded in
[the master audit file](docs/AUDITS.md). Treat the sibling checkouts as
read-only references.

Keep **all** local CMake/Ninja test build directories, test runs, and migration staging strictly inside `C:\Users\Admin\AntigravityProfiles\Projects Twow\vmangos-test-builds` (for example, `build-tortoisebots`, `build-core-only`, `build-all-modules`, and `staging-repack-sql`). **Never** place test build directories inside `core`, `TortoiseBots-extended`, `Turtle wow modules`, or any individual module folder (`modules/*`).

## The commit series

`tortoise-1181` is VMaNGOS `development` plus one commit per Turtle feature,
in this order: client and login, races, auras, spell scripts, spell and
talent rules, quests and world rules, fixes VMaNGOS needs too, Turtle's
systems (titles, challenges, hardcore, transmog, shop, guild bank, group
finder, battlegrounds), instance and zone scripts, the module system. The
first commit holds this file, the skill and the `docs/` tracking masters, the second Turtle's
world database (`sql/turtle`). The last commits, with subjects starting
"Local only:", are features of the maintainer's own realm that are not
Turtle's. They stay last, so that the series without them
is Turtle as it is; a new commit goes before them. `git log --oneline
development..tortoise-1181` is the list of what the port consists of.

The series is rewritten, not appended to, so it stays that list:

- **One feature / one upstream commit per commit (strict 1:1 rule):** Never squash multiple upstream or `tortoise-1181` commits into a single bulk commit. When importing from `tortoise-1181` or upstream, replay/cherry-pick each commit individually (1:1) with `core`-specific features, build/isolation guards, and module hooks kept as separate commits on top.
- A new feature is a new commit.
- A fix to something the branch added belongs in that feature's commit.
  Commit it with `git commit --fixup=<feature commit>` and fold it:
  `./control.sh fold_fixups` in the maintainer's wrapper (it leaves the
  working tree alone, so the next build stays incremental), or
  `git rebase -i --autosquash development`. Build and test before folding.
  When the reason for the fix is worth keeping, add it to the feature's
  message (`git commit --squash=<feature commit>`).
- A fix to lines that a later commit changed cannot move before that
  commit: name the later commit, or keep the change as a commit of its own,
  named after what it does.
- A fix to a line that later commits put code right next to (a prefix
  check in `HandleTurtleAddonMessage`, say) conflicts when folded, although
  no later commit changed the line. Rewrite the file through the series
  instead: `git filter-branch --index-filter` with a replacement that does
  nothing where the old line does not exist yet, then check that the tree
  is the same as before.
- Changes to this file, the skill or `docs/PLANS.md`, `docs/AUDITS.md`,
  `docs/CHANGELOG_HISTORY.md` are fixups of the first commit.
- A bug VMaNGOS has without Turtle is a commit of its own and an upstream
  candidate.
- The world dump is built from the maintainer's Tortoise world, which also
  holds their own changes. A local-only feature is taken out of the dump by a
  converter rule, and its "Local only:" commit brings the data as a migration
  marked `-- turtle-dump: on top` (the dump build neither applies nor
  registers such a migration). A fix of Turtle's data that TortoiseWoW's
  world does not have (a reported bug fixed here first) carries the same
  marker in its own commit: unmarked, the next dump would register it as
  contained and lose it. A local change to data Turtle never touched
  (VMaNGOS's own rows) is not Turtle's either: ask the maintainer whether to
  keep it. A kept one is a commit of its own with a normal migration, and the
  converter takes its rows from the VMaNGOS world with this branch's
  migrations applied (Moon Priestess Amara's patrol around the Dolanaar inn).
- Folding and rebasing change commit ids. Name a commit of this branch by
  its subject (`git log --grep`), never by its id, in messages, docs and
  tracking masters. TortoiseWoW's and VMaNGOS's ids are stable and fine.
- The branch is published by force-push (`--force-with-lease`), and only
  when the maintainer asks, without its "Local only:" commits (they are of
  no use to anyone else): push the commit before the first of them,
  `git push --force-with-lease origin <that commit>:tortoise-1181`. Tag the tip that is replaced
  (`archive/tortoise-1181-YYYYMMDD`) when someone else may have it. The
  series before the first rewrite is `archive/tortoise_version-20261211`.

## Databases

The databases follow VMaNGOS: a full dump, then the files in
`sql/migrations`, applied once each in name order.

- **World:** the dump is Turtle's world, in `sql/turtle` with the converter
  that builds it and the data it holds back (see the README there). The
  converter built it from VMaNGOS's world of the same date and TortoiseWoW's
  world; it has every VMaNGOS migration up to that date applied and
  registered, so VMaNGOS's later migrations and this branch's run on top of
  it as they do on VMaNGOS's own dump. The world holds content only, and a
  rebuilt dump replaces it at any time without touching a character.
- **Characters, accounts, logs:** VMaNGOS's schemas plus migrations. A
  feature that stores something about a character or account adds a
  `characters` or `logon` migration. Nothing else ever changes these
  databases, so an update of the server never needs a conversion.
- **A migration that a realm has applied is never edited**: the realm skips
  it by name. Correct it with a new migration file (which still belongs in
  the feature's commit). Write migrations so that they can run twice.

## Read-Only Reference Flag (`tortoise-wow-original-dev`)

- **NEVER edit `C:\Users\Admin\AntigravityProfiles\Projects Twow\Turtle wow core\tortoise-wow-original-dev`**.
  Treat it strictly as a read-only reference flag for Turtle WoW custom content
  (spells, talents, items, creatures, quests, encounters, etc.) that must not
  be altered or overwritten when importing upstream or playerbot features.
  Shared/stock VMaNGOS and Playerbot systems present in both may be altered,
  fixed, or improved.

## Continuous Tracking Docs (Plans / Audits / History)

Maintain three distinct, continuous master files in `docs/`. **Never** create separate `.md` files per plan, per audit, or per history entry.

| Domain | Master file | What belongs there |
| :--- | :--- | :--- |
| **Plans** | [`docs/PLANS.md`](docs/PLANS.md) | Implementation, import, remediation, and verification plans: status register (`PLANNED`/`ACTIVE`/`PARTIAL`/`DONE`/`DEFERRED`/`EXCLUDED`), source category, next check, and a dated plan timeline. |
| **Audits** | [`docs/AUDITS.md`](docs/AUDITS.md) | Donor/cross-core/provenance audits: audit register (`CORE-AUD-NNN`), normalized source author/checkout/HEAD/range, findings and import candidates with status/evidence, and a dated audit timeline. |
| **History** | [`docs/CHANGELOG_HISTORY.md`](docs/CHANGELOG_HISTORY.md) | Every committed change, fix, donor import, and tracking event chronologically: overview + timeline + complete fork commit ledger, with normalized source category, donor SHA, and observed verification evidence. |

Rules:

- **Categorize by normalized repository author/owner** (from remote owner + branch), not by folder name or shared repo slug. Folder suffixes such as `-dev`, `-updated`, `-main`, or snapshot copies are aliases of one author category; record both category and checkout alias (for example `herzeleid1337` ← `herzeleid1337-twow-dev`; `mserajnik` ← `mserajnik-twow-pre-hardfork`; `Thorsten42` ← `Thorsten42-updated` / `vmangos-Thorsten42-tortoise-1181`; `ileboi`/`ileboii` ← `vmangos-ileboi-playerbots`). Categorize by remote owner and branch because `tortoise-wow` and `vmangos` repo slugs are shared by multiple owners.
- **Pull-based sync into `Twow-Master-Changelog`:** the `Twow-Master-Changelog` agent reads these three master files and Git histories to refresh `MASTER_OVERVIEW.md` and `index.html`. Core agents keep these masters current; they do **not** hand-edit `Twow-Master-Changelog` or maintain separate ledgers/plans.
- **Audit workflow:** when the maintainer asks for an audit of a donor checkout or another location (for example `herzeleid1337-twow-dev`, `mserajnik-twow-pre-hardfork`, `Thorsten42-updated`, `comfycraft-source-main`, or the original TortoiseWoW checkout), update [`docs/AUDITS.md`](docs/AUDITS.md) with what can be imported/changed and from where, update [`docs/PLANS.md`](docs/PLANS.md) if an actionable plan/follow-up is created, and append an audit timeline entry. Only when commits are actually made, record them in [`docs/CHANGELOG_HISTORY.md`](docs/CHANGELOG_HISTORY.md) and mark the candidate landed in `AUDITS.md`.
- **Every commit updates history:** after any `core` commit (code, SQL, config, build, or docs), append a dated entry and ledger row to [`docs/CHANGELOG_HISTORY.md`](docs/CHANGELOG_HISTORY.md) with subject, source category/donor SHA when applicable, changed files, and observed verification. Keep verification levels distinct (source/doc vs compile/link vs SQL vs startup vs in-game); never invent results.
- **Continuous and append-friendly:** preserve prior entries, keep the **Overview → Source Repository Index → Timeline (newest first)** structure readable and detailed, refresh observed HEAD/status drift during audits, and record date/scope of every scan. Docs-only tasks must not modify source, SQL, config, or build outputs; run the relevant document/link checks and `git diff --check`.
