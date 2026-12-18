-- turtle-dump: on top
-- Remove the stray Totemic Recall (47340) trainer rows from non-shaman trainers.
-- Keep the legitimate shaman trainer rows and all other class trainer data unchanged.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261218170400') THEN

DELETE t
FROM `npc_trainer` AS t
JOIN `creature_template` AS ct ON ct.`entry` = t.`entry`
WHERE t.`spell` = 47340
  AND ct.`trainer_class` <> 7;

INSERT INTO `migrations` (`id`) VALUES ('20261218170400');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
