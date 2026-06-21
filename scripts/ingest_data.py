"""One-shot ingestion CLI.

    python scripts/ingest_data.py [--reset] [--full]

By default the script is **incremental**: each source's content hash is stored
in ``data/vector_db/ingestion_manifest.json`` and unchanged sources are skipped.

Flags:
    --reset    Drop the existing vector collection AND the manifest before ingest.
    --full     Ignore the manifest for this run (re-embed every source).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Make the project root importable when run via `python scripts/ingest_data.py`.
sys.path.append(str(Path(__file__).resolve().parents[1]))

import logging

from app.core import vector_store
from app.core.config import settings
from app.core.logging_config import configure_logging
from app.data_ingestion import confluence_loader, markdown_loader, processor
from app.data_ingestion.manifest import IngestionManifest, filter_changed

logger = logging.getLogger(__name__)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Ingest documents into PureGPT.")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Drop the existing collection and manifest before ingesting.",
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="Ignore the manifest and re-embed every source.",
    )
    return parser.parse_args()


def _seed_sample_doc_if_empty() -> None:
    """Drop a minimal sample doc in if the markdown dir is empty.

    Keeps `docker compose up` followed by ingestion useful out-of-the-box for
    first-time users.
    """
    md_dir = settings.markdown_dir
    md_dir.mkdir(parents=True, exist_ok=True)
    if any(md_dir.glob("**/*.md")):
        return
    sample = md_dir / "welcome.md"
    sample.write_text(
        "# Welcome to PureGPT\n\n"
        "PureGPT is a private RAG assistant. Add your own `*.md` files to "
        f"`{md_dir}` and re-run ingestion to make them queryable.\n\n"
        "## How it works\n"
        "Your documents are chunked, embedded with Sentence-Transformers, "
        "stored in ChromaDB, and answered by a local LLM running in Ollama.\n",
        encoding="utf-8",
    )
    logger.info("Seeded sample doc at %s — replace with your own corpus.", sample)


def main() -> int:
    configure_logging()
    args = _parse_args()
    logger.info("Ingestion run started. reset=%s full=%s", args.reset, args.full)

    if args.reset:
        logger.warning("Dropping existing collection and manifest…")
        vector_store.reset_collection()
        IngestionManifest().reset()

    _seed_sample_doc_if_empty()

    confluence_docs = confluence_loader.load_confluence_documents()
    markdown_docs = markdown_loader.load_markdown_documents()
    all_docs = confluence_docs + markdown_docs

    if not all_docs:
        logger.warning("No source documents found. Nothing to ingest.")
        return 0

    manifest = IngestionManifest()
    docs_to_process = all_docs if args.full else filter_changed(all_docs, manifest)
    if not docs_to_process:
        logger.info("Manifest reports no changes — skipping embedding.")
        return 0

    chunks = processor.process_documents(docs_to_process)
    if not chunks:
        logger.warning("Splitter produced 0 chunks — aborting.")
        return 1

    vector_store.add_documents_to_vector_store(chunks)
    if not args.full:
        manifest.save()

    logger.info(
        "Ingestion complete: %d documents → %d chunks.",
        len(docs_to_process),
        len(chunks),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
