"""Unit tests for the chunking + manifest layer."""

from __future__ import annotations

from pathlib import Path

from langchain.docstore.document import Document

from app.core.config import settings
from app.data_ingestion.manifest import IngestionManifest, _content_hash, filter_changed
from app.data_ingestion.processor import get_text_splitter, process_documents


def test_splitter_respects_configured_chunk_size():
    splitter = get_text_splitter()
    text = "abcdefghij " * 500  # ~5500 chars
    chunks = splitter.split_documents([Document(page_content=text, metadata={"source": "x"})])
    assert len(chunks) > 1
    for chunk in chunks:
        assert len(chunk.page_content) <= settings.chunk_size


def test_process_documents_returns_empty_on_empty_input():
    assert process_documents([]) == []


def test_content_hash_is_deterministic_and_changes_with_content():
    assert _content_hash("hello") == _content_hash("hello")
    assert _content_hash("hello") != _content_hash("hello!")


def test_manifest_filters_unchanged_documents(tmp_path: Path):
    manifest = IngestionManifest(path=tmp_path / "manifest.json")
    docs = [
        Document(page_content="A", metadata={"source": "a.md"}),
        Document(page_content="B", metadata={"source": "b.md"}),
    ]

    changed_first = filter_changed(docs, manifest)
    assert len(changed_first) == 2

    # Nothing changed → second pass yields nothing.
    changed_second = filter_changed(docs, manifest)
    assert changed_second == []

    # Mutate one source → only that one is returned.
    docs[1] = Document(page_content="B-mutated", metadata={"source": "b.md"})
    changed_third = filter_changed(docs, manifest)
    assert len(changed_third) == 1
    assert changed_third[0].metadata["source"] == "b.md"


def test_manifest_persistence_roundtrip(tmp_path: Path):
    path = tmp_path / "manifest.json"
    m1 = IngestionManifest(path=path)
    m1.record("x.md", "hello")
    m1.save()

    m2 = IngestionManifest(path=path)
    assert m2.is_unchanged("x.md", "hello")
    assert not m2.is_unchanged("x.md", "goodbye")
