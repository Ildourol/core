DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261216103000');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261216103000');
-- Add your query below.


-- Match uint32 C++ arithmetic (b_money, MoneyLog::money, BankLog::count) in GuildBank.
ALTER TABLE `guild_bank_money`
  MODIFY COLUMN `money` int(10) unsigned NOT NULL DEFAULT 0;

ALTER TABLE `guild_bank_log`
  MODIFY COLUMN `count` int(10) unsigned NOT NULL;


-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
