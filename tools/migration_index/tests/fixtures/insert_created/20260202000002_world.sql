-- Synthetic test fixture migration 20260202000002 (world); not real content.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20260202000002');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20260202000002');
-- Add your query below.

-- SYNTHETIC FIXTURE: updates the inserted rows by primary key.
UPDATE `creature_custom` SET `level` = 15 WHERE `guid` = 501;
UPDATE `creature_custom` SET `level` = 16 WHERE `guid` = 502;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
