DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261206225711');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261206225711');
-- Add your query below.

-- Suzi Test Object 1: unspawned test button whose linked trap (data3) points to
-- 148501, a spell focus, not a trap. Startup logged:
-- "Gameobject (Entry: 148500 GoType: 1) have data3=148501 but GO (Entry 148501) have not GAMEOBJECT_TYPE_TRAP (6) type."
UPDATE `gameobject_template` SET `data3`=0 WHERE `entry`=148500 AND `data3`=148501;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
