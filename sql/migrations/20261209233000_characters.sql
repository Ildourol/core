DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261209233000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261209233000');
-- Add your query below.


-- TortoiseWoW's per character values (PlayerVariables in Player.h).
CREATE TABLE IF NOT EXISTS `character_variables` (
  `guid` int(10) unsigned NOT NULL COMMENT 'Character Global Unique Identifier',
  `variable` int(10) unsigned NOT NULL,
  `value` varchar(255) NOT NULL DEFAULT '',
  PRIMARY KEY (`guid`, `variable`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8 ROW_FORMAT=DYNAMIC;

-- TortoiseWoW's `.xp off`.
ALTER TABLE `characters` ADD COLUMN `xp_gain` tinyint(3) unsigned NOT NULL DEFAULT 1 AFTER `create_time`;


-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
