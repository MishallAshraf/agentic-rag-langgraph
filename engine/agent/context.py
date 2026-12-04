"""The context builder: what the agent sees, built in one place (Camillo Phase 2, Step 15d; topic 39).

Before this step the agent's prompt was the system prompt, the summary and every saved message,
in whatever size they had grown to, with a few instructions appended in the agent node. Now
one function builds it from named parts and fits it to a token budget, most useful first:

    1. the system prompt                         always
    2. this turn: the question, this turn's      always (the answer depends on them)
       searches and passages, the instructions
       for the turn (already searched, a failed
       fact check)
    3. the student: level and current lesson     if it fits (empty until Phase 4 has profiles)
    4. the summary of the earlier conversation   if it fits
    5. earlier turns, newest first, whole        while they fit; the rest are left out

Step 15e: with trim set, the search results of earlier turns keep only their passages' headings
("[1] Prealgebra 2e, page 123") and a note that they can be searched again. The answers that
cite them stay as written; this turn's passages are never trimmed (the fact check needs them).

In the prompt the parts keep their natural order: system prompt, student, summary, earlier
turns oldest first, this turn, the turn's instructions last.

Earlier turns go in whole, so a tool call is never separated from its result (the API rejects
that). A turn left out is still saved; the builder reports how many it left out, and the next
turn's summary takes them in (engine/agent/fact_checked.py), so nothing is lost for more than a turn.

Sizes are estimated at 2 characters per token, which errs high for English (3.0) and Roman
Urdu (2.1) (engine/agent/token_usage.py), so the real prompt stays under the budget. The tool
definitions are sent separately and aren't counted.
"""

import re
from dataclasses import dataclass, field

from langchain_core.messages import AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.messages.utils import count_tokens_approximately

from engine.agent.token_usage import CHARS_PER_TOKEN_UNCOUNTED

# Step 15e: a search result from an earlier turn keeps only its passages' headings,
# "[1] Prealgebra 2e, page 123" (engine/search/graded.py), so earlier answers' citations still point somewhere.
_HEADING = re.compile(r"^\[\d+\] .+$", re.MULTILINE)
TRIMMED_NOTE = "Passages from an earlier turn, left out to save space. Search again if you need their text:"


def estimate(messages: list[AnyMessage]) -> int:
    return count_tokens_approximately(messages, chars_per_token=CHARS_PER_TOKEN_UNCOUNTED) if messages else 0


def trim_passages(message: ToolMessage) -> ToolMessage:
    """A copy of an earlier turn's search result with the passages' text left out (Step 15e)."""
    text = message.text
    headings = _HEADING.findall(text)
    short = "\n".join([TRIMMED_NOTE, *(headings or ["(no passages were found)"])])
    if len(short) >= len(text):
        return message
    if text.startswith("<tool_output"):  # keep the Step 9 data marking
        short = f'<tool_output tool="{message.name}">\n{short}\n</tool_output>'
    return message.model_copy(update={"content": short})


@dataclass
class Context:
    messages: list[AnyMessage]
    tokens: int  # estimated
    parts: dict[str, int] = field(default_factory=dict)  # tokens per part included
    left_out: list[str] = field(default_factory=list)  # parts that didn't fit
    earlier_turns_left_out: int = 0


def split_turns(messages: list[AnyMessage]) -> tuple[list[list[AnyMessage]], list[AnyMessage]]:
    """(earlier turns, this turn). A turn starts at a student's message."""
    starts = [i for i, m in enumerate(messages) if isinstance(m, HumanMessage)]
    if not starts:
        return [], list(messages)
    earlier = [messages[a:b] for a, b in zip(starts, starts[1:], strict=False)]
    if starts[0] > 0:  # messages before the first question (rare): treat as an earlier turn
        earlier.insert(0, messages[:starts[0]])
    return earlier, messages[starts[-1]:]


def build_context(system_prompt: str, messages: list[AnyMessage], budget: int | None = None, *,
                  summary: str | None = None, student: str | None = None,
                  instructions: list[str] = (), trim: set[str] = frozenset()) -> Context:
    """The agent's prompt, fitted to `budget` estimated tokens (None: everything goes in).
    trim: tools whose results from earlier turns keep only their passages' headings (Step 15e)."""
    earlier, this_turn = split_turns(messages)
    earlier = [[trim_passages(m) if isinstance(m, ToolMessage) and m.name in trim else m for m in t]
               for t in earlier]
    system = [SystemMessage(system_prompt)]
    notes = [SystemMessage(text) for text in instructions if text]
    student_part = [SystemMessage(f"About the student:\n{student}")] if student else []
    summary_part = [SystemMessage(f"Summary of the earlier conversation:\n{summary}")] if summary else []

    parts = {"system prompt": estimate(system), "this turn": estimate(this_turn) + estimate(notes)}
    used = sum(parts.values())
    left_out = []

    def fits(tokens: int) -> bool:
        return budget is None or used + tokens <= budget

    for name, part in (("student", student_part), ("summary", summary_part)):
        if not part:
            continue
        size = estimate(part)
        if fits(size):
            parts[name] = size
            used += size
        else:
            left_out.append(name)
            part.clear()

    kept = []
    for turn in reversed(earlier):  # newest first
        size = estimate(turn)
        if not fits(size):
            break  # older turns stay out too: no gaps in the conversation
        kept.insert(0, turn)
        used += size
    dropped = len(earlier) - len(kept)
    if kept:
        parts["earlier turns"] = sum(estimate(t) for t in kept)
    if dropped:
        left_out.append(f"{dropped} earlier turn(s)")

    prompt = system + student_part + summary_part + [m for t in kept for m in t] + this_turn + notes
    return Context(messages=prompt, tokens=used, parts=parts, left_out=left_out, earlier_turns_left_out=dropped)
