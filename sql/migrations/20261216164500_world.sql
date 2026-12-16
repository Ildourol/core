-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261216164500');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261216164500');
-- Add your query below.

-- High Elf (race 10) Hunter (class 3) erroneously starts with spell 671 (Language Darnassian / skill 113).
-- SkillRaceClassInfo.dbc excludes High Elf from skill 113; High Elves only start with Common (668) and Thalassian (813).
DELETE FROM `playercreateinfo_spell` WHERE `race` = 10 AND `class` = 3 AND `Spell` = 671;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
