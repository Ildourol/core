-- turtle-dump: on top
-- Touch of Zanzil (2608): give the remaining quest translations the target-me instructions.
DROP PROCEDURE IF EXISTS add_migration;
DELIMITER ??
CREATE PROCEDURE `add_migration`()
BEGIN
IF NOT EXISTS (SELECT 1 FROM `migrations` WHERE `id` = '20261217130100') THEN

UPDATE `locales_quest`
SET
    `Details_loc1` = REPLACE(`Details_loc1`, '/치료할 준비가 되면 누워요, $N.',
        '치료할 준비가 되면, $N, 저를 대상으로 지정하고 /누워를 입력하세요.'),
    `Objectives_loc1` = REPLACE(`Objectives_loc1`, '닥 믹실픽실에게 검사를 받으려면 "/누워"야 합니다.',
        '닥 믹실픽실을 대상으로 지정하고 "/누워"를 입력하세요.'),
    `RequestItemsText_loc1` = '검사 준비가 되면 저를 대상으로 지정하고 /누워를 입력하세요. 그러면 제가 정맥 절개를 시작하겠습니다.',
    `RequestItemsText_loc2` = 'Lorsque vous serez prêt pour l''examen, ciblez-moi et tapez /coucher. Je commencerai alors la phlébotomie.',
    `RequestItemsText_loc3` = 'Wenn Ihr bereit seid für die Untersuchung, nehmt mich ins Ziel und gebt /hinlegen ein. Dann fange ich mit der Phlebotomie an.',
    `RequestItemsText_loc6` = 'Cuando esté listo para el examen, seleccióneme como objetivo y escriba /lay. Entonces comenzaré la flebotomía.',
    `RequestItemsText_loc7` = 'Cuando esté listo para el examen, seleccióneme como objetivo y escriba /lay. Entonces comenzaré la flebotomía.'
WHERE `entry` = 2608;

INSERT INTO `migrations` (`id`) VALUES ('20261217130100');
END IF;
END??
DELIMITER ;
CALL add_migration();
DROP PROCEDURE IF EXISTS add_migration;
