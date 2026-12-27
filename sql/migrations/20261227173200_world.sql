-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261227173200');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261227173200');
-- Add your query below.

-- PLAN-056 / PLAN-049: EventAI TARGET_T_HOSTILE_RANDOM (4) missing-in-range-target
-- log noise. Keep ABORT_ON_FAILURE (8), add SF_GENERAL_SKIP_MISSING_TARGETS (16).
UPDATE `creature_ai_scripts`
SET `data_flags` = `data_flags` | 16
WHERE `id` IN (193906, 533301, 468002);

-- PLAN-056 / PLAN-049: Guard Didier (16226) despawned at delay 2 by 1625415
-- before the delay-5 targeted emote.
UPDATE `creature_movement_scripts`
SET `data_flags` = `data_flags` | 16
WHERE `id` = 1625414
  AND `delay` = 5
  AND `priority` = 2
  AND `command` = 1
  AND `target_type` = 10;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
