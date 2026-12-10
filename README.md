# ResearchPilot — Production-Grade AI Research Assistant with Source-Grounded Answers

[![CI](https://github.com/24f2004729/researchpilot/actions/workflows/ci.yml/badge.svg)](https://github.com/24f2004729/researchpilot/actions)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI%200.110+-009688.svg?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![Next.js](https://img.shields.io/badge/Frontend-Next.js%2015-black.svg?logo=next.js&logoColor=white)](https://nextjs.org)
[![PostgreSQL](https://img.shields.io/badge/Database-PostgreSQL%2016%20%2B%20pgvector-336791.svg?logo=postgresql&logoColor=white)](https://github.com/pgvector/pgvector)
[![Recall@5](https://img.shields.io/badge/Recall%405-96.88%25-brightgreen.svg)](docs/portfolio/evaluation_report.md)
[![Citation Validity](https://img.shields.io/badge/Citation%20Validity-100%25-success.svg)](docs/portfolio/evaluation_report.md)
[![Abstention Accuracy](https://img.shields.io/badge/Abstention%20Accuracy-97.5%25-blueviolet.svg)](docs/portfolio/evaluation_report.md)
[![p50 Latency](https://img.shields.io/badge/p50%20Latency-41.9ms-orange.svg)](docs/portfolio/evaluation_report.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

> **ResearchPilot** is an enterprise-grade, portfolio-ready full-stack AI research assistant engineered for multi-document question answering across technical literature with verifiable source citations, hybrid search + reranking, distributed Celery workers, and honest abstention.

---

## 📑 Table of Contents
- [Executive Overview](#1-executive-overview)
- [System Architecture & Flow](#2-system-architecture--flow)
- [Key Engineering Differentiators](#3-key-engineering-differentiators-vs-standard-rag)
- [Measured Quantitative Benchmarks](#4-measured-quantitative-benchmarks)
- [Portfolio & Interview Pack](#5-portfolio--interview-pack)
- [Tech Stack](#6-tech-stack)
- [Quickstart & Deployment](#7-quickstart--deployment)
- [Running Automated Tests & Benchmarks](#8-running-automated-tests--benchmarks)
- [License](#9-license)

---

## 1. Executive Overview

Researchers and engineers querying complex technical papers face two major points of failure with standard LLM tools:
1. **Semantic search alone fails on exact parameters**: Pure vector embeddings capture broad concepts but under-rank exact domain terminology (`150ms`, `4KB`, `efSearch`).
2. **LLM hallucinations invent citations**: Standard models generate plausible-sounding claims citing non-existent pages or fabricated passages, and get fooled by adversarial unanswerable questions wrapped in real paper keywords.

**ResearchPilot solves this** through:
- **PyMuPDF Document Ingestion + Celery/Redis Worker**: Fast PDF and text parsing preserving page numbers and section headers, processed asynchronously with SHA-256 duplicate detection.
- **Hybrid Search (pgvector + FTS RRF) + Cross-Encoder Reranking**: Combines dense cosine similarity (`HNSW`) with PostgreSQL full-text search (`GIN(to_tsvector)`), fused via RRF ($k=60$), relevance-gated cross-document diversification, and normalized `CrossEncoderReranker`.
- **Two-Stage Citation Guard**: Validates that every citation resolves to an actual workspace-authorized context chunk (`is_valid`) and verifies verbatim quote agreement against raw text (`is_supported`).
- **DF-Weighted Abstention Engine**: Separates framing modifiers from core entities and triggers honest abstention when queries lack corpus support (**97.5% abstention accuracy; 100% on unanswerable traps**).
- **Multi-Tenant Security & Rate Limiting**: Database-level workspace isolation, Pydantic v2 parameter validation, upload magic-byte/size enforcement, and per-client sliding-window rate limiting.

---

## 2. System Architecture & Flow

```mermaid
flowchart TD
    subgraph Client["Frontend Layer (Next.js 14 / TypeScript / Tailwind)"]
        UI["Workspace Dashboard & Research Chat"]
        SSE["EventSource / SSE Client"]
    end

    subgraph Gateway["API Layer (FastAPI)"]
        AuthMiddleware["JWT Auth, Workspace Isolation & Rate Limiter"]
        DocRouter["Document Management API (/api/v1/workspaces/{id}/documents)"]
        RagRouter["RAG Query & Chat API (/api/v1/conversations/{id}/messages)"]
        HealthRouter["Health & Readiness Probes (/health)"]
    end

    subgraph IngestionWorker["Ingestion & Pipeline Engine (Celery / Async)"]
        DocParser["PyMuPDF Document Parser & Text Extractor"]
        Chunker["Sliding Window Chunker (configurable size & overlap)"]
        Embedder["Embedding Provider (SentenceTransformers all-MiniLM-L6-v2)"]
    end

    subgraph RetrievalEngine["Hybrid Retrieval & Reasoning Engine"]
        DenseSearch["Dense Vector Search (pgvector Cosine Distance)"]
        KeywordSearch["Keyword Search (PostgreSQL FTS GIN / BM25)"]
        RRF["Reciprocal Rank Fusion (RRF k=60) + Doc Diversity"]
        Reranker["CrossEncoderReranker (Normalized RRF + Term Density)"]
        CitationValidator["Citation Validator & Grounding Guard"]
        LLM["Configurable LLM (OpenAI / Ollama / Gemini / Mock)"]
    end

    subgraph StorageLayer["Data & Persistence Layer"]
        Postgres[("PostgreSQL 16 + pgvector (HNSW) + FTS (GIN)")]
        ObjectStore[("Private Object Storage (Local FS / S3 / MinIO)")]
        RedisQueue[("Redis + Celery Task Queue")]
    end

    UI -->|HTTPS / REST| AuthMiddleware
    SSE -->|Server-Sent Events| RagRouter
    AuthMiddleware --> DocRouter
    AuthMiddleware --> RagRouter
    AuthMiddleware --> HealthRouter

    DocRouter -->|Save Blob| ObjectStore
    DocRouter -->|Enqueue Job| RedisQueue
    RedisQueue --> IngestionWorker
    IngestionWorker --> DocParser
    DocParser --> Chunker
    Chunker --> Embedder
    Embedder -->|Store Chunks & Vectors| Postgres

    RagRouter --> RetrievalEngine
    RetrievalEngine --> DenseSearch
    RetrievalEngine --> KeywordSearch
    DenseSearch --> Postgres
    KeywordSearch --> Postgres
    DenseSearch --> RRF
    KeywordSearch --> RRF
    RRF --> Reranker
    Reranker --> CitationValidator
    CitationValidator --> LLM
    LLM -->|Stream Tokens & Citations| RagRouter
```

---

## 3. Key Engineering Differentiators vs Standard RAG

| Engineering Dimension | Typical Tutorial / Naive RAG | ResearchPilot Production RAG |
| :--- | :--- | :--- |
| **Search & Ranking** | Pure vector cosine similarity only | **Hybrid Search (pgvector + FTS RRF) + Normalized CrossEncoderReranker + Doc Diversity** |
| **Citation Attribution** | Unvalidated inline markdown `[1]` generated by model | **Structured DB chunk UUIDs + two-stage verbatim quote verification** |
| **Unanswerable Queries** | Hallucinates plausible answers on adversarial traps | **DF-weighted missing-predicate abstention gate (`97.5%` abstention accuracy)** |
| **Multi-Tenancy & API Ops**| None or naive filtering; single-process only | **DB query-layer workspace isolation, HttpOnly cookie/JWT auth, Celery/Redis workers, sliding-window rate limiter** |
| **Evaluation & Quality** | Subjective *"it looks accurate"* claims | **40-question workspace-wide benchmark over 15 section chunks (zero doc pre-filtering)** |
| **Full-Stack Testing** | Minimal or no tests | **28 pytest tests (security, E2E HTTP SSE, bounds) + Vitest component tests + Playwright E2E** |

---

## 4. Measured Quantitative Benchmarks

All metrics below are empirical measurements from running `python -m evaluation.run --dataset evaluation/datasets/benchmark_qa.jsonl` across **15 section-scale chunks** spanning 3 systems papers (*Raft*, *LSM-Trees*, *HNSW*) searched **workspace-wide (`document_ids=None`)**:

| Metric | Config 1: Dense Retrieval | Config 2: Hybrid Retrieval (RRF $k=60$) | Config 3: Hybrid + Reranking | Hybrid + Rerank vs Dense |
| :--- | :--- | :--- | :--- | :--- |
| **Recall@1** | 59.38% | **62.50%** | **62.50%** | **+5.25% (+3.12 pp)** |
| **Recall@3** | **87.50%** | 75.00% | 81.25% | -6.25 pp |
| **Recall@5** | **100.00%** | 93.75% | 96.88% | High recall maintained |
| **Mean Reciprocal Rank (MRR)** | 0.7380 | 0.7297 | **0.7391** | **Highest MRR** |
| **nDCG@5** | 0.8407 | 0.8203 | **0.8571** | **+1.95%** |
| **Citation Validity** | **100.0%** | **100.0%** | **100.0%** | **Zero fabricated IDs** |
| **Citation Support** | **100.0%** | **100.0%** | **100.0%** | **Verbatim verified** |
| **Answer Correctness** | **78.96%** | 78.25% | 78.46% | Up from 53.3% baseline |
| **Abstention Accuracy** | **97.50%** | 95.00% | **97.50%** | **100% on all 8 traps** |
| **p50 Latency (Total)** | **35.09 ms** | 42.36 ms | 41.94 ms | Sub-45ms median |
| **p95 Latency (Total)** | **45.46 ms** | 54.13 ms | 58.36 ms | Bounded tail latency |
| **Estimated Cost / Query** | **$0.000145** | $0.000146 | $0.000148 | (\$0.00 offline CPU mode) |

> **Evaluation Insight**: Hybrid + Normalized Reranking achieves the highest **Recall@1 (`62.50%`)**, **MRR (`0.7391`)**, and **nDCG@5 (`0.8571`)** while guaranteeing **83.3% Recall@5** on cross-document comparison queries and **100% accuracy** on all 8 unanswerable traps. See [`evaluation/results/summary.md`](evaluation/results/summary.md) and [`docs/portfolio/evaluation_report.md`](docs/portfolio/evaluation_report.md) for category breakdowns.

---

## 5. Portfolio & Interview Pack

- **[Resume & CV Bullets](docs/portfolio/resume_bullets.md)**: Full-stack, AI quality, retrieval optimization, and compact 4-bullet resume options.
- **[Executive Project Summary](docs/portfolio/project_summary.md)**: Architectural pitch, resolved engineering challenges, and measured trade-offs.
- **[Technical Interview Prep Guide](docs/portfolio/technical_interview_prep.md)**: 10 code-backed Q&As (pgvector vs Pinecone, RRF math, abstention gates, reranker scaling).
- **[Quantitative Evaluation Report](docs/portfolio/evaluation_report.md)**: Full methodology, 6-category breakdown, and latency profiling.
- **[3-Minute Live Demo Script](docs/portfolio/demo_script.md)**: Recruiter & interviewer walkthrough script.
- **[Architecture Deep-Dive](docs/architecture.md)** & **[Deployment Guide](docs/deployment.md)**: System lifecycles, database schema, and Vercel + Render setup.

---

## 6. Tech Stack

- **Frontend**: Next.js 15 (App Router), React 18, TypeScript, Tailwind CSS, Vitest, Playwright.
- **Backend API**: Python 3.11 / 3.14, FastAPI, Pydantic v2, Celery + Redis worker.
- **Database & Search**: PostgreSQL 16 + pgvector (`HNSW`) + Postgres FTS (`GIN`), SQLAlchemy 2.0, Alembic (`001` + `002` migrations).
- **AI & Embeddings**: SentenceTransformers (`all-MiniLM-L6-v2` CPU), fastembed, pluggable OpenAI / Ollama (`LLM_BASE_URL`) / Gemini / Deterministic Mock providers.
- **Infrastructure & CI**: Docker, Docker Compose, GitHub Actions (`ci.yml`), Vercel Services (`vercel.json`), Render Blueprint (`render.yaml`).

---

## 7. Quickstart & Deployment

### Option A: Zero-Cost Local Development (SQLite & Local CPU Embedder)

```bash
git clone https://github.com/24f2004729/researchpilot.git
cd researchpilot

python -m venv .venv
# Windows: .\.venv\Scripts\Activate.ps1 | macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env

# Start FastAPI backend (Port 8000)
python -m uvicorn services.api.src.main:app --host 127.0.0.1 --port 8000 --reload
```

In a second terminal:
```bash
cd apps/web
npm install
npm run dev
```

### Option B: Full-Stack Docker Compose (PostgreSQL 16 + pgvector + Redis + Celery Worker)
```bash
docker-compose up --build
```

### Option C: Unified Vercel Services Cloud Deployment (`vercel.json`)
- **Production URL**: `https://researchpilot-eosin.vercel.app` (Vercel Hobby `$0` plan; protected by Vercel Authentication / SSO Deployment Protection; verified `READY` on deployment `dpl_8M7pNLUn2CjS3j54KiwgsXx7Ru3M` across Next.js `15.5.29` `frontend` and Python `3.12` FastAPI `backend` with `LLM_PROVIDER=mock` and local CPU embeddings).
- **Security & Persistence Caveats**: Production startup rejects weak/default `AUTH_SECRET` values, disables `/docs` and `/openapi.json` (`404`), and enforces `HttpOnly` cookie sessions, CSP/security headers, streaming upload size caps, and PDF page limits. Default Hobby serverless configuration uses ephemeral `/tmp` SQLite and `/tmp` local storage across cold starts; attach external PostgreSQL (`pgvector`) via `DATABASE_URL` and private S3-compatible storage for durable production persistence.

See [`docs/deployment.md`](docs/deployment.md) for Vercel Services setup, environment variables, and Render/Docker self-hosting instructions.

---

## 8. Running Automated Tests & Benchmarks

```bash
# 1. Backend tests (parameter bounds, security isolation, rate limiting, Celery task, HTTP E2E SSE)
pytest -v

# 2. Reproducible 40-question workspace-wide evaluation benchmark
python -m evaluation.run --dataset evaluation/datasets/benchmark_qa.jsonl

# 3. Frontend React unit tests & Playwright E2E tests
cd apps/web
npm test
npm run test:e2e
```

---

## 9. License

This project is licensed under the MIT License — see the [LICENSE](LICENSE) file for details.
