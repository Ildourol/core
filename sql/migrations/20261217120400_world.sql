-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261217120400') THEN

-- Battlegear of Wrath (5): give the player-cast Master Strike its own family bit.
-- Its weapon-specific triggered effects must not roll a second proc.
UPDATE `spell_template`
SET `spellFamilyFlags` = `spellFamilyFlags` | 36028797018963968
WHERE `entry` = 54023;

-- The set aura rolls the proc on hit. The triggered aura discounts the next ability.
UPDATE `spell_proc_event`
SET `SpellFamilyMask0` = `SpellFamilyMask0` | 36028797018963968
WHERE `entry` = 21890;

UPDATE `spell_template`
SET `effectItemType1` = `effectItemType1` | 36028797018963968
WHERE `entry` = 21887;

INSERT INTO `migrations` (`id`) VALUES ('20261217120400');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
