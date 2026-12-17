-- turtle-dump: on top
-- World data restored from Herzeleid1337 donor a42a778 (world updates only).
-- Preserves existing trainer prices/levels and applies only verified missing
-- lessons, defensible profession data and guarded Loch Modan / Moonfeather rows.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261217121300') THEN

-- Loch Modan spawns. Skip occupied GUIDs and any equivalent spawn already
-- present under another GUID (same entry set, map and coordinates).
INSERT INTO `creature`
    (`guid`, `id`, `id2`, `id3`, `id4`, `id5`, `map`, `position_x`, `position_y`,
     `position_z`, `orientation`, `spawntimesecsmin`, `spawntimesecsmax`,
     `wander_distance`, `health_percent`, `mana_percent`, `movement_type`,
     `spawn_flags`, `visibility_mod`)
SELECT
    s.`guid`, s.`id`, s.`id2`, s.`id3`, s.`id4`, s.`id5`, s.`map`,
    s.`position_x`, s.`position_y`, s.`position_z`, s.`orientation`,
    s.`spawntimesecsmin`, s.`spawntimesecsmax`, s.`wander_distance`,
    s.`health_percent`, s.`mana_percent`, s.`movement_type`,
    s.`spawn_flags`, s.`visibility_mod`
FROM (
    SELECT 8987 AS `guid`, 1172 AS `id`, 1173 AS `id2`, 0 AS `id3`, 0 AS `id4`, 0 AS `id5`,
           0 AS `map`, -4872.63 AS `position_x`, -3076.58 AS `position_y`, 317.647 AS `position_z`,
           1.0277 AS `orientation`, 300 AS `spawntimesecsmin`, 300 AS `spawntimesecsmax`,
           10 AS `wander_distance`, 100 AS `health_percent`, 100 AS `mana_percent`,
           1 AS `movement_type`, 0 AS `spawn_flags`, 0 AS `visibility_mod`
    UNION ALL SELECT 8991, 1172, 1173, 0, 0, 0, 0, -4963.79, -3026.27, 330.502, 3.77455, 300, 300, 5, 100, 0, 1, 0, 0
    UNION ALL SELECT 9066, 1172, 1173, 0, 0, 0, 0, -4750.55, -3053.95, 309.525, 1.5668, 300, 300, 10, 100, 100, 1, 0, 0
    UNION ALL SELECT 9089, 1172, 1173, 0, 0, 0, 0, -4909.39, -3059.63, 318.172, 3.81279, 300, 300, 10, 100, 100, 1, 0, 0
    UNION ALL SELECT 9096, 1172, 1173, 0, 0, 0, 0, -5254.66, -2747.74, 353.25, 3.05895, 300, 300, 5, 100, 100, 1, 0, 0
    UNION ALL SELECT 9104, 1172, 1173, 0, 0, 0, 0, -5250.52, -2731.25, 348.862, 0.587931, 300, 300, 0, 100, 100, 0, 0, 0
    UNION ALL SELECT 9108, 1172, 1173, 0, 0, 0, 0, -5030.43, -3014.49, 330.606, 3.33267, 300, 300, 10, 100, 100, 1, 0, 0
    UNION ALL SELECT 9152, 1172, 1173, 0, 0, 0, 0, -4824.12, -3002.2, 317.248, 1.74943, 300, 300, 3, 100, 0, 1, 0, 0
    UNION ALL SELECT 9231, 1172, 1173, 0, 0, 0, 0, -4949.3, -3091.93, 314.621, 6.2304, 300, 300, 5, 100, 100, 1, 0, 0
    UNION ALL SELECT 9232, 1172, 1173, 0, 0, 0, 0, -4916.9, -3107.57, 321.002, 3.19499, 300, 300, 5, 100, 100, 1, 0, 0
    UNION ALL SELECT 9234, 1172, 1173, 0, 0, 0, 0, -4960.75, -3053.7, 325.869, 4.0141, 300, 300, 5, 100, 100, 1, 0, 0
    UNION ALL SELECT 9235, 1172, 1173, 0, 0, 0, 0, -4991.56, -3042.33, 326.521, 2.21588, 300, 300, 5, 100, 100, 1, 0, 0
    UNION ALL SELECT 9238, 1172, 1173, 0, 0, 0, 0, -4981.97, -3012.39, 334.75, 3.00827, 300, 300, 5, 100, 100, 1, 0, 0
    UNION ALL SELECT 9286, 1172, 1173, 0, 0, 0, 0, -5119.48, -2654.07, 334.603, 4.17279, 300, 300, 5, 100, 100, 1, 0, 0
    UNION ALL SELECT 9296, 1172, 1173, 0, 0, 0, 0, -4948, -2998.16, 343.712, 6.24414, 300, 300, 5, 100, 0, 2, 0, 0
    UNION ALL SELECT 9303, 1172, 1173, 0, 0, 0, 0, -4771.95, -2973.05, 321.272, 4.39453, 300, 300, 5, 100, 100, 1, 0, 0
    UNION ALL SELECT 9304, 1172, 1173, 0, 0, 0, 0, -4979.77, -2982.26, 347.959, 3.72959, 300, 300, 3, 100, 100, 1, 0, 0
    UNION ALL SELECT 9330, 1172, 1173, 0, 0, 0, 0, -5012.29, -2637.54, 326.401, 1.03891, 300, 300, 5, 100, 0, 1, 0, 0
    UNION ALL SELECT 9331, 1172, 1173, 0, 0, 0, 0, -5012.53, -2612.6, 331.888, 0.089247, 300, 300, 5, 100, 100, 1, 0, 0
    UNION ALL SELECT 9338, 1172, 1173, 0, 0, 0, 0, -4967.21, -2646.91, 331.664, 0.271854, 300, 300, 2, 100, 100, 1, 0, 0
    UNION ALL SELECT 9343, 1172, 1173, 0, 0, 0, 0, -5029.95, -2669.15, 319.526, 0.940278, 300, 300, 0, 100, 0, 0, 0, 0
    UNION ALL SELECT 9348, 1172, 1173, 0, 0, 0, 0, -5042.87, -2651.76, 322.929, 1.65102, 300, 300, 5, 100, 100, 1, 0, 0
    UNION ALL SELECT 9349, 1172, 1173, 0, 0, 0, 0, -5089.66, -2685.34, 336.236, 3.12924, 300, 300, 5, 100, 100, 1, 0, 0
    UNION ALL SELECT 9350, 1172, 1173, 0, 0, 0, 0, -5047.08, -2674.53, 319.745, 2.72543, 300, 300, 5, 100, 100, 1, 0, 0
    UNION ALL SELECT 9351, 1172, 1173, 0, 0, 0, 0, -5039.53, -2674.9, 319.4, 5.23599, 300, 300, 0, 100, 100, 0, 0, 0
    UNION ALL SELECT 9352, 1172, 1173, 0, 0, 0, 0, -5078.82, -2756.08, 334.231, 5.96514, 300, 300, 10, 100, 0, 1, 0, 0
    UNION ALL SELECT 9353, 1172, 1173, 0, 0, 0, 0, -5032.69, -2680.43, 319.468, 2.80998, 300, 300, 0, 100, 0, 0, 0, 0
    UNION ALL SELECT 9356, 1172, 1173, 0, 0, 0, 0, -5013.65, -2683.57, 324.276, 0.000697, 300, 300, 5, 100, 100, 1, 0, 0
    UNION ALL SELECT 8859, 1165, 1167, 1393, 0, 0, 0, -5697.53, -3869.47, 331.662, 4.13643, 300, 300, 0, 100, 100, 0, 256, 0
    UNION ALL SELECT 8860, 1165, 1167, 1393, 0, 0, 0, -5702.59, -3869.02, 331.645, 5.20108, 300, 300, 0, 100, 100, 0, 256, 0
    UNION ALL SELECT 8880, 1165, 1167, 1393, 0, 0, 0, -5702.67, -3898.59, 328.454, 2.98451, 300, 300, 5, 100, 100, 2, 256, 0
    UNION ALL SELECT 8881, 1165, 1167, 1393, 0, 0, 0, -5710.49, -3923.7, 345.97, 0.349066, 300, 300, 0, 100, 100, 0, 256, 0
    UNION ALL SELECT 8882, 1165, 1167, 1393, 0, 0, 0, -5703.36, -3927.25, 347.21, 1.71042, 300, 300, 0, 100, 100, 0, 256, 0
    UNION ALL SELECT 8883, 1165, 1167, 1393, 0, 0, 0, -5702.33, -3903.39, 329.172, 2.37951, 300, 300, 2, 100, 100, 1, 256, 0
    UNION ALL SELECT 8885, 1165, 1167, 1393, 0, 0, 0, -5639.52, -3876.94, 328.173, 6.24308, 300, 300, 2, 100, 100, 1, 256, 0
    UNION ALL SELECT 8886, 1165, 1167, 1393, 0, 0, 0, -5574.65, -3865.8, 327.849, 1.64292, 300, 300, 5, 100, 100, 1, 256, 0
    UNION ALL SELECT 8888, 1165, 1167, 1393, 0, 0, 0, -5590.77, -3941.31, 325.722, 2.40855, 300, 300, 3, 100, 100, 1, 256, 0
    UNION ALL SELECT 8889, 1165, 1167, 1393, 0, 0, 0, -5578.88, -3914.01, 330.469, 3.35814, 300, 300, 5, 100, 100, 1, 256, 0
    UNION ALL SELECT 8890, 1165, 1167, 1393, 0, 0, 0, -5586.21, -3898.31, 329.254, 5.41692, 300, 300, 3, 100, 100, 1, 256, 0
    UNION ALL SELECT 8954, 1165, 1167, 1393, 0, 0, 0, -5656.39, -3947.77, 319.839, 2.37365, 300, 300, 3, 100, 100, 1, 256, 0
    UNION ALL SELECT 8955, 1165, 1167, 1393, 0, 0, 0, -5669.92, -3948.64, 319.831, 5.32325, 300, 300, 3, 100, 100, 1, 256, 0
    UNION ALL SELECT 8956, 1165, 1167, 1393, 0, 0, 0, -5679.24, -3942.09, 325.242, 2.49582, 300, 300, 3, 100, 100, 1, 256, 0
    UNION ALL SELECT 8957, 1165, 1167, 1393, 0, 0, 0, -5640.51, -3925.52, 324.62, 4.76169, 300, 300, 3, 100, 100, 1, 256, 0
    UNION ALL SELECT 8977, 1165, 1167, 1393, 0, 0, 0, -5723.6, -3907.66, 322.167, 4.72984, 300, 300, 0, 100, 100, 0, 256, 0
    UNION ALL SELECT 8979, 1165, 1167, 1393, 0, 0, 0, -5701.61, -3950.38, 327.559, 5.03043, 300, 300, 3, 100, 100, 1, 256, 0
    UNION ALL SELECT 8980, 1165, 1167, 1393, 0, 0, 0, -5748.18, -3957.81, 324.184, 0, 300, 300, 5, 100, 100, 1, 256, 0
    UNION ALL SELECT 8982, 1165, 1167, 1393, 0, 0, 0, -5716.1, -3996.91, 330.267, 3.66477, 300, 300, 2, 100, 100, 1, 256, 0
    UNION ALL SELECT 8985, 1165, 1167, 1393, 0, 0, 0, -5742.98, -3987.34, 329.758, 2.65743, 300, 300, 5, 100, 100, 1, 256, 0
    UNION ALL SELECT 8988, 1165, 1167, 1393, 0, 0, 0, -5668.78, -3992.98, 326.047, 1.67066, 300, 300, 5, 100, 100, 2, 256, 0
    UNION ALL SELECT 8989, 1165, 1167, 1393, 0, 0, 0, -5677.81, -3996.1, 327.197, 4.99013, 300, 300, 5, 100, 100, 1, 256, 0
    UNION ALL SELECT 8993, 1165, 1167, 1393, 0, 0, 0, -5727, -3928.46, 318.931, 0.017453, 300, 300, 5, 100, 100, 1, 256, 0
    UNION ALL SELECT 8994, 1165, 1167, 1393, 0, 0, 0, -5652.04, -3897.33, 322.784, 1.11157, 300, 300, 5, 100, 100, 1, 256, 0
    UNION ALL SELECT 8996, 1165, 1167, 1393, 0, 0, 0, -5748.5, -3970.06, 326.133, 4.34239, 300, 300, 3, 100, 100, 1, 256, 0
    UNION ALL SELECT 9001, 1165, 1167, 1393, 0, 0, 0, -5651.75, -3899.96, 322.93, 4.5754, 300, 300, 5, 100, 100, 2, 256, 0
    UNION ALL SELECT 9007, 1165, 1167, 1393, 0, 0, 0, -5580.44, -3842.25, 322.863, 1.91108, 300, 300, 5, 100, 100, 1, 256, 0
    UNION ALL SELECT 8705, 1164, 1197, 0, 0, 0, 0, -4926.93, -3443.27, 307.911, 0, 300, 300, 2, 100, 100, 1, 256, 0
    UNION ALL SELECT 8719, 1164, 1197, 0, 0, 0, 0, -4930.66, -3434.37, 306.786, 4.71951, 300, 300, 2, 100, 100, 1, 256, 0
    UNION ALL SELECT 8813, 1164, 1197, 0, 0, 0, 0, -4920.56, -3425.78, 304.613, 0.080063, 300, 300, 5, 100, 100, 1, 256, 0
    UNION ALL SELECT 8830, 1164, 1197, 0, 0, 0, 0, -4907.48, -3458.91, 304.411, 5.49455, 300, 300, 3, 100, 100, 1, 256, 0
    UNION ALL SELECT 8831, 1164, 1197, 0, 0, 0, 0, -4888.36, -3432.79, 303.619, 4.20377, 300, 300, 5, 100, 100, 1, 256, 0
    UNION ALL SELECT 8833, 1164, 1197, 0, 0, 0, 0, -4965.48, -3487.5, 306.286, 4.65677, 300, 300, 0, 100, 100, 0, 256, 0
    UNION ALL SELECT 8834, 1164, 1197, 0, 0, 0, 0, -4948.81, -3474.56, 311.286, 2.67248, 300, 300, 5, 100, 100, 1, 256, 0
    UNION ALL SELECT 8835, 1164, 1197, 0, 0, 0, 0, -4973.64, -3497.32, 305.357, 2.7342, 300, 300, 0, 100, 100, 0, 256, 0
    UNION ALL SELECT 8838, 1164, 1197, 0, 0, 0, 0, -4978.94, -3494.52, 305.357, 5.25344, 300, 300, 0, 100, 100, 0, 256, 0
    UNION ALL SELECT 8839, 1164, 1197, 0, 0, 0, 0, -4983.94, -3498.03, 304.607, 0.233162, 300, 300, 0, 100, 100, 0, 256, 0
    UNION ALL SELECT 8841, 1164, 1197, 0, 0, 0, 0, -4946.33, -3447.03, 311.772, 4.85334, 300, 300, 5, 100, 100, 1, 256, 0
    UNION ALL SELECT 8843, 1164, 1197, 0, 0, 0, 0, -4987.33, -3484.19, 305.565, 5.35816, 300, 300, 0, 100, 100, 0, 256, 0
    UNION ALL SELECT 8848, 1164, 1197, 0, 0, 0, 0, -4979.87, -3450.4, 304.13, 1.05383, 300, 300, 10, 100, 100, 1, 256, 0
    UNION ALL SELECT 8853, 1164, 1197, 0, 0, 0, 0, -4942.63, -3432.58, 309.023, 4.11325, 300, 300, 5, 100, 100, 1, 256, 0
    UNION ALL SELECT 8854, 1164, 1197, 0, 0, 0, 0, -4940.63, -3421.88, 305.523, 5.92704, 300, 300, 0, 100, 100, 0, 256, 0
    UNION ALL SELECT 8932, 1164, 1197, 0, 0, 0, 0, -4983.4, -3515.61, 301.391, 5.65368, 300, 300, 5, 100, 100, 1, 256, 0
    UNION ALL SELECT 9077, 1164, 1197, 0, 0, 0, 0, -6073.78, -3027.42, 401.764, 4.86481, 300, 300, 0, 100, 100, 0, 256, 0
    UNION ALL SELECT 8398, 1176, 1202, 0, 0, 0, 0, -4944.92, -3014.32, 328.808, 5.39307, 300, 300, 0, 100, 0, 0, 0, 0
    UNION ALL SELECT 8670, 1176, 1202, 0, 0, 0, 0, -4941.14, -3014.38, 328.308, 3.94444, 300, 300, 0, 100, 0, 0, 0, 0
    UNION ALL SELECT 8945, 1176, 1202, 0, 0, 0, 0, -4944.1, -3018.56, 328.308, 0.88845, 300, 300, 0, 100, 0, 0, 0, 0
    UNION ALL SELECT 8951, 1176, 1202, 0, 0, 0, 0, -4938.22, -3022.89, 326.933, 2.68129, 300, 300, 5, 100, 0, 1, 0, 0
    UNION ALL SELECT 9293, 1176, 1202, 0, 0, 0, 0, -4793.29, -2980.28, 323.272, 1.19696, 300, 300, 0, 100, 0, 0, 0, 0
    UNION ALL SELECT 9297, 1176, 1202, 0, 0, 0, 0, -4804.14, -2971.7, 321.415, 3.0072, 300, 300, 0, 100, 0, 0, 0, 0
    UNION ALL SELECT 9298, 1176, 1202, 0, 0, 0, 0, -4787.6, -2966.72, 322.022, 0.077542, 300, 300, 3, 100, 0, 1, 0, 0
    UNION ALL SELECT 9299, 1176, 1202, 0, 0, 0, 0, -4781.77, -2975.52, 323.022, 3.85409, 300, 300, 0, 100, 0, 0, 0, 0
    UNION ALL SELECT 9301, 1176, 1202, 0, 0, 0, 0, -4801.65, -2964.45, 321.83, 5.72468, 300, 300, 0, 100, 0, 0, 0, 0
    UNION ALL SELECT 9302, 1176, 1202, 0, 0, 0, 0, -4919.13, -2995.94, 332.209, 3.9968, 300, 300, 0, 100, 0, 0, 0, 0
    UNION ALL SELECT 9306, 1176, 1202, 0, 0, 0, 0, -4725.87, -3081.51, 307.612, 1.98558, 300, 300, 5, 100, 0, 1, 0, 0
    UNION ALL SELECT 9307, 1176, 1202, 0, 0, 0, 0, -4800.12, -3033.36, 303.33, 3.58412, 300, 300, 5, 100, 0, 1, 0, 0
    UNION ALL SELECT 9309, 1176, 1202, 0, 0, 0, 0, -4714.93, -3090.72, 307.237, 2.01586, 300, 300, 0, 100, 0, 0, 0, 0
    UNION ALL SELECT 9310, 1176, 1202, 0, 0, 0, 0, -4789.48, -3023.86, 301.603, 4.60767, 300, 300, 0, 100, 0, 0, 0, 0
    UNION ALL SELECT 9314, 1176, 1202, 0, 0, 0, 0, -4709.5, -3077.39, 309.185, 0.849965, 300, 300, 0, 100, 0, 0, 0, 0
    UNION ALL SELECT 8944, 1163, 1166, 0, 0, 0, 0, -6021.62, -2764.05, 410.318, 5.46288, 300, 300, 0, 100, 100, 0, 256, 0
    UNION ALL SELECT 9208, 1178, 1179, 1181, 0, 0, 0, -5082.26, -4080.96, 311.608, 1.07957, 300, 300, 10, 100, 100, 1, 0, 0
    UNION ALL SELECT 9029, 1398, 0, 0, 0, 0, 0, -5700.31, -3871.31, 331.594, 4.64258, 19800, 19800, 5, 100, 0, 1, 0, 0
    UNION ALL SELECT 9178, 1399, 0, 0, 0, 0, 0, -5708.75, -3927.99, 347.076, 0.942478, 19800, 19800, 5, 100, 100, 1, 0, 0
) AS s
WHERE NOT EXISTS (
    SELECT 1 FROM `creature` AS c
    WHERE c.`guid` = s.`guid`
       OR (
           c.`map` = s.`map`
           AND c.`id` = s.`id` AND c.`id2` = s.`id2`
           AND c.`id3` = s.`id3` AND c.`id4` = s.`id4` AND c.`id5` = s.`id5`
           AND ABS(c.`position_x` - s.`position_x`) < 0.5
           AND ABS(c.`position_y` - s.`position_y`) < 0.5
           AND ABS(c.`position_z` - s.`position_z`) < 1
       )
);

-- Original Turtle waypoints for the four patrols (8880: 13, 8988: 12,
-- 9001: 9, 9296: 19). Attach them only when the matching spawn exists.
INSERT IGNORE INTO `creature_movement`
    (`id`, `point`, `position_x`, `position_y`, `position_z`, `orientation`,
     `waittime`, `wander_distance`, `script_id`, `path_id`, `straight_path`)
SELECT
    w.`id`, w.`point`, w.`position_x`, w.`position_y`, w.`position_z`,
    0, 0, 0, 0, 0, 0
FROM (
    SELECT 8880 AS `id`, 1 AS `point`, -5703.52 AS `position_x`, -3897.29 AS `position_y`, 328.294 AS `position_z`
    UNION ALL SELECT 8880, 2, -5703.36, -3894.39, 329.129
    UNION ALL SELECT 8880, 3, -5701.95, -3881.83, 331.257
    UNION ALL SELECT 8880, 4, -5702.98, -3896.73, 328.409
    UNION ALL SELECT 8880, 5, -5711.47, -3901.45, 326.625
    UNION ALL SELECT 8880, 6, -5719.42, -3907, 322.179
    UNION ALL SELECT 8880, 7, -5723.74, -3911.06, 322.103
    UNION ALL SELECT 8880, 8, -5730.81, -3915.64, 322.072
    UNION ALL SELECT 8880, 9, -5730.82, -3922.35, 317.824
    UNION ALL SELECT 8880, 10, -5730.17, -3915.38, 322.12
    UNION ALL SELECT 8880, 11, -5726.58, -3911.59, 322.148
    UNION ALL SELECT 8880, 12, -5719.82, -3907.02, 322.124
    UNION ALL SELECT 8880, 13, -5710.98, -3901.74, 326.723
    UNION ALL SELECT 8988, 1, -5669.22, -3993.59, 326.198
    UNION ALL SELECT 8988, 2, -5668.54, -3985.14, 325.227
    UNION ALL SELECT 8988, 3, -5668.41, -3975.16, 323.487
    UNION ALL SELECT 8988, 4, -5668.13, -3966.5, 320.754
    UNION ALL SELECT 8988, 5, -5667.58, -3956.09, 319.609
    UNION ALL SELECT 8988, 6, -5667.11, -3945.56, 319.609
    UNION ALL SELECT 8988, 7, -5669.62, -3937.75, 324.623
    UNION ALL SELECT 8988, 8, -5668.35, -3945.58, 319.606
    UNION ALL SELECT 8988, 9, -5667.65, -3956.12, 319.608
    UNION ALL SELECT 8988, 10, -5668.93, -3966.45, 320.753
    UNION ALL SELECT 8988, 11, -5668.53, -3976.45, 323.395
    UNION ALL SELECT 8988, 12, -5669.16, -3984.7, 325.321
    UNION ALL SELECT 9001, 1, -5650.79, -3897.21, 322.9
    UNION ALL SELECT 9001, 2, -5650.23, -3889.39, 322.711
    UNION ALL SELECT 9001, 3, -5649.47, -3874.46, 321.882
    UNION ALL SELECT 9001, 4, -5648.43, -3855.44, 320.914
    UNION ALL SELECT 9001, 5, -5649.98, -3880.01, 322.413
    UNION ALL SELECT 9001, 6, -5650.39, -3897.93, 322.884
    UNION ALL SELECT 9001, 7, -5649.13, -3904.53, 322.859
    UNION ALL SELECT 9001, 8, -5641.76, -3924.1, 324.404
    UNION ALL SELECT 9001, 9, -5650.04, -3904.89, 323.005
    UNION ALL SELECT 9296, 1, -4949.16, -2998.01, 344.444
    UNION ALL SELECT 9296, 2, -4943.57, -2997.72, 342.574
    UNION ALL SELECT 9296, 3, -4936.51, -2997.12, 338.424
    UNION ALL SELECT 9296, 4, -4932.05, -2996.77, 336.772
    UNION ALL SELECT 9296, 5, -4925.72, -2997.35, 333.616
    UNION ALL SELECT 9296, 6, -4922.83, -3002.15, 330.406
    UNION ALL SELECT 9296, 7, -4927.37, -3006.6, 328.894
    UNION ALL SELECT 9296, 8, -4923.84, -3003.84, 329.685
    UNION ALL SELECT 9296, 9, -4920.83, -2996.81, 331.624
    UNION ALL SELECT 9296, 10, -4926.62, -2995.36, 334.889
    UNION ALL SELECT 9296, 11, -4934.09, -2997.24, 337.454
    UNION ALL SELECT 9296, 12, -4940.4, -2997.71, 340.403
    UNION ALL SELECT 9296, 13, -4949.81, -2997.58, 345.003
    UNION ALL SELECT 9296, 14, -4957.51, -2996.39, 347.401
    UNION ALL SELECT 9296, 15, -4963.75, -2993.9, 347.431
    UNION ALL SELECT 9296, 16, -4968.34, -2989.5, 347.083
    UNION ALL SELECT 9296, 17, -4962.86, -2992.67, 347
    UNION ALL SELECT 9296, 18, -4957.82, -2996.76, 347.257
    UNION ALL SELECT 9296, 19, -4951.73, -2998.51, 345.413
) AS w
WHERE NOT EXISTS (
    SELECT 1 FROM `creature_movement` AS m
    WHERE m.`id` = w.`id` AND m.`point` = w.`point`
)
AND EXISTS (
    SELECT 1 FROM `creature` AS c
    WHERE c.`guid` = w.`id` AND c.`map` = 0
      AND (
          (w.`id` IN (8880, 8988, 9001)
           AND c.`id` = 1165 AND c.`id2` = 1167 AND c.`id3` = 1393
           AND c.`id4` = 0 AND c.`id5` = 0)
          OR (w.`id` = 9296
              AND c.`id` = 1172 AND c.`id2` = 1173 AND c.`id3` = 0
              AND c.`id4` = 0 AND c.`id5` = 0)
      )
      AND ABS(c.`position_x` - CASE w.`id`
          WHEN 8880 THEN -5702.67 WHEN 8988 THEN -5668.78
          WHEN 9001 THEN -5651.75 WHEN 9296 THEN -4948
      END) < 1
      AND ABS(c.`position_y` - CASE w.`id`
          WHEN 8880 THEN -3898.59 WHEN 8988 THEN -3992.98
          WHEN 9001 THEN -3899.96 WHEN 9296 THEN -2998.16
      END) < 1
      AND ABS(c.`position_z` - CASE w.`id`
          WHEN 8880 THEN 328.454 WHEN 8988 THEN 326.047
          WHEN 9001 THEN 322.93 WHEN 9296 THEN 343.712
      END) < 2
);

-- Moonfeather (61789): restore the roaming Farstride spawn if no spawn uses
-- her entry in any of the five creature template slots.
INSERT INTO `creature`
    (`id`, `id2`, `id3`, `id4`, `id5`, `map`, `position_x`, `position_y`,
     `position_z`, `orientation`, `spawntimesecsmin`, `spawntimesecsmax`,
     `wander_distance`, `movement_type`)
SELECT 61789, 0, 0, 0, 0, 0, 3919.982422, -2016.841675, 5.244212, 0.018766,
       43200, 86400, 10, 1
FROM DUAL
WHERE NOT EXISTS (
    SELECT 1 FROM `creature` AS c
    WHERE 61789 IN (c.`id`, c.`id2`, c.`id3`, c.`id4`, c.`id5`)
)
AND EXISTS (SELECT 1 FROM `creature_template` WHERE `entry` = 61789);

-- Goblin breadcrumb Dabbling in Darkness (41201) chains to Creature of the
-- Void (1501) without making the goblin-only quest a prerequisite for all
-- Horde warlocks (no NextQuestId change; 1501 stays independently offered).
UPDATE `quest_template`
SET `NextQuestInChain` = 1501
WHERE `entry` = 41201 AND `NextQuestId` = 0 AND `NextQuestInChain` = 0;

-- Add verified missing trainer lessons using existing effective values.
-- Grizzie, the three warrior trainers missing Slam/Intervene, and Grizzie's
-- Dual Wield row copy the current regular-warrior values from trainer 914;
-- existing rows (including 1424 at 913/1229/3063) are left untouched.
INSERT IGNORE INTO `npc_trainer`
    (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`,
     `build_min`, `build_max`)
SELECT t.`entry`, src.`spell`, src.`spellcost`, src.`reqskill`,
       src.`reqskillvalue`, src.`reqlevel`, src.`build_min`, src.`build_max`
FROM (SELECT 913 AS `entry` UNION ALL SELECT 1229 UNION ALL
      SELECT 3063 UNION ALL SELECT 80104) AS t
JOIN `npc_trainer` AS src
  ON src.`entry` = 914
 AND src.`spell` IN (1424, 1482, 8821, 11606, 11607, 47277, 47294);

-- Leyti Quicktongue (80106) gets the 17 Shenthul (3401) lessons absent
-- from her list; Twinkie Boomstick (80856) gets the 19 Ormak (3352) lessons
-- absent from her list. INSERT IGNORE preserves every existing row.
INSERT IGNORE INTO `npc_trainer`
    (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`,
     `build_min`, `build_max`)
SELECT 80106, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`,
       `build_min`, `build_max`
FROM `npc_trainer` WHERE `entry` = 3401;

INSERT IGNORE INTO `npc_trainer`
    (`entry`, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`,
     `build_min`, `build_max`)
SELECT 80856, `spell`, `spellcost`, `reqskill`, `reqskillvalue`, `reqlevel`,
       `build_min`, `build_max`
FROM `npc_trainer` WHERE `entry` = 3352;

-- Defensible profession corrections: restore the missing rank level bands
-- only where reqlevel is unset (0), preserving existing nonzero values
-- (Fishing 1, Survival 1 and any other conflicting row).
UPDATE `npc_trainer` SET `reqlevel` = 5
WHERE `spell` IN (2020, 2155, 2275, 2372, 2551, 2581, 3279, 3911, 4039,
                   7414, 7733, 8615, 46051)
  AND `reqlevel` = 0;

UPDATE `npc_trainer` SET `reqlevel` = 10
WHERE `spell` IN (2021, 2154, 2280, 2373, 2582, 3280, 3412, 3912, 4040,
                   7415, 7734, 8619)
  AND `reqlevel` = 0;

UPDATE `npc_trainer` SET `reqlevel` = 20
WHERE `spell` IN (3465, 3539, 3568, 3571, 3812, 3913, 4041, 7416, 8620)
  AND `reqlevel` = 0;

UPDATE `npc_trainer` SET `reqlevel` = 35
WHERE `spell` IN (9786, 10249, 10663, 10769, 11612, 11994, 12181, 12657, 13921)
  AND `reqlevel` = 0;

-- Restore undiscounted base prices where the dump still holds the 90% value;
-- the server applies the reputation discount. Existing other prices stay.
UPDATE `npc_trainer` SET `spellcost` = 10
WHERE `spell` = 2020 AND `spellcost` = 9;

UPDATE `npc_trainer` SET `spellcost` = 500
WHERE `spell` IN (2021, 2280, 3912, 4040) AND `spellcost` = 450;

UPDATE `npc_trainer` SET `spellcost` = 5000
WHERE `spell` IN (3539, 3568, 3913, 4041) AND `spellcost` = 4500;

UPDATE `npc_trainer` SET `spellcost` = 50000
WHERE `spell` IN (11612, 12657) AND `spellcost` = 45000;

INSERT INTO `migrations` (`id`) VALUES ('20261217121300');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
