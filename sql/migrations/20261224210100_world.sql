-- turtle-dump: on top
--
-- Wave 8 read-only world-DB warning cleanup audit (2026-12-24).
-- Placeholder migration ID: 20261224210100.
--
-- ACTIVE STATEMENTS: only the 11 behavior-neutral spell_proc_event.procFlags
-- cleanups. For each spell, spell_template.procFlags (593 build Spell.dbc
-- equivalent) already equals the value stored in spell_proc_event.procFlags.
-- SpellMgr::LoadSpellProcEvents() marks those rows as redundant; in
-- UnitAuraProcHandler.cpp a zero spell_proc_event.procFlags falls back to
-- spellProto->procFlags, so the effective proc mask is identical. All other
-- columns in these rows (school/family masks, procEx, etc.) are preserved.
--
-- Everything else from the live startup/runtime warnings is intentionally
-- NOT changed and is documented below with evidence.
--
--   * Spell 14094 (Blackjack rank 2): intentional Turtle data restored by
--     20261217130000_world.sql (upstream TortoiseWoW 20260504214035_world.sql,
--     #604). SpellMgr rejects non-first-rank rows without ppm, so this row is
--     ignored at load and 14076's proc event is propagated to 14094 anyway.
--   * reference_loot_template 30559 (8 Gilneas rares: 61335-61339, 61596-61598)
--     and 150112 (25 epic world drops including Turtle items 60782/60784/80793):
--     no *_loot_template has mincountOrRef = -30559/-150112; both row sets were
--     deliberately restored by 20261219010300_world.sql ("Missing Gilneas
--     equipment loot reference" / "Missing epic world-drop reference for
--     Snowball"). Do not delete without deciding whether to restore parents.
--   * Empty vendors: 80238 (Joalar Solar, innkeeper, flags 135), 1650
--     (Terry Palin, flags 7), 91292 (Tarlo Farcrack, flags 16391), 92182
--     (Explorer Fangosh, flags 7) and live-log extra 60786 (Tarral Holk,
--     flags 7) have no npc_vendor rows and vendor_id=0. 1650 originally had
--     npc_vendor item 4470 (Simple Wood) in Turtle base; 80238 could use the
--     existing innkeeper template 1500112. Stock/flag changes alter behavior;
--     leave for maintainer decision.
--   * FindScriptTargets 188502/404401: EventAI range scripts (event_type 9,
--     0..5 yd) casting spell on target_type=4 (random hostile from threat list)
--     with data_flags=8 (abort on failure). Failure is runtime selection of no
--     eligible threat target (alive/attackable/melee-spell range), not missing
--     DB script rows.
--   * FindScriptTargets 1625414: movement template 16254 point 14 schedules a
--     dl=5 salute at Guard Didier (16226); point 15 is reached immediately and
--     its script 1625415 dl=2 despawns Guard Didier, so the dl=5 target no
--     longer exists. Timing defect, not a missing row.
--   * RNDBOT541050: realmd.account id=60, 0 characters, absent from
--     characters.tortoise_bots_pool_account (212 registry rows vs 213 RNDBOT
--     accounts). Pool intentionally ignores it; enroll or remove outside world
--     SQL.

DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261224210100') THEN

-- 23578 Detect Weakness        (procFlags 340)
-- 26173 Striker's Arcane Shot  (procFlags 262144)
-- 52325 Cenarion Blessing      (procFlags 87040)
-- 52335 Equilibrium            (procFlags 327680)
-- 52349 Blooming Bud           (procFlags 16384)
-- 52353 Frenzy                 (procFlags 4)
-- 52366 Grizzled Hide          (procFlags 16)
-- 52563 Nightblade             (procFlags 4112)
-- 52592 Reality Fracture       (procFlags 65536)
-- 52596 Mirror Magic           (procFlags 65536)
-- 52630 Felfire Punishment     (procFlags 69632)
UPDATE `spell_proc_event`
SET `procFlags` = 0
WHERE `entry` IN (23578, 26173, 52325, 52335, 52349, 52353, 52366, 52563, 52592, 52596, 52630)
  AND `build_min` = 0 AND `build_max` = 5875
  AND `procFlags` <> 0;

INSERT INTO `migrations` (`id`) VALUES ('20261224210100');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
