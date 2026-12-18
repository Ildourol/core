# TortoiseWoW's world database

TortoiseWoW 1.18.1's world in the schema of this branch. It is shipped the
way VMaNGOS ships its own world: a full dump, and every later change as a
migration in `sql/migrations`. VMaNGOS keeps its
dump in a repository of its own (brotalnia/database); here the dump, the
converter that builds it and the data it holds back are part of the branch,
so that one commit of `tortoise-1181` names the core, the migrations and
the world they belong to. (Until 2026-12-11 this folder was the separate
repository `turtle-db`.)

| Path | What |
| --- | --- |
| `world_full_DD_month_YYYY.7z` | The dump. A server's database is this plus the migrations that the dump doesn't register yet |
| `heldback/<feature>.sql` | Turtle data for features the core doesn't have yet, as SQL that restores it. The commit that ports a feature turns its part into a migration |
| `build_report.txt` | What the last build did: conversions, held-back and cleaned-up rows, row counts compared with Tortoise |
| `tools/build_dump.sh` | Builds the dump from its sources (below) |
| `tools/convert.py`, `tools/cleanup.py` | The converter it runs |

## What the dump holds

Run `python docs/turtle-port/check_world_snapshot.py` from the core root to
compare this archive's migration records with the checkout before loading it.
The [verification guide](../../docs/turtle-port/verification.md#check-the-world-snapshot-and-migrations)
covers the disposable database check for migration execution and row contents.

- Every table VMaNGOS reads, with Turtle's rows. Columns both cores have keep
  Turtle's values. Columns only VMaNGOS has take VMaNGOS's value for the same
  row, or the default.
- Turtle-only tables the Tortoise code reads (collections, shop, transmog,
  bots, ...). Turtle's dumps of client DBCs are left out. `spell_affect` is
  not a table here: its class masks are in `spell_template.effectItemTypeN`,
  where VMaNGOS keeps its own.
- The `migrations` table lists all VMaNGOS migrations, plus the branch's world
  migrations up to the build (Turtle's data already holds what they add).
  A migration whose file contains `-- turtle-dump: on top` is the exception:
  the dump does not hold its data, the build does not register it, and every
  realm applies it after the dump. These are the maintainer's local-only
  features and fixes of Turtle's data that TortoiseWoW's world does not have
  (the dump stays Tortoise's world; the fix stays visible as a migration).
  A migration marked `-- turtle-dump: converter` changes Turtle's data the
  way the converter itself does since (VMaNGOS's quest corrections since
  2019, `tools/quest_merge.py`): the build does not apply it to VMaNGOS's
  world but registers it as contained, so it only runs on realms installed
  from an older dump.

Enum values that differ between the two cores are translated, and rows that
VMaNGOS would skip or correct while loading are corrected in the data. The
server starts with only the known log lines that the core's `port-tortoise`
skill lists. The rules and their reasons are comments in `tools/cleanup.py`.

## Building

```bash
tools/build_dump.sh
```

The script needs Docker, `7z`, Python 3, this checkout on `main` or
`tortoise-1181` (`ALLOWED_BRANCHES`, or `CORE_BRANCH` for one; it reads
`sql/migrations`, `sql/old_migrations` and the script names in `src` and
`modules`), and three sources:

- **Tortoise's world:** `tw_world`, dumped read-only from Tortoise's running
  database container (`TORTOISE_DB_CONTAINER`, default `twow-1181-database-1`).
- **Tortoise's world updates ahead of that realm:** when the branch has
  ported TortoiseWoW commits the realm does not run yet (its development
  branch `1181dev`), the build applies the world updates of that state
  (`sql/database_updates/world` of commit `TORTOISE_AHEAD`, read with `git
  show` from the Tortoise checkout `TORTOISE_CHECKOUT`) to its own copy of
  `tw_world`, skipping the ones the realm has registered in `migrations`.
  The commit is pinned in `tools/build_dump.sh`: move it with each such
  port, and set it to `none` once the realm has caught up. The realm itself
  is never changed.
- **VMaNGOS's world at Turtle's fork:** `world_full_05_october_2019.7z` from
  brotalnia/database's history (`V19_DUMP`), plus the core's
  `sql/old_migrations` up to 2019-12-10.
- **VMaNGOS's current world:** `world_full_14_june_2021.7z` (`VMANGOS_DUMP`)
  plus the branch's world migrations up to the newest one (`CONTAINED_UNTIL`).

The defaults for the two VMaNGOS dumps are the paths of the maintainer's
wrapper around this checkout. Both inputs are checked against pinned SHA-256
hashes before the container starts (`VMANGOS_DUMP_SHA256`, default
`56040a3edecd9a9dabe328ba368f609933a2501a3ecabe68080892266f8c4212`;
`V19_DUMP_SHA256`, default
`596d1d6e66d436c04376b82e701e2588c85f16781daf85fd00d832f3e31c3f47`; set
either to `none` to skip). The build runs in a throwaway MariaDB container
with its data in tmpfs, and it changes nothing outside this folder. It writes
the `.7z`, rewrites `heldback/` and `build_report.txt`, and prints the dump's
sha256 for `world_dump_sha256` in the wrapper's `control.sh`. Remove the old
`.7z` (the branch holds one dump), commit the result as a fixup of the commit
"TortoiseWoW's world database: dump, converter and held-back data" and fold
it. Then `./control.sh load_world` loads it, and so does the next
`./control.sh update` or `update_db`: the world database notes the dump it
came from (`world_dump`: name and checksum start), and a different pinned
dump replaces it before the migrations run. Characters and accounts are never part of this.

Rebuild when Turtle's world or the converter changes. After a rebase,
VMaNGOS's new migrations normally apply on top of the existing dump, so no
rebuild is needed.

## Why a dump of its own, and not a migration on VMaNGOS's dump

The dump is built on VMaNGOS's world: the converter starts from VMaNGOS's
schema and rows, and the result has VMaNGOS's migrations applied and
registered. Shipping it as VMaNGOS's own dump plus one "Turtle" migration
was measured on 2026-12-11 (VMaNGOS's 2021 dump with its 1,155 later world
migrations, against `world_full_07_december_2026`):

| | |
| --- | --- |
| Tables | 221: 30 identical, 46 Turtle-only, 11 with other columns |
| Rows | VMaNGOS 967,596, Turtle 1,580,749 |
| Rows such a migration writes | 1,173,458 (74% of Turtle's world), about 180 MB of SQL |
| VMaNGOS rows it removes or replaces | 560,305 (58%) |

That is the dump again in a slower form: nobody can read it as a change,
it would add 180 MB of text to the branch, and it breaks when
VMaNGOS publishes a new base dump (it would then run after migrations it
was computed before). So the base is this dump, and readable changes are
migrations on the branch.
