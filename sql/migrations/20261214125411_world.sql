DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261214125411');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261214125411');
-- Add your query below.

-- TortoiseWoW's per-map clock: seconds a map's time is ahead of the realm's,
-- for the time the client shows there and CONDITION_LOCAL_TIME. Kalimdor
-- runs twelve hours ahead (Turtle's only offset; a dump built since copies
-- the column from Turtle's world).
ALTER TABLE `map_template` ADD COLUMN IF NOT EXISTS `time_offset` int(11) NOT NULL DEFAULT 0 COMMENT 'seconds' AFTER `script_name`;
UPDATE `map_template` SET `time_offset`=43200 WHERE `entry`=1;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
