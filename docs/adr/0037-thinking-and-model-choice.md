# 0037. Thinking and model choice: measured on real outputs, not planted errors

- Status: Accepted (Steps 14a, 14b and 14c done)
- Date: 2026-11-30
- Step: Camillo Phase 2, Step 14 (course topics 14, 15 and 40)

## Context

Claude Haiku 5.5 reasons before it answers unless told not to. Step 13 found this was most of the fact check's output: a 15-token verdict came with a median of 421–509 output tokens per turn (ADR 0036). The fact check is about 22% of a tutor turn's tokens and about 3.5 s of its 12–13 s. Step 14 asks where thinking is worth it (topic 14) and which model each job needs (topic 15).

`get_llm(reasoning=...)` now passes OpenRouter's reasoning setting, and `without_thinking(llm)` makes a copy with reasoning off.

## 14a: the fact check

**Planted errors** (`camillo/bench/bench_fact_check.py build` and `run`; `camillo/evals/fact_check_set.jsonl`, synthetic):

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

**Real first drafts** (`bench_fact_check drafts`; `camillo/evals/fact_check_drafts.jsonl`):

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

**Measured** (`camillo/bench/bench_thinking.py`, `results/thinking.json`):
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

## 14c: a cheaper model for a job?

**Candidates.** Prices are OpenRouter's, in USD per million tokens, fetched 2026-11-30 (`bench_models prices`, `results/model_prices.json`):

| Model | Input | Output |
| --- | --- | --- |
| Claude Haiku 5.5 (today) | 0.10 | 0.50 |
| openai/gpt-5-nano | 0.05 | 0.40 |
| z-ai/glm-5.3-flash | 0.0356 | 0.0815 |

**How it was run.**
- Each candidate ran with no fallback, so a failure counts as its own. Every reply records the model that answered, and every reply came from the model asked.
- `engine/step9_agent.build_graph(..., agent_llm=...)` puts only the tutor on a candidate. The input check, search grader and fact check stay on Haiku.
- Both jobs ran at the same time on the Codespace (`camillo/bench/bench_models.py`, `results/models.json`).

**The fact check** (the 60 real first drafts from 14a, Sonnet 5.5's labels, twice each):

| Model | Failed drafts Sonnet failed | Failed drafts Sonnet passed | Replies cut off at the 2,000-token limit | Output tokens, median | Seconds, median | USD per 1,000 checks |
| --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 | 27/30 | 10/90 | 0/120 | 466.5 | 3.6 | 0.42 |
| gpt-5-nano | 25/30 | 57/90 | 80/120 | 1,984 | 33.9 | 0.76 |
| glm-5.3-flash | 22/30 | 8/90 | 11/120 | 987.5 | 4.6 | 0.11 |

- A cut-off reply has no verdict. The engine treats it as a failed check and asks for a revision.
- gpt-5-nano reasoned until it hit the reply limit on two checks in three. Per check it was slower and dearer than Haiku.
- GLM is the cheapest, but it missed 8 of 30 where Haiku missed 3.
- Haiku's own result moved since 14a (29/30, 8/90 then; 27/30, 10/90 now), so two or three either way is run-to-run noise.

**The tutor** (the same 60 questions; only the tutor on the candidate; Sonnet 5.5 judged each final answer with the 14b questions):

| Tutor model | Answers with claims backed and math right (of 30), English / Roman Urdu | Tokens per turn, median | Seconds per turn, median | Turns with a revision | USD per 1,000 turns: whole turn (tutor only) |
| --- | --- | --- | --- | --- | --- |
| Haiku 5.5 | 28 / 30 | 8,896 / 9,170.5 | 12.2 / 13.35 | 9 / 11 | 1.46 / 1.64 (0.65 / 0.77) |
| glm-5.3-flash | 27 / 30 | 6,766 / 7,627 | 11.6 / 12.95 | 7 / 10 | 0.96 / 1.12 (0.11 / 0.14) |
| gpt-5-nano | 22 / 26 (first judge pass, not saved) | 8,504 / 9,372 | 32.8 / 32.4 | 15 / 13 | 1.81 / 1.87 (1.07 / 1.07) |

- **GLM as the tutor:** one answer fewer fully right in English, the same in Roman Urdu. With 30 answers that's noise. Haiku's own score moved by one between two judge passes on the same answers (29/29 in the first pass, which crashed; 28/30 in the saved one).
- **What GLM saves:** about a third of each turn's cost, 0.96 against 1.46 USD per 1,000 English turns. Tokens per turn are 15–24% lower. The rest of the cost is the checks, which stay on Haiku.
- **GLM's one real math error:** a discount example says 800 − 200 = 700. The fact check passed it, because the formula was in the passages; the arithmetic wasn't checked. This is the same gap as 14a's planted slips.
- **gpt-5-nano as the tutor:** slower (32–33 s a turn), dearer and worse. Its tutor reviews came from a first judge pass that stopped (out of OpenRouter credit) before saving, so those two numbers are from that run's printed output only.

**Decision for 14c:**
- The fact check stays on Haiku. Neither candidate caught as much, and gpt-5-nano often gave no verdict.
- gpt-5-nano is out for both jobs.
- GLM 5.3 Flash is a real candidate for the tutor: about a third cheaper per turn, with no measured loss on 60 questions. It doesn't become the default yet:
  1. 60 questions can't show a small loss in quality.
  2. A cheaper tutor makes the missing arithmetic check matter more.
  3. Before student messages go to another provider, that provider's data terms need reading for a product used by children.
- A per-bot tutor model can follow once those are done.

## Still to decide

- The input check and search grader are yes/no jobs like the fact check. Their thinking can be measured the same way, on real labelled inputs.
- gpt-5-nano's tutor answers need a saved judge pass (about 0.35 USD of Sonnet calls) to replace the printed-only numbers.
- Arithmetic slips in worked examples (14a's planted ones, and GLM's 800 − 200 = 700) are caught by neither fact-check setting. A deterministic check belongs with the guardrails topics.
