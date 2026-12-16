-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261216203500');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261216203500');
-- Add your query below.

UPDATE `creature_ai_scripts`
SET `data_flags` = `data_flags` | 16
WHERE `id` IN (876401, 105307, 292601, 181501, 181701, 177201, 274203) AND `command` = 15;

UPDATE `gameobject_template`
SET `faction` = 35
WHERE `entry` = 153204;

UPDATE `creature_template`
SET `npc_flags` = (`npc_flags` & ~4)
WHERE `entry` IN (60556, 92190, 60576, 92186, 62864, 91748, 50560);

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
