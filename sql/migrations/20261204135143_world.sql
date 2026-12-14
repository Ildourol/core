DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261204135143');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261204135143');
-- Add your query below.

-- VMaNGOS's Gnomeregan rework (the previous migration) names spawns that
-- Turtle's world holds under other guids, and a condition it lacks. Give
-- them VMaNGOS's guids and apply what the rework could not.

-- Kernobee's seven extra spots (pool 9002): Turtle's 1246212-1246218 are
-- VMaNGOS's 301711-301717, which the rework gives their lying stand state.
UPDATE `pool_creature` SET `guid` = `guid` - 1246212 + 301711 WHERE `guid` BETWEEN 1246212 AND 1246218 AND `pool_entry` = 9002;
UPDATE `creature` SET `guid` = `guid` - 1246212 + 301711 WHERE `guid` BETWEEN 1246212 AND 1246218 AND `id` = 7850 AND `map` = 90;

-- The Dark Iron Ambassador (pool 9001): Turtle's 590004 is VMaNGOS's 300376.
-- The rework moves him next to the Dark Iron Agent 30132 and gives both the
-- same path; Turtle's old path goes.
DELETE FROM `creature_movement` WHERE `id` = 590004;
UPDATE `pool_creature` SET `guid` = 300376 WHERE `guid` = 590004 AND `pool_entry` = 9001;
UPDATE `creature` SET `guid` = 300376 WHERE `guid` = 590004 AND `id` = 6228 AND `map` = 90;
UPDATE `creature` SET `position_x` = -670.911, `position_y` = 686.071, `position_z` = -326.812, `orientation` = 2.99763 WHERE `guid` = 300376 AND `id` = 6228;

-- Condition 239 (no player within 100 yards), from VMaNGOS's migration
-- 20230604191452, used by Emi Shortfuse's escort (condition 386).
INSERT INTO `conditions` (`condition_entry`, `type`, `value1`, `value2`, `value3`, `value4`, `flags`)
SELECT 239, 56, 0, 100, 0, 0, 1 FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM `conditions` WHERE `condition_entry` = 239);

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
