-- 0002_e down (sqlite)
CREATE TABLE "members" (
  "id" INTEGER PRIMARY KEY,
  "name" TEXT NOT NULL,
  "born" TEXT,
  "boss" INTEGER REFERENCES "members" ("id")
);
CREATE TABLE "fees" (
  "member" INTEGER NOT NULL REFERENCES "members" ("id"),
  "year" INTEGER NOT NULL,
  "sum" NUMERIC NOT NULL,
  PRIMARY KEY ("member", "year")
);
CREATE INDEX "ix_members_name" ON "members" ("name");
DROP TABLE "things";
DROP TABLE "kinds";
