DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261204135141');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261204135141');
-- Add your query below.

-- VMaNGOS's Gnomeregan rework (the next migration) takes ids that are free in
-- VMaNGOS's world but hold Turtle's own rows here. Move Turtle's rows first.
-- A realm without Turtle's rows changes nothing.

-- Creatures in the Blasted Lands (none of them is referenced elsewhere).
UPDATE `creature` SET `guid` = 4000067 WHERE `guid` = 2726 AND `map` = 0;
UPDATE `creature` SET `guid` = 4000068 WHERE `guid` = 2727 AND `map` = 0;
UPDATE `creature` SET `guid` = 4000069 WHERE `guid` = 2728 AND `map` = 0;
UPDATE `creature` SET `guid` = 4000070 WHERE `guid` = 2729 AND `map` = 0;
UPDATE `creature` SET `guid` = 4000071 WHERE `guid` = 2730 AND `map` = 0;
UPDATE `creature` SET `guid` = 4000072 WHERE `guid` = 2731 AND `map` = 0;
UPDATE `creature` SET `guid` = 4000073 WHERE `guid` = 2732 AND `map` = 0;
UPDATE `creature` SET `guid` = 4000074 WHERE `guid` = 2733 AND `map` = 0;
UPDATE `creature` SET `guid` = 4000075 WHERE `guid` = 2734 AND `map` = 0;
UPDATE `creature` SET `guid` = 4000076 WHERE `guid` = 2735 AND `map` = 0;
UPDATE `creature` SET `guid` = 4000077 WHERE `guid` = 2747 AND `map` = 0;
UPDATE `creature` SET `guid` = 4000078 WHERE `guid` = 2748 AND `map` = 0;
UPDATE `creature` SET `guid` = 4000079 WHERE `guid` = 2749 AND `map` = 0;
UPDATE `creature` SET `guid` = 4000080 WHERE `guid` = 2750 AND `map` = 0;
UPDATE `creature` SET `guid` = 4000081 WHERE `guid` = 2751 AND `map` = 0;

-- Condition 401 (NOT condition 400), used by gossip menu 50500.
UPDATE `conditions` SET `condition_entry` = 1678803 WHERE `condition_entry` = 401 AND `type` = -3 AND `value1` = 400;
UPDATE `gossip_menu` SET `condition_id` = 1678803 WHERE `entry` = 50500 AND `condition_id` = 401;

-- Pool 1112, Tin Veins in Westfall.
UPDATE `pool_gameobject` SET `pool_entry` = 43626 WHERE `pool_entry` = 1112;
UPDATE `pool_template` SET `entry` = 43626 WHERE `entry` = 1112 AND `description` LIKE 'Tin Veins in Westfall%';

-- Spell lists of Overlord Blackheart (62070) and Ragged Crag Coyote (62340).
UPDATE `creature_spells` SET `entry` = 620700 WHERE `entry` = 62070 AND `name` LIKE 'Dragonmaw Retreat - Overlord Blackheart%';
UPDATE `creature_template` SET `spell_list_id` = 620700 WHERE `entry` = 62070 AND `spell_list_id` = 62070;
UPDATE `creature_spells` SET `entry` = 623400 WHERE `entry` = 62340 AND `name` LIKE 'Ragged Crag Coyote%';
UPDATE `creature_template` SET `spell_list_id` = 623400 WHERE `entry` = 62340 AND `spell_list_id` = 62340;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
