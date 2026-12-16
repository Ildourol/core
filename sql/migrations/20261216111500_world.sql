-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261216111500');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261216111500');
-- Add your query below.

-- Quest 6641 (Vorsha the Lasher): Muglash (entry 12717, guid 33115) uses the C++ npc_muglash
-- (npc_escortAI) script with script_waypoint (30 points), not creature_movement / creature_movement_template.
-- Clear the leftover VMaNGOS quest_template.StartScript=6641 so quest_start_scripts (command 20,
-- WAYPOINT_MOTION_TYPE) does not fire alongside npc_muglash and log a missing waypoint path error.
UPDATE `quest_template` SET `StartScript` = 0 WHERE `entry` = 6641 AND `StartScript` = 6641;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
