# Protecting Turtle behavior during VMaNGOS updates

Use the original TortoiseWoW checkout to establish the behavior the 1.18.1
player should see. Use stock VMaNGOS to establish what the engine already does
and how its APIs, schema, and thread ownership work. The maintained port in
`core` joins those two. The older `Archive Projects/Turtle wow` checkout is
useful for independent fixes and regression scenarios.

## Reference revisions

On the maintainer's machine, these reference repositories are siblings of
`core`. Keep them read-only during a port. A fresh clone of `core` can run the
local checks without those repositories.

| Checkout | Audited revision and purpose |
| --- | --- |
| `../tortoise-wow-original-dev` | `1181dev` at `a4972d9a8e4e6a6233cf7292becb6997e3335aa5`. This is the original TortoiseWoW donor revision in the [dump builder](../../sql/turtle/tools/build_dump.sh) and the cutoff documented by the [porting skill](../../.claude/skills/port-tortoise/SKILL.md). Its source, scripts, and SQL establish donor behavior. |
| `../vmangos-original-dev` | `development` at `5793125fc20799d74bdba523d1d8ab6b4cdc8ba4` when audited, matching `core`'s local `origin/development`. It establishes VMaNGOS behavior before the Turtle feature series. |
| `core` | `main`, at the port subject `Gnomeregan rework: fit Turtle's world around it` when audited. Its client behavior and converted data are the deployment target. |

Read commits at the intended refs when a sibling working tree has edits or
has moved beyond the port's cutoff. The following inspect local Git history.

```powershell
git -C ../tortoise-wow-original-dev show -s --format='%H %s' a4972d9
git -C ../vmangos-original-dev log -1 --format='%H %s'
git rev-parse origin/development
git merge-base HEAD origin/development
```

## First comparison

| Area | Finding | Check to carry forward |
| --- | --- | --- |
| Script command 93 | The donor's `src/game/ScriptMgr.h` assigns 93 to `TAKE_MONEY`. Stock VMaNGOS uses 93 for `FOLLOW_ESCORT`. The converter moves Turtle `TAKE_MONEY` rows to 120 and [the core](../../src/game/Maps/ScriptCommands.h) dispatches that ID. | Keep 93 for the stock command and preserve the converted destination. For a live probe, check that a fee is collected exactly once and that insufficient funds stop the script. |
| World conditions | The donor's `src/game/Conditions.h` uses 59, 60 and 61 for battleground event, stand state and Lunatic. Stock VMaNGOS uses 59 for area exploration. The converter maps the three donor conditions to 120, 121 and 122. The [condition dispatch](../../src/game/Conditions.cpp) supplies the map, unit and player requirements for those IDs. | Check converted IDs against the core and review both the condition evaluation and its target requirements. Exercise a stock area exploration condition alongside a Turtle condition when changing this path. |
| Playable races | The donor and [port](../../src/game/SharedDefines.h) agree on Goblin 9, High Elf 10, and the exclusive bound 11. The donor's `src/realmd/RealmList.cpp` lists client 7272, while [the port](../../src/realmd/AuthSocket.cpp) routes the custom client through its VMaNGOS login compatibility path. | Pin the race IDs and use client 7272 for character creation and world entry on both races after touching auth or character creation. |
| Battleground brackets | The donor and `core` use the same bracket logic for playable levels when the world template minimum is zero. Level 1 has its own bracket, followed by 2–9, 10–19 and the remaining ranges. Stock VMaNGOS has different bracket rules. | Check WSG and AB at levels 1, 2, 9, 10, 59 and 60 when touching template data or queue code. Verify that the list and queue agree on the bracket. |
| Quest item counts | The original Tortoise handler calculates a quest *slot* from the number of kill objectives and sends the full item count in one packet. The current port has VMaNGOS's within-slot indexing and packet batching. It still needs the cumulative six-bit field fix tracked in the [roadmap](maintenance-roadmap.md#2-first-gameplay-fix-and-regression). | Retain the current packet path and correct the packed count with the focused regression described in the roadmap. The original handler is evidence about the feature, and its own indexing is part of the bug history. |
| Honor-rank vendor prices | The donor's `Player::GetReputationPriceDiscount` includes Silvermoon Remnants (269), Durotar Labor Union (1001), and Revantusk Trolls (893) for the rank-three price discount. The [port](../../src/game/Objects/Player.cpp) inherits the stock list, which lacks those three, and has its own taxi discount branch. | Candidate parity fix. Compare a rank-three player with a lower-ranked player at a vendor or trainer from each faction. Verify reputation stacking and decide taxi handling separately before changing the shared pricing helper. |

The audit compared source and the pinned Git revisions. The bracket, login,
vendor, and condition gameplay probes above are acceptance cases for future
changes.

## Fast checks and update routine

The [local contract tests](test_turtle_data_contracts.py) inspect the actual
converter mappings and C++ numeric declarations. They detect a remap that
disagrees with the serving core, reuse of those destination enum values, and
drift in the two race IDs. They run without MariaDB, a game server, a compiler,
or access to either reference checkout. The separate snapshot checker inspects
the shipped archive's migration ledger. Use an actual disposable world and
the affected client's probe for runtime evidence.

```powershell
python -B -m unittest discover -s docs/turtle-port -p 'test_*.py'
python -B docs/turtle-port/check_world_snapshot.py
```

For an upstream update, start with the actual overlap between the incoming
VMaNGOS changes and the Turtle feature series. Follow each affected caller
through the current port. Compare donor behavior at the same boundary, then
look at the IDs, packet layout, schema, and ownership used by the port. Record
the result and run the smallest check that exercises it. For changes to
serialized world IDs, keep the converter, core declarations, shipped world,
and pending migrations in agreement. A realm that already applied an SQL
migration gets a new corrective migration under the repository rules.
