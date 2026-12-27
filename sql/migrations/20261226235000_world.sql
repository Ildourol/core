-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261226235000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261226235000');
-- Add your query below.

-- Rabid Shardtooth (744602): add SF_GENERAL_SKIP_MISSING_TARGETS (16) so a missing
-- random threat target does not log FindScriptTargets errors (same pattern as 20261216100000).
UPDATE `creature_ai_scripts` SET `data_flags` = `data_flags` | 16 WHERE `id` = 744602;

-- Dorius Stonetender (quest 3367, NPC 8284): remove the erroneous generic
-- `Start Waypoints` (command 60) quest-start row; Dorius is driven by the C++
-- npc_dorius_stonetender escort AI using script_waypoint, not by quest_start_scripts.
DELETE FROM `quest_start_scripts` WHERE `id` = 3367 AND `command` = 60;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
