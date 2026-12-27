# ResearchPilot 15-Minute Demo Guide

Live URL: https://researchpilot-eosin.vercel.app  
Architecture: Next.js 15 App Router + FastAPI + hybrid retrieval (dense embeddings + keyword search + Reciprocal Rank Fusion `k=60` + reranking) deployed via Vercel Services (Beta on all plans).

---

## Quick Demo Flow (No Signup Required)

1. Open https://researchpilot-eosin.vercel.app/login.
2. Click **Launch Demo Lab (3 Papers)**.
   - Calls `POST /api/v1/auth/demo`.
   - Creates or reuses `demo@researchpilot.example` with a random unguessable bcrypt password hash and workspace **Distributed Systems Demo Lab**.
   - Idempotently ingests 3 bundled technical corpus papers (`raft_consensus.txt`, `lsm_storage_engine.txt`, `vector_indexing_hnsw.txt`).
   - Note: First cold start embeds the corpus inside the serverless function (~15s). Subsequent warm clicks are near-instant.
3. Click the **Sample Query** pills right above the composer:
   - `"What is the range of randomized election timeouts in Raft?"` -> streams SSE answer with inline `[1]` badge.
   - Click `[1]` to open the **Citation Inspector** showing `Valid Context Passage` and `Verbatim Quote Support`.
   - `"Compare Size-Tiered vs Leveled compaction in LSM-Trees"` -> multi-passage synthesis.
   - `"How does HNSW differ from IVFFlat in pgvector?"` -> cross-section lookup.
   - `"What was the stock price of Apple in 2040?"` -> triggers **honest abstention** instead of hallucinating.
4. Optional upload test: upload any small `.txt`, `.md`, or `.pdf` file and watch SHA-256 deduplication and status transitions (`Queued` -> `Processing` -> `Ready`).

---

## Verified Benchmark Numbers (`evaluation/results/summary.md`)

Evaluated across **40 labeled QA queries** over the 3 corpus papers (15 chunks, workspace-wide search, Hybrid + Reranking):

- **Recall@5:** `96.88%` (Recall@1: `62.50%`, Recall@3: `81.25%`)
- **MRR:** `0.7391` | **nDCG@5:** `0.8571`
- **Citation Validity:** `100.0%` | **Citation Support:** `100.0%`
- **Abstention Accuracy:** `97.50%` (100% on `unanswerable_abstain`)
- **Latency:** `41.94 ms` p50 | `58.36 ms` p95

---

## Honest Serverless Caveats

- The public Vercel Hobby deployment runs `LLM_PROVIDER=mock` (`mock-grounded-v1`) + local embeddings + ephemeral `/tmp` SQLite so it operates at `$0/month` with zero external LLM API keys.
- If a serverless container recycles, simply click **Launch Demo Lab (3 Papers)** again to re-seed cleanly.
- Locally via Docker Compose (`docker-compose.yml`), ResearchPilot runs PostgreSQL 16 + `pgvector` HNSW + Redis/Celery + optional Gemini or OpenAI-compatible/Ollama LLM providers.
