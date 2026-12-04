"""Camillo Phase 2, Step 15a - a deterministic arithmetic check (course topic 61).

    python -m unittest tests.engine.tutoring.test_arithmetic -v

No database or model. The lines marked "real" are from tutor answers saved by Step 14's runs.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from engine.tutoring.arithmetic import arithmetic_feedback, find_slips  # noqa: E402

SLIPS = [
    "- You pay = 800 − 200 = **Rs. 700**",  # real: glm-5.3-flash, passed the fact check in Step 14c
    "3 + 1 = 5, so you have 5 pieces.",  # planted in Step 14a, missed by the fact check
    "Discount = 0.25 × 800 = 300",
    "2/3 = 0.6",
    r"$\frac{3}{4} \times 8 = 5$",
    "Pehle 1/4 + 1/6 = 2/10 karein",
    "½ + ¼ = ⅝",  # fraction characters
]

CORRECT = [
    "- Sale price: $140 − $49 = $91",  # real
    "**Jawab: 1/4 + 1/6 = 5/12**",  # real
    "- Agar numbers daalein to: 4/3 + 2/3 = (4+2)/3 = 6/3 = 2.",  # real
    "3. Percent mein badlo: 0.385 × 100 = **38.5%**",  # real: % as a label
    "So 35% = 7/20.",  # real: % as hundredths
    "1. 4.225% = 0.04225",  # real
    "- (2 · 5) / (3 · 5) = 2/3 · 5/5",  # real
    "- Step 4: Total cost = 2000 + 200 = **Rs. 2,200**",  # real
    "- **−0.286** = −286/1000 = −143/500 (2 se divide karke simplify kiya)",  # real
    "Check: −14/5 × (−5/14) = 1 ✓",  # real
    "−(−15) = 15 ✓ The equation is true.",  # real
    "2/3 = 0.67",  # rounded to the places written
    r"$\frac{3}{4} \times 8 = 6$",
    "- Fractions: ½ = 3/6 and ⅓ = 2/6, so 3/6 + 2/6 = **5/6**",  # fresh run (its draft was flagged)
]

NOT_CHECKED = [
    "1. 33 ÷ 8 = 4 with remainder 1.",  # real: a quotient, not the exact value
    "- 8 ko 33 me divide karein: 33 ÷ 8 = **4**, remainder = **1**",  # real
    "- LCD of 5 and 8 = 40",  # real: a number after "of"/"and" is an argument
    "- LCM of 4 aur 6 = 12, to LCD = 12",  # real
    "25% of 1000 = 0.25 × 1000 = **250**",  # real (the second "=" is checked, and right)
    "- × 2 karein: 1×2 / 2×2 = **2/4**",  # real: the spaced slash is the fraction bar
    "(3/4)/(5/8) = 3/4 ÷ 5/8",  # real
    "40 cents, 0.04 = 4 cents.",  # real: a unit change
    "- So, 33/8 = **4 1/8**",  # real: a mixed number
    "x/4 × 4 = 3 × 4",  # real: a variable
    "−1y ÷ (−1) = 15 ÷ (−1)",  # real
    "A = π r^2; agar r = 10 ho to A = 100π square units.",  # real
    "- 3.9 mein 1 decimal place hai, 4.075 mein 3. Kul = 1 + 3 = 4.",  # real
    "if x >= 3 then 2 + 2 == 5",
    "7 mein 1 add karein, jo 9 banta hai",  # planted in Step 14a: a sum in words is not seen
    "- Common denominator 6: 9/6 + 14/6 = 23/6 = **3 5/6** ✓",  # real: ends in a mixed number
    "1½ + 2⅓ = 3 5/6",  # mixed numbers with fraction characters
    "LCM 2 = 8",  # two bare numbers: a label
]


class FindSlipsTest(unittest.TestCase):
    def test_slips_are_found(self):
        for line in SLIPS:
            with self.subTest(line=line):
                self.assertEqual(len(find_slips(line)), 1)

    def test_correct_sums_pass(self):
        for line in CORRECT:
            with self.subTest(line=line):
                self.assertEqual(find_slips(line), [])

    def test_what_it_cannot_read_is_left_alone(self):
        for line in NOT_CHECKED:
            with self.subTest(line=line):
                self.assertEqual(find_slips(line), [])

    def test_the_feedback_names_the_sum_and_the_right_value(self):
        feedback = arithmetic_feedback(find_slips("You pay 800 − 200 = 700."))
        self.assertIn("800 - 200 = 700", feedback)
        self.assertIn("600", feedback)

    def test_every_slip_in_a_chain_and_an_answer_is_reported(self):
        text = "Kul = 2 + 3 = 6\nAur 4 × 5 = 20\nPhir 10 − 4 = 5"
        self.assertEqual([s.written for s in find_slips(text)], ["2 + 3 = 6", "10 - 4 = 5"])


class GraphTest(unittest.TestCase):
    def test_a_wrong_sum_is_sent_back_and_never_shown(self):
        import asyncio

        from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
        from langchain_core.messages import AIMessage, HumanMessage
        from langchain_core.runnables import RunnableLambda
        from langgraph.checkpoint.memory import InMemorySaver

        from engine.agent import fact_checked
        from engine.bot_config import BotConfig

        class Scripted(FakeMessagesListChatModel):
            prompts: list = []

            def bind_tools(self, tools, **kwargs):
                return self

            def with_structured_output(self, schema, **kwargs):
                def unused(_messages):
                    raise AssertionError("no model fact check: nothing was searched")
                return RunnableLambda(unused)

            def invoke(self, messages, *args, **kwargs):
                self.prompts.append(messages)
                return super().invoke(messages, *args, **kwargs)

        llm = Scripted(responses=[AIMessage("You pay 800 − 200 = 700 rupees."),
                                  AIMessage("You pay 800 − 200 = 600 rupees.")], prompts=[])
        bot = BotConfig(id="sum_bot", name="t", description="t", system_prompt="t", tools=[],
                        verify_answers=True)
        graph = fact_checked.build_graph(bot, [], llm, InMemorySaver())
        config = {"configurable": {"thread_id": "sum_bot:t1"}}

        async def turn():
            await graph.ainvoke({"messages": [HumanMessage("25% off Rs. 800?")]}, config)
            return (await graph.aget_state(config)).values
        state = asyncio.run(turn())

        self.assertEqual([m.text for m in state["messages"]], ["25% off Rs. 800?", "You pay 800 − 200 = 600 rupees."])
        self.assertIn("800 - 200 = 700 is wrong", llm.prompts[1][-1].content)  # the feedback the agent saw


if __name__ == "__main__":
    unittest.main()
