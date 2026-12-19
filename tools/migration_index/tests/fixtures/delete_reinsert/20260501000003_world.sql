-- Synthetic test fixture migration 20260501000003 (world); not real content.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20260501000003');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20260501000003');
-- Add your query below.

-- SYNTHETIC FIXTURE: REPLACE re-creates record 601 with a new level.
REPLACE INTO `creature_custom` (`guid`, `id`, `level`) VALUES (601, 9101, 15);

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
