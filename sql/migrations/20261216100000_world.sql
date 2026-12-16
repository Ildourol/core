-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261216100000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261216100000');
-- Add your query below.

-- Diseased Grizzly (181601): Infected Wound (3427) uses TARGET_T_HOSTILE_RANDOM (4) with melee range;
-- add SF_GENERAL_SKIP_MISSING_TARGETS (16) so missing/out-of-range targets don't log FindScriptTargets errors
-- while preserving SF_GENERAL_ABORT_ON_FAILURE (8) for EFLAG_CHECK_RESULT retry.
UPDATE `creature_ai_scripts` SET `data_flags` = `data_flags` | 16 WHERE `id` = 181601;

-- Cursed Mage (852401): Tainted Mind (16567) is a self-centered AoE cast on EVENT_T_DEATH (6);
-- TARGET_T_HOSTILE (1) calls GetVictim() which can be null on death. Match other on-death AoE scripts
-- by using TARGET_T_PROVIDED_TARGET (0) + SF_GENERAL_TARGET_SELF (4).
UPDATE `creature_ai_scripts` SET `target_type` = 0, `data_flags` = 4 WHERE `id` = 852401 AND `command` = 15 AND `datalong` = 16567;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
