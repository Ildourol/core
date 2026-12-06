DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261206231800');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261206231800');
-- Add your query below.


-- The 1.18.1 client (build 7272, Windows only). Its WoW.exe differs from every
-- official build and is often patched locally, so no integrity hash.
DELETE FROM `allowed_clients` WHERE `build` = 7272;
INSERT INTO `allowed_clients` (`major_version`, `minor_version`, `bugfix_version`, `hotfix_version`, `build`, `os`, `platform`, `integrity_hash`) VALUES (1, 18, 1, '', 7272, 'Win', 'x86', '');


-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
