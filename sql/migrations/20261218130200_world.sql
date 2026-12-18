-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261218130200') THEN

-- Restore the two Ironband spawn rows left over from the stock world (#554, #579).

UPDATE `creature`
SET `id` = 1165, `id2` = 1167, `id3` = 1393, `id4` = 0, `id5` = 0,
    `position_x` = -5627.92, `position_y` = -3998.87, `position_z` = 324.25, `orientation` = 3.47977,
    `spawntimesecsmin` = 300, `spawntimesecsmax` = 300, `wander_distance` = 5,
    `health_percent` = 100, `mana_percent` = 100, `movement_type` = 1,
    `spawn_flags` = 256, `visibility_mod` = 0
WHERE `guid` = 8876 AND `map` = 0 AND `id` IN (1165, 1167, 1393) AND `id2` = 0;

UPDATE `creature`
SET `id` = 1165, `id2` = 1167, `id3` = 1393, `id4` = 0, `id5` = 0,
    `position_x` = -5651.99, `position_y` = -3996.89, `position_z` = 325.447, `orientation` = 5.92764,
    `spawntimesecsmin` = 300, `spawntimesecsmax` = 300, `wander_distance` = 5,
    `health_percent` = 100, `mana_percent` = 100, `movement_type` = 1,
    `spawn_flags` = 256, `visibility_mod` = 0
WHERE `guid` = 8990 AND `map` = 0 AND `id` IN (1165, 1167, 1393) AND `id2` = 0;

INSERT INTO `migrations` (`id`) VALUES ('20261218130200');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
