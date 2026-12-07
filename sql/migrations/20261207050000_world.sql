DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261207050000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261207050000');
-- Add your query below.


-- Factions of TortoiseWoW's new races, as in Turtle's Faction.dbc and
-- FactionTemplate.dbc: the player factions of High Elves (914) and Goblins (927),
-- Durotar Labor Union (1001, the Goblins' capital reputation) and the player
-- faction templates ChrRaces gives the races (1609 Goblin, 1610 High Elf).
-- TortoiseWoW took Caer Darrow (574) off the reputation list and gave its slot
-- 34 to Durotar Labor Union; the server's slots must match the client's.
UPDATE `faction` SET `reputation_list_id` = -1 WHERE `id` = 574;

DELETE FROM `faction` WHERE `id` IN (914, 927, 1001);
INSERT INTO `faction` (`id`, `build`, `reputation_list_id`, `base_rep_race_mask1`, `base_rep_race_mask2`, `base_rep_race_mask3`, `base_rep_race_mask4`, `base_rep_class_mask1`, `base_rep_class_mask2`, `base_rep_class_mask3`, `base_rep_class_mask4`, `base_rep_value1`, `base_rep_value2`, `base_rep_value3`, `base_rep_value4`, `reputation_flags1`, `reputation_flags2`, `reputation_flags3`, `reputation_flags4`, `team`, `name`, `description`) VALUES
(914, 5875, -1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 'PLAYER, High Elf', ''),
(927, 5875, -1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 'PLAYER, Goblin', ''),
(1001, 5875, 34, 178, 589, 256, 0, 0, 0, 0, 0, 0, -42000, 3500, 0, 17, 2, 17, 0, 67, 'Durotar Labor Union', 'The Durotar Labor Union is a group of Goblins that joined the Horde after defecting from the Venture Co. They''re eager to prove themselves as capable members of the Horde.');

DELETE FROM `faction_template` WHERE `id` IN (1609, 1610);
INSERT INTO `faction_template` (`id`, `build`, `faction_id`, `faction_flags`, `our_mask`, `friendly_mask`, `hostile_mask`, `enemy_faction1`, `enemy_faction2`, `enemy_faction3`, `enemy_faction4`, `friend_faction1`, `friend_faction2`, `friend_faction3`, `friend_faction4`) VALUES
(1609, 5875, 927, 72, 5, 4, 10, 0, 0, 0, 0, 0, 0, 0, 0),
(1610, 5875, 914, 72, 3, 2, 12, 0, 0, 0, 0, 0, 0, 0, 0);


-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
