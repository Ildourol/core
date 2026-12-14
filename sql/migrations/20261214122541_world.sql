DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261214122541');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261214122541');
-- Add your query below.

-- TortoiseWoW's item scripts: item_template.script_name names the script an
-- item runs once its use spell has started. Turtle's world dump has the
-- column already.
ALTER TABLE `item_template` ADD COLUMN IF NOT EXISTS `script_name` varchar(255) DEFAULT NULL AFTER `other_team_entry`;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
