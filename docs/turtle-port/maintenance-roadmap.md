# TurtleWoW maintenance roadmap

> **Realm scope.** Apply the [solo GM realm policy](../../AGENTS.md#solo-gm-realm-scope) when triaging issues for the private Turtle WoW realm with TortoiseBots. Commercial or multi-player-only work and restrictions on intentional GM/PTR features are out of scope.

The working checkout is `core` on `main`. Keep TurtleWoW 1.18.1 playable on
VMaNGOS and use upstream VMaNGOS corrections wherever they preserve Turtle's
intended behavior. The archive is a reference for specific fixes, test cases,
and source evidence. All maintained code, documentation, and verification
tools for this port belong in `core` and should work without the archive.

The checkout's [AGENTS.md](../../AGENTS.md) and
[porting skill](../../.claude/skills/port-tortoise/SKILL.md) govern the feature
series, migration ownership, and startup baseline. The
[verification guide](verification.md) describes the checks to run. The old
`tortoise-1181` name still appears in the maintainer's wrapper and some tools.
Use the actual ref in the checkout when comparing history.

## Use VMaNGOS as the baseline

For each correction, compare the upstream behavior, the active behavior in
`core`, and the Turtle behavior the player should see. Use the
sibling `vmangos-original-dev` checkout for the first comparison. For a known
donor SHA, check ancestry, read its patch and later changes in the same
function, then inspect the live caller in `core`. Presence in Git history or
clean patch application is supporting evidence. The effective behavior is
what decides whether to do more work.

Use the sibling `tortoise-wow-original-dev` as the original Turtle gameplay
reference and the archive for independent fixes or test ideas. The
[reference audit](reference-audit.md) records the verified source cutoff and
the first cross-checks for data mappings, client compatibility, and gameplay.

| Finding | Action |
| --- | --- |
| Current code already has the desired behavior | Move on. Add a regression case only when it protects a concrete risk. |
| A correction is already in a newer upstream series | Bring it in with the normal upstream update. Verify the Turtle behavior it intersects. |
| The defect exists in both current VMaNGOS and Turtle | Make one small upstream candidate against the VMaNGOS baseline, prove it there, and carry the correction onto `core`. |
| The defect is in code the Turtle series added | Fix the owning Turtle feature and follow the repository's fixup policy once verified. |
| A donor change alters a deliberate Turtle rule | Keep that rule. Adapt the relevant mechanism only if the expected Turtle behavior is known and can be verified. |
| The change depends on an archive-only bot, module, or content system | Keep it in the backlog until a current module or realm feature has a concrete need. |

For routine upstream updates, inspect one range at a time between the old and
proposed VMaNGOS bases. Start with files touched by both that range and the
Turtle feature series, then look for indirect changes in packet layouts, script
dispatch, numeric IDs, schema, and thread ownership. A text-clean update can
still break content. Document only the meaningful overlaps and checks. Before
publishing, follow the branch rules in [AGENTS.md](../../AGENTS.md).

For the present checkout, the commands below show the upstream base and the
files touched by the Turtle series. In a future update, compare the old and
proposed upstream refs with `git log --oneline <old-base>..<new-base>` and
`git diff --name-only <old-base> <new-base>`. Check the refs first if the local
tracking branch has moved since the current Turtle series was based on it.

```text
git -C ../vmangos-original-dev log -1 --oneline
git merge-base HEAD origin/development
git diff --name-only origin/development...HEAD
```

## Match the checks to the change

Use the following as scope labels in a commit description, review, or task
brief when they help communicate the checks. They require no new runtime
configuration, tracking database, or issue workflow.

| Scope | Smallest useful evidence |
| --- | --- |
| Documentation or tooling | Review the diff. For changed tooling, run its focused check against one normal input and one failure case. |
| Local engine logic | Reproduce the behavior at the affected boundary. Compile the affected target and run the focused regression. Use an existing build directory bound to this checkout and configuration. |
| Turtle gameplay or client protocol | Run a short 1.18.1 client probe for the quest, spell, encounter, packet, or feature that changed. Check logs for new errors. |
| World data or schema | Check the snapshot metadata. Apply the relevant migrations to disposable MariaDB twice in name order. Verify affected rows, references, and registration. |
| Persistence | Upgrade a disposable copy with representative existing records. Verify the affected data after login or restart. |
| Module, thread, or build-system behavior | Exercise the affected module/linkage mode, event ordering, or build configuration. Run a second configuration when the change crosses a compiler, client build, or configuration boundary. |
| Upstream update or candidate realm release | Link the required executables, load the shipped Turtle world with pending migrations, reach `World initialized.`, compare logs with the known baseline, and run probes for the overlaps identified in the update. |

When a change crosses a content boundary, check the contract at both ends.
For spells, look for a core case that might still run alongside the script.
For quests and instances, verify that the IDs and script bindings exist after
migration. For client data changes, check the affected map or DBC with the
1.18.1 client. For modules, check the owning thread and distinguish headless
sessions from VMaNGOS bot sessions. The porting skill records the current
conversions and known differences.

Recorded evidence can be one short note containing the upstream revision or
donor, the fork feature subject, the expected behavior, and the checks that
passed or are still pending. Include the build configuration for a build and
the dump filename and checksum for a world test. Archive `ReproducerFramework.ps1`
inspired this format. A full dossier is useful only when the defect requires
more explanation. Keep compile, link, SQL, startup, and gameplay evidence
distinct.

For a delegated correction, a work item can be this small.

```text
Target function or data rows
Donor reference and current VMaNGOS baseline
Observed behavior and intended Turtle behavior
Files owned by this task
Regression case and smallest applicable checks
Results and pending verification
```

One worker can trace the donor and reproduce the defect while another audits
the affected Turtle content. Give the implementation to one writer and let
one build own its output directory. Parallel work is useful when the inputs
and files are independent. A routine correction can stay with a single agent.

## Implementation order

Each item below can be reviewed and verified independently, except where a
dependency is named. Keep a working realm as the release criterion. Expanding
support for optional systems can wait until the affected gameplay paths have
repeatable checks.

### 1. Repository support

- Keep this roadmap, the verification guide, and their entry points in
  `AGENTS.md`, the porting skill, and the ledger README.
- Provide an opt-in, read-only snapshot checker and a focused standard-library
  test for it. It should show which world migrations the delivered dump has
  registered, which remain pending, and whether an `on top` migration was
  unexpectedly registered. It should work without a running database.
- Acceptance is a successful check of the shipped snapshot and a test that
  fails on the wrong registration. The initially audited snapshot had 1,166
  registered and 17 pending world migrations, including 11 marked `on top`.
  These counts describe the audited snapshot and will change with later updates.

### 2. First gameplay fix and regression

- Start with quest item updates in
  [Player.cpp](../../src/game/Objects/Player.cpp) and packed counters in
  [Player.h](../../src/game/Objects/Player.h). The packed field is six bits.
  The current packet batching caps each packet but can still write an
  unclamped total to the field, and the running count is not advanced between
  batches. Check the same path in original VMaNGOS first.
- Reuse the archived quest scenarios and the archived `Fix client crash and
  quest objective corruption on quest item retrieval over 63` implementation
  as references. The archive's test assertions predate its batching changes.
  Exercise the real packing or a narrow production helper in C++14. A single
  test target is enough for the first defect.
- Verify 62, 63, 64, and multi-batch updates with a nonzero starting count,
  mixed item and kill objectives, neighboring counters and state bits,
  packet totals, and preserved quest completion after login. Keep the true
  item count separate from the client's bounded display field.
- For a realm probe, the audited dump contains Dreamsteel Leggings (`40888`),
  with a 75-item objective, and Zinfizzlex's Portable Shredder Unit (`6861`),
  with four item objectives requiring 30, 50, 75, and 1. Confirm the rows after
  migration, then use one of these to exercise the client update. Keep a
  focused fixture for mixed item and kill objectives.

### 3. Prove the Turtle world survives an upstream migration

- Use the shipped `.7z` and a disposable MariaDB database. Start with the
  Gnomeregan sequence around `20261204135142`. It is a useful fixture because
  it both frees IDs upstream needs and restores references for Turtle spawns
  that had different GUIDs. Verify the Blasted Lands spawns, affected pools
  and conditions, Kernobee's spots, and the Dark Iron Ambassador.
- Apply pending migrations twice. Compare targeted row contents and migration
  registration, and verify that no `on top` change was lost when the snapshot
  was built. The second pass should make no additional changes. For a new
  migration that can fail partway, also exercise the failure boundary on a
  scratch database. Check whether retry can complete the data change and
  verify the rows independently of the migration record. Use real MariaDB
  procedure and schema behavior for these checks.
- Start the candidate server against the disposable world and probe a changed
  encounter or quest. Once reproducible, add a Turtle-specific CI job that
  runs for world migrations, the dump, and converter changes, or on demand.
  The existing stock SQL job remains useful for the VMaNGOS baseline. Keep
  real startup and client probes at the candidate or realm-release boundary.
- Use [the existing collision helper](migclash.py) for investigation. If it
  becomes part of the test workflow, give it an explicit scratch database,
  surface database errors, and verify statement order and composite keys.
  The MariaDB migration run is the result to rely on for acceptance.

### 4. Remove build friction

- Adapt the archived `Build: generate revision header in the build tree`
  change. Generate revision metadata per build directory and verify a source
  export with no Git metadata. Audit the handling of `Progression.h` as a
  separate generated input that also constrains parallel configurations.
- Acceptance is two independent out-of-source configurations, accurate
  revision or fallback metadata, generated output confined to the build trees,
  and successful links of `realmd` and `mangosd`.

### 5. Take the next corrections by observed impact

- **Raid trade parity.** When this matters for your realm, confirm Turtle's
  intended eligibility, then test players present at the kill, late arrivals,
  and the existing item restrictions. The [ledger](tortoise_commits.tsv)
  records the divergence around the present-at-kill list.
- **Battleground queue ownership.** Trace map and world thread callers,
  invite timers, status reads, bracket changes, and logout. Adapt the archive's
  world-thread design around the current Blood Ring path. Verify parallel
  join/status, stale invites, expiry versus acceptance, and relog before
  merging a change. Treat it as its own task, separate from a routine bump.
- **PetAI lifecycle.** Test charm removal around death, possession, follow, and
  stay. The earlier guard commits were superseded in VMaNGOS by a lifecycle
  change in `8972b638f`. Revisit the guard only if a current path can reach the
  old AI after charm state is cleared.
- **World integrity and optional modules.** Add only a check with a live
  consumer. Candidates are loot-reference cycles, script registration and
  DB binding, explicit 1.18.1 DBC checks, and a tiny module loader smoke test.
  Adapt the archive's report ideas to the active schema and loader. Keep
  module-only tests near the current module when practical.
- **TortoiseBots integration.** Keep legacy VMaNGOS `PlayerBots` gated behind
  `BUILD_PLAYERBOTS` (`OFF` by default so `TortoiseBots` is isolated safely;
  pass `-DBUILD_PLAYERBOTS=ON` for `build-core-only`),
  keep `HeadlessSessionMgr` unguarded, and keep `/bigobj` enabled on MSVC
  module targets. Store local test builds and test outputs in
  `../../vmangos-test-builds` (`build-tortoisebots` and `build-core-only`), and
  verify with `test_bot_isolation.py` and both enabled and disabled `mangosd`
  builds.

Eluna, the archive's bot stack, and optional realm integrations can stay in
the backlog until a specific realm feature needs them. Take each optional
feature through its own client, schema, and module compatibility review.

## Source of truth for the world

Keep the converted content dump, the converter, and the held-back rows
together in [`sql/turtle`](../../sql/turtle/README.md). Keep applied migration
files immutable. Correct an already applied migration with a new file, and
record DB changes against the feature that owns them. Preserve the branch's
existing `-- turtle-dump: on top` semantics for fixes the donor world lacks
and local realm content. Use the normal migration convention for an approved
VMaNGOS-owned change. Inspect schema and actual DB bindings before reusing a
query from the archive.

World refreshes use a disposable copy for testing, then the deployment's
normal backup and load flow. Account, character, and log schemas and records
stay on their separate paths. For a release, record the selected world
archive, expected pending migrations, and the resulting startup and gameplay
evidence. The snapshot checker covers archive metadata. MariaDB and server
checks cover schema, content, and runtime behavior.

## What the archive contributes

| Archive reference | Use in `core` |
| --- | --- |
| `tortoise-wow-extended/tests/architecture/QuestItemUpdateTest.cpp` and other focused tests | Take scenarios and expected behavior. Use the current entry points, packet types, and C++14 conventions. |
| `tools/modules/ReproducerFramework.ps1` and port dossiers | Take the before/after evidence and donor trails. Store an evidence note next to the relevant change. |
| `tortoise-wow-extended/tools/audit-system-data.ps1` | Take SQL/DBC cross-checks and loot cycle detection as needed. Query the converted schema read-only. |
| Archived module proof of concept and gameplay research | Use as reference when a current module has the same feature request. Preserve current session, script, and SQL contracts. |

The archive's PowerShell dispatcher, dashboards, spreadsheet, target SHA
registry, and broad test runner solve coordination needs of that checkout.
The current port already has its own ledgers and feature history. Add tools
one at a time around problems those existing records cannot answer.
