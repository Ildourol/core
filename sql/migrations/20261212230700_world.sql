DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261212230700');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261212230700');
-- Add your query below.


-- turtle-dump: on top
-- (A fix of Turtle's data that TortoiseWoW's world does not have: the dump
-- keeps Tortoise's rows, and a realm applies this migration after it.)
--
-- Recurring events run through 2037. The core never starts an event again
-- once its end has passed, and Turtle's rows end between 2025 and 2031:
-- Hourly Bells stopped in 2025, the Stranglethorn Fishing Extravaganza stops
-- on 1 January 2027, the holidays, Call to Arms and Edge of Madness in 2030
-- and 2031. Left alone: the hardcoded events (the core starts the fireworks
-- itself during New Year's Eve and the Lunar Festival), the Scourge Invasion
-- and the AQ War Effort, and the AQ Gate (83), which closes the Ruins and the
-- Temple of Ahn'Qiraj while it is active.
UPDATE `game_event`
SET `end_time` = '2037-12-31 23:59:59'
WHERE `end_time` < '2037-01-01'
AND `entry` IN
(
    1, 2, 7, 8, 9, 10, 11, 12, 14, 15, 16, 18, 19, 20, 21, 27, 28, 29,
    30, 31, 32, 34, 35, 36, 37, 38, 40, 41, 42, 45, 46, 47, 48, 49, 50,
    51, 78, 103, 110, 111, 112, 113, 114, 115, 152, 156, 158, 159, 160,
    163, 164
);

-- The July 4th Fireworks Spectacular started on 4 June, the date VMaNGOS
-- added it with.
UPDATE `game_event`
SET `start_time` = '2020-07-04 07:00:00'
WHERE `start_time` < '2020-07-01'
AND `entry` = 41;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
