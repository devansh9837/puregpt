"""API request / response schemas.

These are the public contract of the FastAPI service. Keep them stable —
breaking changes here ripple through every client.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class SourceDocument(BaseModel):
    """A retrieved chunk that grounded an answer."""

    page_content: str = Field(..., description="The chunk text")
    metadata: dict[str, Any] = Field(default_factory=dict, description="Source metadata")


class QueryRequest(BaseModel):
    """Incoming query payload."""

    query: str = Field(..., min_length=1, max_length=4000, description="User question")
    top_k: int = Field(default=5, ge=1, le=50, description="Number of chunks to retrieve")
    session_id: str | None = Field(
        default=None,
        description="Optional opaque session id; when provided, prior turns are mixed in.",
    )
    filters: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Optional metadata filter passed to the vector store "
            "(e.g. {'source_type': 'confluence'})."
        ),
    )


class QueryResponse(BaseModel):
    """Synchronous answer payload."""

    query: str
    answer: str
    sources: list[SourceDocument]
    session_id: str | None = None


class HealthResponse(BaseModel):
    """Liveness / readiness payload."""

    status: str
    llm_model: str | None = None
    vector_store_collection: str | None = None
    chunk_count: int | None = None
    retrieval_strategy: str | None = None
    reason: str | None = None
