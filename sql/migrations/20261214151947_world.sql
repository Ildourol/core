DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261214151947');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261214151947');
-- Add your query below.

-- TortoiseWoW's quest phasing: a creature or object with a phase_quest_id is
-- visible only to players who turned that quest in. Turtle's world dump
-- carries the columns and values already; this adds them to any other world.
ALTER TABLE `creature_template` ADD COLUMN IF NOT EXISTS `phase_quest_id` int(10) unsigned NOT NULL DEFAULT 0 AFTER `script_name`;
ALTER TABLE `gameobject_template` ADD COLUMN IF NOT EXISTS `phase_quest_id` int(10) unsigned NOT NULL DEFAULT 0 AFTER `script_name`;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
