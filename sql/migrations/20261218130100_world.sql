-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261218130100') THEN

-- Restore Cho'Rush's priest, shaman and mage staves (#620, Turtle PR #621).
INSERT INTO `creature_equip_template` (`entry`, `probability`, `item1`, `item2`, `item3`)
SELECT `sets`.`entry`, 1, `sets`.`item1`, 0, 0
FROM (
    SELECT 12070 AS `entry`, 2176 AS `item1`
    UNION ALL SELECT 12071, 17113
    UNION ALL SELECT 12072, 14618
) AS `sets`
WHERE NOT EXISTS (
    SELECT 1 FROM `creature_equip_template` AS `existing`
    WHERE `existing`.`entry` = `sets`.`entry`
);

INSERT INTO `migrations` (`id`) VALUES ('20261218130100');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
