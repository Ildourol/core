-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261218130800') THEN

-- Restore Shylamiir's and Borgus Steelhand's greetings with the wording verified by Wowpedia.
INSERT INTO `broadcast_text` (`entry`, `male_text`, `female_text`, `language_id`)
SELECT 550201, 'I hope that your interruption is for a good cause. I was in the middle of some important work.',
               'I hope that your interruption is for a good cause. I was in the middle of some important work.', 7
WHERE NOT EXISTS (SELECT 1 FROM `broadcast_text` WHERE `entry` = 550201);

INSERT INTO `broadcast_text` (`entry`, `male_text`, `female_text`, `language_id`)
SELECT 723201, 'Can''t ya see I''m busy? This had better be good.', '', 7
WHERE NOT EXISTS (SELECT 1 FROM `broadcast_text` WHERE `entry` = 723201);

INSERT INTO `npc_text` (`ID`, `BroadcastTextID0`, `Probability0`)
SELECT 550201, 550201, 1
WHERE NOT EXISTS (SELECT 1 FROM `npc_text` WHERE `ID` = 550201);

INSERT INTO `npc_text` (`ID`, `BroadcastTextID0`, `Probability0`)
SELECT 723201, 723201, 1
WHERE NOT EXISTS (SELECT 1 FROM `npc_text` WHERE `ID` = 723201);

-- Show the learned-skill greetings only when the holiday greetings cannot match.
-- Conditions 441 and 442 check the Love-is-in-the-Air auras; the reverse flag negates their OR.
INSERT INTO `conditions` (`condition_entry`, `type`, `value1`, `value2`, `flags`)
SELECT 19201, 7, 182, 1, 0
WHERE NOT EXISTS (SELECT 1 FROM `conditions` WHERE `condition_entry` = 19201);

INSERT INTO `conditions` (`condition_entry`, `type`, `value1`, `value2`, `flags`)
SELECT 19202, -2, 441, 442, 1
WHERE NOT EXISTS (SELECT 1 FROM `conditions` WHERE `condition_entry` = 19202);

INSERT INTO `conditions` (`condition_entry`, `type`, `value1`, `value2`, `flags`)
SELECT 19203, -1, 10217, 19202, 0
WHERE NOT EXISTS (SELECT 1 FROM `conditions` WHERE `condition_entry` = 19203);

INSERT INTO `conditions` (`condition_entry`, `type`, `value1`, `value2`, `flags`)
SELECT 19204, -1, 19201, 19202, 0
WHERE NOT EXISTS (SELECT 1 FROM `conditions` WHERE `condition_entry` = 19204);

-- Restore the ordinary greetings and keep the existing trainer options and holiday rows.
INSERT INTO `gossip_menu` (`entry`, `text_id`, `script_id`, `condition_id`)
SELECT 9026, 5416, 0, 0
WHERE NOT EXISTS (SELECT 1 FROM `gossip_menu` WHERE `entry` = 9026 AND `text_id` = 5416);

INSERT INTO `gossip_menu` (`entry`, `text_id`, `script_id`, `condition_id`)
SELECT 9377, 1206, 0, 0
WHERE NOT EXISTS (SELECT 1 FROM `gossip_menu` WHERE `entry` = 9377 AND `text_id` = 1206);

INSERT INTO `gossip_menu` (`entry`, `text_id`, `script_id`, `condition_id`)
SELECT 9377, 1205, 0, 19203
WHERE NOT EXISTS (SELECT 1 FROM `gossip_menu` WHERE `entry` = 9377 AND `text_id` = 1205);

INSERT INTO `gossip_menu` (`entry`, `text_id`, `script_id`, `condition_id`)
SELECT 9380, 550201, 0, 0
WHERE NOT EXISTS (SELECT 1 FROM `gossip_menu` WHERE `entry` = 9380 AND `text_id` = 550201);

INSERT INTO `gossip_menu` (`entry`, `text_id`, `script_id`, `condition_id`)
SELECT 9380, 1203, 0, 19204
WHERE NOT EXISTS (SELECT 1 FROM `gossip_menu` WHERE `entry` = 9380 AND `text_id` = 1203);

INSERT INTO `gossip_menu` (`entry`, `text_id`, `script_id`, `condition_id`)
SELECT 9486, 723201, 0, 0
WHERE NOT EXISTS (SELECT 1 FROM `gossip_menu` WHERE `entry` = 9486 AND `text_id` = 723201);

INSERT INTO `migrations` (`id`) VALUES ('20261218130800');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
