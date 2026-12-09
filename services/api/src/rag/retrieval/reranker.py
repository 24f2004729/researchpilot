import logging
import re
from typing import List, Optional
from .hybrid import FusedCandidate, diversify_by_document

logger = logging.getLogger(__name__)

_RERANKER_STOP_WORDS = {
    "the", "is", "at", "which", "on", "a", "an", "and", "or", "in", "to",
    "of", "for", "with", "as", "by", "that", "this", "it", "from", "are",
    "was", "were", "be", "been", "being", "have", "has", "had", "do", "does",
    "did", "what", "how", "why", "when", "where", "who", "whom", "will",
    "can", "could", "would", "should", "about",
}


class CrossEncoderReranker:
    """
    Reranker supporting both cross-encoder models and normalized RRF + term-density reranking.
    Normalizes RRF scores cleanly onto [0, 1] before fusing with lexical coverage.
    """
    def __init__(self, model_name: Optional[str] = None) -> None:
        self.model_name = model_name
        self._model = None
        if self.model_name:
            self._init_model()

    def _init_model(self) -> None:
        try:
            from sentence_transformers import CrossEncoder
            self._model = CrossEncoder(self.model_name, local_files_only=True)
            logger.info(f"Loaded local CrossEncoder model: {self.model_name}")
        except Exception:
            logger.info("Local CrossEncoder weights not found in offline cache. Using fast semantic rank fusion.")
            self._model = None

    def rerank(
        self,
        query: str,
        candidates: List[FusedCandidate],
        top_k: int = 5,
        preserve_doc_diversity: bool = True,
        min_score_ratio: float = 0.72,
    ) -> List[FusedCandidate]:
        """
        Reranks candidates using cross-encoder scores or min-max normalized RRF + query-term
        coverage density, preserving competitive multi-document coverage.
        """
        if not candidates:
            return []
        if len(candidates) <= 1:
            return candidates[:top_k]

        if self._model is not None:
            try:
                pairs = [[query, c.content] for c in candidates]
                scores = self._model.predict(pairs)
                scored = sorted(zip(scores, candidates), key=lambda x: x[0], reverse=True)
                score_map = {id(c): float(s) for s, c in scored}
                ranked = [c for _, c in scored]
                if preserve_doc_diversity:
                    return diversify_by_document(
                        ranked,
                        top_k=top_k,
                        min_score_ratio=min_score_ratio,
                        score_getter=lambda c: score_map.get(id(c), 0.0),
                    )
                return ranked[:top_k]
            except Exception as e:
                logger.warning(f"CrossEncoder inference failed ({e}). Using normalized semantic fusion.")

        query_words = [
            w for w in re.findall(r"[a-z0-9]+", query.lower())
            if len(w) > 2 and w not in _RERANKER_STOP_WORDS
        ]
        if not query_words:
            query_words = [w.lower() for w in query.split() if len(w) > 2]

        max_rrf = max((c.rrf_score for c in candidates), default=1e-9) or 1e-9
        scored_candidates = []
        for c in candidates:
            content_lower = c.content.lower()
            norm_rrf = c.rrf_score / max_rrf
            term_matches = sum(1 for w in query_words if w in content_lower)
            density = term_matches / max(1, len(query_words))
            # Both signals lie strictly in [0, 1]
            composite = 0.65 * norm_rrf + 0.35 * density
            scored_candidates.append((composite, c))

        scored_candidates.sort(key=lambda x: x[0], reverse=True)
        score_map = {id(c): float(s) for s, c in scored_candidates}
        ranked = [c for _, c in scored_candidates]
        if preserve_doc_diversity:
            return diversify_by_document(
                ranked,
                top_k=top_k,
                min_score_ratio=min_score_ratio,
                score_getter=lambda c: score_map.get(id(c), 0.0),
            )
        return ranked[:top_k]


_reranker_instance: Optional[CrossEncoderReranker] = None


def get_reranker() -> CrossEncoderReranker:
    global _reranker_instance
    if _reranker_instance is None:
        _reranker_instance = CrossEncoderReranker()
    return _reranker_instance
