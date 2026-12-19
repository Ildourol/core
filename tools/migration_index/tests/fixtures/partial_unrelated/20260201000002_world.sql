-- Synthetic test fixture migration 20260201000002 (world); not real content.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20260201000002');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20260201000002');
-- Add your query below.

-- SYNTHETIC FIXTURE: later level correction; must not remove unrelated fixes.
UPDATE `creature_template` SET `level` = 25 WHERE `entry` = 1002;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
