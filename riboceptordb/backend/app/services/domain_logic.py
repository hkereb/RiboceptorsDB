from typing import Tuple
from app.models import InteractionTypeEnum


def compute_motif_ribozyme_intersection(
    motif_start: int, motif_end: int, ribozyme_start: int, ribozyme_end: int
) -> Tuple[InteractionTypeEnum, int]:
    """
    Compute the spatial relationship between a sensory domain (STRUCTURAL_MOTIF)
    and a catalytic domain (RIBOZYME) from their 1-based inclusive coordinates.
    Returns (InteractionTypeEnum, shared_nucleotides_count).
    """
    overlap_start = max(motif_start, ribozyme_start)
    overlap_end = min(motif_end, ribozyme_end)

    if overlap_start <= overlap_end:
        shared_nt = (overlap_end - overlap_start) + 1
        return InteractionTypeEnum.overlapping, shared_nt

    return InteractionTypeEnum.adjacent, 0