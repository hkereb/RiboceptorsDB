-- Migration 001: Decouple orphan ligand status (is_orphan) from validation_status_enum.
-- Safe and idempotent on existing PostgreSQL database volumes (v1.5 or v1.6).

BEGIN;

ALTER TABLE "riboceptor"
  ADD COLUMN IF NOT EXISTS "is_orphan" boolean NOT NULL DEFAULT false;

CREATE INDEX IF NOT EXISTS idx_riboceptor_is_orphan ON "riboceptor" ("is_orphan");

DO $$
DECLARE
  has_prediction_metadata boolean;
  has_evidence_source boolean;
BEGIN
  IF EXISTS (
    SELECT 1
    FROM pg_enum e
    JOIN pg_type t ON e.enumtypid = t.oid
    WHERE t.typname = 'validation_status_enum'
      AND e.enumlabel = 'orphan'
  ) THEN
    SELECT EXISTS (
      SELECT 1
      FROM information_schema.columns
      WHERE table_schema = 'public'
        AND table_name = 'riboceptor'
        AND column_name = 'prediction_metadata'
    ) INTO has_prediction_metadata;

    SELECT EXISTS (
      SELECT 1
      FROM information_schema.tables
      WHERE table_schema = 'public'
        AND table_name = 'evidence_source'
    ) INTO has_evidence_source;

    IF has_prediction_metadata AND has_evidence_source THEN
      EXECUTE $sql$
        UPDATE "riboceptor" r
        SET
          "is_orphan" = true,
          "validation_status" = CASE
            WHEN r."prediction_metadata" IS NOT NULL THEN 'computationally_predicted'::validation_status_enum
            WHEN EXISTS (
              SELECT 1
              FROM "evidence_source" es
              WHERE es."riboceptor_id" = r."id"
                AND es."source_type" = 'experimental_literature'
            ) THEN 'experimentally_verified'::validation_status_enum
            ELSE 'computationally_predicted'::validation_status_enum
          END
        WHERE r."validation_status"::text = 'orphan'
      $sql$;
    ELSE
      UPDATE "riboceptor"
      SET
        "is_orphan" = true,
        "validation_status" = 'computationally_predicted'::validation_status_enum
      WHERE "validation_status"::text = 'orphan';
    END IF;

    CREATE TYPE "validation_status_enum_new" AS ENUM (
      'experimentally_verified',
      'computationally_predicted'
    );

    ALTER TABLE "riboceptor"
      ALTER COLUMN "validation_status" DROP DEFAULT,
      ALTER COLUMN "validation_status" TYPE "validation_status_enum_new"
        USING ("validation_status"::text::"validation_status_enum_new"),
      ALTER COLUMN "validation_status" SET DEFAULT 'experimentally_verified';

    DROP TYPE "validation_status_enum";
    ALTER TYPE "validation_status_enum_new" RENAME TO "validation_status_enum";
  END IF;
END
$$;

COMMENT ON COLUMN "riboceptor"."validation_status" IS '(experimentally_verified / computationally_predicted)';
COMMENT ON COLUMN "riboceptor"."is_orphan" IS 'does riboceptor have unknown physiological ligand';

COMMIT;
