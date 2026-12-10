# ResearchPilot — Empirical Evaluation & Benchmarking Report

## 1. Executive Summary
This evaluation report presents reproducible empirical measurements for the **ResearchPilot RAG Retrieval & Grounded Generation Pipeline**. All measurements were executed workspace-wide across **15 section-level chunks** spanning 3 technical papers (with **zero document pre-filtering**) against a 40-question labeled evaluation benchmark (`evaluation/datasets/benchmark_qa.jsonl`).

---

## 2. Evaluation Environment & Configuration
- **Operating System**: Windows 11 (x64)
- **Python Runtime**: Python 3.14.2 (`sentence-transformers/all-MiniLM-L6-v2`, 384 dimensions on CPU)
- **Chunking Configuration**: Multi-passage benchmark mode `chunk_size = 140` words, `overlap = 25` words (15 total indexed chunks across 3 papers)
- **Search Scope**: Full workspace (`document_ids = None`) requiring cross-paper discrimination
- **Corpus Ingested**:
  1. *In Search of an Understandable Consensus Algorithm (Raft)* (`raft_consensus.txt` — 6 chunks)
  2. *The Log-Structured Merge-Tree (LSM-Tree)* (`lsm_storage_engine.txt` — 4 chunks)
  3. *Efficient and Robust Approximate Nearest Neighbor Search Using HNSW Graphs* (`vector_indexing_hnsw.txt` — 5 chunks)

---

## 3. Metric Definitions

| Metric | Operational Rule | Notes |
| :--- | :--- | :--- |
| **Recall@k** | Single-doc: $\ge 1$ chunk in top-$k$ matches $\ge 60\%$ of gold keywords. Cross-doc: union of top-$k$ spans $\ge 2$ distinct documents and covers $\ge 60\%$ of gold keywords. | Evaluates real retrieval across all 15 workspace chunks without pre-filtering. |
| **MRR** | Reciprocal rank ($1 / \text{rank}$) of the first qualifying chunk (or earliest multi-doc coverage prefix). | Higher MRR indicates relevant evidence ranks closer to position #1. |
| **nDCG@5** | Discounted cumulative gain over top-5 divided by ideal DCG based on matched relevant count ($[0, 1]$ bounded). | Rewards placing relevant passages highest. |
| **Citation Validity** | Fraction of generated citations resolving to an actual chunk present in the retrieved context. | `1.0` = zero fabricated chunk IDs. |
| **Citation Support** | Fraction of valid citations whose `quote` verifies verbatim against raw source chunk text. | Separated from validity per spec. |
| **Answer Correctness** | Keyword recall on answerable questions; `1.0` for abstention accuracy on unanswerable queries. | Measured deterministically using `MockLLMProvider`. |
| **Abstention Accuracy** | Exact agreement between `should_abstain` label and system abstention across all 40 cases. | Captures both true negatives and false abstentions. |
| **p50 / p95 Latency** | Median and 95th-percentile end-to-end query latency (ms). | Recorded via `time.perf_counter()` per query. |
| **Est. Cost / Query** | Token-based estimate matching OpenAI `gpt-4o-mini` rates: $(\text{in} \cdot \$0.15 + \text{out} \cdot \$0.60) / 10^6$. | Recorded tokens from `evaluation/results/benchmark_report.json`. |

---

## 4. Measured Experimental Results (Workspace-Wide Multi-Chunk Benchmark)

All values below come directly from executing `python -m evaluation.run --dataset evaluation/datasets/benchmark_qa.jsonl` ([`benchmark_report.json`](../../evaluation/results/benchmark_report.json)):

| Metric | Config 1: Dense Retrieval | Config 2: Hybrid Retrieval (RRF $k=60$) | Config 3: Hybrid + Reranking | Hybrid + Rerank vs Dense |
| :--- | :--- | :--- | :--- | :--- |
| **Recall@1** | 59.38% | **62.50%** | **62.50%** | **+5.25% (+3.12 pp)** |
| **Recall@3** | **87.50%** | 75.00% | 81.25% | -6.25 pp |
| **Recall@5** | **100.00%** | 93.75% | 96.88% | -3.12 pp |
| **MRR** | 0.7380 | 0.7297 | **0.7391** | **Highest MRR** |
| **nDCG@5** | 0.8407 | 0.8203 | **0.8571** | **+1.95%** |
| **Citation Validity** | **100.0%** | **100.0%** | **100.0%** | **Zero fabricated IDs** |
| **Citation Support** | **100.0%** | **100.0%** | **100.0%** | **Verbatim quote match** |
| **Answer Correctness** | **78.96%** | 78.25% | 78.46% | Substantially lifted from 53.3% baseline |
| **Abstention Accuracy** | **97.50%** | 95.00% | **97.50%** | **39/40 overall; 8/8 unanswerable (100%)** |
| **p50 Latency (Total)** | **35.09 ms** | 42.36 ms | 41.94 ms | Sub-45ms end-to-end |
| **p95 Latency (Total)** | **45.46 ms** | 54.13 ms | 58.36 ms | Bounded tail latency |
| **Retrieval p50 Latency** | **29.22 ms** | 36.70 ms | 35.11 ms | Fast CPU inference |
| **Avg Input / Output Tokens** | 633.0 / 83.4 | 639.9 / 82.5 | 649.0 / 85.1 | Compact context window |
| **Est. Cost Per Query** | **$0.000145** | $0.000146 | $0.000148 | < \$0.00015 / query |

> [!NOTE]
> **Measured Engineering Trade-Off**: Adding Hybrid Search + Normalized Cross-Encoder Reranking improves rank-1 precision (**Recall@1: 59.38% $\rightarrow$ 62.50%**), **MRR (`0.7391`)**, and **nDCG@5 (`0.8571`)** at an incremental cost of **+6.85 ms** median latency and **\$0.000003/query**. Pure Dense maintains a slight edge in top-5 single-paper recall (**100.0%** vs **96.88%**) because document-diversity re-ordering occasionally trades a #4/#5 single-paper slot for secondary paper context.

---

## 5. Performance by Question Category (`Hybrid + Reranking`)

| Question Category | Recall@5 | Answer Agreement | Key Observations |
| :--- | :--- | :--- | :--- |
| **direct_factual** | **100.0%** | **86.7%** | Exact recovery of parameter limits (`150ms–300ms`, `32MB–64MB`, `efSearch`). |
| **multi_passage** | **100.0%** | **81.9%** | Captures sequential lifecycle stages across section boundaries. |
| **cross_document** | **83.3%** | **44.4%** | Diversified candidate pooling retrieves both papers on 5/6 joint queries. |
| **conflicting_nuanced** | **100.0%** | **87.5%** | Preserves compaction and PGVector trade-off comparisons. |
| **section_specific** | **100.0%** | **50.0%** | High passage recall; extractive synthesis captures targeted formulas and exit conditions. |
| **unanswerable_abstain** | **100.0%** | **100.0%** | DF-aware missing-term abstention gate catches all 8/8 out-of-corpus and topic-trap queries. |

---

## 6. Document Ingestion Benchmarks

| Ingested Document | Chunks Indexed | Total Ingestion Time | Notes |
| :--- | :--- | :--- | :--- |
| `lsm_storage_engine.txt` | 4 | 14.79 s | Cold-start PyTorch model weight load (~14s first call) |
| `raft_consensus.txt` | 6 | **347.3 ms** | Warm cached embedder |
| `vector_indexing_hnsw.txt` | 5 | **315.8 ms** | Warm cached embedder |

---

## 7. Reproducibility Instructions

```powershell
# Activate virtual environment
.\.venv\Scripts\Activate.ps1

# Run full automated test suite (28 backend tests)
pytest -v

# Re-run exact benchmark and regenerate JSON, CSV, and summary.md
python -m evaluation.run --dataset evaluation/datasets/benchmark_qa.jsonl
```
