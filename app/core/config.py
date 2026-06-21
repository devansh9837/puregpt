"""Application settings.

All configuration is read from environment variables (with a `.env` fallback in
development). Validation lives in one place so misconfiguration fails loudly at
startup rather than silently at request time.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Strongly-typed application settings.

    Environment variables are case-insensitive; the fields below show the
    canonical names. A `.env` file at the repo root is used in development.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ---- Confluence (optional source) --------------------------------------
    confluence_url: str = Field(
        default="",
        description="Base Confluence URL, e.g. https://acme.atlassian.net/wiki",
    )
    confluence_username: str = Field(default="", description="Confluence username (Cloud only)")
    confluence_api_token: str = Field(default="", description="API token / PAT")
    confluence_space_key: str = Field(default="", description="Space to ingest")
    confluence_cloud: bool = Field(
        default=True, description="True for Atlassian Cloud, False for Server/DC"
    )

    # ---- Markdown (required source) ----------------------------------------
    markdown_dir: Path = Field(default=Path("data/markdown_docs"))

    # ---- Vector store -------------------------------------------------------
    vector_store_path: Path = Field(default=Path("data/vector_db"))
    collection_name: str = Field(default="pure_docs")

    # ---- Embeddings ---------------------------------------------------------
    embedding_model_name: str = Field(default="all-MiniLM-L6-v2")
    embedding_device: Literal["cpu", "cuda"] = Field(default="cpu")

    # ---- LLM (Ollama) -------------------------------------------------------
    ollama_base_url: str = Field(default="http://localhost:11434")
    ollama_model: str = Field(default="llama2")
    ollama_temperature: float = Field(default=0.1, ge=0.0, le=2.0)

    # ---- API ----------------------------------------------------------------
    api_host: str = Field(default="0.0.0.0")
    api_port: int = Field(default=8000, ge=1, le=65535)

    # ---- Retrieval ----------------------------------------------------------
    chunk_size: int = Field(default=1000, ge=100, le=8000)
    chunk_overlap: int = Field(default=150, ge=0)
    default_top_k: int = Field(default=5, ge=1, le=50)
    retrieval_strategy: Literal["dense", "hybrid"] = Field(default="hybrid")
    rrf_k: int = Field(
        default=60,
        ge=1,
        description="Reciprocal Rank Fusion constant; lower values favour top-ranked items.",
    )

    # ---- Conversation memory -----------------------------------------------
    memory_max_turns: int = Field(default=4, ge=0, le=20)

    # ---- Logging ------------------------------------------------------------
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(default="INFO")
    log_format: Literal["text", "json"] = Field(default="text")

    @field_validator("chunk_overlap")
    @classmethod
    def _overlap_smaller_than_chunk(cls, v: int, info) -> int:
        chunk_size = info.data.get("chunk_size", 1000)
        if v >= chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")
        return v


settings = Settings()
