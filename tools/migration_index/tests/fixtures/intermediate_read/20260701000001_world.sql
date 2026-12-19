-- Synthetic test fixture migration 20260701000001 (world); not real content.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20260701000001');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20260701000001');
-- Add your query below.

-- SYNTHETIC FIXTURE: write value later apparently superseded, with an intervening read.
UPDATE `creature_template` SET `level` = 10 WHERE `entry` = 7001;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
