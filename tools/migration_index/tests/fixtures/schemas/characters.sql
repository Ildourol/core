-- SYNTHETIC FIXTURE characters baseline schema (not real data).
CREATE TABLE `characters` (
  `guid` INT UNSIGNED NOT NULL AUTO_INCREMENT,
  `account` INT UNSIGNED NOT NULL DEFAULT 0,
  `name` VARCHAR(12) NOT NULL DEFAULT '',
  PRIMARY KEY (`guid`),
  UNIQUE KEY `name` (`account`, `name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE `character_fixture` (
  `guid` INT UNSIGNED NOT NULL,
  `slot` TINYINT UNSIGNED NOT NULL,
  `value` INT NOT NULL DEFAULT 0,
  PRIMARY KEY (`guid`, `slot`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
