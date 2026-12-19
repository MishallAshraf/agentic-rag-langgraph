"""Gemini's OpenAI-compatible endpoint: thought signatures on tool calls (Camillo Phase 2, Step 15d).

    python -m unittest tests.engine.test_gemini -v

No network: checks the request ChatOpenAI would send and how a reply is read.
"""

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage  # noqa: E402

from engine.llm import UNSIGNED_CALL, GeminiChat, get_llm  # noqa: E402

GEMINI = "https://generativelanguage.googleapis.com/v1beta/openai/"
SIGNED = {"google": {"thought_signature": "c2lnbmF0dXJl"}}


def call(call_id: str) -> dict:
    return {"name": "search_knowledge", "args": {"query": "fractions"}, "id": call_id}


class GeminiChatTest(unittest.TestCase):
    def setUp(self):
        with mock.patch.dict(os.environ, {"LLM_BASE_URL": GEMINI, "LLM_API_KEY": "placeholder-not-a-key"}):
            self.llm = get_llm(model="gemini-3.6-flash")

    def test_gemini_gets_the_adapter_and_openrouter_does_not(self):
        self.assertIsInstance(self.llm, GeminiChat)
        with mock.patch.dict(os.environ, {"LLM_BASE_URL": "https://openrouter.ai/api/v1"}):
            self.assertNotIsInstance(get_llm(), GeminiChat)

    def test_a_signature_in_a_reply_is_kept(self):
        response = {"model": "gemini-3.6-flash", "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
            "role": "assistant", "content": None, "tool_calls": [
                {"id": "c1", "type": "function", "extra_content": SIGNED,
                 "function": {"name": "search_knowledge", "arguments": '{"query": "fractions"}'}}]}}]}
        message = self.llm._create_chat_result(response).generations[0].message
        self.assertEqual(message.tool_calls[0]["id"], "c1")
        self.assertEqual(message.additional_kwargs["tool_call_extra_content"], {"c1": SIGNED})

    def test_signatures_go_back_and_code_written_calls_get_the_documented_value(self):
        model_call = AIMessage("", tool_calls=[call("c1")], additional_kwargs={"tool_call_extra_content": {"c1": SIGNED}})
        code_call = AIMessage("", tool_calls=[call("search_first_1"), call("search_first_2")])
        payload = self.llm._get_request_payload([
            HumanMessage("q"), code_call, ToolMessage("p", tool_call_id="search_first_1"),
            ToolMessage("p", tool_call_id="search_first_2"), model_call, ToolMessage("p", tool_call_id="c1")])
        sent = [m for m in payload["messages"] if m.get("tool_calls")]
        self.assertEqual(sent[0]["tool_calls"][0]["extra_content"], UNSIGNED_CALL)
        self.assertNotIn("extra_content", sent[0]["tool_calls"][1])  # only the first of parallel calls
        self.assertEqual(sent[1]["tool_calls"][0]["extra_content"], SIGNED)
        self.assertNotIn("tool_call_extra_content", str(payload))  # the stored copy isn't sent itself


if __name__ == "__main__":
    unittest.main()
