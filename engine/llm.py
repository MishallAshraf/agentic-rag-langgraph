"""Shared access to the chat model, through OpenRouter.

OpenRouter is one API in front of many providers (Anthropic, OpenAI, Google,
open-weight models...). It speaks the OpenAI API format, so LangChain's
ChatOpenAI client works by pointing base_url at OpenRouter. Switching models is
then just a different model name - no code or package change.

Settings come from the .env file (see .env.example):
    OPENROUTER_API_KEY   required
    OPENROUTER_MODEL     optional, defaults to DEFAULT_MODEL
    OPENROUTER_FALLBACK_MODELS  optional, comma-separated; "none" turns fallback off
    LLM_BASE_URL         optional, another OpenAI-compatible server instead of OpenRouter
                         (the load tests point it at bench/mock_llm.py, a fake model)
"""

import os

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "anthropic/claude-haiku-5.5"
MAX_OUTPUT_TOKENS = 2000
# How every component asks for structured output (graders, guards, checkers, agents).
# Not "function_calling": with it, the forced tool call was answered by the fallback model
# (gpt-4o-mini), not the configured one; OpenRouter switched quietly instead of failing. Found in Step 16, when the
# improvement loop showed the guard, grader and fact check had all been running on gpt-4o-mini.
STRUCTURED_METHOD = "json_schema"
# Tried in order if the main model fails (Step 9). OpenRouter already retries
# other PROVIDERS of the same model; this covers the model itself being down.
# A different vendor, so one company's outage cannot take out both.
DEFAULT_FALLBACK_MODELS = "openai/gpt-4o-mini"

load_dotenv()

# Gemini 3 and newer reject a tool call in the current turn that lacks the model's "thought signature"
# (a 400). Google's documented value for calls the model didn't make, such as the search that code
# writes first (Step 15b): https://aistudio.google.com/docs/thought-signatures?generate-content=true#openai
GEMINI_HOST = "generativelanguage.googleapis.com"
UNSIGNED_CALL = {"google": {"thought_signature": "skip_thought_signature_validator"}}
_SIGNATURES = "tool_call_extra_content"  # where a reply's signatures are kept, by tool call id


class GeminiChat(ChatOpenAI):
    """ChatOpenAI for Gemini's OpenAI-compatible endpoint. It keeps the signature Gemini puts on a
    tool call (extra_content, which ChatOpenAI drops) and sends it back with that call, as Gemini
    requires; a call with none gets UNSIGNED_CALL. Found in Camillo Phase 2, Step 15d, when the
    benchmarks moved to Gemini's free tier. Streamed replies keep no signature (UNSIGNED_CALL is used),
    which Google says may make the model's tool use worse."""

    def _create_chat_result(self, response, generation_info=None):
        result = super()._create_chat_result(response, generation_info)
        raw = response if isinstance(response, dict) else response.model_dump()
        for generation, choice in zip(result.generations, raw.get("choices", []), strict=False):
            signed = {c["id"]: c["extra_content"] for c in (choice.get("message") or {}).get("tool_calls") or []
                      if c.get("extra_content")}
            if signed:
                generation.message.additional_kwargs[_SIGNATURES] = signed
        return result

    def _get_request_payload(self, input_, *, stop=None, **kwargs):
        payload = super()._get_request_payload(input_, stop=stop, **kwargs)
        signed = {}
        for message in self._convert_input(input_).to_messages():
            signed |= message.additional_kwargs.get(_SIGNATURES, {})
        for message in payload.get("messages", []):
            calls = message.get("tool_calls") or []
            if calls and not any(c["id"] in signed for c in calls):
                calls[0]["extra_content"] = UNSIGNED_CALL  # only the first of parallel calls carries one
            for call in calls:
                if call["id"] in signed:
                    call["extra_content"] = signed[call["id"]]
        return payload


def get_llm(temperature: float = 0, model: str | None = None, reasoning: dict | None = None) -> ChatOpenAI:
    """reasoning: OpenRouter's reasoning setting, passed as is, e.g. {"enabled": False} or
    {"max_tokens": 200}. None leaves the model's default: Claude Haiku 5.5 thinks before
    answering, which Step 13 found was most of the fact check's output (Camillo Phase 2, Step 14)."""
    # LLM_API_KEY is for another server (LLM_BASE_URL); OpenRouter's key stays the default.
    api_key = os.getenv("LLM_API_KEY") or os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise SystemExit(
            "OPENROUTER_API_KEY is not set. Copy .env.example to .env and put your key in it."
        )
    base_url = os.getenv("LLM_BASE_URL", OPENROUTER_BASE_URL)
    # An explicit model wins (the eval judge uses a stronger one), then .env, then the default.
    model = model or os.getenv("OPENROUTER_MODEL", DEFAULT_MODEL)
    fallbacks = os.getenv("OPENROUTER_FALLBACK_MODELS", DEFAULT_FALLBACK_MODELS)
    if fallbacks.strip().lower() == "none":
        fallbacks = []
    else:
        fallbacks = [m.strip() for m in fallbacks.split(",") if m.strip() and m.strip() != model]
    # "models" and "reasoning" are OpenRouter's own fields. Another server (Gemini's OpenAI-compatible
    # endpoint, the load test's fake model) gets a plain request: no fallback list, the model's own thinking.
    extra_body = ({"models": [model, *fallbacks]} if fallbacks else {}) | ({"reasoning": reasoning} if reasoning else {})
    chat = GeminiChat if GEMINI_HOST in base_url else ChatOpenAI
    return chat(
        model=model,
        # OpenRouter's "models" list: the first is tried first, the rest on failure.
        extra_body=(extra_body if base_url == OPENROUTER_BASE_URL else {}) or None,
        base_url=base_url,
        api_key=api_key,
        temperature=temperature,
        # Without a timeout, a request the provider never answers blocks forever
        # (seen in Step 8: an evaluation run hung for over an hour). Fail after
        # 60 s and retry twice instead.
        timeout=60,
        max_retries=2,
        # A ceiling on each reply. Without it OpenRouter reserves credit for the
        # model's full output limit (64k tokens) on every call, and a low balance
        # refuses parallel calls (Step 9). The longest answers here are ~800 tokens.
        max_tokens=MAX_OUTPUT_TOKENS,
        # Ask for token counts on streamed responses too, so we can show them.
        stream_usage=True,
    )


def without_thinking(llm):
    """The same model with its reasoning turned off. Models that aren't OpenRouter clients
    (test fakes) are returned unchanged.

    Not used for the fact check (Camillo Phase 2, Step 14). On planted errors it looked free:
    31 of 34 caught without thinking, 30 with it. But on 60 real first drafts labelled by
    Sonnet 5.5, it caught 20 of 30 problems against 29 with thinking
    (camillo/bench/bench_fact_check.py). Measure on real outputs before turning it on anywhere."""
    if not isinstance(llm, ChatOpenAI) or str(llm.openai_api_base).rstrip("/") != OPENROUTER_BASE_URL:
        return llm
    return llm.model_copy(update={"extra_body": (llm.extra_body or {}) | {"reasoning": {"enabled": False}}})
