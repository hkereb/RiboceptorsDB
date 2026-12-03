from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, computed_field
from app.models import (
    ConformationStateEnum,
    EvidenceLevelEnum,
    GenomicContextEnum,
    InteractionTypeEnum,
    SourceTypeEnum,
    StimulusCategoryEnum,
    ValidationStatusEnum,
)


class TaxonomyOut(BaseModel):
    ncbi_taxid: int
    scientific_name: str
    common_name: Optional[str] = None
    parent_id: Optional[int] = None
    rank_name: str

    model_config = ConfigDict(from_attributes=True)


class Structure3DOut(BaseModel):
    id: int
    pdb_id: str
    resolution: Optional[float] = None
    method: str
    conformation_state: Optional[ConformationStateEnum] = None

    model_config = ConfigDict(from_attributes=True)


class StimulusSenseOut(BaseModel):
    stimulus_id: int
    name: str
    category: StimulusCategoryEnum
    pubchem_id: Optional[str] = None
    chebi_id: Optional[str] = None
    kd_value: Optional[float] = None
    kd_unit: Optional[str] = None
    activation_threshold: Optional[str] = None
    evidence_level: EvidenceLevelEnum


class CofactorNeedOut(BaseModel):
    cofactor_id: int
    name: str
    chebi_id: str
    concentration: Optional[str] = None


class IntersectionOut(BaseModel):
    id: int
    motif_id: int
    motif_name: Optional[str] = None
    ribozyme_id: int
    ribozyme_name: Optional[str] = None
    ribozyme_class: str
    interaction_type: InteractionTypeEnum
    shared_nucleotides_count: int


class StructuralMotifOut(BaseModel):
    id: int
    name: Optional[str] = None
    rfam_id: Optional[str] = None
    sequence_fasta: str
    dot_bracket: Optional[str] = None
    start_coord: int
    end_coord: int
    structures_3d: List[Structure3DOut] = []
    stimuli: List[StimulusSenseOut] = []
    cofactors: List[CofactorNeedOut] = []

    model_config = ConfigDict(from_attributes=True)


class RibozymeOut(BaseModel):
    id: int
    name: Optional[str] = None
    class_: str
    rfam_id: Optional[str] = None
    catalytic_activity: str
    sequence_fasta: str
    dot_bracket: Optional[str] = None
    start_coord: int
    end_coord: int

    model_config = ConfigDict(from_attributes=True)


class MechanismOut(BaseModel):
    id: int
    mechanism_type: str
    description: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class ReferenceOut(BaseModel):
    id: int
    pmid: Optional[str] = None
    doi: Optional[str] = None
    title: str
    authors: Optional[str] = None
    journal: Optional[str] = None
    publication_year: Optional[int] = None
    url: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class EvidenceSourceOut(BaseModel):
    id: int
    motif_id: Optional[int] = None
    source_type: SourceTypeEnum
    source_name: str
    external_accession: Optional[str] = None
    notes: Optional[str] = None
    reference: Optional[ReferenceOut] = None

    model_config = ConfigDict(from_attributes=True)


class RiboceptorSummaryOut(BaseModel):
    id: int
    name: str
    genomic_context: GenomicContextEnum
    validation_status: ValidationStatusEnum
    is_orphan: bool = False
    sequence_length: int
    taxonomy: TaxonomyOut
    primary_stimuli: List[str]
    stimulus_categories: List[StimulusCategoryEnum]
    mechanisms: List[str]
    is_aptazyme: bool
    aptazyme_interaction: Optional[InteractionTypeEnum] = None
    motifs_count: int
    ribozymes_count: int
    pmids: List[str] = []

    @computed_field
    @property
    def canonical_id(self) -> str:
        return f"RIBO_{self.id:05d}"


class RiboceptorDetailOut(BaseModel):
    id: int
    name: str
    full_sequence: str
    genomic_context: GenomicContextEnum
    validation_status: ValidationStatusEnum
    is_orphan: bool = False
    prediction_metadata: Optional[Dict[str, Any]] = None
    created_at: Optional[datetime] = None
    taxonomy: TaxonomyOut
    motifs: List[StructuralMotifOut]
    ribozymes: List[RibozymeOut]
    intersections: List[IntersectionOut]
    mechanisms: List[MechanismOut]
    evidence_sources: List[EvidenceSourceOut] = []
    pmids: List[str] = []

    @computed_field
    @property
    def canonical_id(self) -> str:
        return f"RIBO_{self.id:05d}"

    @computed_field
    @property
    def sequence_length(self) -> int:
        return len(self.full_sequence)