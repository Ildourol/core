-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261217100200') THEN

-- Restore the Withered Cross turn-in for After All This Time (41859) in Elwynn Forest.
-- Place a decorative cross beside it and one bouquet in front of each cross.
INSERT IGNORE INTO `gameobject`
(
    `guid`, `id`, `map`, `position_x`, `position_y`, `position_z`, `orientation`,
    `rotation0`, `rotation1`, `rotation2`, `rotation3`,
    `spawntimesecsmin`, `spawntimesecsmax`, `animprogress`, `state`, `spawn_flags`, `visibility_mod`
)
VALUES
    (5039001, 2020241, 0, -10050.358398, 182.596298, 28.061079, 2.244070, 0, 0, 0.9009852, 0.4338498, 300, 300, 100, 1, 0, 0),
    (5039002, 2001790, 0, -10051.091797, 181.866867, 28.034426, 2.267641, 0, 0, 0.9060356, 0.4232014, 300, 300, 100, 1, 0, 0),
    (5039003, 2003313, 0, -10050.545463, 182.830833, 28.061079, 2.244070, 0, 0, 0.9009852, 0.4338498, 300, 300, 100, 1, 0, 0),
    (5039004, 2003313, 0, -10051.284337, 182.096928, 28.034426, 2.267641, 0, 0, 0.9060356, 0.4232014, 300, 300, 100, 1, 0, 0);

-- Restore Zalsu the Wanderer, the quest giver and turn-in for The Farraki Ancient (41811).
INSERT IGNORE INTO `creature`
(
    `guid`, `id`, `map`, `position_x`, `position_y`, `position_z`, `orientation`,
    `spawntimesecsmin`, `spawntimesecsmax`, `wander_distance`, `movement_type`
)
VALUES
    (2806640, 62726, 1, -7433.459961, -2845.467529, 8.881819, 3.455438, 300, 300, 0, 2);

-- Walk between the two waypoints and pause at each end for quest interaction.
INSERT IGNORE INTO `creature_movement`
(
    `id`, `point`, `position_x`, `position_y`, `position_z`, `orientation`, `waittime`
)
VALUES
    (2806640, 1, -7433.459961, -2845.467529, 8.881819, 100, 2500),
    (2806640, 2, -7478.520020, -2860.092773, 9.209409, 100, 2500);

-- Restore Zalsu the Wanderer's greeting when players open his gossip menu.
INSERT IGNORE INTO `broadcast_text` (`entry`, `male_text`, `female_text`)
VALUES
    (6272601,
     'Something strange be hanging on the wind... Take a moment, and listen, you can hear it too, should you focus yourself.',
     'Something strange be hanging on the wind... Take a moment, and listen, you can hear it too, should you focus yourself.');

INSERT IGNORE INTO `npc_text` (`ID`, `BroadcastTextID0`, `Probability0`)
VALUES (6272601, 6272601, 1);

INSERT IGNORE INTO `gossip_menu` (`entry`, `text_id`)
VALUES (62726, 6272601);

UPDATE `creature_template`
SET `gossip_menu_id` = 62726
WHERE `entry` = 62726;

-- Restore Anna Lacroix's Syndicate reputation stock. The item templates enforce the purchase ranks.
INSERT IGNORE INTO `npc_vendor` (`entry`, `slot`, `item`, `maxcount`, `incrtime`, `itemflags`, `condition_id`)
VALUES
    -- Friendly, after the Syndicate Mask already in slot 0.
    (80946, 1, 55018, 0, 0, 0, 0),
    (80946, 2, 55019, 0, 0, 0, 0),
    (80946, 3, 55020, 0, 0, 0, 0),
    -- Honored.
    (80946, 4, 55021, 0, 0, 0, 0),
    (80946, 5, 55022, 0, 0, 0, 0),
    -- Revered.
    (80946, 6, 55023, 0, 0, 0, 0),
    (80946, 7, 55024, 0, 0, 0, 0),
    (80946, 8, 55025, 0, 0, 0, 0),
    -- Exalted.
    (80946, 9, 55028, 0, 0, 0, 0),
    (80946, 10, 55029, 0, 0, 0, 0),
    (80946, 11, 55030, 0, 0, 0, 0),
    (80946, 12, 55031, 0, 0, 0, 0);

INSERT INTO `migrations` (`id`) VALUES ('20261217100200');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
