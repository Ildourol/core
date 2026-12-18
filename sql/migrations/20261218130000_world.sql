-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261218130000') THEN

-- The Final Cut must cast Artisan Gemologist to teach Gemology (#681).
-- Keep the displayed reward spell as Gemology, as in Renewed Teachings.
UPDATE `quest_template`
SET `RewSpellCast` = 57550
WHERE `entry` = 41282 AND `RewSpell` = 57551 AND `RewSpellCast` = 57551;

INSERT INTO `migrations` (`id`) VALUES ('20261218130000');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
