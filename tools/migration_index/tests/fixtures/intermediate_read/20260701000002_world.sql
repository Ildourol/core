-- Synthetic test fixture migration 20260701000002 (world); not real content.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20260701000002');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20260701000002');
-- Add your query below.

-- SYNTHETIC FIXTURE: reads the value written by step 1 before step 3 overwrites it.
INSERT INTO `audit_log` (`entry`, `old_level`)
SELECT `entry`, `level` FROM `creature_template` WHERE `entry` = 7001;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
