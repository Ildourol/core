-- Synthetic test fixture migration 20260202000001 (world); not real content.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20260202000001');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20260202000001');
-- Add your query below.

-- SYNTHETIC FIXTURE: inserts two rows later updated.
INSERT INTO `creature_custom` (`guid`, `id`, `level`) VALUES (501, 9001, 10), (502, 9002, 12);

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
