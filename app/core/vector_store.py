"""ChromaDB vector-store wrapper.

Thin layer around :mod:`chromadb` that:

* lazily creates a persistent client and a single collection,
* exposes idempotent upserts (re-running ingestion is safe),
* exposes a typed query helper that returns chunks in a consistent dict shape.

For hybrid (dense + BM25) retrieval, see :mod:`app.core.retriever`.
"""

from __future__ import annotations

import hashlib
import logging
import re
from typing import Any

import chromadb
from chromadb.api.models.Collection import Collection
from chromadb.config import Settings as ChromaSettings
from chromadb.utils import embedding_functions
from langchain.docstore.document import Document

from app.core.config import settings

logger = logging.getLogger(__name__)

_client: chromadb.api.ClientAPI | None = None
_collection: Collection | None = None
_ID_SAFE = re.compile(r"[^A-Za-z0-9_\-:.]")


def get_client() -> chromadb.api.ClientAPI:
    """Return a process-wide persistent Chroma client."""
    global _client
    if _client is None:
        settings.vector_store_path.mkdir(parents=True, exist_ok=True)
        _client = chromadb.PersistentClient(
            path=str(settings.vector_store_path),
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        logger.info("ChromaDB client initialised at %s.", settings.vector_store_path)
    return _client


def get_or_create_collection() -> Collection:
    """Return a process-wide collection bound to the configured embedder."""
    global _collection
    if _collection is None:
        client = get_client()
        embedder = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name=settings.embedding_model_name,
            device=settings.embedding_device,
        )
        _collection = client.get_or_create_collection(
            name=settings.collection_name,
            embedding_function=embedder,
            metadata={"hnsw:space": "cosine"},
        )
        logger.info(
            "ChromaDB collection '%s' ready (%d existing chunks).",
            settings.collection_name,
            _collection.count(),
        )
    return _collection


def reset_collection() -> None:
    """Drop and recreate the collection. Used by tests and `--reset` ingestion."""
    global _collection
    client = get_client()
    try:
        client.delete_collection(settings.collection_name)
    except Exception as exc:
        logger.debug("delete_collection failed (likely missing): %s", exc)
    _collection = None
    get_or_create_collection()


def _chunk_id(chunk: Document, index: int) -> str:
    """Deterministic chunk id derived from source + index.

    The hash suffix keeps ids globally unique even when two chunks share the
    same (source, index) — e.g. after a path normalisation change.
    """
    source = str(chunk.metadata.get("source", "unknown"))
    title = str(chunk.metadata.get("title", ""))
    base = f"{source}::{title}::{index}"
    safe = _ID_SAFE.sub("_", base)[:200]
    digest = hashlib.sha1(base.encode("utf-8")).hexdigest()[:8]
    return f"{safe}__{digest}"


def add_documents_to_vector_store(chunks: list[Document]) -> None:
    """Upsert chunks into the collection. Safe to re-run on the same corpus."""
    if not chunks:
        logger.info("No chunks to ingest.")
        return

    collection = get_or_create_collection()
    ids = [_chunk_id(c, i) for i, c in enumerate(chunks)]
    documents = [c.page_content for c in chunks]
    metadatas = [_sanitise_metadata(c.metadata) for c in chunks]

    collection.upsert(ids=ids, documents=documents, metadatas=metadatas)
    logger.info(
        "Upserted %d chunks into collection '%s' (total now %d).",
        len(chunks),
        settings.collection_name,
        collection.count(),
    )


def query_vector_store(
    query_text: str,
    n_results: int = 5,
    *,
    where: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Dense-only query; returns chunks in the canonical dict shape."""
    collection = get_or_create_collection()
    kwargs: dict[str, Any] = {
        "query_texts": [query_text],
        "n_results": n_results,
        "include": ["documents", "metadatas", "distances"],
    }
    if where:
        kwargs["where"] = where

    results = collection.query(**kwargs)
    return _to_chunk_list(results)


def _to_chunk_list(results: dict[str, Any]) -> list[dict[str, Any]]:
    if not results or not results.get("documents"):
        return []
    documents = results["documents"][0]
    metadatas = results.get("metadatas", [[{}] * len(documents)])[0]
    distances = results.get("distances", [[None] * len(documents)])[0]

    out: list[dict[str, Any]] = []
    for doc, meta, dist in zip(documents, metadatas, distances, strict=False):
        meta = dict(meta or {})
        if dist is not None:
            meta["score"] = round(1.0 - float(dist), 4)
        out.append({"page_content": doc, "metadata": meta})
    return out


def _sanitise_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    """Chroma only accepts scalar metadata values — coerce lists/dicts to strings."""
    clean: dict[str, Any] = {}
    for key, value in (metadata or {}).items():
        if isinstance(value, (str, int, float, bool)) or value is None:
            clean[key] = value
        else:
            clean[key] = str(value)
    return clean
