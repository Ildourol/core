-- Synthetic test fixture migration 20260101000003 (world); not real content.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20260101000003');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20260101000003');
-- Add your query below.

-- SYNTHETIC FIXTURE: golden correction chain step 3.
UPDATE `creature_template` SET `level` = 30 WHERE `entry` = 1001;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
