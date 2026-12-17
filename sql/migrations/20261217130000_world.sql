-- turtle-dump: on top
-- Blackjack Rank 2 (14094): restore the proc event row missing from the world dump.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261217130000') THEN

DELETE FROM `spell_proc_event` WHERE `entry` = 14094 AND `build_min` = 0 AND `build_max` = 5875;
INSERT INTO `spell_proc_event`
    (`entry`, `SchoolMask`, `SpellFamilyName`, `SpellFamilyMask0`, `SpellFamilyMask1`, `SpellFamilyMask2`, `procFlags`, `procEx`, `ppmRate`, `CustomChance`, `Cooldown`, `build_min`, `build_max`)
VALUES
    (14094, 0, 8, 128, 128, 128, 0, 0, 0, 0, 0, 0, 5875);

INSERT INTO `migrations` (`id`) VALUES ('20261217130000');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
