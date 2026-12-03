"""Backfill or verify numeric PubMed IDs (reference.pmid) from local fields and NCBI E-utilities."""

import argparse
import logging
from typing import Dict, Optional
from sqlalchemy.orm import Session, joinedload

from app.database import SessionLocal
from app.models import Reference
from app.services.external_apis import ExternalBioAPIClient, normalize_pmid

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
logger = logging.getLogger(__name__)


def _extract_local_pmid(ref: Reference) -> Optional[str]:
    for candidate in [ref.pmid, ref.url]:
        pmid = normalize_pmid(candidate)
        if pmid:
            return pmid
    for es in ref.evidence_sources:
        pmid = normalize_pmid(es.external_accession)
        if pmid:
            return pmid
    return None


def backfill_pmids(
    db: Session,
    use_api: bool = True,
    verify_existing: bool = False,
    dry_run: bool = False,
) -> Dict[str, int]:
    """Populate missing reference.pmid values without guessing; leave unresolved entries NULL."""
    stats = {"updated": 0, "unresolved": 0, "verified": 0, "mismatches": 0}
    references = (
        db.query(Reference)
        .options(joinedload(Reference.evidence_sources))
        .order_by(Reference.id.asc())
        .all()
    )

    for ref in references:
        if ref.pmid:
            clean_existing = normalize_pmid(ref.pmid)
            if clean_existing != ref.pmid:
                logger.info(
                    f"[Reference #{ref.id}] Normalizing pmid {ref.pmid!r} -> {clean_existing!r}"
                )
                if not dry_run:
                    ref.pmid = clean_existing
                stats["updated"] += 1

            if verify_existing and use_api:
                api_pmid = ExternalBioAPIClient.resolve_pmid(doi=ref.doi, title=ref.title)
                if api_pmid is None:
                    logger.warning(
                        f"[Reference #{ref.id}] Could not verify pmid={ref.pmid} via PubMed API."
                    )
                elif api_pmid != clean_existing:
                    logger.warning(
                        f"[Reference #{ref.id}] MISMATCH stored={clean_existing} vs PubMed={api_pmid} "
                        f"(doi={ref.doi!r}, title={ref.title!r})"
                    )
                    stats["mismatches"] += 1
                else:
                    stats["verified"] += 1
            continue

        resolved = _extract_local_pmid(ref)
        source_label = "local metadata"
        if not resolved and use_api:
            resolved = ExternalBioAPIClient.resolve_pmid(doi=ref.doi, title=ref.title)
            source_label = "NCBI E-utilities"

        if resolved:
            logger.info(
                f"[Reference #{ref.id}] Resolved PMID {resolved} via {source_label} "
                f"(doi={ref.doi!r})"
            )
            if not dry_run:
                ref.pmid = resolved
                if not ref.url:
                    ref.url = f"https://pubmed.ncbi.nlm.nih.gov/{resolved}/"
            stats["updated"] += 1
        else:
            logger.info(
                f"[Reference #{ref.id}] Unresolved -> leaving pmid=NULL "
                f"(doi={ref.doi!r}, title={ref.title!r})"
            )
            stats["unresolved"] += 1

    if not dry_run:
        db.commit()

    return stats


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Backfill or verify reference.pmid values using local metadata and NCBI PubMed."
    )
    parser.add_argument(
        "--local-only",
        action="store_true",
        help="Only parse existing URLs and external_accession fields without calling NCBI API.",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Verify already-populated PMIDs against NCBI E-utilities.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report planned updates without committing to the database.",
    )
    args = parser.parse_args()

    db = SessionLocal()
    try:
        stats = backfill_pmids(
            db,
            use_api=not args.local_only,
            verify_existing=args.verify,
            dry_run=args.dry_run,
        )
        logger.info(f"PMID backfill finished: {stats}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
