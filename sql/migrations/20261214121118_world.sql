DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261214121118');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261214121118');
-- Add your query below.

-- Skin change tokens (held back from the dump until the core had the script).
UPDATE `spell_template` SET `script_name`='spell_item_skin_change_token' WHERE `entry`='56053';

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
