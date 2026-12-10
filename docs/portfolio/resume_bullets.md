# ResearchPilot — Resume & CV Bullet Points

These evidence-backed bullets follow the **Action + Engineering Implementation + Measurable Result + Significance** framework. Every number is directly traced to `evaluation/results/benchmark_report.json` and `pytest` runs.

---

### Option 1: Full-Stack & RAG Architecture Focus
> **Built ResearchPilot**, a production-minded full-stack AI research assistant using **Next.js 15**, **FastAPI**, and **PostgreSQL/pgvector**, orchestrating hybrid search (dense vectors + full-text keyword search fused via RRF) with cross-encoder reranking that achieved **96.88% Recall@5**, **0.739 MRR**, and **41.9ms p50 latency** workspace-wide across 40 labeled questions.

### Option 2: Hallucination Defense & Citation Provenance Focus
> **Engineered a grounded RAG citation validator and DF-aware abstention engine**, elevating abstention accuracy on adversarial out-of-corpus queries from **62.5% to 97.5%** (100% on unanswerable traps) while achieving **100% citation validity** and **100% verbatim quote support precision**.

### Option 3: Retrieval & Search Ranking Focus
> **Diagnosed and resolved cross-scale reranker saturation and multi-document candidate starvation** by normalizing RRF scores against lexical coverage density and introducing bounded document diversification, lifting **Recall@1 from 59.38% to 62.50%** (+5.25% relative) and **Cross-Document Recall@5 to 83.3%** without sacrificing sub-45ms latency.

### Option 4: Backend Reliability, Security & Testing Focus
> **Architected multi-tenant workspace isolation**, **HttpOnly** cookie/JWT sessions with `jti` revocation, **Celery/Redis** document ingestion workers, sliding-window rate limiting, and **pgvector HNSW / Postgres GIN** migrations; validated security boundaries and API lifecycles across **28 automated pytest tests** (tenant isolation, streaming upload limits, CORS/CSP headers, SSE streaming) alongside **Vitest**, **Playwright E2E**, and live Vercel Services deployment.

---

### Compact Resume Version (4 Short Bullets)
* **Full-Stack RAG**: Built an AI research assistant (**Next.js 15**, **FastAPI**, **PostgreSQL/pgvector**) featuring Celery background ingestion, SSE streaming chat, and an interactive Citation Inspector.
* **Hybrid Retrieval**: Combined pgvector cosine search and full-text keyword search via RRF + normalized reranking, improving **Recall@1 to 62.5%**, **Recall@5 to 96.9%**, and **nDCG@5 to 0.857** across 40 workspace-wide queries.
* **Grounded Citations**: Implemented verbatim quote validation and DF-weighted abstention checks, achieving **100% citation validity/support** and **97.5% abstention accuracy** at **~42ms p50 latency**.
* **Reliability & QA**: Enforced database-level tenant isolation, `HttpOnly` cookie/JWT security hardening, and CI automation (**28 pytest tests**, Vitest, Playwright E2E) with zero-cost local execution and Vercel/Render deployment configs.
