"""Tokens per agent: which part of a turn spends them. Camillo Phase 2, Step 13 (topics 13 and 10).

A turn is several model calls: the input check (guard_input), the agent answering
(agent), the search grader inside the search tool (grade), the fact check
(check_answer) and, now and then, the conversation summary (summarise). The engine
already counted a turn's total; this splits it by the LangGraph node that made each
call, using the node name LangGraph puts in every call's metadata.

Input and output tokens are kept apart: input is read in one parallel pass (prefill,
fast and cheap), output is written one token at a time (decode, slow and dearer).
The time per node shows which one a turn waits on.
"""

import threading
import time
from collections import defaultdict
from typing import Any
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage
from langchain_core.messages.utils import count_tokens_approximately
from langchain_core.outputs import LLMResult

# For text the model hasn't counted yet. Measured (camillo/bench/results/tokens.json): English
# 2.99 characters per token, Roman Urdu 2.11. The usual 4 undercounts both; 2 errs on the high side.
CHARS_PER_TOKEN_UNCOUNTED = 2.0


def prompt_tokens(messages: list) -> int:
    """About how many tokens the next call's prompt will be, using the model's own counts.

    The latest reply that reports usage says exactly how big its prompt was (system prompt,
    summary, tool schemas and every message before it) and how much it wrote. Only the
    messages after it (usually the new question) are estimated. A conversation with no
    counted reply yet is estimated in full."""
    counted = [i for i, m in enumerate(messages) if isinstance(m, AIMessage) and m.usage_metadata]
    if not counted:
        return count_tokens_approximately(messages, chars_per_token=CHARS_PER_TOKEN_UNCOUNTED)
    last = counted[-1]
    usage = messages[last].usage_metadata
    rest = messages[last + 1:]
    return (usage["input_tokens"] + usage["output_tokens"]
            + (count_tokens_approximately(rest, chars_per_token=CHARS_PER_TOKEN_UNCOUNTED) if rest else 0))


class NodeUsage(BaseCallbackHandler):
    """Counts input and output tokens, calls and seconds per graph node, for one turn."""

    def __init__(self):
        self.by_node: dict[str, dict] = defaultdict(
            lambda: {"calls": 0, "input": 0, "output": 0, "reasoning": 0, "seconds": 0.0})
        self._started: dict[UUID, tuple[str, float]] = {}
        self._lock = threading.Lock()  # the search tool runs in a worker thread

    def on_chat_model_start(self, serialized: dict, messages: list, *, run_id: UUID,
                            metadata: dict[str, Any] | None = None, **kwargs: Any) -> None:
        node = (metadata or {}).get("langgraph_node", "outside a graph")
        with self._lock:
            self._started[run_id] = (node, time.perf_counter())

    def on_llm_end(self, response: LLMResult, *, run_id: UUID, **kwargs: Any) -> None:
        with self._lock:
            node, started = self._started.pop(run_id, ("unknown", time.perf_counter()))
            row = self.by_node[node]
            row["calls"] += 1
            row["seconds"] += time.perf_counter() - started
            for generations in response.generations:
                for g in generations:
                    usage = getattr(getattr(g, "message", None), "usage_metadata", None) or {}
                    row["input"] += usage.get("input_tokens", 0)
                    row["output"] += usage.get("output_tokens", 0)
                    # Hidden thinking, part of the output tokens (Step 14).
                    row["reasoning"] += (usage.get("output_token_details") or {}).get("reasoning", 0)
                    # Gemini's OpenAI-compatible endpoint leaves thinking out of the output count and
                    # reports it only in the total (Step 15d: "ok" was 1 output token, 98 in total).
                    hidden = usage.get("total_tokens", 0) - usage.get("input_tokens", 0) - usage.get("output_tokens", 0)
                    if hidden > 0:
                        row["output"] += hidden
                        row["reasoning"] += hidden

    def on_llm_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        with self._lock:
            self._started.pop(run_id, None)

    def total(self) -> int:
        with self._lock:
            return sum(r["input"] + r["output"] for r in self.by_node.values())

    def summary(self) -> dict[str, dict]:
        """Per node: calls, input and output tokens, seconds (rounded), for the audit log."""
        with self._lock:
            return {node: {**r, "seconds": round(r["seconds"], 2)} for node, r in sorted(self.by_node.items())}
