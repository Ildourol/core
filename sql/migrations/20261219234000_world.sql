-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261219234000') THEN

-- Bloodvine Garb (3): accept melee-classified Judgement of Righteousness and
-- Judgement of Command in addition to the original harmful spell procs.
UPDATE `spell_template`
SET `procFlags` = `procFlags` | 16, `script_name` = 'spell_item_blood_plague'
WHERE `entry` = 45501;

INSERT INTO `migrations` (`id`) VALUES ('20261219234000');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
