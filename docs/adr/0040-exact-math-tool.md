# 0040. Exact math: a check_math tool (SymPy) for worked solutions

- Status: Accepted (the tool and its offline measure); wiring it into the tutor waits for a live measurement
- Date: 2026-12-01
- Step: Lampus Phase 2, Step 15c (course topic 61, guardrails: deterministic and model-based)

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

**Not yet decided:** adding it to the tutor's tools and prompt. That changes every math turn (an extra tool call, more tokens and seconds), so it should be measured on live turns first. That needs OpenRouter credit.

## Measured

`lampus/bench/bench_math_check.py`, `results/math_check.json`, on `lampus/evals/worked_steps.jsonl`: 40 worked solutions (20 English, 20 Roman Urdu), **synthetic**, written for this step and labelled step by step by hand. 20 are right; 20 have 25 wrong steps between them (fractions, decimals, percent, order of operations, powers, equations).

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
- **This is the tool's best case.** I wrote the steps, they are clean math, and the rules were written alongside them. Real tutor steps mix words and math; how many get "could not read", and whether the tutor calls the tool and fixes what it marks, are the live measurement still to do. 20 solutions is a hint, not proof.

## Consequences

- No model call: the check costs milliseconds. The cost is the tutor's extra tool call when it is wired in.
- **What it misses:**
  - steps in words ("pehle denominator barabar karein" is "could not read");
  - exercises with two variables, inequalities, units, functions (sqrt, sin), and powers above 12;
  - wrong reasoning whose every equation is true;
  - a tutor that doesn't call it, or passes steps that differ from what it writes. The 15a check still runs on the final answer in `check_answer`, so plain sums stay covered either way.
- **Next:** with credit, add `check_math` to the tutor and measure, on live math turns, wrong steps reaching the student, calls made, and seconds per turn.
