"""check_math: code computes, the model explains (Camillo Phase 2, Step 15c; course topic 61).

A tool the tutor calls with an exercise and the steps of its worked solution. SymPy solves the
exercise and checks every step exactly, and the tool returns the answer and a verdict per step.
The tutor then fixes any step marked wrong before the student sees it.

Step 15a's arithmetic check (engine/tutoring/arithmetic.py) runs on every answer, but it only reads sums
with numbers on both sides. This tool also checks algebra: "x/4 × 4 = 3 × 4" and "x = 12" are
checked against the solution of "x/4 = 3", and "x/3 + 2/3 = (x + 2)/3" is checked as an identity.

Safety: SymPy's parser evaluates Python, and the text comes from a model. Only digits, single
letters as variables, operators, brackets and "=" are let through; anything else is reported as
"could not read" and never parsed. Powers are capped, and so is the length.
"""

import re
from fractions import Fraction
from math import gcd

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

MAX_CHARS = 160
MAX_POWER = 12
_SAFE = re.compile(r"^[0-9a-z+\-*/^().=\s]*$")
_REPLACE = [
    ("−", "-"), ("–", "-"), ("×", "*"), ("·", "*"), ("⋅", "*"), ("÷", "/"), ("²", "^2"), ("³", "^3"),
    ("½", " (1/2)"), ("⅓", " (1/3)"), ("⅔", " (2/3)"), ("¼", " (1/4)"), ("¾", " (3/4)"),
    ("⅕", " (1/5)"), ("⅛", " (1/8)"), ("⅜", " (3/8)"), ("⅝", " (5/8)"), ("⅞", " (7/8)"),
]
_LABEL = re.compile(r"^\s*(?:[-*•]\s+)?(?:\d+[.)]\s+)?(?:(?:step\s*\d+|qadam\s*\d+|[a-z ]{1,30})\s*:\s*)?",
                    re.IGNORECASE)
_MIXED = re.compile(r"(?<![\d./])(\d+)\s+(\d+)/(\d+)(?![\d.])")  # "3 5/6" -> (3 + 5/6)
_FRACTION = re.compile(r"(?<![\d.)/a-z])(\d+(?:\.\d+)?/\d+(?:\.\d+)?)(?![\d.(/^a-z])")
_PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*%")
_DECIMALS = re.compile(r"\d+\.(\d+)")


def _normalise(text: str) -> str | None:
    """The math in a line, ready for SymPy, or None if it holds anything else."""
    text = re.sub(r"(?<=[\d)a-z])\s*\*\*\s*(?=[\d(a-z])", "^", text)  # Python power: 10**100
    text = text.replace("**", "")  # what is left is Markdown bold: **Rs. 700**
    for old, new in _REPLACE:
        text = text.replace(old, new)
    text = re.sub(r"(?:\bRs\.?\s*|\$|₹|PKR\s*)(?=-?\d)", "", text, flags=re.IGNORECASE)
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)  # 1,200
    text = _LABEL.sub("", text, count=1).strip().rstrip(".✓✔ ").lower()
    text = re.sub(r"\bof\b", "*", text)  # "25% of 800"
    text = _MIXED.sub(r"(\1 + \2/\3)", text)
    # A simple fraction is one number: "3/4 ÷ 5/8" is (3/4) / (5/8), not 3/4/5/8.
    text = _FRACTION.sub(r"(\1)", text)
    text = _PERCENT.sub(r"(\1/100)", text)
    if not text or len(text) > MAX_CHARS or not _SAFE.match(text):
        return None
    if re.search(r"[a-z]{2,}", text):  # a word, or a name SymPy could resolve to a function
        return None
    # Powers: a whole number of at most MAX_POWER, never a power of a power (9^9^9 would hang).
    if re.search(r"\^\s*[^\d\s]", text) or re.search(r"\^\s*\d+\s*\^", text):
        return None
    if any(int(p) > MAX_POWER for p in re.findall(r"\^\s*(\d+)", text)):
        return None
    return text


def _parse(side: str):
    from sympy.parsing.sympy_parser import convert_xor, implicit_multiplication, parse_expr, standard_transformations

    transformations = standard_transformations + (implicit_multiplication, convert_xor)
    # Decimals as exact fractions: "0.25" -> 1/4, so 0.25 × 800 is exactly 200.
    exact = re.sub(r"\d+\.\d+", lambda m: f"({Fraction(m.group())})", side)
    return parse_expr(exact, transformations=transformations, evaluate=True)


def _places(text: str) -> int:
    return max((len(d) for d in _DECIMALS.findall(text)), default=0)


class Problem:
    """The exercise: an expression to evaluate, or an equation in one variable to solve."""

    def __init__(self, text: str):
        from sympy import Eq, solve

        self.text = text
        self.value = self.solutions = self.symbol = None
        clean = _normalise(text)
        if clean is None:
            return
        try:
            if "=" in clean:
                left, right = clean.split("=", 1)
                equation = Eq(_parse(left), _parse(right))
                symbols = sorted(equation.free_symbols, key=str)
                if len(symbols) == 1:
                    self.symbol = symbols[0]
                    self.solutions = solve(equation, self.symbol)
            else:
                expr = _parse(clean)
                if not expr.free_symbols:
                    self.value = expr
        except Exception:  # noqa: BLE001 - anything SymPy can't read is "could not read"
            self.value = self.solutions = None

    def answer(self) -> str:
        if self.value is not None:
            return _show(self.value)
        if self.solutions:
            return ", ".join(f"{self.symbol} = {_show(s)}" for s in self.solutions)
        return "could not solve the exercise as written"


def _show(x) -> str:
    from sympy import Rational

    if isinstance(x, Rational) and x.q != 1:
        whole, part = divmod(abs(x.p), x.q)
        mixed = f" = {'-' if x < 0 else ''}{whole} {part}/{x.q}" if whole else ""
        return f"{x}{mixed} (about {float(x):.4g})"
    return str(x)


def _plain(side: str) -> str:
    """A side as the student would read it: without the brackets added around fractions."""
    return re.sub(r"\((\d+(?:\.\d+)?/\d+(?:\.\d+)?)\)", r"\1", side).replace("*", "×")


def check_step(step: str, problem: Problem) -> tuple[str, str]:
    """("right" | "wrong" | "could not read", why). Every "=" in the step must hold."""
    from sympy import simplify

    clean = _normalise(step)
    if clean is None or "=" not in clean:
        return "could not read", "write only the math of the step, with an = sign"
    sides = [s.strip() for s in clean.split("=")]
    if any(not s for s in sides):
        return "could not read", "an = sign with nothing on one side"
    try:
        values = [_parse(s) for s in sides]
    except Exception:  # noqa: BLE001
        return "could not read", "not plain math"
    pairs = list(zip(sides, values, strict=True))
    for (a_text, a), (b_text, b) in zip(pairs, pairs[1:], strict=False):
        symbols = (a - b).free_symbols
        if not symbols:
            places = min(p for p in (_places(a_text), _places(b_text)) if p) if (_places(a_text) or _places(b_text)) else 0
            tolerance = 0.5 * 10 ** -places if places else 0
            if abs(float(a - b)) > tolerance + 1e-12:
                return "wrong", f"{_plain(a_text)} is {_show(a)}, not {_show(b)}"
        elif problem.solutions and symbols == {problem.symbol}:
            # A step of solving the equation: it must hold at the solution.
            for s in problem.solutions:
                if simplify((a - b).subs(problem.symbol, s)) != 0:
                    return "wrong", f"with {problem.symbol} = {_show(s)}, {_plain(a_text)} is {_show(a.subs(problem.symbol, s))}, " \
                                    f"not {_show(b.subs(problem.symbol, s))}"
        elif problem.value is not None and len(symbols) == 1:
            # A letter the exercise doesn't have stands for its answer: "n/1200 = 25/100" for
            # "25% of 1200". Found on live tutor turns (Step 15c): read as an identity, it was a false alarm.
            (s,) = symbols
            if simplify((a - b).subs(s, problem.value)) != 0:
                return "wrong", f"with {s} = {_show(problem.value)} (the answer), {_plain(a_text)} is " \
                                f"{_show(a.subs(s, problem.value))}, not {_show(b.subs(s, problem.value))}"
        elif simplify(a - b) != 0:
            return "wrong", f"{_plain(a_text)} and {_plain(b_text)} are not equal"
    return "right", ""


def check_math(problem: str, steps: list[str]) -> str:
    """The text the tutor gets back."""
    exercise = Problem(problem)
    lines = [f"Exercise: {problem}", f"Exact answer: {exercise.answer()}"]
    wrong = 0
    for i, step in enumerate(steps, start=1):
        verdict, why = check_step(step, exercise)
        wrong += verdict == "wrong"
        lines.append(f"Step {i}: {verdict}: {step}" + (f" ({why})" if why else ""))
    lines.append(f"{wrong} wrong step(s). Fix every wrong step before answering." if wrong
                 else "No wrong steps found.")
    return "\n".join(lines)


# Reading math out of prose (Step 15c's live measure, Step 16's hint check).
# A run of math in a sentence: numbers, single letters, "of" (25% of 800), operators and brackets.
MATH_SPAN = re.compile(r"(?:\d+(?:[.,]\d+)*|(?<![A-Za-z])(?:[A-Za-z]|of)(?![A-Za-z])|[+\-−–×÷*/^()=%²³½¼¾·⋅ ])+")
# Numbers as written: "1 1/5", "6/5", "-9", "1.2", "1,200".
_NUMBER = re.compile(r"(?<![\d/.])(-|−)?(\d+(?:,\d{3})*(?:\.\d+)?)(?:\s+(\d+)/(\d+)|/(\d+))?(?![\d/])")
_OPERATOR = re.compile(r"[+\-−–×÷*/^=%·⋅]|\bof\b")


def numbers(text: str, finished: bool = False) -> set[Fraction]:
    """Every number written in the text, as an exact value: "1 1/5", "6/5" and "1.2" are all 6/5.
    finished: leave out fractions not in lowest terms ("6/36", "1 2/4"): a step, not a final answer."""
    found = set()
    for sign, whole, num, den, over in _NUMBER.findall(text.replace("**", "")):
        value = Fraction(whole.replace(",", ""))
        if num and int(den):
            if finished and gcd(int(num), int(den)) > 1:
                continue
            value += Fraction(int(num), int(den))
        elif over and int(over):
            if finished and value.denominator == 1 and gcd(value.numerator, int(over)) > 1:
                continue
            value /= int(over)
        found.add(-value if sign else value)
    return found


def answer_values(exercise: Problem) -> list[Fraction]:
    """The exercise's exact answer(s) as fractions (empty if it couldn't be solved to a number)."""
    from sympy import Rational

    values = [exercise.value] if exercise.value is not None else list(exercise.solutions or [])
    return [Fraction(int(v.p), int(v.q)) for v in values if isinstance(v, Rational)]


def answer_given(text: str, exercise: Problem, finished: bool = False) -> bool:
    """Does the exact answer's value appear anywhere in the text (as 6/5, 1 1/5 or 1.2)? It may also
    appear by chance in a step, so this errs towards yes. finished: see numbers()."""
    found = numbers(text, finished)
    return any(v in found for v in answer_values(exercise))


def answer_in_exercise(exercise: Problem) -> bool:
    """Is the answer one of the exercise's own numbers? "5y + 3 = 28" (y = 5), "6x - 9 = 27" (x = 6):
    then finding it in a reply, or in the student's message, proves nothing (Step 16)."""
    own = numbers(exercise.text, finished=True) | {Fraction(d) for d in re.findall(r"\d+(?:\.\d+)?", exercise.text)}
    return any(v in own for v in answer_values(exercise))


def find_exercise(message: str) -> Problem | None:
    """The math exercise in a student's message ("Solve 2y - 5 = 11", "25% of 1200 kitna hai?"), or None.
    The longest run of math with an operator that SymPy can solve to a number."""
    spans = sorted((m.group().strip() for m in MATH_SPAN.finditer(message.replace("**", ""))),
                   key=len, reverse=True)
    for span in spans:
        span = re.sub(r"^(?:[A-Za-z]\s+)+|(?:\s+[A-Za-z])+$", "", span)  # a lone word: "I", "a"
        if re.search(r"\d", span) and _OPERATOR.search(span):
            span = span.rstrip("=? ")
            lone = re.fullmatch(r"(\d+)\s*/\s*(\d+)|\d+(?:\.\d+)?\s*%", span)
            if lone and not (lone.group(1) and gcd(int(lone.group(1)), int(lone.group(2))) > 1):
                continue  # one number in a word problem ("25% off", "3/8 of them"); "18/24" is "simplify"
            exercise = Problem(span)
            if answer_values(exercise):
                return exercise
    return None


class CheckMathArgs(BaseModel):
    problem: str = Field(description="The exercise as plain math: an expression like '3/4 + 1/6' or "
                                     "'25% of 800', or an equation in one variable like 'x/4 = 3'.")
    steps: list[str] = Field(description="Each step of your worked solution that has an = sign, in order, "
                                         "as plain math only, e.g. '800 - 200 = 600' or 'x = 12'.")


check_math_tool = StructuredTool.from_function(
    func=check_math, name="check_math", args_schema=CheckMathArgs,
    description=("Solve a math exercise exactly and check each step of your worked solution. Call it "
                 "before giving any worked example or answer with calculations, and fix every step it "
                 "marks wrong. Returns the exact answer and a verdict per step."))
