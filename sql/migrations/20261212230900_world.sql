DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261212230900');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261212230900');
-- Add your query below.


-- turtle-dump: on top
-- (A fix of Turtle's data that TortoiseWoW's world does not have: the dump
-- keeps Tortoise's rows, and a realm applies this migration after it.)
--
-- 69 spawns of 35 NPCs that TortoiseWoW's world has templates, quests, wares
-- and trainer lists for, but no spawn: the vendors and the pet trainer of
-- Alah'Thalas, the Darkgrovel warlock trainers, Pargan Starstrider, quest
-- givers, quartermasters, rares of the Grim Reaches, Northwind and Moonwhisper
-- Coast, and Bao Mao in the six starting towns. Michael Serajnik took them
-- from Capybara Paradise's map of the original server; its pins carry no
-- height or facing, so those come from the terrain or the navigation mesh,
-- and an NPC with another one within 30 yards faces the nearest. Fifteen of
-- them get their equipment: TortoiseWoW's templates name it, but the rows
-- were missing, so the template points at its own entry again.

-- From 20261112194300_world.sql of Michael Serajnik's fork.
-- The positions and the equipment follow Capybara Paradise, whose map pins
-- carry no height or facing. The heights come from the server's terrain or
-- navigation mesh. Where another NPC stands within 30 yards, the new one faces
-- the nearest, leaving out critters, elites, and training dummies.
DELETE FROM `creature`
WHERE `guid` IN
(
    2590699, 2591348, 2591420, 2591481, 2593033, 2595996, 2597374, 2597823,
    2597826, 2589646, 2589647, 2597680
);

INSERT INTO `creature`
(
    `guid`,
    `id`,
    `id2`,
    `id3`,
    `id4`,
    `map`,
    `position_x`,
    `position_y`,
    `position_z`,
    `orientation`,
    `spawntimesecsmin`,
    `spawntimesecsmax`,
    `wander_distance`,
    `health_percent`,
    `mana_percent`,
    `movement_type`,
    `spawn_flags`,
    `visibility_mod`
)
VALUES
(2590699, 62638, 0, 0, 0, 0, -954.13, -3526.35, 56.94, 0.45, 300, 300, 0, 100, 100, 0, 0, 0),
(2591348, 62700, 0, 0, 0, 1, -7842.56, -2088.86, -272.94, 1.50, 300, 300, 0, 100, 100, 0, 0, 0),
(2591420, 62708, 0, 0, 0, 0, -14375.12, 400.26, 7.07, 0.17, 300, 300, 0, 100, 100, 0, 0, 0),
(2591481, 62719, 0, 0, 0, 1, -3857.53, -4438.95, 10.31, 5.52, 300, 300, 0, 100, 100, 0, 0, 0),
(2593033, 62797, 0, 0, 0, 0, -1468.69, -2617.35, 48.82, 4.80, 300, 300, 0, 100, 100, 0, 0, 0),
(2595996, 63099, 0, 0, 0, 1, -2304.97, -455.58, -5.24, 2.26, 300, 300, 0, 100, 100, 0, 0, 0),
(2597374, 63196, 0, 0, 0, 0, -6049.99, 395.01, 399.84, 5.01, 300, 300, 0, 100, 100, 0, 0, 0),
(2597823, 63209, 0, 0, 0, 0, -9498.92, 61.70, 56.47, 1.34, 300, 300, 0, 100, 100, 0, 0, 0),
(2597826, 63210, 0, 0, 0, 1, -2166.26, -397.53, -3.95, 0.54, 300, 300, 0, 100, 100, 0, 0, 0),
(2589646, 62511, 0, 0, 0, 1, 7936.96, -2638.14, 492.80, 6.24, 300, 300, 0, 100, 100, 0, 0, 0),
(2589647, 62512, 0, 0, 0, 1, 7891.08, -2552.73, 484.65, 3.35, 300, 300, 0, 100, 100, 0, 0, 0),
(2597680, 63199, 0, 0, 0, 1, -2450.88, -628.72, -2.08, 0.00, 300, 300, 0, 100, 100, 0, 0, 0);

-- From 20261112194400_world.sql of Michael Serajnik's fork.
-- The positions follow Capybara Paradise's map pins, which carry no height or
-- facing. The heights come from the server's terrain or navigation mesh. Where
-- another NPC stands within 30 yards, the new one faces the nearest, leaving
-- out critters, elites, and training dummies.
DELETE FROM `creature`
WHERE `guid` IN (2597333, 2596163, 2584161);

INSERT INTO `creature`
(
    `guid`,
    `id`,
    `id2`,
    `id3`,
    `id4`,
    `map`,
    `position_x`,
    `position_y`,
    `position_z`,
    `orientation`,
    `spawntimesecsmin`,
    `spawntimesecsmax`,
    `wander_distance`,
    `health_percent`,
    `mana_percent`,
    `movement_type`,
    `spawn_flags`,
    `visibility_mod`
)
VALUES
(2597333, 63188, 0, 0, 0, 230, 1157.58, -180.03, -74.92, 5.32, 300, 300, 0, 100, 100, 0, 0, 0),
(2596163, 63102, 0, 0, 0, 1, 10117.75, -66.79, 7.77, 0.00, 300, 300, 0, 100, 100, 0, 0, 0),
(2584161, 62209, 0, 0, 0, 0, -11175.16, -1846.83, 74.03, 0.00, 300, 300, 0, 100, 100, 0, 0, 0);

-- From 20261112194500_world.sql of Michael Serajnik's fork.
-- The positions and the equipment follow Capybara Paradise, whose map pins
-- carry no height or facing. The heights come from the server's terrain or
-- navigation mesh. Where another NPC stands within 30 yards, the new one faces
-- the nearest, leaving out critters, elites, and training dummies.
DELETE FROM `creature`
WHERE `guid` IN
(
    2591482, 2591483, 2590836, 2583984, 2583971, 2202051, 2584320, 2594000,
    2589689
);

INSERT INTO `creature`
(
    `guid`,
    `id`,
    `id2`,
    `id3`,
    `id4`,
    `map`,
    `position_x`,
    `position_y`,
    `position_z`,
    `orientation`,
    `spawntimesecsmin`,
    `spawntimesecsmax`,
    `wander_distance`,
    `health_percent`,
    `mana_percent`,
    `movement_type`,
    `spawn_flags`,
    `visibility_mod`
)
VALUES
(2591482, 62723, 0, 0, 0, 0, -6517.69, -1188.87, 309.26, 3.12, 300, 300, 0, 100, 100, 0, 0, 0),
(2591483, 62724, 0, 0, 0, 0, 2263.12, -5314.21, 81.80, 4.44, 300, 300, 0, 100, 100, 0, 0, 0),
(2590836, 62680, 0, 0, 0, 1, 2656.10, 426.14, 73.04, 4.83, 300, 300, 0, 100, 100, 0, 0, 0),
(2583984, 62101, 0, 0, 0, 0, 2008.61, 2846.71, 3.08, 3.48, 300, 300, 0, 100, 100, 0, 0, 0),
(2583971, 62098, 0, 0, 0, 1, -8873.68, -6547.57, 14.65, 5.29, 300, 300, 0, 100, 100, 0, 0, 0),
(2202051, 62924, 0, 0, 0, 1, 2895.19, -3258.18, 158.39, 0.00, 300, 300, 0, 100, 100, 0, 0, 0),
(2584320, 60663, 0, 0, 0, 0, -10352.23, -3345.25, 23.07, 0.00, 300, 300, 0, 100, 100, 0, 0, 0),
(2594000, 62948, 0, 0, 0, 1, 3934.06, -6257.21, 3.23, 0.00, 300, 300, 0, 100, 100, 0, 0, 0),
(2589689, 62527, 0, 0, 0, 0, 1571.20, 187.42, -55.05, 0.07, 300, 300, 0, 100, 100, 0, 0, 0);

-- From 20261112194600_world.sql of Michael Serajnik's fork.
-- The positions follow Capybara Paradise's map pins, which carry no height or
-- facing. The heights come from the server's terrain or navigation mesh. Where
-- another NPC stands within 30 yards, the new one faces the nearest, leaving
-- out critters, elites, and training dummies.
DELETE FROM `creature`
WHERE `guid` IN
(
    2583938, 2583949, 2583950, 2583951, 2583952, 2583953, 2583954, 2583955,
    2583956, 2583957, 2583958, 2583959, 2583960, 2583965, 2583964, 2583966,
    2594749
);

INSERT INTO `creature`
(
    `guid`,
    `id`,
    `id2`,
    `id3`,
    `id4`,
    `map`,
    `position_x`,
    `position_y`,
    `position_z`,
    `orientation`,
    `spawntimesecsmin`,
    `spawntimesecsmax`,
    `wander_distance`,
    `health_percent`,
    `mana_percent`,
    `movement_type`,
    `spawn_flags`,
    `visibility_mod`
)
VALUES
(2583938, 61808, 0, 0, 0, 0, 4153.24, -2708.64, 20.52, 3.55, 300, 300, 0, 100, 100, 0, 0, 0),
(2583949, 62082, 0, 0, 0, 0, 4451.79, -2828.57, 10.77, 2.79, 300, 300, 0, 100, 100, 0, 0, 0),
(2583950, 62083, 0, 0, 0, 0, 4102.48, -2802.74, 24.38, 3.62, 300, 300, 0, 100, 100, 0, 0, 0),
(2583951, 62084, 0, 0, 0, 0, 4275.33, -2736.68, 9.71, 6.21, 300, 300, 0, 100, 100, 0, 0, 0),
(2583952, 62085, 0, 0, 0, 0, 4447.79, -3076.08, 13.26, 5.17, 300, 300, 0, 100, 100, 0, 0, 0),
(2583953, 62086, 0, 0, 0, 0, 4383.08, -2929.42, 7.43, 1.44, 300, 300, 0, 100, 100, 0, 0, 0),
(2583954, 62087, 0, 0, 0, 0, 4429.54, -2942.78, 7.32, 3.21, 300, 300, 0, 100, 100, 0, 0, 0),
(2583955, 62088, 0, 0, 0, 0, 4242.05, -2769.56, 7.06, 2.55, 300, 300, 0, 100, 100, 0, 0, 0),
(2583956, 62089, 0, 0, 0, 0, 4415.88, -2969.65, 7.05, 2.94, 300, 300, 0, 100, 100, 0, 0, 0),
(2583957, 62090, 0, 0, 0, 0, 4449.55, -2843.25, 11.59, 2.54, 300, 300, 0, 100, 100, 0, 0, 0),
(2583958, 62091, 0, 0, 0, 0, 4339.55, -2911.66, 9.51, 5.14, 300, 300, 0, 100, 100, 0, 0, 0),
(2583959, 62092, 0, 0, 0, 0, 4327.65, -2878.92, 7.79, 3.14, 300, 300, 0, 100, 100, 0, 0, 0),
(2583960, 62093, 0, 0, 0, 0, 4410.22, -2763.39, 1.09, 5.53, 300, 300, 0, 100, 100, 0, 0, 0),
(2583965, 62094, 0, 0, 0, 0, 3572.78, -2452.31, 78.61, 3.96, 300, 300, 0, 100, 100, 0, 0, 0),
(2583964, 62095, 0, 0, 0, 0, 4236.29, -2607.34, 26.55, 3.26, 300, 300, 0, 100, 100, 0, 0, 0),
(2583966, 62096, 0, 0, 0, 0, 3619.98, -2595.00, 72.19, 5.53, 300, 300, 0, 100, 100, 0, 0, 0),
(2594749, 62949, 0, 0, 0, 0, 4242.34, -2772.20, 6.93, 2.24, 300, 300, 0, 100, 100, 0, 0, 0);

-- From 20261112194700_world.sql of Michael Serajnik's fork.
-- The positions and the equipment follow Capybara Paradise, whose map pins
-- carry no height or facing. The heights come from the server's terrain or
-- navigation mesh.
--
-- Twelve of these rares keep the facing of their rows in
-- `20260513233443_world.sql` and `20260516050606_world.sql`, and the first
-- nine also keep the respawn time. The others face north. The respawn times
-- that do not come from those rows are the most common ones among the rares of
-- the same zones. All of them stand still, as those rows did.
DELETE FROM `creature`
WHERE `guid` IN
(
    2590748, 2590751, 2590753, 2590752, 2590746, 2590747, 2592320, 2585336,
    2584479, 2594997, 2594988, 2595430, 2594996, 2594993, 2594995, 2595916,
    2594994, 2563155, 2563156, 2563157, 2563158, 2563159, 2563160
);

INSERT INTO `creature`
(
    `guid`,
    `id`,
    `id2`,
    `id3`,
    `id4`,
    `map`,
    `position_x`,
    `position_y`,
    `position_z`,
    `orientation`,
    `spawntimesecsmin`,
    `spawntimesecsmax`,
    `wander_distance`,
    `health_percent`,
    `mana_percent`,
    `movement_type`,
    `spawn_flags`,
    `visibility_mod`
)
VALUES
(2590748, 62639, 0, 0, 0, 0, -5173.39, -5276.73, 176.10, 0.59, 50400, 50400, 0, 100, 100, 0, 0, 0),
(2590751, 62640, 0, 0, 0, 0, -6088.38, -4557.56, 231.29, 4.42, 50400, 50400, 0, 100, 100, 0, 0, 0),
(2590753, 62641, 0, 0, 0, 0, -5689.13, -5131.82, 228.06, 5.69, 172800, 172800, 0, 100, 100, 0, 0, 0),
(2590752, 62642, 0, 0, 0, 0, -5314.24, -4719.17, 227.38, 5.60, 50400, 50400, 0, 100, 100, 0, 0, 0),
(2590746, 62643, 0, 0, 0, 0, -3586.39, -4252.66, 248.20, 3.66, 50400, 50400, 0, 100, 100, 0, 0, 0),
(2590747, 62644, 0, 0, 0, 0, -4504.97, -5367.77, 169.53, 1.53, 50400, 50400, 0, 100, 100, 0, 0, 0),
(2592320, 62753, 0, 0, 0, 0, -6124.53, -2225.58, 453.78, 3.03, 85000, 85000, 0, 100, 100, 0, 0, 0),
(2585336, 62189, 0, 0, 0, 0, -7835.82, 56.06, 13.99, 3.17, 50400, 50400, 0, 100, 100, 0, 0, 0),
(2584479, 62190, 0, 0, 0, 0, -6954.47, 1353.44, 197.22, 3.44, 50400, 50400, 0, 100, 100, 0, 0, 0),
(2594997, 63026, 0, 0, 0, 1, 9334.52, -6765.21, 90.09, 0.00, 54000, 54000, 0, 100, 100, 0, 0, 0),
(2594988, 63027, 0, 0, 0, 1, 6127.55, -5794.21, 25.71, 0.00, 54000, 54000, 0, 100, 100, 0, 0, 0),
(2595430, 63028, 0, 0, 0, 1, 7545.24, -5708.58, 40.78, 5.57, 54000, 54000, 0, 100, 100, 0, 0, 0),
(2594996, 63029, 0, 0, 0, 1, 8875.41, -6263.21, 35.72, 0.00, 54000, 54000, 0, 100, 100, 0, 0, 0),
(2594993, 63030, 0, 0, 0, 1, 8987.04, -4540.39, 27.83, 0.00, 54000, 54000, 0, 100, 100, 0, 0, 0),
(2594995, 63032, 0, 0, 0, 1, 9371.21, -4926.12, 6.15, 4.29, 54000, 54000, 0, 100, 100, 0, 0, 0),
(2595916, 63033, 0, 0, 0, 1, 5716.66, -6348.84, 7.64, 6.05, 54000, 54000, 0, 100, 100, 0, 0, 0),
(2594994, 63034, 0, 0, 0, 1, 9663.13, -4144.45, -30.58, 0.00, 54000, 54000, 0, 100, 100, 0, 0, 0),
(2563155, 20125, 0, 0, 0, 0, -9523.69, 79.40, 58.96, 0.00, 9000, 9000, 0, 100, 100, 0, 0, 0),
(2563156, 20125, 0, 0, 0, 1, 212.91, -4593.03, 17.70, 0.00, 9000, 9000, 0, 100, 100, 0, 0, 0),
(2563157, 20125, 0, 0, 0, 1, 9858.12, 932.70, 1308.57, 0.00, 9000, 9000, 0, 100, 100, 0, 0, 0),
(2563158, 20125, 0, 0, 0, 0, 2199.90, 278.70, 39.21, 0.00, 9000, 9000, 0, 100, 100, 0, 0, 0),
(2563159, 20125, 0, 0, 0, 1, -2172.77, -453.02, -5.87, 0.00, 9000, 9000, 0, 100, 100, 0, 0, 0),
(2563160, 20125, 0, 0, 0, 0, -5532.54, -527.44, 400.58, 0.00, 9000, 9000, 0, 100, 100, 0, 0, 0);

-- From 20261112194800_world.sql of Michael Serajnik's fork.
-- The positions and the equipment follow Capybara Paradise, whose map pins
-- carry no height or facing. The heights come from the server's terrain or
-- navigation mesh. Where another NPC stands within 30 yards, the new one faces
-- the nearest, leaving out critters, elites, and training dummies.
DELETE FROM `creature`
WHERE `guid` IN (2596513, 2596512, 2597375, 2588830, 2595911);

INSERT INTO `creature`
(
    `guid`,
    `id`,
    `id2`,
    `id3`,
    `id4`,
    `map`,
    `position_x`,
    `position_y`,
    `position_z`,
    `orientation`,
    `spawntimesecsmin`,
    `spawntimesecsmax`,
    `wander_distance`,
    `health_percent`,
    `mana_percent`,
    `movement_type`,
    `spawn_flags`,
    `visibility_mod`
)
VALUES
(2596513, 63161, 0, 0, 0, 0, -4600.07, -1107.12, 505.41, 3.45, 300, 300, 0, 100, 100, 0, 0, 0),
(2596512, 63162, 0, 0, 0, 0, -4598.10, -1124.85, 502.55, 4.18, 300, 300, 0, 100, 100, 0, 0, 0),
(2597375, 63197, 0, 0, 0, 0, -8989.11, 1030.70, 101.78, 1.54, 300, 300, 0, 100, 100, 0, 0, 0),
(2588830, 65147, 0, 0, 0, 813, -2786.11, 1255.85, 41.30, 2.83, 300, 300, 0, 100, 100, 0, 0, 0),
(2595911, 63050, 0, 0, 0, 813, -2602.04, 1096.47, 62.21, 6.07, 300, 300, 0, 100, 100, 0, 0, 0);

-- The equipment of fifteen of them, from the same files.
DELETE FROM `creature_equip_template` WHERE `entry` IN (62638, 62700, 62708, 63196, 63199, 62724, 62101, 62639, 62643, 62644, 63026, 63027, 63161, 63162, 63197);
INSERT INTO `creature_equip_template` (`entry`, `probability`, `item1`, `item2`, `item3`) VALUES
(62638, 1, 20647, 3694, 0),
(62700, 1, 55495, 0, 0),
(62708, 1, 12743, 0, 0),
(63196, 1, 15243, 0, 0),
(63199, 1, 5289, 0, 0),
(62724, 1, 60696, 0, 0),
(62101, 1, 0, 0, 2551),
(62639, 1, 10571, 0, 0),
(62643, 1, 3191, 0, 0),
(62644, 1, 6977, 0, 0),
(63026, 1, 80814, 0, 5870),
(63027, 1, 13047, 0, 0),
(63161, 1, 0, 13353, 0),
(63162, 1, 0, 20069, 0),
(63197, 1, 13937, 0, 0);

UPDATE `creature_template` SET `equipment_id` = `entry`
WHERE `equipment_id` = 0 AND `entry` IN (62638, 62700, 62708, 63196, 63199, 62724, 62101, 62639, 62643, 62644, 63026, 63027, 63161, 63162, 63197);


-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
