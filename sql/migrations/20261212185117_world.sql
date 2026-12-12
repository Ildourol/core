DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261212185117');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261212185117');
-- Add your query below.

-- Marlos Catos, Shell Co. Investment Expert: TortoiseWoW's Shellcoin
-- exchange (held back from the dump until the core had the script).
UPDATE `creature_template` SET `script_name` = 'npc_carlos_matos' WHERE `entry` = 51252;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
