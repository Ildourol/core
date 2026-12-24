DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261224100700');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261224100700');
-- Add your query below.


-- TortoiseBots' recruiters ("Mercenary Hire", creatures 95000-95067) came
-- with the world dump, but their script is part of the TortoiseBots module:
-- without the module they stand in the cities and do nothing. Their spawns
-- move to sql/turtle/heldback/tortoisebots.sql, which a realm with the
-- module applies after its world migrations.
DELETE FROM `creature` WHERE `id` BETWEEN 95000 AND 95067;


-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
