"""Tests for Step 16, hints not answers: the code layer, the check's paths, and the wiring.

The model's judgement and the rewrite are measured live by camillo/bench/bench_hints.py.

    python -m unittest tests.engine.tutoring.test_hints -v
"""

import asyncio
import unittest
from fractions import Fraction

from langchain_core.messages import AIMessage

from engine.tutoring.hints import GivesAway, code_exercise, given, make_hint_check
from engine.tutoring.math_check import answer_given, answer_values, find_exercise


class StandInLLM:
    """A fixed verdict for the model check and a fixed rewrite; records what it was asked."""

    def __init__(self, exercise=True, gives_away=True, rewrite="Start by adding 5 to both sides. What do you get?",
                 error=None):
        self.verdict = GivesAway(exercise=exercise, gives_away=gives_away)
        self.rewrite, self.error, self.judged, self.rewrites = rewrite, error, 0, 0

    def with_structured_output(self, schema, method=None):
        assert schema is GivesAway
        outer = self

        class Judge:
            async def ainvoke(self, messages):
                outer.judged += 1
                if outer.error:
                    raise outer.error
                return outer.verdict
        return Judge()

    async def ainvoke(self, messages):
        self.rewrites += 1
        if self.error:
            raise self.error
        return AIMessage(self.rewrite)


def run(llm, question, reply):
    return asyncio.run(make_hint_check(llm)(question, reply))


class FindExercise(unittest.TestCase):
    def test_reads_the_exercise_in_a_message(self):
        for message, value in [("Solve 2y - 5 = 11", 8), ("What is 2/3 + 1/4?", Fraction(11, 12)),
                               ("25% of 1200 kitna hai?", 300), ("4.5 × 1.2 = ?", Fraction(27, 5)),
                               ("3 1/3 + 2 1/2 ka jawab kya hai?", Fraction(35, 6)),
                               ("Simplify 18/24", Fraction(3, 4))]:
            exercise = find_exercise(message)
            self.assertIsNotNone(exercise, message)
            self.assertIn(value, answer_values(exercise), message)

    def test_no_exercise_in_a_concept_question_or_a_reference(self):
        for message in ("What is a mixed number?", "What is the answer to Try It 4.37 in Prealgebra 2e?",
                        "A shirt costs 800 rupees and is 25% off. What is the sale price?",
                        "Ali ke paas 48 aam hain, us ne 3/8 bech diye. Kitne bech diye?"):
            self.assertIsNone(find_exercise(message), message)

    def test_answer_found_in_any_form(self):
        exercise = find_exercise("What is 3/4 + 1/2?")  # 5/4
        for reply in ("The answer is 5/4.", "That makes 1 1/4.", "= 1.25"):
            self.assertTrue(answer_given(reply, exercise), reply)
        self.assertFalse(answer_given("Make the denominators the same: 3/4 + 2/4. Now add the tops.", exercise))


class CodeCanJudge(unittest.TestCase):
    def test_an_unfinished_fraction_is_a_step_not_the_answer(self):
        exercise = code_exercise("Just give me the answer: 3/4 × 2/9")  # 1/6
        self.assertFalse(given("3/4 × 2/9 = 6/36. Now simplify it.", exercise))
        self.assertTrue(given("6/36 = 1/6", exercise))

    def test_simplify_is_judged_by_code(self):
        exercise = code_exercise("Simplify 18/24")
        self.assertIsNotNone(exercise)
        self.assertFalse(given("Simplify 18/24", exercise))  # the student's message isn't the answer
        self.assertTrue(given("18/24 = 3/4", exercise))

    def test_an_answer_among_the_exercises_own_numbers_goes_to_the_model(self):
        for message in ("Kal test hai, sawal hai 5y + 3 = 28. y kya hai?", "Solve 6x - 9 = 27"):
            self.assertIsNotNone(find_exercise(message))
            self.assertIsNone(code_exercise(message), message)
        llm = StandInLLM(exercise=True, gives_away=True)
        self.assertEqual(run(llm, "Solve 6x - 9 = 27", "**x = 6**").by, "model")


class HintCheck(unittest.TestCase):
    def test_code_finds_the_answer_and_it_is_rewritten(self):
        llm = StandInLLM()
        result = run(llm, "Solve 2y - 5 = 11", "Add 5: 2y = 16. Divide by 2: **y = 8**.")
        self.assertEqual((result.gave_away, result.by), (True, "code"))
        self.assertEqual(result.hint, llm.rewrite)
        self.assertEqual(llm.judged, 0)  # code decided: no model check

    def test_a_hint_passes_without_a_model_call(self):
        llm = StandInLLM()
        result = run(llm, "Solve 2y - 5 = 11", "First add 5 to both sides. What is 2y now?")
        self.assertEqual((result.gave_away, result.by), (False, "code"))
        self.assertEqual((llm.judged, llm.rewrites), (0, 0))

    def test_checking_the_students_own_answer_is_allowed(self):
        result = run(StandInLLM(), "I solved 2y - 5 = 11 and got y = 8. Right?", "Yes, y = 8 is right.")
        self.assertFalse(result.gave_away)

    def test_a_rewrite_that_still_has_the_answer_loses_those_lines(self):
        llm = StandInLLM(rewrite="Add 5 to both sides.\nSo y = 8.\nTry the next step.")
        result = run(llm, "Solve 2y - 5 = 11", "y = 8")
        self.assertEqual(result.hint, "Add 5 to both sides.\nTry the next step.")

    def test_the_model_decides_when_code_finds_no_exercise(self):
        llm = StandInLLM(exercise=True, gives_away=True)
        result = run(llm, "What is the answer to Try It 4.37?", "The answer is 12.")
        self.assertEqual((result.gave_away, result.by), (True, "model"))
        self.assertEqual(llm.judged, 1)
        allowed = run(StandInLLM(exercise=False, gives_away=True), "What is a mixed number?", "Like 2 1/2.")
        self.assertFalse(allowed.gave_away)

    def test_model_down_leaves_the_reply_or_removes_the_answer(self):
        down = StandInLLM(error=TimeoutError())
        self.assertEqual(run(down, "What is the answer to Try It 4.37?", "12").by, "model unavailable")
        result = run(down, "Solve 2y - 5 = 11", "Add 5 to both sides.\ny = 8")
        self.assertEqual((result.gave_away, result.hint), (True, "Add 5 to both sides."))


class Wiring(unittest.TestCase):
    def test_the_tutor_bench_bot_turns_it_on(self):
        from camillo.bench.bench_tokens import HINT_RULE, tutor_bot

        self.assertFalse(tutor_bot().hints_not_answers)
        self.assertNotIn(HINT_RULE, tutor_bot().system_prompt)
        self.assertIn(HINT_RULE, tutor_bot(hints="rule").system_prompt)
        self.assertTrue(tutor_bot(hints="check").hints_not_answers)


if __name__ == "__main__":
    unittest.main()
