-- Synthetic test fixture migration 20260601000002 (world); not real content.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20260601000002');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20260601000002');
-- Add your query below.

-- SYNTHETIC FIXTURE: exact composite key update on both key columns.
UPDATE `creature_loot_template` SET `Chance` = 100 WHERE `entry` = 100 AND `item` = 200;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
