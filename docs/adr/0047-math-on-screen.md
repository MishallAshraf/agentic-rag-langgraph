# 0047. Math on screen: LaTeX, italics and code blocks rendered, with no math library

- Status: Accepted (built, tested and measured)
- Date: 2026-12-02
- Step: Camillo Phase 2, "Math on screen"

## Context

The chat renders the model's text itself, never as HTML (Step 12): paragraphs, headings, lists, `code` and **bold**. Tutor answers sometimes also write:
- math in LaTeX: `$\frac{n}{1200} = \frac{25}{100}$`, `$a \neq 0$`, sometimes `$$ … $$`;
- italics: `*a*/1`;
- a column sum in a ``` block.

The chat showed all of these as raw symbols.

## Decision

- **The renderer moved to `frontend/src/markdown.tsx`**, so it can be measured and tested on its own. It now handles:
  - math in `$…$`, `$$…$$`, `\(…\)` and `\[…\]`;
  - `*italics*`;
  - ``` blocks, shown as preformatted text so a column sum stays aligned.
- **Math without a library.** A small converter turns the LaTeX a prealgebra tutor writes into React elements:
  - `\frac` becomes a stacked fraction (CSS in `index.css`);
  - `\times \div \cdot \neq \le \ge \pm \approx` become their characters;
  - `^` and `_` become superscript and subscript;
  - `\sqrt` gets a root sign;
  - `\text` stays plain text;
  - an unknown command shows its name, never a backslash.

  KaTeX or MathJax would cover all of LaTeX, but each is a new dependency to download and ship. The tutor's math is small, so I stayed without one. Revisit if answers need more.
- **Still never HTML**, so neither a model nor a quoted document can inject markup.
- **Money stays text.** A `$` pair is math only if it holds a LaTeX command, or opens and closes on non-space characters and isn't followed by a digit. "A $80 bill" is shown as written.

## Measured

`node frontend/scripts/raw_symbols.mjs <answers.json>` renders each saved tutor answer with the chat's own component, through Vite's server-side loader. It then searches the visible text for raw symbols: `**`, `*x*`, a backtick, math `$…$`, a backslash command, a `#` heading or a table rule.

| Saved tutor answers | Before | After |
| --- | --- | --- |
| **Step 15c runs** (`math_live_with-tool.json`, `math_live_without-tool.json`; the plan's set) | **3/88** | **0/88** |
| Later runs (`hints_*.json`, `profile_live_*.json`) | 13/280 | 0/280 |

- **Before:** LaTeX fractions (8 answers with math `$`, 7 with a backslash command), `*a*` italics (5), and ``` fences (2).
- **First count, adjusted:** it read every `$` as raw and counted 5/88 and 15/280. Some were money ("a $80 bill"), which is correct text. The rule was narrowed to math pairs and *before* was measured again with it. The table uses the narrowed rule on both sides.
- **One more fix:** the first version of the new renderer left `$\frac{5}{6} - $` raw, because of the space before the closing `$`. A pair holding a LaTeX command now counts as math whatever the spacing.

**Tested:**
- `npm run check:math` on `frontend/scripts/fixtures/tutor_answers.json`: 5 real saved answers (display math, a spaced pair, italics, a ``` column sum, money). It fails if any shows a raw symbol, if a `\frac` is not stacked, if a ``` block is not preformatted, or if money is lost. These are answers the old renderer showed raw.
- A new `frontend` job in CI runs the type check, the lint and this check.

## Consequences

- **Not seen in a browser yet.** Measured on rendered markup. The browser run-through (2026-12-02) asked a question whose answer had no LaTeX. How a stacked fraction looks on a phone is unchecked.
- **Only prealgebra LaTeX is covered.** Matrices or aligned equations would show their command names, not backslashes. Then it's time for KaTeX.
