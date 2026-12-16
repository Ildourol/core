-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261216165000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261216165000');
-- Add your query below.

-- 1. Myizz Luckycatch (Entry 2834, GUID 580): Fishing Trainer only; remove leftover UNIT_NPC_FLAG_VENDOR (4) -> 17.
UPDATE `creature_template`
SET `npc_flags` = (`npc_flags` & ~4)
WHERE `entry` = 2834;

-- 2. Gizzix Grimegurgle (Entry 80933, GUID 2561501): Questgiver only; remove erroneous UNIT_NPC_FLAG_VENDOR (4) -> 3.
UPDATE `creature_template`
SET `npc_flags` = (`npc_flags` & ~4)
WHERE `entry` = 80933;

-- 3. Grexx <Weapons> (Entry 62571, GUID 2590183): Populate missing 19-weapon vendor list (matching Shoma 3361).
REPLACE INTO `npc_vendor` (`entry`, `slot`, `item`, `maxcount`, `incrtime`, `itemflags`, `condition_id`) VALUES
(62571, 1, 851, 0, 0, 0, 0),
(62571, 2, 922, 0, 0, 0, 0),
(62571, 3, 923, 0, 0, 0, 0),
(62571, 4, 1198, 0, 0, 0, 0),
(62571, 5, 2024, 0, 0, 0, 0),
(62571, 6, 2027, 0, 0, 0, 0),
(62571, 7, 2207, 0, 0, 0, 0),
(62571, 8, 2208, 0, 0, 0, 0),
(62571, 9, 2209, 0, 0, 0, 0),
(62571, 10, 2520, 0, 0, 0, 0),
(62571, 11, 2526, 0, 0, 0, 0),
(62571, 12, 2528, 0, 0, 0, 0),
(62571, 13, 2534, 0, 0, 0, 0),
(62571, 14, 15903, 0, 0, 0, 0),
(62571, 15, 15904, 0, 0, 0, 0),
(62571, 16, 15905, 0, 0, 0, 0),
(62571, 17, 15906, 0, 0, 0, 0),
(62571, 18, 15907, 0, 0, 0, 0),
(62571, 19, 15909, 0, 0, 0, 0);

-- 4. Dorius Stonetender (Entry 8284, GUID 6823): Stationary until Quest 3367 (npc_dorius_stonetender / script_waypoint).
UPDATE `creature`
SET `movement_type` = 0, `wander_distance` = 0
WHERE `guid` = 6823 AND `id` = 8284;

-- 5. Quest 6641 (Vorsha the Lasher): Remove orphaned VMaNGOS EventAI scripts after StartScript=0 (20261216111500_world.sql).
DELETE FROM `quest_start_scripts` WHERE `id` = 6641;
DELETE FROM `generic_scripts` WHERE `id` = 66410;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
