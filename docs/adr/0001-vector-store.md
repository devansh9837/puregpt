# 0001 — Vector store choice (ChromaDB)

**Status**: Accepted
**Date**: 2025-09-15

## Context

PureGPT must persist embeddings for a corpus of ≤ a few million chunks on a
single host (laptop / single VM / single Kubernetes pod). The vector store is
on the hot path for every query, so latency matters; but ops complexity
matters more — the project's value proposition is "one `docker compose up`".

## Decision

Use **ChromaDB** in its embedded ``PersistentClient`` mode, with cosine
similarity and the default HNSW index.

## Consequences

- **Pros**
  - Zero ops — no separate server, no schema migrations.
  - File-backed persistence survives container restarts; the data directory is
    a single volume mount.
  - Native metadata filtering, used by the `/query` endpoint's `filters` param.
  - Pluggable embedding function (we use Sentence-Transformers).
- **Cons**
  - Embedded mode is single-process. Horizontal scaling of the API requires
    moving to Chroma's server mode or migrating to Qdrant / Weaviate.
  - HNSW indices are rebuilt in memory on first use, which is fine at our scale
    but would not be at 10⁸ vectors.

## Alternatives considered

| Option | Verdict |
|---|---|
| **FAISS** (Meta) | Faster at huge scale, but no persistence or metadata out of the box. |
| **Qdrant** | Excellent server, but adds a fourth container — violates the "one compose file" goal. |
| **pgvector** | Adds a Postgres dependency; pays off only when you already have Postgres. |
| **Weaviate** | Heavier ops; richer features we don't need yet. |

Migration path: the `app.core.vector_store` and `app.core.retriever` modules
are the only callers of ChromaDB. A swap is a 2-file change.
