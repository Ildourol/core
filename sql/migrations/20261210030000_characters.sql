DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261210030000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261210030000');
-- Add your query below.


-- TortoiseWoW's transmogrification: the replica an item shows, the replicas
-- (item templates with another item's look, numbered above every item
-- entry) and the looks each character collected, as Tortoise stores them.
ALTER TABLE `item_instance`
  ADD COLUMN `transmogrify_id` int(10) unsigned NOT NULL DEFAULT 0 AFTER `generated_loot`;

CREATE TABLE IF NOT EXISTS `item_transmogs` (
  `ID` int(10) unsigned NOT NULL COMMENT 'replica item entry',
  `ItemID` int(10) unsigned NOT NULL COMMENT 'the item it stands for',
  `DisplayID` int(10) unsigned NOT NULL,
  `SourceID` int(11) NOT NULL COMMENT 'the item whose look it shows',
  PRIMARY KEY (`ID`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8 ROW_FORMAT=DYNAMIC;

CREATE TABLE IF NOT EXISTS `character_transmogs` (
  `guid` int(10) unsigned NOT NULL DEFAULT 0,
  `itemId` int(10) unsigned NOT NULL DEFAULT 0,
  PRIMARY KEY (`guid`, `itemId`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8 ROW_FORMAT=DYNAMIC;


-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
