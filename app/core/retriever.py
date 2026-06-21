"""Hybrid retrieval — dense (Chroma) + sparse (BM25), fused with RRF.

Why hybrid? Dense embeddings excel at *semantic* matches ("how do I export
data?" → docs about "extracting datasets"); BM25 excels at *exact* tokens
(error codes, API names, acronyms). Reciprocal Rank Fusion (Cormack et al.,
2009) merges the two ranked lists without needing score calibration.

The class supports two strategies, controlled by :data:`settings.retrieval_strategy`:

* ``dense`` — Chroma only, returns the same payload as before.
* ``hybrid`` — Chroma + BM25 + RRF.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from typing import Any

from chromadb.api.models.Collection import Collection
from rank_bm25 import BM25Okapi

from app.core.config import settings

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"\w+", re.UNICODE)


def _tokenise(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text)]


class HybridRetriever:
    """Hybrid retriever bound to a single Chroma collection.

    The sparse (BM25) index is built once at construction time from every chunk
    in the collection. Call :meth:`refresh` after re-ingestion.
    """

    def __init__(self, collection: Collection) -> None:
        self._collection = collection
        self._ids: list[str] = []
        self._documents: list[str] = []
        self._metadatas: list[dict[str, Any]] = []
        self._bm25: BM25Okapi | None = None
        self.refresh()

    # ------------------------------------------------------------------ index

    def refresh(self) -> None:
        """Rebuild the in-memory BM25 index from the collection."""
        try:
            payload = self._collection.get(include=["documents", "metadatas"])
        except Exception as exc:
            logger.error("Failed to load collection for BM25 indexing: %s", exc)
            return

        self._ids = list(payload.get("ids") or [])
        self._documents = list(payload.get("documents") or [])
        self._metadatas = list(payload.get("metadatas") or [])

        if self._documents:
            tokenised = [_tokenise(doc) for doc in self._documents]
            self._bm25 = BM25Okapi(tokenised)
            logger.info("BM25 index built over %d chunks.", len(self._documents))
        else:
            self._bm25 = None
            logger.info("BM25 index empty (no chunks in collection).")

    # ---------------------------------------------------------------- retrieve

    def retrieve(
        self,
        query: str,
        top_k: int = 5,
        *,
        where: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Retrieve top-k chunks using the configured strategy.

        Returns chunks as ``{"page_content": ..., "metadata": {..., "score": ...}}``.
        """
        if settings.retrieval_strategy == "dense" or self._bm25 is None:
            return self._dense_only(query, top_k, where)
        return self._hybrid(query, top_k, where)

    # ------------------------------------------------------------- strategies

    def _dense_only(
        self,
        query: str,
        top_k: int,
        where: dict[str, Any] | None,
    ) -> list[dict[str, Any]]:
        kwargs: dict[str, Any] = {
            "query_texts": [query],
            "n_results": top_k,
            "include": ["documents", "metadatas", "distances"],
        }
        if where:
            kwargs["where"] = where
        results = self._collection.query(**kwargs)
        return self._format_dense(results)

    def _hybrid(
        self,
        query: str,
        top_k: int,
        where: dict[str, Any] | None,
    ) -> list[dict[str, Any]]:
        candidate_pool = max(top_k * 4, 20)

        # Dense candidates
        dense_kwargs: dict[str, Any] = {
            "query_texts": [query],
            "n_results": candidate_pool,
            "include": ["documents", "metadatas", "distances"],
        }
        if where:
            dense_kwargs["where"] = where
        dense_results = self._collection.query(**dense_kwargs)
        dense_ids = (dense_results.get("ids") or [[]])[0]
        dense_docs = dict(zip(dense_ids, (dense_results.get("documents") or [[]])[0], strict=False))
        dense_metas = dict(
            zip(dense_ids, (dense_results.get("metadatas") or [[]])[0], strict=False)
        )
        dense_dists = dict(
            zip(dense_ids, (dense_results.get("distances") or [[]])[0], strict=False)
        )

        # Sparse candidates
        assert self._bm25 is not None
        sparse_scores = self._bm25.get_scores(_tokenise(query))
        order = sparse_scores.argsort()[::-1][:candidate_pool]
        sparse_ids = [self._ids[i] for i in order]
        sparse_filter_pass = (
            set(sparse_ids)
            if where is None
            else {sid for sid in sparse_ids if self._meta_matches(sid, where)}
        )

        # RRF fusion
        rrf_scores: dict[str, float] = {}
        for rank, cid in enumerate(dense_ids):
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (settings.rrf_k + rank + 1)
        for rank, cid in enumerate(sparse_ids):
            if cid not in sparse_filter_pass:
                continue
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (settings.rrf_k + rank + 1)

        top = sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)[:top_k]

        out: list[dict[str, Any]] = []
        for cid, score in top:
            doc, meta = self._resolve(cid, dense_docs, dense_metas)
            if doc is None:
                continue
            meta = dict(meta or {})
            meta["rrf_score"] = round(score, 5)
            if cid in dense_dists and dense_dists[cid] is not None:
                meta["dense_score"] = round(1.0 - float(dense_dists[cid]), 4)
            out.append({"page_content": doc, "metadata": meta})
        return out

    # ----------------------------------------------------------------- helpers

    def _resolve(
        self,
        chunk_id: str,
        dense_docs: dict[str, str],
        dense_metas: dict[str, dict[str, Any]],
    ) -> tuple[str | None, dict[str, Any] | None]:
        if chunk_id in dense_docs:
            return dense_docs[chunk_id], dense_metas.get(chunk_id, {})
        try:
            idx = self._ids.index(chunk_id)
        except ValueError:
            return None, None
        return self._documents[idx], self._metadatas[idx]

    def _meta_matches(self, chunk_id: str, where: dict[str, Any]) -> bool:
        try:
            idx = self._ids.index(chunk_id)
        except ValueError:
            return False
        meta = self._metadatas[idx] or {}
        return all(meta.get(k) == v for k, v in where.items())

    @staticmethod
    def _format_dense(results: dict[str, Any]) -> list[dict[str, Any]]:
        if not results or not results.get("documents"):
            return []
        documents: Iterable[str] = results["documents"][0]
        metadatas = (results.get("metadatas") or [[{}]])[0]
        distances = (results.get("distances") or [[None]])[0]

        out: list[dict[str, Any]] = []
        for doc, meta, dist in zip(documents, metadatas, distances, strict=False):
            meta = dict(meta or {})
            if dist is not None:
                meta["score"] = round(1.0 - float(dist), 4)
            out.append({"page_content": doc, "metadata": meta})
        return out
