DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261216142401');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261216142401');
-- Add your query below.


-- turtle-dump: on top
-- (The dump keeps broadcast_text 4137's emote at 25; a realm applies this migration after it.)
--
-- VMaNGOS added this line on 2026-12-15 to its migration 20261204135142,
-- which the world dump of 11 December already contains, so a realm built
-- from the dump never runs it. (Blastmaster Emi Shortfuse's "Fire in the
-- hole!": the emote comes from the script, not from the text.)
UPDATE `broadcast_text` SET `emote_id1`=0 WHERE `entry`=4137;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
