DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261211170000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261211170000');
-- Add your query below.


-- turtle-dump: on top
-- (A fix of Turtle's data that TortoiseWoW's world does not have: the dump
-- keeps Tortoise's rows, and a realm applies this migration after it.)
--
-- Trainers: profession ranks, Mail and Plate Mail ask for their level again
-- (Apprentice 5, Journeyman 10, Expert 20, Artisan 35, armor 40, Elixir of
-- Fortitude 25). TortoiseWoW's trainer rebuild (20260508064255_world.sql)
-- left `reqlevel` at 0 for them, and their teaching spells have no level of
-- their own, so a level 1 character could learn them. The levels are those
-- of TortoiseWoW's base data. Reshift is new in 1.18 and has no row there:
-- 60, as TortoiseWoW's 1.18.0 patch notes say.
-- TortoiseWoW issue #565; the profession levels as in Michael Serajnik's fork.
UPDATE `npc_trainer` SET `reqlevel` = 5 WHERE `reqlevel` = 0 AND `spell` IN (2020, 2155, 2275, 2551, 3911, 4039, 7414, 15991, 30219);
UPDATE `npc_trainer` SET `reqlevel` = 10 WHERE `reqlevel` = 0 AND `spell` IN (2021, 2154, 2280, 2373, 2582, 3412, 3912, 4040, 7415, 30223);
UPDATE `npc_trainer` SET `reqlevel` = 20 WHERE `reqlevel` = 0 AND `spell` IN (3465, 3539, 3568, 3571, 3812, 3913, 4041, 7416, 30225);
UPDATE `npc_trainer` SET `reqlevel` = 25 WHERE `reqlevel` = 0 AND `spell` IN (3178);
UPDATE `npc_trainer` SET `reqlevel` = 35 WHERE `reqlevel` = 0 AND `spell` IN (9786, 10249, 10663, 10769, 11612, 11994, 12181, 12657, 13921, 18631, 18632, 30227);
UPDATE `npc_trainer` SET `reqlevel` = 40 WHERE `reqlevel` = 0 AND `spell` IN (7109, 8738);
UPDATE `npc_trainer` SET `reqlevel` = 60 WHERE `reqlevel` = 0 AND `spell` IN (47380);

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
