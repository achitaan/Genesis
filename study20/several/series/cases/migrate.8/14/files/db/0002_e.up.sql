-- 0002_e up (sqlite)
CREATE TABLE "kinds" (
  "code" TEXT PRIMARY KEY CHECK ("code" IN ('a', 'b', 'c')),
  "title" TEXT NOT NULL
);
CREATE TABLE "things" (
  "id" INTEGER PRIMARY KEY,
  "kind" TEXT NOT NULL REFERENCES "kinds" ("code") CHECK ("kind" IN ('a', 'b', 'c')),
  "size" TEXT DEFAULT 'big' CHECK ("size" IN ('small', 'big')),
  "look" TEXT NOT NULL,
  "use" TEXT NOT NULL DEFAULT 'home' CHECK ("use" IN ('home', 'work', 'other')),
  "way" TEXT NOT NULL CHECK ("way" IN ('up', 'down')),
  "mark" TEXT CHECK ("mark" IN ('x'))
);
CREATE INDEX "ix_things_kind" ON "things" ("kind");
DROP TABLE "fees";
DROP TABLE "members";
