"""Per-session conversation memory (in-process, sliding window).

This is intentionally simple — single-process, in-memory. For multi-replica
deployments swap the backing dict for Redis (the surface area is tiny).
"""

from __future__ import annotations

import threading
from collections import deque

from app.core.config import settings


class ConversationMemory:
    """Thread-safe, sliding-window memory for short multi-turn chats."""

    def __init__(self, max_turns: int | None = None) -> None:
        self._max_turns = max_turns if max_turns is not None else settings.memory_max_turns
        self._sessions: dict[str, deque[tuple[str, str]]] = {}
        self._lock = threading.Lock()

    def add_turn(self, session_id: str, question: str, answer: str) -> None:
        if not session_id or self._max_turns == 0:
            return
        with self._lock:
            history = self._sessions.setdefault(session_id, deque(maxlen=self._max_turns))
            history.append((question, answer))

    def get_history(self, session_id: str | None) -> list[tuple[str, str]]:
        if not session_id:
            return []
        with self._lock:
            return list(self._sessions.get(session_id, ()))

    def format_for_prompt(self, session_id: str | None) -> str:
        history = self.get_history(session_id)
        if not history:
            return ""
        lines = ["Previous conversation:"]
        for q, a in history:
            lines.append(f"User: {q}")
            lines.append(f"Assistant: {a}")
        lines.append("")  # trailing blank line so the next section is visually separated
        return "\n".join(lines)

    def clear(self, session_id: str | None = None) -> None:
        with self._lock:
            if session_id is None:
                self._sessions.clear()
            else:
                self._sessions.pop(session_id, None)
