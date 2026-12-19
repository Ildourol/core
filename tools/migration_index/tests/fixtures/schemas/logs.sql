-- SYNTHETIC FIXTURE logs baseline schema (not real data).
CREATE TABLE `logs_fixture` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `message` VARCHAR(255) NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
