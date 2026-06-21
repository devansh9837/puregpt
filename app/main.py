"""PureGPT FastAPI application.

This is the public HTTP surface. It assembles the LLM, the retriever, and the
conversation memory at startup (via FastAPI's lifespan) and exposes them to
endpoints through dependency injection so tests can override any of them.

Endpoints:

* ``GET  /health``       — liveness + retrieval-readiness probe
* ``POST /query``        — synchronous Q&A (JSON in, JSON out)
* ``POST /query/stream`` — server-sent-events Q&A (token-by-token)
* ``DELETE /sessions/{id}`` — clear a conversation history
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from langchain.prompts import PromptTemplate

from app.core import llm_service, vector_store
from app.core.config import settings
from app.core.llm_service import LLMClient
from app.core.logging_config import configure_logging
from app.core.memory import ConversationMemory
from app.core.retriever import HybridRetriever
from app.models import HealthResponse, QueryRequest, QueryResponse, SourceDocument

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------- prompt template

PROMPT = PromptTemplate(
    template=(
        "You are PureGPT, a helpful AI assistant that answers questions strictly from the\n"
        "provided context. If the context is insufficient or off-topic, say so explicitly\n"
        "and do not fabricate facts. Be concise.\n"
        "\n"
        "{history}"
        "Context:\n{context}\n\n"
        "Question: {question}\n\n"
        "Answer:"
    ),
    input_variables=["history", "context", "question"],
)


# ---------------------------------------------------------------- lifespan


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    configure_logging()
    logger.info("Starting PureGPT — model=%s", settings.ollama_model)

    try:
        app.state.llm = llm_service.get_llm()
    except Exception as exc:
        logger.error("LLM init failed: %s", exc)
        app.state.llm = None

    try:
        collection = vector_store.get_or_create_collection()
        app.state.collection = collection
        app.state.retriever = HybridRetriever(collection)
    except Exception as exc:
        logger.error("Vector store init failed: %s", exc)
        app.state.collection = None
        app.state.retriever = None

    app.state.memory = ConversationMemory()
    yield
    logger.info("Stopping PureGPT.")


app = FastAPI(
    title="PureGPT API",
    version="1.0.0",
    description="Private, source-cited RAG over your documents.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------- dependencies


def get_llm(request: Request) -> LLMClient:
    llm = request.app.state.llm
    if llm is None:
        raise HTTPException(status_code=503, detail="LLM is unavailable. Check Ollama.")
    return llm


def get_retriever(request: Request) -> HybridRetriever:
    retriever = request.app.state.retriever
    if retriever is None:
        raise HTTPException(status_code=503, detail="Vector store is unavailable.")
    return retriever


def get_memory(request: Request) -> ConversationMemory:
    return request.app.state.memory


# ---------------------------------------------------------------- endpoints


@app.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    llm = request.app.state.llm
    collection = request.app.state.collection

    if llm is None:
        return HealthResponse(status="unhealthy", reason="LLM not initialised")
    if collection is None:
        return HealthResponse(status="unhealthy", reason="Vector store not initialised")
    try:
        chunk_count = collection.count()
    except Exception as exc:
        return HealthResponse(status="unhealthy", reason=f"Vector store error: {exc}")

    return HealthResponse(
        status="healthy",
        llm_model=settings.ollama_model,
        vector_store_collection=settings.collection_name,
        chunk_count=chunk_count,
        retrieval_strategy=settings.retrieval_strategy,
    )


def _build_prompt(query: str, chunks: list[dict], history: str) -> str:
    context = "\n\n---\n\n".join(c["page_content"] for c in chunks) if chunks else ""
    return PROMPT.format(context=context, question=query, history=history)


@app.post("/query", response_model=QueryResponse)
async def query(
    body: QueryRequest,
    llm: LLMClient = Depends(get_llm),
    retriever: HybridRetriever = Depends(get_retriever),
    memory: ConversationMemory = Depends(get_memory),
) -> QueryResponse:
    logger.info("query: top_k=%d session=%s", body.top_k, body.session_id)

    try:
        chunks = retriever.retrieve(body.query, top_k=body.top_k, where=body.filters)
    except Exception as exc:
        logger.error("Retrieval failed: %s", exc)
        raise HTTPException(status_code=500, detail="Retrieval failed.") from exc

    if not chunks:
        return QueryResponse(
            query=body.query,
            answer=(
                "I could not find any relevant information in the indexed documents "
                "to answer your question."
            ),
            sources=[],
            session_id=body.session_id,
        )

    history = memory.format_for_prompt(body.session_id)
    prompt = _build_prompt(body.query, chunks, history)

    try:
        answer = (await llm.ainvoke(prompt)).strip()
    except Exception as exc:
        logger.error("LLM generation failed: %s", exc)
        raise HTTPException(status_code=500, detail="LLM generation failed.") from exc

    if body.session_id:
        memory.add_turn(body.session_id, body.query, answer)

    return QueryResponse(
        query=body.query,
        answer=answer,
        sources=[SourceDocument(**c) for c in chunks],
        session_id=body.session_id,
    )


@app.post("/query/stream")
async def query_stream(
    body: QueryRequest,
    llm: LLMClient = Depends(get_llm),
    retriever: HybridRetriever = Depends(get_retriever),
    memory: ConversationMemory = Depends(get_memory),
) -> StreamingResponse:
    """Server-Sent-Events answer stream.

    Event sequence:

    * ``event: sources`` — JSON list of source documents (one shot, up-front)
    * ``event: token``   — JSON ``{"token": "..."}`` per generated token
    * ``event: done``    — terminator, ``{}``
    """
    chunks = retriever.retrieve(body.query, top_k=body.top_k, where=body.filters)
    history = memory.format_for_prompt(body.session_id)
    prompt = _build_prompt(body.query, chunks, history)

    async def event_generator() -> AsyncIterator[bytes]:
        sources_payload = [
            {"page_content": c["page_content"], "metadata": c["metadata"]} for c in chunks
        ]
        yield _sse("sources", sources_payload)

        if not chunks:
            yield _sse(
                "token",
                {
                    "token": (
                        "I could not find any relevant information in the indexed "
                        "documents to answer your question."
                    )
                },
            )
            yield _sse("done", {})
            return

        collected: list[str] = []
        try:
            async for token in llm.astream(prompt):
                collected.append(token)
                yield _sse("token", {"token": token})
        except Exception as exc:
            logger.error("Streaming generation failed: %s", exc)
            yield _sse("error", {"detail": str(exc)})
            return

        if body.session_id:
            memory.add_turn(body.session_id, body.query, "".join(collected).strip())
        yield _sse("done", {})

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.delete("/sessions/{session_id}", status_code=204, response_model=None)
async def clear_session(session_id: str, memory: ConversationMemory = Depends(get_memory)) -> None:
    memory.clear(session_id)


# ---------------------------------------------------------------- helpers


def _sse(event: str, payload: object) -> bytes:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n".encode()


if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    uvicorn.run("app.main:app", host=settings.api_host, port=settings.api_port, reload=False)
