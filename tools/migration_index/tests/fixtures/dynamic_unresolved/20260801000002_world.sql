-- Synthetic test fixture migration 20260801000002 (world); not real content.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20260801000002');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20260801000002');
-- Add your query below.

-- SYNTHETIC FIXTURE: session variable assigned then used symbolically.
SET @fixture_level = 20;
UPDATE `creature_template` SET `level` = @fixture_level WHERE `entry` = 8002;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
