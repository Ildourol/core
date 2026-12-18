DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261218090000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261218090000');
-- Add your query below.


-- Active character persistence tables must be transactional (InnoDB) so a
-- failed or fenced character transaction rolls back every related row.
-- Each ALTER is guarded by information_schema so the migration is idempotent.
SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'characters'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `characters` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'character_inventory'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `character_inventory` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'character_action'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `character_action` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'character_queststatus'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `character_queststatus` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'character_spell'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `character_spell` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'character_spell_cooldown'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `character_spell_cooldown` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'character_skills'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `character_skills` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'character_forgotten_skills'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `character_forgotten_skills` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'character_pet'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `character_pet` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'pet_spell'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `pet_spell` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'pet_spell_cooldown'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `pet_spell_cooldown` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'character_reputation'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `character_reputation` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'character_social'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `character_social` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'character_stats'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `character_stats` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'character_tutorial'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `character_tutorial` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'character_battleground_data'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `character_battleground_data` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'character_gifts'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `character_gifts` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'character_homebind'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `character_homebind` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'character_honor_cp'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `character_honor_cp` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'character_instance'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `character_instance` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'corpse'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `corpse` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'auction'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `auction` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'item_loot'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `item_loot` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'item_text'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `item_text` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'mail_items'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `mail_items` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'petition'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `petition` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'petition_sign'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `petition_sign` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'groups'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `groups` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'group_instance'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `group_instance` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'group_member'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `group_member` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'guild'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `guild` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'guild_eventlog'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `guild_eventlog` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'guild_member'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `guild_member` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'guild_rank'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `guild_rank` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'instance'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `instance` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'instance_reset'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `instance_reset` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'saved_variables'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `saved_variables` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'world'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `world` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'worldstates'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `worldstates` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;



SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'game_event_status'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `game_event_status` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'characters_guid_delete'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `characters_guid_delete` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'characters_item_delete'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `characters_item_delete` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'gm_tickets'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `gm_tickets` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'gm_surveys'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `gm_surveys` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'gm_subsurveys'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `gm_subsurveys` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @sql = IF(COALESCE((SELECT `ENGINE` FROM `information_schema`.`TABLES` WHERE `TABLE_SCHEMA` = DATABASE() AND `TABLE_NAME` = 'playerbot'), 'InnoDB') <> 'InnoDB', 'ALTER TABLE `playerbot` ENGINE=InnoDB ROW_FORMAT=DYNAMIC', 'DO 0');
PREPARE stmt FROM @sql;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
