-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261224200200') THEN

-- Wave 5: herzeleid1337 aaee30b
-- (20261220210315, 20261220235513, 20261221000001).
-- VMaNGOS has no spell_affect table: the 64-bit class masks live in
-- spell_template.effectItemTypeN (effectId 0/1/2 -> effectItemType1/2/3).

-- Warlock PvE set bonuses. Changes are restricted to the set auras and
-- their exclusive trigger spells, except for attaching the set-aware scripts.

-- Implements of Unspoken Names: all damage from the summoned pet is increased
-- by 5%. The old modifiers only affected its physical damage passive.
UPDATE `spell_template`
SET `effect1` = 134, `effectApplyAuraName1` = 79,
    `effectMiscValue1` = 127, `effectItemType1` = 0,
    `effectRadiusIndex1` = 28, `effectImplicitTargetA1` = 1,
    `effect2` = 0, `effectApplyAuraName2` = 0, `effectItemType2` = 0,
    `effectMiscValue2` = 0, `effectBasePoints2` = 0, `effectBaseDice2` = 0,
    `effectDieSides2` = 0, `script_name` = 'spell_warlock_unspoken_pet_damage'
WHERE `entry` = 26118 AND `build` = 5875;

-- Demoniac's Threads: trigger half a Corruption tick on successful application.
-- The trigger already has the snapshotted caster bonuses in its custom damage.
UPDATE `spell_template`
SET `effectApplyAuraName1` = 4, `effectTriggerSpell1` = 0, `procFlags` = 0
WHERE `entry` = 24486 AND `build` = 5875;
DELETE FROM `spell_proc_event`
WHERE `entry` = 24486 AND `build_min` = 0 AND `build_max` = 5875;

UPDATE `spell_template`
SET `effectBonusCoefficient1` = 0, `customFlags` = (`customFlags` | 16),
    `attributesEx2` = (`attributesEx2` | 536870912),
    `attributesEx3` = (`attributesEx3` | 65536)
WHERE `entry` = 51769 AND `build` = 5875;

UPDATE `spell_template` SET `script_name` = 'spell_warlock_demoniac_corruption'
WHERE `entry` IN (172, 6222, 6223, 7648, 11671, 11672, 25311) AND `build` = 5875;

-- Demonic Ally: maintain the original pet stats through the pet aura lifecycle,
-- so they are restored on summon and removed immediately on unequip.
UPDATE `spell_template`
SET `effectApplyAuraName1` = 4, `effectAmplitude1` = 0, `effectTriggerSpell1` = 0
WHERE `entry` IN (21741, 21922) AND `build` = 5875;

UPDATE `spell_template`
SET `attributes` = (`attributes` | 64), `durationIndex` = 21,
    `effectImplicitTargetA1` = 1, `effectImplicitTargetA2` = 1
WHERE `entry` IN (21740, 21921) AND `build` = 5875;
UPDATE `spell_effect_mod` SET `EffectImplicitTargetA` = 1
WHERE `Id` IN (21740, 21921) AND `EffectIndex` = 1;

REPLACE INTO `spell_pet_auras` (`spell`, `pet`, `aura`) VALUES
(21741, 0, 21740),
(21922, 0, 21921);

-- Doomcaller's Raiment: modify direct and periodic Immolate damage after
-- spell power is included, instead of modifying the base effect values.
UPDATE `spell_template`
SET `effectMiscValue1` = 0,
    `effect2` = 6, `effectApplyAuraName2` = 108,
    `effectBasePoints2` = 4, `effectBaseDice2` = 1, `effectDieSides2` = 1,
    `effectImplicitTargetA2` = 1, `effectMiscValue2` = 22, `effectItemType2` = 4
WHERE `entry` = 26116 AND `build` = 5875;

-- Plagueheart Raiment: the threat modifier covers Corruption, Immolate,
-- Curse of Agony and Siphon Life (the latter uses bit 32).
-- 4294968326 combines the donor's client modifier (1030) with spell_affect
-- effectId 1 in VMaNGOS's single 64-bit effectItemType2 mask.
UPDATE `spell_template` SET `effectItemType2` = 4294968326
WHERE `entry` = 28746 AND `build` = 5875;

-- Life Tap's 12% discount must apply to the complete health cost. The Life
-- Tap script reads this dummy aura and retains the undiscounted mana gain.
UPDATE `spell_template`
SET `effectApplyAuraName1` = 4, `effectMiscValue1` = 0, `effectItemType1` = 0
WHERE `entry` = 28830 AND `build` = 5875;

-- Lifeforce: allow the Warlock family through bit 39, excluding Life Tap.
-- Apply the buff after a successful Life Tap and consume it through the normal
-- cost modifier, instead of using two independent proc events.
UPDATE `spell_template` SET `procFlags` = 0
WHERE `entry` IN (52607, 52608) AND `build` = 5875;
DELETE FROM `spell_proc_event`
WHERE `entry` IN (52607, 52608) AND `build_min` = 0 AND `build_max` = 5875;
UPDATE `spell_template` SET `effectItemType1` = 1099511365631
WHERE `entry` = 52608 AND `build` = 5875;

-- Nathrezim Attire: Siphon Life is periodic leech. Restore the mana after
-- actual leech damage and separately attempt to drain it from the target.
UPDATE `spell_template`
SET `effectApplyAuraName1` = 4, `effectTriggerSpell1` = 0, `procFlags` = 0,
    `effectMiscValue2` = 22
WHERE `entry` = 52628 AND `build` = 5875;
DELETE FROM `spell_proc_event`
WHERE `entry` = 52628 AND `build_min` = 0 AND `build_max` = 5875;
UPDATE `spell_template` SET `effectItemType2` = 4294967296
WHERE `entry` = 52628 AND `build` = 5875;

UPDATE `spell_template` SET `script_name` = 'spell_warlock_nathrezim_siphon_life'
WHERE `entry` IN (18265, 18879, 18880, 18881) AND `build` = 5875;

-- Subjugation: retain the player Shadow Bolt/Searing Pain modifier, and
-- expose the pet critical damage bonus on the owner for both pet and charm.
UPDATE `spell_template`
SET `effect2` = 6, `effectApplyAuraName2` = 4, `effectMiscValue2` = 0,
    `effectImplicitTargetA2` = 1, `effectRadiusIndex2` = 0
WHERE `entry` = 52624 AND `build` = 5875;

-- Felfire: all successful direct Fire and Shadow damage may proc the debuff.
-- Its periodic script casts both dedicated damage spells once per tick.
UPDATE `spell_template`
SET `effectItemType1` = 0, `procFlags` = 69632, `script_name` = 'spell_warlock_felfire_proc'
WHERE `entry` = 52630 AND `build` = 5875;

REPLACE INTO `spell_proc_event`
(`entry`, `SchoolMask`, `SpellFamilyName`, `SpellFamilyMask0`, `SpellFamilyMask1`,
 `SpellFamilyMask2`, `procFlags`, `procEx`, `ppmRate`, `CustomChance`, `Cooldown`,
 `build_min`, `build_max`) VALUES
(52630, 36, 0, 0, 0, 0, 69632, 3, 0, 0, 0, 0, 5875);

UPDATE `spell_template` SET `script_name` = 'spell_warlock_felfire'
WHERE `entry` = 52633 AND `build` = 5875;

UPDATE `spell_template`
SET `effectBonusCoefficient1` = 0, `attributesEx3` = (`attributesEx3` | 65536)
WHERE `entry` IN (52631, 52632) AND `build` = 5875;

-- Frostfire Vestments (8 pieces): Rift Feedback affects direct single-target
-- damage spells and Arcane Missiles. Match the client modifier mask to the server's target
-- restrictions (Fireball, Fire Blast, Scorch, Frostbolt, Pyroblast, Frostfire
-- Bolt, Arcane Surge, Arcane Rupture and Arcane Missiles).
-- Donor spell_affect effectId 0 mask 12891195443, verified from aaee30b.
UPDATE `spell_template` SET `effectItemType1` = 12891195443
WHERE `entry` = 52590 AND `build` = 5875;

-- Nemesis Attire (5 pieces): retain the client duration modifier for both
-- Corruption and Siphon Life. The server applies it directly to aura duration.
-- 4294967298 combines the donor's client modifier (2) with spell_affect
-- effectId 0 in VMaNGOS's single 64-bit effectItemType1 mask.
UPDATE `spell_template`
SET `effectApplyAuraName1` = 107, `effectMiscValue1` = 1,
    `effectBasePoints1` = 2999, `effectBaseDice1` = 1, `effectDieSides1` = 1,
    `effectItemType1` = 4294967298
WHERE `entry` = 52601 AND `build` = 5875;

-- Nemesis Attire (8 pieces): the Drain Soul script rolls the proc only on
-- damage dealt. The Corruption script consumes its buff when the DoT is
-- successfully applied or refreshed, modifying the full damage snapshot.
UPDATE `spell_template` SET `procFlags` = 0, `procChance` = 8
WHERE `entry` = 52626 AND `build` = 5875;
UPDATE `spell_template` SET `procFlags` = 0
WHERE `entry` = 52627 AND `build` = 5875;
DELETE FROM `spell_proc_event`
WHERE `entry` IN (52626, 52627) AND `build_min` = 0 AND `build_max` = 5875;

-- Doomcaller's Attire (3 pieces): keep the client modifier for Curse of Agony.
-- The server now applies the percentage to the complete ramped tick.
UPDATE `spell_template`
SET `effectBasePoints1` = 4, `effectBaseDice1` = 1, `effectDieSides1` = 1,
    `effectMiscValue1` = 22, `effectItemType1` = 1024
WHERE `entry` = 52655 AND `build` = 5875;

-- Felheart Attire (5 pieces): Phantom Pain receives 8% spell power per proc.
UPDATE `spell_template`
SET `effectBonusCoefficient1` = 0.08
WHERE `entry` = 52610 AND `build` = 5875;

-- Nathrezim Raiment (5 pieces): each Shadow and Fire component of Felfire
-- receives 8.5% of the corresponding spell power per tick.
UPDATE `spell_template`
SET `effectBonusCoefficient1` = 0.085
WHERE `entry` IN (52631, 52632) AND `build` = 5875;

INSERT INTO `migrations` (`id`) VALUES ('20261224200200');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
