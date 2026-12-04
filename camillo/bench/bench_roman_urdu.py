"""Does search find the right page when a student asks in Roman Urdu? Camillo Phase 2, Step 12 (topic 11).

    python -m camillo.bench.bench_roman_urdu translate   # needs OPENROUTER_API_KEY; writes the English versions
    python -m camillo.bench.bench_roman_urdu queries     # needs OPENROUTER_API_KEY; the agent's own search queries
    python -m camillo.bench.bench_roman_urdu first_queries   # the queries code writes with search_first (Step 15)
    python -m camillo.bench.bench_roman_urdu run         # needs the "prealgebra" collection (Step 11)
    python -m camillo.bench.bench_roman_urdu run --skip-models   # keep the multilingual models' saved rows

The same 30 questions as Step 11, asked in Roman Urdu (camillo/evals/
questions_roman_urdu.jsonl), each with the same book phrase that fixes its
expected page. A question counts as found when one of the top 5 results cites
that page. Compared, for each search mode:

  bge-small-en (today)    the engine's English embedding model, on the stored chunks
  translate first         the LLM turns the question into English, then today's search
  agent query             what the product actually searches: the query the agent writes
                          when it calls the search tool, without and with the tool's
                          language hint (engine/search/graded.py, knowledge.language)
  <multilingual model>    the same chunks embedded in memory by a multilingual model
                          (nothing in the database changes)

English questions are run too, so a model that helps Roman Urdu but hurts
English shows up. Writes camillo/bench/results/roman_urdu.json.
"""

import hashlib
import json
import statistics
import sys
import time
from pathlib import Path

import numpy as np
from fastembed import TextEmbedding

from camillo.bench.bench_retrieval import MODES, K, cited, expected_pages, load
from camillo.ingest_textbook import COLLECTION
from engine.search.retrieval import Retriever, get_retriever

HERE = Path(__file__).parent
TRANSLATIONS = HERE / "results" / "roman_urdu_translations.json"
AGENT_QUERIES = HERE / "results" / "roman_urdu_agent_queries.json"
CACHE = HERE / "cache"  # chunk vectors per multilingual model; not committed
SUBJECT = "the textbook Prealgebra 2e (fractions, decimals, percents)"
TUTOR_PROMPT = ("You are a math tutor for school students in Pakistan. Before answering, search the "
                "textbook for the passages that explain the student's question.")

# Multilingual models fastembed runs on CPU. Each has its own way of telling a
# question from a passage; EmbeddingGemma's are from its model card.
MODELS = {
    "paraphrase-multilingual-MiniLM-L12-v2": {
        "name": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2", "query": "{}", "passage": "{}"},
    "embeddinggemma-300m": {
        "name": "google/embeddinggemma-300m",
        "query": "task: search result | query: {}", "passage": "title: none | text: {}"},
}

TRANSLATE_PROMPT = (
    "A student asked this math question in Roman Urdu (Urdu written in English letters). "
    "Translate it into natural English. Keep numbers and symbols exactly as they are. "
    "Reply with the English question only.\n\n{}"
)


def translate() -> None:
    """Needs only the LLM, so it runs wherever the API key is."""
    from engine.llm import get_llm

    llm = get_llm()
    out, times = {}, []
    for q in load("questions_roman_urdu.jsonl"):
        started = time.perf_counter()
        out[q["id"]] = llm.invoke(TRANSLATE_PROMPT.format(q["question"])).content.strip()
        times.append((time.perf_counter() - started) * 1000)
        print(f"{q['id']}: {q['question']}\n     -> {out[q['id']]}")
    TRANSLATIONS.parent.mkdir(exist_ok=True)
    TRANSLATIONS.write_text(json.dumps({"ms_p50": round(statistics.median(times)), "questions": out},
                                       indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def queries() -> None:
    """The query the agent writes when it calls the search tool, for each question in both
    languages: once with the tool as it was, once with the language hint."""
    from langchain_core.messages import HumanMessage, SystemMessage

    from engine.llm import get_llm
    from engine.search.graded import make_search_tool

    llm = get_llm()
    out = {}
    for label, language in (("no hint", None), ("language hint", "English")):
        tool = make_search_tool(COLLECTION, SUBJECT, language=language)
        agent = llm.bind_tools([tool], tool_choice=tool.name)
        out[label] = {}
        for file in ("questions.jsonl", "questions_roman_urdu.jsonl"):
            lang = "roman_urdu" if "roman" in file else "english"
            out[label][lang] = {}
            for q in load(file):
                reply = agent.invoke([SystemMessage(TUTOR_PROMPT), HumanMessage(q["question"])])
                out[label][lang][q["id"]] = reply.tool_calls[0]["args"]["query"]
                print(f"{label:13} {lang:10} {q['id']}: {out[label][lang][q['id']]}")
    AGENT_QUERIES.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def first_queries() -> None:
    """Step 15: the query code writes before the agent's first call (engine/tutoring/search_first.py), for
    the tutor bot, added next to the agent's saved queries so `run` scores both.
    --no-thinking: the writer without reasoning, kept as its own row."""
    from camillo.bench.bench_tokens import tutor_bot
    from engine.llm import get_llm
    from engine.tutoring.search_first import make_query_writer

    thinking = "--no-thinking" not in sys.argv
    write = make_query_writer(get_llm(), tutor_bot().knowledge, thinking=thinking)
    out = json.loads(AGENT_QUERIES.read_text(encoding="utf-8")) if AGENT_QUERIES.exists() else {}
    out.pop("search first (code writes the query)", None)  # an earlier trial's unlabelled row
    label = f"search first (code writes the query, {'thinking' if thinking else 'no thinking'})"
    out[label] = {}
    for file in ("questions.jsonl", "questions_roman_urdu.jsonl"):
        lang = "roman_urdu" if "roman" in file else "english"
        out[label][lang] = {q["id"]: write(q["question"]) for q in load(file)}
        for qid, query in out[label][lang].items():
            print(f"{lang:10} {qid}: {query}")
    AGENT_QUERIES.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def normalise(m: np.ndarray) -> np.ndarray:
    return m / np.linalg.norm(m, axis=-1, keepdims=True)


class InMemoryRetriever(Retriever):
    """The stored chunks, embedded by another model and searched in memory.
    Keyword search, fusion and reranking are the engine's own."""

    def __init__(self, base: Retriever, model: dict):
        self.store, self.docs, self.bm25 = base.store, base.docs, base.bm25
        self.model = TextEmbedding(model["name"])
        self.query_format = model["query"]
        passages = [model["passage"].format(d.page_content) for d in self.docs]
        # The book's vectors don't change when the questions do: cache them, keyed by the model
        # and a fingerprint of the chunks, so a rerun embeds only the questions.
        fingerprint = hashlib.sha256("\x00".join(passages).encode()).hexdigest()[:16]
        cache = CACHE / f"{model['name'].replace('/', '__')}-{fingerprint}.npz"
        if cache.exists():
            saved = np.load(cache)
            self.matrix, self.embed_seconds = saved["matrix"], float(saved["embed_seconds"])
            self.cached = True
            return
        self.cached = False
        started = time.perf_counter()
        # Small batches: fastembed's default (256 long chunks at once) ran a 7 GB Codespace out of memory.
        vectors = list(self.model.embed(passages, batch_size=16))
        self.embed_seconds = time.perf_counter() - started  # the first, uncached run's time
        self.matrix = normalise(np.array(vectors))
        CACHE.mkdir(exist_ok=True)
        np.savez(cache, matrix=self.matrix, embed_seconds=self.embed_seconds)

    def vector(self, query: str, k: int):
        q = normalise(np.array(next(self.model.embed([self.query_format.format(query)]))))
        return [self.docs[i] for i in np.argsort(-(self.matrix @ q))[:k]]


def score(retriever: Retriever, questions: list[dict], mode: str, texts: dict | None = None) -> dict:
    """Questions found in the top K; texts, when given, replaces each question with what is searched."""
    found, times, misses = 0, [], []
    for q in questions:
        started = time.perf_counter()
        docs = retriever.search(texts[q["id"]] if texts else q["question"], k=K, mode=mode)
        times.append((time.perf_counter() - started) * 1000)
        if any(lo <= p <= hi for d in docs for lo, hi in [cited(d)] for p in q["pages"]):
            found += 1
        else:
            misses.append(q["id"])
    return {"found": found, "ms_p50": round(statistics.median(times), 1), "misses": misses}


def run(skip_models: bool = False) -> None:
    english = load("questions.jsonl")
    roman = load("questions_roman_urdu.jsonl")
    for q in english + roman:
        q["pages"] = sorted(expected_pages(q["phrase"]))
    translations = json.loads(TRANSLATIONS.read_text(encoding="utf-8")) if TRANSLATIONS.exists() else None

    agent = json.loads(AGENT_QUERIES.read_text(encoding="utf-8")) if AGENT_QUERIES.exists() else {}

    base = get_retriever(COLLECTION)
    setups = [("bge-small-en (today)", base, None)]
    if translations:
        setups.append(("translate first", base, {"roman_urdu": translations["questions"]}))
    for label, texts in agent.items():
        setups.append((label if label.startswith("search first") else f"agent query, {label}", base, texts))
    for label, model in ({} if skip_models else MODELS).items():
        r = InMemoryRetriever(base, model)
        print(f"{label}: {len(r.docs)} chunks embedded in {r.embed_seconds:.0f} s{' (cached)' if r.cached else ''}")
        setups.append((label, r, None))

    path = HERE / "results" / "roman_urdu.json"
    saved = json.loads(path.read_text(encoding="utf-8"))["setups"] if path.exists() else {}
    results = {"k": K, "questions": len(roman), "chunks": len(base.docs),
               "translation_ms_p50": translations and translations["ms_p50"],
               "setups": {m: saved[m] for m in MODELS if skip_models and m in saved}}
    for label, retriever, texts in setups:
        row = {"embed_seconds": round(getattr(retriever, "embed_seconds", 0))}
        for mode in MODES:
            row[mode] = {"roman_urdu": score(retriever, roman, mode, texts and texts["roman_urdu"])}
            if texts is None or "english" in texts:  # the translation step has only the Roman Urdu ones
                row[mode]["english"] = score(retriever, english, mode, texts and texts["english"])
            en = row[mode].get("english", {}).get("found", "-")
            print(f"{label:40} {mode:8} Roman Urdu {row[mode]['roman_urdu']['found']:>2}/30   "
                  f"English {en:>2}/30   p50 {row[mode]['roman_urdu']['ms_p50']} ms")
        results["setups"][label] = row

    path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(skip_models="--skip-models" in sys.argv)
    else:
        {"translate": translate, "queries": queries, "first_queries": first_queries}[sys.argv[1]]()
