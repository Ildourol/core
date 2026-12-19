-- Synthetic test fixture migration 20260601000003 (world); not real content.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20260601000003');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20260601000003');
-- Add your query below.

-- SYNTHETIC FIXTURE: assigns SQL NULL to a non-key column on an exact composite key.
UPDATE `creature_loot_template` SET `Chance` = NULL WHERE `entry` = 100 AND `item` = 201;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
