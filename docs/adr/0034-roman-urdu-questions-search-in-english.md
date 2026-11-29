# 0034. Roman Urdu questions: the agent writes its search query in the textbook's language

- Status: Accepted
- Date: 2026-11-29
- Step: Lampus Phase 2, Step 12

## Context

Lampus's students will often ask in Roman Urdu: Urdu written in English letters, usually with the English math words kept ("10/15 jaisi fraction ko simplify kaise karte hain?"), sometimes with Urdu ones ("Daire ka raqba kaise nikalte hain?", *raqba* = area). The textbook is English, and the engine's embedding model, `bge-small-en-v1.5`, was trained on English only (topic 11: an embedding model can only place text near its meaning if it learned that language).

Asked as written, the 30 Step 11 questions in Roman Urdu found their page far less often than in English: with plain vector search, 12 of 30 against 27.

## Options measured

**The test set:**
- The 30 Step 11 questions, rewritten in Roman Urdu the way students text (`lampus/evals/questions_roman_urdu.jsonl`).
- 8 of them use Urdu math words (*kasr* = fraction, *ausat* = average, *fisad* = percent, *sood* = interest). The rest keep the English terms.
- Each question keeps its book phrase, so the expected page is the same as in English.
- The questions are synthetic, drafted with Claude, for Mishal to review.

**The options:**
1. **A multilingual embedding model**, so Roman Urdu and English land near each other. The chunks were re-embedded in memory, without changing the database, with:
   - `paraphrase-multilingual-MiniLM-L12-v2`: 384 dimensions, so it fits the current column;
   - `embeddinggemma-300m`: 768 dimensions, so it needs a schema change.
2. **Translate the question first:** one extra LLM call turns it into English, then today's search runs.
3. **The query the agent already writes.** The agent never searches the student's raw message: it calls the search tool with a short query it writes itself. Measured as the tool was, and with a hint in the tool's schema asking for the query in the documents' language.

GitHub Codespace (2 cores), `prealgebra` collection (1,065 searchable chunks), Claude Haiku 5.5 through OpenRouter for the LLM calls, 2026-11-28/29, `lampus/bench/bench_roman_urdu.py`:

| Questions whose page is in the top 5 (of 30), Roman Urdu / English | vector | keyword | hybrid | rerank (default) |
| --- | --- | --- | --- | --- |
| Raw question, `bge-small-en` (today's model) | 12 / 27 | 18 / 20 | 15 / 25 | 16 / 24 |
| Raw question, `paraphrase-multilingual-MiniLM-L12-v2` | 6 / 19 | 18 / 20 | 13 / 23 | 17 / 22 |
| Raw question, `embeddinggemma-300m` | 20 / **30** | 18 / 20 | 20 / 27 | 17 / 25 |
| Translated first (extra LLM call) | **26** / – | 25 / – | 24 / – | 25 / – |
| Agent's query, tool as it was | 22 / 25 | 19 / 21 | 22 / 25 | 21 / 27 |
| **Agent's query, with the language hint** | 23 / 26 | 19 / 22 | 22 / 25 | **24 / 27** |

| Cost | |
| --- | --- |
| Extra LLM call to translate | 1,071 ms p50 per question |
| `embeddinggemma-300m` | 19 minutes to embed the book's chunks on 2 cores (the multilingual MiniLM: 83 s); 117 ms per query against 21 ms; a 768-dimension column, so every bot re-embedded |
| Language hint | none: the agent writes the query anyway |

**What the numbers say:**

- **The product's path is the agent's query, and it already does most of the work.** Even without a hint, the agent's queries found 21 of 30 Roman Urdu questions (rerank), against 16 for the raw text. The agent translated English-term questions on its own ("Improper fraction ko mixed number mein kaise badalte hain?" → "improper fraction mixed number").
- **What it didn't translate were the Urdu words:** "Daire ka raqba", "imkaan", "fisad kasr", "saada sood formula" went into the query as written. With the hint every query is English ("area of a circle", "probability", "simple interest formula"), and the default mode goes from 21 to 24 of 30. English stays at 27.
- **The fixed questions are exactly the Urdu-word ones:** q04 (*bara aur chota ke nishan*), q19 (*daire ka raqba*) and q22 (*imkaan*).
- **A separate translation step scores a little higher with plain vector search** (26), because it keeps the whole question, not a short query. But it costs a second LLM call (about 1 s) on every question, and with the default rerank it ties the hint (25 vs 24).
- **The small multilingual model is worse** at everything, English included (vector 27 → 19). It was built for matching paraphrases across about 50 languages, not for matching a short question to a long passage, and Roman Urdu isn't one of its languages as such.
- **EmbeddingGemma is the strongest model:** 30 of 30 in English, and Roman Urdu 12 → 20 with raw questions. But the agent's English query already gets 23–24 from today's small model. Gemma would mean a schema change, re-embedding every bot, 6× slower queries on CPU, and Google's Gemma terms instead of an open-source license, to fix questions the agent already translates. Revisit it if users ever search directly without the agent.
- **Remaining misses:**
  - q26, "Fisad ko kasr mein kaise likhte hain?" ("percent as a fraction"): both the translation and the agent read *fisad* as "decimal" or "0.25". The words students use are worth collecting from the pilot.
  - q15 and q21: their Roman Urdu queries came out shorter than their English ones and missed.
- **Default search mode: rerank stays.** Step 11 found vector ahead of rerank, but on full questions, which the product never searches. On the agent's short queries rerank is best in both languages (27 and 24, against 26 and 23 for vector).

Thirty questions per language is small: a difference of 1–3 is a hint, not proof. The golden set (Phase 3) gets real student questions.

## Decision

- **The search tool takes the documents' language** (`engine/search_graph.py`). When a bot sets `knowledge.language` (`engine/bot_config.py`), the tool's `query` argument says: "written in English, the language of the documents, even when the user wrote in another language." The grader's follow-up queries are asked for in the same language.
- **Bots without it are unchanged:** same schema, same prompt. The Lampus tutor bot (Step 15) sets `language: English`.
- **No new embedding model, no translation step.** The embedding model stays `bge-small-en-v1.5`, and the default mode stays `rerank`.

5 new tests (`tests/test_lampus_language.py`): the tool's schema with and without a language, the config field, and a new search graph (with the language in its grader prompt) when a bot is rebuilt with a language.

## Alternatives considered

- **EmbeddingGemma for every bot:** best raw scores, but costs listed above, for questions the agent already translates.
- **A translation step before every search:** a second LLM call per question for no gain at the default mode.
- **Detect Roman Urdu and translate only then:** more code, and the agent already does it inside the call it makes anyway.
- **Transliterate Roman Urdu to Urdu script, then use a multilingual model:** adds a step that guesses spelling. Roman Urdu has no standard spelling (*kasr* / *kasar*, *raqba* / *rakba*).

## Consequences

- **Roman Urdu search now depends on the agent writing English queries.** A different or smaller tutor model (Phase 5's own model) must be checked with this same benchmark before it replaces the API model.
- **The tutor still answers in the student's language.** Only the search query is English. That's Step 15's prompt.
- **Urdu-script questions** (اردو) aren't measured here. The user asked for Roman Urdu first. The same benchmark takes a third question file.
