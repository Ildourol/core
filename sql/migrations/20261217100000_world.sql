-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261217100000') THEN

-- Match other starting areas by awarding no exploration XP at the goblin spawn.
UPDATE `area_template`
SET `area_level` = 0
WHERE `entry` = 5538; -- Black Ash Coalpits

INSERT INTO `migrations` (`id`) VALUES ('20261217100000');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
