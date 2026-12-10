# ResearchPilot — Executive Project Summary

## 1. One-Sentence Project Pitch
**ResearchPilot is a production-grade, multi-document research assistant that ingests technical literature and delivers evidence-grounded answers with mathematically fused hybrid retrieval, verifiable source citations, and honest abstention.**

---

## 2. Problem & Solution

### The Problem
Researchers, engineers, and analysts reviewing long-form academic papers, system architectures, and specifications face two critical friction points:
1. **Keyword Search Inefficiency**: Traditional full-text keyword search cannot synthesize distributed evidence across multiple sections or answer conceptual questions.
2. **LLM Hallucination & Citation Fiction**: Standard frontier LLMs frequently hallucinate factual assertions, cite nonexistent page numbers or titles, and exhibit overconfidence on unanswerable questions.

### The Solution
ResearchPilot combines:
- **PyMuPDF Document Ingestion**: Fast PDF and text parsing that extracts text while preserving page numbers, section headings, and document structure.
- **Sliding-Window Token Chunking**: Preserves sentence boundaries with configurable target sizes (500-800 tokens) and bounded overlap (100 tokens).
- **Hybrid Search with Reciprocal Rank Fusion (RRF $k=60$)**: Merges dense semantic vector similarity (pgvector / SentenceTransformers) with exact full-text keyword matching (PostgreSQL FTS / BM25).
- **Two-Stage Citation Guard**: Enforces that all citations reference valid chunk UUIDs present in the retrieved context and verifies verbatim quote agreement before presenting evidence to the user.
- **Honest Abstention**: Detects when retrieved evidence is insufficient and abstains rather than inventing unsupported answers.

---

## 3. Target Users
- **Academic Researchers & Students**: Synthesizing literature, validating methodology across conflicting papers.
- **Software Engineers & Architects**: Querying RFCs, distributed systems papers, and complex technical specifications.
- **Financial & Policy Analysts**: Comparing quarterly earnings reports, regulatory filings, and multi-tenant disclosures.

---

## 4. System Architecture

```mermaid
flowchart LR
    A["User / Browser\n(Next.js 15)"] -->|SSE & REST| B["FastAPI Gateway\n(Cookie/JWT Auth & Tracing)"]
    B --> C["Object Storage\n(Local / S3)"]
    B --> D["Ingestion Worker\n(PyMuPDF + Chunker)"]
    D --> E["Embedding Engine\n(all-MiniLM-L6-v2)"]
    E --> F[("PostgreSQL 16\n+ pgvector + FTS")]
    B --> G["Hybrid Search\n(pgvector + FTS + RRF)"]
    G --> H["Citation Guard\n& Grounding Validator"]
    H --> I["LLM Provider\n(OpenAI / Gemini / Ollama / Mock)"]
```

---

## 5. Key Technical Decisions

| Technical Decision | Selected Approach | Alternative Considered | Engineering Rationale |
| :--- | :--- | :--- | :--- |
| **Search Paradigm** | Hybrid (pgvector + FTS + RRF) | Pure Dense Vector Search | Vector embeddings capture broad semantic intent but struggle with specific technical parameters (`150ms`, `32MB`). Keyword search guarantees exact match; RRF fuses them without requiring raw score normalization. |
| **Citation Representation** | Structured Array Objects | Free-form inline markdown `[1]` | Parsing inline markdown links is vulnerable to hallucinated source IDs. Structured JSON schemas force the model to supply exact chunk UUIDs and quotes that are validated against DB state. |
| **Multi-Tenancy** | Database-enforced Workspace Scoping | Post-retrieval filtering | Applying workspace filters inside SQL where clauses guarantees zero possibility of cross-workspace data leakage during retrieval. |
| **Token Streaming** | Server-Sent Events (SSE) | WebSocket | SSE operates over standard HTTP/2, auto-reconnects natively, and traverses corporate proxies with zero protocol upgrade friction. |

---

## 6. Key Engineering Challenges & Solutions

### Challenge 1: Adversarial Topic-Trap Hallucinations on Unanswerable Queries
- **Issue**: Adversarial unanswerable questions wrapped in real document keywords (e.g., *"dosage of aspirin in HNSW"*) fooled naive term-overlap filters, capping early abstention accuracy at **62.5%**.
- **Solution**: Implemented inverse sentence-frequency (IDF) weighting paired with a missing-predicate ratio abstention gate (`missing >= 2` and `missing_ratio >= 0.35`). Overall abstention accuracy jumped from **62.5% to 97.5%** (**100%** on unanswerable cases) while lifting answer correctness to **78.5%**.

### Challenge 2: Uncalibrated Reranker Scales & Multi-Document Starvation
- **Issue**: Combining raw RRF scores (`~0.016–0.032`) directly with lexical density (`0.0–1.0`) caused keyword density to overwhelm semantic RRF consensus by ~10x; meanwhile aggressive multi-doc round-robin pushed single-doc evidence out of ranks 2–3.
- **Solution**: Min-max normalized RRF onto `[0, 1]` inside [`CrossEncoderReranker`](file:///c:/Users/PRUTHA/OneDrive/Desktop/PROJECTS/research%20pilot/services/api/src/rag/retrieval/reranker.py) and introduced relevance-thresholded document diversification (`min_score_ratio = 0.72`). Compared to Dense baselines, Hybrid + Reranking improved **Recall@1 (`59.38% -> 62.50%`)**, **MRR (`0.738 -> 0.739`)**, and **nDCG@5 (`0.841 -> 0.857`)**, while maintaining **83.3%** cross-document Recall@5.

---

## 7. Measured Benchmark Results

- **Dataset**: 40 labeled questions across 3 public systems papers (15 section-scale chunks searched workspace-wide with zero pre-filtering).
- **Recall@1**: **62.50%** (Hybrid + Reranking) vs **59.38%** (Dense Baseline).
- **Recall@5**: **96.88%** (Hybrid + Reranking) / **100.0%** (Dense Baseline).
- **MRR / nDCG@5**: **0.7391** MRR / **0.8571** nDCG@5 (Hybrid + Reranking).
- **Citation Validity & Support**: **100.0%** validity, **100.0%** verbatim quote support.
- **Abstention Accuracy**: **97.50%** overall (**100%** on all 8 unanswerable traps).
- **p50 / p95 End-to-End Latency**: **41.94 ms** / **58.36 ms** (Hybrid + Rerank).
- **Estimated Cost / Query**: **\$0.000148** (or **\$0.00** locally using CPU SentenceTransformers + deterministic mock LLM).

---

## 8. Known Limitations & Roadmap
- **OCR Support**: Current MVP parses native text PDFs via PyMuPDF; scanned image PDFs without OCR text layers are safely rejected with error code `SCANNED_PDF_NO_TEXT`. Roadmap includes Tesseract / AWS Textract integration.
- **Table Extraction**: Complex multi-column tabular data is extracted as structured text lines; Markdown table preservation via LayoutLM is slated for v1.1.
- **Hierarchical Summarization**: Auto-generating document executive summaries upon ingestion completion.
