"""Streamlit chat UI for PureGPT.

Talks to the FastAPI backend over HTTP. Supports both blocking (``POST /query``)
and streaming (``POST /query/stream`` via Server-Sent Events) modes.
"""

from __future__ import annotations

import contextlib
import json
import os
import uuid
from collections.abc import Iterator

import requests
import streamlit as st

from app.core.config import settings

API_HOST = os.getenv("API_HOST", "localhost")
API_PORT = int(os.getenv("API_PORT", settings.api_port))
API_BASE = f"http://{API_HOST}:{API_PORT}"

st.set_page_config(page_title="PureGPT", layout="wide", page_icon="💡")

st.markdown(
    """
    <style>
        .stApp { }
        .source-card {
            background:#f6f6f9; border-left:4px solid #009688;
            padding:10px 14px; margin:6px 0; border-radius:4px;
        }
        .source-meta { font-size:0.85em; color:#666; }
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("💡 PureGPT — Private Document Q&A")
st.caption(
    "Ask questions over your indexed corpus. Answers are grounded in retrieved sources "
    "and never leave your infrastructure."
)


# ---------------------------------------------------------------- session state

if "messages" not in st.session_state:
    st.session_state.messages = []
if "session_id" not in st.session_state:
    st.session_state.session_id = str(uuid.uuid4())


# ---------------------------------------------------------------- sidebar

with st.sidebar:
    st.header("About PureGPT")
    st.markdown(
        "PureGPT is a fully on-premise RAG assistant. The LLM, the vector store, "
        "and the embeddings all run locally — no data ever leaves the host."
    )

    st.subheader("Backend")
    try:
        health = requests.get(f"{API_BASE}/health", timeout=5).json()
        status = health.get("status", "unknown")
        if status == "healthy":
            st.success(f"API: {status}")
            st.markdown(f"- Model: `{health.get('llm_model')}`")
            st.markdown(f"- Collection: `{health.get('vector_store_collection')}`")
            st.markdown(f"- Indexed chunks: `{health.get('chunk_count')}`")
            st.markdown(f"- Retrieval: `{health.get('retrieval_strategy')}`")
        else:
            st.error(f"API: {status} — {health.get('reason', '')}")
    except requests.RequestException as exc:
        st.error(f"Cannot reach API at {API_BASE}: {exc}")

    st.subheader("Settings")
    use_streaming = st.toggle("Stream tokens (faster perceived response)", value=True)
    top_k = st.slider("Sources to retrieve (top-k)", 1, 15, settings.default_top_k)
    use_memory = st.toggle("Conversation memory", value=True)

    st.subheader("Session")
    st.caption(f"`{st.session_state.session_id[:8]}…`")
    if st.button("Clear chat & memory"):
        with contextlib.suppress(requests.RequestException):
            requests.delete(f"{API_BASE}/sessions/{st.session_state.session_id}", timeout=5)
        st.session_state.messages = []
        st.session_state.session_id = str(uuid.uuid4())
        st.rerun()


# ---------------------------------------------------------------- chat history


def _render_sources(sources: list[dict]) -> None:
    if not sources:
        return
    with st.expander(f"Sources ({len(sources)})", expanded=False):
        for i, src in enumerate(sources, 1):
            meta = src.get("metadata", {})
            title = meta.get("title") or meta.get("source") or f"Source {i}"
            location = meta.get("source", "")
            score = meta.get("rrf_score") or meta.get("score") or meta.get("dense_score")
            snippet = src.get("page_content", "")[:240].replace("\n", " ")
            st.markdown(
                f"<div class='source-card'><b>{i}. {title}</b><br>"
                f"<span class='source-meta'>{location}"
                + (f" · score {score:.3f}" if isinstance(score, (int, float)) else "")
                + f"</span><br>{snippet}…</div>",
                unsafe_allow_html=True,
            )


for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        _render_sources(message.get("sources", []))


# ---------------------------------------------------------------- input


def _stream_sse(url: str, payload: dict) -> Iterator[tuple[str, dict]]:
    """Yield ``(event_name, parsed_json)`` tuples from an SSE endpoint."""
    with requests.post(url, json=payload, stream=True, timeout=300) as resp:
        resp.raise_for_status()
        event_name = "message"
        data_buf: list[str] = []
        for raw in resp.iter_lines(decode_unicode=True):
            if raw is None:
                continue
            line = raw if isinstance(raw, str) else raw.decode("utf-8", "replace")
            line = line.strip("\r")
            if line == "":
                if data_buf:
                    with contextlib.suppress(json.JSONDecodeError):
                        yield event_name, json.loads("\n".join(data_buf))
                event_name = "message"
                data_buf = []
                continue
            if line.startswith("event:"):
                event_name = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data_buf.append(line.split(":", 1)[1].strip())


query = st.chat_input("Ask a question about your documents…")
if query:
    st.session_state.messages.append({"role": "user", "content": query})
    with st.chat_message("user"):
        st.markdown(query)

    payload = {
        "query": query,
        "top_k": top_k,
        "session_id": st.session_state.session_id if use_memory else None,
    }

    with st.chat_message("assistant"):
        answer_placeholder = st.empty()
        collected_sources: list[dict] = []

        try:
            if use_streaming:
                tokens: list[str] = []
                for event, data in _stream_sse(f"{API_BASE}/query/stream", payload):
                    if event == "sources" and isinstance(data, list):
                        collected_sources = data
                    elif event == "token" and isinstance(data, dict):
                        tokens.append(data.get("token", ""))
                        answer_placeholder.markdown("".join(tokens) + "▌")
                    elif event == "error":
                        st.error(data.get("detail", "Unknown streaming error."))
                        break
                    elif event == "done":
                        break
                answer = "".join(tokens).strip()
                answer_placeholder.markdown(answer)
            else:
                resp = requests.post(f"{API_BASE}/query", json=payload, timeout=300)
                resp.raise_for_status()
                body = resp.json()
                answer = body.get("answer", "No answer.")
                collected_sources = body.get("sources", [])
                answer_placeholder.markdown(answer)

            _render_sources(collected_sources)
            st.session_state.messages.append(
                {"role": "assistant", "content": answer, "sources": collected_sources}
            )
        except requests.RequestException as exc:
            err = f"Error contacting API: {exc}"
            answer_placeholder.error(err)
            st.session_state.messages.append({"role": "assistant", "content": err, "sources": []})
