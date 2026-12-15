-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261215110000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261215110000');
-- Add your query below.

-- ISS-004: GameObject 181056 (Naxxramas) references nonexistent TaxiPath 436 in 1.18.1 DBC.
UPDATE `gameobject_template` SET `data0` = 0 WHERE `entry` = 181056 AND `type` = 15 AND `data0` = 436;

-- ISS-004 / WTI-002: GameObject 210287 (Dimensional Portal) is type 22 (SPELLCASTER) with data0=0.
UPDATE `gameobject_template` SET `type` = 5 WHERE `entry` = 210287 AND `type` = 22 AND `data0` = 0;

-- ISS-004 / WTI-002: Transport 176250 calculated period is 300055 ms after transport path fix.
UPDATE `transports` SET `period` = 300055 WHERE `entry` = 176250 AND `period` = 300039;

-- ISS-004: Remove redundant spell_threat rank entry 25918 (matches Rank 1).
DELETE FROM `spell_threat` WHERE `entry` = 25918;

-- ISS-005: Quests 41361 & 41362 had RequiredSkill=750 (Jewelcrafting is 755 in SkillLine.dbc).
UPDATE `quest_template` SET `RequiredSkill` = 755 WHERE `entry` IN (41361, 41362) AND `RequiredSkill` = 750;

-- ISS-005: Quest 41633 had ZoneOrSort=1075 (Naxxramas AreaBit) instead of AreaTable ID 3456.
UPDATE `quest_template` SET `ZoneOrSort` = 3456 WHERE `entry` = 41633 AND `ZoneOrSort` = 1075;

-- ISS-006 / WTI-002: Assign registered C++ scripts missing in Turtle world DB.
UPDATE `creature_template` SET `script_name` = 'npc_korrak_the_bloodrager' WHERE `entry` = 12159 AND (`script_name` = '' OR `script_name` IS NULL);
UPDATE `creature_template` SET `npc_flags` = `npc_flags` | 1, `script_name` = 'npc_res_fixes' WHERE `entry` IN (13856, 13857) AND (`script_name` = '' OR `script_name` IS NULL);
UPDATE `spell_template` SET `script_name` = 'spell_huhuran_wyvern_sting' WHERE `entry` = 26180 AND (`script_name` = '' OR `script_name` IS NULL);

-- ISS-006 / WTI-002: Clear nonexistent script names from mod-twow-invasions (handled by PlayerScript::OnSpellCast).
UPDATE `item_template` SET `script_name` = '' WHERE `entry` = 100035 AND `script_name` = 'item_invasion_sigil';
UPDATE `spell_template` SET `script_name` = '' WHERE `entry` = 44090 AND `script_name` = 'spell_invasion_search';

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
