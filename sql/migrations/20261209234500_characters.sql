DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261209234500');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261209234500');
-- Add your query below.


-- TortoiseWoW's titles (PlayerTitles in Player.h), as Tortoise stores them.
CREATE TABLE IF NOT EXISTS `character_titles` (
  `guid` int(10) unsigned NOT NULL DEFAULT 0 COMMENT 'Character Global Unique Identifier',
  `title` int(10) unsigned NOT NULL DEFAULT 0,
  `active` tinyint(4) NOT NULL DEFAULT 0,
  PRIMARY KEY (`guid`, `title`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8 ROW_FORMAT=DYNAMIC;

-- TortoiseWoW: the PvP rank hidden for 5 gold (title masker).
ALTER TABLE `characters` ADD COLUMN `ignore_titles` tinyint(3) unsigned NOT NULL DEFAULT 0 AFTER `xp_gain`;


-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
