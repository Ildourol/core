DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261212194137');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261212194137');
-- Add your query below.

-- The realm broadcast (the only autobroadcast row) names the client, not
-- the old server.
UPDATE `mangos_string` SET `content_default` = 'This is an unofficial continuation of the 1.18.1 client' WHERE `entry` = 50009;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
