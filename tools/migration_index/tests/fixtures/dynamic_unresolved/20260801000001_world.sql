-- Synthetic test fixture migration 20260801000001 (world); not real content.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20260801000001');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20260801000001');
-- Add your query below.

-- SYNTHETIC FIXTURE: dynamic SQL through PREPARE/EXECUTE (target is unresolved statically).
SET @sql = IF((SELECT COUNT(*) FROM `creature_template` WHERE `entry` = 8001) > 0,
  'UPDATE `creature_template` SET `level` = 42 WHERE `entry` = 8001',
  'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
