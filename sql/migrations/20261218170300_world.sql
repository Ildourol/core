-- turtle-dump: on top
-- Issue #572: restore Moonfeather's second published spawn in Thalassian Highlands.
-- The existing donor spawn in 20261217121300 stays unchanged; this adds marker1
-- (Azeroth map 50.63, 15.85) at the converted world coordinates (3747.144, -1821.710).
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261218170300') THEN

INSERT INTO `creature`
    (`id`, `id2`, `id3`, `id4`, `id5`, `map`, `position_x`, `position_y`,
     `position_z`, `orientation`, `spawntimesecsmin`, `spawntimesecsmax`,
     `wander_distance`, `movement_type`)
SELECT 61789, 0, 0, 0, 0, 0, 3747.144, -1821.710, 7.251, 0.0,
       43200, 86400, 10, 1
FROM DUAL
WHERE EXISTS (SELECT 1 FROM `creature_template` WHERE `entry` = 61789)
  AND NOT EXISTS (
      SELECT 1 FROM `creature` AS c
      WHERE c.`map` = 0
        AND 61789 IN (c.`id`, c.`id2`, c.`id3`, c.`id4`, c.`id5`)
        AND ABS(c.`position_x` - 3747.144) < 1
        AND ABS(c.`position_y` + 1821.710) < 1
  );

INSERT INTO `migrations` (`id`) VALUES ('20261218170300');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
