-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261217120300') THEN

-- Armor of Might (3): accept direct ability hits, including Thunder Clap's magic damage class.
UPDATE `spell_template`
SET `procFlags` = 69904, `script_name` = 'spell_warrior_effective_strike'
WHERE `entry` = 51899;

-- Armor of Might (5): give Bloodthirst and Mortal Strike a dedicated family bit.
-- Keep their original bit, which is also used by Shield Slam and by other modifiers.
UPDATE `spell_template`
SET `spellFamilyFlags` = `spellFamilyFlags` | 18014398509481984
WHERE `spellFamilyName` = 4 AND `powerType` = 1 AND `manaCost` > 0
  AND `name` IN ('Bloodthirst', 'Mortal Strike');

-- Battlegear of Wrath (5): include Whirlwind in the discount and spend the charge
-- when the cost modifier is used. Hit events must not consume the discount independently.
UPDATE `spell_template` SET `procFlags` = 0 WHERE `entry` = 21887;

UPDATE `spell_template` SET `effectItemType1` = 18014398509481984 WHERE `entry` = 53200;
UPDATE `spell_template` SET `effectItemType1` = 38359027438 WHERE `entry` = 21887;

-- Unyielding Assault (3): 0x30 is dodge or parry. Scope both results to Heroic Strike and Slam.
-- Rallying Cry (8): 0x02 is a critical hit. Retain the base melee event flags for both auras.
REPLACE INTO `spell_proc_event`
    (`entry`, `SchoolMask`, `SpellFamilyName`, `SpellFamilyMask0`, `SpellFamilyMask1`, `SpellFamilyMask2`, `procFlags`, `procEx`, `ppmRate`, `CustomChance`, `Cooldown`, `build_min`, `build_max`)
VALUES
    (52686, 0, 4, 2097216, 0, 0, 0, 48, 0, 0, 0, 0, 5875),
    (53208, 0, 0, 0,       0, 0, 0, 2,  0, 0, 0, 0, 5875);

-- Brotherhood (5): link the group buff to the discipline and the equipped set aura.
-- Retaliation is already bound to its own script, which also handles its counterattack.
UPDATE `spell_template`
SET `script_name` = 'spell_warrior_brotherhood_discipline'
WHERE `entry` IN (871, 1719);

UPDATE `spell_template`
SET `effectApplyAuraName1` = 4, `effectTriggerSpell1` = 0,
    `effect2` = 0, `effectApplyAuraName2` = 0, `effectTriggerSpell2` = 0,
    `effect3` = 0, `effectApplyAuraName3` = 0, `effectTriggerSpell3` = 0,
    `procFlags` = 0, `script_name` = 'spell_warrior_brotherhood_discipline'
WHERE `entry` = 41363;

DELETE FROM `spell_proc_event` WHERE `entry` = 41363;

INSERT INTO `migrations` (`id`) VALUES ('20261217120300');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
