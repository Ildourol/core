DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261211120000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261211120000');
-- Add your query below.


-- The Alah'Thalas Sentinel at Windrunner Pier (guid 2581365) stands on the
-- deck: Turtle's data seats it at z 10.31, 5.8 yards above the pier, whose
-- deck is at z 4.48 there. The other six Sentinels along the pier stand at
-- z 3.7 to 4.8.
UPDATE `creature` SET `position_z`=4.48 WHERE `guid`=2581365 AND `id`=61771 AND `position_z` > 10;


-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
