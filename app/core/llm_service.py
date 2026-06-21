"""Ollama LLM factory + thin protocol used by the rest of the app.

The protocol exists so tests can swap in a fake LLM without touching the
network. See :mod:`tests.fakes` for an example implementation.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from typing import Protocol, runtime_checkable

from langchain_community.llms import Ollama

from app.core.config import settings

logger = logging.getLogger(__name__)


@runtime_checkable
class LLMClient(Protocol):
    """Minimal contract every LLM backend must satisfy."""

    async def ainvoke(self, prompt: str) -> str: ...

    def astream(self, prompt: str) -> AsyncIterator[str]: ...


def get_llm() -> LLMClient:
    """Construct the configured Ollama client.

    Connection failures are deferred to first use rather than raised eagerly
    here, so the API can boot and `/health` can report the issue instead of
    the process crash-looping.
    """
    try:
        llm = Ollama(
            base_url=settings.ollama_base_url,
            model=settings.ollama_model,
            temperature=settings.ollama_temperature,
        )
        logger.info(
            "Ollama LLM configured: model=%s base_url=%s",
            settings.ollama_model,
            settings.ollama_base_url,
        )
        return llm
    except Exception as exc:
        logger.error("Failed to initialise Ollama LLM: %s", exc)
        raise


if __name__ == "__main__":  # pragma: no cover - smoke test
    import asyncio

    logging.basicConfig(level=logging.INFO)
    llm = get_llm()

    async def _smoke() -> None:
        answer = await llm.ainvoke("Say hi in one short sentence.")
        print(answer)

    asyncio.run(_smoke())
