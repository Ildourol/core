-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261226235500');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261226235500');
-- Add your query below.

-- PLAN-048: EventAI scripts 269401 and 404401 use TARGET_T_HOSTILE_RANDOM (4)
-- and already have data_flags | 8 (SF_GENERAL_ABORT_ON_FAILURE) from
-- 20240125044358. Add SF_GENERAL_SKIP_MISSING_TARGETS (16) so a
-- missing/out-of-range random target does not log FindScriptTargets errors,
-- while preserving the existing flags.
UPDATE `creature_ai_scripts` SET `data_flags` = `data_flags` | 16 WHERE `id` = 269401;
UPDATE `creature_ai_scripts` SET `data_flags` = `data_flags` | 16 WHERE `id` = 404401;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
