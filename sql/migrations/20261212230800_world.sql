DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261212230800');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261212230800');
-- Add your query below.


-- turtle-dump: on top
-- (A fix of Turtle's data that TortoiseWoW's world does not have: the dump
-- keeps Tortoise's rows, and a realm applies this migration after it.)
--
-- With the collision of every model the client draws, four spawns stand
-- where a player cannot reach them: inside a model, under a floor, or on a
-- patch of ground that the model encloses, so they cannot leave it either.
-- Each one moves onto the surface a player sees next to its old spot, where
-- the server finds paths to the ground around it.

-- Vile Fin Tidehunter, Valgan's Field, Silverpine Forest: from the small
-- patch inside `Losttreehuts03.m2` to the ground beside the hut.
UPDATE `creature`
SET `position_x` = 895.6,
    `position_y` = 1087.0,
    `position_z` = 33.55
WHERE `guid` = 19054
AND `id` = 1768;

-- Goldpelt Grizzly, Northwind: from the pocket that the trunk of
-- `Redridgetreecanopy03.m2` encloses to open ground north of the tree. Its
-- random movement stays on the ground it can reach, outside the trunk.
UPDATE `creature`
SET `position_x` = -7227.0,
    `position_y` = 411.5,
    `position_z` = 105.76
WHERE `guid` = 2585806
AND `id` = 62124;

-- Rat, Sherwood Quarry, Northwind: from 2.6 yards under the floor of
-- `Prisonhq.wmo` up onto that floor, about two yards into the room.
UPDATE `creature`
SET `position_x` = -6553.1,
    `position_y` = -319.6,
    `position_z` = 228.77
WHERE `guid` = 2589166
AND `id` = 4075;

-- Fallen One Raider, Moro'gai Village, Moonwhisper Coast: from under the
-- deck of `Zangarwalkway03.m2` up onto the deck. The other raider beside it
-- already stands on the ground next to the deck.
UPDATE `creature`
SET `position_x` = 6611.5,
    `position_y` = -6265.7,
    `position_z` = 27.11
WHERE `guid` = 2902644
AND `id` = 63082;

-- Three spawns stand on or inside a model that a player sees as scenery: on a
-- platform that no walk leads down from, inside a cage, or inside a table.
-- Each one moves onto the ground next to its old spot.

-- Murloc Forager, Stone Cairn Lake, Elwynn Forest: from the platform of a
-- stilt hut, which it cannot leave, to the ground beside the hut.
UPDATE `creature`
SET `position_x` = -9242.68,
    `position_y` = -1190.24,
    `position_z` = 67.55,
    `orientation` = 1.22
WHERE `guid` = 81279
AND `id` = 46;

-- Bristleback Shaman, Brambleblade Ravine, Mulgore: from inside a cage, where
-- it and a player have no line of sight to each other, to the floor of its
-- tent outside the cage.
UPDATE `creature`
SET `position_x` = -2940.11,
    `position_y` = -1346.69,
    `position_z` = 87.34,
    `orientation` = 1.06
WHERE `guid` = 24918
AND `id` = 2953;

-- Bristleback Shaman, Brambleblade Ravine, Mulgore: from inside a table to the
-- floor of its tent beside the table.
UPDATE `creature`
SET `position_x` = -2910.35,
    `position_y` = -1339.90,
    `position_z` = 87.34,
    `orientation` = 2.70
WHERE `guid` = 24919
AND `id` = 2953;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
