-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261218122000') THEN

-- Accelerated Arcana: apply the cast-speed and cooldown parts to Mage Arcane
-- spells only (bits 10-16, 18, 21, 24, 26, 28, 32-34, 37, 38). The shared
-- Conjure (30) and Portal (31) bits are left out because Fire/Frost rows use
-- them too.
UPDATE `spell_template`
SET `effectItemType1` = 442736442368
WHERE `entry` IN (51979, 51980);

UPDATE `spell_template`
SET `script_name` = 'spell_mage_accelerated_arcana'
WHERE `entry` IN (51979, 51981);

INSERT INTO `migrations` (`id`) VALUES ('20261218122000');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
