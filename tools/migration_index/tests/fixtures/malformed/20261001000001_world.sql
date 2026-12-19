-- SYNTHETIC FIXTURE: non-UTF8 bytes; must be handled as bytes.
UPDATE `creature_template` SET `note` = 'ÿþ' WHERE `entry` = 1;
