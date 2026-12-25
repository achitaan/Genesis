-- 0002_parts down (postgres)
ALTER TABLE "members" DROP COLUMN "left";
COMMENT ON COLUMN "members"."name" IS 'As written';
COMMENT ON COLUMN "members"."born" IS NULL;
ALTER TABLE "members" ADD CONSTRAINT "members_boss_fkey" FOREIGN KEY ("boss") REFERENCES "members" ("id");
COMMENT ON COLUMN "members"."boss" IS 'May be empty';
COMMENT ON TABLE "members" IS 'All of them';
ALTER TABLE "fees" DROP CONSTRAINT "fees_pkey";
ALTER TABLE "fees" DROP COLUMN "part";
COMMENT ON COLUMN "fees"."member" IS NULL;
ALTER TABLE "fees" ALTER COLUMN "sum" TYPE NUMERIC(6,2);
ALTER TABLE "fees" ADD PRIMARY KEY ("member", "year");
COMMENT ON TABLE "fees" IS 'Per year';
DROP TABLE "visits";
