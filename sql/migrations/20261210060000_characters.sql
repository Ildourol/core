DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261210060000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261210060000');
-- Add your query below.


-- TortoiseWoW's guild bank, as Tortoise stores it (all tables InnoDB here,
-- since the bank saves in transactions). isInferno separates the bank of a
-- guild's Inferno (HC60) characters.
CREATE TABLE IF NOT EXISTS `guild_bank` (
  `guildid` int(10) unsigned NOT NULL,
  `guid` int(11) NOT NULL,
  `isInferno` tinyint(3) unsigned NOT NULL DEFAULT 0,
  `tab` int(10) unsigned NOT NULL DEFAULT 0,
  `slot` tinyint(3) unsigned NOT NULL,
  `item_template` int(10) unsigned NOT NULL,
  `creatorGuid` int(10) unsigned NOT NULL DEFAULT 0,
  `giftCreatorGuid` int(10) unsigned NOT NULL DEFAULT 0,
  `count` int(10) unsigned NOT NULL DEFAULT 0,
  `duration` int(11) NOT NULL DEFAULT 0,
  `charges` tinytext DEFAULT NULL,
  `flags` mediumint(8) unsigned NOT NULL DEFAULT 0,
  `enchantments` text NOT NULL,
  `randomPropertyId` smallint(6) NOT NULL DEFAULT 0,
  `transmogrifyId` int(10) unsigned NOT NULL DEFAULT 0,
  `durability` smallint(5) unsigned NOT NULL DEFAULT 0,
  `text` int(10) unsigned NOT NULL DEFAULT 0,
  `generated_loot` tinyint(4) DEFAULT 0,
  UNIQUE KEY `guildidandguidandinferno` (`guildid`, `guid`, `isInferno`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8 ROW_FORMAT=DYNAMIC;

CREATE TABLE IF NOT EXISTS `guild_bank_log` (
  `log_id` int(11) NOT NULL AUTO_INCREMENT,
  `isInferno` tinyint(3) unsigned NOT NULL DEFAULT 0,
  `guildid` int(11) NOT NULL,
  `player` int(11) NOT NULL,
  `action` int(11) NOT NULL,
  `tab` int(11) NOT NULL DEFAULT 1,
  `item` int(11) NOT NULL,
  `randomPropertyId` int(11) NOT NULL DEFAULT 0,
  `enchant` int(11) NOT NULL DEFAULT 0,
  `count` int(11) NOT NULL,
  `stamp` bigint(20) NOT NULL,
  PRIMARY KEY (`log_id`),
  KEY `stamp` (`stamp`, `isInferno`),
  KEY `guildid` (`guildid`, `isInferno`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8 ROW_FORMAT=DYNAMIC;

CREATE TABLE IF NOT EXISTS `guild_bank_money` (
  `guildid` int(11) NOT NULL,
  `isInferno` tinyint(3) unsigned NOT NULL DEFAULT 0,
  `money` int(11) NOT NULL DEFAULT 0,
  PRIMARY KEY (`guildid`, `isInferno`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8 ROW_FORMAT=DYNAMIC;

CREATE TABLE IF NOT EXISTS `guild_bank_tabs` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `guildid` int(11) NOT NULL,
  `isInferno` tinyint(3) unsigned NOT NULL DEFAULT 0,
  `tabs` int(11) NOT NULL DEFAULT 0,
  `name1` varchar(64) NOT NULL DEFAULT 'Tab1',
  `name2` varchar(64) NOT NULL DEFAULT 'Tab2',
  `name3` varchar(64) NOT NULL DEFAULT 'Tab3',
  `name4` varchar(64) NOT NULL DEFAULT 'Tab4',
  `name5` varchar(64) NOT NULL DEFAULT 'Tab5',
  `icon1` varchar(128) NOT NULL DEFAULT 'inv_misc_bag_08',
  `icon2` varchar(128) NOT NULL DEFAULT 'inv_misc_bag_05',
  `icon3` varchar(128) NOT NULL DEFAULT 'inv_misc_bag_03',
  `icon4` varchar(128) NOT NULL DEFAULT 'inv_misc_bag_06',
  `icon5` varchar(128) NOT NULL DEFAULT 'inv_misc_bag_02',
  `withdrawal1` int(11) NOT NULL DEFAULT 0,
  `withdrawal2` int(11) NOT NULL DEFAULT 0,
  `withdrawal3` int(11) NOT NULL DEFAULT 0,
  `withdrawal4` int(11) NOT NULL DEFAULT 0,
  `withdrawal5` int(11) NOT NULL DEFAULT 0,
  `minrank1` int(11) NOT NULL DEFAULT 0,
  `minrank2` int(11) NOT NULL DEFAULT 0,
  `minrank3` int(11) NOT NULL DEFAULT 0,
  `minrank4` int(11) NOT NULL DEFAULT 0,
  `minrank5` int(11) NOT NULL DEFAULT 0,
  PRIMARY KEY (`id`),
  KEY `guildid` (`guildid`, `isInferno`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8 ROW_FORMAT=DYNAMIC;


-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
