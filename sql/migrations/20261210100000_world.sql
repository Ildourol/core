DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261210100000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261210100000');
-- Add your query below.


-- Edge of Madness: one of the four bosses is always summonable. The 8-week
-- rotation left a day without any event (Wushoolay ends 06-09, Gri'lek
-- started 06-10) and a day with two (Hazza'rah starts 06-23); Turtle
-- force-starts Gri'lek in instance_zulgurub when none is active instead.
UPDATE `game_event` SET `start_time`='2020-06-09 09:00:01' WHERE `entry`=29 AND `start_time`='2020-06-10 09:00:01';


-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
