DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261210020000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261210020000');
-- Add your query below.


-- TortoiseWoW's talent specs: talent points beyond the level's, and the specs
-- saved at the Goblin Brainwashing Device (spec 1 to 4), as Tortoise stores them.
ALTER TABLE `characters`
  ADD COLUMN `extra_bonus_talent_count` int(10) unsigned NOT NULL DEFAULT 0 AFTER `custom_flags`;

CREATE TABLE IF NOT EXISTS `character_spell_dual_spec` (
  `guid` int(10) unsigned NOT NULL DEFAULT 0 COMMENT 'Global Unique Identifier',
  `spell` int(10) unsigned NOT NULL DEFAULT 0 COMMENT 'Spell Identifier',
  `spec` tinyint(3) unsigned NOT NULL DEFAULT 1 COMMENT 'saved spec, 1 to 4',
  PRIMARY KEY (`guid`, `spell`, `spec`),
  KEY `idx_spell` (`spell`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8 ROW_FORMAT=DYNAMIC;


-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
