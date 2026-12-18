-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261218130900') THEN

-- Replace Stormwind City Guard 79857's patrol with the shorter out-and-back route.
DELETE FROM `creature_movement` WHERE `id` = 79857;

INSERT INTO `creature_movement`
    (`id`, `point`, `position_x`, `position_y`, `position_z`, `orientation`, `waittime`, `wander_distance`, `script_id`)
VALUES
    (79857, 1, -8965.934570, 520.117126, 96.595566, 3.798769, 0, 0, 0),
    (79857, 2, -9015.732422, 480.470978, 96.703506, 3.810550, 0, 0, 0),
    (79857, 3, -9035.777344, 465.644043, 93.474350, 3.767353, 0, 0, 0),
    (79857, 4, -9015.732422, 480.470978, 96.703506, 0.668957, 0, 0, 0);

INSERT INTO `migrations` (`id`) VALUES ('20261218130900');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
