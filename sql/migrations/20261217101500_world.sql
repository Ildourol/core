-- turtle-dump: on top
-- Adapted from mserajnik-twow-pre-hardfork bab2dcc.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261217101500') THEN

UPDATE `npc_trainer`
SET `spellcost` = 34000
WHERE `spellcost` = 50000
AND `spell` = 47380;

INSERT INTO `migrations` (`id`) VALUES ('20261217101500');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
