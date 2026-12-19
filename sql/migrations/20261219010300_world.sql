-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261219010300') THEN

-- Fix loot probabilities lost when references were expanded during the 1.18.1 import (issue #484).
-- Restore the original reference rows and parent-roll probabilities from sql/base.
-- Reference IDs below are absent after the preceding world migrations.

-- Ten equally likely rare world drops.
INSERT IGNORE INTO `reference_loot_template`
    (`entry`, `item`, `ChanceOrQuestChance`, `groupid`, `mincountOrRef`, `maxcount`, `condition_id`)
VALUES
    (30044, 2564, 0, 1, 1, 1, 0),
    (30044, 7734, 0, 1, 1, 1, 0),
    (30044, 13009, 0, 1, 1, 1, 0),
    (30044, 13030, 0, 1, 1, 1, 0),
    (30044, 13046, 0, 1, 1, 1, 0),
    (30044, 13065, 0, 1, 1, 1, 0),
    (30044, 13066, 0, 1, 1, 1, 0),
    (30044, 13085, 0, 1, 1, 1, 0),
    (30044, 13125, 0, 1, 1, 1, 0),
    (30044, 13139, 0, 1, 1, 1, 0);

-- Original wrapper used by creatures with a small world-drop chance.
INSERT IGNORE INTO `reference_loot_template`
    (`entry`, `item`, `ChanceOrQuestChance`, `groupid`, `mincountOrRef`, `maxcount`, `condition_id`)
VALUES
    (30105, 30044, 100, 0, -30044, 1, 0);

-- World drops used by raid bosses and Snowball (including event-gated recipes).
INSERT IGNORE INTO `reference_loot_template`
    (`entry`, `item`, `ChanceOrQuestChance`, `groupid`, `mincountOrRef`, `maxcount`, `condition_id`)
VALUES
    (30171, 1203, 0, 1, 1, 1, 0),
    (30171, 1973, 0, 1, 1, 1, 0),
    (30171, 2564, 0, 1, 1, 1, 0),
    (30171, 4696, 0, 1, 1, 1, 0),
    (30171, 5266, 0, 1, 1, 1, 0),
    (30171, 5267, 0, 1, 1, 1, 0),
    (30171, 6622, 0, 1, 1, 1, 0),
    (30171, 7734, 0, 1, 1, 1, 0),
    (30171, 7976, 0, 1, 1, 1, 0),
    (30171, 7991, 0, 1, 1, 1, 0),
    (30171, 8028, 0, 1, 1, 1, 0),
    (30171, 9402, 0, 1, 1, 1, 0),
    (30171, 10605, 0, 1, 1, 1, 0),
    (30171, 10608, 0, 1, 1, 1, 0),
    (30171, 11302, 0, 1, 1, 1, 0),
    (30171, 12698, 0, 1, 1, 1, 0),
    (30171, 12711, 0, 1, 1, 1, 0),
    (30171, 12717, 0, 1, 1, 1, 0),
    (30171, 12720, 0, 1, 1, 1, 0),
    (30171, 12728, 0, 1, 1, 1, 0),
    (30171, 13000, 0, 1, 1, 1, 0),
    (30171, 13001, 0, 1, 1, 1, 0),
    (30171, 13002, 0, 1, 1, 1, 0),
    (30171, 13003, 0, 1, 1, 1, 0),
    (30171, 13004, 0, 1, 1, 1, 0),
    (30171, 13006, 0, 1, 1, 1, 0),
    (30171, 13007, 0, 1, 1, 1, 0),
    (30171, 13008, 0, 1, 1, 1, 0),
    (30171, 13009, 0, 1, 1, 1, 0),
    (30171, 13013, 0, 1, 1, 1, 0),
    (30171, 13015, 0, 1, 1, 1, 0),
    (30171, 13030, 0, 1, 1, 1, 0),
    (30171, 13036, 0, 1, 1, 1, 0),
    (30171, 13040, 0, 1, 1, 1, 0),
    (30171, 13047, 0, 1, 1, 1, 0),
    (30171, 13053, 0, 1, 1, 1, 0),
    (30171, 13060, 0, 1, 1, 1, 0),
    (30171, 13066, 0, 1, 1, 1, 0),
    (30171, 13067, 0, 1, 1, 1, 0),
    (30171, 13070, 0, 1, 1, 1, 0),
    (30171, 13072, 0, 1, 1, 1, 0),
    (30171, 13073, 0, 1, 1, 1, 0),
    (30171, 13075, 0, 1, 1, 1, 0),
    (30171, 13077, 0, 1, 1, 1, 0),
    (30171, 13083, 0, 1, 1, 1, 0),
    (30171, 13085, 0, 1, 1, 1, 0),
    (30171, 13091, 0, 1, 1, 1, 0),
    (30171, 13096, 0, 1, 1, 1, 0),
    (30171, 13107, 0, 1, 1, 1, 0),
    (30171, 13111, 0, 1, 1, 1, 0),
    (30171, 13113, 0, 1, 1, 1, 0),
    (30171, 13116, 0, 1, 1, 1, 0),
    (30171, 13118, 0, 1, 1, 1, 0),
    (30171, 13120, 0, 1, 1, 1, 0),
    (30171, 13123, 0, 1, 1, 1, 0),
    (30171, 13125, 0, 1, 1, 1, 0),
    (30171, 13126, 0, 1, 1, 1, 0),
    (30171, 13130, 0, 1, 1, 1, 0),
    (30171, 13133, 0, 1, 1, 1, 0),
    (30171, 13135, 0, 1, 1, 1, 0),
    (30171, 13144, 0, 1, 1, 1, 0),
    (30171, 13146, 0, 1, 1, 1, 0),
    (30171, 14501, 0, 1, 1, 1, 0),
    (30171, 14509, 0, 1, 1, 1, 0),
    (30171, 14511, 0, 1, 1, 1, 0),
    (30171, 17413, 0, 1, 1, 1, 0),
    (30171, 17414, 0, 1, 1, 1, 0),
    (30171, 17682, 0, 1, 1, 1, 0),
    (30171, 17683, 0, 1, 1, 1, 0),
    (30171, 18600, 0, 1, 1, 1, 0),
    (30171, 22388, 0, 1, 1, 1, 78),
    (30171, 22389, 0, 1, 1, 1, 78),
    (30171, 22390, 0, 1, 1, 1, 78),
    (30171, 22393, 0, 1, 1, 1, 0),
    (30171, 22890, 0, 1, 1, 1, 0),
    (30171, 22891, 0, 1, 1, 1, 0);

-- Dire Maul class books and Foror's Compendium.
INSERT IGNORE INTO `reference_loot_template`
    (`entry`, `item`, `ChanceOrQuestChance`, `groupid`, `mincountOrRef`, `maxcount`, `condition_id`)
VALUES
    (30318, 18356, 0, 1, 1, 1, 0),
    (30318, 18357, 0, 1, 1, 1, 0),
    (30318, 18358, 0, 1, 1, 1, 0),
    (30318, 18359, 0, 1, 1, 1, 0),
    (30318, 18360, 0, 1, 1, 1, 0),
    (30318, 18361, 0, 1, 1, 1, 0),
    (30318, 18362, 0, 1, 1, 1, 0),
    (30318, 18363, 0, 1, 1, 1, 0),
    (30318, 18364, 0, 1, 1, 1, 0),
    (30318, 18401, 0, 1, 1, 1, 0);

-- Second independent world-drop reference used by raid bosses.
INSERT IGNORE INTO `reference_loot_template`
    (`entry`, `item`, `ChanceOrQuestChance`, `groupid`, `mincountOrRef`, `maxcount`, `condition_id`)
VALUES
    (30330, 30171, 100, 0, -30171, 1, 0);

-- Missing Gilneas equipment loot reference.
INSERT IGNORE INTO `reference_loot_template`
    (`entry`, `item`, `ChanceOrQuestChance`, `groupid`, `mincountOrRef`, `maxcount`, `condition_id`)
VALUES
    (30559, 61335, 0, 1, 1, 1, 0),
    (30559, 61336, 0, 1, 1, 1, 0),
    (30559, 61337, 0, 1, 1, 1, 0),
    (30559, 61338, 0, 1, 1, 1, 0),
    (30559, 61339, 0, 1, 1, 1, 0),
    (30559, 61596, 0, 1, 1, 1, 0),
    (30559, 61597, 0, 1, 1, 1, 0),
    (30559, 61598, 0, 1, 1, 1, 0);

-- Two independent Gilneas item rolls inside a single parent roll.
INSERT IGNORE INTO `reference_loot_template`
    (`entry`, `item`, `ChanceOrQuestChance`, `groupid`, `mincountOrRef`, `maxcount`, `condition_id`)
VALUES
    (30586, 61680, 50, 0, 1, 1, 0),
    (30586, 61681, 50, 0, 1, 1, 0);

-- Missing epic world-drop reference for Snowball.
INSERT IGNORE INTO `reference_loot_template`
    (`entry`, `item`, `ChanceOrQuestChance`, `groupid`, `mincountOrRef`, `maxcount`, `condition_id`)
VALUES
    (150112, 647, 0, 1, 1, 1, 0),
    (150112, 811, 0, 1, 1, 1, 0),
    (150112, 833, 0, 1, 1, 1, 0),
    (150112, 944, 0, 1, 1, 1, 0),
    (150112, 1168, 0, 1, 1, 1, 0),
    (150112, 1263, 0, 1, 1, 1, 0),
    (150112, 1443, 0, 1, 1, 1, 0),
    (150112, 1728, 0, 1, 1, 1, 0),
    (150112, 2099, 0, 1, 1, 1, 0),
    (150112, 2243, 0, 1, 1, 1, 0),
    (150112, 2244, 0, 1, 1, 1, 0),
    (150112, 2245, 0, 1, 1, 1, 0),
    (150112, 2246, 0, 1, 1, 1, 0),
    (150112, 2801, 0, 1, 1, 1, 0),
    (150112, 3475, 0, 1, 1, 1, 0),
    (150112, 14552, 0, 1, 1, 1, 0),
    (150112, 14553, 0, 1, 1, 1, 0),
    (150112, 14554, 0, 1, 1, 1, 0),
    (150112, 14555, 0, 1, 1, 1, 0),
    (150112, 14557, 0, 1, 1, 1, 0),
    (150112, 14558, 0, 1, 1, 1, 0),
    (150112, 20698, 0, 1, 1, 1, 0),
    (150112, 60782, 0, 1, 1, 1, 0),
    (150112, 60784, 0, 1, 1, 1, 0),
    (150112, 80793, 0, 1, 1, 1, 0);

-- Diseased Wolf and Entropic Horror: preserve the shared ten-item group and restore its parent chance.
UPDATE `creature_loot_template`
SET `ChanceOrQuestChance` = 0.01
WHERE `entry` IN (1817, 9879) AND `item` = 901185 AND `groupid` = 0 AND `mincountOrRef` = -901185;

-- Infernal Bodyguard has a different original parent chance for the same shared group.
UPDATE `creature_loot_template`
SET `ChanceOrQuestChance` = 0.025
WHERE `entry` = 7135 AND `item` = 901185 AND `groupid` = 0 AND `mincountOrRef` = -901185;

-- Restore the original 2% class-book roll for Zevrim, Hydrospawn and Pusillin.
UPDATE `creature_loot_template`
SET `ChanceOrQuestChance` = 2
WHERE `entry` IN (11490, 13280, 14354) AND `item` = 901175 AND `groupid` = 0 AND `mincountOrRef` = -901175;

-- Nefarian and Onyxia share reference 901303; only Nefarian lost its original 0.05% parent chance.
UPDATE `creature_loot_template`
SET `ChanceOrQuestChance` = 0.05
WHERE `entry` = 11583 AND `item` = 901303 AND `groupid` = 0 AND `mincountOrRef` = -901303;

-- Restore the original parent rolls for five direct world-drop groups, Alzzin's books,
-- the Dragons of Nightmare and the two independent 76-item rolls for each raid boss.
INSERT IGNORE INTO `creature_loot_template`
    (`entry`, `item`, `ChanceOrQuestChance`, `groupid`, `mincountOrRef`, `maxcount`, `condition_id`)
VALUES
    (6503, 30105, 0.025, 0, -30105, 1, 0),
    (7048, 30105, 0.01, 0, -30105, 1, 0),
    (8596, 30105, 0.01, 0, -30105, 1, 0),
    (14283, 30105, 0.01, 0, -30105, 1, 0),
    (15751, 30105, 0.025, 0, -30105, 1, 0),
    (11492, 30318, 2, 0, -30318, 1, 0),
    (11583, 30171, 0.05, 0, -30171, 1, 0),
    (11583, 30330, 0.05, 0, -30330, 1, 0),
    (2000146, 30105, 0.05, 0, -30105, 1, 0),
    (2000146, 30171, 0.05, 0, -30171, 1, 0),
    (2000146, 30330, 0.05, 0, -30330, 1, 0),
    (2000147, 30105, 0.05, 0, -30105, 1, 0),
    (2000147, 30171, 0.05, 0, -30171, 1, 0),
    (2000147, 30330, 0.05, 0, -30330, 1, 0),
    (2000148, 30105, 0.05, 0, -30105, 1, 0),
    (2000148, 30171, 0.05, 0, -30171, 1, 0),
    (2000148, 30330, 0.05, 0, -30330, 1, 0),
    (2000149, 30105, 0.05, 0, -30105, 1, 0),
    (2000149, 30171, 0.05, 0, -30171, 1, 0),
    (2000149, 30330, 0.05, 0, -30330, 1, 0);

-- Remove only the flattened groups replaced by the parent rolls above.
DELETE FROM `creature_loot_template`
WHERE (`entry` = 6503 AND `groupid` = 6)
   OR (`entry` = 7048 AND `groupid` = 8)
   OR (`entry` = 8596 AND `groupid` = 11)
   OR (`entry` = 14283 AND `groupid` = 10)
   OR (`entry` = 15751 AND `groupid` = 7)
   OR (`entry` = 11492 AND `groupid` = 6)
   OR (`entry` = 11583 AND `groupid` IN (4, 7))
   OR (`entry` IN (2000146, 2000147, 2000148, 2000149) AND `groupid` IN (4, 5, 9));

-- Restore the 6% shared parent roll for Rusted Pocket Watch and Torn Handkerchief.
-- Both items independently have a 50% chance inside the reference, so each has a 3% chance per kill.
INSERT IGNORE INTO `creature_loot_template`
    (`entry`, `item`, `ChanceOrQuestChance`, `groupid`, `mincountOrRef`, `maxcount`, `condition_id`)
VALUES
    (61227, 30586, 6, 0, -30586, 1, 0),
    (61365, 30586, 6, 0, -30586, 1, 0),
    (61388, 30586, 6, 0, -30586, 1, 0),
    (61389, 30586, 6, 0, -30586, 1, 0),
    (61390, 30586, 6, 0, -30586, 1, 0),
    (61391, 30586, 6, 0, -30586, 1, 0),
    (61394, 30586, 6, 0, -30586, 1, 0),
    (61417, 30586, 6, 0, -30586, 1, 0),
    (61418, 30586, 6, 0, -30586, 1, 0),
    (61419, 30586, 6, 0, -30586, 1, 0),
    (61420, 30586, 6, 0, -30586, 1, 0),
    (61421, 30586, 6, 0, -30586, 1, 0),
    (61422, 30586, 6, 0, -30586, 1, 0),
    (61423, 30586, 6, 0, -30586, 1, 0),
    (2000254, 30586, 6, 0, -30586, 1, 0),
    (2000265, 30586, 6, 0, -30586, 1, 0);

DELETE FROM `creature_loot_template`
WHERE `entry` IN (61227, 61365, 61388, 61389, 61390, 61391, 61394, 61417, 61418, 61419, 61420, 61421, 61422, 61423, 2000254, 2000265)
  AND `item` IN (61680, 61681) AND `groupid` = 0;

INSERT INTO `migrations` (`id`) VALUES ('20261219010300');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
