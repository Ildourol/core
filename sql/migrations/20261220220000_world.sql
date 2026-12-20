-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261220220000') THEN

-- Endless Quiver and Piercing Shots use their scripted proc conditions.
UPDATE `spell_template`
SET `script_name` = 'spell_hunter_endless_quiver', `effectItemType1` = 0
WHERE `entry` IN (51517, 51518) AND `build_min` = 0 AND `build_max` = 5875;

DELETE FROM `spell_proc_event`
WHERE `entry` IN (51518, 51513) AND `build_min` = 0 AND `build_max` = 5875;
REPLACE INTO `spell_proc_event`
(`entry`, `SchoolMask`, `SpellFamilyName`, `SpellFamilyMask0`, `SpellFamilyMask1`, `SpellFamilyMask2`,
 `procFlags`, `procEx`, `ppmRate`, `CustomChance`, `Cooldown`, `build_min`, `build_max`) VALUES
(51517, 0, 9, 0, 0, 0, 0, 3, 0, 0, 0, 0, 5875),
(51512, 0, 9, 0, 0, 0, 0, 2, 0, 0, 0, 0, 5875);

UPDATE `spell_template`
SET `script_name` = 'spell_hunter_piercing_shots_damage',
    `attributesEx3` = (`attributesEx3` | 536870912 | 262144),
    `attributesEx4` = (`attributesEx4` | 256)
WHERE `entry` = 51514 AND `build_min` = 0 AND `build_max` = 5875;

-- Pet trainers should teach pet abilities only. Remove the Hunter lessons
-- imported onto the pet trainers without touching any other trainer records.
DELETE nt FROM `npc_trainer` AS nt
JOIN `creature_template` AS ct ON ct.`entry` = nt.`entry`
WHERE ct.`entry` IN (543, 2878, 2879, 3306, 3545, 3620, 3622, 3624, 3688, 3698, 4320,
                     10086, 10088, 10089, 10090, 60488, 61629, 62949)
  AND ct.`trainer_type` = 3 AND ct.`trainer_class` = 3
  AND ct.`build_min` = 0 AND ct.`build_max` = 5875
  AND nt.`build_min` = 0 AND nt.`build_max` = 5875
  AND nt.`spell` IN (1563, 20931, 20932, 20933, 20934, 20935,
                     47296, 51502, 51503, 51504, 51505, 51506,
                     47319, 47320, 47321, 47322, 47323, 47338, 52417, 52418);

-- Heartclaw (template 61630) is a quest NPC, not a trainer.
UPDATE `creature_template`
SET `npc_flags` = `npc_flags` & ~16
WHERE `entry` = 61630 AND `build_min` = 0 AND `build_max` = 5875;
DELETE FROM `npc_trainer` WHERE `entry` = 61630 AND `build_min` = 0 AND `build_max` = 5875;

INSERT INTO `migrations` (`id`) VALUES ('20261220220000');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
