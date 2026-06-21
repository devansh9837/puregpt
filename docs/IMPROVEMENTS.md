# PureGPT — Roadmap & Improvement Ideas

This is the curated backlog of enhancements grouped by impact. Items marked
**[recruiter-magnet]** are the highest-leverage things to add before sharing
the repo, because they map directly to SDE-2/senior-level skills hiring
managers look for.

---

## 1. Retrieval Quality (biggest end-user-visible win)

### 1.1 Hybrid retrieval (BM25 + dense) **[recruiter-magnet]**
Add a sparse BM25 index alongside ChromaDB and fuse results with
[Reciprocal Rank Fusion (RRF)](https://plg.uwaterloo.ca/~gvcormac/cormacksigir09-rrf.pdf).
Dense embeddings excel at semantics; BM25 excels at exact terms (error codes,
acronyms, API names). Hybrid typically lifts recall@5 by 10–25 % on enterprise
corpora.

```python
# Sketch
from rank_bm25 import BM25Okapi
bm25 = BM25Okapi([chunk.split() for chunk in all_chunks])
sparse_scores = bm25.get_scores(query.split())
dense_scores  = chroma.query(query, n_results=20)
fused = rrf(sparse_scores, dense_scores, k=60)
```

### 1.2 Cross-encoder re-ranker **[recruiter-magnet]**
Retrieve top-20 with dense+BM25, then re-rank with `BAAI/bge-reranker-base` (a
cross-encoder that scores `(query, chunk)` jointly). Drops the top-5 precision
by another 10–15 % on most corpora at ~100 ms cost.

### 1.3 Query rewriting / HyDE
Use the LLM itself to rewrite the user query into 2–3 paraphrases, embed each,
union the results. Or use HyDE ([Hypothetical Document Embeddings](https://arxiv.org/abs/2212.10496)):
ask the LLM to draft a hypothetical answer, embed THAT, and search.

### 1.4 Metadata filtering
Pass `where={"language": "en"}` or `where={"source_type": "confluence"}` into
`collection.query()` so a French-only query never matches an English chunk.

### 1.5 MMR (Maximal Marginal Relevance)
Reduce redundancy in the top-k by penalising chunks too similar to ones already
selected — important when the same doc is split into many adjacent chunks.

---

## 2. Generation Quality

### 2.1 Conversational memory **[recruiter-magnet]**
Carry the last N `(question, answer)` pairs per session. Implement either:
- **Sliding window** (last 4 turns), or
- **Summary memory** (LLM-generated rolling summary of older turns).

Add a `session_id` to `QueryRequest`; store turns in Redis or an in-memory dict.

### 2.2 Streaming tokens **[recruiter-magnet]**
Switch the endpoint to `StreamingResponse` + `LLM.astream` to push tokens to the
UI as they're generated. Drops perceived latency from ~10 s to <1 s (time-to-first-token).

```python
@app.post("/query/stream")
async def stream_query(req: QueryRequest):
    async def event_gen():
        async for token in LLM.astream(prompt):
            yield f"data: {token}\n\n"
    return StreamingResponse(event_gen(), media_type="text/event-stream")
```

### 2.3 Few-shot prompting per domain
Inject 2–3 gold (question, context, answer) examples into the prompt for
domain-specific style/tone.

### 2.4 Citation enforcement
Post-process the answer: for each claim sentence, find the source chunk with
highest cosine similarity; if below threshold, flag as "unsupported".

---

## 3. Ingestion & Data Lifecycle

### 3.1 Incremental ingestion **[recruiter-magnet]**
Currently every run re-embeds everything. Add a manifest
(`data/vector_db/manifest.json`) storing `{source_path: sha256}` so only changed
files are re-processed.

### 3.2 Scheduled sync
A `cron` container (or a Kubernetes `CronJob`) that runs `ingest_data.py`
nightly with the incremental flag.

### 3.3 More source loaders
- GitHub repos (`langchain_community.document_loaders.GitLoader`)
- Jira issues
- Notion
- PDFs (`PyPDFLoader` / `UnstructuredPDFLoader`)
- Slack export
- Google Drive

### 3.4 Smarter splitters by content-type
- `MarkdownHeaderTextSplitter` for `.md` (respects header hierarchy)
- `PythonCodeTextSplitter` for `.py`
- `RecursiveCharacterTextSplitter.from_language(Language.HTML)` for Confluence HTML

### 3.5 Document-level deduplication
SHA-256 over normalized text; skip near-duplicates with MinHash/LSH.

---

## 4. Evaluation & Quality Gates **[recruiter-magnet]**

### 4.1 Golden Q&A set
Curate 50 questions per corpus with reference answers + expected source IDs.
Store as `tests/eval/golden.jsonl`.

### 4.2 RAGAS integration
[RAGAS](https://docs.ragas.io/) gives 4 metrics out of the box:
- **Faithfulness** (does the answer follow from context?)
- **Answer relevancy** (is the answer on-topic?)
- **Context precision** (are the right chunks ranked first?)
- **Context recall** (do retrieved chunks cover the reference answer?)

### 4.3 Regression CI
GitHub Actions job that fails if any RAGAS metric drops > 2 % on the golden set.

### 4.4 A/B harness
Parameterise (model, embedder, chunk-size, top-k) and compare runs in a markdown
report.

---

## 5. Productionisation

### 5.1 Authentication **[recruiter-magnet]**
JWT/OIDC on `/query`. Easiest: drop in `fastapi-users` or run an `oauth2-proxy`
sidecar. Per-user collections for multi-tenancy.

### 5.2 Observability
- [Langfuse](https://langfuse.com/) or [Phoenix](https://phoenix.arize.com/) for
  LLM trace logging (every query → embed → retrieve → prompt → response).
- Prometheus metrics: query latency histogram, retrieval recall, token-per-sec.
- OpenTelemetry traces across the 3 containers.

### 5.3 Caching
- Embedding cache (sha256 of text → vector) in Redis — saves re-embedding
  identical chunks on re-ingestion.
- Answer cache (sha256 of (query, top-k IDs) → answer) — saves LLM cost on
  repeated questions.

### 5.4 Kubernetes Helm chart
- Deployment per service, HorizontalPodAutoscaler on the API.
- PersistentVolumeClaim for the vector DB.
- Secret resources for Confluence creds.
- ConfigMap for the prompt template (rotatable without redeploy).

### 5.5 GPU profile
`docker-compose.gpu.yml` with the NVIDIA runtime spec for Ollama.

### 5.6 Rate limiting
`slowapi` middleware: 10 queries/min/user.

### 5.7 Graceful shutdown
FastAPI `lifespan` events to flush logs, close Chroma client cleanly.

---

## 6. UX

### 6.1 Source highlighting
Underline the exact span(s) of the source chunk that grounded each sentence of
the answer (use the cross-encoder scores from 1.2).

### 6.2 Confidence indicator
Map retrieval distance + LLM logprobs → low/medium/high confidence badge.

### 6.3 Feedback loop
👍 / 👎 on each answer, persisted. Negative feedback queues the (q, a) for
human review and potential addition to the golden set.

### 6.4 Multi-language toggle
Auto-detect query language; choose retrieval filter and an LLM prompt suffix
("Answer in French.").

### 6.5 Conversation export
"Download as Markdown" button.

---

## 7. Code Quality (cheap wins, big credibility)

### 7.1 Tests
- Unit: splitter chunk counts, loader metadata shape, prompt formatting.
- Integration: hit `/query` against an in-memory Chroma populated with 10 docs.
- Use `pytest-asyncio` for async endpoint tests.

### 7.2 Type hints + `mypy --strict`
Currently sparse; full coverage takes ~2 hours and signals seniority.

### 7.3 Pre-commit hooks
`ruff format`, `ruff check`, `mypy`, `pip-audit`. One `.pre-commit-config.yaml`.

### 7.4 Pydantic Settings
Replace the hand-rolled `Settings` class with `pydantic-settings.BaseSettings`
for typed env loading and validation.

### 7.5 Structured logging
Switch from `print` to `structlog` with JSON output → ingestible by Loki/ELK.

### 7.6 Docker hardening
- Multi-stage build (drop build deps from final image).
- Pin base image to digest (`python:3.10-slim@sha256:...`).
- Run as non-root user (uncomment `USER 1000` in `Dockerfile`).
- `HEALTHCHECK` directive in Dockerfile too.

### 7.7 CI/CD pipeline **[recruiter-magnet]**
`.github/workflows/ci.yml`:
1. Lint (ruff)
2. Test (pytest + coverage)
3. Build & push image to GHCR
4. Run RAGAS golden-set eval
5. Trivy scan
6. Auto-publish docs to GitHub Pages (mkdocs-material)

---

## 8. Documentation

### 8.1 Architecture-decision records (ADRs)
One markdown per major choice (`docs/adr/0001-vector-store.md`,
`docs/adr/0002-chunk-size.md`). Signals architectural thinking.

### 8.2 API reference auto-build
Already free via FastAPI's `/docs`; export it to `docs/api.html` in CI.

### 8.3 Example notebook
`notebooks/explore_chroma.ipynb` showing a curious developer how to inspect the
vector store, query embeddings, and trace a query end-to-end.

### 8.4 Benchmark report
`docs/BENCHMARKS.md` with measured latency/recall per model & corpus size.

---

## 9. Stretch Ideas

- **Agentic RAG**: the LLM gets retrieval as a *tool* and decides when to call
  it (multi-hop questions).
- **Graph RAG**: extract entities, build a knowledge graph, retrieve subgraphs
  instead of chunks ([Microsoft GraphRAG](https://github.com/microsoft/graphrag)).
- **Self-RAG**: model emits a "reflection token" indicating whether retrieval is
  needed at all ([paper](https://arxiv.org/abs/2310.11511)).
- **Long-context fallback**: if top-k chunks all score below threshold, fall
  back to a 128 K-context model (`llama3:70b-instruct-128k`) and stuff the
  entire candidate set.
- **Audio in / TTS out**: Whisper for voice queries, Piper for spoken answers.
- **Slack / Teams bot**: deploy `/ask` slash command pointing at `/query`.
- **VS Code extension**: highlight a function → "Explain using internal docs".

---

## Priority Order (if you only do 5 things before sharing the repo)

1. **Hybrid retrieval (1.1) + Cross-encoder re-ranker (1.2)** — measurable quality jump
2. **Streaming responses (2.2)** — the most "wow"-inducing UX upgrade
3. **Conversational memory (2.1)** — moves from Q&A to chat
4. **RAGAS evaluation harness + CI (4.2, 4.3, 7.7)** — proves you think about quality
5. **Auth + Helm chart (5.1, 5.4)** — proves you think about production
