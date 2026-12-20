-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261219200400') THEN

-- The other trainer lesson lists and flags are already present.
-- Fill only missing hunter lessons from Grif Wildheart and teach Mail to Mayten.
INSERT INTO `npc_trainer` (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT 80856, s.`spell`, s.`spellcost`, s.`reqskill`, s.`reqskillvalue`, s.`reqlevel`, s.`build_min`, s.`build_max`
FROM `npc_trainer` AS s
WHERE s.`entry` = 1231 AND s.`build_min` <= 5875 AND s.`build_max` >= 5875
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS n
      WHERE n.`entry` = 80856 AND n.`spell` = s.`spell` AND n.`build_min` <= 5875 AND n.`build_max` >= 5875
  );

INSERT INTO `npc_trainer` (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`, `build_min`, `build_max`)
SELECT 80105, s.`spell`, s.`spellcost`, s.`reqskill`, s.`reqskillvalue`, 40, s.`build_min`, s.`build_max`
FROM `npc_trainer` AS s
WHERE s.`entry` = 1231 AND s.`spell` = 8738 AND s.`build_min` <= 5875 AND s.`build_max` >= 5875
  AND NOT EXISTS (
      SELECT 1 FROM `npc_trainer` AS n
      WHERE n.`entry` = 80105 AND n.`spell` = s.`spell` AND n.`build_min` <= 5875 AND n.`build_max` >= 5875
  );

INSERT INTO `migrations` (`id`) VALUES ('20261219200400');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
