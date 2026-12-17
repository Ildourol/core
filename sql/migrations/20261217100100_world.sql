-- turtle-dump: on top
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261217100100') THEN

-- The Touch of Zanzil (2608): EventAI receives /lay only when the emote targets Doc Mixilpixil.
UPDATE `quest_template`
SET `Details` = REPLACE(`Details`, '/lay down when you''re ready for the treatment, $N.',
    'When you''re ready for the treatment, $N, target me and type /lay.'),
    `Objectives` = REPLACE(`Objectives`, '/Lay down to be examined by Doc Mixilpixil.',
    'Target Doc Mixilpixil and type /lay to be examined.'),
    `RequestItemsText` = 'When you''re ready for the examination, target me and type /lay. Then I''ll begin the phlebotomy.'
WHERE `entry` = 2608;

-- Give the same instructions in the existing quest translations.
UPDATE `locales_quest`
SET `Details_loc2` = REPLACE(`Details_loc2`, 'Allongez-vous (/coucher) quand vous serez $gprêt:prête; pour le traitement, $N.',
    'Quand vous serez $gprêt:prête; pour le traitement, $N, ciblez-moi et tapez /coucher.'),
    `Details_loc3` = REPLACE(`Details_loc3`, 'solltet Ihr Euch bitte /hinlegen.', 'nehmt mich bitte ins Ziel und gebt /hinlegen ein.'),
    `Details_loc4` = REPLACE(`Details_loc4`, '准备好了之后就躺下（使用/lay指令），$N。', '准备好了就选中我，然后输入/lay躺下，$N。'),
    `Details_loc6` = REPLACE(`Details_loc6`, 'Túmbate cuando estés $gpreparado:preparada; para el tratamiento, $n.',
    'Cuando estés $gpreparado:preparada; para el tratamiento, $n, seleccióname como objetivo y escribe /lay.'),
    `Details_loc7` = REPLACE(`Details_loc7`, 'Túmbate cuando estés $gpreparado:preparada; para el tratamiento, $n.',
    'Cuando estés $gpreparado:preparada; para el tratamiento, $n, seleccióname como objetivo y escribe /lay.'),
    `Details_loc8` = REPLACE(`Details_loc8`, 'Ложитесь, и приступим к лечению, $N!', 'Выберите меня целью и введите /лечь, и приступим к лечению, $N!'),
    `Objectives_loc2` = REPLACE(`Objectives_loc2`, 'S''allonger (/coucher) pour être $gexaminé:examinée; par le docteur Mixilpixil.',
    'Ciblez le docteur Mixilpixil et tapez /coucher pour être $gexaminé:examinée;.'),
    `Objectives_loc3` = REPLACE(`Objectives_loc3`, 'Ihr solltet Euch /hinlegen, damit Dok Mixilpixil Euch untersuchen kann.',
    'Nehmt Dok Mixilpixil ins Ziel und gebt /hinlegen ein, damit er Euch untersuchen kann.'),
    `Objectives_loc4` = REPLACE(`Objectives_loc4`, '用/lay指令躺下，接受道克·米希匹克斯的治疗。', '选中道克·米希匹克斯，然后输入/lay躺下，让他为你检查。'),
    `Objectives_loc6` = REPLACE(`Objectives_loc6`, 'Túmbate para que te examine Doc Mixilpixil.', 'Selecciona a Doc Mixilpixil como objetivo y escribe /lay para que te examine.'),
    `Objectives_loc7` = REPLACE(`Objectives_loc7`, 'Túmbate para que te examine Doc Mixilpixil.', 'Selecciona a Doc Mixilpixil como objetivo y escribe /lay para que te examine.'),
    `Objectives_loc8` = REPLACE(`Objectives_loc8`, 'Лягте на землю (действие /lay) для осмотра Доком Миксиль-Пиксилем',
    'Выберите Дока Миксиль-Пиксиля целью и введите /лечь, чтобы он вас осмотрел'),
    `RequestItemsText_loc4` = '准备好了就选中我，然后输入/lay躺下，我就给你抽血。',
    `RequestItemsText_loc8` = 'Когда будешь $готов:готова;, выбери меня целью и введи /лечь. Тогда начнем обследование.'
WHERE `entry` = 2608;

-- Correct the doctor's spoken instructions when the player accepts the examination.
UPDATE `broadcast_text`
SET `male_text` = 'Target me and type /lay, $n. I promise, this won''t hurt a bit!'
WHERE `entry` = 3567;

-- Replace the spoken cue in the existing broadcast translations.
UPDATE `locales_broadcast_text`
SET `male_text_loc1` = '나를 대상으로 지정하고 /누워를 입력하시오, $n. 절대 아프지 않다니까!',
    `male_text_loc2` = 'Ciblez-moi et tapez /coucher, $n. Ça ne fait pas mal, je vous le promets !',
    `male_text_loc3` = 'Nehmt mich ins Ziel und gebt /hinlegen ein, $n. Ich verspreche, es tut auch gar nicht weh!',
    `male_text_loc4` = '$n，选中我，然后输入/lay躺下。我保证你不会受到伤害的！',
    `male_text_loc5` = '$n，選中我，然後輸入/lay躺下。我保證你不會受到傷害的！',
    `male_text_loc6` = 'Seleccióname como objetivo y escribe /lay, $n. ¡Te prometo que esto no te va a doler nada!',
    `male_text_loc7` = 'Seleccióname como objetivo y escribe /lay, $n. ¡Te prometo que esto no te va a doler nada!',
    `male_text_loc8` = '$n, выбери меня целью и введи /лечь. Больно не будет, обещаю!'
WHERE `entry` = 3567;

INSERT INTO `migrations` (`id`) VALUES ('20261217100100');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
