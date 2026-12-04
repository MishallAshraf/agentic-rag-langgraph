"""Does the learner profile make the first answer come in the student's language? Camillo Phase 2, Step 15f (topic 39).

    python -m camillo.bench.bench_profile detector     # check the language detector on saved answers (no model calls)
    python -m camillo.bench.bench_profile live <label> # 60 first turns (LLM calls)

camillo/evals/first_turns.jsonl (synthetic, written for this step): 20 first messages from a
student who prefers Roman Urdu. 16 show no language: a bare exercise ("3/4 + 1/6") or a few
English textbook words ("what is a mixed number"). 4 are in Roman Urdu, as a control.

live: each message is the first turn of a new conversation, through the guarded tutor graph
(bench_tokens.tutor_bot, the default model), three times:
  none        no profile: the tutor as before Step 15f
  roman_urdu  profile: grade 6, Roman Urdu
  english     profile: grade 6, English (a check that the profile isn't just pushing Roman Urdu)
Each answer's language is read by reply_language(), a word count with no model call.

detector: reply_language() on the answers saved by earlier runs (camillo/bench/cache), where the
question's language is known. Agreement there is how far the detector can be trusted; every
disagreement is listed to read.

Writes camillo/bench/results/profile.json ("live", per label) and camillo/bench/cache/profile_live_<label>.json
(the answers). Labels so far: profile-wins (the profile's language over the student's own),
message-wins (the student's own language first; the profile's for messages that show none).
"""

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
SET = HERE.parent / "evals" / "first_turns.jsonl"
CACHE = HERE / "cache"
RESULTS = HERE / "results" / "profile.json"

# Common Roman Urdu words that are not English words. ("to", "main", "a" are left out: they are English too.)
ROMAN_URDU = {"hai", "hain", "ka", "ki", "ke", "ko", "se", "mein", "aur", "yeh", "ye", "woh", "wo", "kya", "nahi",
              "nahin", "karein", "karen", "karo", "kar", "karte", "karna", "hota", "hoti", "hote", "tha", "thi", "jo",
              "jab", "phir", "pehle", "sab", "agar", "toh", "liye", "lie", "isko", "isay", "iska", "iski", "uska",
              "hum", "aap", "ap", "ab", "bhi", "sirf", "dono", "matlab", "yani", "jaise", "wala", "wali", "waley"}


def reply_language(text: str) -> str:
    """"roman_urdu" or "english": Roman Urdu when at least 3 words, and 8% of all words, are Roman Urdu words."""
    words = re.findall(r"[a-z]+", text.lower())
    hits = sum(w in ROMAN_URDU for w in words)
    return "roman_urdu" if words and hits >= 3 and hits / len(words) >= 0.08 else "english"


def detector() -> None:
    answers = []
    for path in sorted(CACHE.glob("thinking_*.json")) + sorted(CACHE.glob("models_turns_*.json")):
        for r in json.loads(path.read_text(encoding="utf-8")):
            if r.get("answer"):
                answers.append({"source": path.stem, "id": r["id"], "asked_in": r["lang"], "text": r["answer"]})
    wrong = [a for a in answers if reply_language(a["text"]) != a["asked_in"]]
    by_lang = {lang: f"{sum(a['asked_in'] == lang and a not in wrong for a in answers)}/"
                     f"{sum(a['asked_in'] == lang for a in answers)}" for lang in ("english", "roman_urdu")}
    print(f"detector agrees with the question's language: {by_lang}")
    for a in wrong:
        print(f"  {a['source']} {a['asked_in']}-{a['id']} read as {reply_language(a['text'])}: {a['text'][:160]!r}")
    out = json.loads(RESULTS.read_text(encoding="utf-8")) if RESULTS.exists() else {}
    out["detector"] = {"answers": len(answers), "agrees": by_lang,
                       "disagreements": [{k: a[k] for k in ("source", "id", "asked_in")} for a in wrong]}
    RESULTS.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


PROFILES = {"none": None, "roman_urdu": ("roman_urdu", 6), "english": ("english", 6)}


async def live(label: str) -> None:
    import os
    import statistics
    import time
    import uuid

    os.environ["SEARCH_CACHE"] = "0"
    from langchain_core.messages import AIMessage, HumanMessage
    from langgraph.checkpoint.memory import InMemorySaver

    from camillo.bench.bench_tokens import tutor_bot
    from engine.agent import guarded as guarded_graph
    from engine.agent.token_usage import NodeUsage
    from engine.llm import get_llm
    from engine.search import graded as search_graph
    from engine.search.tool_registry import load_tools
    from engine.tutoring.profile import Profile, student_note

    search_graph.CACHE_ENABLED = False
    bot = tutor_bot()
    graph = guarded_graph.build_graph(bot, await load_tools(bot.tools, bot), get_llm(), InMemorySaver())
    messages = [json.loads(line) for line in SET.read_text(encoding="utf-8").splitlines()]
    rows, summary = [], {}
    for arm, profile in PROFILES.items():
        note = student_note(Profile(grade=profile[1], language=profile[0]) if profile else None)
        for m in messages:
            usage = NodeUsage()
            config = {**guarded_graph.turn_config(bot, uuid.uuid4().hex[:8]), "callbacks": [usage]}
            started = time.perf_counter()
            await graph.ainvoke({"messages": [HumanMessage(m["text"])], "student": note}, config)
            answer = (await graph.aget_state(config)).values["messages"][-1]
            text = answer.text if isinstance(answer, AIMessage) else ""
            rows.append({"arm": arm, "id": m["id"], "kind": m["kind"], "message": m["text"],
                         "language": reply_language(text), "tokens": usage.total(),
                         "seconds": round(time.perf_counter() - started, 1), "answer": text})
            r = rows[-1]
            print(f"{arm:10} {r['id']} {r['kind']:13} -> {r['language']:10} {r['tokens']:6} tokens  {text[:70]!r}",
                  flush=True)
        mine = [r for r in rows if r["arm"] == arm]
        summary[arm] = {
            "note": note,
            "answered_in_roman_urdu": {kind: f"{sum(r['language'] == 'roman_urdu' for r in mine if r['kind'] == kind)}/"
                                             f"{sum(r['kind'] == kind for r in mine)}"
                                       for kind in ("exercise", "english_terms", "roman_urdu")},
            "no_language_shown_answered_in_roman_urdu":
                f"{sum(r['language'] == 'roman_urdu' for r in mine if r['kind'] != 'roman_urdu')}/"
                f"{sum(r['kind'] != 'roman_urdu' for r in mine)}",
            "tokens_per_turn_median": statistics.median(r["tokens"] for r in mine),
        }
        print(arm, json.dumps(summary[arm], ensure_ascii=False))
    CACHE.mkdir(exist_ok=True)
    (CACHE / f"profile_live_{label}.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    out = json.loads(RESULTS.read_text(encoding="utf-8")) if RESULTS.exists() else {}
    out.setdefault("live", {})[label] = {"set": str(SET.relative_to(HERE.parent.parent)), "tools": bot.tools,
                                         "model": os.environ.get("OPENROUTER_MODEL", "default (engine/llm.py)"),
                                         "arms": summary}
    RESULTS.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1:2] == ["live"]:
        import asyncio

        asyncio.run(live(sys.argv[2]))
    else:
        detector()
