-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261219233000') THEN

-- Lawbringer Armor (8): Healing Circle is an instant Holy group heal.
-- Use the standard area-heal coefficient and allow Holy healing bonuses.
UPDATE `spell_template`
SET `school` = 1, `effectBonusCoefficient1` = 0.214
WHERE `entry` = 23544;

-- Judgement Battleplate and Battlegear (3): Divine Strike is triggered by
-- normal melee swings and actual paladin weapon strikes (Holy Strike and Crusader Strike).
-- Autoattacks have no proc spell, so the family mask only limits abilities.
REPLACE INTO `spell_proc_event` (`entry`, `SpellFamilyName`, `SpellFamilyMask0`, `build_min`, `build_max`) VALUES (51811, 10, 38654705664, 0, 5875);

-- Redemption Armor (8): the heal triggered by Cleanse uses the standard
-- single-target instant-heal coefficient.
UPDATE `spell_template` SET `effectBonusCoefficient1` = 0.429 WHERE `entry` = 28788;

INSERT INTO `migrations` (`id`) VALUES ('20261219233000');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
