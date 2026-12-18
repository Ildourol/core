-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261218130600') THEN

-- Restore the audited gaps in full class trainer catalogs using the listed reference trainers.

-- Restore missing Pummel, Shield Slam, and Concussion Blow lessons at regional warrior trainers.
INSERT INTO `npc_trainer` (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT `trainer`.`entry`, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`, `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `creature_template` AS `trainer`
CROSS JOIN `npc_trainer` AS `source`
WHERE `trainer`.`entry` IN (913, 1229, 3063)
  AND `trainer`.`trainer_type` = 0
  AND `trainer`.`trainer_class` = 1
  AND (`trainer`.`npc_flags` & 16) <> 0
  AND `source`.`entry` = 914
  AND `source`.`spell` IN (6553, 23926, 23927, 23928, 51603, 51604, 51605)
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `existing`
      WHERE `existing`.`entry` = `trainer`.`entry` AND `existing`.`spell` = `source`.`spell`
  );

-- Restore missing Holy Strike, Crusader Strike, Consecration, and other paladin lessons.
INSERT INTO `npc_trainer` (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT `trainer`.`entry`, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`, `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `creature_template` AS `trainer`
CROSS JOIN `npc_trainer` AS `source`
WHERE `trainer`.`entry` IN (927, 1232)
  AND `trainer`.`trainer_type` = 0
  AND `trainer`.`trainer_class` = 2
  AND (`trainer`.`npc_flags` & 16) <> 0
  AND `source`.`entry` = 928
  AND `source`.`spell` IN (
      1889, 1890, 1891, 2496, 5571, 10334, 10335, 20952,
      20953, 20954, 20958, 20960, 26574, 47315, 47316, 47317,
      47318, 47327, 51303, 51563, 51564, 51567, 51568, 51744,
      51753, 51754, 51788
  )
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `existing`
      WHERE `existing`.`entry` = `trainer`.`entry` AND `existing`.`spell` = `source`.`spell`
  );

-- Restore missing aspects, Steady Shot, Aimed Shot, and Carve ranks at hunter trainers.
INSERT INTO `npc_trainer` (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT `trainer`.`entry`, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`, `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `creature_template` AS `trainer`
CROSS JOIN `npc_trainer` AS `source`
WHERE `trainer`.`entry` IN (1231, 3065, 60483, 60484, 61624, 80855)
  AND `trainer`.`trainer_type` = 0
  AND `trainer`.`trainer_class` = 3
  AND (`trainer`.`npc_flags` & 16) <> 0
  AND `source`.`entry` = 5115
  AND `source`.`spell` IN (
      20931, 20932, 20933, 20934, 20935, 47296, 47319, 47320,
      47321, 47322, 47323, 47338, 51502, 51503, 51504, 51505,
      51506, 52417, 52418
  )
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `existing`
      WHERE `existing`.`entry` = `trainer`.`entry` AND `existing`.`spell` = `source`.`spell`
  );

-- Restore missing rogue abilities and ranks at regional trainers.
INSERT INTO `npc_trainer` (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT `trainer`.`entry`, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`, `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `creature_template` AS `trainer`
CROSS JOIN `npc_trainer` AS `source`
WHERE `trainer`.`entry` IN (917, 1234, 2130, 3170)
  AND `trainer`.`trainer_type` = 0
  AND `trainer`.`trainer_class` = 4
  AND (`trainer`.`npc_flags` & 16) <> 0
  AND `source`.`entry` = 918
  AND `source`.`spell` IN (
      340, 8648, 8651, 8652, 8678, 14306, 45879, 45883,
      47274, 47297, 47298, 47312, 51925, 51926, 52718, 52719,
      52721
  )
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `existing`
      WHERE `existing`.`entry` = `trainer`.`entry` AND `existing`.`spell` = `source`.`spell`
  );

-- Restore missing general priest lessons at Priestess Josetta.
INSERT INTO `npc_trainer` (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT `trainer`.`entry`, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`, `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `creature_template` AS `trainer`
CROSS JOIN `npc_trainer` AS `source`
WHERE `trainer`.`entry` = 377
  AND `trainer`.`trainer_type` = 0
  AND `trainer`.`trainer_class` = 5
  AND (`trainer`.`npc_flags` & 16) <> 0
  AND `source`.`entry` = 376
  AND `source`.`spell` IN (
      6386, 14820, 19337, 27843, 27845, 47271, 47285, 47324,
      47326, 51494, 51495, 57700, 57703, 57706
  )
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `existing`
      WHERE `existing`.`entry` = `trainer`.`entry` AND `existing`.`spell` = `source`.`spell`
  );

-- Restore missing general priest lessons at Maxan Anvol.
INSERT INTO `npc_trainer` (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT `trainer`.`entry`, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`, `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `creature_template` AS `trainer`
CROSS JOIN `npc_trainer` AS `source`
WHERE `trainer`.`entry` = 1226
  AND `trainer`.`trainer_type` = 0
  AND `trainer`.`trainer_class` = 5
  AND (`trainer`.`npc_flags` & 16) <> 0
  AND `source`.`entry` = 5141
  AND `source`.`spell` IN (
      6386, 14820, 19337, 27843, 27845, 47271, 47285, 47324,
      47326, 51494, 51495, 57700, 57703, 57706
  )
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `existing`
      WHERE `existing`.`entry` = `trainer`.`entry` AND `existing`.`spell` = `source`.`spell`
  );

-- Restore Shackle Undead, rank 3, at the Horde priest trainers missing it.
INSERT INTO `npc_trainer` (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT `trainer`.`entry`, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`, `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `creature_template` AS `trainer`
CROSS JOIN `npc_trainer` AS `source`
WHERE `trainer`.`entry` IN (2129, 3044, 3045, 3046, 3706, 6014, 6018, 63097, 63098)
  AND `trainer`.`trainer_type` = 0
  AND `trainer`.`trainer_class` = 5
  AND (`trainer`.`npc_flags` & 16) <> 0
  AND `source`.`entry` = 376
  AND `source`.`spell` = 10956
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `existing`
      WHERE `existing`.`entry` = `trainer`.`entry` AND `existing`.`spell` = `source`.`spell`
  );

-- Restore Abolish Disease and Improved Shadowform at Zayus.
INSERT INTO `npc_trainer` (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT `trainer`.`entry`, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`, `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `creature_template` AS `trainer`
CROSS JOIN `npc_trainer` AS `source`
WHERE `trainer`.`entry` = 5994
  AND `trainer`.`trainer_type` = 0
  AND `trainer`.`trainer_class` = 5
  AND (`trainer`.`npc_flags` & 16) <> 0
  AND `source`.`entry` = 376
  AND `source`.`spell` IN (1269, 47271)
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `existing`
      WHERE `existing`.`entry` = `trainer`.`entry` AND `existing`.`spell` = `source`.`spell`
  );

-- Restore missing shaman abilities and ranks at Narm Skychaser.
INSERT INTO `npc_trainer` (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT `trainer`.`entry`, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`, `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `creature_template` AS `trainer`
CROSS JOIN `npc_trainer` AS `source`
WHERE `trainer`.`entry` = 3066
  AND `trainer`.`trainer_type` = 0
  AND `trainer`.`trainer_class` = 7
  AND (`trainer`.`npc_flags` & 16) <> 0
  AND `source`.`entry` = 986
  AND `source`.`spell` IN (
      36922, 36923, 36924, 36925, 36926, 47266, 47267, 47268,
      47340, 48310, 48311, 51366, 51527, 51528, 51537, 51538,
      51539, 51540, 52423, 52424
  )
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `existing`
      WHERE `existing`.`entry` = `trainer`.`entry` AND `existing`.`spell` = `source`.`spell`
  );

-- Restore missing shaman abilities and ranks at Swart.
INSERT INTO `npc_trainer` (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT `trainer`.`entry`, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`, `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `creature_template` AS `trainer`
CROSS JOIN `npc_trainer` AS `source`
WHERE `trainer`.`entry` = 3173
  AND `trainer`.`trainer_type` = 0
  AND `trainer`.`trainer_class` = 7
  AND (`trainer`.`npc_flags` & 16) <> 0
  AND `source`.`entry` = 986
  AND `source`.`spell` IN (
      36922, 36923, 36924, 36925, 36926, 47266, 47267, 47340,
      48310, 48311, 51366, 51527, 51528, 51537, 51538, 51539,
      51540, 52423, 52424
  )
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `existing`
      WHERE `existing`.`entry` = `trainer`.`entry` AND `existing`.`spell` = `source`.`spell`
  );

-- Restore missing Arcane Rupture, Arcane Surge, and Icicles ranks at mage trainers.
INSERT INTO `npc_trainer` (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT `trainer`.`entry`, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`, `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `creature_template` AS `trainer`
CROSS JOIN `npc_trainer` AS `source`
WHERE `trainer`.`entry` IN (328, 1228, 2128, 5880, 80402, 80831)
  AND `trainer`.`trainer_type` = 0
  AND `trainer`.`trainer_class` = 8
  AND (`trainer`.`npc_flags` & 16) <> 0
  AND `source`.`entry` = 5144
  AND `source`.`spell` IN (
      45827, 45828, 51937, 51938, 51939, 51940, 51956, 51957,
      51958, 51959, 51960, 52515
  )
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `existing`
      WHERE `existing`.`entry` = `trainer`.`entry` AND `existing`.`spell` = `source`.`spell`
  );

-- Restore Slow Fall and Mage Armor, rank 3, at Maginor Dumas.
INSERT INTO `npc_trainer` (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT `trainer`.`entry`, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`, `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `creature_template` AS `trainer`
CROSS JOIN `npc_trainer` AS `source`
WHERE `trainer`.`entry` = 331
  AND `trainer`.`trainer_type` = 0
  AND `trainer`.`trainer_class` = 8
  AND (`trainer`.`npc_flags` & 16) <> 0
  AND `source`.`entry` = 5144
  AND `source`.`spell` IN (6493, 22785)
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `existing`
      WHERE `existing`.`entry` = `trainer`.`entry` AND `existing`.`spell` = `source`.`spell`
  );

-- Restore missing warlock abilities and ranks at Maximillian Crowe and Dakikon.
INSERT INTO `npc_trainer` (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT `trainer`.`entry`, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`, `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `creature_template` AS `trainer`
CROSS JOIN `npc_trainer` AS `source`
WHERE `trainer`.`entry` IN (906, 61632)
  AND `trainer`.`trainer_type` = 0
  AND `trainer`.`trainer_class` = 9
  AND (`trainer`.`npc_flags` & 16) <> 0
  AND `source`.`entry` = 461
  AND `source`.`spell` IN (
      1571, 18160, 47301, 47328, 51685, 51686, 51688, 51693,
      51696, 51699, 51702, 52553, 52554, 52753
  )
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `existing`
      WHERE `existing`.`entry` = `trainer`.`entry` AND `existing`.`spell` = `source`.`spell`
  );

-- Restore missing warlock abilities and ranks at Rupert Boch and Gimrizz Shadowcog.
INSERT INTO `npc_trainer` (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT `trainer`.`entry`, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`, `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `creature_template` AS `trainer`
CROSS JOIN `npc_trainer` AS `source`
WHERE `trainer`.`entry` IN (2127, 5612)
  AND `trainer`.`trainer_type` = 0
  AND `trainer`.`trainer_class` = 9
  AND (`trainer`.`npc_flags` & 16) <> 0
  AND `source`.`entry` = 461
  AND `source`.`spell` IN (
      1571, 18160, 51685, 51686, 51688, 51693, 51696, 51699,
      51702, 52553, 52554, 52753
  )
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `existing`
      WHERE `existing`.`entry` = `trainer`.`entry` AND `existing`.`spell` = `source`.`spell`
  );

-- Restore missing druid abilities and ranks at Gennia Runetotem.
INSERT INTO `npc_trainer` (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT `trainer`.`entry`, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`, `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `creature_template` AS `trainer`
CROSS JOIN `npc_trainer` AS `source`
WHERE `trainer`.`entry` = 3064
  AND `trainer`.`trainer_type` = 0
  AND `trainer`.`trainer_class` = 11
  AND (`trainer`.`npc_flags` & 16) <> 0
  AND `source`.`entry` = 3033
  AND `source`.`spell` IN (
      24978, 24979, 24980, 24981, 47313, 47325, 47380, 51418,
      51453, 51454, 51455, 51457, 51587
  )
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `existing`
      WHERE `existing`.`entry` = `trainer`.`entry` AND `existing`.`spell` = `source`.`spell`
  );

-- Audit gap rows confirmed by the Turtle DW archive and source-trainer lists:
-- Searing Shot rank 2/3/4 missing at Priestess Josetta (377) and Maxan Anvol (1226),
-- and Shackle Undead rank 3 missing at Pargan Starstrider (63099).
INSERT INTO `npc_trainer`
    (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT 377, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`,
       `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `npc_trainer` AS `source`
WHERE `source`.`entry` = 376
  AND `source`.`spell` IN (52641, 52643, 52645)
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `target`
      WHERE `target`.`entry` = 377 AND `target`.`spell` = `source`.`spell`
  );

INSERT INTO `npc_trainer`
    (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT 1226, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`,
       `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `npc_trainer` AS `source`
WHERE `source`.`entry` = 5141
  AND `source`.`spell` IN (52641, 52643, 52645)
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `target`
      WHERE `target`.`entry` = 1226 AND `target`.`spell` = `source`.`spell`
  );

INSERT INTO `npc_trainer`
    (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT 63099, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`,
       `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `npc_trainer` AS `source`
WHERE `source`.`entry` = 376
  AND `source`.`spell` = 10956
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `target`
      WHERE `target`.`entry` = 63099 AND `target`.`spell` = `source`.`spell`
  );

INSERT INTO `migrations` (`id`) VALUES ('20261218130600');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
