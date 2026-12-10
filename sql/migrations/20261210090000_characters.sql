DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261210090000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261210090000');
-- Add your query below.


-- Turtle's Chronoboon Displacer: world buffs a character suspended, with the
-- columns of character_aura (Tortoise names them as CMaNGOS did).
CREATE TABLE IF NOT EXISTS `character_aura_suspended` (
  `guid` int(11) unsigned NOT NULL DEFAULT '0' COMMENT 'Global Unique Identifier',
  `caster_guid` bigint(20) unsigned NOT NULL DEFAULT '0' COMMENT 'Full Global Unique Identifier',
  `item_guid` int(11) unsigned NOT NULL DEFAULT '0',
  `spell` int(11) unsigned NOT NULL DEFAULT '0',
  `stacks` int(11) unsigned NOT NULL DEFAULT '1',
  `charges` int(11) unsigned NOT NULL DEFAULT '0',
  `base_points0` float NOT NULL DEFAULT '0',
  `base_points1` float NOT NULL DEFAULT '0',
  `base_points2` float NOT NULL DEFAULT '0',
  `periodic_time0` int(11) unsigned NOT NULL DEFAULT '0',
  `periodic_time1` int(11) unsigned NOT NULL DEFAULT '0',
  `periodic_time2` int(11) unsigned NOT NULL DEFAULT '0',
  `max_duration` int(11) NOT NULL DEFAULT '0',
  `duration` int(11) NOT NULL DEFAULT '0',
  `effect_index_mask` tinyint(3) unsigned NOT NULL DEFAULT '0',
  PRIMARY KEY (`guid`,`caster_guid`,`item_guid`,`spell`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8 ROW_FORMAT=DYNAMIC COMMENT='Player System';


-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
