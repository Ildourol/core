-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261224101100') THEN

-- T-imothy be677aa2 (Penqle gameplay reports): genuinely missing world rows.
-- #428: the Starbreeze Village water barrel intersects the building geometry,
-- causing false line-of-sight failures when players try to loot it.
UPDATE `gameobject`
SET `position_y` = 446.778
WHERE `guid` = 49614 AND `id` = 3658;

-- #302: Daghelm exists, but the original coordinate causes the 1.18.1 client
-- to cull his model.  Moving the spawn one centimetre preserves placement and
-- invalidates the bad culling boundary.
UPDATE `creature`
SET `position_x` = 1850.30
WHERE `guid` = 2583278 AND `id` = 61982;

-- #423: server-side profession association for Shining Copper Cuffs.  The
-- corresponding client SkillLineAbility.dbc row must also be present for the
-- craft to appear in the profession window.  VMaNGOS's skill_line_ability
-- table carries `build` (5875 for every Tortoise row); add it explicitly.
REPLACE INTO `skill_line_ability`
    (`id`, `build`, `skill_id`, `spell_id`, `race_mask`, `class_mask`, `req_skill_value`,
     `superseded_by_spell`, `learn_on_get_skill`, `max_value`, `min_value`, `req_train_points`)
VALUES
    (36598, 5875, 755, 41335, 0, 0, 1, 0, 0, 120, 100, 0);

INSERT INTO `migrations` (`id`) VALUES ('20261224101100');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
