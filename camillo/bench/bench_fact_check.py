"""Does the fact check need to think? Camillo Phase 2, Step 14 (topics 14 and 40).

    python -m camillo.bench.bench_fact_check build   # 20 tutor turns + Sonnet labels; writes the set
    python -m camillo.bench.bench_fact_check run     # the engine's fact check, thinking on / off / capped
    python -m camillo.bench.bench_fact_check drafts  # 60 real first drafts, Sonnet labels, both settings

Step 13 found that most of the fact check's output is hidden reasoning: Claude Haiku 5.5
thinks before its yes/no verdict. This measures what that thinking buys.

The set (camillo/evals/fact_check_set.jsonl, synthetic): real tutor answers with the passages
the tutor found, in English and Roman Urdu. An answer counts as clean only if a stronger
model (Sonnet 5.5) finds every claim in the passages. Each clean answer then gets a copy
with exactly one planted error, rotating three kinds: a changed number, a claim the passages
don't make, a wrong page in a citation. A pair differs only by that error, so a catch is a
catch of that error.

run: the engine's own checker (CHECKER_PROMPT, the Verdict schema, json_schema output) on
every item, twice per setting. Errors caught, clean answers wrongly failed, output and
reasoning tokens, seconds. Writes camillo/bench/results/fact_check.json.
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

HERE = Path(__file__).parent
SET = HERE.parent / "evals" / "fact_check_set.jsonl"
RESULTS = HERE / "results" / "fact_check.json"
STRONG_MODEL = "anthropic/claude-sonnet-5.5"
QUESTIONS = {"questions.jsonl": range(0, 10), "questions_roman_urdu.jsonl": range(10, 20)}
KINDS = {
    "number": "Change one number in a worked step or result so it no longer matches the passages "
              "(for example 4 1/8 becomes 4 3/8). Change nothing else.",
    "claim": "Add one short sentence stating a rule or fact about the topic that the passages do NOT "
             "contain. It must sound plausible and fit the answer's style. Change nothing else.",
    "citation": "Change the page number in one citation to a page that none of the passages come from. "
                "If the answer has no citation, add one wrong citation to an existing sentence. Change nothing else.",
}
SETTINGS = {
    "thinking (default)": None,
    "thinking capped at 200 tokens": {"max_tokens": 200},
    "no thinking": {"enabled": False},
}
REPEATS = 2


class Planted(BaseModel):
    answer: str = Field(description="The whole answer with exactly one error planted, in the answer's language.")
    error: str = Field(description="The planted error: the changed or added text, quoted from the new answer.")


PLANT_PROMPT = (
    "You help build a test set for a fact checker. You get passages from a textbook and a tutor's answer "
    "based on them. Plant exactly one error in the answer. {kind} Keep the language (English or Roman Urdu) "
    "and the formatting. Return the whole new answer and the error you planted."
)


async def build() -> None:
    import os

    os.environ["SEARCH_CACHE"] = "0"
    from langgraph.checkpoint.memory import InMemorySaver

    from camillo.bench.bench_tokens import tutor_bot
    from engine.agent import guarded
    from engine.agent.fact_checked import CHECKER_PROMPT, Verdict
    from engine.llm import STRUCTURED_METHOD, get_llm
    from engine.search import graded as search_graph
    from engine.search.tool_registry import load_tools

    search_graph.CACHE_ENABLED = False
    bot = tutor_bot()
    graph = guarded.build_graph(bot, await load_tools(bot.tools, bot), get_llm(), InMemorySaver())
    strong = get_llm(model=STRONG_MODEL)
    judge = strong.with_structured_output(Verdict, method=STRUCTURED_METHOD)
    planter = strong.with_structured_output(Planted, method=STRUCTURED_METHOD)

    items, dropped, kinds = [], [], list(KINDS)
    for file, picks in QUESTIONS.items():
        lang = "roman_urdu" if "roman" in file else "english"
        questions = load(file)
        for i in picks:
            q = questions[i]
            config = guarded.turn_config(bot, uuid.uuid4().hex[:8])
            await graph.ainvoke({"messages": [HumanMessage(q["question"])]}, config)
            messages = (await graph.aget_state(config)).values["messages"]
            sources = "\n\n".join(m.text for m in messages if isinstance(m, ToolMessage))
            answer = messages[-1]
            if not sources or not isinstance(answer, AIMessage) or not answer.text:
                dropped.append({"id": q["id"], "lang": lang, "why": "no search or no answer"})
                continue
            verdict = await judge.ainvoke([SystemMessage(CHECKER_PROMPT), HumanMessage(
                f"Sources:\n{sources}\n\nAnswer to check:\n{answer.text}")])
            if not verdict.supported:
                dropped.append({"id": q["id"], "lang": lang, "why": f"judge: {verdict.problems}"})
                print(f"{lang:10} {q['id']}: dropped, judge found {verdict.problems[:100]}")
                continue
            kind = kinds[len(items) // 2 % len(kinds)]
            planted = await planter.ainvoke([SystemMessage(PLANT_PROMPT.format(kind=KINDS[kind])), HumanMessage(
                f"Passages:\n{sources}\n\nAnswer:\n{answer.text}")])
            if planted.answer.strip() == answer.text.strip() or planted.error not in planted.answer:
                dropped.append({"id": q["id"], "lang": lang, "why": "planting failed"})
                continue
            base = {"question_id": q["id"], "lang": lang, "question": q["question"], "sources": sources}
            items.append({**base, "id": f"{lang}-{q['id']}-clean", "answer": answer.text, "label": "supported"})
            items.append({**base, "id": f"{lang}-{q['id']}-{kind}", "answer": planted.answer,
                          "label": "unsupported", "kind": kind, "error": planted.error})
            print(f"{lang:10} {q['id']}: clean + planted {kind}: {planted.error[:80]}")

    SET.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in items), encoding="utf-8")
    (HERE / "results" / "fact_check_set_build.json").write_text(json.dumps(
        {"strong_model": STRONG_MODEL, "items": len(items), "dropped": dropped}, indent=2, ensure_ascii=False)
        + "\n", encoding="utf-8")
    print(f"{len(items)} items ({len(items) // 2} pairs), {len(dropped)} questions dropped")


async def run() -> None:
    from engine.agent.fact_checked import CHECKER_PROMPT, Verdict
    from engine.llm import STRUCTURED_METHOD, get_llm

    items = [json.loads(line) for line in SET.read_text(encoding="utf-8").splitlines()]
    out = {"items": len(items), "repeats": REPEATS, "settings": {}}
    for label, reasoning in SETTINGS.items():
        checker = get_llm(reasoning=reasoning).with_structured_output(
            Verdict, method=STRUCTURED_METHOD, include_raw=True)
        rows = []
        for item in items:
            for attempt in range(REPEATS):
                started = time.perf_counter()
                r = await checker.ainvoke([SystemMessage(CHECKER_PROMPT), HumanMessage(
                    f"Sources:\n{item['sources']}\n\nAnswer to check:\n{item['answer']}")])
                seconds = time.perf_counter() - started
                raw, verdict = r["raw"], r["parsed"]
                usage = raw.usage_metadata or {}
                rows.append({"id": item["id"], "attempt": attempt, "label": item["label"],
                             "kind": item.get("kind"), "lang": item["lang"],
                             "said_supported": verdict.supported if verdict else None,
                             "output_tokens": usage.get("output_tokens"),
                             "reasoning_tokens": (usage.get("output_token_details") or {}).get("reasoning"),
                             "seconds": round(seconds, 2),
                             "model": raw.response_metadata.get("model_name")})
        planted = [r for r in rows if r["label"] == "unsupported"]
        clean = [r for r in rows if r["label"] == "supported"]
        summary = {
            "errors_caught": sum(r["said_supported"] is False for r in planted), "planted_checks": len(planted),
            "clean_failed": sum(r["said_supported"] is False for r in clean), "clean_checks": len(clean),
            "caught_by_kind": {k: f"{sum(r['said_supported'] is False for r in planted if r['kind'] == k)}"
                                  f"/{sum(r['kind'] == k for r in planted)}" for k in KINDS},
            "caught_by_lang": {g: f"{sum(r['said_supported'] is False for r in planted if r['lang'] == g)}"
                                  f"/{sum(r['lang'] == g for r in planted)}" for g in ("english", "roman_urdu")},
            "unparsed": sum(r["said_supported"] is None for r in rows),
            "output_tokens_median": statistics.median(r["output_tokens"] or 0 for r in rows),
            "reasoning_tokens_median": statistics.median(r["reasoning_tokens"] or 0 for r in rows),
            "seconds_median": statistics.median(r["seconds"] for r in rows),
            "models": sorted({r["model"] or "?" for r in rows}),
        }
        out["settings"][label] = {**summary, "rows": rows}
        print(f"{label:30} caught {summary['errors_caught']}/{summary['planted_checks']}, clean failed "
              f"{summary['clean_failed']}/{summary['clean_checks']}, output {summary['output_tokens_median']} "
              f"(reasoning {summary['reasoning_tokens_median']}), {summary['seconds_median']} s  {summary['models']}")
    RESULTS.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


DRAFTS = HERE.parent / "evals" / "fact_check_drafts.jsonl"


async def drafts() -> None:
    """Real first drafts instead of planted errors. Without thinking, the fact check failed far
    fewer answers in whole turns (25 -> 11 revisions in 60) than the planted set suggested. This
    captures what the checker is shown on its first check in each of the 60 turns, labels every
    draft with the stronger model, and runs both checker settings on the same drafts. The stronger
    model is the reference here, not the truth: agreement with it is what is measured."""
    import os

    os.environ["SEARCH_CACHE"] = "0"
    from langchain_core.callbacks import BaseCallbackHandler
    from langgraph.checkpoint.memory import InMemorySaver

    from camillo.bench.bench_tokens import FILES, tutor_bot
    from engine.agent import guarded
    from engine.agent.fact_checked import CHECKER_PROMPT, Verdict
    from engine.llm import STRUCTURED_METHOD, get_llm
    from engine.search import graded as search_graph
    from engine.search.tool_registry import load_tools

    if not DRAFTS.exists():
        search_graph.CACHE_ENABLED = False
        bot = tutor_bot()
        graph = guarded.build_graph(bot, await load_tools(bot.tools, bot), get_llm(), InMemorySaver())
        found = []

        class FirstCheck(BaseCallbackHandler):
            def on_chat_model_start(self, serialized, messages, *, metadata=None, **kwargs):
                if (metadata or {}).get("langgraph_node") == "check_answer" and not self.seen:
                    self.seen = messages[0][-1].content  # "Sources: ... Answer to check: ..."

        rows = []
        for lang, file in FILES.items():
            for q in load(file):
                capture = FirstCheck()
                capture.seen = None
                config = {**guarded.turn_config(bot, uuid.uuid4().hex[:8]), "callbacks": [capture]}
                await graph.ainvoke({"messages": [HumanMessage(q["question"])]}, config)
                if capture.seen:
                    rows.append({"id": f"{lang}-{q['id']}", "lang": lang, "check_input": capture.seen})
                print(f"{lang:10} {q['id']}: {'draft captured' if capture.seen else 'no fact check this turn'}")
        found = rows
        judge = get_llm(model=STRONG_MODEL).with_structured_output(Verdict, method=STRUCTURED_METHOD)
        for r in found:
            v = await judge.ainvoke([SystemMessage(CHECKER_PROMPT), HumanMessage(r["check_input"])])
            r["reference_supported"], r["reference_problems"] = v.supported, v.problems
        DRAFTS.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in found), encoding="utf-8")

    items = [json.loads(line) for line in DRAFTS.read_text(encoding="utf-8").splitlines()]
    out = {"reference_model": STRONG_MODEL, "drafts": len(items),
           "reference_unsupported": sum(not r["reference_supported"] for r in items), "settings": {}}
    for label in ("thinking (default)", "no thinking"):
        checker = get_llm(reasoning=SETTINGS[label]).with_structured_output(Verdict, method=STRUCTURED_METHOD)
        rows = []
        for r in items:
            for attempt in range(REPEATS):
                v = await checker.ainvoke([SystemMessage(CHECKER_PROMPT), HumanMessage(r["check_input"])])
                rows.append({"id": r["id"], "attempt": attempt, "lang": r["lang"],
                             "reference_supported": r["reference_supported"], "said_supported": v.supported})
        bad = [x for x in rows if not x["reference_supported"]]
        good = [x for x in rows if x["reference_supported"]]
        out["settings"][label] = {
            "failed_when_reference_failed": f"{sum(not x['said_supported'] for x in bad)}/{len(bad)}",
            "failed_when_reference_passed": f"{sum(not x['said_supported'] for x in good)}/{len(good)}",
            "failed_total": f"{sum(not x['said_supported'] for x in rows)}/{len(rows)}",
            "rows": rows}
        s = out["settings"][label]
        print(f"{label:20} failed {s['failed_when_reference_failed']} drafts the reference failed, "
              f"{s['failed_when_reference_passed']} it passed ({s['failed_total']} in all)")
    (HERE / "results" / "fact_check_drafts.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n",
                                                            encoding="utf-8")


if __name__ == "__main__":
    asyncio.run({"build": build, "run": run, "drafts": drafts}[sys.argv[1]]())
