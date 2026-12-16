-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261216171500');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261216171500');
-- Add your query below.

-- 1. Blackroot Shaman (6278902), Lunarclaw Elder (6280701), Fallen One Seer (6293002):
-- EVENT_T_FRIENDLY_HP (event_type = 14) already passes the injured ally as pActionInvoker;
-- use TARGET_T_PROVIDED_TARGET (0) instead of TARGET_T_FRIENDLY_INJURED (17).
UPDATE `creature_ai_scripts`
SET `target_type` = 0, `target_param1` = 0, `target_param2` = 0
WHERE `id` IN (6278902, 6280701, 6293002) AND `target_type` = 17;

-- 2. Fallenroot Rogue (Entry 4789): Remove invalid SetData(4, 2) script 478903
-- (spawned only on Kalimdor map 1, unused in instance_blackfathom_deeps; keep 478901/478902).
DELETE FROM `creature_ai_events` WHERE `id` = 478903 AND `creature_id` = 4789;
DELETE FROM `creature_ai_scripts` WHERE `id` = 478903;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
