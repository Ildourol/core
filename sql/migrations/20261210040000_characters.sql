DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261210040000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261210040000');
-- Add your query below.


-- TortoiseWoW's PvP currency: spendable honor (with the weekly amount and the
-- day the honor week began) and conquest points, as Tortoise stores them.
CREATE TABLE IF NOT EXISTS `character_pvp_currency` (
  `guid` int(10) unsigned NOT NULL DEFAULT 0,
  `honor` int(10) unsigned NOT NULL DEFAULT 0,
  `conquest` int(10) unsigned NOT NULL DEFAULT 0,
  `weekly_honor` int(10) unsigned NOT NULL DEFAULT 0,
  `week_begin_day` int(10) unsigned NOT NULL DEFAULT 0,
  PRIMARY KEY (`guid`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8 ROW_FORMAT=DYNAMIC;

-- Items players destroyed, which the item restore NPC sells back for 30 days.
CREATE TABLE IF NOT EXISTS `character_destroyed_items` (
  `player_guid` int(10) unsigned NOT NULL,
  `item_entry` mediumint(8) unsigned NOT NULL,
  `stack_count` mediumint(8) unsigned NOT NULL,
  `time` bigint(20) unsigned NOT NULL,
  KEY `player_guid` (`player_guid`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8 ROW_FORMAT=DYNAMIC;


-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
