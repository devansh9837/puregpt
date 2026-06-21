"""Shared pytest fixtures.

Tests run against a single Chroma persistence directory under `.pytest_data/`
(gitignored). Each test gets a clean collection via an autouse fixture, so
tests do not see each other's data, and we avoid the import-binding pitfall
of re-instantiating settings (modules that did
``from app.core.config import settings`` would still hold the old object).

All LLM calls go through a :class:`FakeLLM` so the suite runs in milliseconds
and needs no network access.
"""

from __future__ import annotations

import contextlib
import os
from collections.abc import Iterator
from pathlib import Path

import pytest

# Set env BEFORE any app import so the first Settings() construction picks
# them up. Subsequent tests reuse the same settings object — we never
# rebuild it, to keep module-level `from ... import settings` references valid.
_TEST_ROOT = Path(__file__).resolve().parent.parent / ".pytest_data"
os.environ.setdefault("VECTOR_STORE_PATH", str(_TEST_ROOT / "chroma"))
os.environ.setdefault("MARKDOWN_DIR", str(_TEST_ROOT / "markdown"))
os.environ.setdefault("LOG_LEVEL", "WARNING")
os.environ.setdefault("OLLAMA_MODEL", "fake-model")
os.environ.setdefault("RETRIEVAL_STRATEGY", "hybrid")


@pytest.fixture(autouse=True)
def _isolate_collection() -> Iterator[None]:
    """Drop the test collection (if any) before each test."""
    from app.core import vector_store as vs

    if vs._client is not None:
        with contextlib.suppress(Exception):
            vs._client.delete_collection(vs.settings.collection_name)
    vs._collection = None
    yield


@pytest.fixture
def populated_collection():
    """A Chroma collection seeded with three documents covering distinct topics."""
    from app.core import vector_store as vs

    collection = vs.get_or_create_collection()
    collection.upsert(
        ids=["doc-payments-1", "doc-export-1", "doc-auth-1"],
        documents=[
            "Payments are processed nightly via the PaymentBatch job. "
            "Each batch is encrypted with AES-256 before transmission.",
            "Use the /export endpoint to download datasets. Exports run on Spark "
            "and produce Parquet files in S3.",
            "Authentication uses OIDC. Tokens expire after 15 minutes; refresh "
            "tokens last 24 hours.",
        ],
        metadatas=[
            {"source": "docs/payments.md", "title": "Payments", "source_type": "markdown"},
            {"source": "docs/export.md", "title": "Export", "source_type": "markdown"},
            {"source": "docs/auth.md", "title": "Auth", "source_type": "confluence"},
        ],
    )
    return collection


@pytest.fixture
def fake_llm():
    from tests.fakes import FakeLLM

    return FakeLLM(response="The export endpoint runs on Spark and writes to S3.")
