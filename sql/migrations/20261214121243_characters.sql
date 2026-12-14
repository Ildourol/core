DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261214121243');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261214121243');
-- Add your query below.

-- TortoiseWoW's guild houses: where the Guild House teleport takes a guild's
-- members (.guild house on|off).
CREATE TABLE IF NOT EXISTS `guild_house` (
  `guild_id` int(11) unsigned NOT NULL DEFAULT '0' COMMENT 'guild.guild_id',
  `map_id` smallint(5) unsigned NOT NULL DEFAULT '0',
  `position_x` float NOT NULL DEFAULT '0',
  `position_y` float NOT NULL DEFAULT '0',
  `position_z` float NOT NULL DEFAULT '0',
  `orientation` float NOT NULL DEFAULT '0',
  PRIMARY KEY (`guild_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8 ROW_FORMAT=DYNAMIC COMMENT='Guild houses';

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
