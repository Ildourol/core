-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261219010000') THEN

-- Restore the High Elf Refugee inside the Shadowforge Cage for quests 41906 and 80207.
-- Disable dynamic respawn scaling (spawn flag 0x100) to match the cage reset.
INSERT INTO `creature`
    (`id`, `map`, `position_x`, `position_y`, `position_z`, `orientation`,
     `spawntimesecsmin`, `spawntimesecsmax`, `wander_distance`, `movement_type`, `spawn_flags`)
SELECT 80209, 0, -5887.578125, -4132.510742, 388.694702, 0.246151,
       10, 10, 0, 0, 256
FROM `gameobject` AS cage
WHERE cage.`guid` = 4004593 AND cage.`id` = 3000203 AND cage.`map` = 0
  AND NOT EXISTS (
      SELECT 1 FROM `creature` AS refugee
      WHERE refugee.`id` = 80209 AND refugee.`map` = cage.`map`
        AND ABS(refugee.`position_x` - cage.`position_x`) < 2
        AND ABS(refugee.`position_y` - cage.`position_y`) < 2
        AND ABS(refugee.`position_z` - cage.`position_z`) < 2
  );

INSERT INTO `migrations` (`id`) VALUES ('20261219010000');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
