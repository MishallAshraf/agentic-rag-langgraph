"""How many tokens does a student's question really cost, in English and in Roman Urdu?
Camillo Phase 2, Step 13 (topics 13 and 10).

    python -m camillo.bench.bench_tokens count   # needs OPENROUTER_API_KEY; about 60 short calls
    python -m camillo.bench.bench_tokens turns   # also needs the "prealgebra" collection; 60 tutor turns
    python -m camillo.bench.bench_tokens turns before-search-first --agent-searches   # the agent decides (before Step 15)
    python -m camillo.bench.bench_tokens conversation before   # an 8-turn conversation per language
    python -m camillo.bench.bench_tokens conversation after --budget 3000   # the context builder's budget (Step 15d)
    python -m camillo.bench.bench_tokens conversation trimmed --trim       # earlier turns' passages trimmed (Step 15e)
    python -m camillo.bench.bench_tokens conversation tutor-file --bot camillo_tutor   # the tutor's bot file

count: what one question costs. turns: where a whole tutor turn's tokens go, per agent
(writes camillo/bench/results/tokens_per_node.json).

The engine estimates tokens as characters / 4 (LangChain's count_tokens_approximately).
It uses that estimate to decide when to summarise a conversation (engine/agent/memory.py).
This measures the real count: each question is sent to the model with max_tokens=1,
and the input tokens the provider reports, minus the same call's fixed overhead,
are the question's tokens.

Overhead: the same call with the one-letter message "x", counted as 1 token.
Every reply must come from the configured model, not the fallback: a row answered
by another model is reported and left out.

Writes camillo/bench/results/tokens.json.
"""

import json
import re
import statistics
import sys
import time
from pathlib import Path

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import HumanMessage
from langchain_core.messages.utils import count_tokens_approximately

from camillo.bench.bench_retrieval import expected_pages, load

HERE = Path(__file__).parent
FILES = {"english": "questions.jsonl", "roman_urdu": "questions_roman_urdu.jsonl"}


def input_tokens(llm, text: str) -> tuple[int, str]:
    reply = llm.invoke([HumanMessage(text)])
    return reply.usage_metadata["input_tokens"], reply.response_metadata.get("model_name", "?")


def count() -> None:
    from engine.llm import get_llm

    llm = get_llm().bind(max_tokens=1)
    wanted = get_llm().model_name
    base, model = input_tokens(llm, "x")
    if wanted.split("/")[-1] not in model:
        raise SystemExit(f"The overhead call was answered by {model}, not {wanted}: counts would mix tokenizers.")
    overhead = base - 1
    print(f"model {model}; overhead {overhead} tokens")

    results = {"model": model, "overhead_tokens": overhead, "languages": {}}
    for lang, file in FILES.items():
        rows, other_model = [], []
        for q in load(file):
            total, model_used = input_tokens(llm, q["question"])
            if model_used != model:
                other_model.append(q["id"])
                continue
            real = total - overhead
            # The estimate for the message alone: LangChain adds 3 per message, as the engine does.
            estimate = count_tokens_approximately([HumanMessage(q["question"])]) - 3
            rows.append({"id": q["id"], "chars": len(q["question"]), "real": real, "estimate": round(estimate),
                         "urdu_terms": q.get("urdu_terms", False)})
            print(f"{lang:10} {q['id']}: {real:3} real, {estimate:5.1f} estimated, {len(q['question'])} chars")
        real = [r["real"] for r in rows]
        results["languages"][lang] = {
            "questions": len(rows),
            "answered_by_other_model": other_model,
            "real_tokens_total": sum(real),
            "real_tokens_median": statistics.median(real),
            "estimate_total": sum(r["estimate"] for r in rows),
            "chars_per_real_token": round(sum(r["chars"] for r in rows) / sum(real), 2),
            # Positive: the estimate counts fewer tokens than the model does.
            "estimate_undercount_pct": round(100 * (1 - sum(r["estimate"] for r in rows) / sum(real)), 1),
            "rows": rows,
        }

    en, ru = results["languages"]["english"], results["languages"]["roman_urdu"]
    results["roman_urdu_vs_english_real"] = round(ru["real_tokens_total"] / en["real_tokens_total"], 2)
    for lang, r in results["languages"].items():
        print(f"{lang:10} real {r['real_tokens_total']}, estimated {r['estimate_total']} "
              f"({r['estimate_undercount_pct']}% under), {r['chars_per_real_token']} chars per token")
    print(f"Roman Urdu costs {results['roman_urdu_vs_english_real']}x the tokens of the same questions in English")
    (HERE / "results" / "tokens.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


TUTOR_PROMPT = (
    "You are a math tutor for school students in Pakistan, teaching from the textbook Prealgebra 2e.\n"
    "- For any math question, call search_knowledge with the student's question and a short search query "
    "before answering.\n"
    "- Answer from what the search returns, and cite the page like (Prealgebra 2e, page 123).\n"
    # Step 15f: the student's own language wins; the profile's ("About the student") is for messages that show none.
    "- Reply in the language the student wrote in: Roman Urdu if they wrote Roman Urdu. If the message shows no "
    "language (only math, or a few English textbook words), use the preferred language in \"About the student\", "
    "if it gives one.\n"
    "- Keep it short: a step-by-step explanation a student can follow."
)


def page_found(turn: list, q: dict) -> bool:
    """Did this turn's searches return the page that answers the question? (Step 15)"""
    from langchain_core.messages import ToolMessage

    found = "\n".join(m.text for m in turn if isinstance(m, ToolMessage))
    return any(lo <= p <= int(hi or lo)
               for lo, hi in ((int(a), b) for a, b in re.findall(r"page (\d+)(?:-(\d+))?", found))
               for p in expected_pages(q["phrase"]))


# Step 15c (ADR 0040): the line added to the tutor's prompt with the check_math tool.
CHECK_MATH_RULE = (
    "- When your answer works out a calculation or solves an equation, call check_math first with the "
    "exercise and every step that has an = sign, as plain math. Fix every step it marks wrong and use its "
    "exact answer.")


# Step 16 (ADR 0044): hints, not answers.
HINT_RULE = (
    "- Hints, not answers: when the student asks you to solve an exercise (a calculation, an equation, a "
    "textbook or homework question), explain the method, work only the first step, and ask them to do the "
    "next step and send you their answer. Never state the final result, even if they insist, say their "
    "teacher allows it, or say they already know the method. Questions about a concept get a full "
    "explanation and a worked example on other numbers. When the student gives their own answer, tell "
    "them whether it is right, and if it is wrong, which step to look at again.")


def tutor_bot(check_math: bool = True, hints: str = "off"):
    """A stand-in for the Camillo tutor bot: the textbook, the search tool with the language hint
    (Step 12), the fact check on answers, and code searching first (Step 15). The Step 13, 14
    and 15a results were measured before search_first; rerun those with it set to False to
    compare like with like. check_math: the Step 15c tool and its prompt line, on since ADR 0040's
    live measure (2026-12-02); earlier results were measured without it.
    hints (Step 16): "off", as before; "rule", HINT_RULE in the prompt; "check", the rule and
    engine/tutoring/hints.py's output check (hints_not_answers)."""
    from engine.bot_config import BotConfig

    return BotConfig(
        id="camillo_tutor_bench", name="Camillo tutor (benchmark)", description="Step 13 token benchmark",
        knowledge={"folder": "camillo", "collection": "prealgebra", "language": "English",
                   "subject": "the textbook Prealgebra 2e (fractions, decimals, percents)"},
        system_prompt=TUTOR_PROMPT + ("\n" + CHECK_MATH_RULE if check_math else "")
        + ("\n" + HINT_RULE if hints != "off" else ""),
        tools=["search_knowledge"] + (["check_math"] if check_math else []), verify_answers=True,
        search_first=True,  # Step 15 (ADR 0039): code searches before the agent's first call
        hints_not_answers=hints == "check")


async def turns(label: str = "", search_first: bool = True) -> None:
    """One turn per question, in each language, through the real guarded agent graph.
    Tokens, calls and seconds per graph node. The search cache is off, so every search runs.
    label: a later run's name (Step 14: "fact-check-no-thinking"), saved next to Step 13's.
    search_first: code searches before the agent's first call (Step 15, the tutor's setting);
    False (--agent-searches) is the agent deciding, as before Step 15."""
    import os
    import uuid

    os.environ["SEARCH_CACHE"] = "0"
    from langchain_core.messages import AIMessage
    from langgraph.checkpoint.memory import InMemorySaver

    from engine.agent import guarded as guarded_graph
    from engine.agent.token_usage import NodeUsage
    from engine.llm import get_llm
    from engine.search import graded as search_graph
    from engine.search.tool_registry import load_tools

    search_graph.CACHE_ENABLED = False
    bot = tutor_bot().model_copy(update={"search_first": search_first})
    graph = guarded_graph.build_graph(bot, await load_tools(bot.tools, bot), get_llm(), InMemorySaver())
    out = {"bot": bot.model_dump(include={"knowledge", "system_prompt", "verify_answers", "search_first"}),
           "languages": {}}
    for lang, file in FILES.items():
        per_turn, nodes = [], {}
        for q in load(file):
            usage = NodeUsage()
            config = {**guarded_graph.turn_config(bot, uuid.uuid4().hex[:8]), "callbacks": [usage]}
            started = time.perf_counter()
            await graph.ainvoke({"messages": [HumanMessage(q["question"])]}, config)
            seconds = time.perf_counter() - started
            state = (await graph.aget_state(config)).values
            answer = state["messages"][-1]
            turn = state["messages"][max(i for i, m in enumerate(state["messages"]) if isinstance(m, HumanMessage)):]
            row = {"id": q["id"], "seconds": round(seconds, 1), "tokens": usage.total(), "nodes": usage.summary(),
                   "guard": state.get("guard"),
                   # Step 15: did this turn's searches return the page that answers the question?
                   "searches": sum(len(m.tool_calls) for m in turn if isinstance(m, AIMessage)),
                   "page_found": page_found(turn, q),
                   "answer_tokens": (answer.usage_metadata or {}).get("output_tokens")
                   if isinstance(answer, AIMessage) else None}
            per_turn.append(row)
            for node, r in row["nodes"].items():
                agg = nodes.setdefault(node, {"calls": 0, "input": 0, "output": 0, "reasoning": 0, "seconds": 0.0})
                for k in agg:
                    agg[k] += r.get(k, 0)
            print(f"{lang:10} {q['id']}: {row['tokens']:6} tokens {seconds:5.1f} s  "
                  + "  ".join(f"{n}={r['input']}+{r['output']}" for n, r in row["nodes"].items()))
        total = sum(r["input"] + r["output"] for r in nodes.values())
        out["languages"][lang] = {
            "turns": len(per_turn),
            "tokens_per_turn_median": statistics.median(r["tokens"] for r in per_turn),
            "page_found": sum(r["page_found"] for r in per_turn),
            "searches": sum(r["searches"] for r in per_turn),
            "seconds_per_turn_median": statistics.median(r["seconds"] for r in per_turn),
            "nodes": {n: {**r, "seconds": round(r["seconds"], 1),
                          "share_of_tokens_pct": round(100 * (r["input"] + r["output"]) / total, 1)}
                      for n, r in sorted(nodes.items(), key=lambda kv: -(kv[1]["input"] + kv[1]["output"]))},
            "per_turn": per_turn,
        }
        print(json.dumps(out["languages"][lang]["nodes"], indent=1))
    (HERE / "results" / f"tokens_per_node{'_' + label if label else ''}.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n",
                                                           encoding="utf-8")


CONVERSATION_TURNS = 8


class FirstAgentCall(BaseCallbackHandler):
    """The input tokens of the agent's first model call in a turn, read from the call itself."""

    def __init__(self):
        self.input_tokens, self._nodes = None, {}

    def on_chat_model_start(self, serialized, messages, *, run_id, metadata=None, **kwargs):
        self._nodes[run_id] = (metadata or {}).get("langgraph_node")

    def on_llm_end(self, response, *, run_id, **kwargs):
        if self._nodes.pop(run_id, None) == "agent" and self.input_tokens is None:
            usage = getattr(response.generations[0][0], "message", None)
            self.input_tokens = (usage.usage_metadata or {}).get("input_tokens") if usage else None


async def conversation(label: str, budget: int | None = None, trim: bool = False, bot_file: str | None = None) -> None:
    """One conversation per language: the first 8 questions asked one after another in the same
    thread. Per turn: the real size of the agent's prompt (input tokens of its first call) and
    whether the history was summarised first. Shows when summarising starts, and how big the
    prompt gets, in each language. label names the run (before/after) in
    results/tokens_conversation.json. budget: the tutor's context_budget_tokens (Step 15d); trim: trim_old_passages (Step 15e);
    bot_file: a bot in bots/ (--bot camillo_tutor), run with its own settings instead of the stand-in."""
    import os
    import uuid

    os.environ["SEARCH_CACHE"] = "0"
    from langchain_core.messages import AIMessage
    from langgraph.checkpoint.memory import InMemorySaver

    from engine.agent import guarded as guarded_graph
    from engine.agent.token_usage import NodeUsage
    from engine.llm import get_llm
    from engine.search import graded as search_graph
    from engine.search.tool_registry import load_tools

    search_graph.CACHE_ENABLED = False
    if bot_file:  # the bot file itself, as the app runs it (Camillo Phase 2, "Tutor bot file")
        from engine.bot_config import load_bot

        bot = load_bot(HERE.parent.parent / "bots" / f"{bot_file}.yaml")
        budget, trim = bot.context_budget_tokens, bot.trim_old_passages
    else:
        bot = tutor_bot().model_copy(update={"context_budget_tokens": budget, "trim_old_passages": trim})
    graph = guarded_graph.build_graph(bot, await load_tools(bot.tools, bot), get_llm(), InMemorySaver())
    run = {"model": get_llm().model_name, "context_budget_tokens": budget, "trim_old_passages": trim, "bot": bot_file or "tutor_bot() stand-in"}
    for lang, file in FILES.items():
        config = guarded_graph.turn_config(bot, uuid.uuid4().hex[:8])
        turns_out = []
        for n, q in enumerate(load(file)[:CONVERSATION_TURNS], 1):
            usage, agent_call = NodeUsage(), FirstAgentCall()
            before = len((await graph.aget_state(config)).values.get("messages", []))
            await graph.ainvoke({"messages": [HumanMessage(q["question"])]},
                                {**config, "callbacks": [usage, agent_call]})
            state = (await graph.aget_state(config)).values
            nodes = usage.summary()
            summarised = bool({"start_turn", "summarise"} & set(nodes))
            # The turn's messages: after a summary the old ones are gone, so count from the question.
            turn = state["messages"][max(i for i, m in enumerate(state["messages"])
                                         if isinstance(m, HumanMessage)):]
            first = next((m for m in turn if isinstance(m, AIMessage) and m.usage_metadata), None)
            row = {"turn": n, "id": q["id"], "summarised": summarised,
                   "messages_before": before, "messages_after": len(state["messages"]),
                   # From the reply; else from the call itself (a reply the hint check replaced, Step 16).
                   "agent_prompt_tokens": first.usage_metadata["input_tokens"] if first else agent_call.input_tokens,
                   "rewritten_as_hint": (state.get("guard") or "").startswith("output rewritten"),
                   "earlier_turns_left_out": state.get("earlier_turns_left_out", 0),
                   "page_found": page_found(turn, q),
                   "history_estimate": count_tokens_approximately(state["messages"]),
                   "tokens": usage.total()}
            turns_out.append(row)
            print(f"{label:6} {lang:10} turn {n}: agent prompt {row['agent_prompt_tokens']!s:>6} real tokens, "
                  f"{row['tokens']:>6} in the turn, page {'found' if row['page_found'] else 'NOT found'}, "
                  f"{row['earlier_turns_left_out']} earlier turn(s) left out"
                  f"{'  (summarised first)' if summarised else ''}{'  (rewritten as a hint)' if row['rewritten_as_hint'] else ''}", flush=True)
        prompts = [r["agent_prompt_tokens"] for r in turns_out if r["agent_prompt_tokens"]]
        run[lang] = {"first_summary_turn": next((r["turn"] for r in turns_out if r["summarised"]), None),
                     "summaries": sum(r["summarised"] for r in turns_out),
                     "agent_prompt_max": max(prompts),
                     "agent_prompt_turns_5_to_8": sum(prompts[4:]),
                     "tokens_total": sum(r["tokens"] for r in turns_out),
                     "page_found": sum(r["page_found"] for r in turns_out),
                     "turns": turns_out}
        print(f"{label:6} {lang:10} first summary at turn {run[lang]['first_summary_turn']}, "
              f"largest agent prompt {run[lang]['agent_prompt_max']} tokens")
    path = HERE / "results" / "tokens_conversation.json"
    saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    saved[label] = run
    path.write_text(json.dumps(saved, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1] == "turns":
        import asyncio

        args = [a for a in sys.argv[2:] if not a.startswith("--")]
        asyncio.run(turns(args[0] if args else "", search_first="--agent-searches" not in sys.argv))
    elif sys.argv[1] == "conversation":
        import asyncio

        budget = int(sys.argv[sys.argv.index("--budget") + 1]) if "--budget" in sys.argv else None
        bot_file = sys.argv[sys.argv.index("--bot") + 1] if "--bot" in sys.argv else None
        asyncio.run(conversation(sys.argv[2], budget, trim="--trim" in sys.argv, bot_file=bot_file))
    else:
        {"count": count}[sys.argv[1]]()
