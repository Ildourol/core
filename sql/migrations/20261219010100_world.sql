-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261219010100') THEN

-- Restore Bloodsail Buccaneers reputation loss for quest 9259.
-- Core migration 20261211150000 fixed the other 99 quests whose signs were lost
-- in 20260507165648_world.sql, but omitted this Bloodsail row.
UPDATE `quest_template`
SET `RewRepValue2` = -`RewRepValue2`
WHERE `RewRepFaction2` = 87 AND `entry` = 9259 AND `RewRepValue2` = 500;

INSERT INTO `migrations` (`id`) VALUES ('20261219010100');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
