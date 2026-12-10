DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261214075541');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261214075541');
-- Add your query below.

-- turtle-dump: on top

-- Gnomeregan's Matrix Punchographs (Data Rescue, quest 2930) as gossip data
-- instead of the C++ script matrix_punchograph, with Turtle's rules:
-- a terminal offers the next card while the quest is incomplete and the
-- player has its card but not the next one, and closes after the choice.
-- 3005-D also teaches the Discombobulator Ray schematic to an engineer
-- (160) with a Delta Access Card who does not know it yet. 3005-B has no
-- engineering option on Turtle.

INSERT INTO `conditions` (`condition_entry`, `type`, `value1`, `value2`, `value3`, `value4`, `flags`) VALUES
(1678804, 9, 2930, 1, 0, 0, 0), -- Data Rescue is incomplete
(1678805, 2, 9280, 1, 0, 0, 1), -- has no Yellow Punch Card
(1678806, 2, 9282, 1, 0, 0, 1), -- has no Blue Punch Card
(1678807, 2, 9281, 1, 0, 0, 1), -- has no Red Punch Card
(1678808, 2, 9316, 1, 0, 0, 1), -- has no Prismatic Punch Card
(1678810, 17, 3959, 1, 0, 0, 0), -- does not know Discombobulator Ray
(1678811, -1, 1678804, 38, 1678805, 0, 0), -- 3005-A: quest, White Punch Card, no yellow one
(1678812, -1, 1678804, 39, 1678806, 0, 0), -- 3005-B: quest, Yellow Punch Card, no blue one
(1678813, -1, 1678804, 40, 1678807, 0, 0), -- 3005-C: quest, Blue Punch Card, no red one
(1678814, -1, 1678804, 41, 1678808, 0, 0), -- 3005-D: quest, Red Punch Card, no prismatic one
(1678815, -1, 37, 43, 1678810, 0, 0); -- 3005-D: Delta Access Card, engineering 160, schematic unknown

UPDATE `gossip_menu` SET `condition_id` = 1678811 WHERE `entry` = 1045 AND `text_id` = 1753;
UPDATE `gossip_menu` SET `condition_id` = 1678812 WHERE `entry` = 20003 AND `text_id` = 1754;
UPDATE `gossip_menu` SET `condition_id` = 1678813 WHERE `entry` = 20007 AND `text_id` = 1755;
UPDATE `gossip_menu` SET `condition_id` = 1678814 WHERE `entry` = 20009 AND `text_id` = 1756;

UPDATE `gossip_menu_option` SET `action_menu_id` = -1, `condition_id` = 1678811 WHERE `menu_id` = 1045 AND `id` = 1;
UPDATE `gossip_menu_option` SET `action_menu_id` = -1, `condition_id` = 1678812 WHERE `menu_id` = 20003 AND `id` = 1;
UPDATE `gossip_menu_option` SET `action_menu_id` = -1, `condition_id` = 1678813 WHERE `menu_id` = 20007 AND `id` = 1;
UPDATE `gossip_menu_option` SET `action_menu_id` = -1, `condition_id` = 1678814 WHERE `menu_id` = 20009 AND `id` = 1;
UPDATE `gossip_menu_option` SET `action_menu_id` = -1, `action_script_id` = 65, `condition_id` = 1678815 WHERE `menu_id` = 20009 AND `id` = 2;
DELETE FROM `gossip_menu_option` WHERE `menu_id` = 20003 AND `id` = 2;

-- Turtle teaches the schematic with spell 4031.
UPDATE `gossip_scripts` SET `datalong` = 4031, `comments` = 'Matrix Punchograph 3005-D - Cast Schematic: Discombobulator Ray' WHERE `id` = 65 AND `command` = 15;

-- The follow-up menus of the old flow are not reached any more.
DELETE FROM `gossip_menu_option` WHERE `menu_id` IN (20005, 20011);
DELETE FROM `locales_gossip_menu_option` WHERE `menu_id` IN (20005, 20011) OR (`menu_id` = 20003 AND `id` = 2);
DELETE FROM `gossip_menu` WHERE `entry` IN (1044, 20004, 20005, 20006, 20008, 20010, 20011);
DELETE FROM `gossip_scripts` WHERE `id` = 62;

UPDATE `gameobject_template` SET `data3` = 1045, `script_name` = '' WHERE `entry` = 142345;
UPDATE `gameobject_template` SET `data3` = 20003, `script_name` = '' WHERE `entry` = 142475;
UPDATE `gameobject_template` SET `data3` = 20007, `script_name` = '' WHERE `entry` = 142476;
UPDATE `gameobject_template` SET `data3` = 20009, `script_name` = '' WHERE `entry` = 142696;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
