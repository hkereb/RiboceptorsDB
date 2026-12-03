import logging
import re
from typing import Any, Dict, Optional
import httpx
from app.config import settings

logger = logging.getLogger(__name__)

_PMID_URL_RE = re.compile(r"pubmed\.ncbi\.nlm\.nih\.gov/(\d+)", re.IGNORECASE)
_PMID_PREFIX_RE = re.compile(r"^(?:pmid\s*[:#]?\s*)?(\d+)$", re.IGNORECASE)


def normalize_pmid(raw_value: Optional[str]) -> Optional[str]:
    """Extract a clean numeric PubMed ID without prefixes, or return None."""
    if not raw_value:
        return None
    text = str(raw_value).strip()
    url_match = _PMID_URL_RE.search(text)
    if url_match:
        return url_match.group(1)
    prefix_match = _PMID_PREFIX_RE.match(text)
    if prefix_match:
        return prefix_match.group(1)
    return None


class ExternalBioAPIClient:
    """HTTP client for NCBI E-utilities (Taxonomy, PubMed) and RCSB PDB REST API."""

    NCBI_SUMMARY_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"
    NCBI_ESEARCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
    RCSB_ENTRY_URL = "https://data.rcsb.org/rest/v1/core/entry"

    @classmethod
    def fetch_ncbi_taxonomy(
        cls,
        ncbi_taxid: int,
        fallback_scientific_name: str,
        fallback_common_name: Optional[str] = None,
        fallback_rank: str = "species",
    ) -> Dict[str, Any]:
        """Pobiera nazwę naukową, zwyczajową i rangę z NCBI Taxonomy API."""
        try:
            params = {
                "db": "taxonomy",
                "id": str(ncbi_taxid),
                "retmode": "json",
                "email": settings.ncbi_email,
            }
            with httpx.Client(timeout=settings.external_api_timeout) as client:
                resp = client.get(cls.NCBI_SUMMARY_URL, params=params)
                resp.raise_for_status()
                data = resp.json()

            record = data.get("result", {}).get(str(ncbi_taxid), {})
            sci_name = record.get("scientificname") or fallback_scientific_name
            common_name = record.get("commonname") or fallback_common_name
            rank = record.get("rank") or fallback_rank

            logger.info(f"[NCBI API] Pobrano takson {ncbi_taxid}: {sci_name} ({rank})")
            return {
                "ncbi_taxid": ncbi_taxid,
                "scientific_name": sci_name,
                "common_name": common_name,
                "rank": rank.lower(),
            }
        except Exception as exc:
            logger.warning(
                f"[NCBI API Fallback] Nie udało się pobrać taxid={ncbi_taxid} ({exc}). "
                f"Używam danych lokalnych: {fallback_scientific_name}."
            )
            return {
                "ncbi_taxid": ncbi_taxid,
                "scientific_name": fallback_scientific_name,
                "common_name": fallback_common_name,
                "rank": fallback_rank.lower(),
            }

    @classmethod
    def fetch_rcsb_pdb_metadata(
        cls,
        pdb_id: str,
        fallback_resolution: Optional[float] = None,
        fallback_method: str = "X-RAY DIFFRACTION",
    ) -> Dict[str, Any]:
        """Pobiera rozdzielczość (Å) oraz metodę eksperymentalną z RCSB PDB API."""
        clean_id = pdb_id.strip().upper()
        try:
            url = f"{cls.RCSB_ENTRY_URL}/{clean_id}"
            with httpx.Client(timeout=settings.external_api_timeout) as client:
                resp = client.get(url)
                resp.raise_for_status()
                data = resp.json()

            exptl = data.get("exptl", [{}])
            method = exptl[0].get("method", fallback_method) if exptl else fallback_method

            info = data.get("rcsb_entry_info", {})
            res_list = info.get("resolution_combined", [])
            resolution = float(res_list[0]) if res_list else fallback_resolution

            logger.info(
                f"[RCSB PDB API] Pobrano strukturę {clean_id}: {method}, res={resolution} Å"
            )
            return {
                "pdb_id": clean_id,
                "resolution": resolution,
                "method": method,
            }
        except Exception as exc:
            logger.warning(
                f"[RCSB PDB Fallback] Błąd dla {clean_id} ({exc}). Używam danych lokalnych."
            )
            return {
                "pdb_id": clean_id,
                "resolution": fallback_resolution,
                "method": fallback_method,
            }

    @classmethod
    def resolve_pmid(
        cls,
        doi: Optional[str] = None,
        title: Optional[str] = None,
    ) -> Optional[str]:
        """Resolve an unambiguous PubMed ID via NCBI E-utilities using DOI or exact title."""
        queries = []
        if doi and doi.strip():
            queries.append(f'"{doi.strip()}"[DOI]')
        if title and title.strip():
            queries.append(f'"{title.strip()}"[Title]')

        if not queries:
            return None

        with httpx.Client(timeout=settings.external_api_timeout) as client:
            for term in queries:
                try:
                    resp = client.get(
                        cls.NCBI_ESEARCH_URL,
                        params={
                            "db": "pubmed",
                            "term": term,
                            "retmode": "json",
                            "retmax": "2",
                            "email": settings.ncbi_email,
                        },
                    )
                    resp.raise_for_status()
                    id_list = resp.json().get("esearchresult", {}).get("idlist", [])
                    # Only accept an unambiguous single PubMed match.
                    if len(id_list) == 1:
                        return normalize_pmid(id_list[0])
                except Exception as exc:
                    logger.warning(f"[PubMed API] Lookup failed for term={term}: {exc}")

        return None