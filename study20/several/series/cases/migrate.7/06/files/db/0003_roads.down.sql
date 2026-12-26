-- 0003_roads down (sqlite)
CREATE TABLE "members" (
  "id" INTEGER PRIMARY KEY,
  "name" TEXT NOT NULL,
  "born" TEXT,
  "boss" INTEGER,
  "left" TEXT
);
CREATE TABLE "fees" (
  "member" INTEGER NOT NULL REFERENCES "members" ("id"),
  "year" INTEGER NOT NULL,
  "part" INTEGER NOT NULL DEFAULT 1,
  "sum" NUMERIC NOT NULL,
  PRIMARY KEY ("member", "year", "part")
);
CREATE TABLE "visits" (
  "id" INTEGER PRIMARY KEY,
  "member" INTEGER NOT NULL REFERENCES "members" ("id"),
  "day" TEXT NOT NULL
);
CREATE INDEX "ix_members_name" ON "members" ("name");
DROP TABLE "tolls";
DROP TABLE "roads";
DROP TABLE "firms";
DROP TABLE "towns";
