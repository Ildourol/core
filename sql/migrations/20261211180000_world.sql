DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261211180000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261211180000');
-- Add your query below.


-- turtle-dump: on top
-- (A fix of Turtle's data that TortoiseWoW's world does not have: the dump
-- keeps Tortoise's rows, and a realm applies this migration after it.)
--
-- Armor of Wrath (warrior tier 2 in TortoiseWoW, item set 674).
-- 3 pieces, Overpowering Rage Passive: the attack speed proc is for
-- Overpower only; without a family mask every ability triggered it.
DELETE FROM `spell_proc_event` WHERE `entry` = 53203;
INSERT INTO `spell_proc_event` (`entry`, `SchoolMask`, `SpellFamilyName`, `SpellFamilyMask0`, `SpellFamilyMask1`, `SpellFamilyMask2`, `procFlags`, `procEx`, `ppmRate`, `CustomChance`, `Cooldown`, `build_min`, `build_max`) VALUES
(53203, 0, 4, 4, 4, 4, 0, 0, 0, 0, 0, 0, 5875);
-- 5 pieces, +5 to All Weapons: the spell names one skill, the script adds the others.
UPDATE `spell_template` SET `script_name` = 'spell_item_all_weapon_skills' WHERE `entry` = 52322;
-- TortoiseWoW issue #683.

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
