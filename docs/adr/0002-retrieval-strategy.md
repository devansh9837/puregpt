# 0002 — Retrieval strategy (hybrid BM25 + dense, RRF fusion)

**Status**: Accepted
**Date**: 2025-10-02

## Context

Dense embeddings (Sentence-Transformers) handle paraphrases and synonyms well
but routinely miss rare exact tokens — error codes (`ERR_5042`), API names
(`PaymentBatch`), acronyms (`OIDC`, `SSO`). Sparse retrieval (BM25) is the
mirror image: great at exact tokens, blind to semantics.

Empirically, RAG systems that combine the two outperform either alone by
10–25 % on recall@5 across enterprise-doc corpora.

## Decision

Implement **hybrid retrieval** with Reciprocal Rank Fusion (Cormack et al.,
SIGIR 2009):

1. Retrieve `4 × top_k` dense candidates from ChromaDB.
2. Retrieve `4 × top_k` sparse candidates from an in-memory BM25 (`rank-bm25`).
3. Fuse the two ranked lists: ``score(d) = Σ 1 / (k + rank_i(d))`` with k=60.
4. Return the top-k after fusion.

The strategy is configurable via `RETRIEVAL_STRATEGY={"dense","hybrid"}` so
benchmarks can compare them.

## Consequences

- **Pros**
  - Catches exact-token queries the dense embedder misses.
  - Strategy-agnostic scoring (RRF needs only ranks, not calibrated scores).
  - The BM25 index is in-process and rebuilt at startup — no extra service.
- **Cons**
  - Doubles candidate-pool I/O on Chroma (4 × top_k instead of top_k).
  - In-memory BM25 grows with corpus size; ~50 MB per 100 k chunks. Fine
    today; would need a sparse index server (e.g. Elasticsearch) at 10 M.
  - Index rebuild on startup adds ~2 s per 100 k chunks.

## Alternatives considered

| Option | Why not |
|---|---|
| Dense-only | Simpler, but worse recall on technical / acronym-heavy corpora. |
| BM25-only | No semantic generalisation. |
| Re-ranking with cross-encoder | A natural next step (see IMPROVEMENTS §1.2); RRF first, re-ranker on top later. |
| Vector-store-native hybrid (e.g. Weaviate's BM25+vector) | Locks us to that store. |
