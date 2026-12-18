-- turtle-dump: on top
-- Issue #688: add Frosty to five verified capital-city locations for Winter Veil (event 2).
-- Darnassus and Undercity/Tirisfal remain held until their floor heights are confirmed.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261218170200') THEN

INSERT INTO `creature`
    (`guid`, `id`, `id2`, `id3`, `id4`, `id5`, `map`,
     `position_x`, `position_y`, `position_z`, `orientation`,
     `spawntimesecsmin`, `spawntimesecsmax`, `wander_distance`,
     `health_percent`, `mana_percent`, `movement_type`, `spawn_flags`,
     `visibility_mod`)
SELECT 4000083, 50661, 0, 0, 0, 0, 0,
       4461.26, -2900.80, 10.706, 0.0, 180, 180, 0, 100, 100, 0, 0, 0
FROM DUAL
WHERE EXISTS (SELECT 1 FROM `creature_template` WHERE `entry` = 50661)
  AND NOT EXISTS (SELECT 1 FROM `creature` WHERE `guid` = 4000083)
  AND NOT EXISTS (SELECT 1 FROM `creature` WHERE `id` = 50661 AND `map` = 0
      AND ABS(`position_x` - 4461.26) < 1 AND ABS(`position_y` + 2900.80) < 1);

INSERT INTO `creature`
    (`guid`, `id`, `id2`, `id3`, `id4`, `id5`, `map`,
     `position_x`, `position_y`, `position_z`, `orientation`,
     `spawntimesecsmin`, `spawntimesecsmax`, `wander_distance`,
     `health_percent`, `mana_percent`, `movement_type`, `spawn_flags`,
     `visibility_mod`)
SELECT 4000084, 50661, 0, 0, 0, 0, 0,
       -4895.24, -963.80, 501.447, 0.0, 180, 180, 0, 100, 100, 0, 0, 0
FROM DUAL
WHERE EXISTS (SELECT 1 FROM `creature_template` WHERE `entry` = 50661)
  AND NOT EXISTS (SELECT 1 FROM `creature` WHERE `guid` = 4000084)
  AND NOT EXISTS (SELECT 1 FROM `creature` WHERE `id` = 50661 AND `map` = 0
      AND ABS(`position_x` + 4895.24) < 1 AND ABS(`position_y` + 963.80) < 1);

INSERT INTO `creature`
    (`guid`, `id`, `id2`, `id3`, `id4`, `id5`, `map`,
     `position_x`, `position_y`, `position_z`, `orientation`,
     `spawntimesecsmin`, `spawntimesecsmax`, `wander_distance`,
     `health_percent`, `mana_percent`, `movement_type`, `spawn_flags`,
     `visibility_mod`)
SELECT 4000085, 50661, 0, 0, 0, 0, 0,
       -8641.84, 759.30, 97.288, 0.0, 180, 180, 0, 100, 100, 0, 0, 0
FROM DUAL
WHERE EXISTS (SELECT 1 FROM `creature_template` WHERE `entry` = 50661)
  AND NOT EXISTS (SELECT 1 FROM `creature` WHERE `guid` = 4000085)
  AND NOT EXISTS (SELECT 1 FROM `creature` WHERE `id` = 50661 AND `map` = 0
      AND ABS(`position_x` + 8641.84) < 1 AND ABS(`position_y` - 759.30) < 1);

INSERT INTO `creature`
    (`guid`, `id`, `id2`, `id3`, `id4`, `id5`, `map`,
     `position_x`, `position_y`, `position_z`, `orientation`,
     `spawntimesecsmin`, `spawntimesecsmax`, `wander_distance`,
     `health_percent`, `mana_percent`, `movement_type`, `spawn_flags`,
     `visibility_mod`)
SELECT 4000086, 50661, 0, 0, 0, 0, 1,
       -1257.83, 63.26, 127.37, 0.0, 180, 180, 0, 100, 100, 0, 0, 0
FROM DUAL
WHERE EXISTS (SELECT 1 FROM `creature_template` WHERE `entry` = 50661)
  AND NOT EXISTS (SELECT 1 FROM `creature` WHERE `guid` = 4000086)
  AND NOT EXISTS (SELECT 1 FROM `creature` WHERE `id` = 50661 AND `map` = 1
      AND ABS(`position_x` + 1257.83) < 1 AND ABS(`position_y` - 63.26) < 1);

INSERT INTO `creature`
    (`guid`, `id`, `id2`, `id3`, `id4`, `id5`, `map`,
     `position_x`, `position_y`, `position_z`, `orientation`,
     `spawntimesecsmin`, `spawntimesecsmax`, `wander_distance`,
     `health_percent`, `mana_percent`, `movement_type`, `spawn_flags`,
     `visibility_mod`)
SELECT 4000087, 50661, 0, 0, 0, 0, 1,
       1601.41, -4452.88, 7.756, 0.0, 180, 180, 0, 100, 100, 0, 0, 0
FROM DUAL
WHERE EXISTS (SELECT 1 FROM `creature_template` WHERE `entry` = 50661)
  AND NOT EXISTS (SELECT 1 FROM `creature` WHERE `guid` = 4000087)
  AND NOT EXISTS (SELECT 1 FROM `creature` WHERE `id` = 50661 AND `map` = 1
      AND ABS(`position_x` - 1601.41) < 1 AND ABS(`position_y` + 4452.88) < 1);

INSERT INTO `game_event_creature` (`guid`, `event`)
SELECT s.`guid`, 2
FROM (
    SELECT 4000083 AS `guid`
    UNION ALL SELECT 4000084
    UNION ALL SELECT 4000085
    UNION ALL SELECT 4000086
    UNION ALL SELECT 4000087
) AS s
WHERE EXISTS (SELECT 1 FROM `game_event` WHERE `entry` = 2)
  AND EXISTS (SELECT 1 FROM `creature` c WHERE c.`guid` = s.`guid` AND c.`id` = 50661)
  AND NOT EXISTS (SELECT 1 FROM `game_event_creature` e WHERE e.`guid` = s.`guid` AND e.`event` = 2);

INSERT INTO `migrations` (`id`) VALUES ('20261218170200');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
