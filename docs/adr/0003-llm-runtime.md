# 0003 — LLM runtime (local Ollama)

**Status**: Accepted
**Date**: 2025-09-15

## Context

The hard requirement is **zero external data egress** — corporate documents
must not be shipped to a third-party API. This rules out OpenAI, Anthropic,
Gemini, Bedrock at inference time. Among the local-serving options:

- `llama.cpp` — fastest on CPU, but no REST server out of the box and a fiddly
  CLI.
- `vLLM` — fastest on GPU thanks to PagedAttention + continuous batching, but
  GPU-only and a heavier ops footprint.
- `HuggingFace TGI` — production-grade, but heavier still.
- `Ollama` — wraps `llama.cpp` with a REST server, a model registry, and
  automatic GPU/CPU detection.

## Decision

Use **Ollama** as the default LLM runtime, exposed via the
`langchain_community.llms.Ollama` client.

Model selection is **a single env var** (`OLLAMA_MODEL`). We do not pin a
specific model in code so users can swap llama2 → mistral → phi3 → qwen
without a rebuild.

## Consequences

- **Pros**
  - One-line model swap (`ollama pull mistral`, then change the env var).
  - REST API → trivially containerisable, scales with the rest of the stack.
  - GPU-aware by default; falls back to CPU.
  - Same image works on laptop, VM, Kubernetes.
- **Cons**
  - Lower max throughput than vLLM on GPU (no continuous batching).
  - Single-tenant queueing — at > ~4 concurrent generations, requests serialise.

## Alternatives considered

| Option | Why not (today) |
|---|---|
| vLLM | Right answer when QPS > 10 on GPU. The retrieval / API layers are unaffected; it's an Ollama → vLLM image swap. |
| Cloud APIs (OpenAI, Anthropic, Bedrock) | Violates the zero-egress requirement. |
| `llama.cpp` direct | Forces us to implement the HTTP layer Ollama already provides. |

## Migration path

`app/core/llm_service.py` exposes the `LLMClient` `Protocol` with
`ainvoke()` and `astream()`. Any backend that implements those two methods
plugs in without touching the rest of the codebase. The test suite already
swaps in a `FakeLLM` via this protocol.
