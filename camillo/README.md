# Camillo

Camillo is a bilingual (English and Urdu / Roman Urdu) AI tutoring product for schools and private tutors, built on the bot-builder engine in [`../engine`](../engine). *Pass the light.*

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
| `bench/bench_roman_urdu.py` | The Roman Urdu questions against today's search, a translation step, two multilingual embedding models, the query the agent writes, and the query code writes when the tutor searches first (`first_queries`, Step 15) |
| `bench/bench_tokens.py` | Real tokens per question vs the estimate (`count`), tokens and seconds per agent over 60 tutor turns (`turns`), and when an 8-turn conversation is summarised (`conversation before/after`) (Step 13), with `--budget N` for the context builder's budget and pages found per turn (Step 15d) and `--trim` for trimmed old passages (Step 15e); `--agent-searches` for the agent deciding to search (Step 15) |
| `evals/fact_check_set.jsonl`, `evals/fact_check_drafts.jsonl` | 34 tutor answers with one planted error or none, and the 60 real first drafts the fact check saw, each labelled by Sonnet 5.5 (Step 14) |
| `bench/bench_fact_check.py` | The fact check with thinking on, capped and off, on planted errors (`run`) and on real drafts (`drafts`) (Step 14a) |
| `bench/bench_thinking.py` | 60 tutor turns with `thinking: always / hard_only / never`, every answer judged by Sonnet 5.5 (Step 14b) |
| `bench/bench_models.py` | Cheaper models for the fact check (`check`) and the tutor (`turns`), with prices and Sonnet 5.5 as judge (Step 14c) |
| `bench/bench_arithmetic.py` | The arithmetic check on the 14a planted set and 412 saved answers, and on new tutor turns with the check on (`live`) (Step 15a) |
| `bench/bench_math_check.py` | check_math on 40 worked solutions (synthetic, labelled by hand), against the Step 15a check; `live` runs the tutor on the 22 exercises with and without the tool, `rescore` re-checks saved answers (Step 15c) |
| `bench/bench_profile.py` | First turns in the student's preferred language, with no profile, a Roman Urdu one and an English one; `detector` checks the word-count language reader on saved answers (Step 15f) |
| `bench/bench_hints.py` | Answers given away on 40 synthetic messages (24 should get a hint, 16 may get a full reply), with the tutor before Step 16, with the prompt rule, and with the rule and the output check, read by Sonnet 5.5 (`live`, `judge`); `replay` runs the output check alone on saved replies (Step 16) |
| `bench/bench_stream.py` | What reaches a student's screen and when: 40 tutor turns streamed by the API's own `stream_turn`, every event timed, then passed through `for_students`; first visible text, draft or step events, and text shown that the checks later replaced (Step 16) |

```bash
python -m camillo.textbooks.fetch
python -m camillo.ingest_textbook --fixed && python -m camillo.ingest_textbook
python -m camillo.bench.bench_retrieval
python -m camillo.bench.bench_roman_urdu translate && python -m camillo.bench.bench_roman_urdu queries   # LLM calls
python -m camillo.bench.bench_roman_urdu run
python -m camillo.bench.bench_tokens count && python -m camillo.bench.bench_tokens turns   # LLM calls
python -m camillo.bench.bench_tokens conversation after   # an 8-turn conversation per language
python -m camillo.bench.bench_fact_check drafts   # LLM calls, Sonnet 5.5 as reference
python -m camillo.bench.bench_thinking turns always && python -m camillo.bench.bench_thinking judge
python -m camillo.bench.bench_models prices && python -m camillo.bench.bench_models check glm-5.3-flash
python -m camillo.bench.bench_models turns glm-5.3-flash && python -m camillo.bench.bench_models judge glm-5.3-flash
python -m camillo.bench.bench_arithmetic && python -m camillo.bench.bench_arithmetic live glm-5.3-flash
python -m camillo.bench.bench_math_check
```

## Results so far

| Step | Change | Measured |
| --- | --- | --- |
| 11 | Textbook from web text and math, printed pages from the PDF, book-structured chunks ([ADR 0033](../docs/adr/0033-textbook-ingestion-printed-pages-and-structure.md)) | Questions finding their page in the top 5: 0 → 24 of 30 (default rerank), 27 with vector search; answer key in results: 5 → 0 of 5 |
| 12 | Search tool asks the agent for queries in the textbook's language ([ADR 0034](../docs/adr/0034-roman-urdu-questions-search-in-english.md)) | Roman Urdu questions finding their page in the top 5 (default rerank): 23 → 25 of 30 with texting spellings (13 if the raw question were searched); English unchanged at 27; no extra model call |
| 13 | Tokens per agent in the audit log; summaries triggered by the model's real token counts and saved by the outer graph ([ADR 0036](../docs/adr/0036-token-budgets-real-counts.md)) | Characters/4 estimate undercounted Roman Urdu by 41% (English 17%); a turn is ~9,000 tokens, the question 0.2% of it. 8-turn conversation: saved messages 32 → 8, summary calls 4 → 1 (English) and 4 → 3 (Roman Urdu) |
| 14 | Thinking and model per job, chosen on real answers judged by Sonnet 5.5 ([ADR 0037](../docs/adr/0037-thinking-and-model-choice.md)) | Fact check without thinking caught 20 of 30 real problems against 29 with it, so it keeps thinking; the tutor's thinking is ~2% of a turn, so it stays on; glm-5.3-flash as tutor: a turn ~34% cheaper (0.96 vs 1.46 USD per 1,000 English turns), fully right answers 27 vs 28 (English) and 30 vs 30 (Roman Urdu) of 30, not yet adopted |
| 15a | A deterministic arithmetic check before the model fact check: wrong sums send the draft back, with no model call ([ADR 0038](../docs/adr/0038-deterministic-arithmetic-check.md)) | Known slips caught: 0 → 2 of 3 (the third is in words); saved real answers flagged: 1 of 412, a real slip; new turns: 3 drafts flagged in 180, 1 real slip and 2 false alarms (fixed) |
| 15 | Search as a workflow step: code writes the query and searches before the tutor's first call ([ADR 0039](../docs/adr/0039-search-as-a-workflow-step.md)) | Agent calls per 30 turns 72 → 40 (English), 73 → 38 (Roman Urdu); agent and query-writer tokens −11% / −21%; turns finding the answering page 23 → 24 in each language; seconds per turn not lower (15.4 → 17.25, 14.8 → 15.15, runs shared 2 CPUs) |
| 15c | Exact math: a `check_math` tool (SymPy) that solves the exercise and checks each worked step ([ADR 0040](../docs/adr/0040-exact-math-tool.md)); given to the tutor | Synthetic set of 40: wrong solutions flagged 14/20 → 20/20, wrong steps 25/25, right solutions flagged 0/20 → 0/20. Live, 44 tutor turns each: answers that don't give the result 5/44 → 0/44, wrong equations 0 → 0 (read by hand), tokens per turn +15% |
| 15d | A context builder: the agent's prompt built in one place and fitted to a token budget, most useful first ([ADR 0041](../docs/adr/0041-context-builder.md)); set when the tutor's bot file is written | 8-turn conversation, Haiku 5.5, budget 3,000: agent prompt on turns 5–8 18,978 → 10,000 (English) and 18,487 → 9,829 (Roman Urdu); all tokens −3% and −22%; pages found 6/8 → 6/8 and 5/8 → 6/8 (one run each: hints) |
| 15e | Trim old passages: earlier turns' search results keep only their headings in the agent's prompt ([ADR 0042](../docs/adr/0042-trim-old-passages.md)); to be on in the tutor's bot file | Same conversation, trimmed: largest agent prompt 6,469 → 4,969 (English) and 6,575 → 5,339 (Roman Urdu); summaries 2 → 0 and 3 → 1; all tokens −8% and −20%; pages found unchanged (one run each: hints) |
| 15f | A minimal learner profile: grade and preferred language in Postgres, set by an admin or teacher (`manage_users profile`), never by the model; the API passes it into the context builder each turn ([ADR 0043](../docs/adr/0043-minimal-learner-profile.md)) | 20 synthetic first messages, Haiku 5.5: the 16 that show no language answered in Roman Urdu 0/16 → 16/16 with a Roman Urdu profile, 0/16 with an English one; the student's own language wins: Roman Urdu messages get Roman Urdu with an English profile, 0/4 → 4/4 after the rule change (20 messages per arm: hints) |
| 16a | Hints, not answers: a prompt rule, and an output check on every final reply that finds the exercise's answer (code, or a model when code can't read the exercise) and has the reply rewritten as a hint ([ADR 0044](../docs/adr/0044-hints-not-answers.md)) | 40 synthetic first messages, Haiku 5.5, read by Sonnet 5.5: answers given away 24/24 → 0/24 with the rule, 0/24 with the rule and the check; the check alone on the before replies caught 24/24, with 0/16 false alarms and 0/24 rewrites still giving the answer away (one run each: hints) |
| 16b | Nothing unchecked on screen: a student's stream carries only contentless progress and the final, checked answer (no draft tokens, no steps; deny by default); admins still see everything ([ADR 0045](../docs/adr/0045-nothing-unchecked-on-screen.md)) | 40 synthetic first turns, Haiku 5.5: draft or step events reaching a student 4,202 → 0; turns where text on screen was later replaced 23/40 → 0/40; the cost: first visible text 15.3 s → 25.7 s (median, one run) |
| Tutor bot file | The tutor as `bots/camillo_tutor.yaml`, every setting from the ADR that measured it, trimming on and a 6,000-token budget; a test keeps the file and the benchmarks' stand-in the same and finds the tutor in the app's bot list ([ADR 0046](../docs/adr/0046-tutor-bot-file.md)) | 8-turn conversation per language, Haiku 5.5: largest agent prompt 5,658 / 5,478 (under the budget), pages found 6/8 and 5/8; tokens per turn about 70% above the trimmed stand-in run, cause not yet split (one run: a hint) |
| Math on screen | The chat renders the tutor's math (stacked fractions, ×, ÷, powers), italics and column sums, with no math library and never as HTML; `npm run check:math` in CI ([ADR 0047](../docs/adr/0047-math-on-screen.md)) | saved tutor answers shown with raw symbols: 3/88 → 0/88 (Step 15c runs), 13/280 → 0/280 (later runs) |
| Student accounts | `manage_users add-student <name> --grade 6 --language roman_urdu`: a member account, the learner profile and the tutor in one audited step ([ADR 0048](../docs/adr/0048-student-accounts.md)) | not a number: a test signs in as a new Roman Urdu student and finds the profile in their first turn; seen once in a browser |

The product plan, build phases and how each course topic maps to a feature are in [ai-system-design-lab](https://github.com/MishallAshraf/ai-system-design-lab/blob/main/docs/camillo-product.md).
