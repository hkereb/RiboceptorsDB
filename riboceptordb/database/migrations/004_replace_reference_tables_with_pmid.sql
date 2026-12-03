-- Migration 004: Replace separate reference/evidence_source tables with direct
-- numeric PubMed ID (pmid) attributes on riboceptor, motif_stimulus_senses, and structure_3d.
-- Safe and idempotent on existing PostgreSQL volumes.

BEGIN;

ALTER TABLE "riboceptor"
  ADD COLUMN IF NOT EXISTS "pmid" varchar(32);

ALTER TABLE "motif_stimulus_senses"
  ADD COLUMN IF NOT EXISTS "pmid" varchar(32);

ALTER TABLE "structure_3d"
  ADD COLUMN IF NOT EXISTS "pmid" varchar(32);

-- Migrate existing PMIDs from legacy evidence_source/reference tables if they exist.
DO $$
BEGIN
  IF to_regclass('public.evidence_source') IS NOT NULL
     AND to_regclass('public.reference') IS NOT NULL THEN

    -- 1. Primary riboceptor PMID (earliest linked numeric PMID per riboceptor).
    UPDATE "riboceptor" r
    SET "pmid" = sub.pmid
    FROM (
      SELECT DISTINCT ON (es.riboceptor_id)
        es.riboceptor_id,
        ref.pmid
      FROM "evidence_source" es
      JOIN "reference" ref ON ref.id = es.reference_id
      WHERE ref.pmid IS NOT NULL
        AND ref.pmid ~ '^[0-9]+$'
      ORDER BY es.riboceptor_id, es.id ASC
    ) sub
    WHERE r.id = sub.riboceptor_id
      AND r.pmid IS NULL;

    -- 2. Stimulus-sensing PMID: default to motif/riboceptor primary PMID.
    UPDATE "motif_stimulus_senses" mss
    SET "pmid" = r.pmid
    FROM "structural_motif" m
    JOIN "riboceptor" r ON r.id = m.riboceptor_id
    WHERE mss.motif_id = m.id
      AND mss.pmid IS NULL
      AND r.pmid IS NOT NULL;

    -- Curated gold-standard refinement: TCT8-4 theophylline Kd (320 nM) from Jenison et al. 1994.
    UPDATE "motif_stimulus_senses" mss
    SET "pmid" = '7510417'
    FROM "structural_motif" m
    WHERE mss.motif_id = m.id
      AND m.name ILIKE '%TCT8-4%';

    -- 3. 3D structure PMIDs for gold-standard PDB entries, falling back to riboceptor PMID.
    UPDATE "structure_3d"
    SET "pmid" = '16728979'
    WHERE upper("pdb_id") = '2GDI'
      AND "pmid" IS NULL;

    UPDATE "structure_3d"
    SET "pmid" = '41277687'
    WHERE upper("pdb_id") = '9EBV'
      AND "pmid" IS NULL;

    UPDATE "structure_3d" s3d
    SET "pmid" = r.pmid
    FROM "structural_motif" m
    JOIN "riboceptor" r ON r.id = m.riboceptor_id
    WHERE s3d.motif_id = m.id
      AND s3d.pmid IS NULL
      AND r.pmid IS NOT NULL;
  END IF;
END
$$;

-- Add numeric-only CHECK constraints safely.
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'chk_riboceptor_pmid_numeric'
      AND conrelid = 'public.riboceptor'::regclass
  ) THEN
    ALTER TABLE "riboceptor"
      ADD CONSTRAINT chk_riboceptor_pmid_numeric
      CHECK ("pmid" IS NULL OR "pmid" ~ '^[0-9]+$');
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'chk_motif_stimulus_senses_pmid_numeric'
      AND conrelid = 'public.motif_stimulus_senses'::regclass
  ) THEN
    ALTER TABLE "motif_stimulus_senses"
      ADD CONSTRAINT chk_motif_stimulus_senses_pmid_numeric
      CHECK ("pmid" IS NULL OR "pmid" ~ '^[0-9]+$');
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'chk_structure_3d_pmid_numeric'
      AND conrelid = 'public.structure_3d'::regclass
  ) THEN
    ALTER TABLE "structure_3d"
      ADD CONSTRAINT chk_structure_3d_pmid_numeric
      CHECK ("pmid" IS NULL OR "pmid" ~ '^[0-9]+$');
  END IF;
END
$$;

CREATE INDEX IF NOT EXISTS idx_riboceptor_pmid ON "riboceptor" ("pmid");
CREATE INDEX IF NOT EXISTS idx_motif_stimulus_senses_pmid ON "motif_stimulus_senses" ("pmid");
CREATE INDEX IF NOT EXISTS idx_structure_3d_pmid ON "structure_3d" ("pmid");

DROP TABLE IF EXISTS "evidence_source";
DROP TABLE IF EXISTS "reference";
DROP TYPE IF EXISTS "source_type_enum";

COMMENT ON COLUMN "riboceptor"."pmid" IS 'Numeric PubMed ID (PMID) of the primary publication characterizing or proposing the riboceptor (e.g. 20705859)';
COMMENT ON COLUMN "motif_stimulus_senses"."pmid" IS 'Numeric PubMed ID (PMID) of the publication supporting the stimulus interaction or Kd value';
COMMENT ON COLUMN "structure_3d"."pmid" IS 'Numeric PubMed ID (PMID) of the publication reporting the 3D structure (e.g. 16728979)';

COMMIT;
