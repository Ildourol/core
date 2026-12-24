-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261224100900') THEN

-- Todd Bolder (blacksmithing) and Cassie Copperlight (engineering) carry the
-- trainer flag (npc_flags & 16) but trainer_type 0 (class) with trainer_class 0,
-- so Creature::IsTrainerOf refuses every player. Make them profession trainers.
UPDATE `creature_template`
SET `trainer_type` = 2
WHERE `entry` IN (61277, 61438);

INSERT INTO `migrations` (`id`) VALUES ('20261224100900');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
