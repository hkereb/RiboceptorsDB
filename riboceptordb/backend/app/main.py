import logging
from contextlib import asynccontextmanager
from typing import List, Optional
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.database import SessionLocal, get_db
from app.models import (
    EvidenceSource,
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
    EvidenceSourceOut,
    IntersectionOut,
    MechanismOut,
    ReferenceOut,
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


def _extract_pmids(evidence_sources: List[EvidenceSource]) -> List[str]:
    pmids: List[str] = []
    for es in sorted(evidence_sources, key=lambda x: x.id):
        if es.reference and es.reference.pmid:
            clean = normalize_pmid(es.reference.pmid)
            if clean and clean not in pmids:
                pmids.append(clean)
    return pmids


def build_taxonomy_subtree_cte(root_taxid: int):
    """
    Buduje rekurencyjne zapytanie CTE (WITH RECURSIVE) zwracające poddrzewo
    taksonomiczne dla podanego ncbi_taxid (korzeń + wszyscy potomkowie).
    Współpracuje z indeksami idx_taxonomy_parent_id oraz idx_riboceptor_taxonomy_id.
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
    Zwraca rekurencyjnie (WITH RECURSIVE) wszystkie taksony powiązane z
    ryboceptorami oraz ich przodków w drzewie NCBI Taxonomy.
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
        logger.error(f"Błąd podczas inicjalizacji danych Gold Standard: {exc}")
    finally:
        db.close()
    yield


app = FastAPI(
    title="RiboceptorDB REST API",
    description="Relational database and domain analysis engine for RNA-based molecular switches.",
    version="1.6.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health_check():
    return {"status": "healthy", "schema_version": "1.6"}


@app.get("/api/filters")
def get_available_filters(db: Session = Depends(get_db)):
    """Zwraca dostępne wartości słownikowe do filtrów w interfejsie UI (w tym rangi nadrzędne)."""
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
    Zwraca pełne poddrzewo taksonomiczne (korzeń + potomkowie) za pomocą
    zapytania WITH RECURSIVE po relacji taxonomy.parent_id.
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
    q: Optional[str] = Query(None, description="Wyszukiwanie pełnotekstowe (nazwa, ligand, Rfam, PMID)"),
    ncbi_taxid: Optional[int] = Query(
        None, description="Filtr po NCBI Taxonomy ID (rekurencyjnie obejmuje potomków)"
    ),
    include_descendants: bool = Query(
        True, description="Jeśli true, filtr ncbi_taxid używa WITH RECURSIVE dla całego poddrzewa"
    ),
    stimulus_category: Optional[StimulusCategoryEnum] = Query(None, description="Kategoria bodźca"),
    validation_status: Optional[ValidationStatusEnum] = Query(None, description="Status walidacji"),
    is_orphan: Optional[bool] = Query(
        None, description="Filtr statusu liganda: true (orphan / nieznany ligand), false (znany ligand)"
    ),
    architecture: Optional[str] = Query(
        None, description="Filtr architektury: 'aptazyme_overlapping', 'aptazyme_adjacent', 'riboswitch_only'"
    ),
    db: Session = Depends(get_db),
):
    query = db.query(Riboceptor).options(
        joinedload(Riboceptor.taxonomy).joinedload(Taxonomy.rank),
        joinedload(Riboceptor.motifs)
        .joinedload(StructuralMotif.stimulus_links)
        .joinedload(MotifStimulusSenses.stimulus),
        joinedload(Riboceptor.motifs).joinedload(StructuralMotif.ribozyme_intersections),
        joinedload(Riboceptor.ribozymes),
        joinedload(Riboceptor.mechanism_links).joinedload(RiboceptorMechanismTriggers.mechanism),
        joinedload(Riboceptor.evidence_sources).joinedload(EvidenceSource.reference),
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

        pmids = _extract_pmids(rec.evidence_sources)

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
            joinedload(Riboceptor.evidence_sources).joinedload(
                EvidenceSource.reference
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
    evidence_sources_out = [
        EvidenceSourceOut(
            id=es.id,
            motif_id=es.motif_id,
            source_type=es.source_type,
            source_name=es.source_name,
            external_accession=es.external_accession,
            notes=es.notes,
            reference=ReferenceOut.model_validate(es.reference)
            if es.reference
            else None,
        )
        for es in sorted(rec.evidence_sources, key=lambda x: x.id)
    ]

    return RiboceptorDetailOut(
        id=rec.id,
        name=rec.name,
        full_sequence=rec.full_sequence,
        genomic_context=rec.genomic_context,
        validation_status=rec.validation_status,
        is_orphan=rec.is_orphan,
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
        evidence_sources=evidence_sources_out,
        pmids=_extract_pmids(rec.evidence_sources),
    )


@app.get("/api/external/preview")
def preview_external_apis(
    ncbi_taxid: int = Query(7955, description="Np. 7955 dla Danio rerio"),
    pdb_id: str = Query("7ELP", description="Np. 7ELP dla struktury PDB"),
):
    """Pobiera na żywo metadane taksonomiczne z NCBI E-utilities oraz dane strukturalne z RCSB PDB."""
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