-- Synthetic test fixture migration 20260401000002 (world); not real content.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20260401000002');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20260401000002');
-- Add your query below.

-- SYNTHETIC FIXTURE: arithmetic update depends on previous value.
UPDATE `creature_template` SET `level` = `level` + 5 WHERE `entry` = 4001;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
