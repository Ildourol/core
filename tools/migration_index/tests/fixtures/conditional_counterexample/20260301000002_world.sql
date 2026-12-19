-- Synthetic test fixture migration 20260301000002 (world); not real content.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20260301000002');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20260301000002');
-- Add your query below.

-- SYNTHETIC FIXTURE: later write only applies when level = 20; removing step 1 changes behavior.
UPDATE `creature_template` SET `level` = 25 WHERE `entry` = 3001 AND `level` = 20;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
