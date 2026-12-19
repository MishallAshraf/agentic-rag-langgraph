# Roadmap

**Where the plan lives.** The engine's Steps 1–17 below are finished history (how each was built: [history.md](history.md)). Camillo's build phases, and which course topic each feature uses, are planned in one place: [camillo-product.md](https://github.com/MishallAshraf/ai-system-design-lab/blob/main/docs/camillo-product.md) in the course repo. This repo records what was built and measured: [camillo/README.md](../camillo/README.md) and the ADRs.

| Camillo phase | Status |
| --- | --- |
| 1. Solid foundations (Linux, Postgres, Redis, queue, scale-out, /v1) | Done (ADRs 0023–0032) |
| 2. Tutor MVP (textbook, Roman Urdu, exact math, hints, a student can sign in and use it) | Done (ADRs 0033–0048) |
| Restructure: folders by role, API split, tests mirror the code | Done ([restructure.md](restructure.md), ADR 0049) |
| 3. Safe to pilot (golden set, calibrated grader, tracing, eval gate, privacy) | Next |

## The engine's steps

The goal is a chatbot creator: describe a use case and get a bot with its own prompts, agents, tools, documents and theme ([ADR 0007](adr/0007-platform-bots-as-configuration.md)). Steps 4 to 9 build the engine on one bot, the counselling study assistant; Step 10 adds the builder.

Each step builds on the previous one and maps to topics from the "Mastering AI system design" course. When a step is finished, its findings go into the course notes (kept locally, not in the repository) and any significant decision gets an [ADR](adr/README.md).

| Step | Status | Builds | Course topics |
|---|---|---|---|
| 1 | Done | Ingestion and plain retrieval | Embeddings; document ingestion; vector databases and ANN indexes; RAG chunking; data quality |
| 2 | Done | First LangGraph graph with an LLM | Tokens and context windows; model selection; streaming and TTFT |
| 3 | Done | Retrieval as a tool: a hand-written agent loop first, then the LangGraph version | Tool use; agent architectures and harnesses; structured outputs |
| 4 | Done | Bot configuration file; more tools from a tool registry, including one via MCP; human approval of tool calls | Tool use and MCP; tool security; agent permissions and human approval |
| 5 | Done | Memory across turns | Memory and long-session compaction; SQL vs NoSQL (checkpoint store) |
| 6 | Done | Better retrieval | Hybrid search; reranking; HNSW settings; parsing PDFs, tables, OCR |
| 7 | Done | Agentic RAG: grade results, rewrite the query, retry, cite sources | Agentic RAG; context engineering |
| 8 | Done | Evaluation harness and tracing | Golden datasets; synthetic data; LLM-as-judge; agent trajectory evaluation; tracing |
| 9 | Done | Hardening | Timeouts, retries, fallbacks; semantic and prompt caching; cost modelling; guardrails; prompt injection |
| 10 | Done | Bot builder: configuration schema, builder agent, one document collection per bot, automatic evaluation of generated bots | Structured outputs; context engineering; multi-tenancy; evals for generated bots |
| 11 | Done | Backend API (FastAPI, streaming over Server-Sent Events) | API design; streaming; rate limiting; latency budgets |
| 12 | Done | React frontend (Vite, React, TypeScript), themed per bot | Streaming UX; showing sources and agent steps; human approval UI |
| 13 | Done | Authentication and authorization, per user and per bot | Retrieval access control; per-tenant quotas; audit logging |
| 14 | Done | Multi-agent bots: a planner, parallel researchers over other bots' collections, a writer and a reviewer | Multi-agent orchestration; deep research case study |
| 15 | Done | The bot builder in the web app: upload documents, follow the build, review and publish, without a restart | Background jobs and resumable streaming; file upload security; human-in-the-loop publishing |
| 16 | Done | Improvement loop: a red team attacks a bot, a researcher finds production practice, an engineer proposes rules, an architect verifies them | Red-teaming and adversarial evaluation; regression testing; agent roles with code between them; model routing and fallbacks |
| 17 | In progress (labelling) | Error analysis: dimension-based synthetic conversations, expert labels on a review page, failure taxonomy, one validated judge per failure mode | Evaluation datasets; error analysis (open and axial coding); LLM-as-judge validation (TPR/TNR, bias correction) |

## Principles carried through every step

- **Learn the mechanism before the abstraction.** Where a framework hides a loop or a pattern, build the bare version first (for example, the agent loop in Step 3).
- **Permissions are enforced in code, never by the LLM.** A prompt instruction is not an access control; retrieval filters and tool allow-lists are.
- **Measure before tuning.** Retrieval settings chosen in Step 1 are revisited once the evaluation harness exists.

## Out of scope on this machine

Training and adaptation (fine-tuning, preference tuning, distributed training) and model-serving internals (vLLM, continuous batching, KV cache) need a GPU. Their effects are observed and discussed in the course notes, but not built. The machine has 8 GB RAM and no GPU.

## Prerequisites still to install

None. (Node.js was installed for Step 12.)

## Open decisions

None at the moment. (Off-topic questions: decided in Step 4 that the study assistant declines them.)
