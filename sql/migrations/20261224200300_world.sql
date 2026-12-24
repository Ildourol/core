-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261224200300') THEN

-- Port of herzeleid1337 6f7ab92 (Druid PvE set bonuses, Moonfire duration
-- and world data), adapted to VMaNGOS schema:
--   20261221010000, 20261222160136, 20261222163800, 20261222183343,
--   20261222183911.
-- VMaNGOS has no spell_affect table: the 64-bit class masks live in
-- spell_template.effectItemTypeN (effectId 0 -> effectItemType1), and
-- spell_template rows are selected by build = 5875. spell_proc_event uses
-- the build_min/build_max key (Cooldown is in milliseconds; all values here
-- are zero), and areatrigger_teleport uses the patch column instead of
-- required_phase.
-- Skipped: 20261222184350 (12 Moonwhisper Coast Z fixes, already ported as
-- 20261224100600), and 20261222185942 / 20261222191343 (fishing skill and
-- loot data already covered by 20261213150850, 20261216140552 and
-- 20261216141831).

-- Druid raid set bonuses. Keep the original ability effects and family flags;
-- only the set modifiers, their triggered spells and script bindings change.

-- Stormrage Regalia 3p and Dreamwalker Harness 6p: use the custom modifier
-- on the mana regeneration and Bear Form health effects respectively.
UPDATE `spell_template` SET `effectItemType1` = 549755813888
WHERE `entry` = 52326 AND `build` = 5875;

UPDATE `spell_template` SET `effectItemType1` = 8796093022208
WHERE `entry` = 52364 AND `build` = 5875;

UPDATE `spell_template`
SET `script_name` = 'spell_druid_owlkin_frenzy_regen'
WHERE `entry` IN (45735, 51428, 51429) AND `build` = 5875;

-- Cenarion Harness: roll on successfully spent Ferocious Bite combo points.
-- Rip shares the old target-trigger mask. The frenzy lasts for five attacks.
UPDATE `spell_template`
SET `effectApplyAuraName1` = 4, `effectItemType1` = 0,
    `effectTriggerSpell1` = 0, `attributesEx` = (`attributesEx` & ~1048576),
    `attributesEx4` = (`attributesEx4` & ~2),
    `script_name` = 'spell_druid_set_cleanup'
WHERE `entry` = 52352 AND `build` = 5875;

UPDATE `spell_template` SET `durationIndex` = 21
WHERE `entry` = 52353 AND `build` = 5875;

-- Frenzied Defense is synchronized with the actual regeneration aura.
-- Astral Shower is granted at the end of each successful Moonfire cast.
-- Aviana's Torrent is calculated from Hurricane's actual periodic damage.
UPDATE `spell_template`
SET `effectApplyAuraName1` = 4, `procFlags` = 0, `effectTriggerSpell1` = 0
WHERE `entry` IN (52330, 52341, 52357) AND `build` = 5875;

UPDATE `spell_template` SET `script_name` = 'spell_druid_frenzied_defense'
WHERE `entry` = 52357 AND `build` = 5875;

UPDATE `spell_template` SET `script_name` = 'spell_druid_moonfire_set_bonus'
WHERE `entry` IN (8921, 8924, 8925, 8926, 8927, 8928, 8929, 9833, 9834, 9835)
  AND `build` = 5875;

UPDATE `spell_template` SET `script_name` = 'spell_druid_thorned_bulwark'
WHERE `entry` = 52328 AND `build` = 5875;

UPDATE `spell_template` SET `script_name` = 'spell_druid_cenarion_blessing'
WHERE `entry` = 52325 AND `build` = 5875;

-- Dreamwalker Regalia 2p: award Lesser Innervate after Innervate has actually
-- been applied (or refreshed) on a different friendly target. The passive
-- aura itself stays passive; the script on Innervate grants it.
UPDATE `spell_template` SET `script_name` = 'spell_druid_lesser_innervate'
WHERE `entry` = 29166 AND `build` = 5875;

UPDATE `spell_template`
SET `effectApplyAuraName1` = 4, `procFlags` = 0,
    `effectTriggerSpell1` = 0, `script_name` = ''
WHERE `entry` = 52333 AND `build` = 5875;

UPDATE `spell_template` SET `script_name` = 'spell_druid_equilibrium_bonus'
WHERE `entry` = 52335 AND `build` = 5875;

-- Blooming Bud spends a charge only when direct damage actually reaches the
-- bearer. Its fixed set heal has no bonus-healing coefficient.
UPDATE `spell_template` SET `script_name` = 'spell_druid_blooming_bud'
WHERE `entry` = 52348 AND `build` = 5875;

UPDATE `spell_template` SET `effectBonusCoefficient1` = 0
WHERE `entry` = 52347 AND `build` = 5875;

-- Cenarion Regalia 8p: retain the base 150 heal and add a modest 10%
-- bonus-healing coefficient to Cenarion Blessing.
UPDATE `spell_template` SET `effectBonusCoefficient1` = 0.10
WHERE `entry` = 52324 AND `build` = 5875;

UPDATE `spell_template`
SET `script_name` = 'spell_druid_improved_attacks', `procChance` = 100
WHERE `entry` = 52360 AND `build` = 5875;

UPDATE `spell_template` SET `script_name` = 'spell_druid_sharpened_claws'
WHERE `entry` = 52368 AND `build` = 5875;

UPDATE `spell_template` SET `script_name` = 'spell_druid_set_cleanup'
WHERE `entry` = 52372 AND `build` = 5875;

-- Improved Attacks adds 15 percentage points of critical strike chance.
UPDATE `spell_template` SET `effectApplyAuraName2` = 107
WHERE `entry` = 52359 AND `build` = 5875;

-- Genesis Raiment uses the normal total healing multiplier for Healing Touch.
UPDATE `spell_template`
SET `effectApplyAuraName1` = 112, `effectMiscValue1` = 52345,
    `effectItemType1` = 32, `effectBasePoints1` = 9
WHERE `entry` = 52345 AND `build` = 5875;

-- The Healing Touch script refunds 30% of the actual paid mana cost after
-- a critical heal. Remove the obsolete base-mana-cost proc.
UPDATE `spell_template` SET `procFlags` = 0, `script_name` = ''
WHERE `entry` = 28719 AND `build` = 5875;

DELETE FROM `spell_proc_event`
WHERE `entry` IN (28719, 52330, 52333, 52341, 52352, 52357)
  AND `build_min` = 0 AND `build_max` = 5875;

-- Explicit proc conditions for the remaining set auras. Balance skill-line
-- checks and the separate bleed chances are evaluated in their aura scripts.
REPLACE INTO `spell_proc_event`
(`entry`, `SchoolMask`, `SpellFamilyName`, `SpellFamilyMask0`, `SpellFamilyMask1`,
 `SpellFamilyMask2`, `procFlags`, `procEx`, `ppmRate`, `CustomChance`, `Cooldown`,
 `build_min`, `build_max`) VALUES
(52325, 0, 0, 0, 0, 0, 87040, 65536, 0, 0, 0, 0, 5875),          -- Cenarion Blessing: landed Balance casts
(52328, 0, 0, 0, 0, 0, 349184, 65536, 0, 0, 0, 0, 5875),         -- Thorned Bulwark: Balance crits checked by script
(52335, 0, 7, 2097154, 0, 0, 327680, 3, 0, 0, 0, 0, 5875),       -- Equilibrium: Moonfire / Insect Swarm damage
(52349, 0, 7, 8589934592, 0, 0, 16384, 3, 0, 0, 0, 0, 5875),     -- Blooming Bud: Swiftmend
(52353, 0, 0, 0, 0, 0, 4, 65536, 0, 0, 0, 0, 5875),              -- Frenzy: consume a charge on each auto attack
(52360, 0, 7, 0, 0, 0, 262160, 3, 0, 0, 0, 0, 5875),             -- Improved Attacks: Rake / Rip damage
(52366, 0, 7, 137438953472, 0, 0, 16, 589824, 0, 0, 0, 0, 5875), -- Grizzled Hide: Savage Bite cast end
(52368, 0, 7, 0, 0, 0, 262160, 3, 0, 0, 0, 0, 5875);             -- Sharpened Claws: Claw / Rake / Shred

-- Aviana's Torrent: bind each learned Hurricane rank to the accumulator.
-- Use the existing bonus spell as a per-caster Nature DoT with a ten-second
-- damage pool. The triggering damage has already been scaled; avoid applying
-- damage modifiers a second time, but retain normal Nature immunity/absorbs.
UPDATE `spell_template` SET `script_name` = 'spell_druid_hurricane_set_bonus'
WHERE `entry` IN (16914, 17401, 17402) AND `build` = 5875;

UPDATE `spell_template`
SET `script_name` = 'spell_druid_avianas_torrent_damage',
    `effect1` = 6, `effectImplicitTargetA1` = 6, `effectImplicitTargetB1` = 0,
    `effectRadiusIndex1` = 0, `effectApplyAuraName1` = 3,
    `effectAmplitude1` = 1000, `effectRealPointsPerLevel1` = 0,
    `effectBonusCoefficient1` = 0, `effectBasePoints1` = 0,
    `durationIndex` = 1, `rangeIndex` = 13, `channelInterruptFlags` = 0,
    `attributesEx3` = (`attributesEx3` | 536870912 | 262144 | 128 | 65536),
    `attributesEx4` = (`attributesEx4` | 256)
WHERE `entry` = 52338 AND `build` = 5875;

-- Moonfire: rank 1 lasts 9 seconds; ranks 2 through 10 last 18 seconds.
-- SpellDuration.dbc entries 105 and 85 contain those durations.
UPDATE `spell_template` SET `durationIndex` = 105
WHERE `entry` = 8921 AND `build` = 5875;

UPDATE `spell_template` SET `durationIndex` = 85
WHERE `entry` IN (8924, 8925, 8926, 8927, 8928, 8929, 9833, 9834, 9835)
  AND `build` = 5875;

-- spell_mod is loaded after spell_template. Clear any legacy duration
-- override for these ranks while preserving their other modifiers.
UPDATE `spell_mod` SET `DurationIndex` = -1
WHERE `Id` IN (8921, 8924, 8925, 8926, 8927, 8928, 8929, 9833, 9834, 9835);

-- Restore the missing page links for the six books sold by Trevor Melain (issue #689).
UPDATE `page_text`
SET `next_page` = CASE
    WHEN `entry` IN (50762, 50771, 50786, 50819, 50837, 50854) THEN 0
    ELSE `entry` + 1
END
WHERE `entry` BETWEEN 50758 AND 50762 -- The Nobles of Northwind
   OR `entry` BETWEEN 50763 AND 50771 -- The Greatest Minds of Azeroth - Gnomish Inventors
   OR `entry` BETWEEN 50772 AND 50786 -- The Hag of the Woods
   OR `entry` BETWEEN 50809 AND 50819 -- Sir Edrin Vellas - Beginnings
   OR `entry` BETWEEN 50820 AND 50837 -- Sir Edrin Vellas - Trials
   OR `entry` BETWEEN 50838 AND 50854; -- Sir Edrin Vellas - Legacy

-- Tower of Karazhan: require the Upper Karazhan Tower Key (61234) on entry.
-- CONDITION_ITEM also checks the player's keyring.
DELETE FROM `conditions` WHERE `condition_entry` = 61234;
INSERT INTO `conditions` (`condition_entry`, `type`, `value1`, `value2`, `value3`, `value4`, `flags`) VALUES
(61234, 2, 61234, 1, 0, 0, 0);

-- Link the missing entrance and exit teleports for Tower of Karazhan (map 814).
-- The exit lands on the bridge outside the upper door, clear of the entrance trigger.
DELETE FROM `areatrigger_teleport` WHERE `id` IN (5340, 5341);
INSERT INTO `areatrigger_teleport` (`id`, `patch`, `name`, `message`, `required_level`, `required_condition`, `target_map`, `target_position_x`, `target_position_y`, `target_position_z`, `target_orientation`) VALUES
(5340, 0, 'Tower of Karazhan - Entrance', 'You must be part of a Raid group, at least level 60 and have the Upper Karazhan Tower Key to enter.', 60, 61234, 814, -11048.2, -1985.84, 101.574, 2.1964),
(5341, 0, 'Tower of Karazhan - Exit', '', 0, 0, 0, -11033.6, -2005.54, 93.417, 5.4835);

INSERT INTO `migrations` (`id`) VALUES ('20261224200300');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
