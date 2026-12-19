-- Synthetic test fixture migration 20260501000002 (world); not real content.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20260501000002');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20260501000002');
-- Add your query below.

-- SYNTHETIC FIXTURE: delete record 601.
DELETE FROM `creature_custom` WHERE `guid` = 601;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
