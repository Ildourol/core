-- turtle-dump: on top
-- Adapted from mserajnik-twow-pre-hardfork 46aecdc.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261217101700') THEN

-- Without the stable master flag (8192), Duln Ashtotem (63054) does not open
-- the stable.
UPDATE `creature_template`
SET `npc_flags` = `npc_flags` | 8192
WHERE `entry` = 63054;

INSERT INTO `migrations` (`id`) VALUES ('20261217101700');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
