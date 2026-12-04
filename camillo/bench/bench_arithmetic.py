"""Does the arithmetic check catch slips without failing good answers? Camillo Phase 2, Step 15a (topic 61).

    python -m camillo.bench.bench_arithmetic              # saved answers, no model calls
    python -m camillo.bench.bench_arithmetic live <name>  # 60 new turns with the check on (LLM calls)

The rules were written while reading the saved answers, so those can't show its false alarms
on answers it hasn't seen. `live` runs 60 new tutor turns (the tutor on <name>, a key of
bench_models.CANDIDATES; the checks on Haiku 5.5) through the guarded graph with the check on,
and records every draft it sent back, with the sum it named, and the final answer.

The default command uses engine/tutoring/arithmetic.py on answers already written:

- planted: the 34 answers of the Step 14a set (camillo/evals/fact_check_set.jsonl, synthetic).
  The model fact check missed both planted arithmetic slips there, with thinking on or off.
- real: every final answer saved by the Step 14b and 14c runs (camillo/bench/cache, 6 runs of 60
  turns), plus the 60 first drafts of Step 14a (camillo/evals/fact_check_drafts.jsonl). Each
  flagged answer is listed with the sum, so it can be read and marked a real slip or a false
  alarm. Where Sonnet 5.5 judged the answer (Step 14c, saved reviews), its math verdict is shown.

Writes camillo/bench/results/arithmetic.json.
"""

import json
from pathlib import Path

from engine.tutoring.arithmetic import find_slips

HERE = Path(__file__).parent
EVALS = HERE.parent / "evals"
RUNS = HERE / "cache"


def planted() -> dict:
    rows = [json.loads(line) for line in (EVALS / "fact_check_set.jsonl").read_text(encoding="utf-8").splitlines()]
    flagged = {r["id"]: [s.describe() for s in find_slips(r["answer"])] for r in rows}
    out = {"items": len(rows), "flagged": {k: v for k, v in flagged.items() if v}}
    for kind in ("clean", "number", "claim", "citation"):
        ids = [r["id"] for r in rows if r["id"].endswith("-" + kind)]
        out[kind] = f"{sum(bool(flagged[i]) for i in ids)}/{len(ids)} flagged"
    return out


def real_answers() -> list[dict]:
    answers = []
    for path in sorted(RUNS.glob("thinking_*.json")) + sorted(RUNS.glob("models_turns_*.json")):
        run = path.stem.removeprefix("thinking_").removeprefix("models_turns_")
        rows = json.loads(path.read_text(encoding="utf-8"))
        reviews_path = RUNS / f"models_reviews_{run}.json"
        reviews = (json.loads(reviews_path.read_text(encoding="utf-8")) if path.stem.startswith("models_")
                   and reviews_path.exists() else [None] * len(rows))
        for r, v in zip(rows, reviews, strict=True):
            if r["answer"]:
                answers.append({"source": path.stem, "id": f"{r['lang']}-{r['id']}", "text": r["answer"],
                                "sonnet_math_correct": v["math_correct"] if v else None})
    for line in (EVALS / "fact_check_drafts.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        answers.append({"source": "fact_check_drafts", "id": r["id"],
                        "text": r["check_input"].split("Answer to check:", 1)[-1], "sonnet_math_correct": None})
    return answers


def main() -> None:
    path = HERE / "results" / "arithmetic.json"
    out = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}  # keeps "live"
    out["planted"] = planted()
    p = out["planted"]
    print(f"planted set: clean {p['clean']}, changed number {p['number']}, claim {p['claim']}, citation {p['citation']}")
    for k, v in p["flagged"].items():
        print(f"  {k}: {v}")

    answers = real_answers()
    flagged = [a | {"slips": [s.describe() for s in find_slips(a["text"])]} for a in answers]
    flagged = [a for a in flagged if a["slips"]]
    judged = [a for a in answers if a["sonnet_math_correct"] is not None]
    wrong_math = [a for a in judged if a["sonnet_math_correct"] is False]
    out["real"] = {
        "answers": len(answers),
        "with_a_written_sum": sum("=" in a["text"] for a in answers),
        "flagged": len(flagged),
        "judged_by_sonnet": len(judged),
        "sonnet_math_wrong": len(wrong_math),
        "sonnet_math_wrong_flagged": sum(bool(find_slips(a["text"])) for a in wrong_math),
        "flagged_answers": [{k: a[k] for k in ("source", "id", "slips", "sonnet_math_correct")} for a in flagged],
    }
    r = out["real"]
    print(f"real answers: {r['answers']} ({r['with_a_written_sum']} with an '='), flagged {r['flagged']}; "
          f"Sonnet said math wrong on {r['sonnet_math_wrong']} of {r['judged_by_sonnet']} judged, "
          f"{r['sonnet_math_wrong_flagged']} of those flagged")
    for a in r["flagged_answers"]:
        print(f"  {a['source']} {a['id']} (Sonnet math right: {a['sonnet_math_correct']}): {a['slips']}")
    path.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


async def live(name: str) -> None:
    import os
    import time
    import uuid

    os.environ["SEARCH_CACHE"] = "0"
    from langchain_core.callbacks import AsyncCallbackHandler
    from langchain_core.messages import AIMessage, HumanMessage
    from langgraph.checkpoint.memory import InMemorySaver

    from camillo.bench.bench_models import CANDIDATES, only
    from camillo.bench.bench_retrieval import load
    from camillo.bench.bench_tokens import FILES, tutor_bot
    from engine.agent import guarded as guarded_graph
    from engine.agent.token_usage import NodeUsage
    from engine.llm import get_llm
    from engine.search import graded as search_graph
    from engine.search.tool_registry import load_tools

    class SentBack(AsyncCallbackHandler):
        """The feedback the agent is shown after a failed check, from its prompt."""

        def __init__(self):
            self.feedback, self.outputs, self.agent_runs = [], [], set()

        async def on_chat_model_start(self, serialized, messages, *, run_id, metadata=None, **kwargs):
            if (metadata or {}).get("langgraph_node") == "agent":
                self.agent_runs.add(run_id)
                last = messages[0][-1]
                if last.type == "system" and last.content.startswith("Your previous answer failed"):
                    self.feedback.append(last.content)

        async def on_llm_end(self, response, *, run_id, **kwargs):
            if run_id in self.agent_runs:  # every reply of the tutor, drafts that were removed too
                self.outputs.append(response.generations[0][0].message.text)

    search_graph.CACHE_ENABLED = False
    bot = tutor_bot()
    graph = guarded_graph.build_graph(bot, await load_tools(bot.tools, bot), get_llm(), InMemorySaver(),
                                    agent_llm=only(CANDIDATES[name]))
    rows = []
    for lang, file in FILES.items():
        for q in load(file):
            usage, sent = NodeUsage(), SentBack()
            config = {**guarded_graph.turn_config(bot, uuid.uuid4().hex[:8]), "callbacks": [usage, sent]}
            started = time.perf_counter()
            await graph.ainvoke({"messages": [HumanMessage(q["question"])]}, config)
            answer = (await graph.aget_state(config)).values["messages"][-1]
            text = answer.text if isinstance(answer, AIMessage) else ""
            arithmetic = [f for f in sent.feedback if "Arithmetic errors:" in f]
            rows.append({"id": f"{lang}-{q['id']}", "seconds": round(time.perf_counter() - started, 1),
                         "tokens": usage.total(), "sent_back": len(sent.feedback),
                         "sent_back_for_arithmetic": [f.split("Arithmetic errors:", 1)[1].split("\nAnswer again")[0].strip()
                                                      for f in arithmetic],
                         "slips_in_final_answer": [s.describe() for s in find_slips(text)], "answer": text,
                         "flagged_drafts": [o for o in sent.outputs if find_slips(o)]})
            r = rows[-1]
            print(f"{name:13} {r['id']:16} sent back {r['sent_back']} (arithmetic {len(arithmetic)})  "
                  f"slips left {len(r['slips_in_final_answer'])}  {r['tokens']} tokens", flush=True)
            for f in r["sent_back_for_arithmetic"]:
                print(f"    {f}")
    RUNS.mkdir(exist_ok=True)
    (RUNS / f"arithmetic_live_{name}.json").write_text(json.dumps(rows, ensure_ascii=False) + "\n", encoding="utf-8")
    summary = {"turns": len(rows),
               "turns_sent_back_for_arithmetic": sum(bool(r["sent_back_for_arithmetic"]) for r in rows),
               "turns_sent_back_in_all": sum(bool(r["sent_back"]) for r in rows),
               "final_answers_with_a_slip_found": sum(bool(r["slips_in_final_answer"]) for r in rows),
               "sent_back_for_arithmetic": {r["id"]: r["sent_back_for_arithmetic"] for r in rows
                                            if r["sent_back_for_arithmetic"]}}
    path = HERE / "results" / "arithmetic.json"
    out = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    out.setdefault("live", {})[name] = summary
    path.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print({k: v for k, v in summary.items() if k != "sent_back_for_arithmetic"})


if __name__ == "__main__":
    import asyncio
    import sys

    if sys.argv[1:2] == ["live"]:
        asyncio.run(live(sys.argv[2]))
    else:
        main()
