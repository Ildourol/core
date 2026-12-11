DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261211150000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261211150000');
-- Add your query below.


-- turtle-dump: on top
-- (A fix of Turtle's data that TortoiseWoW's world does not have: the dump
-- keeps Tortoise's rows, and a realm applies this migration after it.)
--
-- Quests that cost reputation with a faction: TortoiseWoW's quest rebuild
-- (20260507165648_world.sql) wrote every reputation reward as a positive
-- number, so The Bloodsail Buccaneers gave 500 Bloodsail reputation and
-- Protecting the Weak 2000 with the Magram centaurs, instead of taking it.
-- The quests and slots below have the same faction and the same amount with
-- a minus sign in TortoiseWoW's base data.
-- TortoiseWoW issue #530; cause found by Michael Serajnik.
UPDATE `quest_template` SET `RewRepValue1` = -`RewRepValue1`
WHERE `RewRepValue1` > 0 AND `entry` IN (
    1367, 1368, 1382, 9266, 9267, 9268, 40184, 40259);
UPDATE `quest_template` SET `RewRepValue2` = -`RewRepValue2`
WHERE `RewRepValue2` > 0 AND `entry` IN (
    189, 201, 209, 210, 213, 348, 351, 485, 575, 576, 577, 578, 580, 587, 595, 597, 599, 600,
    601, 603, 604, 605, 606, 607, 608, 609, 610, 611, 613, 614, 617, 618, 621, 623, 627, 628,
    648, 662, 663, 664, 665, 666, 667, 668, 669, 670, 703, 705, 836, 1182, 1385, 2418, 2766,
    2767, 3601, 3721, 4981, 5534, 8249, 8551, 8552, 8554, 9272, 40198, 40222, 40223, 40224,
    40225, 40226, 40330, 40333, 40609, 40610, 40611, 40612, 40613, 40614, 40615, 40616, 40620,
    40621, 40622, 40623, 40624, 40625, 40626, 40627, 40628, 40629, 40633);
UPDATE `quest_template` SET `RewRepValue3` = -`RewRepValue3`
WHERE `RewRepValue3` > 0 AND `entry` IN (
    1180);

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
