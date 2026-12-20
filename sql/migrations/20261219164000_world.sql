-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261219164000') THEN

-- Lawbringer Battlegear (3): apply the flat bonus to both damaging Judgements.
UPDATE `spell_template` SET `effectItemType1` = 17179870208 WHERE `entry` = 51801 AND `build` <= 5875;

-- Judgement Armor (8): Surge of Light requires a critical heal.
-- Judgement Battlegear (8): Judgement Smite also triggers on melee ability crits.
-- Avenger's Armor (5): Spirit of Arathor is limited to Holy Light, Flash of Light and Holy Shock.
REPLACE INTO `spell_proc_event` (`entry`, `SpellFamilyName`, `SpellFamilyMask0`, `procFlags`, `procEx`, `build_min`, `build_max`) VALUES
    (51809, 0, 0,          0,     2, 0, 5875),
    (21882, 0, 0,          20,    2, 0, 5875),
    (51817, 10, 3223347200, 81920, 0, 0, 5875);

-- Judgement Battleplate (8): only blocks can grant or consume Iron Shield.
-- The buff lasts until the next block and fresh procs are applied after the current hit.
UPDATE `spell_template` SET `script_name` = 'spell_paladin_iron_shield' WHERE `entry` = 51815;
UPDATE `spell_template` SET `durationIndex` = 21 WHERE `entry` = 51814;
UPDATE `spell_template` SET `attributesEx3` = `attributesEx3` | 67108864 WHERE `entry` IN (51814, 51815);
REPLACE INTO `spell_proc_event` (`entry`, `procEx`, `build_min`, `build_max`) VALUES (51814, 64, 0, 5875), (51815, 64, 0, 5875);

-- Battlegear of Eternal Justice (2): roll once when the Judgement cast completes,
-- regardless of the released seal or whether it subsequently hits the target.
UPDATE `spell_template` SET `procFlags` = 4096 WHERE `entry` = 26135;
REPLACE INTO `spell_proc_event` (`entry`, `SpellFamilyName`, `SpellFamilyMask0`, `procEx`, `build_min`, `build_max`) VALUES (26135, 10, 8388608, 524288, 0, 5875);

-- Freethinker's Armor (5): use a dedicated family bit for actual Blessings, including
-- Greater Blessing of Sacrifice. The old bit is shared with the separately classified Hands.
UPDATE `spell_template`
SET `spellFamilyFlags` = `spellFamilyFlags` | 8796093022208
WHERE `spellFamilyName` = 10
  AND (`name` LIKE 'Blessing of %' OR `name` LIKE 'Greater Blessing of %');
UPDATE `spell_template` SET `effectItemType1` = 8796093022208 WHERE `entry` = 24460 AND `build` <= 5875;

-- Redemption Armor (8): Cleanse has its own family bit; Purify shares only the other one.
UPDATE `spell_template` SET `effectItemType1` = 4096 WHERE `entry` = 28787 AND `build` <= 5875;

-- Lionheart Armor (3): the Holy Shock healing bonus must not modify the damage effect.
UPDATE `spell_template`
SET `effectApplyAuraName1` = 4, `effectItemType1` = 0, `effectMiscValue1` = 0
WHERE `entry` = 51826;
UPDATE `spell_template` SET `script_name` = 'spell_paladin_holy_shock_heal'
WHERE `entry` IN (25914, 25913, 25903, 51787);

-- Lionheart Armor (5): Holy Strike's actual heal is cast by Mending Light.
UPDATE `spell_template` SET `effectItemType1` = 137438953472 WHERE `entry` = 46000 AND `build` <= 5875;

-- Lionheart Battleplate (3): the threat modifier must have the paladin spell family.
UPDATE `spell_template` SET `spellFamilyName` = 10 WHERE `entry` = 51836;

INSERT INTO `migrations` (`id`) VALUES ('20261219164000');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
