-- Synthetic test fixture migration 20260601000004 (world); not real content.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20260601000004');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20260601000004');
-- Add your query below.

-- SYNTHETIC FIXTURE: NULL predicate is a predicate (not proven exact key); no-PK table update is not invented as a key.
UPDATE `creature_loot_template` SET `Chance` = 5 WHERE `entry` = 100 AND `item` IS NULL;
UPDATE `no_pk_table` SET `note` = 'touched' WHERE `entry` = 1;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
