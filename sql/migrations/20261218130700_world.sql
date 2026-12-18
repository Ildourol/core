-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261218130700') THEN

-- Restore Maris Granger's default greeting. Her event greetings use separate conditions.
INSERT INTO `gossip_menu` (`entry`, `text_id`, `script_id`, `condition_id`)
SELECT 9020, 1208, 0, 0
WHERE NOT EXISTS (
    SELECT 1 FROM `gossip_menu` WHERE `entry` = 9020 AND `text_id` = 1208
);

INSERT INTO `migrations` (`id`) VALUES ('20261218130700');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
