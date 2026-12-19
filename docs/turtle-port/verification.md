# Verifying changes to the Turtle port

Use the smallest check that exercises the changed behavior. A documentation edit takes a diff review. A calculation can usually be checked in an incremental build and a focused regression. A change to world data, login, or an encounter needs the corresponding database or realm check. The [port skill](../../.claude/skills/port-tortoise/SKILL.md) and [repository instructions](../../AGENTS.md) define the port and history rules. The [audit and port checklists](../../.claude/skills/port-tortoise/references/audit-and-port-checklists.md) hold the 9-step core audit, row-level SQL recipe, playerbots review, and `AUDITS.md` verdict notation.

For the fast repository preflight, run `python -B docs/turtle-port/verify_all.py`. It also runs [`verify_compat.py`](verify_compat.py), which checks changed `src/` C++ for C++14 compatibility and lints changed `sql/migrations/*.sql` files using the manifest in [`compatibility.json`](compatibility.json). Its focused tests live in [`test_verify_compat.py`](test_verify_compat.py).

## Identify the change

From the core root, inspect the branch, diff, and available VMaNGOS baseline:

```powershell
git status --short --branch
git diff --stat
git diff --check
git branch --list development
git branch --remotes --list '*/development'
```

Inspect new files listed by `git status` and use `git diff --cached --check` if changes have been staged. In this `main` checkout, `origin/development` is the available VMaNGOS comparison ref. Verify its provenance before relying on it in another clone. Compare the same caller and reproduction on that baseline and in the Turtle port. Keep a general VMaNGOS correction separate from a Turtle feature fix. Identify narrative references by logical change subject plus donor provenance; keep verified component short SHAs in machine-readable `Linked commits` columns and never substitute donor SHAs.

For a Turtle-facing change, repeat the comparison against the original
TortoiseWoW donor revision recorded in the [master audits](../AUDITS.md).
When touching converted condition or script command IDs, or playable race
IDs, run the focused contract checks. They use files in this checkout and
run without a server or sibling repository.

```powershell
python -B -m unittest discover -s docs/turtle-port -p test_turtle_data_contracts.py
```

## Evidence levels and acceptance

Keep evidence levels distinct: source/document review, compilation, linking,
SQL execution, startup, runtime and in-game behavior. A compile or link check
does not prove gameplay, executed SQL or effective data; SQL parsing, migration
registration, an index `check`, and a compatibility lint prove syntax or
metadata only. Run targeted checks for minor changes and comprehensive
applicable checks for high-risk integration or release work. Missing
prerequisites and unrun checks are blockers or pending items, never passes.
Record the exact command, exit code, scope and failures. Do not claim a pending
or unexecuted check passed. For governance-only/tooling work, do not trigger
unrelated C++ builds or live SQL; test new checker code with isolated fixtures
covering immutable modification/deletion/rename, duplicate identities, allowed
draft modification, missing baseline, excluded old migrations,
ordering/dependency errors where detectable, malformed input, deterministic
reruns and preservation of original SQL. Confirm no SQL or old-migration files
changed by before/after inventory and `git diff`.

## Pick a verification route

| Change | Fast check | Add when the change reaches this boundary |
| --- | --- | --- |
| Docs, skills, or pure tooling | Review the diff, run `python -B docs/turtle-port/verify_docs.py` (or `python -B docs/turtle-port/verify_all.py` for the full preflight), and run any affected tool's focused test or CLI. For migration-index tooling use disposable fixture tests only, run `python -B tools/migration_index/mi.py check` separately (read-only; `build` writes derived local artifacts and never active SQL), and report exact exit codes. | If instructions describe a runtime procedure, confirm the command against its implementation and mark any steps you could not run. |
| A leaf C++ correction | Reuse a configured build directory and exercise the failure case through the production caller or a focused test. | Link the consuming executable if integration could break. Run a feature probe if a player can observe the change. |
| A spell, quest, script, or encounter | Check the registration, bindings and IDs against the current schema, then compile the affected target. | Enter the Turtle test realm and exercise the precise behavior, such as a quest counter, proc, dialogue, or boss transition. Capture the result and post-probe logs. |
| Shared interface (ScriptMgr, HeadlessSessionMgr, WorldSession transport, packet handlers) | Compile the affected core target and record the host-pair SHA/configuration. | Build core and dependent module/bot configurations, regenerate/check `VmangosSessionHandlers.h` when handler signatures change, and record the host-pair result in `docs/PLANS.md` / `docs/CHANGELOG_HISTORY.md`. |
| Login, packets, modules, or thread ownership | Build the affected daemon and configuration. Use the module mode the change reaches, as described in the [module guide](../../modules/README.md#build-options). For `TortoiseBots`, build both `../../vmangos-test-builds/build-tortoisebots` (`-DMODULE_TORTOISEBOTS=static -DBUILD_PLAYERBOTS=OFF`) and `../../vmangos-test-builds/build-core-only` (`-DMODULE_TORTOISEBOTS=disabled -DBUILD_PLAYERBOTS=ON`), and run `python -B -m unittest discover -s docs/turtle-port -p test_bot_isolation.py`. | Test login and world entry with Turtle client build 7272, then the specific packet or module lifecycle. For ownership changes, exercise a relevant overlap such as invite expiry versus acceptance or session reclaim. |
| World SQL or snapshot | Run the snapshot check below. Apply the real SQL to a disposable MariaDB database and verify the affected rows and effective values. | Confirm native ledger registration, wrapper-guard behavior and rerun/once-only stability. For player state, upgrade a copy of existing test data and verify it after reconnecting. Run the relevant feature probe. A registered filename proves only that the ID was recorded; legacy wrappers can insert it before the body runs. |
| Schema or native runner | Exercise a disposable MariaDB clean install and a supported prior-state upgrade; verify failure behavior, native `migrations` history and recovery. | Confirm no promise of transactional rollback for implicit-commit MariaDB DDL; verify module SQL history stays separate. |
| Dump converter | Check baseline coverage, marker semantics and converter rules against `sql/turtle/README.md`. | Test equivalent effective world state for a clean supported baseline plus migrations versus a supported prior database upgraded forward, accounting for volatile fields and intentional local overlays; compare native history registration separately. No rebuild, sealing or archival without separate maintainer approval. |
| Module hook | Build core-only and the supported module-enabled configurations. | Confirm disabling a module does not unexpectedly alter unrelated behavior and check module SQL stays on its own runner/history. |
| History rewrite | Require a reviewed plan, recovery ref and old-to-new commit mappings. | Compare intended trees, validate migration integrity, refresh current tracking references while preserving archived historical evidence; only the designated integration agent performs it with maintainer approval. |
| Release/baseline | Run the full applicable verification suite and review the evidence. | Require maintainer approval; never rebuild/seal/archive or publish without it. |
| VMaNGOS rebase | Inspect changed commits and SQL against the [known differences](../../.claude/skills/port-tortoise/SKILL.md#known-differences-between-the-two-cores). | Compare a known-good Turtle startup with the rebased build, test the actual pending SQL and run probes for affected features. |

For example, `cmake --build "../../vmangos-test-builds/build-tortoisebots" --config Release --target game` compiles the core game library and `cmake --build "../../vmangos-test-builds/build-tortoisebots" --config Release --target mangosd` links the world daemon. Keep all local test builds and test outputs in `../../vmangos-test-builds` (such as `build-tortoisebots` and `build-core-only`), and replace `Release` with the configured profile when needed. Pick the actual target for the files changed. The `game` library build alone leaves script compilation and daemon linking unverified.

## Check the world snapshot and migrations

Run the read-only snapshot check from the core root. It uses Python 3 and a `tar` that can read 7z archives, such as Windows' `tar.exe`.

```powershell
python docs/turtle-port/check_world_snapshot.py
```

The report compares registered world migration IDs in the archive with `sql/migrations`. Pending migrations are expected. This verifies registration metadata. A disposable MariaDB import verifies SQL execution and row contents.

The checker exits `0` for a readable snapshot with normal pending migrations,
`1` if an `on top` migration is already registered, and `2` if the inputs or
snapshot ledger cannot be read. Use `--dump` to inspect a specific archive.

After changing the snapshot checker itself, run its focused tests with
`python -B -m unittest discover -s docs/turtle-port -p test_check_world_snapshot.py`.

1. Import the [shipped Turtle world](../../sql/turtle/README.md) into a fresh test database. For an upgrade-only fix, also test from the relevant pre-change state. Use separate test schemas for account, character, and log changes.
2. Apply pending SQL in the native per-database stream order (compiled IDs missing from that database's `migrations` ledger, lexicographic ID order per stream) using the realm's normal migration path. Run the same migration pass again and check that registration and affected data are stable; distinguish ledger-skip stability from true body rerun safety where repeatability is unsafe. Inspect the intended rows and references as well as `migrations`. A registered filename alone proves only that the ID was recorded; legacy wrappers may register before the body runs, DDL may implicitly commit, and the native runner adds no transaction or rollback.
3. Use a new forward-only migration to correct SQL that is applied/immutable or of unknown status. Preserve the [dump policy](../../sql/turtle/README.md#what-the-dump-holds) for `-- turtle-dump: on top` and `-- turtle-dump: converter` where they apply. For a feature that unlocks held-back data, restore only its rows after the receiving code is present.

For a collision case, use the [Gnomeregan before migration](../../sql/migrations/20261204135141_world.sql) and [after migration](../../sql/migrations/20261204135143_world.sql) as patterns. Verify the displaced Turtle IDs, their references, and the intended VMaNGOS rows. A world dump rebuild is relevant when the source world or converter changes. `sql/turtle/tools/build_dump.sh` requires a checkout on `main` or `tortoise-1181` (override with `ALLOWED_BRANCHES` or `CORE_BRANCH`), checks its input dumps against `VMANGOS_DUMP_SHA256` and `V19_DUMP_SHA256` (`none` skips), and uses the wrapper's configured sources. For ordinary checks from `main`, use the committed archive and pending migrations. For a rebuild, use the wrapper's expected checkout and inputs.

The core now auto-applies module SQL on startup via `[ModuleSQL]` in `src/mangosd/Master.cpp` and records each file in `mangos.module_migrations` (for example `mod-twow-item-level-scaling` world SQL `001`-`003` auto-applied and registered during the 2026-12-18 repack startup). Check new module SQL against the actual schema and confirm registration after startup; a disposable MariaDB import remains the verification path for row contents.

## Capture startup and gameplay evidence

Use an isolated test realm with the candidate binaries, Turtle world and client data. From the maintainer's wrapper, `./control.sh mangos_foreground` starts the world server in the foreground. With a standalone setup, start the locally built `mangosd` using the test realm's existing configuration. Wait for `World initialized`, collect `DBErrors.log` and the `ERROR` lines of `Server.log`, and compare them with the [existing known lines](../../.claude/skills/port-tortoise/SKILL.md#startup-errors-keep-them-at-zero). Investigate new lines before considering the startup check passed.

When gameplay changed, use the wrapper's Benilla probe if available. The [probe notes](../../.claude/skills/port-tortoise/SKILL.md#startup-errors-keep-them-at-zero) document the runtime timing and feature-specific cases. A manual 1.18.1 client can exercise the same scenario using a throwaway character. Record the expected and observed behavior and inspect both logs again. When a realm or client is unavailable, record the runtime check as pending.

On a rebase using the maintainer's wrapper, the [rebase procedure](../../.claude/skills/port-tortoise/SKILL.md#rebasing-on-development) also points to `bash tests/control-update-rebase.sh` and `bash tests/fold-fixups.sh` in that wrapper. These cover wrapper mechanics. The snapshot, startup and feature checks cover the rebased core.

## Record the result

In a work note or review, capture the port commit subject, VMaNGOS or Tortoise donor ref when applicable, changed behavior, and the expected and observed results. For a build, include the target, generator or profile, and any test result. For a realm run, include the world archive name and checksum, migration outcome, client build, and the relevant log lines or probe result. Keep compile, link, SQL execution, startup and gameplay evidence distinct so a fast check can finish without implying the remaining checks ran.
