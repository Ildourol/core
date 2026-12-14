DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261214105502');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261214105502');
-- Add your query below.

-- turtle-dump: on top

-- Onu (3616) offers two quests named "Onu is meditating", which hand out
-- another Phial of Scrying: 961 while The Master's Glaive (944) is active,
-- 960 after it until The Twilight Camp (949) is done. Turtle's world has
-- 960 on Onu without those limits, so he offers it to everyone at any time
-- and both at once during 944. Values from VMaNGOS migration
-- 20201211155325, which Turtle's world took only in part.
UPDATE `quest_template` SET `SpecialFlags` = 1, `RequiredCondition` = 949, `PrevQuestId` = 944, `OfferRewardText` = 'I am meditating on your task, $N.  Meditating on reasons why the Twilight\'s Hammer and naga are here.$B$BWhen you are ready, use the phial of scrying to create a scrying bowl.  Then, contact me through the bowl.$B$BIf you have lost your phial of scrying, then here is another.' WHERE `entry` = 960;

-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
