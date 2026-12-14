# TortoiseWoW port ledgers

What of TortoiseWoW is on `tortoise-1181`, and what is not yet. Nothing
counts as done until every row has a status.

See the [maintenance roadmap](maintenance-roadmap.md) for the next engine
corrections, archive ideas worth adapting, and how to bring in VMaNGOS updates.
The [verification guide](verification.md) gives commands for the checks each
change needs.
The [reference audit](reference-audit.md) records the original TortoiseWoW and
stock VMaNGOS revisions and the checks for their overlapping data IDs.

| File | Rows |
| --- | --- |
| `turtle_hunks.tsv` | Every hunk of Turtle's initial upload (`a5c746a5c` → Tortoise `818b386`) |
| `tortoise_commits.tsv` | Every Tortoise commit after the upload, oldest first, up to its development branch `1181dev` (`--until origin/1181dev`) |
| `tortoise_fixes.md` | The other direction: problems TortoiseWoW still has that this branch fixed, for Tortoise's maintainers (kept by hand) |

## turtle_hunks.tsv

Columns: `id` (hash of the hunk's file and lines, stable across runs), `file`
(Turtle's path), `dev_file` (the same file in VMaNGOS today, after its
renames), `area`, `feature` (from keywords), the hunk's position and size,
`share` (fraction of its added lines found), `status`, and three columns
kept by hand: `decision`, `commit`, `note`.

| Status | Meaning |
| --- | --- |
| `in-vmangos` | `development` already has the change: Turtle synced it from VMaNGOS, or both made it |
| `ported` | `tortoise-1181` has it |
| `open` | Neither has it |
| `db` | SQL: the data goes through the Turtle world dump and migrations instead |
| anything in `decision` | A hand decision that overrides the computed status: `dropped: <reason>`, `superseded: <how VMaNGOS does it>`, `backlog` |

"Has it" compares the hunk's substantial added lines with the file, without
whitespace and `const` (VMaNGOS's east-const restyle). The check is a guide,
not proof: a hunk can be `open` because VMaNGOS solved the same thing in other
code. Then set `decision`.

## tortoise_commits.tsv

`status` is `ported` or `partial` from the "Ported from TortoiseWoW <sha>" lines
of `tortoise-1181`'s commit messages (a line ending in "part" makes it
`partial`), `in-dump` for commits that only change world data the Turtle world
dump already holds, else `open` or a kept hand status (`dropped`,
`superseded`, `covered`: included in the port of a later state, see the note,
...). A note starting with `partial` keeps a row partial, one starting with
`complete` makes it `ported` when the rest came another way. The `commit`
column names fork commits by subject (several joined with " | "), because
the branch's commit ids change with every fold and rebase; find one with
`git log --grep`. Subjects added by hand stay while a commit on the branch
has them.

## Regenerating

The tools are in the maintainer's wrapper (`tools/turtle_ledger.py`,
`tools/tortoise_commits.py`); the scratch repository is the one from
"Redoing the trial merge" in its `PLAN.md`, with `development` and
`tortoise-1181` fetched from this checkout:

```bash
python3 tools/turtle_ledger.py /tmp/turtle-port/trial new.tsv --previous docs/turtle-port/turtle_hunks.tsv
python3 tools/tortoise_commits.py <tortoise checkout> /tmp/turtle-port/trial new_commits.tsv --until origin/1181dev --previous docs/turtle-port/tortoise_commits.tsv
```

Regenerate after each ported feature and commit the ledgers as a fixup of the
branch's first commit (`AGENTS.md`, "The commit series").

## Script porting tools

Run in the fork (`data/vmangos`); see the port-tortoise skill for when to use
them.

| Tool | Does |
| --- | --- |
| `legacy_check.py FORK_PATH TURTLE_PATH` | Tells Turtle's own hunks from older VMaNGOS code in Turtle's copy of a file |
| `heldback_for.py DIR...` | The held-back `script_name` SQL (from `sql/turtle/heldback/scripts.sql`) for the names the given `src/scripts` folders register, for the test DB until the next dump |
| `migclash.py MIGRATION.sql` | Keys a VMaNGOS migration inserts that already exist in the test DB (Turtle's world) without being deleted first |
| `dropreg.py FILE NAME...` | Removes the registration blocks of the given script names |
| `dropdefs.py FILE NAME...` | Removes top-level functions or structs by name (the code of dropped scripts) |
| `unguard_unused.py FILE [--dry]` | After guardlambdas: drops the lookups of captures the body never uses, so the event does not stop when that object is gone |
| `guardlambdas.py FILE [--dry]` | Delayed lambdas: captured world-object pointers other than the event owner become guids looked up on the owner's map; reports what it cannot type. Captures that alias the owner (`GameObject* go = me`) show up as false positives in `--dry` |
