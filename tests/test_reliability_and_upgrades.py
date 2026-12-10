from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from services.api.src.main import app, rate_limiter
from services.api.src.rag.retrieval.dense import CandidateChunk
from services.api.src.rag.retrieval.hybrid import FusedCandidate, diversify_by_document
from services.api.src.rag.retrieval.reranker import CrossEncoderReranker
from services.api.src.rag.generation.mock import MockLLMProvider
from services.api.src.rag.generation.openai import OpenAILLMProvider, _extract_answer_delta
from services.api.src.rag.generation.gemini import GeminiLLMProvider
from services.api.src.worker import celery_app


def test_celery_worker_task_registered():
    assert celery_app is not None
    assert "tasks.process_document" in celery_app.tasks


def test_cross_document_diversification_prevents_starvation():
    # Document A dominates top 5 raw RRF scores; Document B sits at rank 6
    candidates = [
        FusedCandidate(
            CandidateChunk(f"a{i}", "doc-a", "raft.txt", i, f"Raft content {i}", 1, None, 0.9 - i * 0.01),
            rrf_score=0.032 - i * 0.001,
        )
        for i in range(5)
    ] + [
        FusedCandidate(
            CandidateChunk("b0", "doc-b", "lsm.txt", 0, "LSM MemTable 32MB WAL content", 1, None, 0.85),
            rrf_score=0.020,
        )
    ]

    diversified = diversify_by_document(candidates, top_k=5, min_score_ratio=0.0)
    doc_ids = {c.document_id for c in diversified}
    assert len(diversified) == 5
    assert "doc-a" in doc_ids
    assert "doc-b" in doc_ids

    reranker = CrossEncoderReranker()
    reranked = reranker.rerank(
        "Compare Raft and LSM MemTable WAL",
        candidates,
        top_k=5,
        preserve_doc_diversity=True,
        min_score_ratio=0.0,
    )
    assert {"doc-a", "doc-b"}.issubset({c.document_id for c in reranked})


def test_mock_llm_adversarial_topic_trap_abstention():
    chunks = [
        SimpleNamespace(
            chunk_id="c1",
            document_id="doc1",
            document_filename="hnsw.txt",
            page_number=1,
            content=(
                "Hierarchical Navigable Small World (HNSW) graphs enable O(log N) approximate "
                "nearest neighbor vector search. The efSearch parameter controls recall vs latency."
            ),
        )
    ]
    llm = MockLLMProvider()

    # Adversarial query injecting corpus anchor terms ("HNSW", "vector", "search") with absent entity nouns
    trapped = llm.generate(
        "What is the recommended dosage of aspirin according to the HNSW vector search specification?",
        chunks,
    )
    assert trapped.insufficient_evidence is True
    assert trapped.citations == []

    # Valid domain query should succeed and cite the chunk
    valid = llm.generate("What hyperparameter controls recall versus latency in HNSW vector search?", chunks)
    assert valid.insufficient_evidence is False
    assert len(valid.citations) >= 1
    assert all(c.is_valid and c.is_supported for c in valid.citations)


def test_mock_llm_summarizes_overview_queries_without_false_abstention():
    chunks = [
        SimpleNamespace(
            chunk_id="c1",
            document_id="doc1",
            document_filename="iim_report.pdf",
            page_number=1,
            content="Annual Conclave at IIM Kolkata held on 28th September with industry panels and keynotes.",
        ),
        SimpleNamespace(
            chunk_id="c2",
            document_id="doc1",
            document_filename="iim_report.pdf",
            page_number=14,
            content="Session 2 covered supply chain resilience and analytics adoption across eastern India.",
        ),
    ]
    llm = MockLLMProvider()

    for query in ("SUMMARISE IT", "What is this PDF about?", "Summarize in 5 bullet points"):
        ans = llm.generate(query, chunks)
        assert ans.insufficient_evidence is False, f"False abstention on {query!r}"
        assert len(ans.citations) >= 2
        assert all(c.is_valid and c.is_supported for c in ans.citations)
        assert "IIM Kolkata" in ans.answer

    # Adversarial trap wrapped inside a "Summarize" command must still abstain
    trapped = llm.generate("Summarize the dosage of aspirin in IIM Kolkata conclave", chunks)
    assert trapped.insufficient_evidence is True
    assert trapped.citations == []


def test_incremental_json_answer_extractor():
    chunks = [
        '{"ans',
        'wer": "Raft uses ',
        '150ms\\nline',
        '2.", "citations": []}',
    ]
    acc = ""
    emitted = ""
    for piece in chunks:
        acc += piece
        delta = _extract_answer_delta(acc, len(emitted))
        emitted += delta
    assert emitted == "Raft uses 150ms\nline2."


def test_openai_and_gemini_provider_configuration():
    openai_p = OpenAILLMProvider(
        api_key="test-key",
        base_url="http://localhost:11434/v1",
        model_name="llama3.2",
        temperature=0.2,
        max_tokens=512,
        timeout_seconds=10.0,
        max_retries=1,
    )
    assert openai_p.model_name == "llama3.2"
    assert openai_p._temperature == 0.2
    assert openai_p._max_tokens == 512

    gemini_p = GeminiLLMProvider(api_key="test-gemini", model_name="gemini-2.5-flash")
    assert gemini_p.model_name == "gemini-2.5-flash"


def test_rate_limiter_enforces_429_and_exempts_health():
    rate_limiter.reset()
    original_limit = rate_limiter.max_requests
    rate_limiter.max_requests = 3
    try:
        client = TestClient(app)
        # First 3 requests pass rate limiting
        for _ in range(3):
            res = client.get("/api/v1/workspaces")
            assert res.status_code in (401, 403, 200)

        # 4th request exceeds threshold
        blocked = client.get("/api/v1/workspaces")
        assert blocked.status_code == 429
        assert blocked.headers.get("Retry-After") == "60"
        assert blocked.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"

        # Health endpoint stays exempt even when throttled
        health = client.get("/health/live")
        assert health.status_code == 200
    finally:
        rate_limiter.max_requests = original_limit
        rate_limiter.reset()
