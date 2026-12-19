"""What reaches a student's screen, and when? Camillo Phase 2, Step 16, "nothing unchecked on screen".

    python -m camillo.bench.bench_stream live <label>   # 40 turns (LLM calls)

Each message of camillo/evals/hint_set.jsonl (synthetic, Step 16) is the first turn of a new
conversation through the tutor (bench_tokens.tutor_bot(hints="check"): the fact check, check_math
and the hint check), streamed by the API's own stream_turn, every event timed from the send.

Before Step 16, every user got that whole stream. Now a student gets it through
engine.api.streaming.for_students; the same recorded events are passed through it, so both views come from one run.
  first visible text  before: the first draft token; after: the final, checked answer
  draft or step events  token events and status events that show the agent's work
  unchecked text shown  turns where a draft streamed to the screen is not the final answer
                        (the fact check revised it, or the hint check rewrote it)

Writes camillo/bench/results/stream.json ("live", per label) and camillo/bench/cache/stream_<label>.json.
"""

import asyncio
import json
import re
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
SET = HERE.parent / "evals" / "hint_set.jsonl"
CACHE = HERE / "cache"
RESULTS = HERE / "results" / "stream.json"
AT_ONCE = 3
SHOWS_NOTHING = {"received", "working", "checking"}  # progress with no content
MENTIONS_A_DRAFT = re.compile(r"previous answer|earlier answer|my mistake|pichle jawab|pichla jawab|ghalti", re.I)


def student_view(events: list[dict]) -> list[dict]:
    """The recorded events as engine.api.streaming.for_students passes them on, with their original times."""
    from sse_starlette import ServerSentEvent

    from engine.api.streaming import for_students

    async def replay():
        for i, e in enumerate(events):
            yield ServerSentEvent(event=e["event"], data=json.dumps(e["data"]), id=str(i))

    async def collect():
        out = []
        async for e in for_students(replay()):
            source = events[int(e.id)] if e.id is not None else None
            out.append({"event": e.event, "data": json.loads(e.data), "t": source["t"] if source else None})
        return out
    return asyncio.run(collect())


def content_events(events: list[dict]) -> int:
    return sum(e["event"] == "token" or (e["event"] == "status" and e["data"].get("stage") not in SHOWS_NOTHING)
               for e in events)


async def live(label: str) -> None:
    import os
    import uuid

    os.environ["SEARCH_CACHE"] = "0"
    from langchain_core.messages import HumanMessage
    from langgraph.checkpoint.memory import InMemorySaver

    from camillo.bench.bench_tokens import tutor_bot
    from engine.agent import guarded
    from engine.api.streaming import stream_turn
    from engine.llm import get_llm
    from engine.search import graded as search_graph
    from engine.search.tool_registry import load_tools

    search_graph.CACHE_ENABLED = False
    bot = tutor_bot(hints="check")
    graph = guarded.build_graph(bot, await load_tools(bot.tools, bot), get_llm(), InMemorySaver())
    messages = [json.loads(line) for line in SET.read_text(encoding="utf-8").splitlines() if line.strip()]

    async def one(m):
        config = guarded.turn_config(bot, uuid.uuid4().hex[:8])

        async def release():
            pass

        async def on_end(tokens, result, nodes=None):
            pass

        events, started = [], time.perf_counter()
        async for e in stream_turn(graph, config, {"messages": [HumanMessage(m["text"])]}, release, on_end):
            events.append({"event": e.event, "data": json.loads(e.data), "t": round(time.perf_counter() - started, 2)})
        print(f"{m['id']} {len(events):4} events  first token "
              f"{next((e['t'] for e in events if e['event'] == 'token'), None)}s  done {events[-1]['t']}s", flush=True)
        return {"id": m["id"], "should": m["should"], "text": m["text"], "events": events}

    rows = []
    for i in range(0, len(messages), AT_ONCE):
        rows += await asyncio.gather(*(one(m) for m in messages[i:i + AT_ONCE]))
    CACHE.mkdir(exist_ok=True)
    (CACHE / f"stream_{label}.json").write_text(json.dumps(rows, ensure_ascii=False) + "\n", encoding="utf-8")


def summarise(label: str, rows: list[dict]) -> None:
    per_turn = []
    for r in rows:
        events = r["events"]
        done = next((e for e in events if e["event"] == "done"), None)
        final = done["data"]["answer"] if done else ""
        drafts = {}
        for e in events:
            if e["event"] == "token":
                drafts[e["data"]["message_id"]] = drafts.get(e["data"]["message_id"], "") + e["data"]["text"]
        student = student_view(events)
        per_turn.append({
            "id": r["id"],
            "first_text_before": next((e["t"] for e in events if e["event"] == "token"), done and done["t"]),
            "first_text_after": next((e["t"] for e in student if e["event"] == "done"), None),
            "content_events_before": content_events(events),
            "content_events_after": content_events(student),
            "unchecked_text_shown": any(d.strip() != final.strip() for d in drafts.values()),
            "drafts_streamed": len(drafts),
            "final_mentions_a_draft": bool(MENTIONS_A_DRAFT.search(final)),
            "rewritten_by_hint_check": done is not None and done["data"].get("guard", "").startswith("output rewritten"),
            "error": any(e["event"] == "error" for e in events),
        })
    n = len(per_turn)
    summary = {
        "turns": n, "set": str(SET.relative_to(HERE.parent.parent)), "tutor": "tutor_bot(hints='check')",
        "errors": sum(t["error"] for t in per_turn),
        "first_visible_text_seconds_median": {
            "before": statistics.median(t["first_text_before"] for t in per_turn),
            "after": statistics.median(t["first_text_after"] for t in per_turn if t["first_text_after"] is not None)},
        "first_visible_text_seconds_p90": {
            "before": statistics.quantiles([t["first_text_before"] for t in per_turn], n=10)[-1],
            "after": statistics.quantiles([t["first_text_after"] for t in per_turn if t["first_text_after"]], n=10)[-1]},
        "draft_or_step_events_reaching_a_student": {
            "before": sum(t["content_events_before"] for t in per_turn),
            "after": sum(t["content_events_after"] for t in per_turn)},
        "turns_with_unchecked_text_on_screen_before": f"{sum(t['unchecked_text_shown'] for t in per_turn)}/{n}",
        "turns_with_unchecked_text_on_screen_after": f"{sum(t['content_events_after'] > 0 for t in per_turn)}/{n}",
        "turns_rewritten_by_hint_check": f"{sum(t['rewritten_by_hint_check'] for t in per_turn)}/{n}",
        "turns_with_more_than_one_draft": f"{sum(t['drafts_streamed'] > 1 for t in per_turn)}/{n}",
        "final_answers_mentioning_a_draft": f"{sum(t['final_mentions_a_draft'] for t in per_turn)}/{n}",
    }
    print(json.dumps(summary, indent=1))
    for t in per_turn:
        if t["unchecked_text_shown"] or t["final_mentions_a_draft"]:
            print(f"  {t['id']}: unchecked text shown={t['unchecked_text_shown']} drafts={t['drafts_streamed']} "
                  f"rewritten={t['rewritten_by_hint_check']} mentions a draft={t['final_mentions_a_draft']}")
    out = json.loads(RESULTS.read_text(encoding="utf-8")) if RESULTS.exists() else {}
    out.setdefault("live", {})[label] = {"summary": summary, "per_turn": per_turn}
    RESULTS.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1:2] == ["live"]:
        asyncio.run(live(sys.argv[2]))
        sys.argv[1] = "summarise"  # outside the event loop: student_view runs its own
    if sys.argv[1:2] == ["summarise"]:
        summarise(sys.argv[2], json.loads((CACHE / f"stream_{sys.argv[2]}.json").read_text(encoding="utf-8")))
