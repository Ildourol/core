DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261214114027');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261214114027');
-- Add your query below.

-- TortoiseWoW's look of five core texts, held back from the dump until now:
-- the system message, the GM warning, the battleground queue and start
-- announcements and the GM announcement. Same messages and arguments as
-- VMaNGOS's.
REPLACE INTO `mangos_string` (`entry`, `content_default`, `content_loc1`, `content_loc2`, `content_loc3`, `content_loc4`, `content_loc5`, `content_loc6`, `content_loc7`, `content_loc8`) VALUES ('3', '|cffffff00%s|r', '|cffff0000[시스템 메시지]: %s|r', '|cffff0000[Message SystÃ¨me]:|r %s', '|cffff0000[Systemmeldung]: %s|r', '|cffff0000[系统消息]：%s|r', NULL, '|cffff0000[Mensaje del sistema]: %s|r', NULL, '|cffff0000[Системное сообщение]: %s|r');
REPLACE INTO `mangos_string` (`entry`, `content_default`, `content_loc1`, `content_loc2`, `content_loc3`, `content_loc4`, `content_loc5`, `content_loc6`, `content_loc7`, `content_loc8`) VALUES ('712', '|cffff0000[Battlegrounds]:|r %s [%u-%u] A: %u/%u, H: %u/%u|r', '|cffff0000[BG 대기열 아나운서]:|r %s -- [%u-%u] A: %u/%u, H: %u/%u|r', '|c405BA444%s |cffffffff(Lvl: |c405BA444%u |cffffffffÃ  |c405BA444%u|cffffffff) |c0033ffffAlliance: %u (min %u) |cffff0000Horde: %u (min %u)|r', '|cffff0000[Ansager der BG-Warteschlange]:|r %s -- [%u-%u] A: %u/%u, H: %u/%u|r', '|cffff0000[BG 队列播音员]:|r %s -- [%u-%u] A: %u/%u, H: %u/%u|r', NULL, '|cffff0000[Anunciador de cola BG]:|r %s -- [%u-%u] A: %u/%u, H: %u/%u|r', NULL, '|cffff0000[Диктор очереди BG]:|r %s -- [%u-%u] A: %u/%u, H: %u/%u|r');
REPLACE INTO `mangos_string` (`entry`, `content_default`, `content_loc1`, `content_loc2`, `content_loc3`, `content_loc4`, `content_loc5`, `content_loc6`, `content_loc7`, `content_loc8`) VALUES ('717', '%s [%u-%u] started!', '|cffff0000[BG 대기열 아나운서]:|r %s -- [%u-%u] 시작했습니다!|r', '|cffffffffLe |c405BA444%s |cffffffff-- [|c405BA444%u|cffffffff-|c405BA444%u|cffffffff] commence !|r', '|cffff0000[Ansager der BG-Warteschlange]:|r %s -- [%u-%u] Gestartet!|r', '|cffff0000[BG 队列播音员]：|r %s -- [%u-%u] 已开始！|r', NULL, '|cffff0000[Anunciador de cola BG]:|r %s -- [%u-%u] ¡Comenzado!|r', NULL, '|cffff0000[Диктор очереди BG]:|r %s -- [%u-%u] Запущено!|r');
REPLACE INTO `mangos_string` (`entry`, `content_default`, `content_loc1`, `content_loc2`, `content_loc3`, `content_loc4`, `content_loc5`, `content_loc6`, `content_loc7`, `content_loc8`) VALUES ('6615', '|cffffff00[|c1f40af20GM Announce by|r |cffff0000%s|cffffff00]:|r |c1111ff00 %s|r', '|cffffff00[|c1f40af20GM 발표자|r |cffff0000%s|cffffff00]:|r %s|r', '|cffffff00[|c1f40af20Annonce MJ par|r |cffff0000%s|cffffff00]:|r %s|r', '|cffffff00[|c1f40af20GM-Ankündigung durch|r |cffff0000%s|cffffff00]:|r %s|r', '|cffffff00[|c1f40af20GM 公告者|r |cffff0000%s|cffffff00]:|r %s|r', NULL, '|cffffff00[|c1f40af20GM anunciado por|r |cffff0000%s|cffffff00]:|r %s|r', NULL, '|cffffff00[|c1f40af20GM Объявить |r |cffff0000%s|cffffff00]:|r %s|r');
REPLACE INTO `mangos_string` (`entry`, `content_default`, `content_loc1`, `content_loc2`, `content_loc3`, `content_loc4`, `content_loc5`, `content_loc6`, `content_loc7`, `content_loc8`) VALUES ('283', 'You have a notice from a Game Master: %s', NULL, 'Votre compte a été averti pour: %s', NULL, NULL, NULL, NULL, NULL, NULL);

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
