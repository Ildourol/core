DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261214113647');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261214113647');
-- Add your query below.

-- TortoiseWoW's yearly reset flag (0x100) on its seasonal quests, held back
-- from the dump until the core accepted it. The flag changes nothing: on
-- Tortoise the yearly reset is commented out too. The values are Turtle's
-- whole SpecialFlags, so 6962 and 8862 keep their repeatable bit.
UPDATE `quest_template` SET `SpecialFlags` = 256 WHERE `patch` = 0 AND `entry` IN (
1657, 6961, 6963, 6964, 6984, 7021, 7022, 7023, 7024, 7025, 7042, 7043,
7045, 7061, 7062, 7063, 8311, 8312, 8322, 8409, 8619, 8635, 8636, 8642,
8643, 8644, 8645, 8646, 8647, 8648, 8649, 8650, 8651, 8652, 8653, 8654,
8670, 8671, 8672, 8673, 8674, 8675, 8676, 8677, 8678, 8679, 8680, 8681,
8682, 8683, 8684, 8685, 8686, 8688, 8713, 8714, 8715, 8716, 8717, 8718,
8719, 8720, 8721, 8722, 8723, 8724, 8725, 8726, 8727, 8744, 8763, 8767,
8768, 8769, 8788, 8799, 8803, 8827, 8828, 8860, 8861, 8866, 8867, 8870,
8871, 8872, 8873, 8874, 8875, 8883, 8897, 8898, 8899, 8900, 8901, 8902,
8903, 8904, 8979, 8980, 8982, 8983, 8984, 9024, 9025, 9026, 9027, 9028,
9029, 41274);
UPDATE `quest_template` SET `SpecialFlags` = 257 WHERE `patch` = 0 AND `entry` IN (
6962, 6983, 8862, 8863, 8864, 8865, 8876, 8877, 8878, 8879, 8880, 8881,
8882, 8981, 8993, 80740);
UPDATE `quest_template` SET `SpecialFlags` = 258 WHERE `patch` = 0 AND `entry` IN (
1658, 8149, 8150, 8373, 8746, 8762, 8868);
UPDATE `quest_template` SET `SpecialFlags` = 259 WHERE `patch` = 0 AND `entry` IN (
8353, 8354, 8355, 8356, 8357, 8358, 8359, 8360);

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
