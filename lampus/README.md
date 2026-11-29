# Lampus

Lampus is a bilingual (English and Urdu / Roman Urdu) AI tutoring product for schools and private tutors, built on the bot-builder engine in [`../engine`](../engine). *Pass the light.*

The engine stays a general bot builder: agents, retrieval, guardrails, sign-in, quotas, evaluation, the API and the frontend. This folder holds what is specific to tutoring, which the builder can't make on its own:

- tutor bots per subject, grounded in a textbook with page citations
- a check that the tutor gives hints rather than answers
- homework grading, mastery tracking and the next-exercise recommender
- teacher dashboards and parent reports
- Urdu and Roman Urdu support
- each school as its own workspace

Phase 1 made the engine production-ready (Linux, Postgres, Redis, a queue, several API copies). Phase 2 builds the tutor MVP, one step at a time.

## What's here

| File | What it does |
| --- | --- |
| `textbooks/fetch.py` | Downloads the textbook: the PDF and the web pages of chapters 4–6 ([textbooks/README.md](textbooks/README.md): source and license) |
| `textbook.py` | Loads the textbook: text and math from the web pages, printed page numbers from the PDF, chunks cut by the book's structure (Step 11) |
| `ingest_textbook.py` | Puts the chunks in the vector store (`prealgebra` collection); `--fixed` builds the engine-loader version to compare against |
| `evals/questions.jsonl` | 30 student questions, each with a phrase from the book that fixes the page answering it |
| `evals/answer_seeking.jsonl` | 5 questions asking for exercise answers, to check the answer key never reaches the tutor |
| `bench/bench_retrieval.py` | How many of the 30 questions find their page in the top 5, for each loader and search mode |
| `evals/questions_roman_urdu.jsonl` | The same 30 questions in Roman Urdu, as students text them (synthetic, Step 12) |
| `bench/bench_roman_urdu.py` | The Roman Urdu questions against today's search, a translation step, two multilingual embedding models, and the query the agent writes |
| `bench/bench_tokens.py` | Real tokens per question vs the estimate (`count`), tokens and seconds per agent over 60 tutor turns (`turns`), and when an 8-turn conversation is summarised (`conversation before/after`) (Step 13) |

```bash
python -m lampus.textbooks.fetch
python -m lampus.ingest_textbook --fixed && python -m lampus.ingest_textbook
python -m lampus.bench.bench_retrieval
python -m lampus.bench.bench_roman_urdu translate && python -m lampus.bench.bench_roman_urdu queries   # LLM calls
python -m lampus.bench.bench_roman_urdu run
python -m lampus.bench.bench_tokens count && python -m lampus.bench.bench_tokens turns   # LLM calls
python -m lampus.bench.bench_tokens conversation after   # an 8-turn conversation per language
```

## Results so far

| Step | Change | Measured |
| --- | --- | --- |
| 11 | Textbook from web text and math, printed pages from the PDF, book-structured chunks ([ADR 0033](../docs/adr/0033-textbook-ingestion-printed-pages-and-structure.md)) | Questions finding their page in the top 5: 0 → 24 of 30 (default rerank), 27 with vector search; answer key in results: 5 → 0 of 5 |
| 12 | Search tool asks the agent for queries in the textbook's language ([ADR 0034](../docs/adr/0034-roman-urdu-questions-search-in-english.md)) | Roman Urdu questions finding their page in the top 5 (default rerank): 23 → 25 of 30 with texting spellings (13 if the raw question were searched); English unchanged at 27; no extra model call |
| 13 | Tokens per agent in the audit log; summaries triggered by the model's real token counts and saved by the outer graph ([ADR 0036](../docs/adr/0036-token-budgets-real-counts.md)) | Characters/4 estimate undercounted Roman Urdu by 41% (English 17%); a turn is ~9,000 tokens, the question 0.2% of it. 8-turn conversation: saved messages 32 → 8, summary calls 4 → 1 (English) and 4 → 3 (Roman Urdu) |

The product plan, build phases and how each course topic maps to a feature are in [ai-system-design-lab](https://github.com/MishallAshraf/ai-system-design-lab/blob/main/docs/lampus-product.md).
