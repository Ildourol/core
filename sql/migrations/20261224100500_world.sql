DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261224100500');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261224100500');
-- Add your query below.


-- Flare of Justice 181987 is summoned for 10 seconds by the script of
-- Stormwind Rendezvous (quest 6402). Tortoise's 20260821154713_world.sql added
-- eight permanent spawns at the coordinates of that script, so the flare
-- went off for everyone who came near the outer gate.
DELETE FROM `gameobject` WHERE `id` = 181987 AND `guid` IN (5041169, 5041245, 5041305, 5041484, 5041650, 5041830, 5041960, 5042061);


-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
