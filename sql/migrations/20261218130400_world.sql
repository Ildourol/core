-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261218130400') THEN

-- Restore Grizzie the Enforcer's missing Pummel, Shield Slam, and Concussion Blow lessons from Sorek.
INSERT INTO `npc_trainer` (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT 80104, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`, `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `npc_trainer` AS `source`
WHERE `source`.`entry` = 3354
  AND `source`.`spell` IN (6553, 23926, 23927, 23928, 51603, 51604, 51605)
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `target`
      WHERE `target`.`entry` = 80104 AND `target`.`spell` = `source`.`spell`
  );

-- Restore Mayten Boomrifle's missing Aimed Shot, Steady Shot, Carve, and Aspect lessons from Ormak Grimshot.
INSERT INTO `npc_trainer` (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT 80105, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`, `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `npc_trainer` AS `source`
WHERE `source`.`entry` = 3352
  AND `source`.`spell` IN (
      20931, 20932, 20933, 20934, 20935,
      47319, 47320, 47321, 47322, 47323,
      47296, 51502, 51503, 51504, 51505, 51506, 47338,
      52417, 52418
  )
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `target`
      WHERE `target`.`entry` = 80105 AND `target`.`spell` = `source`.`spell`
  );

-- Restore Amri Demondeal's missing Dark Harvest, Drain Soul, Mana Funnel, Soul Fire, and stone lessons from Grol'dar.
INSERT INTO `npc_trainer` (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT 80107, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`, `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `npc_trainer` AS `source`
WHERE `source`.`entry` = 3324
  AND `source`.`spell` IN (
      52553, 52554, 51688, 47328, 47301,
      1571, 18160, 51685, 51686,
      51693, 51696, 51699, 51702, 52753
  )
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `target`
      WHERE `target`.`entry` = 80107 AND `target`.`spell` = `source`.`spell`
  );

-- Restore Wizette Icewhistle's missing Arcane Rupture, Arcane Surge, and Icicles lessons from Pephredo.
INSERT INTO `npc_trainer` (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT 80108, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`, `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `npc_trainer` AS `source`
WHERE `source`.`entry` = 5882
  AND `source`.`spell` IN (
      51956, 51957, 51958, 51959, 51960,
      51940, 51939, 51938, 51937,
      52515, 45827, 45828
  )
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `target`
      WHERE `target`.`entry` = 80108 AND `target`.`spell` = `source`.`spell`
  );

INSERT INTO `migrations` (`id`) VALUES ('20261218130400');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
