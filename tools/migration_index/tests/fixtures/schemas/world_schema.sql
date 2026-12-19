-- SYNTHETIC FIXTURE schema (not real world data). Used to prove keys from migration DDL.
CREATE TABLE IF NOT EXISTS `creature_template` (
  `entry` INT NOT NULL,
  `level` INT NOT NULL DEFAULT 1,
  `health` INT NOT NULL DEFAULT 100,
  `lootid` INT NOT NULL DEFAULT 0,
  PRIMARY KEY (`entry`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS `creature_custom` (
  `guid` INT NOT NULL,
  `id` INT NOT NULL,
  `level` INT NOT NULL DEFAULT 1,
  PRIMARY KEY (`guid`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS `creature_loot_template` (
  `entry` INT NOT NULL,
  `item` INT NOT NULL,
  `Chance` INT NULL DEFAULT NULL,
  PRIMARY KEY (`entry`, `item`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS `creature_unique` (
  `id` INT NOT NULL,
  `code` VARCHAR(16) NOT NULL,
  `note` VARCHAR(32) NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_code` (`code`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS `audit_log` (
  `id` INT NOT NULL AUTO_INCREMENT,
  `entry` INT NULL,
  `old_level` INT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS `no_pk_table` (
  `entry` INT NOT NULL,
  `note` VARCHAR(64) NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
