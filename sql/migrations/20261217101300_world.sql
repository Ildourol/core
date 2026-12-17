-- turtle-dump: on top
-- Adapted from mserajnik-twow-pre-hardfork 2ffa85a.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261217101300') THEN

-- Grizzie the Enforcer teaches Plate Mail at level 40.
INSERT IGNORE INTO `npc_trainer`
    (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`)
VALUES (80104, 7109, 22000, 0, 0, 40);

INSERT INTO `migrations` (`id`) VALUES ('20261217101300');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
