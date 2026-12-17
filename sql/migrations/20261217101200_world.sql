-- turtle-dump: on top
-- Adapted from mserajnik-twow-pre-hardfork bab2dcc.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261217101200') THEN

UPDATE `npc_trainer`
SET `reqlevel` = 30
WHERE `reqlevel` = 25
AND `spell` = 47329;

UPDATE `npc_trainer`
SET `reqlevel` = 18
WHERE `reqlevel` = 38
AND `spell` = 6553;

UPDATE `npc_trainer`
SET `reqlevel` = 14
WHERE `reqlevel` = 54
AND `spell` = 1482;

UPDATE `npc_trainer`
SET `reqlevel` = 54
WHERE `reqlevel` = 58
AND `spell` = 47325;

UPDATE `npc_trainer`
SET `reqlevel` = 20
WHERE `reqlevel` = 60
AND `spell` = 47277;

INSERT INTO `migrations` (`id`) VALUES ('20261217101200');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
