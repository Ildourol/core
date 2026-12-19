-- Synthetic test fixture migration 20260601000001 (world); not real content.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20260601000001');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20260601000001');
-- Add your query below.

-- SYNTHETIC FIXTURE: composite primary key seed rows.
INSERT INTO `creature_loot_template` (`entry`, `item`, `Chance`) VALUES (100, 200, 1), (100, 201, 50);

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
