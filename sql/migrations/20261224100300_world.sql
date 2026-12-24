DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261224100300');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261224100300');
-- Add your query below.


-- turtle-dump: on top
-- Stockade jailbreak: TortoiseWoW's world holds every row of Warden
-- Thelwater's summon script and of the rioters' walk scripts twice, so 14
-- Defias rioters came instead of 7. They also stayed until something killed
-- them (despawn type 6). VMaNGOS's rows: 7 rioters, gone after 20 seconds out
-- of combat.
DELETE FROM `creature_ai_scripts` WHERE `id` = 171902;
INSERT INTO `creature_ai_scripts` (`id`, `delay`, `priority`, `command`, `datalong`, `datalong2`, `datalong3`, `datalong4`, `target_param1`, `target_param2`, `target_type`, `data_flags`, `dataint`, `dataint2`, `dataint3`, `dataint4`, `x`, `y`, `z`, `o`, `condition_id`, `comments`) VALUES
(171902,0,0,10,5043,20000,0,0,0,0,0,0,1,504301,-1,1,-8716.43,884.722,76.3504,3.84802,0,'jailbreak - summon middle lane 1'),
(171902,0,0,10,5043,20000,0,0,0,0,0,0,1,504301,-1,1,-8712.94,887.305,76.3511,3.84802,0,'jailbreak - summon middle lane 3'),
(171902,0,0,10,5043,20000,0,0,0,0,0,0,1,504302,-1,1,-8713.28,884.912,76.351,3.84802,0,'jailbreak - summon left lane 1'),
(171902,0,0,10,5043,20000,0,0,0,0,0,0,1,504303,-1,1,-8715.18,887.661,76.3511,3.84802,0,'jailbreak - summon right lane 1'),
(171902,0,0,10,5043,20000,0,0,0,0,0,0,1,504301,-1,1,-8714.18,886.399,76.3511,3.84802,0,'jailbreak - summon middle lane 2'),
(171902,0,0,10,5043,20000,0,0,0,0,0,0,1,504302,-1,1,-8711.87,885.939,76.3511,3.84802,0,'jailbreak - summon left lane 2'),
(171902,0,0,10,5043,20000,0,0,0,0,0,0,1,504303,-1,1,-8714.06,888.635,76.3511,3.84802,0,'jailbreak - summon right lane 2');
DELETE FROM `generic_scripts` WHERE `id` IN (504301, 504302, 504303);
INSERT INTO `generic_scripts` (`id`, `delay`, `priority`, `command`, `datalong`, `datalong2`, `datalong3`, `datalong4`, `target_param1`, `target_param2`, `target_type`, `data_flags`, `dataint`, `dataint2`, `dataint3`, `dataint4`, `x`, `y`, `z`, `o`, `condition_id`, `comments`) VALUES
(504302,0,0,60,3,0,0,0,0,0,0,0,0,504302,0,0,0,0,0,0,0,'jailbreak - left lane move'),
(504301,0,0,60,3,0,0,0,0,0,0,0,0,504301,0,0,0,0,0,0,0,'jailbreak - middle lane move'),
(504303,0,0,60,3,0,0,0,0,0,0,0,0,504303,0,0,0,0,0,0,0,'jailbreak - right lane move');


-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
