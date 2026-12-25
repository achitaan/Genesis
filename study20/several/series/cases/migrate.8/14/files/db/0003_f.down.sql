-- 0003_f down (sqlite)
DROP INDEX "uq_kinds_title";
DROP INDEX "ix_items_kind";
ALTER TABLE "items" RENAME TO "things";
CREATE TABLE "new_kinds" (
  "code" TEXT PRIMARY KEY CHECK ("code" IN ('a', 'b', 'c')),
  "title" TEXT NOT NULL
);
INSERT INTO "new_kinds" ("code", "title") SELECT "code", "title" FROM "kinds";
DROP TABLE "kinds";
ALTER TABLE "new_kinds" RENAME TO "kinds";
ALTER TABLE "things" DROP COLUMN "state";
-- note of things.kind: 'What it is'
CREATE TABLE "new_things" (
  "id" INTEGER PRIMARY KEY,
  "kind" TEXT NOT NULL REFERENCES "kinds" ("code") CHECK ("kind" IN ('a', 'b', 'c')),
  "size" TEXT DEFAULT 'big' CHECK ("size" IN ('small', 'big')),
  "look" TEXT NOT NULL,
  "use" TEXT NOT NULL DEFAULT 'home' CHECK ("use" IN ('home', 'work', 'other')),
  "way" TEXT NOT NULL CHECK ("way" IN ('up', 'down')),
  "mark" TEXT CHECK ("mark" IN ('x'))
);
INSERT INTO "new_things" ("id", "kind", "size", "look", "use", "way", "mark") SELECT "id", "kind", "size", "look", "use", "way", "mark" FROM "things";
DROP TABLE "things";
ALTER TABLE "new_things" RENAME TO "things";
-- note of things.way: none
CREATE INDEX "ix_things_kind" ON "things" ("kind");
