"""Tests for the hybrid retriever."""

from __future__ import annotations

from app.core.retriever import HybridRetriever


def test_hybrid_retriever_returns_top_k_for_semantic_query(populated_collection):
    retriever = HybridRetriever(populated_collection)
    results = retriever.retrieve("how do I download datasets?", top_k=2)

    assert 1 <= len(results) <= 2
    titles = {r["metadata"].get("title") for r in results}
    assert "Export" in titles


def test_hybrid_retriever_finds_exact_keyword_via_bm25(populated_collection):
    """Dense embeddings can miss exact-token matches (e.g. abbreviations).
    BM25 should rescue these via RRF fusion."""
    retriever = HybridRetriever(populated_collection)
    results = retriever.retrieve("PaymentBatch", top_k=2)
    titles = {r["metadata"].get("title") for r in results}
    assert "Payments" in titles


def test_hybrid_retriever_respects_metadata_filter(populated_collection):
    retriever = HybridRetriever(populated_collection)
    results = retriever.retrieve(
        "authentication tokens", top_k=3, where={"source_type": "confluence"}
    )
    assert results
    assert all(r["metadata"].get("source_type") == "confluence" for r in results)


def test_dense_strategy_falls_back_when_bm25_unavailable(monkeypatch, populated_collection):
    from app.core import config

    monkeypatch.setattr(config.settings, "retrieval_strategy", "dense")
    retriever = HybridRetriever(populated_collection)
    results = retriever.retrieve("payments", top_k=1)
    assert results
    assert "score" in results[0]["metadata"]


def test_retriever_refresh_picks_up_new_documents(populated_collection):
    retriever = HybridRetriever(populated_collection)

    populated_collection.upsert(
        ids=["doc-monitoring-1"],
        documents=["Prometheus scrapes metrics every 15 seconds via the /metrics endpoint."],
        metadatas=[
            {"source": "docs/monitoring.md", "title": "Monitoring", "source_type": "markdown"}
        ],
    )
    retriever.refresh()

    results = retriever.retrieve("Prometheus scrape interval", top_k=1)
    assert results
    assert results[0]["metadata"].get("title") == "Monitoring"
