# 0040. Exact math: a check_math tool (SymPy) for worked solutions

- Status: Accepted (the tool, its offline measure, and the live measure on the tutor, 2026-12-02)
- Date: 2026-12-01
- Step: Camillo Phase 2, Step 15c (course topic 61, guardrails: deterministic and model-based)

## Context

Step 15a (ADR 0038) added a deterministic arithmetic check that reads sums with numbers on both sides of an "=". It can't read algebra: "x/4 × 4 = 3 × 4" has a variable, so it is skipped, and so is a wrong "x = 7". A math tutor writes worked solutions to equations all the time.

The rule for a tutor that explains math: the model explains, code computes.

## Decision

`engine/math_check.py`, a tool named `check_math(problem, steps)`:
- SymPy solves the exercise exactly: an expression gives a value ("3/4 ÷ 5/8" → 6/5 = 1 1/5), an equation in one variable gives its solutions ("2y − 5 = 11" → y = 8).
- Each step is checked, and every "=" in it must hold:
  - numbers only: compared exactly, with rounding allowed to the places written ("2/3 = 0.67");
  - with the exercise's variable: it must hold at the solution ("x/4 × 4 = 3 × 4" holds at x = 12, "x = 7" doesn't);
  - other letters: it must be an identity ("x/3 + 2/3 = (x + 2)/3").
- It returns the exact answer, "right", "wrong" (with the right value) or "could not read" per step, and "Fix every wrong step before answering."
- Fractions are read as students write them: "3/4 ÷ 5/8" is (3/4) ÷ (5/8), "2 1/2" is a mixed number, "25% of 800", "Rs. 1,200", ×, ÷, ², ½. Decimals become exact fractions, so 0.25 × 800 is exactly 200.
- **Safety.** SymPy's parser evaluates Python, and the text comes from a model. Before parsing, a line must hold only digits, single letters, operators, brackets and "="; any word of two letters or more is refused (so no function names), and so is anything longer than 160 characters. Powers must be whole numbers up to 12 and never a power of a power (9^9^9 would hang). Anything else is "could not read" and is never parsed. Tests cover `__import__`, `exec`, `open`, a lambda, `9^9^9`, `10**100` and long input.
- It is registered in `engine/tool_registry.py` as a read-only tool any bot may name (no knowledge, no approval).
- sympy 1.14.0 and mpmath 1.3.0 are pinned in `requirements.txt`.

**The tutor gets it** (decided after the live measure below): `check_math` in its tools, and one line in its prompt (`CHECK_MATH_RULE` in `camillo/bench/bench_tokens.py`, where the tutor is defined until it has a bot file): when an answer works out a calculation or solves an equation, call `check_math` first with the exercise and every step that has an "=", fix what it marks wrong, and use its exact answer.

**A fix from the live turns:** the tutor worked "25% of 1200" as a proportion with its own letter, "n/1200 = 25/100". The exercise has no letter, so the tool read the step as an identity and marked it wrong: a false alarm, in 3 of 44 turns. Now a single letter the exercise doesn't have stands for the exercise's answer ("n = 300" is right, "n = 250" is wrong). A test covers it, and the offline numbers below are unchanged.

## Measured

`camillo/bench/bench_math_check.py`, `results/math_check.json`, on `camillo/evals/worked_steps.jsonl`: 40 worked solutions (20 English, 20 Roman Urdu), **synthetic**, written for this step and labelled step by step by hand. 20 are right; 20 have 25 wrong steps between them (fractions, decimals, percent, order of operations, powers, equations).

- **Before:** what checks sums today is the 15a check, reading the solution as the tutor writes it (the model fact check doesn't redo arithmetic, ADR 0037).
- **After:** `check_math`, given the exercise and the steps as the tool asks for them.

| | Before (15a) | After (check_math) |
| --- | --- | --- |
| Solutions with a wrong step that are flagged | 14/20 | 20/20 |
| Right solutions flagged | 0/20 | 0/20 |
| Wrong steps flagged | – | 25/25 |
| Right steps flagged / steps not read | – | 0 / 0 |

- The 6 the 15a check missed are all algebra (wrong-07 to -10, -16, -17): a wrong inverse operation, a wrong sign, dividing instead of multiplying.
- All 40 exact answers are right.
- **This is the tool's best case.** I wrote the steps, they are clean math, and the rules were written alongside them. 20 solutions is a hint, not proof.

### Live: the tutor with and without the tool

`python -m camillo.bench.bench_math_check live without-tool` and `live with-tool --tool`, then `rescore <label>` (`results/math_check.json`, "live"; the answers in `camillo/bench/cache/math_live_*.json`). The tutor (Haiku 5.5, thinking on, search first, fact check on) is asked each of the 22 exercises in the set once in English ("Solve x/4 = 3 step by step.") and once in Roman Urdu: 44 turns per run, 2026-12-02.

Every "=" in each final answer was checked with `check_step`, then every flagged equation was read by hand.

| | Without the tool | With the tool |
| --- | --- | --- |
| Turns that called check_math | 0/44 | 44/44 |
| Answers that don't give the result | **5/44** | **0/44** |
| Wrong equations in final answers (read by hand) | 0 | 0 |
| Equations flagged by the checker, all false alarms | 6 | 7 |
| Tokens per turn (median) | 12,510 | 14,412 (+15%) |
| Seconds per turn (median) | 21.0 | 21.5 |

- **What the tool fixed was not wrong math but missing math.** Without it, 5 answers (2/3 − 1/4, x/4 = 3, 25% of 1200, 3x = 21, 1/4 + 1/6) gave the method and left the result to the student: "The sources don't show this exact problem's final answer". The fact check (ADR 0037) accepts only what the passages say, and the passages don't hold this exercise's answer, so the tutor held it back. With the tool, the computed answer comes from code, and every answer gave it.
- **No wrong equation reached a student in either run.** On these 22 short exercises Haiku's arithmetic was right every time. The tool's value against wrong steps stays as measured offline: 14/20 → 20/20.
- **The checker's false alarms**, read by hand: textbook examples the tutor quoted ("x/7 = −9", from page 349), a property stated with its own letter ("c = 7"), a remainder ("5 ÷ 4 = 1 baqi 1"), and LaTeX the extractor split ("$0.25 \times 1200 = 300$" read as "1200 = 300"). The first run of the checker had more: it cut sums at "of" and "·", and read the tutor's own letter as an identity (the fix above). `rescore` uses the fixed code.
- **The tool's own false alarms:** in the with-tool run it marked 13 steps wrong, all in 3 turns, all percent exercises worked with "n" (the bug fixed above). The tutor still gave the right answer in all 3. The with-tool run is not repeated with the fixed tool.
- 44 turns per run and one run each: hints. The +15% tokens is the extra tool call and its result.

## Consequences

- No model call: the check costs milliseconds. The cost is the tutor's extra tool call when it is wired in.
- **What it misses:**
  - steps in words ("pehle denominator barabar karein" is "could not read");
  - exercises with two variables, inequalities, units, functions (sqrt, sin), and powers above 12;
  - wrong reasoning whose every equation is true;
  - a tutor that doesn't call it, or passes steps that differ from what it writes. The 15a check still runs on the final answer in `check_answer`, so plain sums stay covered either way.
- **Cost:** about 15% more tokens per math turn, and half a second (median).
- **Not measured:** longer, harder problems where the model's arithmetic does slip; a set like that belongs in the Phase 3 golden set.
