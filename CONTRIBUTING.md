# Contributing to PureGPT

Thanks for considering a contribution. PureGPT is a small, focused codebase
intentionally kept easy to fork and modify.

## Quick-start dev loop

```bash
# 1. Clone & install the dev extras
git clone https://github.com/<you>/puregpt.git
cd puregpt
python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

# 2. Install pre-commit hooks
pre-commit install

# 3. Run the test suite (no Ollama / network needed)
pytest

# 4. Lint / format
ruff check .
ruff format .
mypy app
```

## Running the stack locally

```bash
cp .env.example .env
# Ingest a sample corpus
python scripts/ingest_data.py
# Boot the API
uvicorn app.main:app --reload
# In another shell — launch the UI
streamlit run app/ui.py
```

(Or `docker compose up -d` for the full container stack.)

## Project layout

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Short version:

```
app/
├── core/                  # config, logging, llm, vector store, retriever, memory
├── data_ingestion/        # loaders + chunking + ingestion manifest
├── main.py                # FastAPI app
└── ui.py                  # Streamlit UI
scripts/                   # ingest, evaluate
tests/                     # unit + integration tests + fakes
docs/                      # architecture, improvements, ADRs
```

## Conventions

- **Python ≥ 3.10**, formatted with `ruff format` (line length 100).
- **Imports**: stdlib → third-party → first-party, separated by blank lines (`ruff` handles this).
- **Type hints**: required on new public functions. `mypy app` should not regress.
- **Tests**: every PR should add or update tests. Aim for fast (<1 s/test); use
  the existing `FakeLLM` rather than calling Ollama in the test suite.
- **Commits**: [Conventional Commits](https://www.conventionalcommits.org/) — `feat:`,
  `fix:`, `docs:`, `test:`, `refactor:`, `chore:`, `ci:`.
- **Secrets**: never. `gitleaks` runs as a pre-commit hook; CI rejects pushes
  that contain real tokens.

## Adding a new document source

1. Create `app/data_ingestion/<source>_loader.py` exposing a
   `load_<source>_documents() -> list[Document]` function.
2. Tag each returned `Document` with metadata: at minimum `source`, `title`,
   and `source_type` (e.g. `"jira"`, `"notion"`, `"github"`).
3. Wire it into `scripts/ingest_data.py`.
4. Add a unit test that asserts metadata shape.

## Adding a new retrieval strategy

The retriever lives behind a single `HybridRetriever.retrieve(query, top_k, where)`
contract. To add MMR, a cross-encoder re-ranker, or a different fusion method:

1. Either extend `HybridRetriever._hybrid()` or introduce a sibling class.
2. Gate it on a new value of `settings.retrieval_strategy`.
3. Add a test in `tests/test_retriever.py` covering the new branch.

## Evaluating quality

Use the golden set:

```bash
python scripts/evaluate.py                # retrieval-only (fast)
python scripts/evaluate.py --ragas        # full RAGAS suite (needs Ollama)
```

Edit `tests/eval/golden.jsonl` to match your corpus. CI does not yet gate on
RAGAS — see [docs/IMPROVEMENTS.md](docs/IMPROVEMENTS.md) §4.

## Pull request checklist

- [ ] Tests pass locally (`pytest`)
- [ ] `ruff check .` and `ruff format --check .` are clean
- [ ] `mypy app` does not introduce new errors
- [ ] Added/updated docs if behaviour changed
- [ ] No secrets, internal hostnames, or proprietary data in the diff
- [ ] PR description explains the *why*, not just the *what*
