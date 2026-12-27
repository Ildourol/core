-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261227212000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261227212000');
-- Add your query below.

-- EventAI TARGET_T_HOSTILE_RANDOM (4) missing-in-range-target log noise
-- (Scarlet Smith - Cast Knockdown, event_type 9, 0..5 yd).
-- Keep ABORT_ON_FAILURE (8), add SF_GENERAL_SKIP_MISSING_TARGETS (16).
UPDATE `creature_ai_scripts`
SET `data_flags` = `data_flags` | 16
WHERE `id` = 188502;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
