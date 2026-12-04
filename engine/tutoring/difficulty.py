"""How hard is the question? Decides whether the agent thinks before answering.
Camillo Phase 2, Step 14 (course topics 14 and 40).

Reasoning ("thinking") costs output tokens, which are written one at a time, so it costs
time too. A bot with `thinking: hard_only` thinks only when this check says the question is
hard. The check is a small structured-output call (the Difficulty schema) without thinking
of its own. It runs at the same time as the input check (engine/agent/guarded.py), so it adds
no waiting. When it fails, the answer is "hard": the agent thinks, as it always did.
"""

from typing import Literal

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from engine.llm import STRUCTURED_METHOD, without_thinking

DIFFICULTY_PROMPT = """You decide how much reasoning an assistant needs before answering the user's latest message.
The assistant: {bot}

easy: answered by explaining one definition, fact or standard method from the material, or a greeting or small talk.
hard: needs several steps of reasoning or calculation to get right: a word problem, a calculation with specific numbers, comparing or ordering several values, or a question that combines more than one idea.

When unsure, choose hard."""


class Difficulty(BaseModel):
    level: Literal["easy", "hard"] = Field(description="How much reasoning the answer needs.")
    reason: str = Field(description="A few words explaining the choice.")


def make_difficulty_check(llm, bot):
    classifier = without_thinking(llm).with_structured_output(Difficulty, method=STRUCTURED_METHOD)
    prompt = DIFFICULTY_PROMPT.format(bot=f"{bot.name}. {bot.description}")

    async def check(text: str) -> str:
        """Return "easy" or "hard". Never raises: on any failure the agent thinks."""
        try:
            verdict = await classifier.ainvoke([SystemMessage(prompt), HumanMessage(text)])
        except Exception:
            return "hard"
        return verdict.level if verdict else "hard"

    return check


def agent_thinks(thinking: str, difficulty: str | None) -> bool:
    """thinking is the bot's setting; difficulty is this turn's check, or None if none ran."""
    if thinking == "never":
        return False
    if thinking == "hard_only":
        return difficulty != "easy"
    return True
