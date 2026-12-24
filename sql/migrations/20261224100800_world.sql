-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261224100800') THEN

-- Restore limited vendor stock (maxcount 1, not 2) for the residual rows that
-- differ from Turtle 1.18.1 and donor herzeleid1337 f0358da2
-- (sql/database_updates/20260813110328_world.sql). The incrtime of each row
-- already matches Turtle 1.18.1, so only maxcount changes.
UPDATE `npc_vendor` SET `maxcount` = 1 WHERE `entry` = 958 AND `item` = 954;
UPDATE `npc_vendor` SET `maxcount` = 1 WHERE `entry` = 1316 AND `item` = 1711;
UPDATE `npc_vendor` SET `maxcount` = 1 WHERE `entry` = 1316 AND `item` = 2290;
UPDATE `npc_vendor` SET `maxcount` = 1 WHERE `entry` = 1669 AND `item` = 4788;
UPDATE `npc_vendor` SET `maxcount` = 1 WHERE `entry` = 2805 AND `item` = 954;
UPDATE `npc_vendor` SET `maxcount` = 1 WHERE `entry` = 2805 AND `item` = 1711;
UPDATE `npc_vendor` SET `maxcount` = 1 WHERE `entry` = 2805 AND `item` = 2290;
UPDATE `npc_vendor` SET `maxcount` = 1 WHERE `entry` = 3682 AND `item` = 4766;
UPDATE `npc_vendor` SET `maxcount` = 1 WHERE `entry` = 4878 AND `item` = 1711;
UPDATE `npc_vendor` SET `maxcount` = 1 WHERE `entry` = 9551 AND `item` = 11304;
UPDATE `npc_vendor` SET `maxcount` = 1 WHERE `entry` = 14847 AND `item` = 4421;
UPDATE `npc_vendor` SET `maxcount` = 1 WHERE `entry` = 14847 AND `item` = 4424;
UPDATE `npc_vendor` SET `maxcount` = 1 WHERE `entry` = 14847 AND `item` = 13443;

INSERT INTO `migrations` (`id`) VALUES ('20261224100800');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
