-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261219192000') THEN

-- Regalia of Faith (4): reduce the running cooldown after a critical Mind Blast.
-- The cast script has the actual hit result and can synchronize the client category cooldown.
UPDATE `spell_template`
SET `effectApplyAuraName1` = 4, `effectTriggerSpell1` = 0, `procFlags` = 0,
    `script_name` = ''
WHERE `entry` = 51780;

DELETE FROM `spell_proc_event` WHERE `build_max` = 5875 AND `entry` = 51780;
UPDATE `spell_template` SET `script_name` = 'spell_priest_rapid_mind_blasting'
WHERE `entry` IN (8092, 8102, 8103, 8104, 8105, 8106, 10945, 10946, 10947);

-- Vestments of Faith (6): reduce actual healing threat independently of spell family.
UPDATE `spell_template`
SET `effectApplyAuraName1` = 4, `effectItemType1` = 0, `effectMiscValue1` = 0
WHERE `entry` = 28808;


-- Attire of Faith (2): both interval and duration are halved so the tick count
-- and total periodic damage remain the same. Apply both modifiers only to Holy Fire.
UPDATE `spell_template` SET `effectItemType1` = 8796093022208 WHERE `entry` = 52889 AND `build` <= 5875;
UPDATE `spell_template` SET `effectItemType2` = 8796093022208 WHERE `entry` = 52889 AND `build` <= 5875;

INSERT INTO `migrations` (`id`) VALUES ('20261219192000');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
