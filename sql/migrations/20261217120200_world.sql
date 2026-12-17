-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261217120200') THEN

-- Use the base proc flags when the Shaman set override only repeats them.
-- Leave the family filters and custom chances in spell_proc_event.
UPDATE `spell_proc_event`
SET `procFlags` = 0
WHERE `entry` IN (51840, 51855, 51868, 51870)
  AND `procFlags` <> 0
  AND EXISTS (
    SELECT 1
    FROM `spell_template`
    WHERE `spell_template`.`entry` = `spell_proc_event`.`entry`
      AND `spell_template`.`procFlags` = `spell_proc_event`.`procFlags`
  );

INSERT INTO `migrations` (`id`) VALUES ('20261217120200');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
