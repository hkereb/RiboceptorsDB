-- Migration 003: Add 'literature_hypothesis' to validation_status_enum
-- and 'telomeric' to genomic_context_enum, and correct stale TERRA / ChEBI values.
-- Safe and idempotent on existing PostgreSQL database volumes.

ALTER TYPE "validation_status_enum" ADD VALUE IF NOT EXISTS 'literature_hypothesis';
ALTER TYPE "genomic_context_enum" ADD VALUE IF NOT EXISTS 'telomeric';

-- Update existing TERRA records if migrating an already-seeded database volume.
UPDATE "riboceptor"
SET
  "genomic_context" = 'telomeric'::genomic_context_enum,
  "validation_status" = 'literature_hypothesis'::validation_status_enum
WHERE "name" ILIKE '%TERRA%';

-- Fix c-di-GMP ChEBI ID (CHEBI:48889 -> CHEBI:49537).
UPDATE "stimulus"
SET "chebi_id" = 'CHEBI:49537'
WHERE "chebi_id" = 'CHEBI:48889';

COMMENT ON COLUMN "riboceptor"."genomic_context" IS 'Genomic context (utr_5, utr_3, cds, intron, intergenic, telomeric, synthetic_construct, unknown)';
COMMENT ON COLUMN "riboceptor"."validation_status" IS 'Validation status (experimentally_verified / computationally_predicted / literature_hypothesis)';
