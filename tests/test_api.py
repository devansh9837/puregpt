"""Integration tests for the FastAPI surface.

Use FastAPI's TestClient with dependency overrides that swap in a FakeLLM and a
pre-populated collection — so these tests run in milliseconds, with no Ollama.
"""

from __future__ import annotations

from fastapi.testclient import TestClient


def _build_client(populated_collection, fake_llm):
    from app.core.memory import ConversationMemory
    from app.core.retriever import HybridRetriever
    from app.main import app, get_llm, get_memory, get_retriever

    retriever = HybridRetriever(populated_collection)
    memory = ConversationMemory(max_turns=4)

    app.dependency_overrides[get_llm] = lambda: fake_llm
    app.dependency_overrides[get_retriever] = lambda: retriever
    app.dependency_overrides[get_memory] = lambda: memory

    # Health endpoint reads from app.state, so populate it too.
    app.state.llm = fake_llm
    app.state.collection = populated_collection
    app.state.retriever = retriever
    app.state.memory = memory

    return TestClient(app), memory


def test_health_reports_indexed_chunk_count(populated_collection, fake_llm):
    client, _ = _build_client(populated_collection, fake_llm)
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "healthy"
    assert body["chunk_count"] == populated_collection.count()
    assert body["retrieval_strategy"] in ("hybrid", "dense")


def test_query_returns_answer_and_sources(populated_collection, fake_llm):
    client, _ = _build_client(populated_collection, fake_llm)
    resp = client.post(
        "/query",
        json={"query": "how do I export data?", "top_k": 2},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["answer"]
    assert body["sources"]
    assert all("page_content" in s and "metadata" in s for s in body["sources"])


def test_query_with_metadata_filter(populated_collection, fake_llm):
    client, _ = _build_client(populated_collection, fake_llm)
    resp = client.post(
        "/query",
        json={
            "query": "tell me about authentication",
            "top_k": 3,
            "filters": {"source_type": "confluence"},
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["sources"]
    assert all(s["metadata"]["source_type"] == "confluence" for s in body["sources"])


def test_query_persists_history_per_session(populated_collection, fake_llm):
    client, memory = _build_client(populated_collection, fake_llm)

    r1 = client.post(
        "/query",
        json={"query": "how do I export?", "top_k": 2, "session_id": "abc"},
    )
    assert r1.status_code == 200
    assert len(memory.get_history("abc")) == 1

    r2 = client.post(
        "/query",
        json={"query": "and authentication?", "top_k": 2, "session_id": "abc"},
    )
    assert r2.status_code == 200
    assert len(memory.get_history("abc")) == 2

    # FakeLLM stored the last prompt — it should contain the prior turn.
    assert fake_llm.last_prompt is not None
    assert "Previous conversation" in fake_llm.last_prompt


def test_query_rejects_empty_query(populated_collection, fake_llm):
    client, _ = _build_client(populated_collection, fake_llm)
    resp = client.post("/query", json={"query": "", "top_k": 5})
    assert resp.status_code == 422


def test_clear_session_endpoint(populated_collection, fake_llm):
    client, memory = _build_client(populated_collection, fake_llm)
    memory.add_turn("sid", "q", "a")
    resp = client.delete("/sessions/sid")
    assert resp.status_code == 204
    assert memory.get_history("sid") == []


def test_streaming_endpoint_emits_sources_then_tokens(populated_collection, fake_llm):
    client, _ = _build_client(populated_collection, fake_llm)
    with client.stream(
        "POST",
        "/query/stream",
        json={"query": "how do I export?", "top_k": 2},
    ) as resp:
        assert resp.status_code == 200
        body = resp.read().decode("utf-8")

    assert "event: sources" in body
    assert "event: token" in body
    assert "event: done" in body
