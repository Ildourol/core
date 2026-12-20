-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261219170100') THEN

-- Use a different Priest Smite set selector to avoid bit 42, which is already
-- used by the family-independent Blood Frenzy proc event.
UPDATE `spell_template`
SET `spellFamilyFlags` = (`spellFamilyFlags` & ~4398046511104) | 281474976710656
WHERE `entry` IN (585, 591, 598, 984, 1004, 6060, 10933, 10934, 45968);

UPDATE `spell_template` SET `effectItemType1` = 290271069732864 WHERE `entry` = 24482 AND `build` <= 5875;
UPDATE `spell_template` SET `effectItemType1` = 281474976710656 WHERE `entry` = 52887 AND `build` <= 5875;
UPDATE `spell_template` SET `effectItemType2` = 281474976710656 WHERE `entry` = 52887 AND `build` <= 5875;
UPDATE `spell_template` SET `effectItemType2` = 290271069732864 WHERE `entry` = 52966 AND `build` <= 5875;
UPDATE `spell_template` SET `effectItemType1` = 290408508686336 WHERE `entry` = 52978 AND `build` <= 5875;

UPDATE `spell_proc_event` SET `SpellFamilyMask0` = 281474976710656
WHERE `entry` = 52882;

INSERT INTO `migrations` (`id`) VALUES ('20261219170100');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
