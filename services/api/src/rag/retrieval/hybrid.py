from typing import List, Dict, Optional
from sqlalchemy.orm import Session
from .dense import CandidateChunk, dense_search
from .keyword import keyword_search
from ..embeddings import BaseEmbeddingProvider
from ...config import settings


class FusedCandidate:
    def __init__(
        self,
        candidate: CandidateChunk,
        dense_rank: Optional[int] = None,
        keyword_rank: Optional[int] = None,
        rrf_score: float = 0.0,
    ) -> None:
        self.candidate = candidate
        self.dense_rank = dense_rank
        self.keyword_rank = keyword_rank
        self.rrf_score = rrf_score

    @property
    def chunk_id(self) -> str:
        return self.candidate.chunk_id

    @property
    def document_id(self) -> str:
        return self.candidate.document_id

    @property
    def document_filename(self) -> str:
        return self.candidate.document_filename

    @property
    def content(self) -> str:
        return self.candidate.content

    @property
    def page_number(self) -> Optional[int]:
        return self.candidate.page_number

    @property
    def section_title(self) -> Optional[str]:
        return self.candidate.section_title

    def to_dict(self) -> Dict:
        return {
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "document_filename": self.document_filename,
            "content": self.content,
            "page_number": self.page_number,
            "section_title": self.section_title,
            "dense_rank": self.dense_rank,
            "keyword_rank": self.keyword_rank,
            "rrf_score": self.rrf_score,
        }


def diversify_by_document(
    candidates: List[FusedCandidate],
    top_k: int,
    min_score_ratio: float = 0.72,
    score_getter=None,
) -> List[FusedCandidate]:
    """
    Balances cross-document evidence in top-k without letting low-scoring unrelated documents
    evict relevant passages from top positions.
    - Guarantees each distinct document scoring >= `min_score_ratio * top_score` receives 1 slot.
    """
    if len(candidates) <= 1 or top_k <= 1:
        return candidates[:top_k]

    distinct_docs = {c.document_id for c in candidates}
    if len(distinct_docs) <= 1:
        return candidates[:top_k]

    get_score = score_getter or (lambda c: c.rrf_score)
    top_score = max(1e-9, float(get_score(candidates[0])))
    threshold = top_score * min_score_ratio

    selected: List[FusedCandidate] = [candidates[0]]
    selected_ids = {candidates[0].chunk_id}
    seen_docs = {candidates[0].document_id}

    # Pass 1: Include competitive candidates from additional documents (or all candidates if min_score_ratio <= 0)
    for cand in candidates[1:]:
        if len(selected) >= top_k:
            break
        if cand.document_id not in seen_docs and (min_score_ratio <= 0.0 or float(get_score(cand)) >= threshold):
            selected.append(cand)
            selected_ids.add(cand.chunk_id)
            seen_docs.add(cand.document_id)

    # Pass 2: Fill remaining slots strictly in descending relevance rank order
    for cand in candidates[1:]:
        if len(selected) >= top_k:
            break
        if cand.chunk_id not in selected_ids:
            selected.append(cand)
            selected_ids.add(cand.chunk_id)

    return selected


def hybrid_search(
    db: Session,
    workspace_id: str,
    query_text: str,
    embedder: BaseEmbeddingProvider,
    document_ids: Optional[List[str]] = None,
    candidate_pool_size: int = settings.RETRIEVAL_TOP_K,
    top_k: int = settings.RERANK_TOP_K,
    k_constant: int = settings.RRF_K,
    ensure_doc_diversity: bool = True,
) -> List[FusedCandidate]:
    """
    Executes hybrid retrieval combining dense vector similarity with full-text keyword search
    using Reciprocal Rank Fusion (RRF):
        RRF(d) = sum over rankings r of 1 / (k + rank_r(d))
    Applies workspace-level filtering at the database layer and optional cross-document balancing.
    """
    # 1. Embed query for dense search
    query_vec = embedder.embed_query(query_text)

    # 2. Candidate retrieval across dense and keyword legs
    dense_candidates = dense_search(
        db=db,
        workspace_id=workspace_id,
        query_vector=query_vec,
        document_ids=document_ids,
        top_k=candidate_pool_size,
    )

    keyword_candidates = keyword_search(
        db=db,
        workspace_id=workspace_id,
        query_text=query_text,
        document_ids=document_ids,
        top_k=candidate_pool_size,
    )

    # 3. Reciprocal Rank Fusion
    scores: Dict[str, float] = {}
    dense_ranks: Dict[str, int] = {}
    keyword_ranks: Dict[str, int] = {}
    candidate_lookup: Dict[str, CandidateChunk] = {}

    for rank, cand in enumerate(dense_candidates, start=1):
        cid = cand.chunk_id
        dense_ranks[cid] = rank
        candidate_lookup[cid] = cand
        scores[cid] = scores.get(cid, 0.0) + (1.0 / (k_constant + rank))

    for rank, cand in enumerate(keyword_candidates, start=1):
        cid = cand.chunk_id
        keyword_ranks[cid] = rank
        if cid not in candidate_lookup:
            candidate_lookup[cid] = cand
        scores[cid] = scores.get(cid, 0.0) + (1.0 / (k_constant + rank))

    # 4. Sort by fused RRF score descending
    sorted_items = sorted(scores.items(), key=lambda item: item[1], reverse=True)

    fused_pool: List[FusedCandidate] = [
        FusedCandidate(
            candidate=candidate_lookup[cid],
            dense_rank=dense_ranks.get(cid),
            keyword_rank=keyword_ranks.get(cid),
            rrf_score=rrf_score,
        )
        for cid, rrf_score in sorted_items
    ]

    if ensure_doc_diversity:
        ratio = 0.0 if (document_ids and len(document_ids) > 1) else 0.72
        return diversify_by_document(fused_pool, top_k=top_k, min_score_ratio=ratio)

    return fused_pool[:top_k]
