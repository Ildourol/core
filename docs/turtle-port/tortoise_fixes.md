# Fixes for TortoiseWoW

This branch (`tortoise-1181`) carries TortoiseWoW 1.18.1 on current VMaNGOS.
On the way, it fixed problems that TortoiseWoW's own core and world database
still have, as of Tortoise `48cb227` (`1181dev`). This page lists them for
TortoiseWoW's maintainers, so they can take what they want.

How to read it:

- The **Commit** column gives the fork commit's subject. Commit ids change
  when the branch is rebased, so look a commit up with
  `git log --grep="<subject>" development..tortoise-1181`. Each commit
  message explains the problem in full and credits whoever found it.
- The commits are written against current VMaNGOS (east const, newer APIs).
  Most code fixes are a few lines and port back by hand. Data fixes are
  VMaNGOS migrations; check the columns against Tortoise's schema.
- **Issue** and **PR** numbers are TortoiseWoW's, on
  `github.com/tortoise-wow/tortoise-wow`.
- Where Michael Serajnik's fork (`mserajnik/tortoise-wow`, branch
  `pre-hardfork`) has the same fix in Tortoise's own code, that commit is
  named: it is the easier one to take.

## Gameplay bugs reported on TortoiseWoW's tracker

| Problem in TortoiseWoW | Commit | Source |
| --- | --- | --- |
| Intimidating Shout's script refuses the selected enemy for all three effects, so the cower (20511) never lands on it | Warrior: Intimidating Shout makes the selected enemy cower | issue #532 |
| Arcane Rupture's script moves both modifiers to the missiles' mask and adds one per effect: missiles do 60% more damage, the cost does not change | Mage: Arcane Rupture raises Arcane Missiles' damage and cost by 20% | issue #559 |
| Blackjack's script cancels every proc of Sap, its own Vanished (14093) included | Rogue: Blackjack returns the rogue to stealth after Sap | issue #604 |
| Armor of Wrath (set 674): the 3-piece proc has no family mask, the 5-piece names Unarmed only, the 8-piece "jump targets" modifier does nothing on a capped spell | Armor of Wrath: the three set bonuses work | issue #683 |
| Enchantment 267 (Premium Fishing Lure) has spell 8086 in SpellItemEnchantment.dbc: the lure teaches Fire Nova Totem and gives no fishing skill | Premium Fishing Lure gives 125 fishing skill, not Fire Nova Totem | issue #672 |
| Scripted procs (Adrift Strikes, Shadowguard, Ten Storms Lightning Shield, Magic Absorption) answer in OnProc and skip the proc cooldown | Scripted procs keep their proc cooldown | issue #663 |
| The quest rebuild (`20260507165648_world.sql`) made every reputation reward positive: 99 slots that should cost standing give it | Quests that cost reputation take it again | issue #530 |
| The loot rebuild (`20260511053220_world.sql`) put referenced world-drop groups on creatures at their share of the group and lost the group's own chance: 18 groups drop a blue or epic from every kill | Loot: rare world drops no longer fall from every kill | issue #484 |
| The trainer rebuild (`20260508064255_world.sql`) left `reqlevel` 0 on profession ranks, Mail, Plate Mail and Elixir of Fortitude: a level 1 character learns Artisan and Plate Mail | Trainers: professions, Mail and Plate Mail ask for their level again | issue #565 |
| BroadcastText's load check names EmoteId1/2 as "EmoteId2/3" (VMaNGOS's text too) | BroadcastText: the emote warnings name the fields they check | issue #502 |

## Crashes, memory errors and threading

| Problem in TortoiseWoW | Commit |
| --- | --- |
| A transmog "ResetTransmog" request with a bag, bank or keyring slot writes visible item fields past the equipment slots, up to past the update fields (assert) | TortoiseWoW's transmogrification |
| Transmog replica ids count up from 0 and can shadow real item entries | TortoiseWoW's transmogrification |
| `character_variables` values are formatted into the query unescaped | Character variables and TortoiseWoW's .xp command |
| Guild bank tab names and icons are not escaped, random property names are not null-checked, locked tabs are only refused in the client | TortoiseWoW's guild bank |
| The Shellcoin price count is not atomic: gossip on two map threads can sell two coins at one price and lose a count | TortoiseWoW's Shellcoin exchange and .shellcoin |
| Shop purchases run on a thread of their own and take the tokens before checking the bags | TortoiseWoW's shop |
| A hardcore guild master's death changes the guild leader on the dying character's map thread, while the new leader may be on another map | TortoiseWoW's hardcore mode |
| Delayed lambdas in `random_scripts_1` hold raw pointers to objects other than the event's owner (97 of them); they now capture guids. The lost sheep's 20% chance reads an uninitialised array; Zul'jin's guards and a quest credit's template are used without null checks | Tortoise scripts: random_scripts_1 (Tortoise's quests, events and NPCs) |
| World boss and event scripts: the Overseer's web target is kept as a pointer, a rare's Immolate passes its select flags as the spell id, summons are used without null checks | Tortoise scripts: world bosses and events from Tortoise's events/ |
| Anub'Rekhan's scarab despawn loops forever on a null entry; Sylvanas's delayed Revantusk lines keep an NPC pointer | Merge Tortoise's script changes that apply without conflicts |
| Huhuran tests `CAST_OK` inverted for her berserk cast | Tortoise scripts: Temple of Ahn'Qiraj |
| `PMonsterEmote` calls `va_start` after a `bool` parameter (undefined); `isFacing` wraps the angle wrongly | TortoiseWoW script API for the Tortoise instances (part 2) |
| The MoveSpline clamp's once-a-minute log throttle is shared by all map threads without being atomic | MoveSpline: clamp a negative segment instead of asserting |
| `GiveNegativeXP` divides by `100 / percent`: division by zero above 100% and wrong for percentages that do not divide 100 | TortoiseWoW's leveling challenges |

## Rules that do not do what they mean

| Problem in TortoiseWoW | Commit |
| --- | --- |
| Hardcore gravestones: the lifetime (level x level x 2 minutes) is passed in milliseconds where seconds are taken, so every stone stays until the restart; the template entry counts up from the highest loaded one, so after a restart the client shows new graves under old names | TortoiseWoW's hardcore mode: gravestones |
| The Infernal/Doomguard damage rule against hardcore characters compares the attacker's entry where the victim's is meant | TortoiseWoW's hardcore mode: spell, damage, duel and logout protections |
| A weapon-dependent resistance aura needs a fitting main hand on every aura of a player, so Sunder Armor and Expose Armor do nothing on an unarmed player | Weapon-bound armor and resistance auras follow the main hand |
| `IsNoStackSpellDueToSpell`'s exception holds only when Atiesh's aura came first | TortoiseWoW: aura stacking rules |
| Moonclaw (45851) adds its 1% on every stat re-apply, not only on the real apply | TortoiseWoW: Improved Shadowform and Moonclaw |
| The pet Avoidance block in `DealDamage` (46023/46024) halves the damage the pet deals; aura 194 already reduces the area damage it takes | TortoiseWoW: mounting while morphed |
| `.guildname` checks the rank with an operator slip that happens to work; `.copy` refuses during `.unstuck`'s cooldown, a leftover of the command it was copied from | TortoiseWoW's shop tokens: .petname, .guildname and .copy redeem them |
| Illusion items: a viewer with illusions off (`.toggleillusions`) sees an illusioned druid in human form when the druid shifts, since only a flag is kept; using an illusion item in a form or under a transform resets that model while the aura stays | TortoiseWoW: illusion items |
| A disbanded guild keeps its `guild_house` row, and the teleport script reads the cache from map threads while `.reload housing` rewrites it unlocked | TortoiseWoW: guild houses |
| Toggle GM Flight Mode (56046) does not check the account level, unlike other GM tool spells | TortoiseWoW: GM flight mode and the flying mount aura |
| `CastItemUseSpell` hands the item to the item script after its use spell ran: a spell that uses up an item bought since the last save deletes it at once (`Item::SetState`), so the hair dye script reads freed memory | TortoiseWoW: item scripts |
| The test boss `boss_custom_spell` leaks a spell entry per cast | Tortoise scripts: battleground and miscellaneous scripts Tortoise's world names (not ported) |
| Stormwind Vaults: the instance script tests the entry constants (`if (NPC_BLACK_BRIDE) bride_killed = true;`), not the boss that died, so the first boss kill opens the vault door to Arc'tiras | TortoiseWoW: Stormwrought Ruins, Stormwind Vaults, Karazhan halls scripts |

## Found by Simon4242's review

Simon4242 (`github.com/Simon4242`) had this branch reviewed and sent 35
findings. These are the confirmed ones that are in TortoiseWoW's own code
as well. Kill Command (41827) was left as it is: the pet strikes the
hunter's selected enemy, whichever enemy the hunter crit. The spell and its
text come from The Burning Crusade, where the crit only unlocks the command:
in CMaNGOS TBC (`KillCommand` in `ClassScripts/Hunter.cpp`) the crit sets a
caster aura state without a target, and the pet strikes its own victim, or
the hunter's target when it has none. That the strike lands from any
distance is TortoiseWoW's behaviour and stays as well.

| Problem in TortoiseWoW | Commit |
| --- | --- |
| Scarlet Citadel, Mariella: `CheckIfPlayerDied` ends the sacrifice phase inside its loop over `m_vPossibleVictim`, and `EndScraficePhase` clears that vector (the loop goes on over freed memory) | TortoiseWoW: Black Morass and Scarlet Citadel scripts |
| Mariella's sacrifice phase starts when nobody in the room can be sacrificed, and does not end when its victims leave the instance: she heals until the enrage | TortoiseWoW: Black Morass and Scarlet Citadel scripts |
| Mariella's void zone loop runs `i <= NUMBEROFSUMMONERS`: three void zones for the two it is set to | TortoiseWoW: Black Morass and Scarlet Citadel scripts |
| Scarlet Citadel, Ardaeus: evading calls `Reset`, which clears the list of his summoned guards, before `JustReachedHome` despawns the guards on that list; after a wipe they stay | TortoiseWoW: Black Morass and Scarlet Citadel scripts |
| Group finder: `PickRole` gives each player the first free role of tank, healer, damage in queue order. A tank/healer queued before a pure tank takes the tank's place, and five players who make a valid group get no offer | TortoiseWoW's group finder (LFT) |
| Group finder: an offer can take members of two existing groups, and `CompleteOffer` adds players one by one. When one cannot join (second premade, logged off, joined a group since), the offer is cancelled and the players added before stay in a group they never accepted | TortoiseWoW's group finder (LFT) |
| Item restore binds whatever `StoreNewItemInInventorySlot` returns. For a stackable item that can be a stack the player already had, which becomes soulbound as a whole | TortoiseWoW's PvP currency, custom merchants, item restore, raid trade, account binding |
| Item restore: rows older than 30 days are only deleted at startup; the list and the purchase have no age check | TortoiseWoW's PvP currency, custom merchants, item restore, raid trade, account binding |
| Hardcore death and level announcements read every online player's `HardcoreMessageLevel` from `m_variables` on the announcing character's map thread, while the owner's thread may write that map | TortoiseWoW's hardcore mode |
| A hardcore death reaches `characters.mortality_status` only with the next save, while the announcement and the `hardcore_deaths` row are immediate: after a crash in between the character is alive again | TortoiseWoW's hardcore mode |
| Character dumps leave out `character_aura_suspended`: a Supercharged Chronoboon Displacer arrives without its buffs and is consumed for nothing | TortoiseWoW: Chronoboon Displacer, race and name change tokens |
| The daily reset takes every daily with status complete: also one that is finished but not handed in yet. `RemoveQuest` takes it out of the quest log with its quest items, and the offline `DELETE` has no `rewarded` check | Daily quests |
| The talent reset removes Touch of Shadow (18791) and Burning Wish (18789), but not Demonic Sacrifice's other two buffs, Fel Stamina (18790) and Fel Energy (18792) | TortoiseWoW: talent reset removes the Demonic Sacrifice buffs |
| `XP::Gain` decides by the group's highest member whether the kill experience rates apply. With `Rate.XP.Kill` other than 1 a Turtle Mode member under a higher normal member gets the rate, and a normal member under a higher Turtle Mode member does not | TortoiseWoW's leveling challenges |
| Efflorescence ("replaced by another Druid") heals on every removal by stack: also when the druid replaces their own Rejuvenation or Regrowth with another rank | A refreshed HoT or replaced spell specific is removed "by stack" |
| Lock and Load's line for Aimed Shot is tested in X and Y only: a unit on the floor above or below the shot's path is hit | Hunter: TortoiseWoW's hunter spell scripts |
| `s_igniteContributions` is keyed by the victim's guid. A spawn has the same guid in every copy of its dungeon, so two groups in the same dungeon share one entry: threat shares of mages who are not there, and one Ignite's end erases the other's shares | Mage: TortoiseWoW's mage spell scripts |
| Ancient Rites: the spirit wolf's lunge damage (58247) is cast after `distance / 24` seconds, as a triggered spell without a range check. A wolf that takes a detour or never arrives bites from where it stands | Shaman: TortoiseWoW's shaman spell scripts |
| The raid loot trade window (`m_tradeAllowedUntil`, the allowed players) lives in the `Item` object only: a relog or disconnect within the ten minutes ends it | TortoiseWoW's PvP currency, custom merchants, item restore, raid trade, account binding |
| The quest reward and exploration messages show the experience that was computed, not what `GiveXP` gave: with experience off, for a sober Brewmaster or a Heroic character they name experience that was not given. A quest that brings the character to the level cap reports the cap's bonus money, which was not paid | Quest and exploration messages tell the experience that was given |

## World data

| Problem in TortoiseWoW's world | Commit | Source |
| --- | --- | --- |
| 51 recurring events end between 2025 and 2031 (Hourly Bells already stopped; the Stranglethorn Fishing Extravaganza stops on 1 January 2027); July 4th starts on 4 June | Recurring events run through 2037 | Serajnik `8dc3e19`, `fe88df2` |
| Seven creatures stand inside models (a hut in Silverpine, a tree, a prison floor, a deck, a stilt hut, a cage, a table) | Seven creatures no longer stand inside models | Serajnik `97e18fb` |
| 35 NPCs have templates, quests, wares and trainer lists but no spawn (Alah'Thalas vendors, Darkgrovel trainers, 23 rares, Bao Mao, ...); 15 templates name equipment rows that are missing | 69 spawns the 1.18.1 world lost come back | Serajnik `97e18fb` |
| Alah'Thalas Sentinel 2581365 floats 5.8 yards above the Windrunner Pier deck | Alah'Thalas Sentinel at Windrunner Pier stands on the deck | |
| Moon Priestess Amara's patrol (VMaNGOS's waypoints) walks through the Dolanaar inn over its furniture; the new route needs a `creature_movement.straight_path` column | Moon Priestess Amara's patrol no longer crosses the Dolanaar inn's furniture | |
| Suzi Test Object 1 (148500) links a spell focus as its trap: an error on every start | Suzi Test Object 1: drop the linked trap that is not a trap | |
| The loot rebuild (`20260511053220_world.sql`) lists some items twice per gameobject or item, once per group, and REPLACEs them into `gameobject_loot_template` and `item_loot_template`, which are keyed by (entry, item): 88 rows vanish. Gemstone clusters can open empty, High Quality Ammo Crates keep one of six groups, the Gordok Tributes, Knot Thimblejack's Cache and the Earthen Lieutenant's Trove lose a group. On Tortoise, keying both tables with `groupid` as well (as `creature_loot_template` already is) and loading the rebuild again restores them | Loot groups that TortoiseWoW's loot rebuild overwrote come back | UpsetLobster (the gemstone clusters) |
| Onu in Darkshore offers "Onu is meditating" (960) to every Alliance character at any time, and twice (960 and 961) during The Master's Glaive: quest 960 lacks its previous quest, its condition, its repeatable flag and its text | Onu is meditating: one quest at a time | VMaNGOS `c1db8e8f6` |
| About 200 old quests keep the chain data of VMaNGOS's 2019 world (previous and next quest, exclusive group) that VMaNGOS has corrected since: quests offered too early, twice (Mortal Champions at Kandrostrasz) or by the wrong NPC; 99 more have an outdated minimum level or method | Quest chains: VMaNGOS's current chain data where TortoiseWoW kept 2019's | VMaNGOS |
| About 1,240 old quests keep texts, objectives, rewards and requirements of VMaNGOS's 2019 world that VMaNGOS has corrected since (rewards, reputation, emotes, objectives, level limits, races, flags) | Quests: VMaNGOS's corrections since 2019 where TortoiseWoW kept the old data | VMaNGOS |
| Teleport: Alah'Thalas (52615) and Portal Effect: Alah'Thalas (52619) have no `spell_target_position` row | Teleport: Alah'Thalas and its portal arrive in Alah'Thalas | UpsetLobster |
| Balor, Northwind, the Grim Reaches, Gilneas and Moonwhisper Coast have no fishing loot and no fishing skill level: every catch is empty (the fix uses vanilla zones of the same level as a stand-in) | Fishing in Balor, Northwind, the Grim Reaches, Gilneas and Moonwhisper Coast | UpsetLobster (Gilneas) |

## Extractors and map data

These change the server's collision, line of sight, liquid and navigation
data. They need a new extraction.

| Problem in TortoiseWoW | Commit | Source |
| --- | --- | --- |
| Placements in the edited map files reuse unique ids; the assembler keeps one model per id, so 210 buildings and about 8,400 doodads have no collision, line of sight or navmesh (the Dark Iron towers above the Slag Pit) | Vmap extractor: placements that share a client id keep their own spawn id | issue #675; Cilverkrow's twow-core `f110c77` fixes it in the assembler |
| A model is only in the tiles whose ADT lists it: 144 buildings are missing from 220 tiles (no navmesh in Stormwind Keep, the Slag Pit, Blackrock Mountain) | Vmap assembler: a model is listed in every map tile it reaches into | PR #679 finds the cause; this is the fix proposed there |
| A WMO placement's bound is the ADT's, not its collision's: Michael Serajnik counted 107 placements whose collision reaches more than half a yard past it | Vmap assembler: a WMO placement's bound holds all of its collision | Serajnik `8e54352` |
| Submerged WMO passages (Fray Island, Karazhan Crypt shaft, two caves) have no water | Vmap extractor: submerged WMO passages hold water | Serajnik `bba6ac6` |
| Liquid cells the client draws dry are extracted as water | Map extractor: liquid cells the client draws dry are dry | Serajnik `29aa60b` |
| Models with the same file name in different folders share one file (the custom farm's walls on every stock farmhouse) | Vmap extractor: models that share a file name get a file each | PR #610 |
| The edited WDT/ADT files (no MWMO, version 19, MCLQ offsets out of the chunk, garbage MH2O) are handled by dropping checks instead of reading them | Extractors: read TortoiseWoW's Noggit-edited map files | |
| MPQ list files are read past their end; a failed extraction exits 0; files outside DBFilesClient count as DBCs; a navmesh that failed to initialize is used | Extractors: read MPQ list files without reading past their end; Map extractor: exit with an error when the extraction fails; Map extractor: only DBC files in DBFilesClient count as DBC files; MoveMapGen: a navmesh that failed to initialize is not used | Serajnik `43b9986`, `c4451bb`, `1f6b19b`, `9154235` |

## TortoiseWoW pull requests merged and tested here

Open or closed without a merge on TortoiseWoW; each runs on this branch.

| PR | What | Commit |
| --- | --- | --- |
| #613 | Yearly events count leap days wrongly and start a day late | Yearly events: count only the leap days after the start |
| #671 | `.quest complete` leaves spell-cast objective counters at 0 | Quests: .quest complete fills spell-cast objective counters |
| #678 | Dragonmaw Retreat's Reserve Gate never opens. The PR looks the gate up by guid in `OnObjectCreate`, which finds nothing there: this commit opens the object it is given | Dragonmaw Retreat: the Reserve Gate opens when Zuluhed the Whacked dies |
| #680 | Long paths run out of A* nodes | Pathfinding: an A* node pool of 8192 for long paths |
| #610 | Models that share a file name | Vmap extractor: models that share a file name get a file each |
| #668 | Transmog of loaded player dumps, GM item commands and replicas | Transmog: a loaded dump starts without looks, GM item commands refuse replicas |
| #590 (closed) | Ardaeus reads past his spawn point arrays | Scarlet Citadel: Ardaeus's call for help stays inside his spawn points |
| #592 (closed) | Pusillin's spell timer starts uninitialised | Dire Maul: Pusillin's spell timer starts at zero |
| #594 (closed) | Black Morass summons An Unknown Entity twice | Black Morass: one An Unknown Entity per instance |

## VMaNGOS fixes TortoiseWoW does not have

TortoiseWoW took VMaNGOS changes by hand up to about mid-2024. VMaNGOS's
`development` has gained over a thousand commits since then (pathing,
creature AI, waypoints, line of sight, spells, data). This branch has all of
them. They are not listed here, since they are VMaNGOS's own work:
`git log development` shows them, and `docs/turtle-port/turtle_hunks.tsv`
shows which parts of Tortoise's upload were VMaNGOS code to begin with.

## Keeping this list

A commit that fixes something TortoiseWoW also gets wrong, or that takes in
an unmerged TortoiseWoW pull request, adds its row here in the same change
(this file belongs to the branch's first commit; see `AGENTS.md`, "The
commit series"). Remove a row when TortoiseWoW fixes the problem itself.
