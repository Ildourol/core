-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261219010400') THEN

-- Restore the missing Alah'Thalas weaponsmith Taeldras Seastrider (62097).
-- The other 14 Alah'Thalas vendors already have spawns from 20261212230900_world.sql.
INSERT INTO `creature`
    (`id`, `map`, `position_x`, `position_y`, `position_z`, `orientation`,
     `spawntimesecsmin`, `spawntimesecsmax`, `wander_distance`, `movement_type`)
SELECT 62097, 0, 4251.360352, -2791.475342, 6.671968, 2.620772,
       120, 120, 0, 0
FROM DUAL
WHERE NOT EXISTS (
    SELECT 1 FROM `creature` AS existing
    WHERE existing.`id` = 62097 AND existing.`map` = 0
      AND ABS(existing.`position_x` - 4251.360352) < 1
      AND ABS(existing.`position_y` - -2791.475342) < 1
      AND ABS(existing.`position_z` - 6.671968) < 1
);

INSERT INTO `migrations` (`id`) VALUES ('20261219010400');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
