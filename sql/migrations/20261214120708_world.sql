DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261214120708');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261214120708');
-- Add your query below.

-- The illusion items (held back from the dump until the core had the script).
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31960';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31961';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31962';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31963';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31964';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31965';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31966';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31967';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31968';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31969';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31970';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31971';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31972';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31973';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31974';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31975';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31976';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31977';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31978';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31979';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31980';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31981';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31982';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31983';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31984';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31985';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31986';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='31987';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='50910';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='50911';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='50912';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='50913';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='50914';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='50915';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='50916';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='50917';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='50918';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='50919';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='50920';
UPDATE `spell_template` SET `script_name`='spell_item_illusion' WHERE `entry`='50921';

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
