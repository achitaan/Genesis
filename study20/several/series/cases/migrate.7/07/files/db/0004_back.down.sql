-- 0004_back down (mysql)
CREATE TABLE `towns` (
  `id` INT PRIMARY KEY,
  `name` TEXT NOT NULL
);
CREATE TABLE `firms` (
  `id` INT PRIMARY KEY,
  `name` TEXT NOT NULL
);
CREATE TABLE `roads` (
  `id` INT PRIMARY KEY,
  `start` INT NOT NULL REFERENCES `towns` (`id`),
  `goal` INT NOT NULL REFERENCES `towns` (`id`),
  `owner` INT REFERENCES `firms` (`id`),
  `length` DECIMAL(6,1) NOT NULL DEFAULT 0
);
CREATE TABLE `tolls` (
  `road` INT NOT NULL,
  `year` INT NOT NULL,
  `price` INT,
  PRIMARY KEY (`road`, `year`)
);
CREATE INDEX `ix_roads_start_goal` ON `roads` (`start`, `goal`);
CREATE UNIQUE INDEX `uq_roads_goal` ON `roads` (`goal`);
DROP TABLE `visits`;
DROP TABLE `fees`;
DROP TABLE `members`;
