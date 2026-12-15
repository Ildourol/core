-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261215114000');
IF v = 0 THEN
START TRANSACTION;
INSERT INTO `migrations` VALUES ('20261215114000');
-- Add your query below.

-- WTI-007: Spell 26180 (Huhuran Wyvern Sting) had unused 'spell_hunter_wyvern_sting' in Turtle world DB.
UPDATE `spell_template` SET `script_name` = 'spell_huhuran_wyvern_sting' WHERE `entry` = 26180 AND (`script_name` = '' OR `script_name` IS NULL OR `script_name` = 'spell_hunter_wyvern_sting');

-- WTI-007: Re-bind item_invasion_sigil on item 100035 to match InvasionItemScript in mod-twow-invasions.
UPDATE `item_template` SET `script_name` = 'item_invasion_sigil' WHERE `entry` = 100035 AND (`script_name` = '' OR `script_name` IS NULL);

-- End of migration.
COMMIT;
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
