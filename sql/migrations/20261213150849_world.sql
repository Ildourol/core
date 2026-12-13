DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261213150849');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261213150849');
-- Add your query below.


-- turtle-dump: on top
-- (A fix of Turtle's data that TortoiseWoW's world does not have: the dump
-- keeps Tortoise's rows, and a realm applies this migration after it.)
--
-- The mage's Teleport: Alah'Thalas (52615) and the portal's effect (52619)
-- have no destination in TortoiseWoW's world, so both did nothing. They now
-- arrive beside Magistrix Ishalah, Alah'Thalas's portal trainer, on the
-- floor of her room (z 121.87, checked in game), the way the other cities'
-- teleports arrive near their portal trainers. The point and facing are the
-- ones UpsetLobster's server uses.
DELETE FROM `spell_target_position` WHERE `id` IN (52615, 52619);
INSERT INTO `spell_target_position` (`id`, `target_map`, `target_position_x`, `target_position_y`, `target_position_z`, `target_orientation`) VALUES
(52615, 0, 4226.82, -2722.43, 121.874, 5.30635),
(52619, 0, 4226.82, -2722.43, 121.874, 5.30635);

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
