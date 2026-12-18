-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261218131000') THEN

-- Replace Stormwind City Guard 79859's patrol with the shorter out-and-back route.
DELETE FROM `creature_movement` WHERE `id` = 79859;

INSERT INTO `creature_movement`
    (`id`, `point`, `position_x`, `position_y`, `position_z`, `orientation`, `waittime`, `wander_distance`, `script_id`)
VALUES
    (79859, 1, -8959.505859, 508.584625, 96.595482, 3.816032, 0, 0, 0),
    (79859, 2, -9006.979492, 470.579254, 96.711380, 3.812105, 0, 0, 0),
    (79859, 3, -9027.375977, 454.402679, 93.413696, 3.812105, 0, 0, 0),
    (79859, 4, -9006.979492, 470.579254, 96.711380, 0.670512, 0, 0, 0);

INSERT INTO `migrations` (`id`) VALUES ('20261218131000');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
