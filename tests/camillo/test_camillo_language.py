"""Camillo Phase 2, Step 12 - searching an English textbook from a Roman Urdu question (course topic 11).

    python -m unittest tests.camillo.test_camillo_language -v

The search tool can be told the language its documents are in. It then asks the
agent for search queries in that language, so the agent translates while writing
the query. No database or model needed: these check the tool's schema and the
bot config, which is what the agent sees.
"""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from engine.bot_config import Knowledge  # noqa: E402
from engine.search import graded as search_graph  # noqa: E402
from engine.search.graded import SearchArgs, make_search_tool, search_args  # noqa: E402


def query_description(tool) -> str:
    return tool.args_schema.model_json_schema()["properties"]["query"]["description"]


class LanguageHintTest(unittest.TestCase):
    def test_without_a_language_the_tool_is_unchanged(self):
        self.assertIs(search_args(None), SearchArgs)
        tool = make_search_tool("prealgebra", "the textbook")
        self.assertEqual(query_description(tool), "A short search query to start with.")

    def test_with_a_language_the_query_must_be_in_it(self):
        tool = make_search_tool("prealgebra", "the textbook", language="English")
        description = query_description(tool)
        self.assertIn("written in English", description)
        self.assertIn("even when the user wrote in another language", description)

    def test_the_question_argument_is_kept(self):
        tool = make_search_tool("prealgebra", "the textbook", language="English")
        self.assertEqual(set(tool.args_schema.model_json_schema()["properties"]), {"question", "query"})

    def test_a_new_language_builds_a_new_search_graph(self):
        # A bot rebuilt with a language (no restart) must not reuse the graph built without it.
        built = []
        with patch.object(search_graph, "_graphs", {}), \
             patch.object(search_graph, "build_search_graph", lambda *a: built.append(a) or object()), \
             patch("engine.llm.get_llm", lambda: None):
            first = search_graph.get_search_graph("prealgebra", "the textbook")
            again = search_graph.get_search_graph("prealgebra", "the textbook")
            english = search_graph.get_search_graph("prealgebra", "the textbook", "English")
        self.assertIs(first, again)
        self.assertIsNot(first, english)
        self.assertEqual([a[3] for a in built], [None, "English"])

    def test_bot_config_language_is_optional(self):
        self.assertIsNone(Knowledge(folder="camillo", collection="prealgebra", subject="the textbook").language)
        knowledge = Knowledge(folder="camillo", collection="prealgebra", subject="the textbook", language="English")
        self.assertEqual(knowledge.language, "English")


if __name__ == "__main__":
    unittest.main()
