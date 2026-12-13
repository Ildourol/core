DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261213150848');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261213150848');
-- Add your query below.


-- turtle-dump: on top
-- (A fix of Turtle's data that TortoiseWoW's world does not have: the dump
-- keeps Tortoise's rows, and a realm applies this migration after it.)
--
-- Loot groups that TortoiseWoW's loot rebuild lost come back. The rebuild
-- (Tortoise 20f5340, 20260511053220_world.sql) lists some items twice in a
-- gameobject's or item's loot, once per group, and writes the rows with
-- REPLACE into tables keyed by (entry, item): the second row overwrites the
-- first, so whole groups disappear or keep only part of their chance.
-- Creature loot is keyed with the group and kept every row. VMaNGOS keys
-- these two tables like Tortoise, so the group joins both keys first, as in
-- creature_loot_template (the core loads every row either way). Lost were:
-- - the five gemstone clusters, whose guaranteed gem had 47.5 to 80 percent
--   (Rough, Coarse, Solid, Dense) and whose second gem chances were gone
--   (all five, Heavy included): a cluster could open empty;
-- - the four Gordok Tributes, Knot Thimblejack's Cache and the Earthen
--   Lieutenant's Trove, each missing a whole group of their loot;
-- - the two High Quality Ammo Crates, which kept one of their six groups
--   (half the crates opened empty), and the Autumny Leaf Pile.
-- The rows are the rebuild's own. Its entry 181366 (Four Horsemen Chest) is
-- not used here: the chest loots from 18036.
ALTER TABLE `gameobject_loot_template` DROP PRIMARY KEY, ADD PRIMARY KEY (`entry`, `item`, `groupid`);
ALTER TABLE `item_loot_template` DROP PRIMARY KEY, ADD PRIMARY KEY (`entry`, `item`, `groupid`, `patch_min`, `patch_max`);

-- gameobject_loot_template
-- 179501 Knot Thimblejack's Cache: 13 row(s)
-- 179564 Gordok Tribute: 10 row(s)
-- 300400 Gordok Tribute: 10 row(s)
-- 300401 Gordok Tribute: 9 row(s)
-- 300402 Gordok Tribute: 9 row(s)
-- 379550 Earthen Lieutenant's Trove: 9 row(s)
-- 2020091 High Quality Ammo Crate: 5 row(s)
-- 2020092 High Quality Ammo Crate: 5 row(s)
-- 2020169 Autumny Leaf Pile: 1 row(s)
DELETE FROM `gameobject_loot_template` WHERE (`entry` = 179501 AND `item` = 4304 AND `groupid` = 1) OR (`entry` = 179501 AND `item` = 4338 AND `groupid` = 1) OR (`entry` = 179501 AND `item` = 8150 AND `groupid` = 1) OR (`entry` = 179501 AND `item` = 8153 AND `groupid` = 1) OR (`entry` = 179501 AND `item` = 8154 AND `groupid` = 1) OR (`entry` = 179501 AND `item` = 8165 AND `groupid` = 1) OR (`entry` = 179501 AND `item` = 8170 AND `groupid` = 1) OR (`entry` = 179501 AND `item` = 14047 AND `groupid` = 1) OR (`entry` = 179501 AND `item` = 14256 AND `groupid` = 1) OR (`entry` = 179501 AND `item` = 15408 AND `groupid` = 1) OR (`entry` = 179501 AND `item` = 15412 AND `groupid` = 1) OR (`entry` = 179501 AND `item` = 15414 AND `groupid` = 1) OR (`entry` = 179501 AND `item` = 15416 AND `groupid` = 1) OR (`entry` = 179564 AND `item` = 18475 AND `groupid` = 1) OR (`entry` = 179564 AND `item` = 18476 AND `groupid` = 1) OR (`entry` = 179564 AND `item` = 18477 AND `groupid` = 1) OR (`entry` = 179564 AND `item` = 18478 AND `groupid` = 1) OR (`entry` = 179564 AND `item` = 18479 AND `groupid` = 1) OR (`entry` = 179564 AND `item` = 18480 AND `groupid` = 1) OR (`entry` = 179564 AND `item` = 18481 AND `groupid` = 1) OR (`entry` = 179564 AND `item` = 18482 AND `groupid` = 1) OR (`entry` = 179564 AND `item` = 18655 AND `groupid` = 1) OR (`entry` = 179564 AND `item` = 18655 AND `groupid` = 2) OR (`entry` = 300400 AND `item` = 18475 AND `groupid` = 1) OR (`entry` = 300400 AND `item` = 18476 AND `groupid` = 1) OR (`entry` = 300400 AND `item` = 18477 AND `groupid` = 1) OR (`entry` = 300400 AND `item` = 18478 AND `groupid` = 1) OR (`entry` = 300400 AND `item` = 18479 AND `groupid` = 1) OR (`entry` = 300400 AND `item` = 18480 AND `groupid` = 1) OR (`entry` = 300400 AND `item` = 18481 AND `groupid` = 1) OR (`entry` = 300400 AND `item` = 18482 AND `groupid` = 1) OR (`entry` = 300400 AND `item` = 18655 AND `groupid` = 1) OR (`entry` = 300400 AND `item` = 18655 AND `groupid` = 2) OR (`entry` = 300401 AND `item` = 18475 AND `groupid` = 1) OR (`entry` = 300401 AND `item` = 18476 AND `groupid` = 1) OR (`entry` = 300401 AND `item` = 18477 AND `groupid` = 1) OR (`entry` = 300401 AND `item` = 18478 AND `groupid` = 1) OR (`entry` = 300401 AND `item` = 18479 AND `groupid` = 1) OR (`entry` = 300401 AND `item` = 18480 AND `groupid` = 1) OR (`entry` = 300401 AND `item` = 18481 AND `groupid` = 1) OR (`entry` = 300401 AND `item` = 18482 AND `groupid` = 1) OR (`entry` = 300401 AND `item` = 18655 AND `groupid` = 1) OR (`entry` = 300402 AND `item` = 18475 AND `groupid` = 1) OR (`entry` = 300402 AND `item` = 18476 AND `groupid` = 1) OR (`entry` = 300402 AND `item` = 18477 AND `groupid` = 1) OR (`entry` = 300402 AND `item` = 18478 AND `groupid` = 1) OR (`entry` = 300402 AND `item` = 18479 AND `groupid` = 1) OR (`entry` = 300402 AND `item` = 18480 AND `groupid` = 1) OR (`entry` = 300402 AND `item` = 18481 AND `groupid` = 1) OR (`entry` = 300402 AND `item` = 18482 AND `groupid` = 1) OR (`entry` = 300402 AND `item` = 18655 AND `groupid` = 1) OR (`entry` = 379550 AND `item` = 55120 AND `groupid` = 1) OR (`entry` = 379550 AND `item` = 55121 AND `groupid` = 1) OR (`entry` = 379550 AND `item` = 55122 AND `groupid` = 1) OR (`entry` = 379550 AND `item` = 55123 AND `groupid` = 1) OR (`entry` = 379550 AND `item` = 55124 AND `groupid` = 1) OR (`entry` = 379550 AND `item` = 55125 AND `groupid` = 1) OR (`entry` = 379550 AND `item` = 55126 AND `groupid` = 1) OR (`entry` = 379550 AND `item` = 55487 AND `groupid` = 1) OR (`entry` = 379550 AND `item` = 55488 AND `groupid` = 1) OR (`entry` = 2020091 AND `item` = 13377 AND `groupid` = 1) OR (`entry` = 2020091 AND `item` = 13377 AND `groupid` = 2) OR (`entry` = 2020091 AND `item` = 13377 AND `groupid` = 3) OR (`entry` = 2020091 AND `item` = 13377 AND `groupid` = 4) OR (`entry` = 2020091 AND `item` = 13377 AND `groupid` = 5) OR (`entry` = 2020092 AND `item` = 12654 AND `groupid` = 1) OR (`entry` = 2020092 AND `item` = 12654 AND `groupid` = 2) OR (`entry` = 2020092 AND `item` = 12654 AND `groupid` = 3) OR (`entry` = 2020092 AND `item` = 12654 AND `groupid` = 4) OR (`entry` = 2020092 AND `item` = 12654 AND `groupid` = 5) OR (`entry` = 2020169 AND `item` = 41746 AND `groupid` = 1);
INSERT INTO `gameobject_loot_template` (`entry`, `item`, `ChanceOrQuestChance`, `groupid`, `mincountOrRef`, `maxcount`, `condition_id`) VALUES
(179501, 4304, 7.692, 1, 5, 10, 0),
(179501, 4338, 7.692, 1, 10, 15, 0),
(179501, 8150, 7.692, 1, 2, 6, 0),
(179501, 8153, 7.692, 1, 1, 4, 0),
(179501, 8154, 7.692, 1, 1, 6, 0),
(179501, 8165, 7.692, 1, 1, 5, 0),
(179501, 8170, 7.692, 1, 5, 16, 0),
(179501, 14047, 7.692, 1, 5, 17, 0),
(179501, 14256, 7.692, 1, 2, 4, 0),
(179501, 15408, 7.692, 1, 1, 4, 0),
(179501, 15412, 7.692, 1, 2, 4, 0),
(179501, 15414, 7.692, 1, 2, 8, 0),
(179501, 15416, 7.692, 1, 2, 4, 0),
(179564, 18475, 11.11, 1, 1, 1, 0),
(179564, 18476, 11.11, 1, 1, 1, 0),
(179564, 18477, 11.11, 1, 1, 1, 0),
(179564, 18478, 11.11, 1, 1, 1, 0),
(179564, 18479, 11.11, 1, 1, 1, 0),
(179564, 18480, 11.11, 1, 1, 1, 0),
(179564, 18481, 11.11, 1, 1, 1, 0),
(179564, 18482, 11.11, 1, 1, 1, 0),
(179564, 18655, 11.11, 1, 1, 1, 0),
(179564, 18655, 11.11, 2, 1, 1, 0),
(300400, 18475, 11.11, 1, 1, 1, 0),
(300400, 18476, 11.11, 1, 1, 1, 0),
(300400, 18477, 11.11, 1, 1, 1, 0),
(300400, 18478, 11.11, 1, 1, 1, 0),
(300400, 18479, 11.11, 1, 1, 1, 0),
(300400, 18480, 11.11, 1, 1, 1, 0),
(300400, 18481, 11.11, 1, 1, 1, 0),
(300400, 18482, 11.11, 1, 1, 1, 0),
(300400, 18655, 11.11, 1, 1, 1, 0),
(300400, 18655, 11.11, 2, 1, 1, 0),
(300401, 18475, 11.11, 1, 1, 1, 0),
(300401, 18476, 11.11, 1, 1, 1, 0),
(300401, 18477, 11.11, 1, 1, 1, 0),
(300401, 18478, 11.11, 1, 1, 1, 0),
(300401, 18479, 11.11, 1, 1, 1, 0),
(300401, 18480, 11.11, 1, 1, 1, 0),
(300401, 18481, 11.11, 1, 1, 1, 0),
(300401, 18482, 11.11, 1, 1, 1, 0),
(300401, 18655, 11.11, 1, 1, 1, 0),
(300402, 18475, 11.11, 1, 1, 1, 0),
(300402, 18476, 11.11, 1, 1, 1, 0),
(300402, 18477, 11.11, 1, 1, 1, 0),
(300402, 18478, 11.11, 1, 1, 1, 0),
(300402, 18479, 11.11, 1, 1, 1, 0),
(300402, 18480, 11.11, 1, 1, 1, 0),
(300402, 18481, 11.11, 1, 1, 1, 0),
(300402, 18482, 11.11, 1, 1, 1, 0),
(300402, 18655, 11.11, 1, 1, 1, 0),
(379550, 55120, 7.143, 1, 1, 1, 0),
(379550, 55121, 7.143, 1, 1, 1, 0),
(379550, 55122, 7.143, 1, 1, 1, 0),
(379550, 55123, 7.143, 1, 1, 1, 0),
(379550, 55124, 7.143, 1, 1, 1, 0),
(379550, 55125, 7.143, 1, 1, 1, 0),
(379550, 55126, 7.142, 1, 1, 1, 0),
(379550, 55487, 25, 1, 1, 1, 0),
(379550, 55488, 25, 1, 1, 1, 0),
(2020091, 13377, 100, 1, 200, 200, 0),
(2020091, 13377, 100, 2, 200, 200, 0),
(2020091, 13377, 100, 3, 200, 200, 0),
(2020091, 13377, 100, 4, 200, 200, 0),
(2020091, 13377, 50, 5, 200, 200, 0),
(2020092, 12654, 100, 1, 200, 200, 0),
(2020092, 12654, 100, 2, 200, 200, 0),
(2020092, 12654, 100, 3, 200, 200, 0),
(2020092, 12654, 100, 4, 200, 200, 0),
(2020092, 12654, 50, 5, 200, 200, 0),
(2020169, 41746, 25, 1, 3, 3, 0);

-- item_loot_template
-- 41320 Coarse Gemstone Cluster: 3 row(s)
-- 41344 Heavy Gemstone Cluster: 3 row(s)
-- 56019 Dense Gemstone Cluster: 5 row(s)
-- 56020 Solid Gemstone Cluster: 2 row(s)
-- 81032 Rough Gemstone Cluster: 4 row(s)
DELETE FROM `item_loot_template` WHERE (`entry` = 41320 AND `item` = 1206 AND `groupid` = 0) OR (`entry` = 41320 AND `item` = 1705 AND `groupid` = 0) OR (`entry` = 41320 AND `item` = 55249 AND `groupid` = 1) OR (`entry` = 41344 AND `item` = 1529 AND `groupid` = 0) OR (`entry` = 41344 AND `item` = 3864 AND `groupid` = 0) OR (`entry` = 41344 AND `item` = 7909 AND `groupid` = 0) OR (`entry` = 56019 AND `item` = 12361 AND `groupid` = 1) OR (`entry` = 56019 AND `item` = 12363 AND `groupid` = 1) OR (`entry` = 56019 AND `item` = 12364 AND `groupid` = 1) OR (`entry` = 56019 AND `item` = 12799 AND `groupid` = 1) OR (`entry` = 56019 AND `item` = 12800 AND `groupid` = 1) OR (`entry` = 56020 AND `item` = 7910 AND `groupid` = 0) OR (`entry` = 56020 AND `item` = 55251 AND `groupid` = 1) OR (`entry` = 81032 AND `item` = 774 AND `groupid` = 0) OR (`entry` = 81032 AND `item` = 818 AND `groupid` = 0) OR (`entry` = 81032 AND `item` = 1210 AND `groupid` = 0) OR (`entry` = 81032 AND `item` = 81094 AND `groupid` = 1);
INSERT INTO `item_loot_template` (`entry`, `item`, `ChanceOrQuestChance`, `groupid`, `mincountOrRef`, `maxcount`, `condition_id`) VALUES
(41320, 1206, 10, 0, 1, 1, 0),
(41320, 1705, 10, 0, 1, 1, 0),
(41320, 55249, 20, 1, 1, 1, 0),
(41344, 1529, 20, 0, 1, 1, 0),
(41344, 3864, 15, 0, 1, 1, 0),
(41344, 7909, 10, 0, 1, 1, 0),
(56019, 12361, 25, 1, 1, 1, 0),
(56019, 12363, 10, 1, 1, 1, 0),
(56019, 12364, 25, 1, 1, 1, 0),
(56019, 12799, 25, 1, 1, 1, 0),
(56019, 12800, 15, 1, 1, 1, 0),
(56020, 7910, 15, 0, 1, 1, 0),
(56020, 55251, 35, 1, 1, 1, 0),
(81032, 774, 5, 0, 1, 1, 0),
(81032, 818, 10, 0, 1, 1, 0),
(81032, 1210, 10, 0, 1, 1, 0),
(81032, 81094, 25, 1, 1, 1, 0);


-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
