-- 0002_parts up (postgres)
CREATE TABLE "visits" (
  "id" BIGINT PRIMARY KEY,
  "member" INTEGER NOT NULL REFERENCES "members" ("id"),
  "day" DATE NOT NULL
);
COMMENT ON TABLE "visits" IS 'Of the hall';
COMMENT ON COLUMN "visits"."member" IS 'Who came';
ALTER TABLE "members" ADD COLUMN "left" DATE;
COMMENT ON COLUMN "members"."left" IS 'Last day';
COMMENT ON COLUMN "members"."name" IS 'As ''written''';
COMMENT ON COLUMN "members"."born" IS 'Day';
ALTER TABLE "members" DROP CONSTRAINT "members_boss_fkey";
COMMENT ON COLUMN "members"."boss" IS NULL;
COMMENT ON TABLE "members" IS 'All of them, also those who left';
ALTER TABLE "fees" DROP CONSTRAINT "fees_pkey";
ALTER TABLE "fees" ADD COLUMN "part" INTEGER NOT NULL DEFAULT 1;
COMMENT ON COLUMN "fees"."part" IS '1 or 2';
COMMENT ON COLUMN "fees"."member" IS 'Who';
ALTER TABLE "fees" ALTER COLUMN "sum" TYPE NUMERIC(8,2);
ALTER TABLE "fees" ADD PRIMARY KEY ("member", "year", "part");
COMMENT ON TABLE "fees" IS NULL;
