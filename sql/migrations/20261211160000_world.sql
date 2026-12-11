DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261211160000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261211160000');
-- Add your query below.


-- turtle-dump: on top
-- (A fix of Turtle's data that TortoiseWoW's world does not have: the dump
-- keeps Tortoise's rows, and a realm applies this migration after it.)
--
-- Rare items that drop from every kill: where TortoiseWoW's world rolls a
-- group of world drops through a reference with a small chance (0.01% for
-- the ten level 50 rares on a Stormpike Owl), TortoiseWoW's loot rebuild
-- (20260511053220_world.sql) put the items on the creature at their share
-- inside the group (10% each, 100% together) and lost the chance of the
-- roll itself. Each group below gets the chance of TortoiseWoW's base data
-- back, spread over its items: Spiked Stegodon, Scalding Broodling,
-- Plaguehound Runt, Stormpike Owl, Anubisath Warbringer, Alzzin's class
-- books, the world drops of Nefarian and the four Dragons of Nightmare, and
-- the one-of-two epics of Sanv Tas'dal, Kruul and the chess King.
-- TortoiseWoW issue #484; cause found by Michael Serajnik.
UPDATE `creature_loot_template` SET `ChanceOrQuestChance` = 0.0025 WHERE `entry` = 6503 AND `groupid` = 6 AND `mincountOrRef` > 0; -- Spiked Stegodon: 10 items, 0.025% together
UPDATE `creature_loot_template` SET `ChanceOrQuestChance` = 0.001 WHERE `entry` = 7048 AND `groupid` = 8 AND `mincountOrRef` > 0; -- Scalding Broodling: 10 items, 0.01% together
UPDATE `creature_loot_template` SET `ChanceOrQuestChance` = 0.001 WHERE `entry` = 8596 AND `groupid` = 11 AND `mincountOrRef` > 0; -- Plaguehound Runt: 10 items, 0.01% together
UPDATE `creature_loot_template` SET `ChanceOrQuestChance` = 0.2 WHERE `entry` = 11492 AND `groupid` = 6 AND `mincountOrRef` > 0; -- Alzzin the Wildshaper: 10 items, 2% together
UPDATE `creature_loot_template` SET `ChanceOrQuestChance` = 0.000657895 WHERE `entry` = 11583 AND `groupid` = 7 AND `mincountOrRef` > 0; -- Nefarian: 76 items, 0.05% together
UPDATE `creature_loot_template` SET `ChanceOrQuestChance` = 0.001 WHERE `entry` = 14283 AND `groupid` = 10 AND `mincountOrRef` > 0; -- Stormpike Owl: 10 items, 0.01% together
UPDATE `creature_loot_template` SET `ChanceOrQuestChance` = 0.0025 WHERE `entry` = 15751 AND `groupid` = 7 AND `mincountOrRef` > 0; -- Anubisath Warbringer: 10 items, 0.025% together
UPDATE `creature_loot_template` SET `ChanceOrQuestChance` = 12.5 WHERE `entry` = 59981 AND `groupid` = 5 AND `mincountOrRef` > 0; -- Sanv Tas'dal: 2 items, 25% together
UPDATE `creature_loot_template` SET `ChanceOrQuestChance` = 12.5 WHERE `entry` = 59991 AND `groupid` = 5 AND `mincountOrRef` > 0; -- Kruul: 2 items, 25% together
UPDATE `creature_loot_template` SET `ChanceOrQuestChance` = 0.005 WHERE `entry` = 2000146 AND `groupid` = 4 AND `mincountOrRef` > 0; -- Ysondre: 10 items, 0.05% together
UPDATE `creature_loot_template` SET `ChanceOrQuestChance` = 0.000657895 WHERE `entry` = 2000146 AND `groupid` = 9 AND `mincountOrRef` > 0; -- Ysondre: 76 items, 0.05% together
UPDATE `creature_loot_template` SET `ChanceOrQuestChance` = 0.005 WHERE `entry` = 2000147 AND `groupid` = 4 AND `mincountOrRef` > 0; -- Lethon: 10 items, 0.05% together
UPDATE `creature_loot_template` SET `ChanceOrQuestChance` = 0.000657895 WHERE `entry` = 2000147 AND `groupid` = 9 AND `mincountOrRef` > 0; -- Lethon: 76 items, 0.05% together
UPDATE `creature_loot_template` SET `ChanceOrQuestChance` = 0.005 WHERE `entry` = 2000148 AND `groupid` = 4 AND `mincountOrRef` > 0; -- Emeriss: 10 items, 0.05% together
UPDATE `creature_loot_template` SET `ChanceOrQuestChance` = 0.000657895 WHERE `entry` = 2000148 AND `groupid` = 9 AND `mincountOrRef` > 0; -- Emeriss: 76 items, 0.05% together
UPDATE `creature_loot_template` SET `ChanceOrQuestChance` = 0.005 WHERE `entry` = 2000149 AND `groupid` = 4 AND `mincountOrRef` > 0; -- Taerar: 10 items, 0.05% together
UPDATE `creature_loot_template` SET `ChanceOrQuestChance` = 0.000657895 WHERE `entry` = 2000149 AND `groupid` = 9 AND `mincountOrRef` > 0; -- Taerar: 76 items, 0.05% together
UPDATE `creature_loot_template` SET `ChanceOrQuestChance` = 12.5 WHERE `entry` = 2000205 AND `groupid` = 6 AND `mincountOrRef` > 0; -- King: 2 items, 25% together

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
