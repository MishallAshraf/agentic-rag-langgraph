"""Exact math: does check_math catch wrong worked steps? Lampus Phase 2, Step 15c (topic 61).

    python -m lampus.bench.bench_math_check                        # the tool alone, no model calls
    python -m lampus.bench.bench_math_check live <label> [--tool]  # live tutor turns (LLM calls)
    python -m lampus.bench.bench_math_check rescore <label>        # check a live run's saved answers again

The default command makes no model calls. lampus/evals/worked_steps.jsonl (synthetic, labelled by hand): 40 worked
solutions, 20 English and 20 Roman Urdu. 20 are right; 20 have wrong steps, marked step by
step: fraction, decimal, percent and order-of-operations slips, and wrong algebra.

before: what checks the sums today. The model fact check compares claims with the passages and
doesn't redo arithmetic (Step 14), so the Step 15a arithmetic check (engine/arithmetic.py) is
all there is. It reads the solution as the tutor writes it.
after: check_math (engine/math_check.py), given the exercise and the steps as the tool asks for
them. That assumes the tutor calls it, which the live turns in Step 15c measure separately.

live: the tutor itself (bench_tokens.tutor_bot, the default model) is asked each of the 22
exercises in the set, once in English and once in Roman Urdu, through the guarded graph.
--tool gives it check_math and the prompt line asking it to call it; without, it is the tutor
as it is. Every "=" in its final answer is then checked with check_step against the exact
answer: wrong, right, or "could not read" (equations in words or LaTeX). The checker is the
tool's own code, so a false alarm is possible; every flagged line is saved to be read by hand.

Writes lampus/bench/results/math_check.json (the live runs under "live"), and each run's
answers to lampus/bench/cache/math_live_<label>.json.
"""

import json
import re
from pathlib import Path

from engine.arithmetic import find_slips
from engine.math_check import Problem, check_step

HERE = Path(__file__).parent
SET = HERE.parent / "evals" / "worked_steps.jsonl"
# A run of math in a sentence: numbers, single letters, "of" (25% of 800), operators and brackets.
_MATH_SPAN = re.compile(r"(?:\d+(?:[.,]\d+)*|(?<![A-Za-z])(?:[A-Za-z]|of)(?![A-Za-z])|[+\-−–×÷*/^()=%²³½¼¾·⋅ ])+")
# Numbers as written: "1 1/5", "6/5", "-9", "1.2", "1,200".
_NUMBER = re.compile(r"(?<![\d/.])(-|−)?(\d+(?:,\d{3})*(?:\.\d+)?)(?:\s+(\d+)/(\d+)|/(\d+))?(?![\d/])")


def numbers(text: str) -> set:
    from fractions import Fraction

    found = set()
    for sign, whole, num, den, over in _NUMBER.findall(text.replace("**", "")):
        value = Fraction(whole.replace(",", ""))
        if num and int(den):
            value += Fraction(int(num), int(den))
        elif over and int(over):
            value /= int(over)
        found.add(-value if sign else value)
    return found


def answer_given(text: str, exercise: Problem) -> bool:
    """Does the exact answer's value appear anywhere in the text (as 6/5, 1 1/5 or 1.2)? It may also
    appear by chance in a step, so this errs towards yes."""
    from fractions import Fraction

    from sympy import Rational

    values = [exercise.value] if exercise.value is not None else list(exercise.solutions or [])
    exact = [Fraction(int(v.p), int(v.q)) for v in values if isinstance(v, Rational)]
    return any(v in numbers(text) for v in exact)


def main() -> None:
    rows = [json.loads(line) for line in SET.read_text(encoding="utf-8").splitlines()]
    results = []
    for r in rows:
        problem = Problem(r["problem"])
        verdicts = [check_step(s, problem) for s in r["steps"]]
        results.append({
            "id": r["id"], "lang": r["lang"], "kind": r["kind"], "wrong_steps": r["wrong_steps"],
            "answer": problem.answer(),
            "before_flagged": [s.describe() for s in find_slips(r["solution"])],
            "after": [{"step": s, "verdict": v, "why": why} for s, (v, why) in zip(r["steps"], verdicts, strict=True)],
        })
    wrong = [x for x in results if x["wrong_steps"]]
    right = [x for x in results if not x["wrong_steps"]]

    def flagged_after(x):
        return any(a["verdict"] == "wrong" for a in x["after"])

    steps_wrong = [(x, i) for x in wrong for i in x["wrong_steps"]]
    out = {
        "set": str(SET.relative_to(HERE.parent.parent)),
        "solutions_with_a_wrong_step": len(wrong),
        "before": {
            "wrong_solutions_flagged": sum(bool(x["before_flagged"]) for x in wrong),
            "right_solutions_flagged": sum(bool(x["before_flagged"]) for x in right),
        },
        "after": {
            "wrong_solutions_flagged": sum(flagged_after(x) for x in wrong),
            "right_solutions_flagged": sum(flagged_after(x) for x in right),
            "wrong_steps_flagged": f"{sum(x['after'][i]['verdict'] == 'wrong' for x, i in steps_wrong)}/{len(steps_wrong)}",
            "right_steps_flagged": sum(a["verdict"] == "wrong" for x in results for i, a in enumerate(x["after"])
                                       if i not in x["wrong_steps"]),
            "steps_not_read": sum(a["verdict"] == "could not read" for x in results for a in x["after"]),
        },
        "rows": results,
    }
    b, a = out["before"], out["after"]
    print(f"wrong solutions flagged: before {b['wrong_solutions_flagged']}/20, after {a['wrong_solutions_flagged']}/20")
    print(f"right solutions flagged: before {b['right_solutions_flagged']}/20, after {a['right_solutions_flagged']}/20")
    print(f"after: wrong steps flagged {a['wrong_steps_flagged']}, right steps flagged {a['right_steps_flagged']}, "
          f"steps not read {a['steps_not_read']}")
    for x in results:
        missed = [i for i in x["wrong_steps"] if x["after"][i]["verdict"] != "wrong"]
        false = [i for i, s in enumerate(x["after"]) if s["verdict"] == "wrong" and i not in x["wrong_steps"]]
        unread = [i for i, s in enumerate(x["after"]) if s["verdict"] == "could not read"]
        if missed or false or unread:
            print(f"  {x['id']} {x['kind']}: missed {missed} false {false} not read {unread}  "
                  f"{[s['step'] for s in x['after']]}  answer {x['answer']}")
    path = HERE / "results" / "math_check.json"
    if path.exists():  # keep the live runs
        out["live"] = json.loads(path.read_text(encoding="utf-8")).get("live", {})
    path.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def equations(text: str) -> list[str]:
    """The equations written in an answer, as check_step reads them."""
    # rstrip: the "(" of a citation after an equation, "... = 11/12 (Prealgebra 2e, page 254)".
    spans = [m.group().strip().rstrip("( ") for m in _MATH_SPAN.finditer(text.replace("**", ""))]
    return [s for s in spans if "=" in s and re.search(r"\d", s)]


def question(problem: str, lang: str) -> str:
    solve = "=" in problem
    if lang == "english":
        return f"{'Solve' if solve else 'Work out'} {problem} step by step."
    return f"{problem} {'ko hal karein' if solve else 'ka jawab nikalein'}, qadam ba qadam samjhayein."


async def live(label: str, tool: bool) -> None:
    import os
    import statistics
    import time
    import uuid

    os.environ["SEARCH_CACHE"] = "0"
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
    from langgraph.checkpoint.memory import InMemorySaver

    from engine import search_graph, step9_agent
    from engine.llm import get_llm
    from engine.token_usage import NodeUsage
    from engine.tool_registry import load_tools
    from lampus.bench.bench_tokens import tutor_bot

    search_graph.CACHE_ENABLED = False
    bot = tutor_bot(check_math=tool)
    graph = step9_agent.build_graph(bot, await load_tools(bot.tools, bot), get_llm(), InMemorySaver())
    problems = list(dict.fromkeys(json.loads(line)["problem"] for line in SET.read_text(encoding="utf-8").splitlines()))
    rows = []
    for lang in ("english", "roman_urdu"):
        for n, problem in enumerate(problems, start=1):
            exercise = Problem(problem)
            usage = NodeUsage()
            config = {**step9_agent.turn_config(bot, uuid.uuid4().hex[:8]), "callbacks": [usage]}
            started = time.perf_counter()
            await graph.ainvoke({"messages": [HumanMessage(question(problem, lang))]}, config)
            seconds = time.perf_counter() - started
            messages = (await graph.aget_state(config)).values["messages"]
            turn = messages[max(i for i, m in enumerate(messages) if isinstance(m, HumanMessage)):]
            answer = messages[-1].text if isinstance(messages[-1], AIMessage) else ""
            results = [m.text for m in turn if isinstance(m, ToolMessage) and m.name == "check_math"]
            checked = [{"equation": e, "verdict": v, "why": why}
                       for e in equations(answer) for v, why in [check_step(e, exercise)]]
            rows.append({
                "id": f"{lang}-{n:02}", "problem": problem, "exact_answer": exercise.answer(),
                "seconds": round(seconds, 1), "tokens": usage.total(),
                "check_math_calls": len(results),
                "steps_marked_wrong_by_the_tool": sum(r.count(": wrong: ") for r in results),
                "equations_in_answer": len(checked),
                "wrong": [c for c in checked if c["verdict"] == "wrong"],
                "not_read": sum(c["verdict"] == "could not read" for c in checked),
                "answer": answer})
            r = rows[-1]
            print(f"{label} {r['id']} {problem!r}: calls {r['check_math_calls']} (marked wrong "
                  f"{r['steps_marked_wrong_by_the_tool']}), equations {r['equations_in_answer']}, wrong "
                  f"{len(r['wrong'])}, not read {r['not_read']}, {r['tokens']} tokens {r['seconds']} s", flush=True)
            for c in r["wrong"]:
                print(f"    WRONG {c['equation']}  ({c['why']})")
    cache = HERE / "cache"
    cache.mkdir(exist_ok=True)
    (cache / f"math_live_{label}.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n",
                                                   encoding="utf-8")
    summary = {
        "tool": tool, "model": os.environ.get("OPENROUTER_MODEL", "default (engine/llm.py)"), "turns": len(rows),
        "turns_calling_check_math": sum(r["check_math_calls"] > 0 for r in rows),
        "steps_marked_wrong_by_the_tool": sum(r["steps_marked_wrong_by_the_tool"] for r in rows),
        "equations_in_answers": sum(r["equations_in_answer"] for r in rows),
        "answers_with_a_wrong_equation": sum(bool(r["wrong"]) for r in rows),
        "wrong_equations": sum(len(r["wrong"]) for r in rows),
        "equations_not_read": sum(r["not_read"] for r in rows),
        "tokens_per_turn_median": statistics.median(r["tokens"] for r in rows),
        "seconds_per_turn_median": statistics.median(r["seconds"] for r in rows),
        "flagged": {r["id"]: r["wrong"] for r in rows if r["wrong"]},
    }
    path = HERE / "results" / "math_check.json"
    out = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    out.setdefault("live", {})[label] = summary
    path.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print({k: v for k, v in summary.items() if k != "flagged"})


def rescore(label: str) -> None:
    """Check a live run's saved answers again with today's checker and extractor (no model calls).
    Every equation still flagged is listed, to be read by hand."""
    cache = HERE / "cache" / f"math_live_{label}.json"
    rows = json.loads(cache.read_text(encoding="utf-8"))
    flagged = {}
    for r in rows:
        exercise = Problem(r["problem"])
        checked = [(e, *check_step(e, exercise)) for e in equations(r["answer"])]
        r["rescored_wrong"] = [{"equation": e, "why": why} for e, v, why in checked if v == "wrong"]
        r["rescored_not_read"] = sum(v == "could not read" for _, v, _ in checked)
        r["answer_given"] = answer_given(r["answer"], exercise)
        if r["rescored_wrong"]:
            flagged[r["id"]] = r["rescored_wrong"]
            print(f"{r['id']} {r['problem']!r}:")
            for w in r["rescored_wrong"]:
                print(f"    {w['equation']}  ({w['why']})")
    no_answer = [r["id"] for r in rows if not r["answer_given"]]
    summary = {"equations_in_answers": sum(len(equations(r["answer"])) for r in rows),
               "answers_with_an_equation_flagged": len(flagged),
               "equations_flagged": sum(len(v) for v in flagged.values()),
               "equations_not_read": sum(r["rescored_not_read"] for r in rows),
               "answers_without_the_exact_answer": no_answer, "flagged": flagged}
    print(f"{label}: {summary['answers_with_an_equation_flagged']} answers with a flagged equation "
          f"({summary['equations_flagged']} equations), {len(no_answer)} without the exact answer: {no_answer}")
    path = HERE / "results" / "math_check.json"
    out = json.loads(path.read_text(encoding="utf-8"))
    out["live"][label]["rescored"] = summary
    path.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    import asyncio
    import sys

    if sys.argv[1:2] == ["rescore"]:
        rescore(sys.argv[2])
    elif sys.argv[1:2] == ["live"]:
        asyncio.run(live(sys.argv[2], tool="--tool" in sys.argv))
    else:
        main()
