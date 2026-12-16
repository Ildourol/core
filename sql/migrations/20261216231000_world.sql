-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261216231000') THEN

-- Seer Wiserunner should evaluate Rite of Vision only for a player in sight.
-- CONDITION_AND evaluates CONDITION_IS_PLAYER (85) before CONDITION_QUESTTAKEN (772).
INSERT INTO `conditions` (`condition_entry`, `type`, `value1`, `value2`, `value3`, `value4`, `flags`)
SELECT 298402, -1, 85, 772, 0, 0, 0
WHERE NOT EXISTS (SELECT 1 FROM `conditions` WHERE `condition_entry` = 298402);

UPDATE `creature_ai_events` e
JOIN `conditions` c ON c.`condition_entry` = 298402
   AND c.`type` = -1 AND c.`value1` = 85 AND c.`value2` = 772
   AND c.`value3` = 0 AND c.`value4` = 0 AND c.`flags` = 0
SET e.`condition_id` = 298402
WHERE e.`id` = 298402 AND e.`creature_id` = 2984 AND e.`event_type` = 10
  AND e.`condition_id` = 772 AND e.`action1_script` = 298402;

-- Match the donor data without changing either rune's trap spell or radius.
UPDATE `gameobject_template`
SET `faction` = 35
WHERE `type` = 6 AND `faction` = 0
  AND ((`entry` = 176164 AND `data3` = 17159)
    OR (`entry` = 176165 AND `data3` = 17160));

-- These direct EventAI casts may have no eligible hostile unit. Suppress that
-- expected log while keeping the existing abort flag, event timing and target selection.
UPDATE `creature_ai_scripts`
SET `data_flags` = `data_flags` | 16
WHERE `id` IN (402001, 404101, 404201, 434601, 435601, 524902, 528801, 876601)
  AND `command` = 15 AND `target_type` = 4 AND `delay` = 0 AND `data_flags` = 8;

INSERT INTO `migrations` (`id`) VALUES ('20261216231000');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
