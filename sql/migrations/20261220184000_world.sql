-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261220184000') THEN

-- A zero override inherits the spell's proc flags. Preserve the proc event
-- rows, including their school, family, hit conditions and cooldowns.
UPDATE `spell_proc_event` AS p
JOIN `spell_template` AS s
  ON s.`entry` = p.`entry`
 AND s.`build` = (
     SELECT MAX(v.`build`) FROM `spell_template` AS v
     WHERE v.`entry` = p.`entry` AND v.`build` <= 5875
 )
SET p.`procFlags` = 0
WHERE p.`entry` IN (28809, 41358, 41360, 51774, 51777, 51778, 51782,
                    51795, 51797, 52882, 52897, 52938, 52981)
  AND p.`build_min` = 0 AND p.`build_max` = 5875
  AND p.`procFlags` <> 0 AND p.`procFlags` = s.`procFlags`;

INSERT INTO `migrations` (`id`) VALUES ('20261220184000');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
