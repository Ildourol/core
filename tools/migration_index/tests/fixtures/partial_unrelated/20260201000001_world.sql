-- Synthetic test fixture migration 20260201000001 (world); not real content.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20260201000001');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20260201000001');
-- Add your query below.

-- SYNTHETIC FIXTURE: one superseded level write plus unrelated health/loot fixes.
UPDATE `creature_template` SET `level` = 20 WHERE `entry` = 1002;
UPDATE `creature_template` SET `health` = 4321 WHERE `entry` = 1002;
UPDATE `creature_loot_template` SET `Chance` = 75 WHERE `entry` = 1002 AND `item` = 2001;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
