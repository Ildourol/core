-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261218130500') THEN

-- Restore High Priest Raemoran's missing Improved Shadowform lesson from High Priestess Laurena.
INSERT INTO `npc_trainer` (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT 80243, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`, `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `npc_trainer` AS `source`
WHERE `source`.`entry` = 376
  AND `source`.`spell` = 47271
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `target`
      WHERE `target`.`entry` = 80243 AND `target`.`spell` = `source`.`spell`
  );

-- Restore Andalideth Suncaller's missing Holy Strike and Crusader Strike ranks from Lord Grayson Shadowbreaker.
INSERT INTO `npc_trainer` (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT 80244, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`, `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `npc_trainer` AS `source`
WHERE `source`.`entry` = 928
  AND `source`.`spell` IN (1889, 47315, 47316, 47317, 47318)
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `target`
      WHERE `target`.`entry` = 80244 AND `target`.`spell` = `source`.`spell`
  );

-- Restore Merisa Dawnbreaker's missing Arcane Rupture, Arcane Surge, and Icicles ranks from Maginor Dumas.
INSERT INTO `npc_trainer` (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT 80246, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`, `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `npc_trainer` AS `source`
WHERE `source`.`entry` = 331
  AND `source`.`spell` IN (
      51956, 51957, 51958, 51959, 51960,
      51940, 51939, 51938, 51937,
      52515, 45827, 45828
  )
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `target`
      WHERE `target`.`entry` = 80246 AND `target`.`spell` = `source`.`spell`
  );

-- Restore Loriel's missing Parry, Detection, Flourish, Deadly Throw, and Agitating Poison lessons from Osborne.
INSERT INTO `npc_trainer` (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT 80248, `source`.`spell`, `source`.`spellcost`, `source`.`reqskill`, `source`.`reqskillvalue`, `source`.`reqlevel`, `source`.`build_min`, `source`.`build_max`
FROM `npc_trainer` AS `source`
WHERE `source`.`entry` = 918
  AND `source`.`spell` IN (3128, 47297, 47298, 47274, 47312)
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS `target`
      WHERE `target`.`entry` = 80248 AND `target`.`spell` = `source`.`spell`
  );

INSERT INTO `migrations` (`id`) VALUES ('20261218130500');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
