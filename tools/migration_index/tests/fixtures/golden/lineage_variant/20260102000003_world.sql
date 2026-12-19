-- Synthetic test fixture migration 20260102000003 (world); not real content.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20260102000003') THEN

-- SYNTHETIC FIXTURE: lineage variant step 3.
UPDATE `creature_template` SET `level` = 4800 WHERE `entry` = 1001;

INSERT INTO `migrations` (`id`) VALUES ('20260102000003');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
