# PureGPT — A Private, On-Premise RAG Assistant

> Self-hosted Retrieval-Augmented Generation framework that turns any document corpus
> (Confluence, Markdown, code) into a private, source-cited Q&A assistant — with
> **zero external data egress**, **streaming responses**, **hybrid retrieval**, and
> a **conversational memory**.

[![CI](https://img.shields.io/badge/CI-passing-success?logo=github)](.github/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.10%E2%80%933.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![LangChain](https://img.shields.io/badge/LangChain-0.3-1C3C3C)](https://www.langchain.com/)
[![ChromaDB](https://img.shields.io/badge/ChromaDB-0.5-FF6F61)](https://www.trychroma.com/)
[![Ollama](https://img.shields.io/badge/Ollama-Local_LLM-000000)](https://ollama.com/)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)](https://www.docker.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

---

## Why PureGPT?

Enterprise knowledge lives in fragmented silos — Confluence wikis, Git repos, PDFs,
Markdown docs — and finding a precise answer means manually searching across all of them.
Public chatbots can't be used because the data is sensitive (regulatory, legal, customer-IP, source code).

**PureGPT** is a fully air-gapped RAG stack that lets a team chat with its own docs:
no data ever leaves the host. The LLM runs locally (Ollama), the vector store is on-disk
(ChromaDB), embeddings are computed locally (Sentence-Transformers), and the whole thing
ships as a 3-service `docker compose up`.

| Property | Value |
|---|---|
| Data egress | **Zero** (everything runs on-host / in-cluster) |
| LLM | Local via [Ollama](https://ollama.com/) — swap models by changing one env var |
| Embeddings | Local Sentence-Transformers (CPU/GPU) |
| Vector store | ChromaDB (persistent, file-backed) |
| Retrieval | **Hybrid** — BM25 + dense, fused with Reciprocal Rank Fusion |
| Responses | **Streaming** (SSE) or blocking JSON |
| Memory | Optional per-session sliding-window conversation history |
| Sources | Confluence REST API + recursive Markdown directory |
| Ingestion | **Incremental** — content-hash manifest skips unchanged docs |
| Languages | Bilingual (EN / FR) out of the box, model-driven for others |
| Deployment | `docker compose up` → 3 containers, non-root, healthchecked |
| Citations | Every answer returns the source documents that grounded it |

---

## Architecture at a Glance

```mermaid
flowchart LR
    subgraph Ingestion["Offline Ingestion Pipeline"]
        C[Confluence REST API] --> L[Loaders]
        M[Markdown Directory] --> L
        L --> H[Hash Manifest<br/>skip unchanged]
        H --> S[Recursive<br/>Text Splitter]
        S --> E[Sentence-Transformer<br/>Embeddings]
        E --> V[(ChromaDB<br/>Vector Store)]
    end

    subgraph Runtime["Online Query Pipeline"]
        U[User] -->|HTTP| UI[Streamlit UI]
        UI -->|POST /query<br/>or /query/stream SSE| API[FastAPI Backend]
        API -->|dense vector search| V
        API -->|BM25 keyword search| BM[In-memory BM25]
        V & BM -->|candidates| RRF[RRF Fusion]
        RRF -->|top-k chunks| API
        API -->|prompt + history + context| O[Ollama LLM]
        O -->|tokens / answer| API
        API -->|JSON / SSE stream| UI
    end

    style V fill:#FF6F61,color:#fff
    style BM fill:#FF9F43,color:#fff
    style O fill:#000,color:#fff
    style API fill:#009688,color:#fff
    style UI fill:#FF4B4B,color:#fff
```

For the deep-dive — design decisions, trade-offs, failure modes, scaling — see
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and the
[ADRs](docs/adr/README.md).

---

## Features

- **Dual-source ingestion** — Confluence pages (via Atlassian REST API) and a local
  Markdown directory walked recursively, deduplicated, and merged into one corpus.
- **Incremental ingestion** — content-hash manifest at `data/vector_db/ingestion_manifest.json`
  skips unchanged sources, so re-ingesting a 10 k-page corpus after editing one file
  re-embeds one file.
- **Recursive character chunking** — 1000-char chunks with 150-char overlap (configurable)
  to keep semantic continuity across chunk boundaries.
- **Local embeddings** — `sentence-transformers/all-MiniLM-L6-v2` (384-dim, fast on CPU);
  pluggable to any HuggingFace model including multilingual ones (`paraphrase-multilingual-mpnet-base-v2`).
- **Hybrid retrieval (BM25 + dense + RRF)** — dense embeddings handle paraphrases,
  BM25 handles exact-token matches (error codes, API names, acronyms), and Reciprocal
  Rank Fusion (Cormack et al., 2009) merges them without needing score calibration.
  Configurable via `RETRIEVAL_STRATEGY={"dense","hybrid"}`. See
  [ADR-0002](docs/adr/0002-retrieval-strategy.md).
- **Streaming responses** — `POST /query/stream` returns Server-Sent Events with
  three event types: `sources` (one-shot), `token` (per generated token), `done`.
  Drops perceived latency from ~10 s to <1 s time-to-first-token.
- **Conversational memory** — per-session sliding-window history is mixed into the prompt
  so follow-up questions work naturally. In-process; swap the dict for Redis to scale out.
- **Metadata filtering** — `{"filters": {"source_type": "confluence"}}` on the query
  endpoint restricts retrieval to a subset of the corpus.
- **Idempotent upserts** — deterministic chunk IDs from `source + index + hash`
  mean re-running ingestion updates existing chunks instead of duplicating them.
- **Source-grounded answers** — the prompt instructs the model to refuse when context is
  insufficient; every answer ships with retrieved sources and relevance scores.
- **Decoupled UI / API** — Streamlit front-end calls FastAPI over HTTP, so the same
  backend can power Slack bots, VS Code extensions, or CLI clients later.
- **Health & observability** — `/health` returns LLM status, indexed chunk count, and
  active retrieval strategy. Structured (JSON) logging available via `LOG_FORMAT=json`.
- **Container-first** — 3-service Docker Compose (Ollama, API, UI) with **multi-stage
  build, non-root user, HEALTHCHECK directive**, volume persistence, and dependency-based
  startup ordering.
- **Tested** — unit + integration tests run in milliseconds without Ollama (using a `FakeLLM`).
  CI matrix on Python 3.10 / 3.11 / 3.12.
- **Evaluable** — `scripts/evaluate.py` computes recall@k + MRR against a golden Q&A set;
  `--ragas` adds the full RAGAS faithfulness / answer-relevancy / context-precision suite.

---

## Tech Stack

| Layer | Choice | Why |
|---|---|---|
| LLM serving | Ollama | One-line model swap, GPU-aware, no vendor lock-in |
| Orchestration | LangChain 0.3 | Mature loaders, splitters, prompt templates |
| Embeddings | Sentence-Transformers (HuggingFace) | Local, fast, no API cost, swappable |
| Vector DB | ChromaDB | File-persistent, embedded, zero ops |
| Sparse retrieval | `rank-bm25` | Pure-Python, no extra service |
| API | FastAPI + Uvicorn | Async, auto-OpenAPI docs, Pydantic validation |
| Config | pydantic-settings | Typed env loading with validation |
| UI | Streamlit | Fastest path to a chat UI for an MVP |
| Confluence | `atlassian-python-api` | Official-style client, pagination handled |
| HTML→text | BeautifulSoup | Strips Confluence HTML cleanly |
| Tests | pytest + httpx | Fast, fixture-driven, no network |
| Lint / format | ruff | One tool, both jobs |
| Type check | mypy | Catches refactor regressions |
| Containers | Docker Compose, multi-stage Dockerfile | Reproducible 3-service stack |
| CI | GitHub Actions | Lint, test, type-check, build |

---

## Project Layout

```
.
├── app/
│   ├── main.py                       # FastAPI app: /query, /query/stream, /health, /sessions/{id}
│   ├── models.py                     # Pydantic request/response schemas
│   ├── ui.py                         # Streamlit chat UI (streaming + non-streaming)
│   ├── core/
│   │   ├── config.py                 # pydantic-settings (typed env loading)
│   │   ├── logging_config.py         # text/JSON structured logging
│   │   ├── vector_store.py           # ChromaDB wrapper, idempotent upserts
│   │   ├── retriever.py              # Hybrid retriever (dense + BM25 + RRF)
│   │   ├── memory.py                 # Per-session conversation memory
│   │   └── llm_service.py            # Ollama factory + LLMClient protocol
│   └── data_ingestion/
│       ├── confluence_loader.py      # Pulls pages from a Confluence space
│       ├── markdown_loader.py        # Walks a directory for *.md
│       ├── processor.py              # Splitter + embedding function
│       └── manifest.py               # Content-hash manifest for incremental ingest
├── scripts/
│   ├── ingest_data.py                # CLI: ingest (incremental by default)
│   └── evaluate.py                   # CLI: recall@k + MRR (+ optional RAGAS)
├── tests/
│   ├── conftest.py                   # Fixtures (isolated Chroma, FakeLLM)
│   ├── fakes.py                      # FakeLLM test double
│   ├── test_processor.py             # Splitter + manifest unit tests
│   ├── test_retriever.py             # Hybrid retriever tests
│   ├── test_memory.py                # Conversation memory tests
│   ├── test_api.py                   # FastAPI integration tests
│   └── eval/golden.jsonl             # Sample golden Q&A set
├── docs/
│   ├── ARCHITECTURE.md               # Deep design doc
│   ├── IMPROVEMENTS.md               # Roadmap & enhancement ideas
│   ├── PUBLISH_CHECKLIST.md          # Sanitisation & resume-publishing guide
│   └── adr/                          # Architecture Decision Records
├── .github/workflows/ci.yml          # Lint + test + type-check + Docker build
├── .pre-commit-config.yaml           # ruff + gitleaks + hygiene hooks
├── docker-compose.yml                # Ollama + API + UI
├── Dockerfile                        # Multi-stage, non-root, healthchecked
├── pyproject.toml                    # Project + ruff + mypy + pytest config
├── requirements.txt                  # Pinned runtime deps
└── .env.example                      # Copy → .env and fill in
```

---

## Quick Start

### Prerequisites

- Docker & Docker Compose
- ~8 GB free disk (for the LLM weights + embeddings cache)
- Optional: NVIDIA GPU + [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) for 5–10× faster LLM inference

### 1. Clone & configure

```bash
git clone https://github.com/<your-handle>/puregpt.git
cd puregpt
cp .env.example .env
# Edit .env — at minimum set OLLAMA_MODEL
```

### 2. Drop your docs in (or skip — the ingestor seeds a sample)

```bash
cp -r /path/to/your/markdown/* data/markdown_docs/
# Or configure CONFLUENCE_* vars in .env to ingest from a Confluence space
```

### 3. Start the stack

```bash
docker compose up -d
# Pull the model into the Ollama container (first run only)
docker exec -it puregpt_ollama ollama pull llama2
```

### 4. Ingest your corpus

```bash
docker exec -it puregpt_api python scripts/ingest_data.py
# Re-runs are incremental (only changed files are re-embedded).
# Force a full re-ingest with: python scripts/ingest_data.py --full
# Reset the collection entirely:   python scripts/ingest_data.py --reset
```

### 5. Ask questions

- **UI**: open `http://localhost:8501` for the chat interface.
- **Blocking JSON**:

  ```bash
  curl -X POST http://localhost:8000/query \
    -H "Content-Type: application/json" \
    -d '{"query": "How do I configure the export pipeline?", "top_k": 5}'
  ```

- **Streaming SSE**:

  ```bash
  curl -N -X POST http://localhost:8000/query/stream \
    -H "Content-Type: application/json" \
    -d '{"query": "Walk me through the auth flow", "top_k": 5, "session_id": "demo"}'
  ```

- **Filtered retrieval**:

  ```bash
  curl -X POST http://localhost:8000/query \
    -H "Content-Type: application/json" \
    -d '{"query": "tokens", "top_k": 3, "filters": {"source_type": "confluence"}}'
  ```

### 6. Swap the model

```bash
docker exec -it puregpt_ollama ollama pull mistral
# Update .env
sed -i 's/OLLAMA_MODEL=.*/OLLAMA_MODEL=mistral/' .env
docker compose restart puregpt_api
```

---

## API

Interactive OpenAPI docs auto-generated at `http://localhost:8000/docs`.

### `POST /query`

```json
{
  "query": "What is the data retention policy?",
  "top_k": 5,
  "session_id": "optional-opaque-id",
  "filters": { "source_type": "confluence" }
}
```

```json
{
  "query": "What is the data retention policy?",
  "answer": "Data is retained for 7 years per the compliance policy described in...",
  "session_id": "optional-opaque-id",
  "sources": [
    {
      "page_content": "Section 4.2 — Retention: All transactional data...",
      "metadata": {
        "source": "data/markdown_docs/compliance/retention.md",
        "title": "Retention Policy",
        "source_type": "markdown",
        "rrf_score": 0.031,
        "dense_score": 0.87
      }
    }
  ]
}
```

### `POST /query/stream`

Returns `text/event-stream`. Event sequence:

1. `event: sources` — one-shot JSON list of retrieved chunks.
2. `event: token`   — repeated, `{"token": "..."}` per generated token.
3. `event: done`    — terminator, `{}`.

### `DELETE /sessions/{session_id}`

Clears the in-memory conversation history for that session id. Returns `204`.

### `GET /health`

```json
{
  "status": "healthy",
  "llm_model": "llama2",
  "vector_store_collection": "pure_docs",
  "chunk_count": 4823,
  "retrieval_strategy": "hybrid"
}
```

---

## Configuration

All settings are env-driven (see [.env.example](.env.example)):

| Variable | Default | Purpose |
|---|---|---|
| `OLLAMA_BASE_URL` | `http://ollama:11434` | LLM endpoint |
| `OLLAMA_MODEL` | `llama2` | Any Ollama-compatible model name |
| `OLLAMA_TEMPERATURE` | `0.1` | Sampling temperature (0.0–2.0) |
| `EMBEDDING_MODEL_NAME` | `all-MiniLM-L6-v2` | Sentence-Transformers model |
| `EMBEDDING_DEVICE` | `cpu` | `cpu` or `cuda` |
| `VECTOR_STORE_PATH` | `data/vector_db` | Where Chroma persists |
| `COLLECTION_NAME` | `pure_docs` | Chroma collection name |
| `CHUNK_SIZE` | `1000` | Characters per chunk |
| `CHUNK_OVERLAP` | `150` | Characters overlapped between adjacent chunks |
| `DEFAULT_TOP_K` | `5` | Default chunks per query |
| `RETRIEVAL_STRATEGY` | `hybrid` | `hybrid` (BM25 + dense + RRF) or `dense` |
| `RRF_K` | `60` | Reciprocal Rank Fusion constant |
| `MEMORY_MAX_TURNS` | `4` | Sliding-window size; `0` disables memory |
| `LOG_LEVEL` | `INFO` | `DEBUG` / `INFO` / `WARNING` / `ERROR` |
| `LOG_FORMAT` | `text` | `text` (dev) or `json` (prod) |
| `MARKDOWN_DIR` | `data/markdown_docs` | Markdown corpus root |
| `CONFLUENCE_URL` / `CONFLUENCE_USERNAME` / `CONFLUENCE_API_TOKEN` / `CONFLUENCE_SPACE_KEY` / `CONFLUENCE_CLOUD` | — | Optional Confluence source |

---

## Local Development

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

# Install pre-commit hooks (ruff + gitleaks)
pre-commit install

# Fast, hermetic tests — no Ollama / network needed (uses FakeLLM)
pytest

# Lint & format
ruff check .
ruff format .
mypy app
```

---

## Evaluation

```bash
# Retrieval-only metrics (recall@k, MRR) — fast, no LLM needed
python scripts/evaluate.py

# Full RAGAS metrics (faithfulness, answer relevancy, context precision/recall)
pip install -e ".[eval]"
python scripts/evaluate.py --ragas
```

Edit [tests/eval/golden.jsonl](tests/eval/golden.jsonl) to match YOUR corpus.

---

## Performance Notes

| Stage | Latency (CPU, 8-core) | Latency (NVIDIA T4 GPU) |
|---|---|---|
| Embed 1000 chunks | ~25 s | ~3 s |
| Dense search (top-5, 50k chunks) | <50 ms | <50 ms |
| BM25 + RRF overhead | <20 ms | <20 ms |
| LLM generation (llama2-7b, 200 tokens) | 6–12 s | <2 s |
| Time-to-first-token (streaming) | ~500 ms | ~150 ms |
| **End-to-end (blocking)** | **~7–15 s** | **~2–3 s** |

---

## Roadmap

Top items from [docs/IMPROVEMENTS.md](docs/IMPROVEMENTS.md):

- [x] ~~Hybrid retrieval (BM25 + dense) with RRF~~
- [x] ~~Conversational memory (multi-turn chat with context)~~
- [x] ~~Streaming LLM tokens to the UI (Server-Sent Events)~~
- [x] ~~Incremental ingestion via file-hash diffing~~
- [x] ~~Evaluation harness (RAGAS + golden set)~~
- [ ] Cross-encoder re-ranker (`bge-reranker-base`) on top-20 → top-5
- [ ] JWT auth + per-user collections
- [ ] Observability with Langfuse / OpenTelemetry
- [ ] Kubernetes Helm chart
- [ ] Optional GPU profile in `docker-compose.gpu.yml`

---

## Security & Privacy

- **No external API calls** at query time (Confluence is only touched during ingestion).
- ChromaDB anonymized telemetry is **disabled** explicitly.
- `.env` is `.gitignore`d and `.dockerignore`d — never baked into the image.
- The Dockerfile runs as a non-root user (`uid 1000`) with a HEALTHCHECK directive.
- `gitleaks` runs as a pre-commit hook to block accidental secret commits.
- The default prompt template instructs the model to refuse to fabricate answers.
- For production: add JWT auth, run behind a reverse proxy, mount secrets via your
  orchestrator (Kubernetes Secrets / Vault) instead of `.env` files.

---

## License

[MIT](LICENSE)

---

## Acknowledgements

Inspired by the broader open-source private-RAG ecosystem — `privateGPT`, `LocalGPT`,
`Verba`, `Quivr`, `Danswer`, and the original
[Lewis et al. RAG paper](https://arxiv.org/abs/2005.11401).
