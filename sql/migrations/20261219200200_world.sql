-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261219200200') THEN

-- Use the two existing Moonfeather spawns. A shared pool keeps just one alive.
INSERT IGNORE INTO `pool_template` (`entry`, `max_limit`, `description`)
SELECT 61789, 1, 'Moonfeather'
WHERE 2 = (
    SELECT COUNT(*) FROM `creature`
    WHERE `id` = 61789 AND `map` = 0
      AND ((ABS(`position_x` - 3747.144) < 1 AND ABS(`position_y` + 1821.710) < 1)
        OR (ABS(`position_x` - 3919.982422) < 1 AND ABS(`position_y` + 2016.841675) < 1))
);

INSERT IGNORE INTO `pool_creature` (`guid`, `pool_entry`, `chance`, `description`)
SELECT c.`guid`, p.`entry`, 0, 'Moonfeather'
FROM `creature` AS c
JOIN `pool_template` AS p ON p.`entry` = 61789 AND p.`max_limit` = 1 AND p.`description` = 'Moonfeather'
WHERE c.`id` = 61789 AND c.`map` = 0
  AND ((ABS(c.`position_x` - 3747.144) < 1 AND ABS(c.`position_y` + 1821.710) < 1)
    OR (ABS(c.`position_x` - 3919.982422) < 1 AND ABS(c.`position_y` + 2016.841675) < 1));

INSERT INTO `migrations` (`id`) VALUES ('20261219200200');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
