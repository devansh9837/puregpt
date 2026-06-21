"""Recursive Markdown loader.

Walks :data:`settings.markdown_dir`, loads every ``*.md`` file, normalises the
``source`` metadata to a repo-relative path, and tags each document with
``source_type='markdown'`` so downstream filters can target it.
"""

from __future__ import annotations

import contextlib
import logging
import os
from pathlib import Path

from langchain.docstore.document import Document
from langchain_community.document_loaders import (
    DirectoryLoader,
    UnstructuredMarkdownLoader,
)

from app.core.config import settings

logger = logging.getLogger(__name__)


def load_markdown_documents() -> list[Document]:
    """Load every Markdown file under the configured directory."""
    md_dir: Path = settings.markdown_dir
    if not md_dir.exists():
        logger.warning("Markdown directory %s not found — skipping Markdown loading.", md_dir)
        return []

    try:
        loader = DirectoryLoader(
            str(md_dir),
            glob="**/*.md",
            loader_cls=UnstructuredMarkdownLoader,
            show_progress=True,
            use_multithreading=True,
            silent_errors=True,
        )
        documents = loader.load()
    except Exception as exc:
        logger.error("Failed to load Markdown directory %s: %s", md_dir, exc)
        return []

    cwd = os.getcwd()
    for doc in documents:
        src = doc.metadata.get("source", "")
        if src:
            # Different drives on Windows raise ValueError — keep absolute then.
            with contextlib.suppress(ValueError):
                doc.metadata["source"] = os.path.relpath(src, cwd)
        doc.metadata.setdefault("source_type", "markdown")
        if "title" not in doc.metadata and src:
            doc.metadata["title"] = Path(src).stem

    logger.info("Loaded %d Markdown documents from %s.", len(documents), md_dir)
    return documents
