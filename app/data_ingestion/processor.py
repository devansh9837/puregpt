"""Chunking + embedding helpers."""

from __future__ import annotations

import logging

from langchain.docstore.document import Document
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain_community.embeddings import HuggingFaceEmbeddings

from app.core.config import settings

logger = logging.getLogger(__name__)


def get_text_splitter() -> RecursiveCharacterTextSplitter:
    """Build the splitter from configured chunk size / overlap."""
    return RecursiveCharacterTextSplitter(
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        length_function=len,
    )


def get_embedding_function() -> HuggingFaceEmbeddings:
    """Return a HuggingFace embedding wrapper (CPU by default, configurable)."""
    return HuggingFaceEmbeddings(
        model_name=settings.embedding_model_name,
        model_kwargs={"device": settings.embedding_device},
    )


def process_documents(documents: list[Document]) -> list[Document]:
    """Split documents into overlapping chunks."""
    if not documents:
        logger.info("No documents to process.")
        return []

    split_docs = get_text_splitter().split_documents(documents)
    logger.info("Split %d documents into %d chunks.", len(documents), len(split_docs))
    return split_docs
