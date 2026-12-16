DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261216141831');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261216141831');
-- Add your query below.


-- turtle-dump: on top
-- (A fix of Turtle's data that TortoiseWoW's world does not have: the dump
-- keeps Tortoise's rows, and a realm applies this migration after it.)
--
-- Moonwhisper Coast fished like Winterspring, a lake. It is the coast north
-- of Azshara, and Turtle spawned Azshara's kinds of fishing pools along it
-- (Oily Blackmouth, Firefin Snapper, Stonescale Eel, wreckage), so the zone
-- now fishes like Azshara's sea, as UpsetLobster's realm does. The skill
-- level stays 330. Shimmerstar Lake, the zone's inland lake, keeps the
-- Winterspring fish as a subzone of its own.
DELETE FROM `fishing_loot_template` WHERE `entry` = 5650;
INSERT INTO `fishing_loot_template` (`entry`, `item`, `ChanceOrQuestChance`, `groupid`, `mincountOrRef`, `maxcount`, `condition_id`, `patch_min`, `patch_max`)
SELECT 5650, `item`, `ChanceOrQuestChance`, `groupid`, `mincountOrRef`, `maxcount`, `condition_id`, `patch_min`, `patch_max`
FROM `fishing_loot_template` WHERE `entry` = 618 AND `ChanceOrQuestChance` >= 0;
DELETE FROM `skill_fishing_base_level` WHERE `entry` = 5650;
INSERT INTO `skill_fishing_base_level` (`entry`, `skill`) VALUES (5650, 330);

DELETE FROM `fishing_loot_template` WHERE `entry` = 5642;
INSERT INTO `fishing_loot_template` (`entry`, `item`, `ChanceOrQuestChance`, `groupid`, `mincountOrRef`, `maxcount`, `condition_id`, `patch_min`, `patch_max`)
SELECT 5642, `item`, `ChanceOrQuestChance`, `groupid`, `mincountOrRef`, `maxcount`, `condition_id`, `patch_min`, `patch_max`
FROM `fishing_loot_template` WHERE `entry` = 16 AND `ChanceOrQuestChance` >= 0;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
