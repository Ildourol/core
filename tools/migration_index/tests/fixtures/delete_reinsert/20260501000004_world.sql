-- Synthetic test fixture migration 20260501000004 (world); not real content.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20260501000004');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20260501000004');
-- Add your query below.

-- SYNTHETIC FIXTURE: INSERT ... ON DUPLICATE KEY UPDATE upserts record 602.
INSERT INTO `creature_custom` (`guid`, `id`, `level`) VALUES (602, 9102, 25)
ON DUPLICATE KEY UPDATE `level` = VALUES(`level`);

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
