-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261227002100');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261227002100');
-- Add your query below.

-- Thandol Span Attack Trigger (NPC 90974, GUID 328148):
-- Conditions::Meets() evaluates AND operand value3 FIRST (Conditions.cpp:179).
-- Put condition 85 (CONDITION_IS_PLAYER, value1=0) in value3 so pets fail
-- silently before condition 57011 (CONDITION_QUESTTAKEN, requires Player) runs.
UPDATE `conditions`
SET `value1` = 57011, `value2` = 57010, `value3` = 85
WHERE `condition_entry` = 57012;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
