DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261210070000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261210070000');
-- Add your query below.


-- Turtle's group finder listings (Tortoise keeps them in its world DB; here
-- they go with the characters, since the world DB is a regenerated dump).
-- A listing lives while its creator is online.
CREATE TABLE IF NOT EXISTS `lft_user_groups` (
  `id` int(10) unsigned NOT NULL AUTO_INCREMENT,
  `creatorGuid` int(10) unsigned NOT NULL,
  `creatorName` varchar(12) NOT NULL,
  `creatorClass` varchar(16) NOT NULL,
  `creatorLevel` tinyint(3) unsigned NOT NULL DEFAULT 0,
  `team` smallint(5) unsigned NOT NULL DEFAULT 0,
  `hardcore` tinyint(3) unsigned NOT NULL DEFAULT 0,
  `category` tinyint(3) unsigned NOT NULL DEFAULT 1,
  `title` varchar(128) NOT NULL DEFAULT '',
  `description` text NOT NULL,
  `tankLimit` tinyint(3) unsigned NOT NULL DEFAULT 0,
  `healerLimit` tinyint(3) unsigned NOT NULL DEFAULT 0,
  `damageLimit` tinyint(3) unsigned NOT NULL DEFAULT 0,
  `tankCount` tinyint(3) unsigned NOT NULL DEFAULT 0,
  `healerCount` tinyint(3) unsigned NOT NULL DEFAULT 0,
  `damageCount` tinyint(3) unsigned NOT NULL DEFAULT 0,
  `tankSignups` text NOT NULL,
  `healerSignups` text NOT NULL,
  `damageSignups` text NOT NULL,
  `createdAt` int(10) unsigned NOT NULL DEFAULT 0,
  `updatedAt` int(10) unsigned NOT NULL DEFAULT 0,
  PRIMARY KEY (`id`),
  KEY `idx_lft_user_groups_creator` (`creatorGuid`),
  KEY `idx_lft_user_groups_browse` (`category`, `team`, `hardcore`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8 ROW_FORMAT=DYNAMIC;


-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
