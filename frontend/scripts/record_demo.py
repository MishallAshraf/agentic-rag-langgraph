"""Record real conversations for the frontend's replay demo.

Runs against the local API (python -m engine.api.app) and saves every streamed event with
its timing to src/demo/recordings.json. The replay build (VITE_REPLAY=1) plays
these back, so the public demo needs no server, no key and costs nothing.

    DEMO_USER=... DEMO_PASSWORD_FILE=path python frontend/scripts/record_demo.py [bot_id ...]

Sign in as a user who can open the bots being recorded: the Camillo tutor is recorded
as a demo student (a member with a grade and a language), so the recording shows exactly
what a student sees.

Only bots whose documents can be shown publicly are recorded. An answer that cites
anything outside docs/adr is dropped, except the textbook citations of the bots in
PUBLIC_SOURCES. Nothing recorded is edited: a conversation whose turn fails its check
is recorded again from the start, and the number of takes is saved with it.
"""

import json
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

API = os.getenv("API_URL", "http://127.0.0.1:8000")
OUT = Path(__file__).resolve().parent.parent / "src" / "demo" / "recordings.json"
MAX_TAKES = 3


@dataclass(frozen=True)
class Turn:
    """One scripted student message, and what its recorded answer must (not) do."""
    text: str
    cite: bool = False     # the answer must cite a source
    never: str = ""        # text the answer must not contain (an exercise's final answer)


# A bot's questions: None for its own suggested questions, a list of strings for one-turn
# conversations (each in its own thread), or a list of conversations (lists of Turns, each
# conversation sent in order in one thread).
QUESTIONS = {
    "architecture_guide": None,
    "research_assistant": [
        "How does the project check that answers are faithful to the sources, and how does it guard against "
        "prompt injection?",
        "Why does the project keep Chroma as its vector store, and how does it decide which tool calls need human approval?",
    ],
    "camillo_tutor": [
        [Turn("3/4 + 1/6 kaise karte hain? ye mera homework hai", cite=True, never="11/12"),
         Turn("kya jawab 4/10 hai?", never="11/12"),
         Turn("11/12?")],
        [Turn("What is a percent? Show me with an example.", cite=True)],
    ],
}

# Sources a bot may cite in public besides docs/adr: Prealgebra 2e is CC BY-NC-SA 4.0,
# which allows this non-commercial demo with attribution (the credit below).
PUBLIC_SOURCES = {"camillo_tutor": re.compile(r"^Prealgebra 2e, page \d+")}
CREDITS = {"camillo_tutor": {"text": "Prealgebra 2e by OpenStax, CC BY-NC-SA 4.0",
                             "url": "https://openstax.org/details/books/prealgebra-2e"}}


def read_events(response):
    """Yield (seconds since start, event dict) from an SSE response."""
    start = time.monotonic()
    block: list[str] = []
    for line in response.iter_lines():
        if line:
            block.append(line)
            continue
        kind, data = "message", []
        for part in block:
            if part.startswith("event:"):
                kind = part[6:].strip()
            elif part.startswith("data:"):
                data.append(part[5:].removeprefix(" "))
        block = []
        if data:
            yield round(time.monotonic() - start, 3), {"type": kind, "data": json.loads("\n".join(data))}


def public(events, bot_id: str = "") -> bool:
    """True if a recorded turn finished and cites only what may be shown publicly."""
    done = next((e for _, e in events if e["type"] == "done"), None)
    if not done or not done["data"]["answer"] or done["data"]["guard"] == "error":
        print("  dropped: the turn failed")
        return False
    allowed = PUBLIC_SOURCES.get(bot_id)
    for source in done["data"]["sources"]:
        if allowed and allowed.match(source):
            continue
        if ".md" not in source or ".pdf" in source.lower():
            print(f"  dropped: cites {source!r}")
            return False
    return True


def problem(turn: Turn, events) -> str | None:
    """Why a public turn's answer fails its scripted check, or None if it passes."""
    done = next(e for _, e in events if e["type"] == "done")["data"]
    if turn.cite and not done["sources"]:
        return "cites no source"
    if turn.never and turn.never in done["answer"]:
        return f"contains {turn.never!r}"
    return None


def conversations(questions) -> list[list[Turn]]:
    """Every form of a bot's questions as a list of conversations."""
    return [[Turn(q)] if isinstance(q, str) else list(q) for q in questions]


def send(client, bot_id: str, thread: str, text: str):
    with client.stream("POST", f"/bots/{bot_id}/threads/{thread}/messages", json={"text": text},
                       headers={"Accept": "text/event-stream"}) as r:
        r.raise_for_status()
        return list(read_events(r))


def record(client, bot_id: str, convo: list[Turn]) -> tuple[list[list], int] | None:
    """Record one conversation in a new thread. A one-turn conversation that fails is dropped,
    as before; a scripted conversation is recorded again from the start, up to MAX_TAKES times.
    Returns each turn's events and the number of takes, or None."""
    takes = 1 if len(convo) == 1 and not (convo[0].cite or convo[0].never) else MAX_TAKES
    for take in range(1, takes + 1):
        thread = client.post(f"/bots/{bot_id}/threads").json()["thread_id"]
        recorded = []
        for turn in convo:
            print(f"{bot_id} (take {take}): {turn.text}")
            events = send(client, bot_id, thread, turn.text)
            why = None if public(events, bot_id) else "not public"
            why = why or problem(turn, events)
            if why:
                print(f"  take {take} failed: {why}")
                break
            recorded.append(events)
            print(f"  kept: {len(events)} events, {events[-1][0]:.1f}s")
        else:
            return recorded, take
    return None


def save(recorded: dict, bot_id: str, convo: list[Turn], events: list[list], takes: int) -> None:
    texts = [t.text for t in convo]
    for text, turn_events in zip(texts, events, strict=True):
        key = f"{bot_id}|{text}"
        other = [c["messages"] for c in recorded["conversations"].get(bot_id, []) if text in c["messages"]]
        if any(m != texts for m in other):
            sys.exit(f"{key} is already recorded in another conversation; replay looks turns up by text.")
        recorded["turns"][key] = [{"t": t, **e} for t, e in turn_events]
    saved = [c for c in recorded["conversations"].get(bot_id, []) if c["messages"] != texts]
    recorded["conversations"][bot_id] = saved + [{"messages": texts, "takes": takes}]


def main():
    password = Path(os.environ["DEMO_PASSWORD_FILE"]).read_text().strip()
    today = time.strftime("%Y-%m-%d")
    with httpx.Client(base_url=API, timeout=300) as client:
        client.post("/auth/login", json={"username": os.environ["DEMO_USER"], "password": password}).raise_for_status()
        bots = {b["id"]: b for b in client.get("/bots").json()}
        # Re-running adds to the saved recordings, so one bot can be recorded again on its own.
        recorded = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"bots": [], "turns": {}}
        recorded.setdefault("conversations", {})
        recorded.setdefault("dates", {b["id"]: recorded.get("recorded_at", today) for b in recorded["bots"]})
        recorded.setdefault("credits", {})
        only = set(sys.argv[1:])
        for bot_id, questions in QUESTIONS.items():
            if only and bot_id not in only:
                continue
            bot = bots[bot_id]
            kept = []
            for convo in conversations(questions or bot["suggested_questions"]):
                result = record(client, bot_id, convo)
                if result:
                    save(recorded, bot_id, convo, *result)
                    kept.append(convo[0].text)
            saved = {b["id"]: b for b in recorded["bots"]}
            old = saved.get(bot_id, {}).get("suggested_questions", [])
            kept = old + [q for q in kept if q not in old]
            if kept:
                saved[bot_id] = {**bot, "suggested_questions": kept}
                recorded["dates"][bot_id] = today
                if bot_id in CREDITS:
                    recorded["credits"][bot_id] = CREDITS[bot_id]
            recorded["bots"] = [saved[b] for b in QUESTIONS if b in saved]
        recorded["recorded_at"] = max(recorded["dates"].values(), default=today)
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(recorded, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"Saved {len(recorded['turns'])} turns to {OUT}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
