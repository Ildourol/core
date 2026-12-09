DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261210010000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261210010000');
-- Add your query below.


-- TortoiseWoW's hardcore mode: HardcoreStatus (Player.h) and the death count,
-- as Tortoise stores them, and Turtle's customFlags (CustomPlayerFlags).
ALTER TABLE `characters`
  ADD COLUMN `mortality_status` tinyint(3) unsigned NOT NULL DEFAULT 0 AFTER `ignore_titles`,
  ADD COLUMN `total_deaths` int(10) unsigned NOT NULL DEFAULT 0 AFTER `mortality_status`,
  ADD COLUMN `custom_flags` int(10) unsigned NOT NULL DEFAULT 0 AFTER `total_deaths`;

-- Where hardcore characters died (a log, one row per character).
CREATE TABLE IF NOT EXISTS `hardcore_deaths` (
  `guid` int(10) unsigned NOT NULL COMMENT 'Character Global Unique Identifier',
  `race` tinyint(3) unsigned NOT NULL DEFAULT 0,
  `class` tinyint(3) unsigned NOT NULL DEFAULT 0,
  `level` tinyint(3) unsigned NOT NULL DEFAULT 0,
  `attacker_entry` int(10) unsigned NOT NULL DEFAULT 0 COMMENT 'creature that attacked first, 0 for none or a player',
  `position_x` float NOT NULL DEFAULT 0,
  `position_y` float NOT NULL DEFAULT 0,
  `position_z` float NOT NULL DEFAULT 0,
  `map` int(10) unsigned NOT NULL DEFAULT 0,
  PRIMARY KEY (`guid`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8 ROW_FORMAT=DYNAMIC;


-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
