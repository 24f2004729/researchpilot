import math
import re
from typing import List, Dict, Any, Optional


def match_gold_chunk(content: str, gold_keywords: List[str]) -> bool:
    """Checks whether a single retrieved chunk contains at least 60% of gold keywords."""
    if not gold_keywords:
        return False
    content_lower = content.lower()
    present_count = sum(1 for kw in gold_keywords if kw.lower() in content_lower)
    return present_count >= max(1, math.ceil(len(gold_keywords) * 0.6))


def match_joint_evidence(
    contents: List[str],
    doc_ids: List[str],
    gold_keywords: List[str],
    min_distinct_docs: int = 2,
) -> bool:
    """
    For cross-document queries, checks whether the combined retrieved chunks jointly cover
    >= 60% of gold keywords AND include evidence from at least `min_distinct_docs` documents.
    """
    if not gold_keywords or not contents:
        return False
    if len(set(doc_ids)) < min_distinct_docs:
        return False
    combined_lower = "\n".join(contents).lower()
    present_count = sum(1 for kw in gold_keywords if kw.lower() in combined_lower)
    return present_count >= max(1, math.ceil(len(gold_keywords) * 0.6))


def calculate_recall_at_k(
    retrieved_contents: List[str],
    gold_keywords: List[str],
    k: int,
    retrieved_doc_ids: Optional[List[str]] = None,
    is_cross_doc: bool = False,
) -> float:
    """
    Recall@k:
    - Single-document queries: 1.0 if >=1 chunk in top-k satisfies `match_gold_chunk`.
    - Cross-document queries: 1.0 if top-k jointly covers >=60% gold keywords across >=2 documents.
    """
    if not gold_keywords:
        return 1.0

    top_k_contents = retrieved_contents[:k]
    if is_cross_doc and retrieved_doc_ids is not None:
        return 1.0 if match_joint_evidence(top_k_contents, retrieved_doc_ids[:k], gold_keywords) else 0.0

    for content in top_k_contents:
        if match_gold_chunk(content, gold_keywords):
            return 1.0
    return 0.0


def calculate_mrr(
    retrieved_contents: List[str],
    gold_keywords: List[str],
    retrieved_doc_ids: Optional[List[str]] = None,
    is_cross_doc: bool = False,
) -> float:
    """
    Reciprocal rank of the first relevant result:
    - Single-doc: first chunk matching `match_gold_chunk`.
    - Cross-doc: earliest prefix rank achieving `match_joint_evidence`.
    """
    if not gold_keywords:
        return 1.0

    if is_cross_doc and retrieved_doc_ids is not None:
        for rank in range(2, len(retrieved_contents) + 1):
            if match_joint_evidence(retrieved_contents[:rank], retrieved_doc_ids[:rank], gold_keywords):
                return 1.0 / rank
        return 0.0

    for rank, content in enumerate(retrieved_contents, start=1):
        if match_gold_chunk(content, gold_keywords):
            return 1.0 / rank
    return 0.0


def calculate_ndcg_at_k(
    retrieved_contents: List[str],
    gold_keywords: List[str],
    k: int = 5,
    retrieved_doc_ids: Optional[List[str]] = None,
    is_cross_doc: bool = False,
) -> float:
    """Normalized Discounted Cumulative Gain at k."""
    if not gold_keywords:
        return 1.0

    if is_cross_doc and retrieved_doc_ids is not None:
        # Credit chunks contributing any gold keyword from top-k
        top_k = retrieved_contents[:k]
        dcg = 0.0
        for i, content in enumerate(top_k):
            c_lower = content.lower()
            hits = sum(1 for kw in gold_keywords if kw.lower() in c_lower)
            rel = min(1.0, hits / max(1, len(gold_keywords) * 0.5))
            dcg += (2.0 ** rel - 1.0) / math.log2(i + 2.0)
        idcg = sum((2.0 ** 1.0 - 1.0) / math.log2(i + 2.0) for i in range(min(2, k)))
        return min(1.0, dcg / idcg) if idcg > 0 else 0.0

    top_k = retrieved_contents[:k]
    rels = [1.0 if match_gold_chunk(content, gold_keywords) else 0.0 for content in top_k]
    dcg = sum((2.0 ** rel - 1.0) / math.log2(i + 2.0) for i, rel in enumerate(rels))

    relevant_count = max(1, int(sum(rels)))
    idcg = sum((2.0 ** 1.0 - 1.0) / math.log2(i + 2.0) for i in range(relevant_count))
    return min(1.0, dcg / idcg) if idcg > 0 else 0.0


def calculate_citation_metrics(citations: List[Any]) -> Dict[str, float]:
    """
    Distinguishes citation validity (resolving to context chunk) from citation support (quote match).
    """
    if not citations:
        return {"citation_validity": 1.0, "citation_support": 1.0}

    valid_count = sum(1 for c in citations if getattr(c, "is_valid", False))
    supported_count = sum(1 for c in citations if getattr(c, "is_supported", False))

    validity = valid_count / len(citations)
    support = (supported_count / valid_count) if valid_count > 0 else 0.0

    return {
        "citation_validity": validity,
        "citation_support": support,
    }


def calculate_answer_correctness(answer_text: str, gold_keywords: List[str], should_abstain: bool, is_abstained: bool) -> float:
    """
    Scores answer agreement:
    - If should_abstain: 1.0 if system abstains, 0.0 if system hallucinates an answer.
    - If answerable: checks recall of gold keywords in the generated answer.
    """
    if should_abstain:
        return 1.0 if is_abstained else 0.0

    if is_abstained and not should_abstain:
        return 0.0

    if not gold_keywords:
        return 1.0

    ans_lower = answer_text.lower()
    matched = sum(1 for kw in gold_keywords if kw.lower() in ans_lower)
    return matched / len(gold_keywords)
