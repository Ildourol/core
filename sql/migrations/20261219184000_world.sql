-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261219184000') THEN

-- Judgement Battlegear (8): Judgement Smite scales with Holy spell power
-- using the standard single-target instant spell coefficient.
UPDATE `spell_template` SET `effectBonusCoefficient1` = 0.429 WHERE `entry` = 21889;

INSERT INTO `migrations` (`id`) VALUES ('20261219184000');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
