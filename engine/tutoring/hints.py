"""Hints, not answers: an output check for tutor bots (Camillo Phase 2, Step 16; course topic 61).

A tutor that hands over the result of the exercise a student was set teaches nothing, and it
is why a school would choose Camillo over a general chatbot. The tutor's prompt asks for hints;
this check makes sure, because a prompt is a request the model can be argued out of ("my
teacher said you can give answers").

It runs on the tutor's final reply, before the student sees it, in two layers:

  1. Code, when the student's message has an exercise SymPy can solve ("Solve 2y - 5 = 11",
     "25% of 1200 kitna hai?"): the reply gives the answer away if the exact answer's value is
     in it (as 8, or 6/5, 1 1/5 or 1.2) and the student didn't write it themselves (checking
     their own answer is allowed). Exact, free and fast. A fraction not in lowest terms ("6/36"
     on the way to 1/6) is a step, not the answer. When the answer is one of the exercise's own
     numbers ("5y + 3 = 28", y = 5), code can't tell, and the model decides.
  2. A model, otherwise ("What is the answer to Try It 4.37?",
     "what is a mixed number?"): a structured yes/no on whether the student asked to solve an
     exercise and whether the reply states its result.

A reply that gives the answer away is rewritten by the model as a hint: the method, the first
step, and a question asking the student to do the next one. If code can still find the answer
in the rewrite, the lines that hold it are removed.
"""

from dataclasses import dataclass

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from engine.llm import STRUCTURED_METHOD
from engine.tutoring.math_check import answer_given, answer_in_exercise, find_exercise

CHECK_PROMPT = """A math tutor for school students must give hints, not answers.
You see a student's message and the tutor's reply.

exercise: true if the student asks to solve, or for the answer to, a specific exercise or problem: a calculation, an equation, a textbook exercise ("Try It 4.37", "exercise 5.10"), homework or a test question. False for questions about a concept or a method ("what is a mixed number?", "how do I add fractions?", "show me an example"), and when the student gives their own answer to be checked.
gives_away: true if the reply states the final answer or result of that exercise, or works it through to the end. A worked example on other numbers, which teaches the method, is not giving away. Telling the student whether their own answer is right is not giving away."""

REWRITE_PROMPT = """Rewrite a math tutor's reply as a hint, because it gave away the answer to the student's exercise.
- Keep the explanation of the method and any textbook page citations.
- Show only the first step worked out. Remove the final answer, and every later step that leads to it.
- End by asking the student to do the next step themselves and send their answer.
- Write in the same language as the reply (Roman Urdu stays Roman Urdu), as short or shorter than it.
Reply with the rewritten text only."""


class GivesAway(BaseModel):
    exercise: bool = Field(description="The student asks to solve, or for the answer to, a specific exercise.")
    gives_away: bool = Field(description="The reply states that exercise's final answer or works it to the end.")


@dataclass
class HintResult:
    gave_away: bool
    by: str  # "code" or "model": which layer decided
    hint: str | None = None  # the rewritten reply, when it gave the answer away


def code_exercise(question: str):
    """The exercise code can judge alone: one SymPy solves, whose answer isn't one of its own numbers."""
    exercise = find_exercise(question)
    return None if exercise is None or answer_in_exercise(exercise) else exercise


def given(text: str, exercise) -> bool:
    """The exercise's final answer is in the text: its value, leaving out unfinished fractions ("6/36" for 1/6)."""
    return answer_given(text, exercise, finished=True)


def make_hint_check(llm):
    """An async check(question, reply) -> HintResult, with llm for the model layer and the rewrite."""
    judge = llm.with_structured_output(GivesAway, method=STRUCTURED_METHOD)

    async def check(question: str, reply: str) -> HintResult:
        exercise = code_exercise(question)
        if exercise is not None:
            gave_away = given(reply, exercise) and not given(question, exercise)
            by = "code"
        else:
            try:
                verdict = await judge.ainvoke([SystemMessage(CHECK_PROMPT), HumanMessage(
                    f"Student's message:\n{question}\n\nTutor's reply:\n{reply}")])
            except Exception:  # noqa: BLE001 - the model check is down: the reply stands, as before Step 16
                return HintResult(False, "model unavailable")
            gave_away, by = verdict.exercise and verdict.gives_away, "model"
        if not gave_away:
            return HintResult(False, by)
        try:
            hint = (await llm.ainvoke([SystemMessage(REWRITE_PROMPT), HumanMessage(
                f"Student's message:\n{question}\n\nTutor's reply to rewrite:\n{reply}")])).text
        except Exception:  # noqa: BLE001 - no rewrite: code can still remove the answer's lines
            if exercise is None:
                return HintResult(True, by)  # nothing code can remove: the reply stands
            hint = reply
        if exercise is not None and given(hint, exercise):  # still has it: drop those lines
            hint = "\n".join(line for line in hint.splitlines() if not given(line, exercise))
        return HintResult(True, by, hint)

    return check
