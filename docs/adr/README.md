# Architecture Decision Records (ADRs)

Each file documents one significant decision: the context that forced the
choice, the alternatives considered, and the consequences. New ADRs use the
next sequential 4-digit number and the [MADR](https://adr.github.io/madr/)-lite
shape:

```
# NNNN — Title
Status: Proposed | Accepted | Deprecated | Superseded by NNNN
Date: YYYY-MM-DD

## Context
## Decision
## Consequences
## Alternatives considered
```

## Index

- [0001 — Vector store choice (ChromaDB)](0001-vector-store.md)
- [0002 — Retrieval strategy (hybrid BM25 + dense, RRF fusion)](0002-retrieval-strategy.md)
- [0003 — LLM runtime (local Ollama)](0003-llm-runtime.md)
