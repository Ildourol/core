DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
DECLARE v INT DEFAULT 1;
SET v = (SELECT COUNT(*) FROM `migrations` WHERE `id`='20261224100400');
IF v = 0 THEN
INSERT INTO `migrations` VALUES ('20261224100400');
-- Add your query below.


-- turtle-dump: on top
-- Enticing Negolash (619): the food the quest lays out on the Ruined Lifeboat
-- never appeared. TortoiseWoW's world lost its 20 objects, and the script
-- respawns object 0 twenty times. VMaNGOS's objects and script; one object
-- gets a new guid, 20983 is a Ticket Master Tent in Turtle's world.
INSERT INTO `gameobject` (`guid`, `id`, `map`, `position_x`, `position_y`, `position_z`, `orientation`, `rotation0`, `rotation1`, `rotation2`, `rotation3`, `spawntimesecsmin`, `spawntimesecsmax`, `animprogress`, `state`, `spawn_flags`, `visibility_mod`, `patch_min`, `patch_max`) VALUES
(21001,2562,0,-14656.1,148.367,3.51564,5.63741,0,0,-0.317305,0.948324,-120,-120,100,1,0,0,0,10),
(21000,2562,0,-14652.4,145.753,3.25464,2.93214,0,0,0.994521,0.104535,-120,-120,100,1,0,0,0,10),
(20999,2562,0,-14653.8,146.204,2.14631,4.88692,0,0,-0.642787,0.766045,-120,-120,100,1,0,0,0,10),
(20998,2333,0,-14657.2,148.228,2.88632,1.53589,0,0,0.694658,0.71934,-120,-120,100,1,0,0,0,10),
(20997,2333,0,-14653,145.389,2.852,4.85202,0,0,-0.656058,0.75471,-120,-120,100,1,0,0,0,10),
(20996,2333,0,-14656.5,147.595,3.12908,1.58825,0,0,0.71325,0.70091,-120,-120,100,1,0,0,0,10),
(20995,2333,0,-14655.7,148.978,4.0564,3.47321,0,0,-0.986285,0.16505,-120,-120,100,1,0,0,0,10),
(20994,2333,0,-14656.8,147.434,3.10207,3.01941,0,0,0.998135,0.0610518,-120,-120,100,1,0,0,0,10),
(20993,2332,0,-14653,145.138,2.65327,5.84685,0,0,-0.216439,0.976296,-120,-120,100,1,0,0,0,10),
(20992,2332,0,-14654.9,147.278,2.42524,5.88176,0,0,-0.199367,0.979925,-120,-120,100,1,0,0,0,10),
(20991,2332,0,-14654,147.306,2.46731,0.942477,0,0,0.45399,0.891007,-120,-120,100,1,0,0,0,10),
(20990,2332,0,-14653,146.524,2.35559,6.00393,0,0,-0.139173,0.990268,-120,-120,100,1,0,0,0,10),
(20989,2332,0,-14654.5,147.324,2.45636,1.81514,0,0,0.788011,0.615662,-120,-120,100,1,0,0,0,10),
(20988,2332,0,-14656.2,147.096,2.38777,0.174532,0,0,0.0871553,0.996195,-120,-120,100,1,0,0,0,10),
(20987,2332,0,-14652.4,146.512,3.50118,0.349065,0,0,0.173648,0.984808,-120,-120,100,1,0,0,0,10),
(20986,2332,0,-14654.7,146.142,2.08906,2.37364,0,0,0.927183,0.374608,-120,-120,100,1,0,0,0,10),
(20985,2332,0,-14652.9,146.867,2.50691,2.94959,0,0,0.995396,0.0958512,-120,-120,100,1,0,0,0,10),
(20984,2332,0,-14655.3,147.802,2.63972,6.16101,0,0,-0.0610485,0.998135,-120,-120,100,1,0,0,0,10),
(7023983,2332,0,-14656.8,148.893,3.28866,5.09636,0,0,-0.559193,0.829038,-120,-120,100,1,0,0,0,10),
(20982,2332,0,-14655.1,146.671,2.23095,2.65289,0,0,0.970295,0.241925,-120,-120,100,1,0,0,0,10);
DELETE FROM `quest_end_scripts` WHERE `id` = 619;
INSERT INTO `quest_end_scripts` (`id`, `delay`, `priority`, `command`, `datalong`, `datalong2`, `datalong3`, `datalong4`, `target_param1`, `target_param2`, `target_type`, `data_flags`, `dataint`, `dataint2`, `dataint3`, `dataint4`, `x`, `y`, `z`, `o`, `condition_id`, `comments`) VALUES
(619,0,0,10,1494,120000,0,0,0,0,0,0,0,1494,-1,1,-14598.6,76.0563,-11.249,0.925025,0,'Enticing Negolash: Ruined Lifeboat - Summon Creature Negolash'),
(619,0,0,9,20984,120,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,'Enticing Negolash: Ruined Lifeboat - Respawn GameObject Barbequed Buzzard Wings'),
(619,0,0,9,7023983,120,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,'Enticing Negolash: Ruined Lifeboat - Respawn GameObject Barbequed Buzzard Wings'),
(619,0,0,9,20982,120,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,'Enticing Negolash: Ruined Lifeboat - Respawn GameObject Barbequed Buzzard Wings'),
(619,0,0,9,20987,120,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,'Enticing Negolash: Ruined Lifeboat - Respawn GameObject Barbequed Buzzard Wings'),
(619,0,0,9,20986,120,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,'Enticing Negolash: Ruined Lifeboat - Respawn GameObject Barbequed Buzzard Wings'),
(619,0,0,9,20985,120,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,'Enticing Negolash: Ruined Lifeboat - Respawn GameObject Barbequed Buzzard Wings'),
(619,0,0,9,20988,120,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,'Enticing Negolash: Ruined Lifeboat - Respawn GameObject Barbequed Buzzard Wings'),
(619,0,0,9,20989,120,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,'Enticing Negolash: Ruined Lifeboat - Respawn GameObject Barbequed Buzzard Wings'),
(619,0,0,9,20990,120,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,'Enticing Negolash: Ruined Lifeboat - Respawn GameObject Barbequed Buzzard Wings'),
(619,0,0,9,20991,120,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,'Enticing Negolash: Ruined Lifeboat - Respawn GameObject Barbequed Buzzard Wings'),
(619,0,0,9,20992,120,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,'Enticing Negolash: Ruined Lifeboat - Respawn GameObject Barbequed Buzzard Wings'),
(619,0,0,9,20993,120,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,'Enticing Negolash: Ruined Lifeboat - Respawn GameObject Barbequed Buzzard Wings'),
(619,0,0,9,20994,120,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,'Enticing Negolash: Ruined Lifeboat - Respawn GameObject Stranglevine Wine'),
(619,0,0,9,20995,120,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,'Enticing Negolash: Ruined Lifeboat - Respawn GameObject Stranglevine Wine'),
(619,0,0,9,20996,120,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,'Enticing Negolash: Ruined Lifeboat - Respawn GameObject Stranglevine Wine'),
(619,0,0,9,20997,120,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,'Enticing Negolash: Ruined Lifeboat - Respawn GameObject Stranglevine Wine'),
(619,0,0,9,20998,120,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,'Enticing Negolash: Ruined Lifeboat - Respawn GameObject Stranglevine Wine'),
(619,0,0,9,20999,120,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,'Enticing Negolash: Ruined Lifeboat - Respawn GameObject Baked Bread'),
(619,0,0,9,21000,120,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,'Enticing Negolash: Ruined Lifeboat - Respawn GameObject Baked Bread'),
(619,0,0,9,21001,120,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,'Enticing Negolash: Ruined Lifeboat - Respawn GameObject Baked Bread');


-- End of migration.
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
