"""Lightweight evaluation harness for PureGPT.

Two modes:

* **Default (retrieval-only)** — measures recall@k and MRR against a golden
  Q&A set without spinning up an LLM. Fast, deterministic, no API cost.
* **--ragas** — additionally runs the RAGAS metrics
  (faithfulness, answer relevancy, context precision/recall). Requires the
  ``eval`` extras: ``pip install -e '.[eval]'`` and a working Ollama.

Usage::

    python scripts/evaluate.py                  # retrieval metrics
    python scripts/evaluate.py --ragas          # add RAGAS metrics
    python scripts/evaluate.py --golden tests/eval/golden.jsonl
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any

sys.path.append(str(Path(__file__).resolve().parents[1]))

from app.core import vector_store
from app.core.logging_config import configure_logging
from app.core.retriever import HybridRetriever

logger = logging.getLogger(__name__)

DEFAULT_GOLDEN = Path("tests/eval/golden.jsonl")


def _load_golden(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(f"Golden set not found: {path}")
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("//"):
            rows.append(json.loads(line))
    return rows


def _eval_retrieval(retriever: HybridRetriever, golden: list[dict[str, Any]], top_k: int) -> dict:
    """Compute recall@k and MRR over the golden set."""
    recalls: list[float] = []
    mrrs: list[float] = []

    for row in golden:
        expected_sources = set(row.get("expected_sources", []))
        if not expected_sources:
            continue
        results = retriever.retrieve(row["question"], top_k=top_k)
        retrieved_sources = [r["metadata"].get("source", "") for r in results]
        hits = [s for s in retrieved_sources if s in expected_sources]
        recalls.append(1.0 if hits else 0.0)

        first_hit_rank = next(
            (i + 1 for i, s in enumerate(retrieved_sources) if s in expected_sources),
            None,
        )
        mrrs.append(1.0 / first_hit_rank if first_hit_rank else 0.0)

    n = max(len(recalls), 1)
    return {
        "n_questions": len(recalls),
        f"recall@{top_k}": sum(recalls) / n,
        "mrr": sum(mrrs) / n,
    }


def _eval_ragas(
    retriever: HybridRetriever, golden: list[dict[str, Any]], top_k: int
) -> dict[str, float]:
    """Run RAGAS metrics. Requires the `eval` extras AND a live Ollama."""
    try:
        from datasets import Dataset
        from langchain_community.embeddings import HuggingFaceEmbeddings
        from langchain_community.llms import Ollama
        from ragas import evaluate
        from ragas.metrics import (
            answer_relevancy,
            context_precision,
            context_recall,
            faithfulness,
        )
    except ImportError as exc:  # pragma: no cover - optional path
        raise SystemExit("RAGAS not installed. Run: pip install -e '.[eval]'") from exc

    from app.core.config import settings
    from app.core.llm_service import get_llm  # noqa: F401  ensures config loaded

    questions: list[str] = []
    contexts: list[list[str]] = []
    ground_truths: list[str] = []
    answers: list[str] = []

    llm = Ollama(base_url=settings.ollama_base_url, model=settings.ollama_model)

    for row in golden:
        results = retriever.retrieve(row["question"], top_k=top_k)
        chunks = [r["page_content"] for r in results]
        prompt = (
            "Answer the question using ONLY the context. If insufficient, say so.\n\n"
            f"Context:\n{chr(10).join(chunks)}\n\n"
            f"Question: {row['question']}\n\nAnswer:"
        )
        questions.append(row["question"])
        contexts.append(chunks)
        ground_truths.append(row.get("reference_answer", ""))
        answers.append(llm.invoke(prompt).strip())

    ds = Dataset.from_dict(
        {
            "question": questions,
            "contexts": contexts,
            "answer": answers,
            "ground_truth": ground_truths,
        }
    )

    result = evaluate(
        ds,
        metrics=[faithfulness, answer_relevancy, context_precision, context_recall],
        llm=llm,
        embeddings=HuggingFaceEmbeddings(model_name=settings.embedding_model_name),
    )
    return {k: round(float(v), 4) for k, v in result.items() if isinstance(v, (int, float))}


def main() -> int:
    configure_logging()
    parser = argparse.ArgumentParser(description="Evaluate PureGPT against a golden set.")
    parser.add_argument("--golden", type=Path, default=DEFAULT_GOLDEN)
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--ragas", action="store_true", help="Also run RAGAS metrics.")
    args = parser.parse_args()

    golden = _load_golden(args.golden)
    logger.info("Loaded %d golden questions from %s.", len(golden), args.golden)

    collection = vector_store.get_or_create_collection()
    if collection.count() == 0:
        logger.error("Vector store is empty. Run `python scripts/ingest_data.py` first.")
        return 1

    retriever = HybridRetriever(collection)
    retrieval_metrics = _eval_retrieval(retriever, golden, args.top_k)
    print(json.dumps({"retrieval": retrieval_metrics}, indent=2))

    if args.ragas:
        ragas_metrics = _eval_ragas(retriever, golden, args.top_k)
        print(json.dumps({"ragas": ragas_metrics}, indent=2))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
