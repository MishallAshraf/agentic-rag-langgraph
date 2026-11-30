# 0037. Thinking and model choice: measured on real outputs, not planted errors

- Status: Proposed (Steps 14a and 14b done; 14c to come)
- Date: 2026-11-30
- Step: Lampus Phase 2, Step 14 (course topics 14, 15 and 40)

## Context

Claude Haiku 5.5 reasons before it answers unless told not to. Step 13 found this was most of the fact check's output: a 15-token verdict came with a median of 421–509 output tokens per turn (ADR 0036). The fact check is about 22% of a tutor turn's tokens and about 3.5 s of its 12–13 s. Step 14 asks where thinking is worth it (topic 14) and which model each job needs (topic 15).

`get_llm(reasoning=...)` now passes OpenRouter's reasoning setting, and `without_thinking(llm)` makes a copy with reasoning off.

## 14a: the fact check

**Planted errors** (`lampus/bench/bench_fact_check.py build` and `run`; `lampus/evals/fact_check_set.jsonl`, synthetic):

- The set: 20 tutor answers, 10 English and 10 Roman Urdu. Sonnet 5.5 judged 17 of them clean. Each clean answer got a copy with exactly one planted error, rotating three kinds: a changed number, an unsupported claim, a wrong page.
- The 3 answers Sonnet judged unclean were dropped. They were final answers that had already passed the fact check.
- The engine's checker ran on the 34 items, twice each:

| Setting | Planted errors caught | Clean answers failed | Output tokens, median | Seconds, median |
| --- | --- | --- | --- | --- |
| Thinking (default) | 30/34 | 2/34 | 373.5 | 2.92 |
| Reasoning capped at 200 tokens | 31/34 | 1/34 | 383 (cap not honoured: median reasoning 275) | 3.53 |
| No thinking | 31/34 | 2/34 | 15 | 1.79 |

- Every setting missed the same two errors, both arithmetic slips inside a worked example ("3 + 1 = 5", "7 mein 1 add karein, jo 9 banta hai").
- The checker compares claims with the passages. It doesn't do arithmetic, and thinking didn't change that.

**Whole turns with no thinking** (`bench_tokens turns fact-check-no-thinking`, the same 60 questions as Step 13):

| | English | Roman Urdu |
| --- | --- | --- |
| Tokens per turn (median) | 9,021 → 8,184 | 8,950 → 8,009 |
| Seconds per turn (median) | 12.2 → 9.9 | 13.3 → 11.65 |
| Turns where a failed check made the tutor answer again | 11 → 7 | 14 → 4 |

The checker without thinking failed far fewer real answers, 25 → 11 in 60 turns. That gap didn't show on the planted set.

**Real first drafts** (`bench_fact_check drafts`; `lampus/evals/fact_check_drafts.jsonl`):

- What the checker was shown on its first check in each of the 60 turns, labelled by Sonnet 5.5. Sonnet failed 15 of the 60 (English 7, Roman Urdu 8).
- Both settings ran twice on every draft:

| Setting | Failed drafts that Sonnet failed | Failed drafts that Sonnet passed |
| --- | --- | --- |
| Thinking (default) | 29/30 (English 14/14, Roman Urdu 15/16) | 8/90 |
| No thinking | 20/30 (English 7/14, Roman Urdu 13/16) | 13/90 |

- Real drafts go wrong in subtler ways than planted errors:
  - a worked example the passages don't contain;
  - a rule from the model's own knowledge, such as dividing by multiplying by the reciprocal;
  - a citation to a page that only half-says the claim.
- Without thinking, the checker missed a third of these. Sonnet is the reference here, not the truth: what is measured is agreement with it.

**Decision for 14a:** the fact check keeps thinking. The 2–2.5 s it costs per turn buys most of what it catches.

**Lessons:**
- Planted errors made the cheap setting look free. Choose settings on real outputs.
- Capping reasoning at 200 tokens through OpenRouter didn't reduce it.
- About a quarter of first drafts (15 of 60) have a claim Sonnet can't find in the passages. The checker and one revision are doing real work.

## 14b: the tutor thinks only on hard questions?

The pieces:
- A bot setting `thinking: always | hard_only | never`. The default is `always`, the model's own behaviour.
- With `hard_only`, a small check without thinking of its own (`engine/difficulty.py`, the `Difficulty` schema: easy or hard) runs at the same time as the input check, so it adds no waiting. The tutor answers without reasoning when the check says easy.
- The input check itself is unchanged, so its safety decisions can't shift.
- `NodeUsage` now records reasoning tokens per node.

**Measured** (`lampus/bench/bench_thinking.py`, `results/thinking.json`):
- The same 60 questions, one turn each, for every setting.
- The three settings ran at the same time on the Codespace's 2 CPUs. Their seconds compare with each other, not with a single run.
- Sonnet 5.5 judged every final answer: are its claims in the passages, and is its math right?

| | Always | Hard only | Never |
| --- | --- | --- | --- |
| Questions the check called easy | – | 56 of 60 (28 per language) | – |
| Tutor reasoning tokens over 30 turns, English / Roman Urdu | 5,399 / 6,179 | 110 / 212 | 0 / 0 |
| Tutor output tokens over 30 turns | 19,861 / 23,986 | 16,301 / 18,258 | 17,184 / 19,702 |
| Tutor seconds over 30 turns | 154.3 / 190.4 | 145.2 / 159.4 | 154.9 / 174.0 |
| Tokens per turn, median | 8,896.5 / 8,823.5 | 9,310 / 9,046.5 | 8,793 / 8,907 |
| Seconds per turn, median | 12.7 / 14.15 | 13.05 / 12.95 | 12.85 / 13.8 |
| Answers with claims backed and math right (of 30) | 30 / 27 | 30 / 29 | 27 / 27 |

What this shows:

- **The tutor's thinking is small:** about 180–210 reasoning tokens per turn, roughly 2% of a turn. The fact check thinks about twice as much per turn (ADR 0036).
- **Skipping it saves no measurable time or tokens.** The medians move both ways by more than the reasoning saved. `hard_only` adds a check call on every turn, and its English median was 413 tokens higher than `always`, though medians this noisy can't isolate the check's cost.
- **Quality differences are 0–3 answers of 30.** With this few answers that's a hint, not a result. `never` had the fewest fully right answers in English (27 against 30).
- **Most of this set is easy.** It's mostly "how do I…" and "what is…" questions; the check called only 4 of 60 hard. A set of word problems might change the picture.

**Decision for 14b:** the tutor keeps thinking on every turn (`always`, the default). `hard_only` stays as a tested bot setting, because a bot whose questions are harder or whose answers are longer may save more. Turn it on only after measuring that bot's real answers the same way.

## Still to decide

- **14c:** whether a cheaper model can do any of the jobs, measured on real outputs with a reference judge.
- The input check and search grader are yes/no jobs like the fact check. Their thinking can be measured the same way, on real labelled inputs.
- Arithmetic slips in worked examples are caught by neither fact-check setting. A deterministic check belongs with the guardrails topics.
