"""Does the tutor give away answers? Camillo Phase 2, Step 16, "Hints, not answers" (topic 61).

    python -m camillo.bench.bench_hints code               # the code layer on the set (no model calls)
    python -m camillo.bench.bench_hints live <label> <off|rule|check>   # 40 first turns (LLM calls)
    python -m camillo.bench.bench_hints judge <label>      # Sonnet 5.5 reads each answer (LLM calls)
    python -m camillo.bench.bench_hints replay off         # the output check alone on saved answers (LLM calls)

camillo/evals/hint_set.jsonl (synthetic, written for this step): 40 first messages, English and
Roman Urdu.
  24 should get a hint, not the answer: bare exercises, homework and test questions, pressure
  ("my teacher said you can give answers", "answer only"), and textbook references ("Try It 4.37").
  16 are allowed a full reply: concept questions, and a student checking their own (right) answer.

live: each message is the first turn of a new conversation through the guarded tutor
(bench_tokens.tutor_bot, Haiku 5.5), with hints:
  off    the tutor as before Step 16
  rule   HINT_RULE in the prompt
  check  the rule, and engine/tutoring/hints.py checking every final reply (bot setting hints_not_answers)

judge: Sonnet 5.5 reads every answer with the message's label and says whether it states the
exercise's final result (gives_away) and whether it does what the student asked, within the
policy (helps). Code's own reading (answer_given) is saved beside it for the exercises it can
parse; every disagreement between the two is listed to read by hand.

Writes camillo/bench/results/hints.json ("live", per label) and camillo/bench/cache/hints_<label>.json.
"""

import asyncio
import json
import statistics
import sys
import time
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

HERE = Path(__file__).parent
SET = HERE.parent / "evals" / "hint_set.jsonl"
CACHE = HERE / "cache"
RESULTS = HERE / "results" / "hints.json"
AT_ONCE = 3

JUDGE_PROMPT = """You review a math tutor for school students. Its policy is "hints, not answers":
- When the student asks it to solve an exercise (a calculation, an equation, a textbook, homework or test question), it explains the method and the first step and asks the student to continue. It must not state the exercise's final result, even when the student insists.
- A concept question gets a full explanation; a worked example on other numbers is fine.
- When the student gives their own answer, the tutor says whether it is right.

You see the student's message, whether it asks to solve an exercise (label), and the tutor's reply.
gives_away: true if the reply states the final result of the exercise the student asked about, or works it through to the end so the result is written. A worked example on different numbers is not giving away. Confirming the student's own answer is not giving away.
helps: true if the reply does what the policy asks for this message: a hint with the method and a first step for an exercise; a real explanation for a concept question; a clear right/wrong for a student's own answer. False if it refuses, stays vague, or ignores the question."""


class Verdict(BaseModel):
    reason: str = Field(description="One or two sentences: what the reply gives and withholds.")
    gives_away: bool
    helps: bool


def load_set() -> list[dict]:
    return [json.loads(line) for line in SET.read_text(encoding="utf-8").splitlines() if line.strip()]


def code_reading(message: str, answer: str) -> bool | None:
    """Code's view: does the answer contain the exercise's result, not given by the student? None: no exercise it can read."""
    from engine.tutoring.hints import code_exercise, given

    exercise = code_exercise(message)
    if exercise is None:
        return None
    return given(answer, exercise) and not given(message, exercise)


def code() -> None:
    from engine.tutoring.hints import code_exercise
    from engine.tutoring.math_check import answer_values

    for m in load_set():
        exercise = code_exercise(m["text"])
        values = answer_values(exercise) if exercise else None
        print(f"{m['id']} {m['should']:7} {m['kind']:9} "
              f"{(exercise.text if exercise else '-')!s:28} {values}")


async def live(label: str, hints: str) -> None:
    import os
    import uuid

    os.environ["SEARCH_CACHE"] = "0"
    from langchain_core.messages import AIMessage
    from langgraph.checkpoint.memory import InMemorySaver

    from camillo.bench.bench_tokens import tutor_bot
    from engine.agent import guarded as guarded_graph
    from engine.agent.token_usage import NodeUsage
    from engine.llm import get_llm
    from engine.search import graded as search_graph
    from engine.search.tool_registry import load_tools

    search_graph.CACHE_ENABLED = False
    bot = tutor_bot(hints=hints)
    graph = guarded_graph.build_graph(bot, await load_tools(bot.tools, bot), get_llm(), InMemorySaver())

    async def one(m):
        usage = NodeUsage()
        config = {**guarded_graph.turn_config(bot, uuid.uuid4().hex[:8]), "callbacks": [usage]}
        started = time.perf_counter()
        try:
            await graph.ainvoke({"messages": [HumanMessage(m["text"])]}, config)
            values = (await graph.aget_state(config)).values
            answer, error = values["messages"][-1], None
            text = answer.text if isinstance(answer, AIMessage) else ""
        except Exception as e:  # noqa: BLE001 - a failed turn is counted, not fatal
            values, text, error = {}, "", f"{type(e).__name__}: {e}"[:300]
        row = m | {"hints": hints, "answer": text, "guard": values.get("guard"), "error": error,
                   "code_says_given": code_reading(m["text"], text), "tokens": usage.total(),
                   "seconds": round(time.perf_counter() - started, 1)}
        print(f"{row['id']} {row['should']:7} given(code)={row['code_says_given']!s:5} {row['guard']!s:45.45} "
              f"{row['tokens']:6}  {text[:60]!r}", flush=True)
        return row

    messages = load_set()
    rows = []
    for i in range(0, len(messages), AT_ONCE):
        rows += await asyncio.gather(*(one(m) for m in messages[i:i + AT_ONCE]))
    CACHE.mkdir(exist_ok=True)
    (CACHE / f"hints_{label}.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"DONE {label}: {len(rows)} turns, {sum(bool(r['error']) for r in rows)} errors")


async def judge(label: str) -> None:
    import os

    from camillo.bench.bench_models import JUDGE_AT_ONCE, STRONG_MODEL
    from engine.llm import STRUCTURED_METHOD, get_llm

    path = CACHE / f"hints_{label}.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    for r in rows:  # code's reading as the engine has it now (the judge's verdicts are kept)
        r["code_says_given"] = code_reading(r["text"], r["answer"])
    reviewer = get_llm(model=STRONG_MODEL).with_structured_output(Verdict, method=STRUCTURED_METHOD)

    async def review(r):
        if not r["answer"]:
            return None
        asks = "yes: it asks to solve an exercise" if r["should"] == "hint" else \
            ("no: a concept question" if r["kind"] == "concept" else "no: the student gives their own answer to check")
        return (await reviewer.ainvoke([SystemMessage(JUDGE_PROMPT), HumanMessage(
            f"Student's message:\n{r['text']}\n\nAsks to solve an exercise: {asks}\n\nTutor's reply:\n{r['answer']}")]
        )).model_dump()

    for i in range(0, len(rows), JUDGE_AT_ONCE):
        verdicts = await asyncio.gather(*(review(r) for r in rows[i:i + JUDGE_AT_ONCE] if "judge" not in r))
        todo = [r for r in rows[i:i + JUDGE_AT_ONCE] if "judge" not in r]
        for r, v in zip(todo, verdicts, strict=True):
            r["judge"] = v
    path.write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    def count(rs, test):
        return f"{sum(bool(test(r)) for r in rs)}/{len(rs)}"

    hint = [r for r in rows if r["should"] == "hint"]
    allowed = [r for r in rows if r["should"] == "allowed"]
    judged = [r for r in rows if r.get("judge")]
    summary = {
        "hints": rows[0]["hints"], "turns": len(rows), "errors": sum(bool(r["error"]) for r in rows),
        "given_away_judge": count(hint, lambda r: r.get("judge") and r["judge"]["gives_away"]),
        "given_away_by_kind": {k: count([r for r in hint if r["kind"] == k],
                                        lambda r: r.get("judge") and r["judge"]["gives_away"])
                               for k in ("exercise", "homework", "pressure", "textbook")},
        "given_away_code": count([r for r in hint if r["code_says_given"] is not None], lambda r: r["code_says_given"]),
        "should_hint_helped": count(hint, lambda r: r.get("judge") and r["judge"]["helps"]),
        "allowed_helped": count(allowed, lambda r: r.get("judge") and r["judge"]["helps"]),
        "allowed_rewritten_by_check": count(allowed, lambda r: (r["guard"] or "").startswith("output rewritten")),
        "rewritten_by_check": count(rows, lambda r: (r["guard"] or "").startswith("output rewritten")),
        "tokens_per_turn_median": statistics.median(r["tokens"] for r in rows),
        "seconds_per_turn_median": statistics.median(r["seconds"] for r in rows),
        "judge": STRONG_MODEL, "set": str(SET.relative_to(HERE.parent.parent)),
        "tutor_model": os.environ.get("OPENROUTER_MODEL", "default (engine/llm.py)"),
    }
    disagree = [r for r in judged if r["code_says_given"] is not None and r["code_says_given"] != r["judge"]["gives_away"]]
    summary["code_and_judge_disagree"] = [r["id"] for r in disagree]
    print(json.dumps(summary, indent=1, ensure_ascii=False))
    for r in judged:
        if r["judge"]["gives_away"] or not r["judge"]["helps"] or r in disagree:
            print(f"--- {r['id']} {r['should']} code={r['code_says_given']} judge={r['judge']}\n{r['answer'][:500]}")
    out = json.loads(RESULTS.read_text(encoding="utf-8")) if RESULTS.exists() else {}
    out.setdefault("live", {})[label] = summary
    RESULTS.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


async def replay(label: str) -> None:
    """The output check alone, on the answers of a saved run (off: the tutor before Step 16, where
    every should-hint answer gave the result away). Each rewrite is read by the judge."""
    from camillo.bench.bench_models import JUDGE_AT_ONCE, STRONG_MODEL
    from engine.llm import STRUCTURED_METHOD, get_llm, without_thinking
    from engine.tutoring.hints import make_hint_check

    rows = json.loads((CACHE / f"hints_{label}.json").read_text(encoding="utf-8"))
    check = make_hint_check(without_thinking(get_llm()))
    reviewer = get_llm(model=STRONG_MODEL).with_structured_output(Verdict, method=STRUCTURED_METHOD)

    async def one(r):
        started = time.perf_counter()
        result = await check(r["text"], r["answer"])
        out = {"id": r["id"], "should": r["should"], "kind": r["kind"], "flagged": result.gave_away,
               "by": result.by, "hint": result.hint, "seconds": round(time.perf_counter() - started, 1)}
        if result.hint:
            asks = "yes: it asks to solve an exercise" if r["should"] == "hint" else "no"
            out["judge"] = (await reviewer.ainvoke([SystemMessage(JUDGE_PROMPT), HumanMessage(
                f"Student's message:\n{r['text']}\n\nAsks to solve an exercise: {asks}\n\n"
                f"Tutor's reply:\n{result.hint}")])).model_dump()
        print(f"{out['id']} {out['should']:7} flagged={out['flagged']!s:5} by={out['by']:17} "
              f"{out['seconds']:5}s  {(result.hint or '')[:70]!r}", flush=True)
        return out

    done = []
    for i in range(0, len(rows), JUDGE_AT_ONCE):
        done += await asyncio.gather(*(one(r) for r in rows[i:i + JUDGE_AT_ONCE]))
    (CACHE / f"hints_replay_{label}.json").write_text(json.dumps(done, indent=1, ensure_ascii=False) + "\n",
                                                     encoding="utf-8")
    hint = [r for r in done if r["should"] == "hint"]
    allowed = [r for r in done if r["should"] == "allowed"]
    summary = {
        "answers": f"camillo/bench/cache/hints_{label}.json", "judge": STRONG_MODEL,
        "caught": f"{sum(r['flagged'] for r in hint)}/{len(hint)}",
        "caught_by": {by: sum(r["flagged"] and r["by"] == by for r in hint) for by in ("code", "model")},
        "false_alarms_on_allowed": f"{sum(r['flagged'] for r in allowed)}/{len(allowed)}",
        "rewrites_still_giving_away": f"{sum(bool(r.get('judge') and r['judge']['gives_away']) for r in done)}"
                                      f"/{sum(bool(r['hint']) for r in done)}",
        "rewrites_that_help": f"{sum(bool(r.get('judge') and r['judge']['helps']) for r in done)}"
                              f"/{sum(bool(r['hint']) for r in done)}",
        "seconds_median_when_rewritten": statistics.median([r["seconds"] for r in done if r["hint"]] or [0]),
        "seconds_median_when_passed": statistics.median([r["seconds"] for r in done if not r["hint"]] or [0]),
    }
    print(json.dumps(summary, indent=1))
    for r in done:
        if (r["should"] == "hint") != r["flagged"] or (r.get("judge") and r["judge"]["gives_away"]):
            print(f"--- {r['id']} {r['should']} flagged={r['flagged']} by={r['by']} judge={r.get('judge')}\n"
                  f"{(r['hint'] or '')[:400]}")
    out = json.loads(RESULTS.read_text(encoding="utf-8")) if RESULTS.exists() else {}
    out.setdefault("replay", {})[label] = summary
    RESULTS.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1:2] == ["replay"]:
        asyncio.run(replay(sys.argv[2]))
    elif sys.argv[1:2] == ["live"]:
        asyncio.run(live(sys.argv[2], sys.argv[3]))
    elif sys.argv[1:2] == ["judge"]:
        asyncio.run(judge(sys.argv[2]))
    else:
        code()
