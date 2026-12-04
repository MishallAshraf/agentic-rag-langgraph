"""Can a cheaper model do a Camillo job? Camillo Phase 2, Step 14c (topic 15).

    python -m camillo.bench.bench_models prices        # today's OpenRouter prices for the candidates
    python -m camillo.bench.bench_models check <name>  # the fact check on the 60 real drafts
    python -m camillo.bench.bench_models turns <name>  # 60 tutor turns, the tutor on <name>
    python -m camillo.bench.bench_models judge [names] # Sonnet 5.5 judges the answers; the summary

<name> is a key of CANDIDATES. Each candidate runs alone: the fallback list is removed, so a
failing model fails instead of being answered by another one. The model that answered is
recorded from every reply.

check: the engine's fact-check prompt and schema on the 60 real first drafts Sonnet 5.5
labelled in Step 14a (camillo/evals/fact_check_drafts.jsonl), twice each. A reply that doesn't
parse counts as a failed check, which is what the engine would do with it (it asks for a
revision).

turns: the same 60 questions as Steps 13 and 14b through the guarded graph. Only the tutor
(the agent node) runs on the candidate; the input check, search grader and fact check stay on
Claude Haiku 5.5. judge then asks Sonnet 5.5 the Step 14b questions about every final answer:
are its claims in the passages, and is its math right?

Cost per turn: each node's tokens times its model's price from `prices`.
Writes camillo/bench/results/models.json.
"""

import asyncio
import json
import re
import statistics
import sys
import time
import uuid
from datetime import date
from pathlib import Path

from langchain_core.callbacks import AsyncCallbackHandler
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from camillo.bench.bench_retrieval import load

HERE = Path(__file__).parent
RUNS = HERE / "cache"
DRAFTS = HERE.parent / "evals" / "fact_check_drafts.jsonl"
PRICES = HERE / "results" / "model_prices.json"
STRONG_MODEL = "anthropic/claude-sonnet-5.5"
MAIN = "haiku"
CANDIDATES = {
    "haiku": "anthropic/claude-haiku-5.5",  # today's model for every job
    "gpt-5-nano": "openai/gpt-5-nano",
    "glm-5.3-flash": "z-ai/glm-5.3-flash",
}
REPEATS = 2
AT_ONCE = 6
JUDGE_AT_ONCE = 3  # OpenRouter holds credit for every call in flight; fewer at once need less


def only(model: str):
    """The model with no fallback: a failure is the candidate's failure."""
    from engine.llm import get_llm

    llm = get_llm(model=model)
    body = {k: v for k, v in (llm.extra_body or {}).items() if k != "models"}
    return llm.model_copy(update={"extra_body": body or None})


class AnsweredBy(AsyncCallbackHandler):
    """Which model answered each node's calls, from the replies themselves."""

    def __init__(self):
        self.nodes: dict[str, set] = {}
        self.node_of: dict = {}

    async def on_chat_model_start(self, serialized, messages, *, run_id, metadata=None, **kwargs):
        self.node_of[run_id] = (metadata or {}).get("langgraph_node", "outside a graph")

    async def on_llm_end(self, response, *, run_id, **kwargs):
        for gen in response.generations[0]:
            model = getattr(gen, "message", None) and gen.message.response_metadata.get("model_name")
            self.nodes.setdefault(self.node_of.pop(run_id, "?"), set()).add(model or "?")


def prices() -> None:
    import urllib.request

    with urllib.request.urlopen("https://openrouter.ai/api/v1/models", timeout=30) as r:
        models = {m["id"]: m for m in json.load(r)["data"]}
    out = {"fetched": date.today().isoformat(), "source": "https://openrouter.ai/api/v1/models",
           "usd_per_million_tokens": {}}
    for name, model in [*CANDIDATES.items(), ("sonnet (judge)", STRONG_MODEL)]:
        p = models[model]["pricing"]
        out["usd_per_million_tokens"][model] = {"input": round(float(p["prompt"]) * 1e6, 4),
                                                "output": round(float(p["completion"]) * 1e6, 4)}
        print(f"{name:15} {model:30} in ${out['usd_per_million_tokens'][model]['input']}  "
              f"out ${out['usd_per_million_tokens'][model]['output']}")
    PRICES.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")


async def check(name: str) -> None:
    from engine.agent.fact_checked import CHECKER_PROMPT, Verdict
    from engine.llm import STRUCTURED_METHOD

    checker = only(CANDIDATES[name]).with_structured_output(Verdict, method=STRUCTURED_METHOD, include_raw=True)
    items = [json.loads(line) for line in DRAFTS.read_text(encoding="utf-8").splitlines()]

    async def one(r, attempt):
        started = time.perf_counter()
        row = {"id": r["id"], "attempt": attempt, "lang": r["lang"], "reference_supported": r["reference_supported"]}
        try:
            out = await checker.ainvoke([SystemMessage(CHECKER_PROMPT), HumanMessage(r["check_input"])])
            raw, parsed = out["raw"], out["parsed"]
            usage = raw.usage_metadata or {}
            row |= {"said_supported": parsed.supported if parsed else None, "parsed": parsed is not None,
                    "input": usage.get("input_tokens", 0), "output": usage.get("output_tokens", 0),
                    "reasoning": (usage.get("output_token_details") or {}).get("reasoning", 0),
                    "model": raw.response_metadata.get("model_name")}
        except Exception as e:  # the engine treats a failed check as "revise"
            row |= {"said_supported": None, "parsed": False, "error": f"{type(e).__name__}: {e}"[:300],
                    "model": None, "reasoning": 0} | spent(row | {"error": str(e)})
        row["seconds"] = round(time.perf_counter() - started, 2)
        return row

    jobs = [(r, a) for r in items for a in range(REPEATS)]
    rows = []
    for i in range(0, len(jobs), AT_ONCE):
        rows += await asyncio.gather(*(one(r, a) for r, a in jobs[i:i + AT_ONCE]))
        print(f"{name}: {len(rows)}/{len(jobs)}", flush=True)
    RUNS.mkdir(exist_ok=True)
    (RUNS / f"models_check_{name}.json").write_text(json.dumps(rows, ensure_ascii=False) + "\n", encoding="utf-8")


async def turns(name: str) -> None:
    import os

    os.environ["SEARCH_CACHE"] = "0"
    from langgraph.checkpoint.memory import InMemorySaver

    from camillo.bench.bench_tokens import FILES, tutor_bot
    from engine.agent import guarded as guarded_graph
    from engine.agent.token_usage import NodeUsage
    from engine.llm import get_llm
    from engine.search import graded as search_graph
    from engine.search.tool_registry import load_tools

    search_graph.CACHE_ENABLED = False
    bot = tutor_bot()
    graph = guarded_graph.build_graph(bot, await load_tools(bot.tools, bot), get_llm(), InMemorySaver(),
                                    agent_llm=only(CANDIDATES[name]))
    rows = []
    for lang, file in FILES.items():
        for q in load(file):
            usage, answered = NodeUsage(), AnsweredBy()
            config = {**guarded_graph.turn_config(bot, uuid.uuid4().hex[:8]), "callbacks": [usage, answered]}
            started = time.perf_counter()
            error = None
            try:
                await graph.ainvoke({"messages": [HumanMessage(q["question"])]}, config)
            except Exception as e:  # a candidate that breaks a turn: recorded, not hidden
                error = f"{type(e).__name__}: {e}"[:300]
            seconds = time.perf_counter() - started
            state = (await graph.aget_state(config)).values
            answer = state.get("messages", [None])[-1]
            rows.append({"id": q["id"], "lang": lang, "question": q["question"], "seconds": round(seconds, 1),
                         "tokens": usage.total(), "nodes": usage.summary(), "guard": state.get("guard"),
                         "answered_by": {n: sorted(m) for n, m in answered.nodes.items()}, "error": error,
                         "answer": answer.text if isinstance(answer, AIMessage) and not error else None,
                         "sources": "\n\n".join(m.text for m in state.get("messages", [])
                                                if isinstance(m, ToolMessage))})
            agent = usage.summary().get("agent", {})
            print(f"{name:13} {lang:10} {q['id']}: {rows[-1]['tokens']:6} tokens {seconds:5.1f} s  "
                  f"agent calls {agent.get('calls', 0)}  {error or ''}", flush=True)
    RUNS.mkdir(exist_ok=True)
    (RUNS / f"models_turns_{name}.json").write_text(json.dumps(rows, ensure_ascii=False) + "\n", encoding="utf-8")


def spent(row: dict) -> dict:
    """Tokens of a check. A reply cut off at the length limit raises before its usage is read,
    but the error message carries the counts; such a call is paid in full."""
    found = re.search(r"completion_tokens=(\d+), prompt_tokens=(\d+)", row.get("error") or "")
    if found:
        return {"input": int(found[2]), "output": int(found[1])}
    return {"input": row.get("input", 0), "output": row.get("output", 0)}


def cost(nodes: dict, agent_model: str, price: dict) -> float:
    total = 0.0
    for node, n in nodes.items():
        p = price[agent_model if node == "agent" else CANDIDATES[MAIN]]
        total += (n.get("input", 0) * p["input"] + n.get("output", 0) * p["output"]) / 1e6
    return total


async def judge(names: list[str]) -> None:
    """names: the tutors to send to the judge now (default: all). Reviews are saved per model,
    so a judged model is never paid for twice; the summary covers every model with reviews."""
    from camillo.bench.bench_thinking import JUDGE_PROMPT, Review
    from engine.llm import STRUCTURED_METHOD, get_llm

    price = json.loads(PRICES.read_text(encoding="utf-8"))
    per_m = price["usd_per_million_tokens"]
    out = {"judge": STRONG_MODEL, "prices": price, "fact_check": {}, "tutor": {}}

    for name, model in CANDIDATES.items():
        path = RUNS / f"models_check_{name}.json"
        if not path.exists():
            continue
        rows = [x | spent(x) for x in json.loads(path.read_text(encoding="utf-8"))]
        bad = [x for x in rows if not x["reference_supported"]]
        good = [x for x in rows if x["reference_supported"]]
        usd = sum(x["input"] * per_m[model]["input"] + x["output"] * per_m[model]["output"] for x in rows) / 1e6
        out["fact_check"][name] = {
            "model": model, "checks": len(rows),
            "failed_when_reference_failed": f"{sum(x['said_supported'] is not True for x in bad)}/{len(bad)}",
            "failed_when_reference_passed": f"{sum(x['said_supported'] is not True for x in good)}/{len(good)}",
            "unparsed_or_error": sum(not x["parsed"] for x in rows),
            "answered_by": sorted({x["model"] or "-" for x in rows}),
            "cut_off_at_length_limit": sum("LengthFinishReasonError" in (x.get("error") or "") for x in rows),
            "output_tokens_median": statistics.median(x["output"] for x in rows),
            "seconds_median": statistics.median(x["seconds"] for x in rows),
            "usd_per_1000_checks": round(usd / len(rows) * 1000, 3)}
        f = out["fact_check"][name]
        print(f"check {name:13} caught {f['failed_when_reference_failed']}  wrongly failed "
              f"{f['failed_when_reference_passed']}  unparsed {f['unparsed_or_error']} "
              f"(cut off {f['cut_off_at_length_limit']})  "
              f"{f['seconds_median']} s  ${f['usd_per_1000_checks']}/1000  {f['answered_by']}")

    reviewer = get_llm(model=STRONG_MODEL).with_structured_output(Review, method=STRUCTURED_METHOD)
    for name, model in CANDIDATES.items():
        path = RUNS / f"models_turns_{name}.json"
        if not path.exists():
            continue
        rows = json.loads(path.read_text(encoding="utf-8"))
        saved = RUNS / f"models_reviews_{name}.json"
        if not saved.exists() and name not in (names or CANDIDATES):
            continue

        async def review(r):
            if not r["answer"]:
                return None
            return await reviewer.ainvoke([SystemMessage(JUDGE_PROMPT), HumanMessage(
                f"Student's question:\n{r['question']}\n\nPassages:\n{r['sources'] or '(the tutor searched nothing)'}"
                f"\n\nTutor's answer:\n{r['answer']}")])

        if saved.exists():
            reviews = [v and Review(**v) for v in json.loads(saved.read_text(encoding="utf-8"))]
        else:
            reviews = []
            for i in range(0, len(rows), JUDGE_AT_ONCE):
                reviews += await asyncio.gather(*(review(r) for r in rows[i:i + JUDGE_AT_ONCE]))
            saved.write_text(json.dumps([v and v.model_dump() for v in reviews], ensure_ascii=False) + "\n",
                             encoding="utf-8")
        per_lang = {}
        for lang in ("english", "roman_urdu"):
            rs = [(r, v) for r, v in zip(rows, reviews, strict=True) if r["lang"] == lang]
            per_lang[lang] = {
                "turns": len(rs),
                "errors": sum(bool(r["error"]) for r, _ in rs),
                "answered_by_agent": sorted({m for r, _ in rs for m in r["answered_by"].get("agent", [])}),
                "tokens_per_turn_median": statistics.median(r["tokens"] for r, _ in rs),
                "seconds_per_turn_median": statistics.median(r["seconds"] for r, _ in rs),
                "revisions": sum(r["nodes"].get("agent", {}).get("calls", 0) >= 3 for r, _ in rs),
                "usd_per_1000_turns": round(sum(cost(r["nodes"], model, per_m) for r, _ in rs) / len(rs) * 1000, 3),
                "agent_usd_per_1000_turns": round(sum(cost({"agent": r["nodes"].get("agent", {})}, model, per_m)
                                                      for r, _ in rs) / len(rs) * 1000, 3),
                "supported": sum(bool(v and v.supported) for _, v in rs),
                "math_correct": sum(bool(v and v.math_correct) for _, v in rs),
                "both": sum(bool(v and v.supported and v.math_correct) for _, v in rs),
                "problems": {r["id"]: (v.problems if v else r["error"] or "no answer")
                             for r, v in rs if not (v and v.supported and v.math_correct)},
            }
            p = per_lang[lang]
            print(f"tutor {name:13} {lang:10} both {p['both']}/30 (supported {p['supported']}, math {p['math_correct']})"
                  f"  {p['tokens_per_turn_median']} tokens  {p['seconds_per_turn_median']} s  revisions {p['revisions']}"
                  f"  ${p['usd_per_1000_turns']}/1000 turns (tutor ${p['agent_usd_per_1000_turns']})"
                  f"  errors {p['errors']}  {p['answered_by_agent']}")
        out["tutor"][name] = per_lang
    (HERE / "results" / "models.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n",
                                                  encoding="utf-8")


if __name__ == "__main__":
    command = sys.argv[1]
    if command == "prices":
        prices()
    elif command == "check":
        asyncio.run(check(sys.argv[2]))
    elif command == "turns":
        asyncio.run(turns(sys.argv[2]))
    else:
        asyncio.run(judge(sys.argv[2:]))
