# Agents on the tortoise-1181 branch

## Solo GM realm scope

The maintained Turtle WoW 1.18.1 VMaNGOS realm is a private solo-play server for the maintainer, who plays as GM alongside TortoiseBots. Treat this as the deployment target when triaging issues and planning work.

- Skip issues and changes whose sole purpose is commercial launch, supporting many human players, restricting intended gameplay permissions, or preventing an advantage over other human players. Preserve intentional GM and PTR privileges and bot boosts used for solo play.
- Prioritize stability, save and recovery integrity, and fidelity to TurtleWoW custom content. Preserve bot reaction speed, combat, questing, travel, gearing, and progression. Keep maintenance changes isolated from those behaviors.
- Continue to address defects that affect this solo realm, including unintended authority crossing the realm's trust boundary, data loss, and crashes.

No parent workspace `AGENTS.md` is currently present above `core/` in this
checkout; sibling checkouts and the maintainer wrapper are read-only references
for cross-project triage. Report needed sibling/wrapper policy changes instead
of editing them.

This branch ports TortoiseWoW 1.18.1 onto VMaNGOS. Discover the actual branch
and HEAD before applying series/rewrite/publish rules: the maintained checkout
is currently on `main` (which carries the port history and `"Local only:"`
commits), and `tortoise-1181` may not exist locally. Never treat `main`,
`tortoise-1181` and `development` as interchangeable; `development` stays
upstream VMaNGOS and is never rewritten as a port branch. Wrapper-only steps
such as `./control.sh fold_fixups` require the maintainer wrapper; report them
as unavailable in a standalone checkout.
Before you port Tortoise code or data, fix a startup error with Turtle's
world, or rebase on `development`, read
`.claude/skills/port-tortoise/SKILL.md`. It holds the rules, the known
differences between the two cores, and the zero-errors check. Hosts that
support Claude-style skills load it as the `port-tortoise` skill; other hosts
must register or reference `.claude/skills/port-tortoise/SKILL.md` through
their documented loader conventions.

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

Keep **all** local CMake/Ninja test build directories, test runs, and migration staging strictly inside `C:\Users\Admin\AntigravityProfiles\Projects Twow\vmangos-test-builds` (for example, `build-tortoisebots`, `build-core-only`, `build-all-modules`, and `staging-repack-sql`). **Never** place test build directories inside `core`, `TortoiseBots-extended`, `Turtle wow modules`, or any individual module folder (`modules/*`). If that path is unavailable, report and request an approved alternative; do not silently relocate builds.

## Instruction authority and precedence

- Explicit maintainer task scope and approved exceptions govern the work, but safety and data-integrity requirements cannot be silently waived. Higher-level runtime/system constraints remain applicable.
- Root `AGENTS.md` sets global constraints; nested `AGENTS.md` files refine their subsystem; skills and checklists define executable procedures; agent/worker definitions allocate responsibilities and read/write ownership.
- If two policies conflict, stop the affected operation, record the conflict and resolve it through the orchestrator/integration agent. Seek maintainer approval for destructive exceptions. A generic commit or workflow instruction never overrides database integrity.
- An audit or review request is read-only. It authorizes only the tracking documentation updates required by this file, not code, SQL, schema, build, runtime or history changes.

## Source authority and evidence-first audits

- Authority is subsystem-specific: original TortoiseWoW 1.18.1 source/data/patch notes for intended Turtle custom gameplay and content; stock VMaNGOS for shared Vanilla mechanics and infrastructure where Turtle does not intentionally differ; TortoiseBots and approved local extensions for bot behavior; explicit maintainer requirements for solo-realm customization. Community forks are candidate implementations, not automatically authoritative.
- Never overwrite verified Turtle-specific behavior with stock behavior to simplify an import. Prefer version-matched original evidence and reproducible observations. Record source version, commit/path, discrepancy, confidence and consequences. Do not assume newer is better.
- Classify findings as confirmed defect, intentional divergence, missing functionality, compatibility risk, optimization candidate or unresolved discrepancy. Record affected files/records, observed and expected behavior, evidence, impact, proposed correction, dependencies and tests. A difference alone is not a defect.
- Keep read-only audits read-only except mandatory tracking docs. Do not invent values, sources, tests or findings. For trainers and spells, compare effective data after migrations, inherited templates, build restrictions, acquisition methods and field-specific evidence rather than raw SQL alone. Keep criticality independent of status and progress.

## Agent ownership and parallel integration

- The orchestrator/integration agent owns the shared branch, final filename allocation, shared tracking masters, policy precedence, integration and acceptance. Every worker receives a base commit, task boundary, allowed files, expected deliverable, dependencies and verification requirements.
- Workers first audit read-only, then implement only assigned strictly disjoint scopes. Use isolated worktrees/branches for concurrent edits or serialize writes that build on uncommitted local edits. Never assign overlapping files, SQL table/record/schema scopes, tracking documents, build caches or databases to concurrent writers.
- Workers never independently rebase, reset, switch, amend or rewrite the shared branch, commit unrelated changes, or overwrite maintainer modifications. Only the designated integration agent performs shared history rewrites; workers may propose fixups only.
- Allocate unique build, cache, staging, disposable database and server instances and ports per concurrent worker; reuse only with exclusive ownership. No destructive tests against persistent realms.
- Workers return evidence, changed paths, commands/tests actually executed, risks and unresolved questions. Resolve disagreements by source evidence and reproducible tests, not majority vote.

## Core, module and TortoiseBots boundaries

- Prefer existing module interfaces for optional features, GM conveniences and local customization. Change core for fundamental defects, original Turtle fidelity, shared infrastructure, compatibility or missing extension points. Add the smallest reusable generic hook necessary; do not hardcode module-specific behavior into unrelated systems. Keep bot-specific changes in the bot component. Disabling a module must not unexpectedly alter unrelated behavior.
- Preserve intentional solo GM/PTR privileges, bot boosts and bot progression. Keep core usable with `BUILD_PLAYERBOTS=OFF` and `MODULE_TORTOISEBOTS=disabled`.
- Preserve native core and module migration runners and their history requirements. Keep the host-pair tracking below for `ScriptMgr`, `HeadlessSessionMgr`, `WorldSession` transport and packet handler signature changes.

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

The series rules below describe the `tortoise-1181` feature series and apply
to the active Turtle port branch (currently `main` in this checkout) only after
confirming branch topology. The series is kept in that feature order and may be
rewritten only in exceptional reviewed cases; database integrity and supported
upgrades take precedence over Git aesthetics:

- **Strict donor/upstream commit provenance (1:1 rule for `core`,
  `TortoiseBots-extended`, and module imports):** Never squash multiple donor
  or upstream commits into one bulk commit. Replay/cherry-pick each donor commit
  individually and preserve the donor SHA, repository, branch and original
  subject; document adaptations, skipped or partially ported changes and
  reasons. Keep `core`-specific features, build/isolation guards and module
  hooks as logically separate commits where independent.
- **Logical local changes:** A logical change may contain its related C++, SQL,
  tests, migration files, index entries and required documentation; "one
  change" does not mean one file, statement, field or row. Do not bundle
  unrelated work merely to reduce commit count. Batch compatible minor world
  corrections in the next appropriate migration in `docs/PLANS.md`, but do not
  delay critical defects, progression blockers or data-integrity fixes to
  batch. A single logical feature may require migrations for more than one
  database target. Preserve source/SQL compatibility at every supported
  integration point.
- A new feature is a new commit. Source fixups to something this branch added
  may be folded into their feature commit when safe (`git commit --fixup` and
  fold, or `--squash` to keep the reason in the message; build and test before
  folding). Do **not** fold a forward-only SQL correction before a dependency or
  before a supported historical state where it would be invalid; such
  corrections may remain independent forward commits. A fix to lines that a
  later commit changed cannot move before that commit: name the later commit or
  keep a commit of its own named for what it does.
- Prefer ordinary corrective commits over history rewriting. Do not routinely
  rewrite a file through the series (for example with `git filter-branch`).
  Only the designated integration agent may perform a shared history rewrite.
  Workers may propose fixups but must not execute shared autosquash, rebase,
  reset, filter-branch or equivalent. An exceptional rewrite requires a
  reviewed plan, a recoverable reference, exclusive ownership, before/after
  migration manifests, intended tree comparison, dependency validation,
  documentation mapping and relevant tests. Do not rewrite merely to make
  history visually clean, and never rewrite as part of a policy/docs task.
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
  The separate `-- turtle-dump: converter` marker and the actual converter
  rules in `sql/turtle/README.md` remain as documented there.
- Changes to this file, the port skill, checklists or the three tracking
  masters that are policy, skill or substantive documentation changes are
  tracked as their own logical commits; do not automatically fold them into
  the first commit if that invalidates current references. Pure administrative
  tracking updates are handled by the non-recursive rule below.
- **Durable identity and tracking:** Use the logical change identity plus its
  subject and donor provenance for narrative references; subjects alone are
  not guaranteed unique. Keep verified current component short SHAs in the
  machine-readable `Linked commits` columns. After any authorized history
  rewrite, generate old-to-new commit mappings, refresh affected current
  references, preserve historical timeline evidence and distinguish archived
  references from active-branch references without changing locked table
  layouts. Validate every current SHA with
  `git rev-parse --verify <sha>^{commit}` and actual branch reachability where
  relevant. Never substitute donor SHAs for component SHAs. If the changelog
  sync cannot safely represent an archived reference, document and escalate
  instead of silently deleting history.
- The branch is published by force-push (`--force-with-lease`), and only
  when the maintainer explicitly approves it, without its "Local only:"
  commits (they are of no use to anyone else): push the commit before the
  first of them,
  `git push --force-with-lease origin <that commit>:tortoise-1181`. Tag the
  replaced tip (`archive/tortoise-1181-YYYYMMDD`) when someone else may have
  it, and keep recovery references until publication is confirmed. The series
  before the first rewrite is `archive/tortoise_version-20261211`. Force-push,
  destructive operations, deletion of recovery references and publication
  require explicit maintainer approval; do not perform them casually.

### Non-recursive tracking

Record every substantive logical change, donor import, audit and observed
verification in the three masters. Administrative documentation updates that
solely record an already tracked change do not require recursive history
entries; the integration agent may batch these administrative updates while
preserving individual traceability. Avoid self-referential commit hashes:
record a substantive commit's verified SHA in a subsequent administrative
update rather than trying to embed its own SHA in itself. Policy, substantive
documentation and tooling changes remain independently tracked. Keep the
existing pull-only `Twow-Master-Changelog` workflow; never hand-edit that
repository.

## Databases

The databases follow the native VMaNGOS migration system: a full baseline dump,
then the direct `*.sql` children of `sql/migrations`, discovered into separate
per-database streams (`world`, `characters`, `logon`, `logs`) and tracked in
each database's native `migrations` table. The native runner applies a stream's
missing migration IDs from its compiled list in lexicographic ID order; it
does not scan directories at runtime and has no global cross-stream order or
checksum/body history. It adds no transaction wrapper and MariaDB DDL may
commit implicitly. The migration-index tooling is decision support, not an
execution engine or replacement ledger.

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
- **Migration lifecycle and immutability (mandatory precedence over Git
  cleanup):**

| State | Policy |
| :--- | :--- |
| Draft | Proven not applied to persistent databases, published, distributed or sealed; may be edited, consolidated or renamed only after dependency checks. |
| Immutable | Applied to a persistent realm, published, distributed or sealed; preserve identity, exact bytes, target and execution semantics. |
| Unknown | Treat as immutable until positively established otherwise. |
| Superseded | Effect status, not permission to edit; preserve the historical chain. |

  Application to an isolated disposable test database does not seal a draft if
  that database is rebuilt or restored before retesting. Git commit existence
  alone is not proof of persistent application or distribution; do not infer
  draft status from a branch name or local filename. Protect all existing
  active migrations conservatively unless evidence establishes otherwise.
  Never edit, rename, delete, move across targets or reorder an immutable
  migration in a way that changes execution. Correct it through new
  forward-only migrations, preserving all supported upgrade paths. Never alter
  native history ledger rows to force a changed file to run. Never reset
  persistent character, account or log databases to resolve a migration
  conflict. A realm skips a migration by its native ID only, so editing an
  applied file creates divergence between applied realms and fresh installs.
- **Creation and batching:** Prefer editing eligible drafts over immediately
  creating overwriting migrations. Group related corrections by logical
  purpose, dependencies, target and testability. Queue minor world cleanup in
  `docs/PLANS.md`; do not delay critical defects, progression blockers or
  data-integrity fixes merely to batch. Preserve donor provenance even when
  local SQL adaptation is required. Do not automatically remove an earlier
  migration because its final value is overwritten: it may create
  dependencies, affect other records, contain DDL or matter for intermediate
  states. Allocate final filenames centrally using the actual runner ordering;
  ensure new corrections execute after prerequisites and after affected
  immutable migrations for every supported state. Never assume a timestamp
  convention without inspecting the runner; the current observed convention is
  `YYYYmmddHHMMSS_<world|characters|logon|logs>.sql` with a native
  `add_migration` wrapper and idempotency guard (see the port skill and
  checklist).
- **Native MariaDB compatibility:** Keep native VMaNGOS discovery, execution,
  target routing and history registration authoritative. Preserve
  MariaDB-only deployment; do not add MySQL as a deployment requirement or an
  alternative authoritative ledger. Verify actual failure and transaction
  behavior; MariaDB DDL may implicitly commit, so never promise rollback for
  all migrations. Design repeatability where technically appropriate, but
  distinguish a safe rerun from the native once-only execution path. Do not
  add blanket `IF EXISTS`, `INSERT IGNORE`, `REPLACE` or destructive
  delete/reinsert patterns just to hide failures; assess keys, foreign keys,
  side effects and expected row counts. Where repeatability is unsafe, document
  why and test the once-only path and failure recovery. Preserve native module
  SQL history requirements; do not add an external execution ledger. Never use
  live credentials or persistent databases for experimental checks.
- **Turtle dump converter and baseline:** Preserve `-- turtle-dump: on top`,
  `-- turtle-dump: converter` and actual converter semantics as documented in
  `sql/turtle/README.md`. Verify the existing distinction between contained
  migrations and migrations applied on top. Preserve local-only feature
  exclusion from the shared dump, fixes not present in the original Turtle
  world, and the maintainer-approval rule for local changes to untouched
  VMaNGOS rows. A dump must not mark a correction as contained unless its
  effects are demonstrably included. Test equivalent effective world state for
  a clean supported baseline plus migrations versus a supported prior database
  upgraded forward, accounting for legitimate volatile fields and intentional
  local overlays. Compare native history registration separately from content.
  No dump rebuild, baseline sealing, archival or release without separate
  maintainer approval.
- **Indexing contract and integrity checks:** The active migration index is an
  audit and verification aid, never an execution engine. Its machine-readable
  contract covers relative path, native identity, target, SHA-256 of exact
  bytes, runner order, purpose, source/provenance, dependencies, affected
  tables/keys/fields/schema objects where determinable, overlapping changes,
  supersession, baseline coverage, marker semantics and uncertainty.
  Distinguish file lifecycle from effect status. Do not claim exact row-level
  coverage for dynamic SQL, joins, stored routines or ambiguous predicates
  without evidence; index unknown effects explicitly. Keep deterministic
  output and avoid timestamps or environment paths in generated canonical
  content unless normalized. A manifest or index is not proof of application
  status and cannot replace native MariaDB history. A trusted comparison
  baseline must come from a verified prior state, not be silently regenerated
  from the modified tree. Detect missing, renamed or modified protected files,
  unexpected target changes, duplicate native identities, ordering issues and
  unsupported input. Do not auto-repair SQL or auto-accept changed checksums;
  approved draft updates go through the documented owner workflow. Exclude
  `sql/old_migrations` and archive directories explicitly and never inspect,
  index, move, edit or execute them. Integrate with the existing
  `tools/migration_index/` implementation and verification entrypoints rather
  than inventing a competing index architecture.
- **Parallel migration coordination:** Assign workers disjoint
  table/record/schema scopes and isolated staging. Centralize final filename
  allocation, dependency-graph review, overlap resolution and integration.
  Check cross-table dependencies and overlapping predicates, not only identical
  IDs. Consolidate compatible drafts before publication. Require independent
  review for high-risk changes. If a conflict cannot be resolved from evidence,
  keep it pending rather than choosing a winner arbitrarily.

## Verification and acceptance

Keep evidence levels distinct: source/document review, compilation, linking,
SQL execution, startup, runtime and in-game behavior. A passed compile or link
proves neither gameplay nor effective data; SQL parsing, migration registration
or an index `check` does not prove executed SQL or effective state. Run
targeted checks for minor changes and comprehensive applicable checks for
high-risk integration or release work. Never claim an unexecuted or pending
test passed; missing prerequisites are blockers, not passes. Record the exact
command, exit code, scope and failures.

| Change | Required evidence when applicable |
| :--- | :--- |
| Policy/docs | Existing docs checker, links, layout verification and `git diff --check`. |
| Python/tooling | Unit/fixture tests, negative tests, deterministic outputs and existing compatibility checks. |
| C++ | Relevant compile/link and regression checks. |
| Shared interface | Core and dependent module/bot compile; host-pair record. |
| SQL data | MariaDB execution, expected affected rows and effective values. |
| Schema/runner | Clean install, upgrade, failure behavior, native history and recovery checks. |
| Dump converter | Baseline coverage, marker behavior and effective-state equivalence checks. |
| Gameplay | Source/data and targeted runtime/in-game checks. |
| Module hook | Core-only and supported module-enabled configurations. |
| History rewrite | Recovery ref, mappings, tree comparison, migration integrity and tracking validation. |
| Release/baseline | Full applicable verification and maintainer approval. |

For a governance-only task do not trigger unrelated C++ builds or live SQL. If
checker code is added, test it with isolated fixtures covering immutable
modification, deletion, rename, duplicate identities, allowed draft
modification, missing baseline, excluded old migrations, ordering/dependency
errors where detectable, malformed input, deterministic reruns and
preservation of original SQL; a failure must return a nonzero exit code with
actionable diagnostics. Verify no SQL or old-migration files changed by
before/after inventory and `git diff`. Run the existing
`python -B docs/turtle-port/verify_docs.py`,
`python -B docs/turtle-port/verify_all.py` and `git diff --check` where
available, after inspecting scripts for safety. Do not mark runtime or MariaDB
verification complete if not performed.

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

- **Automatic docs update on audit, planning, or commit:** Whenever an audit or planning task is initiated in `core`, automatically update [`docs/AUDITS.md`](docs/AUDITS.md) and/or [`docs/PLANS.md`](docs/PLANS.md) in the same task without waiting for a separate prompt. Whenever any substantive logical change, donor import, audit or observed verification is recorded, update [`docs/CHANGELOG_HISTORY.md`](docs/CHANGELOG_HISTORY.md) (timeline + ledger row) and the affected plan/audit rows in `docs/`. Administrative updates that solely record an already tracked change may be batched by the integration agent and do not require recursive history entries; record a substantive commit's verified SHA in a subsequent administrative update, never inside the commit itself.
- **Categorize by normalized repository author/owner** (remote owner + branch), not by folder name or shared repo slug. `tortoise-wow` and `vmangos` slugs are shared by multiple owners.
- **Pull-based sync into `Twow-Master-Changelog`:** the changelog agent reads these three masters and Git histories to refresh `MASTER_OVERVIEW.md` and `index.html` (unified progress on Overview; per-author progress and filterable candidate dashboard on the Authors tab). Sync validates linked commit SHAs and renders plan/audit progress automatically. Core agents keep these masters current and do **not** hand-edit `Twow-Master-Changelog`. If archived references after a rewrite cannot be represented safely by the sync, document and escalate; do not silently delete history or reorder columns.
- **Audit workflow:** when asked to audit a donor checkout or another location, keep the audit read-only except for mandatory tracking updates. Append findings/candidates to the Port Candidates table in [`docs/AUDITS.md`](docs/AUDITS.md), update the Audit tracker/detail section and timeline, and update [`docs/PLANS.md`](docs/PLANS.md) if a plan/follow-up is needed. When commits land, record them in [`docs/CHANGELOG_HISTORY.md`](docs/CHANGELOG_HISTORY.md), update the affected plan/audit row's Status, Progress, Linked commits, and Next step/Outcome, and mark the candidate row landed in `AUDITS.md`.
- **Every substantive change updates history:** after any substantive `core` commit (code, SQL, config, build, tooling, or policy/substantive docs), prepend a dated timeline entry and append a ledger row to [`docs/CHANGELOG_HISTORY.md`](docs/CHANGELOG_HISTORY.md) with subject, port category/donor SHA when applicable, changed files, and observed verification, and update the affected plan/audit row and timeline. Keep verification levels distinct (source/doc vs compile/link vs SQL vs startup vs in-game); never invent results.
- Docs-only tasks must not modify source, SQL, config, or build outputs; run `python -B docs/turtle-port/verify_docs.py` (or `python -B docs/turtle-port/verify_all.py`) and `git diff --check`. Separately authorized governance/tooling work may change only its scoped files and must follow the verification and fixture-test rules above.
- **Host-pair tracking:** whenever `core` changes `ScriptMgr`, `HeadlessSessionMgr`, `WorldSession` transport, or packet handler signatures, note the last compile-verified `TortoiseBots-extended` SHA in `docs/PLANS.md` / `docs/CHANGELOG_HISTORY.md` and keep builds in `../../vmangos-test-builds`.

## Migration index & database change workflow

- **Active root only:** the migration corpus is the direct `*.sql` children of `sql/migrations`. Never inspect, list recursively, open, parse or execute `sql/old_migrations` (or archive directories); never treat baseline dumps, module SQL or `*_db_updates.sql` merge files as active migrations.
- **Freshness first:** run `python -B tools/migration_index/mi.py check` (rebuild with `build` if stale/missing) before any migration analysis or edit. Read-only audits must not run the mutating `build`/plan-apply/edit/rollback commands merely to refresh or inspect; if a read-only check is stale or missing, report it as a blocker or use an approved isolated staging area. `build` only writes derived local artifacts (and the initial hash-only maintenance snapshot when absent) and never edits active SQL. Never hand-edit generated artifacts under `tools/migration_index/generated/`.
- **Use the CLI** for migration history before changing data: `stats`, `coverage`, `list`, `table`, `record`, `column`, `explain`, `overrides`, `conflicts`, `dependencies`; verify claims against the cited active source spans.
- **Evidence labels:** distinguish `static_exact`, `static_conditional` (ledger-guard condition), `static_symbolic`/`unresolved`, `proven`/`possible` dependencies and fixture-synthetic vs MariaDB runtime evidence. The index is not gameplay proof; differing values alone never prove a bug.
- **No automatic SQL edits or ledger changes:** Direct manual editing of active migration SQL is prohibited. Only files positively established as Draft under the lifecycle table may be edited, consolidated or renamed, and only through the repository's approved migration-index workflow after dependency checks and centralized filename allocation; Immutable/Unknown/Superseded files are corrected only with new forward-only migrations. `migrations` ledger rows are never changed. Managed consolidation/edit/rollback requires a saved plan, bound verification evidence and the owner's exact plan-digest approval (no agent self-approval, no force flag).
- **Verification boundaries:** fixture apply is allowed only in disposable fixture repos (`fixture_mode = true` with `.migration-index-fixture`, refused in Git checkouts); real-repository apply requires fresh fail-closed eligibility (default blocked, owner attestation matching exact SHA), disposable MariaDB verification evidence, and owner digest approval. Never run runtime SQL against real databases for index work. A manifest or index is not proof of application status; a disposable test apply does not seal a draft if the database is rebuilt/restored before retesting.
- **Human-readable catalogue (generated docs):** run `python -B tools/migration_index/mi.py docs generate` after index/ledger/state changes (binary `build` also regenerates it) and `python -B tools/migration_index/mi.py docs verify` before relying on it; query with `docs migration <id-or-path>`, `docs category <category>` and `docs history`. The generated Markdown lives under `docs/database/migration-index/catalogue/` and is owned by `generated_manifest.json` (atomic staging publication; never hand-edit generated files, never delete/overwrite unowned files, preserve manual guides outside `catalogue/`). The catalogue is read-only human-readable reporting from the canonical index and permanent ledger: it never approves edits, never changes SQL or ledger, never establishes live-server application/deployment, and must never link/scan/index `old_migrations` or archive directories. Consult [docs/database/migration-index/README.md](docs/database/migration-index/README.md), [catalogue-runbook.md](docs/database/migration-index/catalogue-runbook.md) and the generated `catalogue/README.md` before database changes; use `docs verify` after regeneration/failed transactions and report stale docs honestly without rewriting history.
- **Details, roles and skills:** [tools/migration_index/README.md](tools/migration_index/README.md), [docs/database/migration-index/agent-workflow.md](docs/database/migration-index/agent-workflow.md), [docs/database/migration-index/owner-runbook.md](docs/database/migration-index/owner-runbook.md), [docs/database/migration-index/catalogue-runbook.md](docs/database/migration-index/catalogue-runbook.md). The 11 portable role definitions under [tools/migration_index/agents](tools/migration_index/agents/) and 16 tool skills under [tools/migration_index/skills](tools/migration_index/skills/) are not auto-registered by the repository; hosts must register or reference them through their documented loader conventions. Their read/write ownership and owner-approval boundaries remain mandatory.
