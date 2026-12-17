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
Queue minor or solo world-DB cleanup items discovered during audits in
[master plans](docs/PLANS.md) so they are batched into the next `world` SQL
migration instead of creating standalone single-row migrations.
The [audit and port checklists](.claude/skills/port-tortoise/references/audit-and-port-checklists.md)
hold the core audit/SQL/playerbots checklists and `AUDITS.md` verdict notation;
`python -B docs/turtle-port/verify_all.py` includes the fast
[`verify_compat.py`](docs/turtle-port/verify_compat.py) checker (C++14 and
migration compatibility, driven by `docs/turtle-port/compatibility.json`).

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

- **IMPORTANT — One feature / one change / one upstream commit per commit (strict 1:1 rule for all `core`, `TortoiseBots-extended`, and module commits):** Never squash multiple upstream, donor, or `tortoise-1181` commits into a single bulk commit, and never bundle unrelated code, CI, tooling, or documentation changes into one commit. When importing from `tortoise-1181` or any donor/upstream, replay/cherry-pick each commit individually (1:1) with `core`-specific features, build/isolation guards, and module hooks kept as separate commits on top.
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

| Domain | Master file | Fixed structure |
| :--- | :--- | :--- |
| **Plans** | [`docs/PLANS.md`](docs/PLANS.md) | Overview -> Source repository index -> `## Current plan` -> `## Plan tracker` -> `## Completed plans` -> `## Plan timeline (newest first)` -> Plan policy |
| **Audits** | [`docs/AUDITS.md`](docs/AUDITS.md) | Overview -> Source repository index -> `## Current audit` -> `## Audit tracker` -> detailed audit sections -> `## Port Candidates` -> `## Audit timeline (newest first)` -> Audit policy |
| **History** | [`docs/CHANGELOG_HISTORY.md`](docs/CHANGELOG_HISTORY.md) | Overview -> Source repository index -> Timeline (newest first) -> Complete fork commit ledger -> Verification summary -> How to update this file |

### Layout Lock (do not change)

- **Criticality:** Record Criticality independently of Status and Progress. Use Critical for a demonstrated blocker or severe data-loss risk, High for major stability or gameplay impact, Medium for a bounded functional impact, Low for minor improvements, and Unrated when impact is unclear. Explain the rating in the existing evidence or next-step field. Candidate ratings apply to the donor SHA; plan and audit tracker ratings describe the scope. Update Criticality whenever you add or revise a plan, audit, or candidate. Start each dated audit timeline entry with `- Criticality: <level>` for the overall finding. Reassess provisional ratings using the evidence observed during the review.

- **Maintain this component's master docs in the same change.** Update `docs/PLANS.md`, `docs/AUDITS.md`, and `docs/CHANGELOG_HISTORY.md` where affected. Edit existing rows in place and use the established timeline and ledger insertion points. Preserve the current headings, section order, table headers, column order, and insertion formats. The master changelog pulls these files through its sync.
- **Current summaries and details:** Keep exactly one concise paragraph under `## Current plan` in `docs/PLANS.md` and one under `## Current audit` in `docs/AUDITS.md`, grounded only in existing observed evidence and refreshed whenever scoped reviews or landed work change the picture. At each scoped update, refresh the relevant summary paragraph, tracker row, and detailed section or section entry in place; keep the tracker tables, detailed audit sections, completed plans, Port Candidates, and timelines as supporting detail and dated historical evidence. Never append duplicate summary sections or delete, rewrite, or reorder historical records, candidates, or timeline entries. Core agents keep these masters current for the pull-only sync into `Twow-Master-Changelog` and do not hand-edit that repository.
- **Implementation versus verification:** Set plan progress to 100% once all scoped implementation is committed, and audit progress to 100% once all scoped findings are recorded. Keep Status as `In progress` while compilation, testing, or runtime validation is pending. Name the outstanding check in `Next step` or `Outcome` and record its result in the history when observed. Use a lower percentage while scoped implementation or audit work remains.
- **Never** rename the three files, reorder their top-level sections, remove/rename fixed sections or tables, or change table column order/headers. Only append rows or add new dated entries in the designated places, and refresh the single current-summary paragraphs and affected rows/sections in place.
- **Plan tracker** (`## Plan tracker`) uses exactly `| Plan | Status | Progress | Port / Source | Scope | Linked commits | Next step | Criticality |`; **Completed plans** (`## Completed plans`) uses exactly `| Plan | Status | Progress | Port / Source | Scope | Linked commits | Outcome / evidence | Criticality |`. Use plain readable plan titles and the Status values `In progress`, `Done`, `Planned`, `Deferred`, or `Excluded` as applicable. **Do not introduce coded ID prefixes or letter/number plan or audit codes.**
- **Audit tracker** (`## Audit tracker`) uses exactly `| Audit | Date | Status | Progress | Port / Source | Scope | Linked commits | Outcome | Criticality |` with plain readable audit names (for example `Core source & SQL baseline scan`, `Herzeleid1337 donor audit`). Keep detailed audit sections under matching names.
- **Progress and Linked commits:** `Progress` is an integer percentage from `0%` to `100%`. `Linked commits` lists verified component-repository SHAs as comma-separated backticked short SHAs (for example `` `ca10d22d5`, `9a00f6f16` ``), or `—` when none apply. Verify every SHA exists in the component repository with `git rev-parse --verify <sha>^{commit}`; never put donor SHAs or nonexistent/unverified SHAs in this column.
- **Row maintenance:** after every commit or audit, update the affected row's `Status`, `Progress`, `Linked commits`, and `Next step` or `Outcome`, and add the matching timeline/ledger entry in `docs/PLANS.md`, `docs/AUDITS.md`, or `docs/CHANGELOG_HISTORY.md` as applicable. The `Twow-Master-Changelog` sync tool validates linked commit SHAs against component Git histories and renders progress bars and commit chips automatically; keep the columns parseable and never remove or reorder them.
- **Port Candidates** section heading is exactly `## Port Candidates`; table header exactly `| Port / Source | Component | Donor SHA | Date | Title | Status | Target / Evidence | Criticality |`. Append new candidate rows at the end of the table; update `Status`/`Target / Evidence` in place when things land or are rejected; never reorder columns or rows.
- **Fixed status vocabulary:** `Ported`, `Covered`, `In dump`, `Partial`, `Candidate`, `Deferred`, `Not Ported`, `Superseded`.
- **Fixed Port / Source categories:** `TortoiseWoW`, `herzeleid1337`, `mserajnik`, `Shyalya`, `T-imothy`, `ileboi`, `comfycraft`, `Thorsten42`, `mod-playerbots`, `mod-dungeon-clear`, `mod-ah-bot-plus`, `vmangos`, `TortoiseBots`, `Local` (use `Multiple` only in plan/audit trackers where a plan/audit spans several non-sole sources). Categorize by normalized remote owner + branch; fold checkout-folder aliases to the category (`herzeleid1337-twow-dev` -> `herzeleid1337`, `mserajnik-twow-pre-hardfork` -> `mserajnik`, `Thorsten42-updated`/`vmangos-Thorsten42-tortoise-1181` -> `Thorsten42`, `vmangos-ileboi-playerbots` -> `ileboi`/`ileboii`, etc.).
- **Timeline insertions:** prepend new entries at the top of the relevant timeline as `### YYYY-MM-DD — Title` followed by bullets. Newest first. Never rewrite, delete, or reorder existing timeline entries; preserve historical evidence.
- **Overview/Source index tables** use `| Field | Observed state |` and `| Category (author) | Local checkout alias | Remote / branch | Observed HEAD | Role |`; update observed values during audits, do not restructure.

### Tracking rules

- **Automatic docs update on audit, planning, or commit:** Whenever an audit or planning task is initiated in `core`, automatically update [`docs/AUDITS.md`](docs/AUDITS.md) and/or [`docs/PLANS.md`](docs/PLANS.md) in the same task without waiting for a separate prompt. Whenever any commit is created in `core`, automatically record it in [`docs/CHANGELOG_HISTORY.md`](docs/CHANGELOG_HISTORY.md) (timeline + ledger row) and update the affected plan/audit rows in `docs/`.
- **Categorize by normalized repository author/owner** (remote owner + branch), not by folder name or shared repo slug. `tortoise-wow` and `vmangos` slugs are shared by multiple owners.
- **Pull-based sync into `Twow-Master-Changelog`:** the changelog agent reads these three masters and Git histories to refresh `MASTER_OVERVIEW.md` and `index.html` (unified progress on Overview; per-author progress and filterable candidate dashboard on the Authors tab). Sync validates linked commit SHAs and renders plan/audit progress automatically. Core agents keep these masters current and do **not** hand-edit `Twow-Master-Changelog`.
- **Audit workflow:** when asked to audit a donor checkout or another location, append findings/candidates to the Port Candidates table in [`docs/AUDITS.md`](docs/AUDITS.md), update the Audit tracker/detail section and timeline, and update [`docs/PLANS.md`](docs/PLANS.md) if a plan/follow-up is needed. When commits land, record them in [`docs/CHANGELOG_HISTORY.md`](docs/CHANGELOG_HISTORY.md), update the affected plan/audit row's Status, Progress, Linked commits, and Next step/Outcome, and mark the candidate row landed in `AUDITS.md`.
- **Every commit updates history:** after any `core` commit (code, SQL, config, build, or docs), prepend a dated timeline entry and append a ledger row to [`docs/CHANGELOG_HISTORY.md`](docs/CHANGELOG_HISTORY.md) with subject, port category/donor SHA when applicable, changed files, and observed verification, and update the affected plan/audit row and timeline. Keep verification levels distinct (source/doc vs compile/link vs SQL vs startup vs in-game); never invent results.
- Docs-only tasks must not modify source, SQL, config, or build outputs; run `python -B docs/turtle-port/verify_docs.py` (or `python -B docs/turtle-port/verify_all.py`) and `git diff --check`.
- **Host-pair tracking:** whenever `core` changes `ScriptMgr`, `HeadlessSessionMgr`, `WorldSession` transport, or packet handler signatures, note the last compile-verified `TortoiseBots-extended` SHA in `docs/PLANS.md` / `docs/CHANGELOG_HISTORY.md` and keep builds in `../../vmangos-test-builds`.
