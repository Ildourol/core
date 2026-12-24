-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261224200100') THEN

-- Port of herzeleid1337 038799d (Rogue, Shaman, Mage and Hunter PvE set
-- bonuses), adapted to VMaNGOS schema. Class masks use spell_template's
-- 64-bit effectItemType fields, spell_template rows carry build = 5875,
-- and proc events use build_min = 0 / build_max = 5875 (Cooldown is in
-- milliseconds; every value here is zero).

-- Rogue set bonuses.
-- Bonescythe: include Noxious Assault in Head Rush and Revealed Flaw.
-- Reduced Threat covers the same four builders and Eviscerate, excluding Ambush.
UPDATE `spell_template` SET `effectItemType1` = 549789499398 WHERE `entry` = 28811 AND `build` = 5875;
UPDATE `spell_template` SET `effectItemType1` = 549789368326 WHERE `entry` = 28815 AND `build` = 5875;

-- Trickster: include Envenom in Dispatch's finishing moves and Noxious Assault in Nightblade.
UPDATE `spell_template` SET `effectItemType2` = 68723539968 WHERE `entry` = 52562 AND `build` = 5875;
UPDATE `spell_template` SET `effectItemType1` = 549789368326 WHERE `entry` = 52564 AND `build` = 5875;

-- Head Rush still requires a critical melee ability; Nightblade retains its original
-- combo generators and also procs from Noxious Assault, Surprise Attack and Mark for Death.
REPLACE INTO `spell_proc_event`
(`entry`, `SchoolMask`, `SpellFamilyName`, `SpellFamilyMask0`, `SpellFamilyMask1`, `SpellFamilyMask2`, `procFlags`, `procEx`, `ppmRate`, `CustomChance`, `Cooldown`, `build_min`, `build_max`) VALUES
(28812, 0, 8, 549789368326, 0, 0, 0, 2, 0, 0, 0, 0, 5875),
(52563, 0, 8, 592806151950, 0, 0, 4112, 0, 0, 0, 0, 0, 5875);

-- Shaman set bonus.
-- Restore the original family of Magma Totem's periodic triggers.
-- 20261217120000 set family 11 / flag 4 for Earthshatterer's Garb; the
-- activation-time modifier now selects these ranks by ID.
UPDATE `spell_template`
SET `spellFamilyName` = 0, `spellFamilyFlags` = 0
WHERE `entry` IN (8188, 10582, 10583, 10584)
  AND `build` = 5875
  AND `spellFamilyName` = 11 AND `spellFamilyFlags` = 4;

-- Rogue set bonus proc rate.
-- Increase the Bloodfang Armor (8-piece) proc rate from 0.6 to 1.1 PPM.
UPDATE `spell_proc_event`
SET `ppmRate` = 1.1
WHERE `entry` = 23581 AND `build_min` = 0 AND `build_max` = 5875;

-- Mage raid set bonuses. Only set auras, their triggered spells and script
-- bindings for the corresponding base spells are changed.

-- Arcanist's Regalia: spell threat only, handled by the set aura script.
UPDATE `spell_template`
SET `effectApplyAuraName1` = 4, `script_name` = 'spell_mage_subtlety'
WHERE `entry` = 23545 AND `build` = 5875;

-- Arcanist's Vestments: Revitalize may proc from damaging Arcane spells.
UPDATE `spell_template`
SET `effectItemType1` = 0, `script_name` = 'spell_mage_arcane_damage_set_proc'
WHERE `entry` = 52568 AND `build` = 5875;

-- Arcane Rupture has a separate set-only buff. The ordinary 52502 modifiers
-- remain as they are. Damage and mana cost need different Missiles masks.
UPDATE `spell_template`
SET `script_name` = 'spell_mage_improved_arcane_rupture'
WHERE `entry` = 52587 AND `build` = 5875;
UPDATE `spell_template`
SET `effectItemType1` = 12887003136, `effectItemType2` = 12884908032
WHERE `entry` = 52588 AND `build` = 5875;

-- Netherwind Regalia: roll once on a successful Fireball/Frostbolt cast or
-- completed Arcane Missiles channel (its existing script gains this hook).
UPDATE `spell_template`
SET `procFlags` = 0, `effectApplyAuraName1` = 4
WHERE `entry` = 22007 AND `build` = 5875;
UPDATE `spell_mod` SET `procFlags` = 0 WHERE `Id` = 22007;
UPDATE `spell_template`
SET `script_name` = 'spell_mage_netherwind_focus'
WHERE `entry` IN (116, 205, 837, 7322, 8406, 8407, 8408, 10179, 10180, 10181, 25304,
                  133, 143, 145, 3140, 8400, 8401, 8402, 10148, 10149, 10150, 10151, 25306)
  AND `build` = 5875;
-- Use the standard instant-cast percentage modifier so casts of at least
-- ten seconds and already-instant spells do not consume Netherwind Focus.
UPDATE `spell_template`
SET `effectApplyAuraName1` = 108, `effectBasePoints1` = -101
WHERE `entry` = 22008 AND `build` = 5875;

-- Netherwind Vestments: keep the extra resistances and casting regeneration
-- on the set aura itself, active only while Mage Armor is applied.
UPDATE `spell_template`
SET `effectApplyAuraName1` = 22, `effectMiscValue1` = 126, `effectItemType1` = 0,
    `effect2` = 6, `effectApplyAuraName2` = 134, `effectMiscValue2` = 0,
    `effectBasePoints2` = 14, `effectBaseDice2` = 1, `effectDieSides2` = 1,
    `effectImplicitTargetA2` = 1, `effectItemType2` = 0,
    `script_name` = 'spell_mage_improved_mage_armor'
WHERE `entry` = 52579 AND `build` = 5875;
UPDATE `spell_template` SET `script_name` = 'spell_mage_mage_armor'
WHERE `entry` IN (6117, 22782, 22783) AND `build` = 5875;

-- Cosmic Residue uses the critical-hit requirement in spell_proc_event.
UPDATE `spell_template`
SET `effectItemType1` = 0, `script_name` = 'spell_mage_arcane_damage_set_proc'
WHERE `entry` = 52570 AND `build` = 5875;
-- Oversurge is granted by the existing Arcane Surge finish script.
UPDATE `spell_template`
SET `procFlags` = 0, `effectApplyAuraName1` = 4
WHERE `entry` = 52572 AND `build` = 5875;

-- Enigma Regalia: the Blizzard-specific protection is rolled once per channel.
UPDATE `spell_template`
SET `effectApplyAuraName1` = 4, `effectBasePoints1` = 29, `effectMiscValue1` = 0, `effectItemType1` = 0
WHERE `entry` = 26127 AND `build` = 5875;

-- Evocation Mastery stacks are consumed by the Evocation cast after the
-- cooldown is assigned. They must not be consumed by an ordinary proc.
UPDATE `spell_template` SET `script_name` = 'spell_mage_evocation_mastery'
WHERE `entry` = 52586 AND `build` = 5875;
UPDATE `spell_template` SET `procFlags` = 0, `procCharges` = 0
WHERE `entry` = 52591 AND `build` = 5875;

-- Frostfire Regalia: Not There belongs to a single subsequent cast. It is
-- no longer a global school threat multiplier with a hit-triggered charge.
UPDATE `spell_template`
SET `effectApplyAuraName1` = 4, `procFlags` = 0, `procCharges` = 0
WHERE `entry` = 28762 AND `build` = 5875;

-- Frostfire Vestments: Erupting Shield has an Arcane (6) damage school.
UPDATE `spell_template` SET `school` = 6 WHERE `entry` = 52583 AND `build` = 5875;

-- Coalesced Mana calculates three percent of maximum mana in its set script.
UPDATE `spell_template`
SET `effectItemType1` = 0, `script_name` = 'spell_mage_coalesced_mana'
WHERE `entry` = 52580 AND `build` = 5875;

-- Rift Feedback is restricted to damage spells on the resisted-hit side and
-- snapshots a charge on the next directly damaging cast on the buff side.
UPDATE `spell_template`
SET `effectItemType1` = 0, `script_name` = 'spell_mage_rift_feedback'
WHERE `entry` = 52589 AND `build` = 5875;
UPDATE `spell_template` SET `effectItemType1` = 81617097335
WHERE `entry` = 52590 AND `build` = 5875;

-- Explicit proc event requirements: Arcane school = 64, Mage family = 3,
-- harmful spell/ability and periodic events as appropriate; crit = 2,
-- normal/crit = 3, full/partial resist = 1048584.
REPLACE INTO `spell_proc_event`
(`entry`, `SchoolMask`, `SpellFamilyName`, `SpellFamilyMask0`, `SpellFamilyMask1`, `SpellFamilyMask2`,
 `procFlags`, `procEx`, `ppmRate`, `CustomChance`, `Cooldown`, `build_min`, `build_max`) VALUES
(52568, 64, 3, 0, 0, 0, 331776, 3, 0, 0, 0, 0, 5875),
(52570, 64, 3, 0, 0, 0, 331776, 2, 0, 0, 0, 0, 5875),
(52580, 64, 3, 0, 0, 0, 331776, 2, 0, 0, 0, 0, 5875),
(52586, 64, 3, 0, 0, 0, 331776, 1048584, 0, 0, 0, 0, 5875),
(52589, 64, 3, 0, 0, 0, 331776, 1048584, 0, 0, 0, 0, 5875),
(52592, 0, 3, 12884901888, 0, 0, 65536, 2, 0, 0, 0, 0, 5875),
(52584, 0, 0, 0, 0, 0, 344064, 2, 0, 0, 0, 0, 5875);

DELETE FROM `spell_proc_event`
WHERE `entry` IN (22007, 52572, 52591, 28762)
  AND `build_min` = 0 AND `build_max` = 5875;

-- Regalia of the Guardian: calculate Mirror Magic damage from the original
-- direct hit. The three set-only echoes cannot crit or trigger caster procs.
UPDATE `spell_template` SET `script_name` = 'spell_mage_mirror_magic'
WHERE `entry` = 52596 AND `build` = 5875;
REPLACE INTO `spell_proc_event`
(`entry`, `SchoolMask`, `SpellFamilyName`, `SpellFamilyMask0`, `SpellFamilyMask1`, `SpellFamilyMask2`,
 `procFlags`, `procEx`, `ppmRate`, `CustomChance`, `Cooldown`, `build_min`, `build_max`) VALUES
(52596, 0, 3, 4096, 8388612, 576, 65536, 3, 0, 0, 0, 0, 5875);
UPDATE `spell_template`
SET `effectBonusCoefficient1` = 0, `attributesEx2` = (`attributesEx2` | 536870912),
    `attributesEx3` = (`attributesEx3` | 65536),
    `attributesEx4` = (`attributesEx4` | 1)
WHERE `entry` IN (52597, 52733, 52734) AND `build` = 5875;

-- Trappings of Vaulted Secrets: only successfully used Mana Gems activate
-- Crystal Infusion. Keep the actual gem energize effects and cooldowns intact.
UPDATE `spell_template`
SET `effectApplyAuraName1` = 4, `effectItemType1` = 0
WHERE `entry` = 52690 AND `build` = 5875;
UPDATE `spell_template` SET `script_name` = 'spell_mage_crystal_infusion'
WHERE `entry` IN (5405, 10052, 10057, 10058) AND `build` = 5875;

-- Hunter raid sets: correct the set auras and their exclusive triggered spells.

-- Predator's Armor: one cooldown modifier for Concussive Shot and Wing Clip.
-- The second effect was an unrelated -1000 damage modifier.
UPDATE `spell_template`
SET `effect2` = 0, `effectApplyAuraName2` = 0,
    `effectBasePoints2` = 0, `effectBaseDice2` = 0, `effectDieSides2` = 0,
    `effectImplicitTargetA2` = 0, `effectMiscValue2` = 0, `effectItemType2` = 0
WHERE `entry` = 24465 AND `build` = 5875;

-- Dragonstalker Armor: 10% on successful melee/ranged swings and abilities
-- (340), normal hits or crits (3), no PPM restriction or internal cooldown.
UPDATE `spell_template`
SET `procChance` = 10, `script_name` = 'spell_hunter_damaging_set_proc'
WHERE `entry` = 23578 AND `build` = 5875;

-- Striker's Garb: Qiraji Venom may only proc from Serpent Sting damage.
-- Keep the existing 20% chance and the damage/mana values of its trigger.
UPDATE `spell_template`
SET `script_name` = 'spell_hunter_damaging_set_proc'
WHERE `entry` = 26173 AND `build` = 5875;
REPLACE INTO `spell_proc_event`
(`entry`, `SchoolMask`, `SpellFamilyName`, `SpellFamilyMask0`, `SpellFamilyMask1`, `SpellFamilyMask2`,
 `procFlags`, `procEx`, `ppmRate`, `CustomChance`, `Cooldown`, `build_min`, `build_max`) VALUES
(23578, 0, 0, 0, 0, 0, 340, 3, 0, 0, 0, 0, 5875),
(26173, 0, 9, 16384, 0, 0, 262144, 3, 0, 0, 0, 0, 5875);

-- Cryptstalker Armor: the flat mana discount covers Raptor Strike, Mongoose
-- Bite, Carve, Multi-Shot, Aimed Shot and Steady Shot.
-- Ravenstalker Armor: the flat haste bonus applies to the Quick Shots and
-- Quick Strikes buffs triggered by Swift Aspects.
UPDATE `spell_template` SET `effectItemType1` = 77309546498
WHERE `entry` = 28751 AND `build` = 5875;
UPDATE `spell_template` SET `effectItemType1` = 17179869184
WHERE `entry` = 52603 AND `build` = 5875;

-- Permanent pet bonuses use the existing spell_pet_auras lifecycle, applying
-- on equip/summon and being removed immediately when the set aura is lost.
-- Keep the original child spells and their values; Cryptstalker's pet AP is 50.
UPDATE `spell_template`
SET `effectApplyAuraName1` = 4, `effectAmplitude1` = 0, `effectTriggerSpell1` = 0
WHERE `entry` IN (21926, 21928, 26176, 28756) AND `build` = 5875;

UPDATE `spell_template`
SET `attributes` = (`attributes` | 64), `durationIndex` = 21,
    `effectImplicitTargetA1` = 1
WHERE `entry` IN (21925, 21927, 29233, 28757) AND `build` = 5875;

UPDATE `spell_template` SET `effectImplicitTargetA2` = 1
WHERE `entry` IN (21925, 21927) AND `build` = 5875;
UPDATE `spell_template` SET `effectBasePoints1` = 49
WHERE `entry` = 28757 AND `build` = 5875;

-- The legacy effect override is applied after spell_template at startup.
UPDATE `spell_effect_mod`
SET `EffectBasePoints` = 49, `EffectImplicitTargetA` = 1
WHERE `Id` = 28757 AND `EffectIndex` = 0;

REPLACE INTO `spell_pet_auras` (`spell`, `pet`, `aura`) VALUES
(21926, 0, 21925), -- Giantstalker: stamina and resistances
(21928, 0, 21927), -- Dragonstalker: stamina and resistances
(26176, 0, 29233), -- Unseen Path: pet damage
(28756, 0, 28757); -- Cryptstalker: pet attack power

INSERT INTO `migrations` (`id`) VALUES ('20261224200100');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
