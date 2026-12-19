# Trainers migrations

> **Generated document.** Do not edit by hand; regenerate with `mi.py docs generate`. Categories may overlap: one migration or operation can appear in multiple category reports. Totals across categories therefore may exceed corpus totals. Only effective operations are listed in category operation pages; wrapper/guard/control rows are in each migration report's full statement inventory.

[Catalogue](../MIGRATION_CATALOGUE.md) · [Catalogue index](../README.md) · [Category index](#category-navigation)

## Summary

NPC trainer menus, templates, greetings and trainer-related data.

| Metric | Value |
| --- | --- |
| Relevant migrations | 27 |
| Relevant effective operations | 1531 |
| Tables in category | 3 |
| Operation detail pages | 2 |

## Tables observed in this category

`npc_trainer`, `npc_trainer_greeting`, `npc_trainer_template`

## Migrations in native execution order

| Execution order | Migration | Source SQL | Tables in category | Operations | Keys / columns | Value lineage | Supersession | Dependencies | Report |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| world order 13 | [20210628233951\_world](../by-migration/20210628233951_world.md) | [`sql/migrations/20210628233951_world.sql`](../../../../../sql/migrations/20210628233951_world.sql) | `npc_trainer_greeting` | 1 | keys: `entry`; columns: `content_default`, `content_loc1`, `content_loc2`, `content_loc3`, `content_loc4`, `content_loc5`, `content_loc6`, `content_loc7`, `content_loc8`, `entry` | 350 lineage entries; see migration report value lineage | partially superseded (71/350) | 71 dependency edges (dependency-sensitive) | [report](../by-migration/20210628233951_world.md) |
| world order 63 | [20211105113111\_world](../by-migration/20211105113111_world.md) | [`sql/migrations/20211105113111_world.sql`](../../../../../sql/migrations/20211105113111_world.sql) | `npc_trainer_template` | 9 | keys: —; columns: `entry` | 9 lineage entries; see migration report value lineage | not superseded | 25 dependency edges (dependency-sensitive) | [report](../by-migration/20211105113111_world.md) |
| world order 126 | [20220107120001\_world](../by-migration/20220107120001_world.md) | [`sql/migrations/20220107120001_world.sql`](../../../../../sql/migrations/20220107120001_world.sql) | `npc_trainer` | 1 | keys: —; columns: — | 1 lineage entries; see migration report value lineage | partially superseded (442/2476) | 3 dependency edges (dependency-sensitive) | [report](../by-migration/20220107120001_world.md) |
| world order 135 | [20220224185216\_world](../by-migration/20220224185216_world.md) | [`sql/migrations/20220224185216_world.sql`](../../../../../sql/migrations/20220224185216_world.sql) | `npc_trainer`, `npc_trainer_greeting` | 436 | keys: `build_max`, `entry`, `spell`; columns: `build_max`, `build_min`, `content_default`, `content_loc1`, `content_loc2`, `content_loc3`, `content_loc4`, `content_loc5`, `content_loc6`, `content_loc7`, `content_loc8`, `entry`, `reqlevel`, `reqskill`, `reqskillvalue`, `spell`, `spellcost` | 1083 lineage entries; see migration report value lineage | partially superseded (779/20180) | 2286 dependency edges (dependency-sensitive) | [report](../by-migration/20220224185216_world.md) |
| world order 214 | [20220902160533\_world](../by-migration/20220902160533_world.md) | [`sql/migrations/20220902160533_world.sql`](../../../../../sql/migrations/20220902160533_world.sql) | `npc_trainer` | 1 | keys: —; columns: `reqlevel` | 1 lineage entries; see migration report value lineage | partially superseded (53/1218) | 3 dependency edges (dependency-sensitive) | [report](../by-migration/20220902160533_world.md) |
| world order 234 | [20220914052803\_world](../by-migration/20220914052803_world.md) | [`sql/migrations/20220914052803_world.sql`](../../../../../sql/migrations/20220914052803_world.sql) | `npc_trainer` | 1 | keys: —; columns: `reqlevel` | 1 lineage entries; see migration report value lineage | not superseded | 4 dependency edges (dependency-sensitive) | [report](../by-migration/20220914052803_world.md) |
| world order 293 | [20230118140947\_world](../by-migration/20230118140947_world.md) | [`sql/migrations/20230118140947_world.sql`](../../../../../sql/migrations/20230118140947_world.sql) | `npc_trainer_greeting` | 19 | keys: `entry`; columns: `content_loc6`, `content_loc7`, `entry` | 19 lineage entries; see migration report value lineage | partially superseded (320/2678) | 557 dependency edges (dependency-sensitive) | [report](../by-migration/20230118140947_world.md) |
| world order 294 | [20230118142203\_world](../by-migration/20230118142203_world.md) | [`sql/migrations/20230118142203_world.sql`](../../../../../sql/migrations/20230118142203_world.sql) | `npc_trainer_greeting` | 35 | keys: `entry`; columns: `content_loc6`, `content_loc7`, `entry` | 35 lineage entries; see migration report value lineage | partially superseded (2886/4488) | 570 dependency edges (dependency-sensitive) | [report](../by-migration/20230118142203_world.md) |
| world order 329 | [20230319062327\_world](../by-migration/20230319062327_world.md) | [`sql/migrations/20230319062327_world.sql`](../../../../../sql/migrations/20230319062327_world.sql) | `npc_trainer_greeting` | 440 | keys: `entry`; columns: `content_loc6`, `entry` | 440 lineage entries; see migration report value lineage | partially superseded (4548/9022) | 1390 dependency edges (dependency-sensitive) | [report](../by-migration/20230319062327_world.md) |
| world order 497 | [20230713204556\_world](../by-migration/20230713204556_world.md) | [`sql/migrations/20230713204556_world.sql`](../../../../../sql/migrations/20230713204556_world.sql) | `npc_trainer` | 6 | keys: —; columns: — | 6 lineage entries; see migration report value lineage | not superseded | 35 dependency edges (dependency-sensitive) | [report](../by-migration/20230713204556_world.md) |
| world order 663 | [20240304213652\_world](../by-migration/20240304213652_world.md) | [`sql/migrations/20240304213652_world.sql`](../../../../../sql/migrations/20240304213652_world.sql) | `npc_trainer`, `npc_trainer_template` | 2 | keys: —; columns: `spell` | 2 lineage entries; see migration report value lineage | not superseded | 136 dependency edges (dependency-sensitive) | [report](../by-migration/20240304213652_world.md) |
| world order 734 | [20240925160750\_world](../by-migration/20240925160750_world.md) | [`sql/migrations/20240925160750_world.sql`](../../../../../sql/migrations/20240925160750_world.sql) | `npc_trainer_greeting` | 431 | keys: `entry`; columns: `content_loc3`, `entry` | 431 lineage entries; see migration report value lineage | partially superseded (15/435) | 877 dependency edges (dependency-sensitive) | [report](../by-migration/20240925160750_world.md) |
| world order 736 | [20240930062809\_world](../by-migration/20240930062809_world.md) | [`sql/migrations/20240930062809_world.sql`](../../../../../sql/migrations/20240930062809_world.sql) | `npc_trainer_greeting` | 15 | keys: `entry`; columns: `content_loc3`, `entry` | 15 lineage entries; see migration report value lineage | not superseded | 45 dependency edges (dependency-sensitive) | [report](../by-migration/20240930062809_world.md) |
| world order 1172 | [20261211170000\_world](../by-migration/20261211170000_world.md) | [`sql/migrations/20261211170000_world.sql`](../../../../../sql/migrations/20261211170000_world.sql) | `npc_trainer` | 7 | keys: —; columns: `reqlevel` | 7 lineage entries; see migration report value lineage | not superseded | 36 dependency edges (dependency-sensitive) | [report](../by-migration/20261211170000_world.md) |
| world order 1202 | [20261215120000\_world](../by-migration/20261215120000_world.md) | [`sql/migrations/20261215120000_world.sql`](../../../../../sql/migrations/20261215120000_world.sql) | `npc_trainer` | 2 | keys: —; columns: `build_max`, `build_min`, `entry`, `reqlevel`, `reqskill`, `reqskillvalue`, `spell`, `spellcost` | 16 lineage entries; see migration report value lineage | not superseded | 18 dependency edges (dependency-sensitive) | [report](../by-migration/20261215120000_world.md) |
| world order 1216 | [20261217101000\_world](../by-migration/20261217101000_world.md) | [`sql/migrations/20261217101000_world.sql`](../../../../../sql/migrations/20261217101000_world.sql) | `npc_trainer` | 2 | keys: —; columns: `build_max`, `build_min`, `entry`, `reqlevel`, `reqskill`, `reqskillvalue`, `spell`, `spellcost` | 15 lineage entries; see migration report value lineage | not superseded | 14 dependency edges (dependency-sensitive) | [report](../by-migration/20261217101000_world.md) |
| world order 1217 | [20261217101100\_world](../by-migration/20261217101100_world.md) | [`sql/migrations/20261217101100_world.sql`](../../../../../sql/migrations/20261217101100_world.sql) | `npc_trainer` | 1 | keys: —; columns: `build_max`, `build_min`, `entry`, `reqlevel`, `reqskill`, `reqskillvalue`, `spell`, `spellcost` | 8 lineage entries; see migration report value lineage | not superseded | 19 dependency edges (dependency-sensitive) | [report](../by-migration/20261217101100_world.md) |
| world order 1218 | [20261217101200\_world](../by-migration/20261217101200_world.md) | [`sql/migrations/20261217101200_world.sql`](../../../../../sql/migrations/20261217101200_world.sql) | `npc_trainer` | 5 | keys: —; columns: `reqlevel` | 5 lineage entries; see migration report value lineage | not superseded | 26 dependency edges (dependency-sensitive) | [report](../by-migration/20261217101200_world.md) |
| world order 1219 | [20261217101300\_world](../by-migration/20261217101300_world.md) | [`sql/migrations/20261217101300_world.sql`](../../../../../sql/migrations/20261217101300_world.sql) | `npc_trainer` | 1 | keys: —; columns: `entry`, `reqlevel`, `reqskill`, `reqskillvalue`, `spell`, `spellcost` | 6 lineage entries; see migration report value lineage | not superseded | 91 dependency edges (dependency-sensitive) | [report](../by-migration/20261217101300_world.md) |
| world order 1221 | [20261217101500\_world](../by-migration/20261217101500_world.md) | [`sql/migrations/20261217101500_world.sql`](../../../../../sql/migrations/20261217101500_world.sql) | `npc_trainer` | 1 | keys: —; columns: `spellcost` | 1 lineage entries; see migration report value lineage | not superseded | 7 dependency edges (dependency-sensitive) | [report](../by-migration/20261217101500_world.md) |
| world order 1222 | [20261217101600\_world](../by-migration/20261217101600_world.md) | [`sql/migrations/20261217101600_world.sql`](../../../../../sql/migrations/20261217101600_world.sql) | `npc_trainer` | 75 | keys: —; columns: `reqlevel`, `spellcost` | 81 lineage entries; see migration report value lineage | not superseded | 430 dependency edges (dependency-sensitive) | [report](../by-migration/20261217101600_world.md) |
| world order 1229 | [20261217121300\_world](../by-migration/20261217121300_world.md) | [`sql/migrations/20261217121300_world.sql`](../../../../../sql/migrations/20261217121300_world.sql) | `npc_trainer` | 11 | keys: —; columns: `build_max`, `build_min`, `entry`, `reqlevel`, `reqskill`, `reqskillvalue`, `spell`, `spellcost` | 32 lineage entries; see migration report value lineage | not superseded | 73 dependency edges (dependency-sensitive) | [report](../by-migration/20261217121300_world.md) |
| world order 1238 | [20261218130300\_world](../by-migration/20261218130300_world.md) | [`sql/migrations/20261218130300_world.sql`](../../../../../sql/migrations/20261218130300_world.sql) | `npc_trainer` | 2 | keys: —; columns: `spellcost` | 2 lineage entries; see migration report value lineage | not superseded | 14 dependency edges (dependency-sensitive) | [report](../by-migration/20261218130300_world.md) |
| world order 1239 | [20261218130400\_world](../by-migration/20261218130400_world.md) | [`sql/migrations/20261218130400_world.sql`](../../../../../sql/migrations/20261218130400_world.sql) | `npc_trainer` | 4 | keys: —; columns: `build_max`, `build_min`, `entry`, `reqlevel`, `reqskill`, `reqskillvalue`, `spell`, `spellcost` | 32 lineage entries; see migration report value lineage | not superseded | 33 dependency edges (dependency-sensitive) | [report](../by-migration/20261218130400_world.md) |
| world order 1240 | [20261218130500\_world](../by-migration/20261218130500_world.md) | [`sql/migrations/20261218130500_world.sql`](../../../../../sql/migrations/20261218130500_world.sql) | `npc_trainer` | 4 | keys: —; columns: `build_max`, `build_min`, `entry`, `reqlevel`, `reqskill`, `reqskillvalue`, `spell`, `spellcost` | 32 lineage entries; see migration report value lineage | not superseded | 24 dependency edges (dependency-sensitive) | [report](../by-migration/20261218130500_world.md) |
| world order 1241 | [20261218130600\_world](../by-migration/20261218130600_world.md) | [`sql/migrations/20261218130600_world.sql`](../../../../../sql/migrations/20261218130600_world.sql) | `npc_trainer` | 18 | keys: —; columns: `build_max`, `build_min`, `entry`, `reqlevel`, `reqskill`, `reqskillvalue`, `spell`, `spellcost` | 144 lineage entries; see migration report value lineage | not superseded | 93 dependency edges (dependency-sensitive) | [report](../by-migration/20261218130600_world.md) |
| world order 1248 | [20261218170400\_world](../by-migration/20261218170400_world.md) | [`sql/migrations/20261218170400_world.sql`](../../../../../sql/migrations/20261218170400_world.sql) | `npc_trainer` | 1 | keys: —; columns: — | 1 lineage entries; see migration report value lineage | not superseded | 4 dependency edges (dependency-sensitive) | [report](../by-migration/20261218170400_world.md) |

## Operation detail pages

All 1531 relevant effective operation record(s) are listed in execution order across 2 linked page(s) (nothing omitted):

- [Operation page 1](TRAINERS.operations-001.md)
- [Operation page 2](TRAINERS.operations-002.md)

## Category navigation

- [Creatures](CREATURES.md)
- [Spells](SPELLS.md)
- **Trainers** (this report)
- [Quests](QUESTS.md)
- [Items](ITEMS.md)
- [Loot](LOOT.md)
- [GameObjects](GAMEOBJECTS.md)
- [Spawns](SPAWNS.md)
- [Scripts](SCRIPTS.md)
- [Schema](SCHEMA.md)
- [Other](OTHER.md)
