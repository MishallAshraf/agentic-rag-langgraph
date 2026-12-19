"""Camillo Phase 2, Step 15c - exact math with SymPy (course topic 61).

    python -m unittest tests.engine.tutoring.test_math_check -v

No database or model. Needs sympy (requirements.txt).
"""

import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from engine.tutoring.math_check import Problem, check_math, check_step  # noqa: E402

SET = Path(__file__).resolve().parents[3] / "camillo" / "evals" / "worked_steps.jsonl"


class ProblemTest(unittest.TestCase):
    def test_expressions_and_equations_are_solved_exactly(self):
        self.assertEqual(Problem("3/4 + 1/6").answer(), "11/12 (about 0.9167)")
        self.assertEqual(Problem("3/4 ÷ 5/8").answer(), "6/5 = 1 1/5 (about 1.2)")  # (3/4) / (5/8)
        self.assertEqual(Problem("25% of 800").answer(), "200")
        self.assertEqual(Problem("Rs. 1,200 − Rs. 300").answer(), "900")
        self.assertEqual(Problem("x/4 = 3").answer(), "x = 12")
        self.assertEqual(Problem("2y - 5 = 11").answer(), "y = 8")
        self.assertEqual(Problem("2 1/2 + 1 3/4").answer(), "17/4 = 4 1/4 (about 4.25)")


class StepTest(unittest.TestCase):
    def test_algebra_steps_are_checked_against_the_solution(self):
        problem = Problem("x/4 = 3")
        self.assertEqual(check_step("x/4 × 4 = 3 × 4", problem)[0], "right")
        self.assertEqual(check_step("x = 12", problem)[0], "right")
        verdict, why = check_step("x = 7", problem)
        self.assertEqual(verdict, "wrong")
        self.assertIn("x = 12", why)

    def test_an_identity_is_checked_for_every_value(self):
        problem = Problem("x/3 + 2/3")
        self.assertEqual(check_step("x/3 + 2/3 = (x + 2)/3", problem)[0], "right")
        self.assertEqual(check_step("x/3 + 2/3 = (x + 2)/6", problem)[0], "wrong")

    def test_every_equals_sign_in_a_chain_must_hold(self):
        problem = Problem("25% of 800")
        self.assertEqual(check_step("25% of 800 = 0.25 × 800 = 200", problem)[0], "right")
        verdict, why = check_step("Sale price: 800 − 200 = **Rs. 700**", problem)
        self.assertEqual(verdict, "wrong")
        self.assertIn("800 - 200 is 600, not 700", why)

    def test_a_letter_for_the_unknown_answer_stands_for_the_answer(self):
        # Seen on live tutor turns: "25% of 1200" worked as a proportion with its own letter.
        problem = Problem("25% of 1200")
        self.assertEqual(check_step("n/1200 = 25/100", problem)[0], "right")
        self.assertEqual(check_step("100n = 25 × 1200 = 30000", problem)[0], "right")
        self.assertEqual(check_step("n = 300", problem)[0], "right")
        verdict, why = check_step("n = 250", problem)
        self.assertEqual(verdict, "wrong")
        self.assertIn("n = 300 (the answer)", why)
        self.assertEqual(check_step("4 ⋅ 3 = 12", Problem("4 ⋅ 3"))[0], "right")

    def test_rounded_results_are_allowed_to_the_places_written(self):
        self.assertEqual(check_step("2/3 = 0.67", Problem("2/3"))[0], "right")
        self.assertEqual(check_step("2/3 = 0.6", Problem("2/3"))[0], "wrong")

    def test_a_python_power_is_a_power_and_bold_is_ignored(self):
        self.assertEqual(check_step("3**2 = 9", Problem("3^2"))[0], "right")
        self.assertEqual(check_step("800 - 200 = **600**", Problem("800 - 200"))[0], "right")

    def test_words_are_not_read(self):
        self.assertEqual(check_step("pehle denominator barabar karein", Problem("1/2 + 1/3"))[0], "could not read")


class SafetyTest(unittest.TestCase):
    """The text comes from a model, and SymPy's parser evaluates Python."""

    def test_code_is_never_parsed(self):
        for text in ["__import__('os').system('echo hi') = 1", "x.__class__ = 1", "exec('1') = 1",
                     "open('f').read() = 1", "(lambda: 1)() = 1", "sqrt(4) = 2"]:
            with self.subTest(text=text):
                self.assertEqual(check_step(text, Problem("1 + 1"))[0], "could not read")
                self.assertEqual(Problem(text).answer(), "could not solve the exercise as written")

    def test_huge_powers_are_refused_quickly(self):
        started = time.perf_counter()
        for text in ["9^9^9 = 1", "2^1000 = 1", "10**100 = 1", "2^x = 4", "(2^3)^(2^3) = 1"]:
            with self.subTest(text=text):
                self.assertEqual(check_step(text, Problem("1 + 1"))[0], "could not read")
        self.assertLess(time.perf_counter() - started, 2)

    def test_long_input_is_refused(self):
        self.assertEqual(check_step("1 + " * 100 + "1 = 101", Problem("1"))[0], "could not read")


class LabelledSetTest(unittest.TestCase):
    def test_the_labelled_set(self):
        """camillo/evals/worked_steps.jsonl: every wrong step flagged, no right step flagged."""
        for line in SET.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            problem = Problem(row["problem"])
            for i, step in enumerate(row["steps"]):
                with self.subTest(id=row["id"], step=step):
                    expected = "wrong" if i in row["wrong_steps"] else "right"
                    self.assertEqual(check_step(step, problem)[0], expected)

    def test_the_tools_reply(self):
        reply = check_math("x/4 = 3", ["x/4 × 4 = 3 × 4", "x = 7"])
        self.assertIn("Exact answer: x = 12", reply)
        self.assertIn("Step 1: right", reply)
        self.assertIn("Step 2: wrong", reply)
        self.assertIn("1 wrong step(s)", reply)


class RegistryTest(unittest.TestCase):
    def test_a_bot_can_name_it_and_it_needs_no_approval(self):
        from engine.bot_config import BotConfig
        from engine.search.tool_registry import _local_tool, check_policy

        bot = BotConfig(id="math_bot", name="t", description="t", system_prompt="t", tools=["check_math"])
        self.assertEqual(check_policy(bot), [])
        self.assertEqual(_local_tool("check_math", bot).name, "check_math")


if __name__ == "__main__":
    unittest.main()
