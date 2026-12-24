-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261224100100') THEN

-- VMaNGOS's Gnomeregan rework (20261204135142) hides the three Red Rockets
-- behind Grubbis until he dies and lets Emi Shortfuse's script respawn them
-- by guid: 283, 284 and 285, where VMaNGOS's migration 20230709080758 put
-- them. Turtle's world never got those rockets and still has three Small
-- Thorium Veins under these guids (as VMaNGOS had before), so the rework
-- switched the veins off and Emi's script respawned ore.
-- A realm without Turtle's veins there changes nothing.

-- The veins (Western Plaguelands, Tanaris, Burning Steppes; pools 5151-5153)
-- move to free guids and spawn again.
UPDATE `pool_gameobject` SET `guid` = `guid` + 7003000 WHERE `guid` IN (283, 284, 285) AND `description` = 'Small Thorium Vein'
    AND EXISTS (SELECT 1 FROM `gameobject` WHERE `gameobject`.`guid` = `pool_gameobject`.`guid` AND `gameobject`.`id` = 324);
UPDATE `gameobject` SET `guid` = `guid` + 7003000, `spawntimesecsmin` = 2700, `spawntimesecsmax` = 2700 WHERE `guid` IN (283, 284, 285) AND `id` = 324;

-- The rockets, VMaNGOS's rows with the spawn time the rework gives them.
INSERT IGNORE INTO `gameobject` (`guid`, `id`, `map`, `position_x`, `position_y`, `position_z`, `orientation`, `rotation0`, `rotation1`, `rotation2`, `rotation3`, `spawntimesecsmin`, `spawntimesecsmax`, `animprogress`, `state`, `spawn_flags`, `visibility_mod`, `patch_min`, `patch_max`) VALUES
(283, 103820, 90, -511.898, -139.356, -152.478, 3.9619, 0, 0, -0.91706, 0.39875, -604800, -604800, 100, 1, 0, 0, 0, 10),
(284, 103820, 90, -511.33, -139.962, -152.476, 0.750491, 0, 0, 0.366501, 0.930418, -604800, -604800, 100, 1, 0, 0, 0, 10),
(285, 103820, 90, -510.675, -139.437, -152.617, 3.33359, 0, 0, -0.995396, 0.0958512, -604800, -604800, 100, 1, 0, 0, 0, 10);

INSERT INTO `migrations` (`id`) VALUES ('20261224100100');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
