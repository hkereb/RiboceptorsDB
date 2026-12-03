import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import List, Optional
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.database import SessionLocal, get_db
from app.models import (
    GenomicContextEnum,
    InteractionTypeEnum,
    MotifCofactorNeeds,
    MotifRibozymeIntersection,
    MotifStimulusSenses,
    Riboceptor,
    RiboceptorMechanismTriggers,
    StimulusCategoryEnum,
    StructuralMotif,
    Taxonomy,
    ValidationStatusEnum,
)
from app.schemas import (
    CofactorNeedOut,
    IntersectionOut,
    MechanismOut,
    RiboceptorDetailOut,
    RiboceptorSummaryOut,
    RibozymeOut,
    StimulusSenseOut,
    StructuralMotifOut,
    Structure3DOut,
    TaxonomyOut,
)
from app.services.external_apis import ExternalBioAPIClient, normalize_pmid
from app.services.seed_gold_standard import seed_database

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def _collect_pmids(rec: Riboceptor) -> List[str]:
    pmids: List[str] = []

    def _add(raw: Optional[str]) -> None:
        clean = normalize_pmid(raw)
        if clean and clean not in pmids:
            pmids.append(clean)

    _add(rec.pmid)
    for m in sorted(rec.motifs, key=lambda x: x.start_coord):
        for sl in sorted(m.stimulus_links, key=lambda x: x.id):
            _add(sl.pmid)
        for s3d in sorted(m.structures_3d, key=lambda x: x.id):
            _add(s3d.pmid)
    return pmids


def build_taxonomy_subtree_cte(root_taxid: int):
    """
    Build a recursive CTE (WITH RECURSIVE) returning the full taxonomy subtree
    for the given ncbi_taxid (root plus all descendants).
    Uses idx_taxonomy_parent_id and idx_riboceptor_taxonomy_id.
    """
    subtree = (
        select(Taxonomy.ncbi_taxid)
        .where(Taxonomy.ncbi_taxid == root_taxid)
        .cte(name="taxonomy_subtree", recursive=True)
    )
    recursive_step = select(Taxonomy.ncbi_taxid).join(
        subtree, Taxonomy.parent_id == subtree.c.ncbi_taxid
    )
    return subtree.union(recursive_step)


def build_active_taxonomy_ancestors_cte():
    """
    Recursively (WITH RECURSIVE) return all taxa linked to riboceptors
    along with their ancestors in the NCBI Taxonomy tree.
    """
    ancestors = (
        select(Taxonomy.ncbi_taxid, Taxonomy.parent_id)
        .join(Riboceptor, Riboceptor.taxonomy_id == Taxonomy.ncbi_taxid)
        .distinct()
        .cte(name="active_taxonomy_ancestors", recursive=True)
    )
    recursive_step = select(Taxonomy.ncbi_taxid, Taxonomy.parent_id).join(
        ancestors, Taxonomy.ncbi_taxid == ancestors.c.parent_id
    )
    return ancestors.union(recursive_step)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db = SessionLocal()
    try:
        seed_database(db)
    except Exception as exc:
        logger.error(f"Error initializing Gold Standard seed data: {exc}")
    finally:
        db.close()
    yield


app = FastAPI(
    title="RiboceptorDB REST API",
    description="Relational database and domain analysis engine for RNA-based molecular switches.",
    version="1.7.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


FRONTEND_INDEX = Path(__file__).resolve().parents[2] / "frontend" / "index.html"


@app.get("/", include_in_schema=False)
def serve_frontend():
    if FRONTEND_INDEX.is_file():
        return FileResponse(FRONTEND_INDEX)
    return {
        "message": "RiboceptorDB API is running.",
        "docs": "/docs",
        "health": "/api/health",
    }


@app.get("/api/health")
def health_check():
    return {"status": "healthy", "schema_version": "1.7"}


@app.get("/api/filters")
def get_available_filters(db: Session = Depends(get_db)):
    """Return available dictionary values for UI filters (including parent taxonomic ranks)."""
    active_taxa = build_active_taxonomy_ancestors_cte()
    organisms = (
        db.query(Taxonomy)
        .options(joinedload(Taxonomy.rank))
        .filter(Taxonomy.ncbi_taxid.in_(select(active_taxa.c.ncbi_taxid)))
        .order_by(Taxonomy.parent_id.is_not(None), Taxonomy.scientific_name.asc())
        .all()
    )
    return {
        "organisms": [
            {
                "ncbi_taxid": org.ncbi_taxid,
                "scientific_name": org.scientific_name,
                "common_name": org.common_name,
                "parent_id": org.parent_id,
                "rank_name": org.rank.name,
            }
            for org in organisms
        ],
        "genomic_contexts": [g.value for g in GenomicContextEnum],
        "stimulus_categories": [c.value for c in StimulusCategoryEnum],
        "validation_statuses": [v.value for v in ValidationStatusEnum],
        "orphan_options": [
            {"value": False, "label": "Known ligand"},
            {"value": True, "label": "Orphan (unknown ligand)"},
        ],
        "interaction_types": [i.value for i in InteractionTypeEnum],
    }


@app.get("/api/taxonomy/{ncbi_taxid}/descendants", response_model=List[TaxonomyOut])
def get_taxonomy_descendants(ncbi_taxid: int, db: Session = Depends(get_db)):
    """
    Return the full taxonomy subtree (root plus descendants) using a
    WITH RECURSIVE query over taxonomy.parent_id.
    """
    tax_subtree = build_taxonomy_subtree_cte(ncbi_taxid)
    taxa = (
        db.query(Taxonomy)
        .options(joinedload(Taxonomy.rank))
        .filter(Taxonomy.ncbi_taxid.in_(select(tax_subtree.c.ncbi_taxid)))
        .order_by(Taxonomy.ncbi_taxid.asc())
        .all()
    )
    if not taxa:
        raise HTTPException(status_code=404, detail="Taxonomy node not found")

    return [
        TaxonomyOut(
            ncbi_taxid=t.ncbi_taxid,
            scientific_name=t.scientific_name,
            common_name=t.common_name,
            parent_id=t.parent_id,
            rank_name=t.rank.name,
        )
        for t in taxa
    ]


@app.get("/api/riboceptors", response_model=List[RiboceptorSummaryOut])
def list_riboceptors(
    q: Optional[str] = Query(None, description="Full-text search (name, ligand, Rfam ID, PMID)"),
    ncbi_taxid: Optional[int] = Query(
        None, description="Filter by NCBI Taxonomy ID (recursively includes descendants)"
    ),
    include_descendants: bool = Query(
        True, description="If true, ncbi_taxid filter uses WITH RECURSIVE across the entire subtree"
    ),
    stimulus_category: Optional[StimulusCategoryEnum] = Query(None, description="Stimulus category"),
    validation_status: Optional[ValidationStatusEnum] = Query(None, description="Validation status"),
    is_orphan: Optional[bool] = Query(
        None, description="Ligand status filter: true (orphan / unknown ligand), false (known ligand)"
    ),
    architecture: Optional[str] = Query(
        None, description="Domain architecture filter: 'aptazyme_overlapping', 'aptazyme_adjacent', 'riboswitch_only'"
    ),
    db: Session = Depends(get_db),
):
    query = db.query(Riboceptor).options(
        joinedload(Riboceptor.taxonomy).joinedload(Taxonomy.rank),
        joinedload(Riboceptor.motifs).joinedload(StructuralMotif.structures_3d),
        joinedload(Riboceptor.motifs)
        .joinedload(StructuralMotif.stimulus_links)
        .joinedload(MotifStimulusSenses.stimulus),
        joinedload(Riboceptor.motifs).joinedload(StructuralMotif.ribozyme_intersections),
        joinedload(Riboceptor.ribozymes),
        joinedload(Riboceptor.mechanism_links).joinedload(RiboceptorMechanismTriggers.mechanism),
    )

    if ncbi_taxid is not None:
        if include_descendants:
            tax_subtree = build_taxonomy_subtree_cte(ncbi_taxid)
            query = query.filter(
                Riboceptor.taxonomy_id.in_(select(tax_subtree.c.ncbi_taxid))
            )
        else:
            query = query.filter(Riboceptor.taxonomy_id == ncbi_taxid)

    if validation_status is not None:
        query = query.filter(Riboceptor.validation_status == validation_status)

    if is_orphan is not None:
        query = query.filter(Riboceptor.is_orphan == is_orphan)

    records = query.order_by(Riboceptor.id.asc()).all()
    results: List[RiboceptorSummaryOut] = []

    for rec in records:
        stimuli_names = []
        stimuli_cats = []
        rfam_ids = []
        intersections = []

        for m in rec.motifs:
            if m.rfam_id:
                rfam_ids.append(m.rfam_id.lower())
            for sl in m.stimulus_links:
                if sl.stimulus.name not in stimuli_names:
                    stimuli_names.append(sl.stimulus.name)
                if sl.stimulus.category not in stimuli_cats:
                    stimuli_cats.append(sl.stimulus.category)
            for inter in m.ribozyme_intersections:
                intersections.append(inter.interaction_type)

        if stimulus_category and stimulus_category not in stimuli_cats:
            continue

        is_aptazyme = len(intersections) > 0
        primary_interaction = intersections[0] if is_aptazyme else None

        if architecture == "aptazyme_overlapping" and primary_interaction != InteractionTypeEnum.overlapping:
            continue
        if architecture == "aptazyme_adjacent" and primary_interaction != InteractionTypeEnum.adjacent:
            continue
        if architecture == "riboswitch_only" and is_aptazyme:
            continue

        pmids = _collect_pmids(rec)

        if q:
            q_low = q.strip().lower()
            searchable_blob = " ".join(
                [
                    rec.name.lower(),
                    f"ribo_{rec.id:05d}",
                    rec.taxonomy.scientific_name.lower(),
                    " ".join(s.lower() for s in stimuli_names),
                    " ".join(rfam_ids),
                    " ".join(pmids),
                    " ".join(f"pmid:{p}" for p in pmids),
                    "orphan" if rec.is_orphan else "",
                ]
            )
            if q_low not in searchable_blob:
                continue

        mechanisms = [ml.mechanism.mechanism_type for ml in rec.mechanism_links]

        results.append(
            RiboceptorSummaryOut(
                id=rec.id,
                name=rec.name,
                genomic_context=rec.genomic_context,
                validation_status=rec.validation_status,
                is_orphan=rec.is_orphan,
                sequence_length=len(rec.full_sequence),
                taxonomy=TaxonomyOut(
                    ncbi_taxid=rec.taxonomy.ncbi_taxid,
                    scientific_name=rec.taxonomy.scientific_name,
                    common_name=rec.taxonomy.common_name,
                    parent_id=rec.taxonomy.parent_id,
                    rank_name=rec.taxonomy.rank.name,
                ),
                primary_stimuli=stimuli_names,
                stimulus_categories=stimuli_cats,
                mechanisms=mechanisms,
                is_aptazyme=is_aptazyme,
                aptazyme_interaction=primary_interaction,
                motifs_count=len(rec.motifs),
                ribozymes_count=len(rec.ribozymes),
                pmid=normalize_pmid(rec.pmid),
                pmids=pmids,
            )
        )

    return results


@app.get("/api/riboceptors/{riboceptor_id}", response_model=RiboceptorDetailOut)
def get_riboceptor_detail(riboceptor_id: int, db: Session = Depends(get_db)):
    rec = (
        db.query(Riboceptor)
        .options(
            joinedload(Riboceptor.taxonomy).joinedload(Taxonomy.rank),
            joinedload(Riboceptor.motifs).joinedload(StructuralMotif.structures_3d),
            joinedload(Riboceptor.motifs)
            .joinedload(StructuralMotif.stimulus_links)
            .joinedload(MotifStimulusSenses.stimulus),
            joinedload(Riboceptor.motifs)
            .joinedload(StructuralMotif.cofactor_links)
            .joinedload(MotifCofactorNeeds.cofactor),
            joinedload(Riboceptor.motifs)
            .joinedload(StructuralMotif.ribozyme_intersections)
            .joinedload(MotifRibozymeIntersection.ribozyme),
            joinedload(Riboceptor.ribozymes),
            joinedload(Riboceptor.mechanism_links).joinedload(
                RiboceptorMechanismTriggers.mechanism
            ),
        )
        .filter(Riboceptor.id == riboceptor_id)
        .first()
    )

    if not rec:
        raise HTTPException(status_code=404, detail="Riboceptor not found")

    motifs_out: List[StructuralMotifOut] = []
    intersections_out: List[IntersectionOut] = []

    for m in sorted(rec.motifs, key=lambda x: x.start_coord):
        stimuli_list = [
            StimulusSenseOut(
                stimulus_id=sl.stimulus.id,
                name=sl.stimulus.name,
                category=sl.stimulus.category,
                pubchem_id=sl.stimulus.pubchem_id,
                chebi_id=sl.stimulus.chebi_id,
                kd_value=sl.kd_value,
                kd_unit=sl.kd_unit,
                activation_threshold=sl.activation_threshold,
                evidence_level=sl.evidence_level,
                pmid=normalize_pmid(sl.pmid),
            )
            for sl in m.stimulus_links
        ]
        cofactors_list = [
            CofactorNeedOut(
                cofactor_id=cl.cofactor.id,
                name=cl.cofactor.name,
                chebi_id=cl.cofactor.chebi_id,
                concentration=cl.concentration,
            )
            for cl in m.cofactor_links
        ]
        structures_list = [
            Structure3DOut.model_validate(s3d) for s3d in m.structures_3d
        ]

        motifs_out.append(
            StructuralMotifOut(
                id=m.id,
                name=m.name,
                rfam_id=m.rfam_id,
                sequence_fasta=m.sequence_fasta,
                dot_bracket=m.dot_bracket,
                start_coord=m.start_coord,
                end_coord=m.end_coord,
                structures_3d=structures_list,
                stimuli=stimuli_list,
                cofactors=cofactors_list,
            )
        )

        for inter in m.ribozyme_intersections:
            intersections_out.append(
                IntersectionOut(
                    id=inter.id,
                    motif_id=m.id,
                    motif_name=m.name,
                    ribozyme_id=inter.ribozyme.id,
                    ribozyme_name=inter.ribozyme.name,
                    ribozyme_class=inter.ribozyme.class_,
                    interaction_type=inter.interaction_type,
                    shared_nucleotides_count=inter.shared_nucleotides_count,
                )
            )

    ribozymes_out = [
        RibozymeOut.model_validate(rz)
        for rz in sorted(rec.ribozymes, key=lambda x: x.start_coord)
    ]
    mechanisms_out = [
        MechanismOut.model_validate(ml.mechanism) for ml in rec.mechanism_links
    ]

    return RiboceptorDetailOut(
        id=rec.id,
        name=rec.name,
        full_sequence=rec.full_sequence,
        genomic_context=rec.genomic_context,
        validation_status=rec.validation_status,
        is_orphan=rec.is_orphan,
        pmid=normalize_pmid(rec.pmid),
        prediction_metadata=rec.prediction_metadata,
        created_at=rec.created_at,
        taxonomy=TaxonomyOut(
            ncbi_taxid=rec.taxonomy.ncbi_taxid,
            scientific_name=rec.taxonomy.scientific_name,
            common_name=rec.taxonomy.common_name,
            parent_id=rec.taxonomy.parent_id,
            rank_name=rec.taxonomy.rank.name,
        ),
        motifs=motifs_out,
        ribozymes=ribozymes_out,
        intersections=intersections_out,
        mechanisms=mechanisms_out,
        pmids=_collect_pmids(rec),
    )


@app.get("/api/external/preview")
def preview_external_apis(
    ncbi_taxid: int = Query(7955, description="e.g. 7955 for Danio rerio"),
    pdb_id: str = Query("7ELP", description="e.g. 7ELP for a PDB structure"),
):
    """Fetch live taxonomy metadata from NCBI E-utilities and structural metadata from RCSB PDB."""
    tax_data = ExternalBioAPIClient.fetch_ncbi_taxonomy(
        ncbi_taxid=ncbi_taxid,
        fallback_scientific_name="Unknown taxon",
    )
    pdb_data = ExternalBioAPIClient.fetch_rcsb_pdb_metadata(
        pdb_id=pdb_id,
        fallback_resolution=None,
        fallback_method="UNKNOWN",
    )
    return {"ncbi_live_response": tax_data, "rcsb_pdb_live_response": pdb_data}