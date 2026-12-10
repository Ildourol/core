DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261210080000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261210080000');
-- Add your query below.


-- Turtle's Blood Ring arena: one row per character and match, as Tortoise
-- stores it.
CREATE TABLE IF NOT EXISTS `arena_stats_single` (
  `id` int(10) unsigned NOT NULL AUTO_INCREMENT,
  `arena_id` int(10) unsigned NOT NULL DEFAULT 0,
  `team_id` int(10) unsigned NOT NULL DEFAULT 0,
  `level` int(10) unsigned NOT NULL DEFAULT 0,
  `item_level` int(10) unsigned NOT NULL DEFAULT 0,
  `class` int(10) unsigned NOT NULL DEFAULT 0,
  `race` int(10) unsigned NOT NULL DEFAULT 0,
  `won` tinyint(3) unsigned NOT NULL DEFAULT 0,
  `duration` int(10) unsigned NOT NULL DEFAULT 0,
  `date` datetime NOT NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8 ROW_FORMAT=DYNAMIC;


-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
