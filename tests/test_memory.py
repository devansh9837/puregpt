"""Tests for the conversation memory."""

from __future__ import annotations

from app.core.memory import ConversationMemory


def test_memory_returns_empty_for_unknown_session():
    mem = ConversationMemory(max_turns=4)
    assert mem.get_history("missing") == []
    assert mem.format_for_prompt("missing") == ""


def test_memory_respects_sliding_window():
    mem = ConversationMemory(max_turns=2)
    mem.add_turn("s1", "q1", "a1")
    mem.add_turn("s1", "q2", "a2")
    mem.add_turn("s1", "q3", "a3")

    history = mem.get_history("s1")
    assert history == [("q2", "a2"), ("q3", "a3")]


def test_memory_format_for_prompt_includes_each_turn():
    mem = ConversationMemory(max_turns=4)
    mem.add_turn("s1", "What is RAG?", "Retrieval-Augmented Generation.")
    formatted = mem.format_for_prompt("s1")
    assert "Previous conversation:" in formatted
    assert "What is RAG?" in formatted
    assert "Retrieval-Augmented Generation." in formatted


def test_memory_clear_targets_one_session():
    mem = ConversationMemory(max_turns=4)
    mem.add_turn("a", "qa", "aa")
    mem.add_turn("b", "qb", "ab")
    mem.clear("a")
    assert mem.get_history("a") == []
    assert mem.get_history("b") == [("qb", "ab")]


def test_memory_clear_all_when_no_session_passed():
    mem = ConversationMemory(max_turns=4)
    mem.add_turn("a", "q", "a")
    mem.clear()
    assert mem.get_history("a") == []


def test_memory_max_turns_zero_disables_storage():
    mem = ConversationMemory(max_turns=0)
    mem.add_turn("s1", "q", "a")
    assert mem.get_history("s1") == []
