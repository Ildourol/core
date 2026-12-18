-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261218130300') THEN

-- Correct the 10x trainer-cost typos for Pyroblast rank 6 (13015) and Mortal Strike rank 2 (21555).
-- Applies to every trainer row for the spell, including Naela Trance (1459), whose class-0 trainer
-- entry was excluded by the donor's class filter but teaches the same spell at the same reqlevel.
UPDATE `npc_trainer`
SET `spellcost` = 1400
WHERE `spell` = 13015 AND `spellcost` <> 1400;

UPDATE `npc_trainer`
SET `spellcost` = 2000
WHERE `spell` = 21555 AND `spellcost` <> 2000;

INSERT INTO `migrations` (`id`) VALUES ('20261218130300');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
