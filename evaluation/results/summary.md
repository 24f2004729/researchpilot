# Benchmark Run Summary (Auto-Generated)

- **Questions Evaluated**: 40
- **Corpus Chunks Indexed**: 15 (chunk_size=140, overlap=25)
- **Search Scope**: Workspace-wide across all corpus papers (no document pre-filtering)

## Configuration Comparison

| Metric | Dense Retrieval | Hybrid (RRF k=60) | Hybrid + Reranking |
| :--- | :--- | :--- | :--- |
| Recall@1 | 59.38% | 62.50% | 62.50% |
| Recall@3 | 87.50% | 75.00% | 81.25% |
| Recall@5 | 100.00% | 93.75% | 96.88% |
| MRR | 0.7380 | 0.7297 | 0.7391 |
| nDCG@5 | 0.8407 | 0.8203 | 0.8571 |
| Citation Validity | 100.0% | 100.0% | 100.0% |
| Citation Support | 100.0% | 100.0% | 100.0% |
| Answer Correctness | 78.96% | 78.25% | 78.46% |
| Abstention Accuracy | 97.50% | 95.00% | 97.50% |
| p50 Latency | 35.09 ms | 42.36 ms | 41.94 ms |
| p95 Latency | 45.46 ms | 54.13 ms | 58.36 ms |
| Est. Cost / Query | $0.000145 | $0.000146 | $0.000148 |

## Category Breakdown (Hybrid + Reranking)

| Category | Recall@5 | Answer Agreement |
| :--- | :--- | :--- |
| direct_factual | 100.0% | 86.7% |
| multi_passage | 100.0% | 81.9% |
| cross_document | 83.3% | 44.4% |
| conflicting_nuanced | 100.0% | 87.5% |
| section_specific | 100.0% | 50.0% |
| unanswerable_abstain | 100.0% | 100.0% |

## Corpus Ingestion Breakdown

| Document | Chunks | Ingestion Latency (ms) |
| :--- | :--- | :--- |
| lsm_storage_engine.txt | 4 | 14790.6 |
| raft_consensus.txt | 6 | 347.3 |
| vector_indexing_hnsw.txt | 5 | 315.8 |
