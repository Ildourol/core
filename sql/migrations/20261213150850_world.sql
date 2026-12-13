DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261213150850');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261213150850');
-- Add your query below.


-- turtle-dump: on top
-- (A fix of Turtle's data that TortoiseWoW's world does not have: the dump
-- keeps Tortoise's rows, and a realm applies this migration after it.)
--
-- Five zones of the 1.18.1 client have no fishing loot and no fishing skill
-- level in TortoiseWoW's world: every catch there came up empty, and every
-- cast logged that the area is not defined. Until Turtle's own tables are
-- known, each zone fishes like a vanilla zone of the same level (by the
-- levels of its quests), without that zone's quest items:
-- - Balor (quests 27-35), Northwind (28-34) and the Grim Reaches (30-44):
--   Arathi Highlands, skill 130;
-- - Gilneas (38-60, mostly the low 40s): Feralas, skill 205, without the
--   Feralas Ahi;
-- - Moonwhisper Coast (52-60): Winterspring, skill 330.
-- The subzones fall back to their zone's rows.
DELETE FROM `fishing_loot_template` WHERE `entry` IN (5561, 5581, 5602, 5179, 5642);
INSERT INTO `fishing_loot_template` (`entry`, `item`, `ChanceOrQuestChance`, `groupid`, `mincountOrRef`, `maxcount`, `condition_id`, `patch_min`, `patch_max`)
SELECT `z`.`entry`, `f`.`item`, `f`.`ChanceOrQuestChance`, `f`.`groupid`, `f`.`mincountOrRef`, `f`.`maxcount`, `f`.`condition_id`, `f`.`patch_min`, `f`.`patch_max`
FROM `fishing_loot_template` `f`
JOIN (SELECT 5561 AS `entry`, 45 AS `donor` UNION ALL SELECT 5581, 45 UNION ALL SELECT 5602, 45
      UNION ALL SELECT 5179, 357 UNION ALL SELECT 5642, 618) `z` ON `z`.`donor` = `f`.`entry`
WHERE `f`.`ChanceOrQuestChance` >= 0;
DELETE FROM `skill_fishing_base_level` WHERE `entry` IN (5561, 5581, 5602, 5179, 5642);
INSERT INTO `skill_fishing_base_level` (`entry`, `skill`) VALUES
(5561, 130), (5581, 130), (5602, 130), (5179, 205), (5642, 330);

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
