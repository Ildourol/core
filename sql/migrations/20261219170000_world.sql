-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261219170000') THEN

-- Priest PvE sets: give spells with overlapping family flags dedicated masks.
-- Preserve their original flags for existing talents and effects.
UPDATE `spell_template` AS s
JOIN `skill_line_ability` AS a ON a.`spell_id` = s.`entry` AND a.`skill_id` IN (56, 613) AND a.`build` = 5875
SET s.`spellFamilyFlags` = s.`spellFamilyFlags` | 68719476736
WHERE s.`spellFamilyName` = 6 AND (s.`attributes` & 64) = 0 AND s.`powerType` = 0
  AND (s.`manaCost` > 0 OR s.`manaCostPercentage` > 0 OR s.`manCostPerLevel` > 0);

UPDATE `spell_template` SET `spellFamilyFlags` = `spellFamilyFlags` | 137438953472
WHERE `entry` IN (51478, 51479, 51480);

UPDATE `spell_template` SET `spellFamilyFlags` = `spellFamilyFlags` | 274877906944
WHERE `entry` IN (51481, 51482, 51483, 51569, 52658, 52659, 52660);

UPDATE `spell_template` SET `spellFamilyFlags` = `spellFamilyFlags` | 549755813888
WHERE `entry` = 724;

UPDATE `spell_template`
SET `spellFamilyFlags` = `spellFamilyFlags` | 1099511627776,
    `script_name` = 'spell_priest_mind_flay_set_bonus'
WHERE `spellFamilyName` = 6 AND `name` = 'Mind Flay' AND `effectApplyAuraName1` = 3;

UPDATE `spell_template` SET `spellFamilyFlags` = `spellFamilyFlags` | 2199023255552
WHERE `entry` IN (45555, 57701, 57704, 57707);

UPDATE `spell_template` SET `spellFamilyFlags` = `spellFamilyFlags` | 4398046511104
WHERE `entry` IN (585, 591, 598, 984, 1004, 6060, 10933, 10934, 45968);

UPDATE `spell_template` SET `spellFamilyFlags` = `spellFamilyFlags` | 8796093022208
WHERE `spellFamilyName` = 6 AND `name` = 'Holy Fire' AND `effect1` = 2;

UPDATE `spell_template` SET `spellFamilyFlags` = `spellFamilyFlags` | 17592186044416
WHERE `entry` IN (15237, 15430, 15431, 27799, 27800, 27801);

UPDATE `spell_template` SET `spellFamilyFlags` = `spellFamilyFlags` | 35184372088832
WHERE `entry` = 15286;

UPDATE `spell_template` SET `spellFamilyFlags` = `spellFamilyFlags` | 70368744177664
WHERE `spellFamilyName` = 6 AND `name` = 'Heal' AND `effect1` = 10;

UPDATE `spell_template` SET `spellFamilyFlags` = `spellFamilyFlags` | 140737488355328
WHERE `spellFamilyName` = 6 AND `name` = 'Greater Heal' AND `effect1` = 10;

-- T1 Discipline: apply the mana cost reduction only to priest Holy/Discipline skills.
UPDATE `spell_template`
SET `effectApplyAuraName1` = 108, `effectMiscValue1` = 14, `effectItemType1` = 0
WHERE `entry` = 52881;

-- T1/T2 Shadow, AQ20 and Oracle: spell modifiers scoped to their intended abilities.
UPDATE `spell_template` SET `effectMiscValue1` = 22 WHERE `entry` = 26172;
UPDATE `spell_template` SET `procFlags` = 0, `procCharges` = 0 WHERE `entry` = 52898;

UPDATE `spell_template` SET `effectItemType1` = 68719476736 WHERE `entry` = 52881 AND `build` <= 5875;
UPDATE `spell_template` SET `effectItemType1` = 1099511627776 WHERE `entry` = 51772 AND `build` <= 5875;
UPDATE `spell_template` SET `effectItemType1` = 35184372088832 WHERE `entry` = 51776 AND `build` <= 5875;
UPDATE `spell_template` SET `effectItemType1` = 2199023255552 WHERE `entry` = 52699 AND `build` <= 5875;
UPDATE `spell_template` SET `effectItemType1` = 1099511627776 WHERE `entry` = 52898 AND `build` <= 5875;
UPDATE `spell_template` SET `effectItemType1` = 274877906944 WHERE `entry` = 51789 AND `build` <= 5875;
UPDATE `spell_template` SET `effectItemType1` = 13194139533312 WHERE `entry` = 24482 AND `build` <= 5875;
UPDATE `spell_template` SET `effectItemType1` = 4398046511104 WHERE `entry` = 52887 AND `build` <= 5875;
UPDATE `spell_template` SET `effectItemType2` = 4398046511104 WHERE `entry` = 52887 AND `build` <= 5875;
UPDATE `spell_template` SET `effectItemType1` = 35184372088832 WHERE `entry` = 52895 AND `build` <= 5875;
UPDATE `spell_template` SET `effectItemType2` = 13194139533312 WHERE `entry` = 52966 AND `build` <= 5875;
UPDATE `spell_template` SET `effectItemType1` = 26388279066624 WHERE `entry` = 52939 AND `build` <= 5875;
UPDATE `spell_template` SET `effectItemType2` = 26388279066624 WHERE `entry` = 52939 AND `build` <= 5875;
UPDATE `spell_template` SET `effectItemType2` = 137438953472 WHERE `entry` = 52940 AND `build` <= 5875;
UPDATE `spell_template` SET `effectItemType1` = 549755813888 WHERE `entry` = 52977 AND `build` <= 5875;
UPDATE `spell_template` SET `effectItemType1` = 13331578486784 WHERE `entry` = 52978 AND `build` <= 5875;

-- T2 Holy: the Greater Heal HoT uses the same healing coefficient as rank 5 Renew.
UPDATE `spell_template` SET `effectBonusCoefficient1` = 0.17 WHERE `entry` = 22009;

-- T1 Discipline: Castigation consumes a charge of Inner Fire on a successful Smite.
UPDATE `spell_template` SET `script_name` = 'spell_priest_castigation' WHERE `entry` = 52882;
UPDATE `spell_template` SET `attributesEx3` = `attributesEx3` | 262144 WHERE `entry` = 52883;

-- T2 Discipline: only an instant cast of Smite grants Flickering Light.
UPDATE `spell_template`
SET `effectApplyAuraName1` = 4, `effectTriggerSpell1` = 0, `procFlags` = 0
WHERE `entry` = 52886;
UPDATE `spell_template` SET `procFlags` = 0 WHERE `entry` = 52887;
UPDATE `spell_template` SET `script_name` = 'spell_priest_smite_set_bonus'
WHERE `entry` IN (585, 591, 598, 984, 1004, 6060, 10933, 10934, 45968);

-- T2 Shadow: the critical chance buff stays until Mind Blast actually crits.
UPDATE `spell_template`
SET `procFlags` = 65536, `procCharges` = 0, `stackAmount` = 0,
    `script_name` = 'spell_priest_dark_transcendence'
WHERE `entry` = 51777;

-- Oracle Holy: Chastise itself grants the appropriate number of stacks.
UPDATE `spell_template`
SET `effectApplyAuraName1` = 4, `effectTriggerSpell1` = 0, `procFlags` = 0
WHERE `entry` = 51796;
UPDATE `spell_template`
SET `effect3` = 6, `effectApplyAuraName3` = 135, `effectBasePoints3` = 39,
    `effectBaseDice3` = 1, `effectDieSides3` = 1,
    `effectImplicitTargetA3` = 1, `effectMiscValue3` = 126
WHERE `entry` = 52966;

-- Oracle Shadow: applying Vampiric Embrace triggers the leech even without an initial damage event.
UPDATE `spell_template`
SET `effectApplyAuraName1` = 109, `effectBasePoints1` = 99, `procFlags` = 0
WHERE `entry` = 52895;

-- T3 Shadow: reduce the running Mind Blast cooldown; copy the caster's own SW:P tick;
-- return a percentage of damage to each party member with the Vampiric Aura.
UPDATE `spell_template` SET `script_name` = 'spell_priest_rapid_mind_blasting' WHERE `entry` = 51780;
UPDATE `spell_template` SET `script_name` = 'spell_priest_searing_shadows' WHERE `entry` = 51782;
UPDATE `spell_template`
SET `effectBonusCoefficient1` = 0, `customFlags` = `customFlags` | 16,
    `attributesEx3` = `attributesEx3` | 536936448
WHERE `entry` = 51781;
UPDATE `spell_template` SET `script_name` = 'spell_priest_vampiric_aura' WHERE `entry` = 51783;

-- T3 Discipline: accumulate Wildfire stacks after dealing Holy Fire damage, and
-- grant the scripted stack counts for Chastise and Power Word: Shield.
UPDATE `spell_template` SET `script_name` = 'spell_priest_blessed_wildfire' WHERE `entry` = 52938;
UPDATE `spell_template`
SET `effectApplyAuraName1` = 4, `effectTriggerSpell1` = 0, `procFlags` = 0
WHERE `entry` IN (52940, 52941);

-- Pestilence Holy: store the mana paid for Renew and refund a percentage on each successful proc.
UPDATE `spell_template` SET `script_name` = 'spell_priest_renew'
WHERE `entry` IN (139, 6074, 6075, 6076, 6077, 6078, 10927, 10928, 10929, 25315);
UPDATE `spell_template` SET `script_name` = 'spell_priest_mana_renewal' WHERE `entry` = 41358;

-- Pestilence Shadow: require damage from Mind Blast or Mind Flay.
UPDATE `spell_template` SET `script_name` = 'spell_priest_pestilence' WHERE `entry` = 51795;

-- Pestilence Discipline: Light Infusion has the Lightwell and Chastise masks above.
-- Burning Zeal replaces only the caster's own rank 8 SW:P, with its own family flags.
UPDATE `spell_template` SET `script_name` = 'spell_priest_burning_zeal' WHERE `entry` = 52981;
UPDATE `spell_template`
SET `spellFamilyFlags` = 0, `attributesEx3` = `attributesEx3` | 262144
WHERE `entry` = 52980;

-- The scripted passives no longer use generic proc events.
DELETE FROM `spell_proc_event` WHERE `build_max` = 5875 AND `entry` IN (51796, 52886, 52887, 52895, 52898, 52940, 52941);

-- Restrict the remaining procs by school, spell family, hit type and cooldown.
-- procEx 589824: cast end, including spells without a damaging/healing hit.
-- procEx 262144: periodic healing. procEx 2: critical hit.
REPLACE INTO `spell_proc_event` (`entry`, `SchoolMask`, `SpellFamilyName`, `SpellFamilyMask0`, `SpellFamilyMask1`, `SpellFamilyMask2`, `procFlags`, `procEx`, `ppmRate`, `CustomChance`, `Cooldown`, `build_min`, `build_max`) VALUES
(51774, 32, 0, 0, 0, 0, 327680, 0, 0, 0, 10000, 0, 5875),
(52882, 0, 6, 4398046511104, 0, 0, 65536, 0, 0, 0, 0, 0, 5875),
(51778, 0, 6, 32768, 0, 0, 262144, 0, 0, 0, 0, 0, 5875),
(51777, 0, 6, 8192, 0, 0, 65536, 2, 0, 0, 0, 0, 5875),
(51797, 0, 6, 211106232532992, 0, 0, 16384, 2, 0, 0, 0, 0, 5875),
(28809, 0, 6, 140737488355328, 0, 0, 16384, 2, 0, 0, 0, 0, 5875),
(52897, 0, 6, 2199023263744, 0, 0, 65536, 2, 0, 0, 0, 0, 5875),
(28802, 0, 0, 0, 0, 0, 349184, 589824, 0, 0, 0, 0, 5875),
(51780, 0, 6, 8192, 0, 0, 65536, 2, 0, 0, 0, 0, 5875),
(51782, 0, 6, 1099511627776, 0, 0, 262144, 0, 0, 0, 0, 0, 5875),
(51784, 32, 0, 0, 0, 0, 327680, 0, 0, 0, 10000, 0, 5875),
(51783, 0, 0, 0, 0, 0, 332116, 0, 0, 0, 0, 0, 5875),
(52938, 0, 6, 8796093022208, 0, 0, 327680, 0, 0, 0, 0, 0, 5875),
(41358, 0, 6, 64, 0, 0, 262144, 262144, 0, 0, 0, 0, 5875),
(41360, 0, 6, 2048, 0, 0, 16384, 589824, 0, 0, 0, 0, 5875),
(51795, 0, 6, 1099511635968, 0, 0, 327680, 0, 0, 0, 0, 0, 5875),
(52981, 0, 6, 8796093022208, 0, 0, 65536, 0, 0, 0, 0, 0, 5875);

INSERT INTO `migrations` (`id`) VALUES ('20261219170000');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
