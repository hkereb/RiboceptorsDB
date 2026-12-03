import logging
from sqlalchemy.orm import Session
from app.models import (
    Cofactor,
    ConformationStateEnum,
    EvidenceLevelEnum,
    GenomicContextEnum,
    MotifCofactorNeeds,
    MotifRibozymeIntersection,
    MotifStimulusSenses,
    RegulatoryMechanism,
    Riboceptor,
    RiboceptorMechanismTriggers,
    Ribozyme,
    Stimulus,
    StimulusCategoryEnum,
    StructuralMotif,
    Structure3D,
    Taxonomy,
    TaxonomyRank,
    ValidationStatusEnum,
)
from app.services.domain_logic import compute_motif_ribozyme_intersection
from app.services.external_apis import ExternalBioAPIClient

logger = logging.getLogger(__name__)


def get_or_create_rank(db: Session, rank_name: str) -> TaxonomyRank:
    clean_name = rank_name.strip().lower()
    rank = db.query(TaxonomyRank).filter_by(name=clean_name).first()
    if not rank:
        rank = TaxonomyRank(name=clean_name)
        db.add(rank)
        db.flush()
    return rank


def get_or_create_taxonomy_via_ncbi(
    db: Session,
    ncbi_taxid: int,
    fallback_sci_name: str,
    fallback_common: str = None,
    fallback_rank: str = "species",
    parent_taxid: int = None,
) -> Taxonomy:
    tax = db.query(Taxonomy).filter_by(ncbi_taxid=ncbi_taxid).first()
    if tax:
        return tax

    api_data = ExternalBioAPIClient.fetch_ncbi_taxonomy(
        ncbi_taxid=ncbi_taxid,
        fallback_scientific_name=fallback_sci_name,
        fallback_common_name=fallback_common,
        fallback_rank=fallback_rank,
    )
    rank_obj = get_or_create_rank(db, api_data["rank"])

    tax = Taxonomy(
        ncbi_taxid=ncbi_taxid,
        scientific_name=api_data["scientific_name"],
        common_name=api_data["common_name"],
        rank_id=rank_obj.id,
        parent_id=parent_taxid,
    )
    db.add(tax)
    db.flush()
    return tax


def seed_database(db: Session) -> None:
    """
    Initialize RiboceptorDB with the Gold Standard dataset, fetching
    taxonomy metadata from NCBI and 3D structure metadata from RCSB PDB.
    """
    if db.query(Riboceptor).count() > 0:
        logger.info("Database already contains records. Skipping initial seed.")
        return

    logger.info("Starting Gold Standard database seed and external API integration...")

    tax_bacteria = get_or_create_taxonomy_via_ncbi(
        db, 2, "Bacteria", "eubacteria", "superkingdom"
    )
    tax_ecoli = get_or_create_taxonomy_via_ncbi(
        db, 562, "Escherichia coli", "E. coli", "species", parent_taxid=tax_bacteria.ncbi_taxid
    )
    tax_cdiff = get_or_create_taxonomy_via_ncbi(
        db, 1496, "Clostridioides difficile", "C. difficile", "species", parent_taxid=tax_bacteria.ncbi_taxid
    )
    tax_bsub = get_or_create_taxonomy_via_ncbi(
        db, 1423, "Bacillus subtilis", "B. subtilis", "species", parent_taxid=tax_bacteria.ncbi_taxid
    )
    tax_human = get_or_create_taxonomy_via_ncbi(
        db, 9606, "Homo sapiens", "human", "species"
    )
    tax_synth = get_or_create_taxonomy_via_ncbi(
        db, 32630, "synthetic construct", "artificial sequence", "other"
    )

    mech_translation = RegulatoryMechanism(
        mechanism_type="Translation initiation regulation",
        description="Modulation of ribosome binding site (RBS / Shine-Dalgarno) accessibility.",
    )
    mech_splicing = RegulatoryMechanism(
        mechanism_type="Allosteric group I self-splicing",
        description="Ligand-dependent activation of group I intron self-splicing exposing the translation start site.",
    )
    mech_cleavage = RegulatoryMechanism(
        mechanism_type="Cis-cleavage RNA destabilization",
        description="Self-cleavage of the mRNA strand by a ribozyme domain leading to transcript degradation.",
    )
    mech_transcription = RegulatoryMechanism(
        mechanism_type="Transcription attenuation",
        description="Formation of a transcription terminator or antiterminator hairpin.",
    )
    mech_g4_signaling = RegulatoryMechanism(
        mechanism_type="Heme-dependent G4 structural switching",
        description="Putative modulation of peroxidase-like activity and cellular signaling in response to gases.",
    )
    db.add_all([mech_translation, mech_splicing, mech_cleavage, mech_transcription, mech_g4_signaling])
    db.flush()

    stim_cdigmp = Stimulus(
        name="Cyclic di-GMP (c-di-GMP)",
        category=StimulusCategoryEnum.metabolite,
        pubchem_id="135398570",
        chebi_id="CHEBI:49537",
    )
    stim_theo = Stimulus(
        name="Theophylline",
        category=StimulusCategoryEnum.metabolite,
        pubchem_id="2153",
        chebi_id="CHEBI:28177",
    )
    stim_tpp = Stimulus(
        name="Thiamine pyrophosphate (TPP)",
        category=StimulusCategoryEnum.metabolite,
        pubchem_id="1132",
        chebi_id="CHEBI:9532",
    )
    stim_temp = Stimulus(
        name="Temperature shift (Heat shock)",
        category=StimulusCategoryEnum.physical,
        pubchem_id=None,
        chebi_id=None,
    )
    stim_co = Stimulus(
        name="Carbon monoxide (CO)",
        category=StimulusCategoryEnum.gas,
        pubchem_id="281",
        chebi_id="CHEBI:17245",
    )
    stim_no = Stimulus(
        name="Nitric oxide (NO)",
        category=StimulusCategoryEnum.gas,
        pubchem_id="145068",
        chebi_id="CHEBI:16480",
    )
    db.add_all([stim_cdigmp, stim_theo, stim_tpp, stim_temp, stim_co, stim_no])
    db.flush()

    cof_mg = Cofactor(name="Magnesium cation (Mg2+)", chebi_id="CHEBI:18420")
    cof_k = Cofactor(name="Potassium cation (K+)", chebi_id="CHEBI:29103")
    cof_heme = Cofactor(name="Heme b (Fe-protoporphyrin IX)", chebi_id="CHEBI:26355")
    cof_gtp = Cofactor(name="Guanosine 5'-triphosphate (GTP)", chebi_id="CHEBI:15996")
    db.add_all([cof_mg, cof_k, cof_heme, cof_gtp])
    db.flush()

    # 1. C. difficile 630 CD3246 (Cd1) c-di-GMP-II Allosteric Group I Ribozyme
    # Source: GenBank AM180355.1 (c3801149-3800483, 667 nt 5' UTR upstream of CD630_32460 / CD3246)
    cd1_full_seq = (
        "CCUAUUUAUAGAAACUGUGAAGUAUAUCUUAAACCUGGGCACUUAAAAGAUAUAUGGAGUUAGUAGUGCA"
        "ACCUGCUAUAAAUAUAAAUAGGAGUAACUUUUAAUUGUCAAAAAUAUAUAAAAUAAAUACAUAAAUAAGU"
        "AAUUAAUAGAAGAUAGAUAUAAAUAUAUUUUUGAAAUGCUCCCUGCAUUCAUAACGAGUGUAGAGUGGCA"
        "GAUAUCUGCCCAAAACUCCUUUAAUUGCUGGAAGUUCCUAAAGCUAACUAAACCACAACAUAAUCAUGAA"
        "AUAAGGAUAAGUGUGAUAGAGUGUGCAUUUAAUAAGCACUUGAGGUUACGAAAGUAGAAAAAAUUAGUUA"
        "GAUAGCAUAAGGUUAAAUCCUAAGUGCCUUGAAAAUGGAUAAUCAGCAGGUAAGCUUCGAAAAGAAGAAA"
        "CUUCAACGACUAGAGAGAAAUCUCGUACCUACAAGUGUGGGGAAAUGGGGAGUACCUAAUUUAUGGUUAG"
        "GUAAUGAUAUAGUCUGUGCUUAAUAGAAAUAUUAAGAAGUUCAUAGGAGAACUGGUUAGGAGUAACGACC"
        "CUAAUUGAACACACUAAAGAUGUAUUAUUGAGUAAGAUUCAUAUAAUAUUUAAUAAUUUUAAUUAUAUUA"
        "AGUGAAUACAAUAUAUGUUUUUAGUAUCAGGAGAAUU"
    )
    rib1 = Riboceptor(
        name="C. difficile 630 CD3246 c-di-GMP-II Allosteric Group I Ribozyme",
        full_sequence=cd1_full_seq,
        genomic_context=GenomicContextEnum.utr_5,
        validation_status=ValidationStatusEnum.experimentally_verified,
        taxonomy_id=tax_cdiff.ncbi_taxid,
        pmid="20705859",
    )
    db.add(rib1)
    db.flush()

    # Rfam RF01786 seed region AM180355.1/3801149-3801064 (nt 1..86)
    m1 = StructuralMotif(
        riboceptor_id=rib1.id,
        name="c-di-GMP-II Aptamer Domain (CD3246)",
        rfam_id="RF01786",
        sequence_fasta=cd1_full_seq[0:86],
        dot_bracket=None,
        start_coord=1,
        end_coord=86,
    )
    # GenBank AM180355.1 annotated group I intron core c3800825-3800718 (nt 325..432)
    rz1 = Ribozyme(
        riboceptor_id=rib1.id,
        name="Group I Self-Splicing Intron Core (CD3246)",
        class_="Group I Intron",
        rfam_id="RF00028",
        catalytic_activity="allosteric self-splicing",
        sequence_fasta=cd1_full_seq[324:432],
        dot_bracket=None,
        start_coord=325,
        end_coord=432,
    )
    db.add_all([m1, rz1])
    db.flush()

    inter_type_1, shared_1 = compute_motif_ribozyme_intersection(
        m1.start_coord, m1.end_coord, rz1.start_coord, rz1.end_coord
    )
    db.add(
        MotifRibozymeIntersection(
            motif_id=m1.id,
            ribozyme_id=rz1.id,
            interaction_type=inter_type_1,
            shared_nucleotides_count=shared_1,
        )
    )
    db.add(
        MotifStimulusSenses(
            motif_id=m1.id,
            stimulus_id=stim_cdigmp.id,
            kd_value=0.2,
            kd_unit="nM",
            activation_threshold="30 nM c-di-GMP",
            evidence_level=EvidenceLevelEnum.confirmed,
            pmid="20705859",
        )
    )
    db.add_all([
        MotifCofactorNeeds(motif_id=m1.id, cofactor_id=cof_mg.id, concentration="2 mM"),
        MotifCofactorNeeds(motif_id=m1.id, cofactor_id=cof_gtp.id, concentration="100 uM (exogenous guanosine)"),
        RiboceptorMechanismTriggers(riboceptor_id=rib1.id, mechanism_id=mech_splicing.id),
    ])

    # 2. Synthetic Theophylline-Activated Hammerhead Aptazyme (Theo-HHR)
    rib2 = Riboceptor(
        name="Synthetic Theophylline-Activated Hammerhead Aptazyme (Theo-HHR)",
        full_sequence=(
            "GGGAAACUGAUGAGUCCGUGAGGACGAAAUACCAGCAUCGUCUUGAUGCCCUUGGCAGUA"
            "AACCGUAAAGUCUGGCGCG"
        ),
        genomic_context=GenomicContextEnum.synthetic_construct,
        validation_status=ValidationStatusEnum.experimentally_verified,
        taxonomy_id=tax_synth.ncbi_taxid,
        pmid="18270990",
    )
    db.add(rib2)
    db.flush()

    m2 = StructuralMotif(
        riboceptor_id=rib2.id,
        name="Theophylline Aptamer TCT8-4",
        rfam_id=None,
        sequence_fasta="AUACCAGCAUCGUCUUGAUGCCCUUGGCAGUA",
        dot_bracket="(((((....(((((...))))).....)))))",
        start_coord=29,
        end_coord=60,
    )
    rz2 = Ribozyme(
        riboceptor_id=rib2.id,
        name="Schistosoma mansoni Hammerhead Ribozyme Domain",
        class_="Hammerhead (Type III)",
        rfam_id="RF00008",
        catalytic_activity="cis-cleavage",
        sequence_fasta="GGGAAACUGAUGAGUCCGUGAGGACGAAAUACCAGCAUCG",
        dot_bracket="((((((.......((((....))))...))))))......",
        start_coord=1,
        end_coord=40,
    )
    db.add_all([m2, rz2])
    db.flush()

    inter_type_2, shared_2 = compute_motif_ribozyme_intersection(
        m2.start_coord, m2.end_coord, rz2.start_coord, rz2.end_coord
    )
    db.add(
        MotifRibozymeIntersection(
            motif_id=m2.id,
            ribozyme_id=rz2.id,
            interaction_type=inter_type_2,
            shared_nucleotides_count=shared_2,
        )
    )
    db.add(
        MotifStimulusSenses(
            motif_id=m2.id,
            stimulus_id=stim_theo.id,
            kd_value=320.0,
            kd_unit="nM",
            activation_threshold="1 mM Theophylline",
            evidence_level=EvidenceLevelEnum.confirmed,
            pmid="7510417",
        )
    )
    db.add_all([
        MotifCofactorNeeds(motif_id=m2.id, cofactor_id=cof_mg.id, concentration="1 mM"),
        RiboceptorMechanismTriggers(riboceptor_id=rib2.id, mechanism_id=mech_cleavage.id),
    ])

    # 3. Human Telomeric TERRA Heme-G4 (Putative Gas-Sensing Riboceptor)
    rib3 = Riboceptor(
        name="Human Telomeric TERRA Heme-G4 (Putative Gas-Sensing Riboceptor)",
        full_sequence="UUAGGGUUAGGGUUAGGGUUAGGGUUAGGGUUAGGG",
        genomic_context=GenomicContextEnum.telomeric,
        validation_status=ValidationStatusEnum.literature_hypothesis,
        taxonomy_id=tax_human.ncbi_taxid,
        pmid="39016047",
    )
    db.add(rib3)
    db.flush()

    m3 = StructuralMotif(
        riboceptor_id=rib3.id,
        name="Parallel RNA G-Quadruplex (G4) Heme Pocket",
        rfam_id=None,
        sequence_fasta="UUAGGGUUAGGGUUAGGGUUAGGG",
        dot_bracket=None,
        start_coord=1,
        end_coord=24,
    )
    db.add(m3)
    db.flush()

    db.add_all([
        MotifStimulusSenses(
            motif_id=m3.id,
            stimulus_id=stim_co.id,
            kd_value=None,
            kd_unit=None,
            activation_threshold="Putative: CO coordination to Fe(II)-heme (proposed hypothesis, unvalidated in vivo)",
            evidence_level=EvidenceLevelEnum.putative,
            pmid="39016047",
        ),
        MotifStimulusSenses(
            motif_id=m3.id,
            stimulus_id=stim_no.id,
            kd_value=None,
            kd_unit=None,
            activation_threshold="Putative: NO coordination to heme-G4 complex (proposed hypothesis, unvalidated in vivo)",
            evidence_level=EvidenceLevelEnum.putative,
            pmid="39016047",
        ),
        MotifCofactorNeeds(motif_id=m3.id, cofactor_id=cof_heme.id, concentration="1:1 stoichiometric"),
        MotifCofactorNeeds(motif_id=m3.id, cofactor_id=cof_k.id, concentration="100 mM K+ (G-quartet stabilization)"),
        RiboceptorMechanismTriggers(riboceptor_id=rib3.id, mechanism_id=mech_g4_signaling.id),
    ])

    # 4. E. coli K-12 rpoH 5' CDS RNA Thermometer
    # Source: NCBI RefSeq NC_000913.3:c3600783-3600535 (rpoH / b3461 nt +1..+249)
    rpoh_seq = (
        "AUGACUGACAAAAUGCAAAGUUUAGCUUUAGCCCCAGUUGGCAACCUGGAUUCCUACAUCCGGGCAGCUA"
        "ACGCGUGGCCGAUGUUGUCGGCUGACGAGGAGCGGGCGCUGGCUGAAAAGCUGCAUUACCAUGGCGAUCU"
        "GGAAGCAGCUAAAACGCUGAUCCUGUCUCACCUGCGGUUUGUUGUUCAUAUUGCUCGUAAUUAUGCGGGC"
        "UAUGGCCUGCCACAGGCGGAUUUGAUUCAGGAAGGUAAC"
    )
    rib4 = Riboceptor(
        name="E. coli rpoH 5' CDS RNA Thermometer",
        full_sequence=rpoh_seq,
        genomic_context=GenomicContextEnum.cds,
        validation_status=ValidationStatusEnum.experimentally_verified,
        taxonomy_id=tax_ecoli.ncbi_taxid,
        pmid="10090722",
    )
    db.add(rib4)
    db.flush()

    m4 = StructuralMotif(
        riboceptor_id=rib4.id,
        name="rpoH 5' CDS Thermosensor Domain (Regions A & B)",
        rfam_id=None,
        sequence_fasta=rpoh_seq,
        dot_bracket=None,
        start_coord=1,
        end_coord=len(rpoh_seq),
    )
    db.add(m4)
    db.flush()

    db.add_all([
        MotifStimulusSenses(
            motif_id=m4.id,
            stimulus_id=stim_temp.id,
            kd_value=None,
            kd_unit=None,
            activation_threshold="30°C -> 42°C (Heat shock response)",
            evidence_level=EvidenceLevelEnum.confirmed,
            pmid="10090722",
        ),
        RiboceptorMechanismTriggers(riboceptor_id=rib4.id, mechanism_id=mech_translation.id),
    ])

    # 5. E. coli K-12 thiM TPP Riboswitch
    # Source: NCBI RefSeq NC_000913.3:c2185448-2185299 (150 nt 5' UTR through AUG start codon)
    thim_full_seq = (
        "CGAUUUAUCAUCGCAACCAAACGACUCGGGGUGCCCUUCUGCGUGAAGGCUGAGAAAUACCCGUAUCACC"
        "UGAUCUGGAUAAUGCCAGCGUAGGGAAGUCACGGACCACCAGGUCAUUGCUUCUUCACGUUAUGGCAGGA"
        "GCAAACUAUG"
    )
    rib5 = Riboceptor(
        name="E. coli thiM TPP Riboswitch",
        full_sequence=thim_full_seq,
        genomic_context=GenomicContextEnum.utr_5,
        validation_status=ValidationStatusEnum.experimentally_verified,
        taxonomy_id=tax_ecoli.ncbi_taxid,
        pmid="16728979",
    )
    db.add(rib5)
    db.flush()

    # Exact E. coli thiM THI-box aptamer (nt 23..100, 78 nt; crystallized in PDB 2GDI with flanking P1 clamp)
    m5 = StructuralMotif(
        riboceptor_id=rib5.id,
        name="THI-box TPP Aptamer Domain (thiM)",
        rfam_id="RF00059",
        sequence_fasta=thim_full_seq[22:100],
        dot_bracket=None,
        start_coord=23,
        end_coord=100,
    )
    db.add(m5)
    db.flush()

    pdb_2gdi = ExternalBioAPIClient.fetch_rcsb_pdb_metadata("2GDI", 2.05, "X-RAY DIFFRACTION")
    db.add(
        Structure3D(
            motif_id=m5.id,
            pdb_id=pdb_2gdi["pdb_id"],
            resolution=pdb_2gdi["resolution"],
            method=pdb_2gdi["method"],
            conformation_state=ConformationStateEnum.holo,
            pmid="16728979",
        )
    )
    db.add_all([
        MotifStimulusSenses(
            motif_id=m5.id,
            stimulus_id=stim_tpp.id,
            kd_value=50.0,
            kd_unit="nM",
            activation_threshold="100 nM intracellular TPP",
            evidence_level=EvidenceLevelEnum.confirmed,
            pmid="16728979",
        ),
        MotifCofactorNeeds(motif_id=m5.id, cofactor_id=cof_mg.id, concentration="5 mM"),
        RiboceptorMechanismTriggers(riboceptor_id=rib5.id, mechanism_id=mech_translation.id),
    ])

    # 6. C. difficile 630 pan Motif Orphan Riboswitch Candidate (RF01749)
    # Source: GenBank AM180355.1:c1753030-1752881 (150 nt 5' UTR upstream of CD630_15140)
    pan_full_seq = (
        "AAAAUGGUAAGAUAUUUAUGGAUGGUAUCUUGUUAUAAGAACUAUACUUUAAAUGUUUUUAAUUAUUUUG"
        "UCUUAUGUAACUCAUAUCCUCAGGAAUGAGAUUAGAAAUUAAGAUGUUGUAUCACAAAGUGGAGGUGAUA"
        "CUAUUAAAAU"
    )
    rib6 = Riboceptor(
        name="C. difficile 630 pan Motif Orphan Riboswitch Candidate",
        full_sequence=pan_full_seq,
        genomic_context=GenomicContextEnum.utr_5,
        validation_status=ValidationStatusEnum.computationally_predicted,
        is_orphan=True,
        taxonomy_id=tax_cdiff.ncbi_taxid,
        pmid="20230605",
        prediction_metadata={
            "method": "comparative_genomics_covariance_model",
            "tool": "CMfinder / Infernal cmsearch",
            "rfam_model": "RF01749",
            "rfam_release": "15.1",
            "gathering_cutoff_bits": 36.2,
            "genomic_locus": "AM180355.1:c1753012-1752923 (upstream of CD630_15140)",
            "confidence": "putative_orphan",
        },
    )
    db.add(rib6)
    db.flush()

    # Exact Rfam RF01749 seed region AM180355.1/1753012-1752923 (nt 19..108, 90 nt)
    m6 = StructuralMotif(
        riboceptor_id=rib6.id,
        name="pan Motif Candidate Cis-Regulatory Domain",
        rfam_id="RF01749",
        sequence_fasta=pan_full_seq[18:108],
        dot_bracket=None,
        start_coord=19,
        end_coord=108,
    )
    db.add(m6)
    db.flush()

    # 7. B. subtilis yjdF Orphan Riboswitch
    yjdf_seq = "GGAUGAAAAAACACGAUUCGGUUGGUAGUCCGGAUGCCGAAAGGUCAGUAACCUUCCACGAAAGUGGAUGUCCAUCAUCCA"
    rib7 = Riboceptor(
        name="B. subtilis yjdF Orphan Riboswitch",
        full_sequence=yjdf_seq,
        genomic_context=GenomicContextEnum.utr_5,
        validation_status=ValidationStatusEnum.experimentally_verified,
        is_orphan=True,
        taxonomy_id=tax_bsub.ncbi_taxid,
        pmid="26843526",
    )
    db.add(rib7)
    db.flush()

    m7 = StructuralMotif(
        riboceptor_id=rib7.id,
        name="yjdF Aptamer Domain",
        rfam_id="RF01764",
        sequence_fasta=yjdf_seq,
        dot_bracket=None,
        start_coord=1,
        end_coord=len(yjdf_seq),
    )
    db.add(m7)
    db.flush()

    pdb_9ebv = ExternalBioAPIClient.fetch_rcsb_pdb_metadata("9EBV", 2.52, "X-RAY DIFFRACTION")
    db.add(
        Structure3D(
            motif_id=m7.id,
            pdb_id=pdb_9ebv["pdb_id"],
            resolution=pdb_9ebv["resolution"],
            method=pdb_9ebv["method"],
            conformation_state=ConformationStateEnum.holo,
            pmid="41277687",
        )
    )
    db.add(
        RiboceptorMechanismTriggers(riboceptor_id=rib7.id, mechanism_id=mech_translation.id)
    )

    db.commit()
    logger.info("RiboceptorDB seeding completed successfully.")
