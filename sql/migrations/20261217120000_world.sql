-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261217120000') THEN

-- Earthfury Battlegear: include Earth Shield and give Purge its own family bit
-- so the mana reduction does not extend to other members of CF_SHAMAN_MISC1.
UPDATE `spell_template`
SET `spellFamilyFlags` = `spellFamilyFlags` | 18014398509481984,
    `script_name` = 'spell_shaman_purge'
WHERE `entry` IN (370, 8012);

UPDATE `spell_template`
SET `effectItemType1` = 18015501124891704
WHERE `entry` = 51837;

-- Earthfury Garb and The Earthshatterer: apply the linked aura only while the matching shield is up.
UPDATE `spell_template`
SET `effectApplyAuraName1` = 4, `effectTriggerSpell1` = 0, `procFlags` = 0,
    `script_name` = 'spell_shaman_shield_set'
WHERE `entry` IN (51867, 28821);

UPDATE `spell_template` SET `effectItemType1` = 0 WHERE `entry` = 28821;
UPDATE `spell_template` SET `script_name` = '' WHERE `entry` IN (18350, 28820);
UPDATE `spell_template`
SET `attributes` = `attributes` | 64, `effect2` = 0, `effectTriggerSpell2` = 0
WHERE `entry` = 28820;

-- The Ten Storms: two extra charges for Lightning Shield, Earth Shield and
-- the castable Water Shield auras (which use CF_SHAMAN_WATER_SHIELD_EFFECT).
UPDATE `spell_template`
SET `effectItemType1` = 9895604651008
WHERE `entry` = 51892;

-- Restrict damage procs to their spell families. Each Shock Mastery effect has
-- its own mask, aligned with the damage bonus spell in the corresponding slot.
REPLACE INTO `spell_proc_event`
    (`entry`, `SchoolMask`, `SpellFamilyName`, `SpellFamilyMask0`, `SpellFamilyMask1`, `SpellFamilyMask2`, `procFlags`, `procEx`, `ppmRate`, `CustomChance`, `Cooldown`, `build_min`, `build_max`)
VALUES
    (51840, 0, 11, 1048576,       0,          0,         65536, 0, 0, 0,   0, 0, 5875),
    (51868, 0, 11, 2416967681,    0,          0,         65536, 0, 0, 100, 0, 0, 5875),
    (51870, 0, 11, 1,             0,          0,         65536, 0, 0, 0,   0, 0, 5875),
    (51844, 0, 11, 4398046511104, 0,          0,         16,    0, 0, 0,   0, 0, 5875),
    (51846, 0, 11, 2199023255552, 0,          0,         16,    0, 0, 0,   0, 0, 5875),
    (51855, 0, 11, 1048576,       268435456,  2147483648, 69632, 0, 0, 0,   0, 0, 5875),
    (51856, 0, 11, 6597069766656, 0,          0,         16,    0, 0, 0,   0, 0, 5875);

UPDATE `spell_template` SET `script_name` = 'spell_shaman_ten_storms_shield' WHERE `entry` = 51868;
UPDATE `spell_template` SET `script_name` = 'spell_shaman_ten_storms_lightning_bolt' WHERE `entry` = 51870;
UPDATE `spell_template` SET `script_name` = 'spell_shaman_shock_cooldown_reset' WHERE `entry` = 51856;
UPDATE `spell_template`
SET `script_name` = 'spell_shaman_echoed_thunder', `procFlags` = 20
WHERE `entry` = 51843;

-- The extra strikes use a percentage of the original hit. Apply the amount
-- as fixed damage without rolling another critical, miss or resistance.
UPDATE `spell_template`
SET `attributesEx2` = `attributesEx2` | 536870912,
    `attributesEx3` = `attributesEx3` | 537198592,
    `attributesEx4` = `attributesEx4` | 257,
    `customFlags` = `customFlags` | 16
WHERE `entry` IN (51842, 51869);
UPDATE `spell_template` SET `attributesEx4` = `attributesEx4` | 16 WHERE `entry` = 51869;

-- Earthshatterer's Garb: Searing Bolt has a cast time. The Magma Totem
-- passive casts instantly from a periodic trigger, which needs its own mod.
UPDATE `spell_template`
SET `spellFamilyName` = 11, `spellFamilyFlags` = `spellFamilyFlags` | 4
WHERE `entry` IN (8188, 10582, 10583, 10584);
UPDATE `spell_template`
SET `effectItemType1` = 1073741824,
    `effect2` = 6, `effectImplicitTargetA2` = 1, `effectApplyAuraName2` = 107,
    `effectBasePoints2` = -401, `effectBaseDice2` = 1, `effectDieSides2` = 1,
    `effectMiscValue2` = 19, `effectItemType2` = 4
WHERE `entry` = 51887;

-- Gift of the Gathering Storm: use the successful-dispel hook. Remove the
-- haste buff when the next cast completes, after its cast time was computed.
UPDATE `spell_template`
SET `effectApplyAuraName1` = 4, `effectTriggerSpell1` = 0
WHERE `entry` = 52701;
UPDATE `spell_template` SET `effectItemType1` = 0 WHERE `entry` = 52701;
UPDATE `spell_template`
SET `auraInterruptFlags` = `auraInterruptFlags` | 65536, `procFlags` = 0, `procCharges` = 0
WHERE `entry` = 52702;

-- The Chain Lightning script covers every player rank. The existing set spell
-- still supplies the additional jump and the two-piece jump multiplier.
UPDATE `spell_template` SET `script_name` = 'spell_shaman_chain_lightning'
WHERE `spellFamilyName` = 11 AND (`spellFamilyFlags` & 2) <> 0 AND `name` = 'Chain Lightning';

UPDATE `spell_template` SET `script_name` = 'spell_shaman_elemental_shell' WHERE `entry` = 51847;
UPDATE `spell_template` SET `script_name` = 'spell_shaman_elemental_mastery' WHERE `entry` = 16166;
UPDATE `spell_template` SET `script_name` = 'spell_shaman_stormwolfs_cunning' WHERE `entry` = 51890;

INSERT INTO `migrations` (`id`) VALUES ('20261217120000');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
