-- 0003_roads up (sqlite)
CREATE TABLE "towns" (
  "id" INTEGER PRIMARY KEY,
  "name" TEXT NOT NULL
);
CREATE TABLE "firms" (
  "id" INTEGER PRIMARY KEY,
  "name" TEXT NOT NULL
);
CREATE TABLE "roads" (
  "id" INTEGER PRIMARY KEY,
  "start" INTEGER NOT NULL REFERENCES "towns" ("id"),
  "goal" INTEGER NOT NULL REFERENCES "towns" ("id"),
  "owner" INTEGER REFERENCES "firms" ("id"),
  "length" NUMERIC NOT NULL DEFAULT 0
);
CREATE TABLE "tolls" (
  "road" INTEGER NOT NULL,
  "year" INTEGER NOT NULL,
  "price" INTEGER,
  PRIMARY KEY ("road", "year")
);
CREATE INDEX "ix_roads_start_goal" ON "roads" ("start", "goal");
CREATE UNIQUE INDEX "uq_roads_goal" ON "roads" ("goal");
DROP TABLE "visits";
DROP TABLE "fees";
DROP TABLE "members";
