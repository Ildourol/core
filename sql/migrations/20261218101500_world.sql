DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261218101500');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261218101500');
-- Add your query below.


-- turtle-dump: on top
-- Recover disenchant_loot_template entries 50, 51, 52 (Naxxramas Tier 3
-- Desecrated token disenchanting introduced in Turtle WoW 1.17.2) and restore
-- disenchant_id on the 27 Desecrated class-4 items from herzeleid1337 5fb00e637
-- (TortoiseWoW issue #208 / C10 residual).
--
-- Source:
--   - Item mapping (50/51/52 -> 27 Desecrated tokens): herzeleid1337 5fb00e637
--   - Scrap yields: 2024-10-30 1.17.2 Final Itemization Changelog:
--       50 (Priest/Mage/Warlock): 7-15 Wartorn Cloth Scrap (22376)
--       51 (Warrior/Rogue): 5-10 Wartorn Leather Scrap (22373), 5-10 Wartorn Plate Scrap (22375)
--       52 (Paladin/Hunter/Shaman/Druid): 7-15 Wartorn Chain Scrap (22374), 1-5 Wartorn Leather Scrap (22373), 1-5 Wartorn Plate Scrap (22375)

INSERT IGNORE INTO `disenchant_loot_template` (`entry`, `item`, `ChanceOrQuestChance`, `groupid`, `mincountOrRef`, `maxcount`, `condition_id`) VALUES
    (50, 22376, 100, 0, 7, 15, 0),
    (51, 22373, 100, 0, 5, 10, 0),
    (51, 22375, 100, 0, 5, 10, 0),
    (52, 22374, 100, 0, 7, 15, 0),
    (52, 22373, 100, 0, 1, 5, 0),
    (52, 22375, 100, 0, 1, 5, 0);

UPDATE `item_template` SET `disenchant_id` = 50 WHERE `entry` IN (22351, 22366, 22367, 22368, 22369, 22370, 22371, 22372) AND `class` = 4;
UPDATE `item_template` SET `disenchant_id` = 51 WHERE `entry` IN (22349, 22352, 22353, 22354, 22355, 22356, 22357, 22358, 55581, 55582, 55583) AND `class` = 4;
UPDATE `item_template` SET `disenchant_id` = 52 WHERE `entry` IN (22350, 22359, 22360, 22361, 22362, 22363, 22364, 22365) AND `class` = 4;


-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
