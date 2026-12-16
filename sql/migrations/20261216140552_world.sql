DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261216140552');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261216140552');
-- Add your query below.


-- turtle-dump: on top
-- (A fix of Turtle's data that TortoiseWoW's world does not have: the dump
-- keeps Tortoise's rows, and a realm applies this migration after it.)
--
-- Six more zones have no fishing skill level in TortoiseWoW's world, so any
-- skill caught something on every cast there, and every cast logged that the
-- area is not defined. The levels are the ones UpsetLobster read from the
-- 1.18.1 database pages ("Fishing skill required"):
-- - Blackrock Mountain, Gillijim's Isle and Lapidis Isle: 205;
-- - Tel'Abim, The Great Sea and North Sea: 330.
DELETE FROM `skill_fishing_base_level` WHERE `entry` IN (25, 408, 409, 5121, 214, 5027);
INSERT INTO `skill_fishing_base_level` (`entry`, `skill`) VALUES
(25, 205), (408, 205), (409, 205), (5121, 330), (214, 330), (5027, 330);

-- The Great Sea and North Sea have no fishing loot either. Until Turtle's
-- own tables are known, both fish like Azshara's sea.
DELETE FROM `fishing_loot_template` WHERE `entry` IN (214, 5027);
INSERT INTO `fishing_loot_template` (`entry`, `item`, `ChanceOrQuestChance`, `groupid`, `mincountOrRef`, `maxcount`, `condition_id`, `patch_min`, `patch_max`)
SELECT `z`.`entry`, `f`.`item`, `f`.`ChanceOrQuestChance`, `f`.`groupid`, `f`.`mincountOrRef`, `f`.`maxcount`, `f`.`condition_id`, `f`.`patch_min`, `f`.`patch_max`
FROM `fishing_loot_template` `f`
JOIN (SELECT 214 AS `entry` UNION ALL SELECT 5027) `z`
WHERE `f`.`entry` = 16 AND `f`.`ChanceOrQuestChance` >= 0;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
