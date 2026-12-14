DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261214124402');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261214124402');
-- Add your query below.

-- turtle-dump: converter
-- (sql/turtle/tools/cleanup.py does the same when it builds a dump, so a
-- dump built since counts this migration as contained.)

-- Item script names the core has no item script for. Four run as spell scripts
-- on the items' spells (the character rename and race change tokens, both
-- chronoboon displacers); the radio and the bronze disc have no script on
-- Tortoise either; VMaNGOS's spell_script_target keeps the Orb of Draconic
-- Energy to Emberstrife. The Summer Vestment, the Sword of Truth and the
-- Easter egg are held back in sql/turtle/heldback/scripts.sql.
UPDATE `item_template` SET `script_name`='' WHERE `script_name` IN ('item_character_rename',
    'shop_racechange', 'item_chronoboon_displacer', 'item_supercharged_chronoboon_displacer', 'item_radio',
    'item_temporal_bronze_disc', 'item_orb_of_draconic_energy', 'item_summer_vestment', 'item_sword_of_truth',
    'item_easter_egg');

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
