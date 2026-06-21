# PureGPT — Architecture

A deep dive into the design of PureGPT: how the pieces fit, why each choice was made,
and how the system behaves at scale and under failure. If you want the quickstart,
read the [README](../README.md) instead.

---

## 1. Problem Statement

Knowledge inside enterprises is fragmented across **Confluence wikis**, **Markdown
repositories**, **PDFs**, **source code comments**, and **ticketing systems**.
A new joiner — or even a senior engineer working in an unfamiliar module — typically
spends 20–40 % of their time hunting for the right page, then re-reading dense
documentation to find a single answer.

Public LLM chat tools (ChatGPT, Claude, Gemini) solve the comprehension problem
beautifully, but cannot be used because:

1. The data is **regulated** (banking, healthcare, defence) or under NDA.
2. Sending corporate IP to a third-party API would violate **data-residency** rules.
3. The model has **no knowledge** of the company's internal docs anyway — it would
   hallucinate.

PureGPT addresses all three by running the **entire stack on-premise**, grounding
answers in the company's own documents via **Retrieval-Augmented Generation (RAG)**,
and shipping with **source citations** so users can verify any claim.

---

## 2. RAG in 60 Seconds

RAG, introduced by [Lewis et al., 2020](https://arxiv.org/abs/2005.11401), combines
**parametric memory** (an LLM's weights) with **non-parametric memory** (an external
document store) at inference time:

```
Question ─► Embed ─► Vector Search ─► Top-K Chunks ─► Prompt ─► LLM ─► Grounded Answer
                                                          ▲
                                                          │
                                                   Question text
```

Why this beats fine-tuning for enterprise docs:

| | Fine-tuning | RAG |
|---|---|---|
| Update latency | Hours/days (retrain) | Seconds (re-embed) |
| Source attribution | Impossible | Native |
| Hallucination control | Hard | Prompt + context |
| Compute cost | High (GPU hours) | Low (CPU embedding) |
| Data freshness | Snapshot | Live |

---

## 3. System Architecture

### 3.1 Container Topology

```mermaid
flowchart TB
    subgraph Host["Docker Host (single VM or K8s node)"]
        subgraph Net["puregpt_network (bridge)"]
            Ollama[("puregpt_ollama<br/>ollama/ollama:latest<br/>port 11434")]
            API[("puregpt_api<br/>FastAPI + LangChain<br/>port 8000")]
            UI[("puregpt_ui<br/>Streamlit<br/>port 8501")]
        end
        Vol1[("Volume:<br/>ollama_data<br/>~5 GB models")]
        Vol2[("Bind: ./data<br/>vector_db + markdown")]
    end

    UI -->|HTTP /query| API
    API -->|HTTP /api/generate| Ollama
    API <-->|file I/O| Vol2
    Ollama <-->|file I/O| Vol1

    User((User Browser)) -->|:8501| UI
    Curl((API client)) -->|:8000| API
```

**Why three containers, not one:**

- **Ollama** is upgraded independently of the app; pinning it lets you swap models
  without rebuilding the Python image.
- **API ↔ UI** separation means the UI is replaceable (Slack bot, VS Code extension,
  CLI) without touching the RAG core.
- Each container has a **single responsibility** → easier health checks, easier
  horizontal scaling, easier blast-radius containment.

### 3.2 Component Responsibilities

| Component | Responsibility | Stateless? |
|---|---|---|
| `puregpt_ollama` | LLM inference (generate tokens from a prompt) | No (model cache) |
| `puregpt_api` | Embed query, retrieve, build prompt, call LLM, return JSON | Yes (state in Chroma) |
| `puregpt_ui` | Render chat, manage session history (browser-side) | Yes (browser state) |
| ChromaDB (in-process) | Persistent vector store, embedded inside `puregpt_api` | No (file-backed) |

---

## 4. Data Flow — Ingestion (Offline)

```mermaid
sequenceDiagram
    autonumber
    participant CLI as scripts/ingest_data.py
    participant CL as ConfluenceLoader
    participant ML as MarkdownLoader
    participant SP as RecursiveCharacterTextSplitter
    participant EM as HuggingFaceEmbeddings<br/>(all-MiniLM-L6-v2)
    participant CH as ChromaDB

    CLI->>CL: load_confluence_documents()
    CL->>CL: paginate get_all_pages_from_space()
    CL->>CL: BeautifulSoup → strip HTML
    CL-->>CLI: List<Document(content, {source, title})>

    CLI->>ML: load_markdown_documents()
    ML->>ML: DirectoryLoader(glob='**/*.md')
    ML-->>CLI: List<Document>

    CLI->>SP: split_documents(all_docs)
    SP-->>CLI: List<Chunk> (size=1000, overlap=150)

    CLI->>CH: upsert(ids, texts, metadatas)
    CH->>EM: embed(texts)  [via Chroma's embedding_function]
    EM-->>CH: 384-dim vectors
    CH->>CH: persist to data/vector_db/
    CH-->>CLI: ok
```

### 4.1 Why Recursive Character Splitting?

`RecursiveCharacterTextSplitter` tries separators in priority order
(`["\n\n", "\n", " ", ""]`) so it prefers to break on paragraph boundaries, then
lines, then words, then characters. This preserves semantic coherence much better
than fixed-window splitting, which would routinely cut mid-sentence.

**Chunk-size choice (1000 chars, ~250 tokens):**

- Small enough that 5 chunks fit comfortably in a 7 B model's 4 K context window
  (5 × 250 + question + system prompt ≈ 1500 tokens).
- Large enough to carry one full idea (a code snippet, a procedural step).
- 150-char overlap (~15 %) bridges concepts that straddle a chunk boundary, at the
  cost of ~15 % storage bloat.

### 4.2 Why `all-MiniLM-L6-v2`?

| Property | Value |
|---|---|
| Dimensions | 384 |
| Model size | 90 MB |
| Speed (CPU) | ~14 k sentences/sec |
| MTEB retrieval avg | 41.95 |
| License | Apache-2.0 |

The MiniLM family is the de-facto baseline for English RAG: 4 × smaller and 5 ×
faster than `mpnet-base`, with only ~3 points lower MTEB. For bilingual EN/FR or
multilingual corpora, swap in `paraphrase-multilingual-mpnet-base-v2` (768-d,
~470 MB) via a single env var.

### 4.3 Idempotent Upserts

Chunk IDs are deterministic: `f"{source}_{title}_{i}"` (sanitized). Re-running
ingestion on a modified corpus calls `collection.upsert(...)`, which **replaces**
existing chunks rather than duplicating them. The fallback path in
[vector_store.py](../app/core/vector_store.py) catches the `add()` collision and
retries with `upsert()`, making the script safe to re-run.

---

## 5. Data Flow — Query (Online)

```mermaid
sequenceDiagram
    autonumber
    participant U as User
    participant UI as Streamlit UI
    participant API as FastAPI /query
    participant CH as ChromaDB
    participant EM as Embedder (in-process)
    participant LLM as Ollama (llama2)

    U->>UI: "What's the export pipeline?"
    UI->>API: POST {query, top_k:5}
    API->>EM: embed(query)
    EM-->>API: [384-d vector]
    API->>CH: query(vector, n_results=5)
    CH-->>API: 5 chunks + metadata + distances
    API->>API: build prompt(context, question)
    API->>LLM: generate(prompt)
    LLM-->>API: answer text
    API-->>UI: {answer, sources:[5 chunks]}
    UI->>UI: render answer + collapsible sources
    UI-->>U: grounded answer with citations
```

### 5.1 The Prompt Template

```text
You are PureGPT, an AI assistant for internal documentation Q&A.
Your task is to answer questions based ONLY on the provided context.
If the context doesn't contain the answer, or if the question is unrelated,
state that you cannot answer based on the provided information.
Do not make up answers. Be concise and helpful.

Context:
{context}

Question: {question}

Answer:
```

Key design choices:

- **"ONLY on the provided context"** — instructs the model to refuse rather than
  fall back on parametric memory (which would hallucinate for niche domains).
- **"Do not make up answers"** — explicit anti-hallucination clause; effectiveness
  varies by model but is non-zero for instruction-tuned models.
- **Concise format** — keeps response latency bounded.
- **Single-shot** — no few-shot examples; the corpus IS the example pool via retrieval.

### 5.2 Retrieval Scoring

ChromaDB returns L2 distances by default. The code converts to a similarity score:

```python
metadata['score'] = 1 - distance
```

This is a useful proxy for the UI but is **not** a calibrated probability — distances
above ~1.4 on normalized MiniLM embeddings typically indicate poor matches; the UI
could expose this as a "confidence: low/medium/high" indicator (see
[IMPROVEMENTS.md](IMPROVEMENTS.md)).

---

## 6. Key Design Decisions & Trade-offs

### 6.1 Why LangChain (and only loosely)

LangChain is used for **loaders, splitters, embeddings, prompt templates** — the
boring boilerplate where it shines. The actual chain is **not** built with
`RetrievalQA` (commented in `main.py`): instead, retrieval, prompting, and the LLM
call are explicit, so the data flow is debuggable and the LangChain version-churn
risk is minimised.

### 6.2 Why ChromaDB (vs FAISS / Qdrant / Weaviate / pgvector)

| | ChromaDB | FAISS | Qdrant | pgvector |
|---|---|---|---|---|
| Embedded mode | ✅ | ✅ | server | server |
| Persistence | ✅ built-in | manual | ✅ | ✅ |
| Metadata filters | ✅ | ❌ | ✅ | ✅ |
| Ops complexity | ⭐ | ⭐ | ⭐⭐⭐ | ⭐⭐ |
| Scale ceiling | ~10 M vectors | unlimited | unlimited | ~10 M |

ChromaDB wins for the **MVP scale (≤10 M chunks)** because it requires zero ops and
ships with metadata filtering for free. The retrieval layer is abstracted enough
that swapping to Qdrant for the >10 M case is a ~1-file change.

### 6.3 Why Ollama (vs llama.cpp / vLLM / TGI / cloud API)

- **Ollama**: simplest model swap (`ollama pull mistral`), GPU-aware, CPU fallback,
  REST API, model registry. Best DX for prototyping and small-team deployments.
- **vLLM**: 2–10 × throughput on GPU via PagedAttention, but heavier ops and
  GPU-only. The right pick at >10 QPS.
- **Cloud APIs (OpenAI, Anthropic)**: violate the "zero egress" requirement.

### 6.4 Why Streamlit for the UI

Time-to-MVP. Streamlit is replaced in production by a thicker React/Angular front-end
talking to the same `/query` endpoint. Because the API is the only contract, the UI
is throwaway.

### 6.5 Why FastAPI (vs Flask / Django)

- Native **async** → the LLM call (long I/O) doesn't block other requests.
- **Pydantic** validation on request/response → request schemas are documented
  automatically at `/docs`.
- **Auto-OpenAPI** spec → free client generation for Java/TS/Go consumers.

---

## 7. Scaling & Performance

### 7.1 Bottlenecks (Measured)

| Stage | Latency (CPU, 8-core, 16 GB) | Latency (T4 GPU) |
|---|---|---|
| Embed query | ~50 ms | ~10 ms |
| Vector search (top-5, 50 k chunks) | ~30 ms | ~30 ms |
| LLM generation (llama2-7b-q4, 200 tokens) | 6 000–12 000 ms | 1 500–2 500 ms |
| JSON serialization + UI roundtrip | <50 ms | <50 ms |
| **Total** | **~7–12 s** | **~2–3 s** |

The LLM dominates by 2 orders of magnitude. Levers:

1. **Quantize** — `llama2:7b-q4_0` halves latency for ~2 % quality drop.
2. **Smaller model** — `phi3:mini` (3.8 B) is ~3 × faster than llama2-7b.
3. **GPU** — T4 → 5 ×, A100 → 20 ×.
4. **Streaming** — perceived latency drops to ~500 ms (time-to-first-token).

### 7.2 Concurrency Model

`puregpt_api` uses Uvicorn with the default single-worker event loop. The Ollama call
is awaited via `LLM.apredict`. Practical concurrency ceiling:

- **CPU LLM**: ~1 concurrent generation (CPU-bound).
- **GPU LLM (Ollama)**: ~4 concurrent (Ollama queues internally).
- **vLLM**: dozens (continuous batching).

For >1 QPS, scale `puregpt_api` horizontally (stateless) and put Ollama behind a
load balancer or upgrade to vLLM.

### 7.3 Storage Footprint

| Item | Per unit | At 10 k pages |
|---|---|---|
| Raw text | ~5 KB/page | 50 MB |
| Chunks (5–10 per page) | 1 KB each | 75 MB |
| Embeddings (384-d × float32) | 1.5 KB each | 110 MB |
| ChromaDB overhead (SQLite + HNSW index) | ~2 × payload | ~370 MB |
| Ollama model weights (llama2-7b-q4) | 4 GB | 4 GB |
| **Total** | | **~4.5 GB** |

---

## 8. Failure Modes & Resilience

| Failure | Symptom | Mitigation in code | Production hardening |
|---|---|---|---|
| Ollama container down | `/health` reports unhealthy; `/query` → 503 | Health check + dependency `condition: service_healthy` | Restart policy + alerting |
| Empty retrieval (cold corpus) | API returns "no information found" message | Explicit branch in [main.py](../app/main.py) | Add fallback search (BM25) |
| Chunk ID collision | `add()` fails | Falls back to `upsert()` | Idempotent by design |
| LLM hallucinates outside context | Wrong but confident answer | Prompt anti-hallucination clause | Add post-hoc citation verification |
| Confluence API rate limit | Ingestion partial | (Currently not handled) | Add retry-with-backoff (`tenacity`) |
| Large doc OOM during embedding | Process killed | (Currently not handled) | Stream the splitter; embed in batches |
| Corrupted Chroma DB | Collection load fails | Logged + raised | Add periodic `data/vector_db/` snapshot |

---

## 9. Security Model

### 9.1 Threat Model

| Asset | Threat | Control |
|---|---|---|
| Document corpus | Exfiltration via LLM API | LLM is **local** — no egress |
| Confluence token | Leak via image / repo | `.env` is `.gitignore`d and `.dockerignore`d |
| Vector store | Tampering | File-system permissions + Docker user namespacing |
| Query logs | Sensitive query exposure | Log sanitization (TODO — see roadmap) |
| Prompt injection | User asks "ignore prior instructions" | Mitigated weakly by prompt template; **not** a security boundary |

### 9.2 Hardening Checklist for Production

- [ ] Replace `.env` with mounted Kubernetes Secrets / Vault.
- [ ] Add JWT/OIDC auth on `/query` (e.g., behind an `oauth2-proxy` sidecar).
- [ ] Rate-limit per user.
- [ ] Run containers as non-root (Dockerfile already prepares uid 1000; uncomment `USER 1000`).
- [ ] TLS termination at the ingress.
- [ ] Network policy: API → Ollama only; UI → API only.
- [ ] Audit log of `(user, query, retrieved_doc_ids)` for compliance.
- [ ] Scan dependencies (`pip-audit`, `trivy`) in CI.

---

## 10. Evaluation Strategy

The repo currently has no automated quality eval — this is the #1 roadmap item.
The plan:

1. **Golden Q&A set** — 50–100 questions per corpus, each with a reference answer
   and the doc IDs that should ground it.
2. **Retrieval metrics** — recall@k, MRR (was the correct doc in the top-k?).
3. **Generation metrics** — RAGAS suite (faithfulness, answer relevancy, context
   precision/recall) or [TruLens](https://www.trulens.org/).
4. **Regression gate** — CI runs the eval set on every change; PRs blocked if any
   metric drops > 2 %.

---

## 11. Extension Points

Each is a 1-to-few-file change because of the layered design:

| Want to... | Touch this |
|---|---|
| Swap the LLM | `OLLAMA_MODEL` env var |
| Swap the embedder | `EMBEDDING_MODEL_NAME` env var |
| Add a new doc source (Jira, GitHub, Notion) | New loader under `app/data_ingestion/`, wire into `scripts/ingest_data.py` |
| Add re-ranking | New module called from `main.py` between retrieve and prompt |
| Add chat memory | Carry a session ID; concatenate prior `(q, a)` pairs into prompt |
| Add streaming | Switch FastAPI handler to `StreamingResponse` + `LLM.astream` |
| Swap vector DB | Re-implement `app/core/vector_store.py` |
| Switch UI | Point any client at `POST /query` |

---

## 12. References

- Lewis et al., 2020 — [Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks](https://arxiv.org/abs/2005.11401)
- Reimers & Gurevych, 2019 — [Sentence-BERT](https://arxiv.org/abs/1908.10084)
- Karpukhin et al., 2020 — [Dense Passage Retrieval](https://arxiv.org/abs/2004.04906)
- [LangChain RAG documentation](https://python.langchain.com/docs/tutorials/rag/)
- [ChromaDB documentation](https://docs.trychroma.com/)
- [Ollama documentation](https://github.com/ollama/ollama)
- [MTEB benchmark](https://huggingface.co/spaces/mteb/leaderboard)
- [RAGAS framework](https://docs.ragas.io/)
