import enum
from datetime import datetime
from typing import Any, Dict, List, Optional
from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class ValidationStatusEnum(str, enum.Enum):
    experimentally_verified = "experimentally_verified"
    computationally_predicted = "computationally_predicted"
    literature_hypothesis = "literature_hypothesis"


class GenomicContextEnum(str, enum.Enum):
    utr_5 = "utr_5"
    utr_3 = "utr_3"
    cds = "cds"
    intron = "intron"
    intergenic = "intergenic"
    telomeric = "telomeric"
    synthetic_construct = "synthetic_construct"
    unknown = "unknown"


class InteractionTypeEnum(str, enum.Enum):
    adjacent = "adjacent"
    overlapping = "overlapping"


class StimulusCategoryEnum(str, enum.Enum):
    metabolite = "metabolite"
    ion = "ion"
    physical = "physical"
    gas = "gas"
    other = "other"


class EvidenceLevelEnum(str, enum.Enum):
    confirmed = "confirmed"
    putative = "putative"


class ConformationStateEnum(str, enum.Enum):
    apo = "apo"
    holo = "holo"
    intermediate = "intermediate"
    unknown = "unknown"


class SourceTypeEnum(str, enum.Enum):
    experimental_literature = "experimental_literature"
    literature_hypothesis = "literature_hypothesis"
    computational_prediction = "computational_prediction"
    curated_database = "curated_database"


class TaxonomyRank(Base):
    __tablename__ = "taxonomy_rank"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)

    taxonomies: Mapped[List["Taxonomy"]] = relationship(back_populates="rank")


class Taxonomy(Base):
    __tablename__ = "taxonomy"

    ncbi_taxid: Mapped[int] = mapped_column(Integer, primary_key=True, unique=True)
    scientific_name: Mapped[str] = mapped_column(String(255), nullable=False)
    common_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    parent_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("taxonomy.ncbi_taxid"), nullable=True
    )
    rank_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("taxonomy_rank.id"), nullable=False
    )

    rank: Mapped["TaxonomyRank"] = relationship(back_populates="taxonomies")
    parent: Mapped[Optional["Taxonomy"]] = relationship(
        "Taxonomy", remote_side=[ncbi_taxid], backref="children"
    )
    riboceptors: Mapped[List["Riboceptor"]] = relationship(back_populates="taxonomy")


class Riboceptor(Base):
    __tablename__ = "riboceptor"
    __table_args__ = (
        Index("idx_riboceptor_taxonomy_id", "taxonomy_id"),
        Index("idx_riboceptor_is_orphan", "is_orphan"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    full_sequence: Mapped[str] = mapped_column(Text, nullable=False)
    genomic_context: Mapped[GenomicContextEnum] = mapped_column(
        Enum(GenomicContextEnum, name="genomic_context_enum", create_type=False),
        nullable=False,
        default=GenomicContextEnum.unknown,
    )
    validation_status: Mapped[ValidationStatusEnum] = mapped_column(
        Enum(ValidationStatusEnum, name="validation_status_enum", create_type=False),
        nullable=False,
        default=ValidationStatusEnum.experimentally_verified,
    )
    is_orphan: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    taxonomy_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("taxonomy.ncbi_taxid"), nullable=False
    )
    prediction_metadata: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=True,
    )
    created_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, server_default=func.now()
    )

    taxonomy: Mapped["Taxonomy"] = relationship(back_populates="riboceptors")
    motifs: Mapped[List["StructuralMotif"]] = relationship(
        back_populates="riboceptor", cascade="all, delete-orphan"
    )
    ribozymes: Mapped[List["Ribozyme"]] = relationship(
        back_populates="riboceptor", cascade="all, delete-orphan"
    )
    mechanism_links: Mapped[List["RiboceptorMechanismTriggers"]] = relationship(
        back_populates="riboceptor", cascade="all, delete-orphan"
    )
    evidence_sources: Mapped[List["EvidenceSource"]] = relationship(
        back_populates="riboceptor", cascade="all, delete-orphan"
    )


class StructuralMotif(Base):
    __tablename__ = "structural_motif"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    riboceptor_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("riboceptor.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    rfam_id: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    sequence_fasta: Mapped[str] = mapped_column(Text, nullable=False)
    dot_bracket: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    start_coord: Mapped[int] = mapped_column(Integer, nullable=False)
    end_coord: Mapped[int] = mapped_column(Integer, nullable=False)

    riboceptor: Mapped["Riboceptor"] = relationship(back_populates="motifs")
    structures_3d: Mapped[List["Structure3D"]] = relationship(
        back_populates="motif", cascade="all, delete-orphan"
    )
    stimulus_links: Mapped[List["MotifStimulusSenses"]] = relationship(
        back_populates="motif", cascade="all, delete-orphan"
    )
    cofactor_links: Mapped[List["MotifCofactorNeeds"]] = relationship(
        back_populates="motif", cascade="all, delete-orphan"
    )
    ribozyme_intersections: Mapped[List["MotifRibozymeIntersection"]] = relationship(
        back_populates="motif", cascade="all, delete-orphan"
    )
    evidence_sources: Mapped[List["EvidenceSource"]] = relationship(
        back_populates="motif", cascade="all, delete-orphan"
    )


class Ribozyme(Base):
    __tablename__ = "ribozyme"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    riboceptor_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("riboceptor.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    class_: Mapped[str] = mapped_column("class", String(100), nullable=False)
    rfam_id: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    catalytic_activity: Mapped[str] = mapped_column(
        String(100), nullable=False, default="self-cleavage"
    )
    sequence_fasta: Mapped[str] = mapped_column(Text, nullable=False)
    dot_bracket: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    start_coord: Mapped[int] = mapped_column(Integer, nullable=False)
    end_coord: Mapped[int] = mapped_column(Integer, nullable=False)

    riboceptor: Mapped["Riboceptor"] = relationship(back_populates="ribozymes")
    motif_intersections: Mapped[List["MotifRibozymeIntersection"]] = relationship(
        back_populates="ribozyme", cascade="all, delete-orphan"
    )


class Stimulus(Base):
    __tablename__ = "stimulus"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    category: Mapped[StimulusCategoryEnum] = mapped_column(
        Enum(StimulusCategoryEnum, name="stimulus_category_enum", create_type=False),
        nullable=False,
    )
    pubchem_id: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    chebi_id: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    motif_links: Mapped[List["MotifStimulusSenses"]] = relationship(
        back_populates="stimulus"
    )


class Cofactor(Base):
    __tablename__ = "cofactor"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    chebi_id: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)

    motif_links: Mapped[List["MotifCofactorNeeds"]] = relationship(
        back_populates="cofactor"
    )


class RegulatoryMechanism(Base):
    __tablename__ = "regulatory_mechanism"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mechanism_type: Mapped[str] = mapped_column(
        String(150), unique=True, nullable=False
    )
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    riboceptor_links: Mapped[List["RiboceptorMechanismTriggers"]] = relationship(
        back_populates="mechanism"
    )


class Structure3D(Base):
    __tablename__ = "structure_3d"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    motif_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("structural_motif.id", ondelete="CASCADE"), nullable=False
    )
    pdb_id: Mapped[str] = mapped_column(String(10), nullable=False)
    resolution: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    method: Mapped[str] = mapped_column(String(100), nullable=False)
    conformation_state: Mapped[Optional[ConformationStateEnum]] = mapped_column(
        Enum(ConformationStateEnum, name="conformation_state_enum", create_type=False),
        default=ConformationStateEnum.unknown,
    )

    motif: Mapped["StructuralMotif"] = relationship(back_populates="structures_3d")


class MotifRibozymeIntersection(Base):
    __tablename__ = "motif_ribozyme_intersection"
    __table_args__ = (UniqueConstraint("motif_id", "ribozyme_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    motif_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("structural_motif.id", ondelete="CASCADE"), nullable=False
    )
    ribozyme_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("ribozyme.id", ondelete="CASCADE"), nullable=False
    )
    interaction_type: Mapped[InteractionTypeEnum] = mapped_column(
        Enum(InteractionTypeEnum, name="interaction_type_enum", create_type=False),
        nullable=False,
    )
    shared_nucleotides_count: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False
    )

    motif: Mapped["StructuralMotif"] = relationship(
        back_populates="ribozyme_intersections"
    )
    ribozyme: Mapped["Ribozyme"] = relationship(back_populates="motif_intersections")


class MotifStimulusSenses(Base):
    __tablename__ = "motif_stimulus_senses"
    __table_args__ = (UniqueConstraint("motif_id", "stimulus_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    motif_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("structural_motif.id", ondelete="CASCADE"), nullable=False
    )
    stimulus_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stimulus.id", ondelete="RESTRICT"), nullable=False
    )
    kd_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    kd_unit: Mapped[Optional[str]] = mapped_column(String(10), default="nM")
    activation_threshold: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True
    )
    evidence_level: Mapped[EvidenceLevelEnum] = mapped_column(
        Enum(EvidenceLevelEnum, name="evidence_level_enum", create_type=False),
        nullable=False,
        default=EvidenceLevelEnum.confirmed,
    )

    motif: Mapped["StructuralMotif"] = relationship(back_populates="stimulus_links")
    stimulus: Mapped["Stimulus"] = relationship(back_populates="motif_links")


class MotifCofactorNeeds(Base):
    __tablename__ = "motif_cofactor_needs"
    __table_args__ = (UniqueConstraint("motif_id", "cofactor_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    motif_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("structural_motif.id", ondelete="CASCADE"), nullable=False
    )
    cofactor_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("cofactor.id", ondelete="RESTRICT"), nullable=False
    )
    concentration: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    motif: Mapped["StructuralMotif"] = relationship(back_populates="cofactor_links")
    cofactor: Mapped["Cofactor"] = relationship(back_populates="motif_links")


class RiboceptorMechanismTriggers(Base):
    __tablename__ = "riboceptor_mechanism_triggers"
    __table_args__ = (UniqueConstraint("riboceptor_id", "mechanism_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    riboceptor_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("riboceptor.id", ondelete="CASCADE"), nullable=False
    )
    mechanism_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("regulatory_mechanism.id", ondelete="RESTRICT"),
        nullable=False,
    )

    riboceptor: Mapped["Riboceptor"] = relationship(back_populates="mechanism_links")
    mechanism: Mapped["RegulatoryMechanism"] = relationship(
        back_populates="riboceptor_links"
    )


class Reference(Base):
    __tablename__ = "reference"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    pmid: Mapped[Optional[str]] = mapped_column(String(32), unique=True, nullable=True)
    doi: Mapped[Optional[str]] = mapped_column(String(255), unique=True, nullable=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    authors: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    journal: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    publication_year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, server_default=func.now()
    )

    evidence_sources: Mapped[List["EvidenceSource"]] = relationship(
        back_populates="reference"
    )


class EvidenceSource(Base):
    __tablename__ = "evidence_source"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    riboceptor_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("riboceptor.id", ondelete="CASCADE"), nullable=False
    )
    motif_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("structural_motif.id", ondelete="CASCADE"), nullable=True
    )
    reference_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("reference.id", ondelete="SET NULL"), nullable=True
    )
    source_type: Mapped[SourceTypeEnum] = mapped_column(
        Enum(SourceTypeEnum, name="source_type_enum", create_type=False),
        nullable=False,
    )
    source_name: Mapped[str] = mapped_column(String(150), nullable=False)
    external_accession: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, server_default=func.now()
    )

    riboceptor: Mapped["Riboceptor"] = relationship(back_populates="evidence_sources")
    motif: Mapped[Optional["StructuralMotif"]] = relationship(
        back_populates="evidence_sources"
    )
    reference: Mapped[Optional["Reference"]] = relationship(
        back_populates="evidence_sources"
    )