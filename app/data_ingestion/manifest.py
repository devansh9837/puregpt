"""Ingestion manifest — tracks source-file hashes so re-ingestion is incremental.

The manifest is a JSON sidecar next to the vector DB:

    {
      "data/markdown_docs/foo.md": "sha256:9af1...",
      "https://wiki/.../pageId=123": "sha256:42cb..."
    }

On each ingest run:

1. We compute the SHA-256 of each source's *raw text* (before chunking).
2. Sources whose hash matches the manifest are skipped entirely.
3. Sources whose hash differs are re-chunked and upserted; the manifest is
   updated atomically at the end of the run.

Idempotency for chunk IDs is handled in :mod:`app.core.vector_store`, so the
worst case of skipping incremental mode is duplicate work, never duplicate data.
"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

from langchain.docstore.document import Document

from app.core.config import settings

logger = logging.getLogger(__name__)

_MANIFEST_NAME = "ingestion_manifest.json"


def _manifest_path() -> Path:
    return settings.vector_store_path / _MANIFEST_NAME


def _content_hash(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


class IngestionManifest:
    """Loads, queries, and persists the per-source hash manifest."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or _manifest_path()
        self._data: dict[str, str] = self._load()

    def _load(self) -> dict[str, str]:
        if not self._path.exists():
            return {}
        try:
            return json.loads(self._path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("Manifest %s unreadable, starting fresh: %s", self._path, exc)
            return {}

    def is_unchanged(self, source: str, content: str) -> bool:
        return self._data.get(source) == _content_hash(content)

    def record(self, source: str, content: str) -> None:
        self._data[source] = _content_hash(content)

    def save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self._data, indent=2, sort_keys=True), encoding="utf-8")
        tmp.replace(self._path)
        logger.info("Saved ingestion manifest (%d sources tracked).", len(self._data))

    def reset(self) -> None:
        self._data = {}
        if self._path.exists():
            self._path.unlink()


def filter_changed(documents: list[Document], manifest: IngestionManifest) -> list[Document]:
    """Return only documents whose content hash differs from the manifest, and
    record the new hashes in :paramref:`manifest` for later persistence."""
    changed: list[Document] = []
    for doc in documents:
        source = str(doc.metadata.get("source", ""))
        if not source:
            changed.append(doc)
            continue
        if manifest.is_unchanged(source, doc.page_content):
            continue
        manifest.record(source, doc.page_content)
        changed.append(doc)

    skipped = len(documents) - len(changed)
    if skipped:
        logger.info(
            "Incremental ingestion: %d/%d sources unchanged — skipped.",
            skipped,
            len(documents),
        )
    return changed
