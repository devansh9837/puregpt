"""Test doubles for unit + integration tests."""

from __future__ import annotations

from collections.abc import AsyncIterator


class FakeLLM:
    """Drop-in replacement for the Ollama LLM.

    Captures the last prompt it was called with so tests can assert on it.
    """

    def __init__(self, response: str = "This is a fake answer.") -> None:
        self.response = response
        self.last_prompt: str | None = None

    async def ainvoke(self, prompt: str) -> str:
        self.last_prompt = prompt
        return self.response

    async def astream(self, prompt: str) -> AsyncIterator[str]:
        self.last_prompt = prompt
        for word in self.response.split():
            yield word + " "
