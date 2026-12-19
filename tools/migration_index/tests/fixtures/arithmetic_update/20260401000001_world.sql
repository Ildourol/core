-- Synthetic test fixture migration 20260401000001 (world); not real content.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20260401000001');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20260401000001');
-- Add your query below.

-- SYNTHETIC FIXTURE: base value before arithmetic update.
UPDATE `creature_template` SET `level` = 20 WHERE `entry` = 4001;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
