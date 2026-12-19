-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261219010200') THEN

-- Raise the outdoor Naxxramas model above Plaguewood (issue #522).
UPDATE `gameobject`
SET `position_z` = 250
WHERE `guid` = 45843 AND `id` = 181056 AND `map` = 0 AND `position_z` = 139;

INSERT INTO `migrations` (`id`) VALUES ('20261219010200');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
