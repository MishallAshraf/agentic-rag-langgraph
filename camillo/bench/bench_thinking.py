"""Should the tutor think before every answer? Camillo Phase 2, Step 14 (topics 14 and 40).

    python -m camillo.bench.bench_thinking turns always      # 60 tutor turns with one setting
    python -m camillo.bench.bench_thinking turns hard_only   # (the three can run at the same time)
    python -m camillo.bench.bench_thinking turns never
    python -m camillo.bench.bench_thinking judge             # Sonnet 5.5 judges every final answer

The 30 questions in English and in Roman Urdu, one turn each, through the guarded tutor graph
with the bot's thinking setting: always (the model's default), hard_only (a small check
decides per question, engine/tutoring/difficulty.py) or never. Per turn: tokens, reasoning tokens and
seconds per agent, the difficulty the check chose, and the final answer with its passages.

judge: a stronger model reads each final answer with the passages the tutor found. It answers
two questions: is every claim in the passages, and is the math right? Step 14a showed that
settings must be judged on real answers, not on tokens alone. Writes
camillo/bench/results/thinking.json.
"""

import asyncio
import json
import statistics
import sys
import time
import uuid
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from pydantic import BaseModel, Field

from camillo.bench.bench_retrieval import load
from camillo.bench.bench_tokens import FILES, tutor_bot

HERE = Path(__file__).parent
RUNS = HERE / "cache"  # raw turns with answers; the summary goes to results/thinking.json
STRONG_MODEL = "anthropic/claude-sonnet-5.5"
SETTINGS = ("always", "hard_only", "never")

JUDGE_PROMPT = """You review a math tutor's answer to a student, using the textbook passages the tutor found.
supported: every factual claim and every page citation in the answer is backed by the passages. Saying the material does not cover something is allowed.
math_correct: every calculation, worked example and final result in the answer is mathematically right, whether or not it is in the passages.
Ignore style and language (English or Roman Urdu)."""


class Review(BaseModel):
    supported: bool = Field(description="Every claim and citation is backed by the passages.")
    math_correct: bool = Field(description="Every calculation and result is right.")
    problems: str = Field(description="What is unsupported or wrong; empty if nothing.")


async def turns(setting: str) -> None:
    import os

    os.environ["SEARCH_CACHE"] = "0"
    from langgraph.checkpoint.memory import InMemorySaver

    from engine.agent import guarded as guarded_graph
    from engine.agent.token_usage import NodeUsage
    from engine.llm import get_llm
    from engine.search import graded as search_graph
    from engine.search.tool_registry import load_tools

    search_graph.CACHE_ENABLED = False
    bot = tutor_bot().model_copy(update={"thinking": setting})
    graph = guarded_graph.build_graph(bot, await load_tools(bot.tools, bot), get_llm(), InMemorySaver())
    rows = []
    for lang, file in FILES.items():
        for q in load(file):
            usage = NodeUsage()
            config = {**guarded_graph.turn_config(bot, uuid.uuid4().hex[:8]), "callbacks": [usage]}
            started = time.perf_counter()
            await graph.ainvoke({"messages": [HumanMessage(q["question"])]}, config)
            seconds = time.perf_counter() - started
            state = (await graph.aget_state(config)).values
            answer = state["messages"][-1]
            rows.append({"id": q["id"], "lang": lang, "question": q["question"], "seconds": round(seconds, 1),
                         "tokens": usage.total(), "nodes": usage.summary(), "guard": state.get("guard"),
                         "difficulty": state.get("difficulty"),
                         "answer": answer.text if isinstance(answer, AIMessage) else None,
                         "sources": "\n\n".join(m.text for m in state["messages"] if isinstance(m, ToolMessage))})
            agent = usage.summary().get("agent", {})
            print(f"{setting:9} {lang:10} {q['id']}: {state.get('difficulty') or '-':4} {rows[-1]['tokens']:6} tokens "
                  f"{seconds:5.1f} s  agent reasoning {agent.get('reasoning', 0)}")
    RUNS.mkdir(exist_ok=True)
    (RUNS / f"thinking_{setting}.json").write_text(json.dumps(rows, ensure_ascii=False) + "\n", encoding="utf-8")


async def judge() -> None:
    from engine.llm import STRUCTURED_METHOD, get_llm

    reviewer = get_llm(model=STRONG_MODEL).with_structured_output(Review, method=STRUCTURED_METHOD)
    out = {"judge": STRONG_MODEL, "settings": {}}
    for setting in SETTINGS:
        path = RUNS / f"thinking_{setting}.json"
        if not path.exists():
            continue
        rows = json.loads(path.read_text(encoding="utf-8"))

        async def review(r):
            if not r["answer"]:
                return None
            if not r["sources"]:  # answered without searching: only the math can be judged
                r["sources"] = "(the tutor searched nothing)"
            return await reviewer.ainvoke([SystemMessage(JUDGE_PROMPT), HumanMessage(
                f"Student's question:\n{r['question']}\n\nPassages:\n{r['sources']}\n\nTutor's answer:\n{r['answer']}")])

        reviews = []
        for i in range(0, len(rows), 6):  # a few at a time
            reviews += await asyncio.gather(*(review(r) for r in rows[i:i + 6]))
        per_lang = {}
        for lang in ("english", "roman_urdu"):
            rs = [(r, v) for r, v in zip(rows, reviews, strict=True) if r["lang"] == lang]
            agent = [r["nodes"].get("agent", {}) for r, _ in rs]
            per_lang[lang] = {
                "turns": len(rs),
                "easy": sum(r["difficulty"] == "easy" for r, _ in rs),
                "tokens_per_turn_median": statistics.median(r["tokens"] for r, _ in rs),
                "seconds_per_turn_median": statistics.median(r["seconds"] for r, _ in rs),
                "agent_output_tokens": sum(a.get("output", 0) for a in agent),
                "agent_reasoning_tokens": sum(a.get("reasoning", 0) for a in agent),
                "agent_seconds": round(sum(a.get("seconds", 0) for a in agent), 1),
                "revisions": sum(a.get("calls", 0) >= 3 for a in agent),
                "supported": sum(bool(v and v.supported) for _, v in rs),
                "math_correct": sum(bool(v and v.math_correct) for _, v in rs),
                "both": sum(bool(v and v.supported and v.math_correct) for _, v in rs),
                "guards": sorted({r["guard"] or "-" for r, _ in rs}),
                "problems": {r["id"]: v.problems for r, v in rs if v and not (v.supported and v.math_correct)},
            }
            p = per_lang[lang]
            print(f"{setting:9} {lang:10} easy {p['easy']:2}/30  {p['tokens_per_turn_median']:7} tokens "
                  f"{p['seconds_per_turn_median']:5} s  agent reasoning {p['agent_reasoning_tokens']:6}  "
                  f"supported {p['supported']}/30  math right {p['math_correct']}/30  both {p['both']}/30")
        out["settings"][setting] = per_lang
    (HERE / "results" / "thinking.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n",
                                                    encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1] == "turns":
        asyncio.run(turns(sys.argv[2]))
    else:
        asyncio.run(judge())
