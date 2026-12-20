-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261219235000') THEN

-- Blood Plague is described as a disease. Use the Disease dispel type.
UPDATE `spell_template` SET `dispel` = 3 WHERE `entry` = 45499;

INSERT INTO `migrations` (`id`) VALUES ('20261219235000');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
