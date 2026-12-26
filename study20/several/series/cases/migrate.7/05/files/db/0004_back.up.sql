-- 0004_back up (mysql)
CREATE TABLE `members` (
  `id` INT PRIMARY KEY COMMENT 'From the card',
  `name` VARCHAR(60) NOT NULL COMMENT 'As ''written''',
  `born` DATE COMMENT 'Day',
  `boss` INT,
  `left` DATE COMMENT 'Last day'
) COMMENT 'All of them, also those who left';
CREATE TABLE `fees` (
  `member` INT NOT NULL REFERENCES `members` (`id`) COMMENT 'Who',
  `year` INT NOT NULL COMMENT 'Four digits',
  `part` INT NOT NULL DEFAULT 1 COMMENT '1 or 2',
  `sum` DECIMAL(8,2) NOT NULL,
  PRIMARY KEY (`member`, `year`, `part`)
);
CREATE TABLE `visits` (
  `id` BIGINT PRIMARY KEY,
  `member` INT NOT NULL REFERENCES `members` (`id`) COMMENT 'Who came',
  `day` DATE NOT NULL
) COMMENT 'Of the hall';
CREATE INDEX `ix_members_name` ON `members` (`name`);
DROP TABLE `tolls`;
DROP TABLE `roads`;
DROP TABLE `firms`;
DROP TABLE `towns`;
