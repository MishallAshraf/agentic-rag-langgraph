"""The replay demo's recorder (frontend/scripts/record_demo.py): what may be shown in public.

    python -m unittest tests.frontend.test_record_demo -v

Only the rules on recorded events are tested; nothing here calls the API or a model.
"""

import importlib.util
import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "frontend" / "scripts" / "record_demo.py"
spec = importlib.util.spec_from_file_location("record_demo", SCRIPT)
record_demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(record_demo)


def turn(answer="An answer.", sources=(), guard="ok"):
    """A recorded turn's events, as read_events yields them."""
    return [(0.0, {"type": "status", "data": {"stage": "received"}}),
            (1.0, {"type": "done", "data": {"answer": answer, "sources": list(sources), "guard": guard}})]


def public(events, bot_id=""):
    with redirect_stdout(io.StringIO()):
        return record_demo.public(events, bot_id)


class PublicSources(unittest.TestCase):
    def test_other_bots_keep_the_old_rule(self):
        self.assertTrue(public(turn(sources=['0012-chroma.md, section "Decision"']), "research_assistant"))
        self.assertTrue(public(turn(), "research_assistant"))  # no sources at all
        self.assertFalse(public(turn(sources=["Prealgebra 2e, page 254"]), "research_assistant"))
        self.assertFalse(public(turn(sources=["Prealgebra 2e, page 254"])))  # no bot given
        self.assertFalse(public(turn(sources=["notes.pdf, page 3"]), "architecture_guide"))

    def test_the_tutor_may_cite_the_textbook(self):
        self.assertTrue(public(turn(sources=["Prealgebra 2e, page 254"]), "camillo_tutor"))
        self.assertTrue(public(turn(sources=["Prealgebra 2e, page 254-255", "Prealgebra 2e, page 9"]),
                               "camillo_tutor"))

    def test_the_tutor_may_not_cite_anything_else(self):
        self.assertFalse(public(turn(sources=["Psychotherapy.pdf, page 3"]), "camillo_tutor"))
        self.assertFalse(public(turn(sources=["Prealgebra 2e, page 254", "lesson.pdf, page 1"]), "camillo_tutor"))
        self.assertFalse(public(turn(sources=["Prealgebra 2e"]), "camillo_tutor"))  # no page: not a citation
        self.assertFalse(public(turn(sources=["My Prealgebra 2e, page 4"]), "camillo_tutor"))  # must start with it

    def test_a_failed_turn_is_never_public(self):
        self.assertFalse(public(turn(answer=""), "camillo_tutor"))
        self.assertFalse(public(turn(guard="error"), "camillo_tutor"))
        self.assertFalse(public(turn()[:1], "camillo_tutor"))  # no done event


class ScriptedChecks(unittest.TestCase):
    def test_a_hint_must_not_give_the_answer_away(self):
        hint = record_demo.Turn("3/4 + 1/6?", cite=True, never="11/12")
        self.assertIsNone(record_demo.problem(hint, turn("Pehle LCD nikaalo: 12.", ["Prealgebra 2e, page 254"])))
        self.assertEqual(record_demo.problem(hint, turn("Jawab 11/12 hai.", ["Prealgebra 2e, page 254"])),
                         "contains '11/12'")
        self.assertEqual(record_demo.problem(hint, turn("Pehle LCD nikaalo: 12.")), "cites no source")

    def test_an_unchecked_turn_passes(self):
        self.assertIsNone(record_demo.problem(record_demo.Turn("11/12?"), turn("Haan, 11/12 sahi hai!")))

    def test_every_question_form_becomes_conversations(self):
        convos = record_demo.conversations(["a?", [record_demo.Turn("b?"), record_demo.Turn("c?")]])
        self.assertEqual([[t.text for t in c] for c in convos], [["a?"], ["b?", "c?"]])
        self.assertEqual(record_demo.conversations([]), [])


class SavedConversations(unittest.TestCase):
    def test_a_conversation_is_saved_with_its_takes_and_every_turn(self):
        recorded = {"turns": {}, "conversations": {}}
        convo = [record_demo.Turn("x?"), record_demo.Turn("y?")]
        record_demo.save(recorded, "camillo_tutor", convo, [turn("1"), turn("2")], 2)
        self.assertEqual(recorded["conversations"]["camillo_tutor"], [{"messages": ["x?", "y?"], "takes": 2}])
        self.assertEqual(sorted(recorded["turns"]), ["camillo_tutor|x?", "camillo_tutor|y?"])
        # Recording the same conversation again replaces it instead of adding a second copy.
        record_demo.save(recorded, "camillo_tutor", convo, [turn("1"), turn("2")], 1)
        self.assertEqual(recorded["conversations"]["camillo_tutor"], [{"messages": ["x?", "y?"], "takes": 1}])

    def test_a_message_in_two_conversations_is_refused(self):
        recorded = {"turns": {}, "conversations": {}}
        record_demo.save(recorded, "camillo_tutor", [record_demo.Turn("x?"), record_demo.Turn("y?")],
                         [turn(), turn()], 1)
        with self.assertRaises(SystemExit):
            record_demo.save(recorded, "camillo_tutor", [record_demo.Turn("z?"), record_demo.Turn("y?")],
                             [turn(), turn()], 1)


if __name__ == "__main__":
    unittest.main()
