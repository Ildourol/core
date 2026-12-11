DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261211100000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261211100000');
-- Add your query below.


-- Dreamroarer's Sleepwalk (a charm) is not cast on hardcore characters:
-- Turtle's cast flag 0x400, held back until the core knew it.
UPDATE `creature_ai_scripts` SET `datalong2`=1025 WHERE `id`=1249702 AND `delay`=0 AND `command`=15 AND `datalong`=20668 AND `datalong2`=1;


-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
