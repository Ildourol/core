-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261217120100') THEN

-- Earthfury Battlegear: use the client-visible family bits for the instant-spell
-- cost modifier. Purge shares bit 47 with Bloodlust and Calm Elements.
UPDATE `spell_template`
SET `spellFamilyFlags` = `spellFamilyFlags` & ~18014398509481984
WHERE `entry` IN (370, 8012);

UPDATE `spell_template`
SET `effectItemType1` = 141840103765048
WHERE `entry` = 51837;

INSERT INTO `migrations` (`id`) VALUES ('20261217120100');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
