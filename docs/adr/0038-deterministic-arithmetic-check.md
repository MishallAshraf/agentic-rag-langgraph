# 0038. A deterministic arithmetic check before the model fact check

- Status: Accepted
- Date: 2026-11-30
- Step: Camillo Phase 2, Step 15a (course topic 61, guardrails: deterministic and model-based)

## Context

Step 14 (ADR 0037) found a gap no setting of the model fact check closed:
- It compares an answer's claims with the passages, but doesn't redo the sums in it.
- Both planted arithmetic slips in the 14a set passed it, with thinking on, capped and off: "3 + 1 = 5" and "7 mein 1 add karein, jo 9 banta hai".
- In 14c a real answer with the tutor on glm-5.3-flash told a student "800 − 200 = 700". The fact check passed it, because the formula was in the passages.

A math tutor that gets a subtraction wrong does more harm than one that cites the wrong page. Arithmetic needs no model: a sum can be computed exactly. That makes it the place for a deterministic guard.

## Decision

`engine/arithmetic.py`, `find_slips(text)`:
- It finds sums written with numbers, + − × · ÷ /, powers, percent signs and brackets on both sides of an "=". It computes both sides exactly, with fractions, and reports the ones that differ.
- It is strict about what it reads, so it doesn't fail a correct answer. It skips a side with:
  - a variable or a word attached ("x/4 × 4", "100π");
  - two numbers with no operator between them, as in a mixed number ("4 1/8");
  - a quotient with a remainder ("33 ÷ 8 = 4 remainder 1");
  - a number after "of", "and" or "aur" ("LCD of 5 and 8 = 40");
  - a unit change ("0.04 = 4 cents");
  - two bare numbers ("LCM 2 = 8").
- It reads rounded results to the places written ("2/3 = 0.67"). A percent may be hundredths ("35% = 7/20") or a label ("0.385 × 100 = 38.5%"). Simple fractions are units ("3/4 ÷ 5/8"), and a spaced slash is a fraction bar ("1×2 / 2×2").
- Sums written in words are not seen.

In the Step 7 graph (`check_answer`):
- The arithmetic check runs first. A slip sends the draft back with the sum and its right value, as a failed fact check does. The draft is removed, so the student never sees it, and no model call is made.
- With no slip, the model fact check runs as before.
- An answer that searched nothing is now checked too when it has a slip.
- It runs for bots with `verify_answers`, within the same one-revision budget.

## Measured

`camillo/bench/bench_arithmetic.py`, `results/arithmetic.json`.

**Before.** Today's engine caught 0 of the 3 known slips: the two planted ones (all fact-check settings in 14a, `results/fact_check.json`) and GLM's "800 − 200 = 700" (passed in 14c).

**After, on answers already written** (no model calls):

| Set | Flagged |
| --- | --- |
| 14a planted set: 17 clean answers | 0/17 |
| 14a planted set: 6 with a changed number | 1/6: "3 + 1 = 5", the one changed number inside a sum |
| 14a planted set: 11 with a wrong claim or page | 0/11 (not its job) |
| 412 saved real answers (Steps 14a–c), 335 with an "=" | 1: GLM's "800 − 200 = 700", the only answer Sonnet 5.5 judged math-wrong among the 120 it judged in 14c |

- **Caught: 2 of the 3 known slips.** The third is in words ("jo 9 banta hai") and can't be read by a parser.
- **The rules were written while reading these answers.** The first version flagged 21 of the 412, and 20 were false alarms of five kinds:
  - remainders;
  - "of"/"and";
  - a dropped minus sign (a bug);
  - fraction-over-fraction notation;
  - unit changes.

  Each fix has a test. On these answers, the result can't show how it does on new ones.

**After, on new answers** (`bench_arithmetic live`: 60 new tutor turns, English and Roman Urdu, through the guarded graph with the check on; the checks on Haiku 5.5):

| Run | Tutor | Drafts sent back for arithmetic | Real slips among them | Final answers with a slip found |
| --- | --- | --- | --- | --- |
| 1 | Haiku 5.5 | 0/60 | – | 0 |
| 1 | glm-5.3-flash | 2/60 | 0 (both false alarms) | 0 |
| 2 (after the fixes below) | glm-5.3-flash | 1/60 | 1 | 0 |

- Run 1's two false alarms:
  1. **"½" and "⅓":** the parser didn't read fraction characters, and took the piece "+ 3/6" as a whole side.
  2. **"2 = 8":** two bare numbers; the draft wasn't saved.
- Fixed by reading fraction characters, never taking a side that starts with "+", and checking only pairs where one side has an operation. The bench now saves every flagged draft.
- Run 2's flag was a real slip: "Sale price = 1,200 − 300 = Rs. 600... no, Rs. 900". The draft corrected itself in the same line, but the student would have seen the wrong sum. Sent back, the answer came again clean.
- On new answers: 3 drafts flagged in 180 turns. 1 was a real slip; 2 were false alarms, both fixed. A few dozen flags would be needed to put a rate on either; this is a hint.
- A false alarm costs one extra tutor call and a slower turn; the student still gets an answer.

## Consequences

- **The cost is nothing measurable:** no model call. A slip found saves the fact check's model call for that draft.
- **What it misses:**
  - sums in words, in either language;
  - slips inside a mixed number;
  - wrong reasoning with right arithmetic;
  - a slip in the revised answer, because the revision budget is one and the second answer isn't checked again. (The same is true for the model check today.)
- **Slips are rare on these 60 questions.** Haiku made none in 412 saved answers and 60 new ones; GLM made one in its 60 saved answers. The check is a guard for the rare case, cheap enough to run on every answer. It matters more if a cheaper tutor model is adopted (ADR 0037).
- **More cases to come:** the Camillo guard test set (Phase 3) should get arithmetic cases, including Roman Urdu number words.
