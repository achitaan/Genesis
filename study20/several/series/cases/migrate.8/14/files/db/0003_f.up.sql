-- 0003_f up (sqlite)
DROP INDEX "ix_things_kind";
ALTER TABLE "things" RENAME TO "items";
CREATE TABLE "new_kinds" (
  "code" TEXT PRIMARY KEY CHECK ("code" IN ('a', 'b', 'c')),
  "title" TEXT NOT NULL CHECK ("title" IN ('one', 'two'))
);
INSERT INTO "new_kinds" ("code", "title") SELECT "code", "title" FROM "kinds";
DROP TABLE "kinds";
ALTER TABLE "new_kinds" RENAME TO "kinds";
ALTER TABLE "items" ADD COLUMN "state" TEXT NOT NULL DEFAULT 'new' CHECK ("state" IN ('new', 'old'));
-- note of items.kind: none
CREATE TABLE "new_items" (
  "id" INTEGER PRIMARY KEY,
  "kind" TEXT REFERENCES "kinds" ("code") CHECK ("kind" IN ('a', 'b', 'c')),
  "size" TEXT DEFAULT 'tiny' CHECK ("size" IN ('tiny', 'small')),
  "look" TEXT NOT NULL CHECK ("look" IN ('red', 'green')),
  "use" TEXT,
  "way" TEXT NOT NULL CHECK ("way" IN ('down', 'left', 'up')),
  "mark" INTEGER,
  "state" TEXT NOT NULL DEFAULT 'new' CHECK ("state" IN ('new', 'old'))
);
INSERT INTO "new_items" ("id", "kind", "size", "look", "use", "way", "mark", "state") SELECT "id", "kind", "size", "look", "use", "way", "mark", "state" FROM "items";
DROP TABLE "items";
ALTER TABLE "new_items" RENAME TO "items";
-- note of items.way: 'Where to'
CREATE UNIQUE INDEX "uq_kinds_title" ON "kinds" ("title");
CREATE INDEX "ix_items_kind" ON "items" ("kind");
