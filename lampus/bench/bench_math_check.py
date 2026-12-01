"""Exact math: does check_math catch wrong worked steps? Lampus Phase 2, Step 15c (topic 61).

    python -m lampus.bench.bench_math_check

No model calls. lampus/evals/worked_steps.jsonl (synthetic, labelled by hand): 40 worked
solutions, 20 English and 20 Roman Urdu. 20 are right; 20 have wrong steps, marked step by
step: fraction, decimal, percent and order-of-operations slips, and wrong algebra.

before: what checks the sums today. The model fact check compares claims with the passages and
doesn't redo arithmetic (Step 14), so the Step 15a arithmetic check (engine/arithmetic.py) is
all there is. It reads the solution as the tutor writes it.
after: check_math (engine/math_check.py), given the exercise and the steps as the tool asks for
them. That assumes the tutor calls it, which the live turns in Step 15c measure separately.

Writes lampus/bench/results/math_check.json.
"""

import json
from pathlib import Path

from engine.arithmetic import find_slips
from engine.math_check import Problem, check_step

HERE = Path(__file__).parent
SET = HERE.parent / "evals" / "worked_steps.jsonl"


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
    (HERE / "results" / "math_check.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n",
                                                      encoding="utf-8")


if __name__ == "__main__":
    main()
