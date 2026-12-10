DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261213163600');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261213163600');
-- Add your query below.


-- Soulbound raid loot can be traded for ten minutes to the members who were
-- in the instance. The window is saved, so it outlives a relog or disconnect.
CREATE TABLE IF NOT EXISTS `item_raid_trade` (
  `item_guid` int(11) unsigned NOT NULL DEFAULT '0' COMMENT 'item_instance.guid',
  `trade_until` bigint(20) unsigned NOT NULL DEFAULT '0' COMMENT 'Unix time the window ends at',
  `map_id` int(11) unsigned NOT NULL DEFAULT '0' COMMENT 'The raid it dropped in',
  `players` text NOT NULL COMMENT 'Character guids it may go to, space separated',
  PRIMARY KEY (`item_guid`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8 ROW_FORMAT=DYNAMIC COMMENT='Item System';


-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
