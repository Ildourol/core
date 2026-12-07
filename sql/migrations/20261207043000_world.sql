DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261207043000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261207043000');
-- Add your query below.


-- Player models of TortoiseWoW's Goblins (6894/6895, until now an NPC model
-- without gender) and High Elves (15476/15475). Bounding radius, reach and
-- genders as in TortoiseWoW; walk and run speed 1 as for the other player models.
REPLACE INTO `creature_display_info_addon` (`display_id`, `build`, `bounding_radius`, `combat_reach`, `speed_walk`, `speed_run`, `gender`, `display_id_other_gender`) VALUES
(6894, 0, 0.3, 1.3, 1, 1, 0, 6895),
(6895, 0, 0.3, 1.3, 1, 1, 1, 6894),
(15476, 0, 0.389, 1.5, 1, 1, 0, 15475),
(15475, 0, 0.306, 1.5, 1, 1, 1, 15476);


-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
