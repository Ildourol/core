-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261227173300');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261227173300');
-- Add your query below.

-- PLAN-052: Restore the 6 SAFE_NO_CONFLICT empty vendors.
-- 1650 Terry Palin (provenance: upstream base + 20221016093616:1989).
INSERT IGNORE INTO `npc_vendor` (`entry`, `slot`, `item`, `maxcount`, `incrtime`, `itemflags`, `condition_id`) VALUES
    (1650, 1, 4470, 0, 0, 0, 0);

-- 4555 Eleanor Rusk (provenance: upstream base template 455502, 30 rows).
INSERT IGNORE INTO `npc_vendor` (`entry`, `slot`, `item`, `maxcount`, `incrtime`, `itemflags`, `condition_id`) VALUES
    (4555, 0, 159, 0, 0, 0, 0),
    (4555, 0, 1179, 0, 0, 0, 0),
    (4555, 0, 1205, 0, 0, 0, 0),
    (4555, 0, 1645, 0, 0, 0, 0),
    (4555, 0, 1708, 0, 0, 0, 0),
    (4555, 0, 8766, 0, 0, 0, 0),
    (4555, 0, 2512, 0, 0, 0, 0),
    (4555, 0, 2515, 0, 0, 0, 0),
    (4555, 0, 2516, 0, 0, 0, 0),
    (4555, 0, 2519, 0, 0, 0, 0),
    (4555, 0, 2946, 0, 0, 0, 0),
    (4555, 0, 2947, 0, 0, 0, 0),
    (4555, 0, 3030, 0, 0, 0, 0),
    (4555, 0, 3033, 0, 0, 0, 0),
    (4555, 0, 3107, 0, 0, 0, 0),
    (4555, 0, 3108, 0, 0, 0, 0),
    (4555, 0, 3111, 0, 0, 0, 0),
    (4555, 0, 3131, 0, 0, 0, 0),
    (4555, 0, 3135, 0, 0, 0, 0),
    (4555, 0, 3137, 0, 0, 0, 0),
    (4555, 0, 4470, 0, 0, 0, 0),
    (4555, 0, 4471, 0, 0, 0, 0),
    (4555, 0, 4496, 0, 0, 0, 0),
    (4555, 0, 4497, 0, 0, 0, 0),
    (4555, 0, 4498, 0, 0, 0, 0),
    (4555, 0, 5048, 0, 0, 0, 0),
    (4555, 0, 11284, 0, 0, 0, 0),
    (4555, 0, 11285, 0, 0, 0, 0),
    (4555, 0, 15326, 0, 0, 0, 0),
    (4555, 0, 15327, 0, 0, 0, 0);

INSERT IGNORE INTO `npc_vendor` (`entry`, `slot`, `item`, `maxcount`, `incrtime`, `itemflags`, `condition_id`) VALUES
    (50638, 0, 17196, 0, 0, 0, 0),
    (50638, 0, 17194, 0, 0, 0, 0),
    (50638, 0, 21236, 0, 0, 0, 0),
    (50638, 0, 21254, 0, 0, 0, 0),
    (50638, 0, 21240, 0, 0, 0, 0),
    (50638, 0, 21235, 0, 0, 0, 0),
    (50638, 0, 22324, 0, 0, 0, 0),
    (50638, 0, 21721, 0, 0, 0, 0),
    (50638, 0, 17200, 0, 0, 0, 0),
    (50638, 0, 17201, 0, 0, 0, 0);

INSERT IGNORE INTO `npc_vendor` (`entry`, `slot`, `item`, `maxcount`, `incrtime`, `itemflags`, `condition_id`) VALUES
    (50640, 0, 21215, 0, 0, 0, 0),
    (50640, 0, 17407, 0, 0, 0, 0),
    (50640, 0, 8950, 0, 0, 0, 0),
    (50640, 0, 21030, 0, 0, 0, 0),
    (50640, 0, 17405, 0, 0, 0, 0);

INSERT IGNORE INTO `npc_vendor` (`entry`, `slot`, `item`, `maxcount`, `incrtime`, `itemflags`, `condition_id`) VALUES
    (50647, 0, 17402, 0, 0, 0, 0),
    (50647, 0, 2888, 0, 0, 0, 0),
    (50647, 0, 17222, 0, 0, 0, 0),
    (50647, 0, 19222, 0, 0, 0, 0);

INSERT IGNORE INTO `npc_vendor` (`entry`, `slot`, `item`, `maxcount`, `incrtime`, `itemflags`, `condition_id`) VALUES
    (50650, 0, 5859, 0, 0, 0, 0);

-- PLAN-030: Restore ONLY the 6 missing parent loot rows
-- (provenance: upstream TortoiseWoW 20260813194016_world.sql).
-- Do not touch 61364/61365/61388-61391/61417/61424-61426.
INSERT IGNORE INTO `creature_loot_template` (`entry`, `item`, `ChanceOrQuestChance`, `groupid`, `mincountOrRef`, `maxcount`, `condition_id`) VALUES
    (50112, 150112, 100, 0, -150112, 1, 0),
    (50112, 30171, 100, 1, -30171, 2, 0),
    (61376, 30559, 0.27, 0, -30559, 1, 0),
    (61377, 30559, 0.27, 0, -30559, 1, 0),
    (61378, 30559, 0.27, 0, -30559, 1, 0),
    (61379, 30559, 0.27, 0, -30559, 1, 0);

UPDATE `creature_template`
SET `loot_id` = `entry`
WHERE `entry` IN (61376, 61377, 61378, 61379)
  AND `loot_id` = 0;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
