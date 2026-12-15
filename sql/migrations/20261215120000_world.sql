-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261215120000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261215120000');
-- Add your query below.

-- Populate 80856 (Twinkie Boomstick, Hunter Trainer) from 80855 (Clover Spinpistol)
INSERT IGNORE INTO npc_trainer (entry, spell, spellcost, reqskill, reqskillvalue, reqlevel, build_min, build_max)
SELECT 80856, spell, spellcost, reqskill, reqskillvalue, reqlevel, build_min, build_max
FROM npc_trainer
WHERE entry = 80855;

-- Populate 6707 (Fahrad, Grand Master Rogue) from 3401 (Shenthul)
INSERT IGNORE INTO npc_trainer (entry, spell, spellcost, reqskill, reqskillvalue, reqlevel, build_min, build_max)
SELECT 6707, spell, spellcost, reqskill, reqskillvalue, reqlevel, build_min, build_max
FROM npc_trainer
WHERE entry = 3401;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
