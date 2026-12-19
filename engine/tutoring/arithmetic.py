"""A deterministic arithmetic check for answers (Camillo Phase 2, Step 15a; course topic 61).

Step 14 found that the model fact check compares claims with the passages but doesn't redo
sums: "3 + 1 = 5" and "800 - 200 = 700" both passed it, with thinking on or off. This finds
written-out sums such as "0.25 × 800 = 200" or "4/3 + 2/3 = 6/3 = 2", computes both sides
exactly, and reports the ones that don't match. No model call.

It is strict about what it checks, so that it doesn't fail correct answers:
- only numbers, + - × · * ÷ /, powers (^ ² ³), percent signs and brackets on both sides of "=";
- a side with a letter or variable next to it ("x/4 × 4", "A = π r^2") is skipped;
- two numbers with no operator between them ("4 1/8", a mixed number) are skipped;
- sums written in words ("7 mein 1 add karein, jo 9 banta hai") are not seen at all.
"""

import ast
import re
from dataclasses import dataclass
from fractions import Fraction

ALLOWED = set("0123456789.+-*/^%() ")
_LIST_MARKER = re.compile(r"^\s*(?:[-*>•]\s+)?(?:\d+[.)]\s+|step\s+\d+\s*:\s*)?", re.IGNORECASE)
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
_NUMBER = re.compile(r"\d+(?:\.\d+)?|\.\d+")
_REPLACE = [
    ("**", ""), ("__", ""), ("`", ""), ("✓", " "), ("✔", " "),
    ("\\times", "*"), ("\\cdot", "*"), ("\\div", "/"), ("\\left", ""), ("\\right", ""),
    ("−", "-"), ("–", "-"), ("×", "*"), ("·", "*"), ("÷", "/"), ("²", "^2"), ("³", "^3"),
    # Fraction characters. The space keeps "1½" a mixed number, which is then skipped.
    ("½", " (1/2)"), ("⅓", " (1/3)"), ("⅔", " (2/3)"), ("¼", " (1/4)"), ("¾", " (3/4)"),
    ("⅕", " (1/5)"), ("⅖", " (2/5)"), ("⅗", " (3/5)"), ("⅘", " (4/5)"), ("⅙", " (1/6)"),
    ("⅚", " (5/6)"), ("⅛", " (1/8)"), ("⅜", " (3/8)"), ("⅝", " (5/8)"), ("⅞", " (7/8)"),
]
_OPERATION = re.compile(r"[\d.)%]\s*[-+*/^%]|%")  # an operation, not just a sign: "2 + 3", "35%", not "-15"
_FRAC = re.compile(r"\\[dt]?frac\{([^{}]*)\}\{([^{}]*)\}")
_MONEY = re.compile(r"(?:\bRs\.?\s*|\$|₹|PKR\s*)(?=-?\d)", re.IGNORECASE)
_MAX_POWER = 12
# A number after one of these words is an argument, not a whole side: "LCD of 5 and 8 = 40",
# "25% of 1000 = 250", "LCM of 4 aur 6 = 12".
_CONNECTORS = {"of", "and", "aur", "ka", "ki", "ke", "ko", "se", "from", "between", "by", "than"}
# A unit after the result means a conversion, "0.04 = 4 cents": the numbers rightly differ.
_UNITS = {"cents", "cent", "paise", "paisa", "percent", "feesad", "cm", "mm", "m", "km", "g", "kg", "mg",
          "l", "ml", "sec", "seconds", "min", "minutes", "hours", "hr", "hrs", "days", "weeks",
          "inches", "inch", "in", "feet", "ft", "yards", "yd", "miles", "mi"}
_REMAINDER = re.compile(r"remainder|\bbaqi\b|\bbaaki\b|\bbacha\b|\bR\s*\d", re.IGNORECASE)
# "3/4" written as one fraction: "3/4 ÷ 5/8" means (3/4) / (5/8).
_SIMPLE_FRACTION = re.compile(r"(?<![\d.)/])(\d+(?:\.\d+)?/\d+(?:\.\d+)?)(?![\d.(/])")


@dataclass
class Slip:
    written: str  # the sum as found, after cleaning: "800 - 200 = 700"
    left: Fraction
    right: Fraction

    def describe(self) -> str:
        return f"{self.written} is wrong: the left side is {_show(self.left)}, not {_show(self.right)}."


def _show(x: Fraction) -> str:
    if x.denominator == 1:
        return str(x.numerator)
    return f"{x.numerator}/{x.denominator} (about {float(x):.4g})"


def _clean(line: str) -> str:
    for old, new in _REPLACE:
        line = line.replace(old, new)
    line = _FRAC.sub(r"(\1)/(\2)", line)
    line = line.replace("\\(", " ").replace("\\)", " ").replace("$$", " ")
    line = _MONEY.sub("", line).replace("$", " ")  # what's left is LaTeX math mode
    line = _THOUSANDS.sub("", line)
    return _LIST_MARKER.sub("", line, count=1)


def _left_operand(segment: str) -> str | None:
    """The sum written just before an "=", or None if it runs into words or a variable."""
    i = len(segment)
    while i > 0 and segment[i - 1] in ALLOWED:
        i -= 1
    part = segment[i:]
    # Attached with no space to a letter or symbol we don't evaluate: "x/4 × 4", "πr^2".
    # Separated by a space ("So 35% = 7/20") is fine.
    if i > 0 and part[:1] != " " and not segment[i - 1].isspace():
        return None
    return part


def _right_operand(segment: str) -> str | None:
    i = 0
    while i < len(segment) and segment[i] in ALLOWED:
        i += 1
    part = segment[:i]
    # "= 10 ho" or "= 35 cents" is fine; "= 3x" or "= 100π" is not.
    if i < len(segment) and part[-1:] != " " and not segment[i].isspace() and segment[i] not in ".,;:!?":
        return None
    return part.rstrip(" .")


def _evaluate(expr: str, percent_as_hundredths: bool) -> tuple[Fraction, int] | None:
    """Exact value and the most decimal places written, or None if it isn't plain arithmetic."""
    expr = expr.strip()
    if not expr or not _NUMBER.search(expr):
        return None
    numbers = _NUMBER.findall(expr)
    # Two numbers side by side with no operator ("4 1/8", "1. 4.2"): ambiguous, skip.
    if re.search(r"[\d.]\s+[\d.(]", expr) or re.search(r"\)\s*[\d(]", expr):
        return None
    places = max((len(n.split(".")[1]) if "." in n else 0) for n in numbers)
    expr = re.sub(r"(\d+(?:\.\d+)?|\.\d+)\s*%", (r"(\1/100)" if percent_as_hundredths else r"(\1)"), expr)
    if "%" in expr:
        return None
    expr = expr.replace("^", "**")
    try:
        tree = ast.parse(expr, mode="eval")
        return _exact(tree.body), places
    except (SyntaxError, ValueError, ZeroDivisionError, OverflowError, TypeError):
        return None


def _exact(node) -> Fraction:
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
        return Fraction(str(node.value))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
        value = _exact(node.operand)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp):
        left, right = _exact(node.left), _exact(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        if isinstance(node.op, ast.Pow) and right.denominator == 1 and abs(right) <= _MAX_POWER:
            return left ** int(right)
    raise ValueError("not plain arithmetic")


def _readings(expr: str) -> list[str]:
    """How a person may mean a written sum. Simple fractions are whole numbers of their own;
    with spaces around a slash and none elsewhere ("1×2 / 2×2"), the slash is the fraction bar."""
    out = [_SIMPLE_FRACTION.sub(r"(\1)", expr)]
    if " / " in expr:
        out.append("(" + ") / (".join(_SIMPLE_FRACTION.sub(r"(\1)", part) for part in expr.split(" / ")) + ")")
    return out


def _balance(left: str, right: str) -> tuple[str, str]:
    """A sum inside brackets in the text, "(jaise (−5)² = 25)": drop the unmatched outer ones."""
    left, right = left.strip(), right.strip()
    while left.count("(") > left.count(")") and left.startswith("("):
        left = left[1:].strip()
    while right.count(")") > right.count("(") and right.endswith(")"):
        right = right[:-1].strip()
    return left, right


def _matches(left: str, right: str) -> tuple[bool, Fraction, Fraction] | None:
    """None if either side can't be evaluated. A percent may mean hundredths ("25% = 0.25") or
    be a label on the number ("0.385 × 100 = 38.5%"); either reading that matches counts."""
    left, right = _balance(left, right)
    percent = (True, False) if "%" in left + right else (True,)
    first = None
    for hundredths, left_reading, right_reading in (
            (h, lr, rr) for h in percent for lr in _readings(left) for rr in _readings(right)):
        a, b = _evaluate(left_reading, hundredths), _evaluate(right_reading, hundredths)
        if a is None or b is None:
            return None
        (lv, lp), (rv, rp) = a, b
        first = first or (lv, rv)
        # Written rounded ("2/3 = 0.67"): allow half a unit in the last place written.
        places = min(p for p in (lp, rp) if p) if (lp or rp) else 0
        tolerance = Fraction(1, 2 * 10 ** places) if places else Fraction(0)
        if abs(lv - rv) <= tolerance:
            return True, lv, rv
    return False, *first


def find_slips(text: str) -> list[Slip]:
    """Every written-out sum in the text whose two sides differ."""
    slips = []
    for raw in text.splitlines():
        if "=" not in raw:
            continue
        if _REMAINDER.search(raw):
            continue  # "33 ÷ 8 = 4 remainder 1": the quotient, not the exact value
        line = _clean(raw)
        # "<=", ">=", "==", "!=" and "≈" aren't equalities we check.
        line = re.sub(r"[<>!=]=|=[=>]", " ? ", line)
        segments = line.split("=")
        for before, after in zip(segments, segments[1:], strict=False):
            left, right = _left_operand(before), _right_operand(after)
            if not left or not right or not left.strip() or not right.strip():
                continue
            words_before = before[: len(before) - len(left)].split()
            words_after = after[len(right):].lstrip(" *").split()
            if words_before and words_before[-1].lower() in _CONNECTORS:
                continue
            if words_after and words_after[0].lower().strip(".,;:") in _UNITS:
                continue
            if left.strip()[0] in "+*/^)" or right.strip()[-1] in "+-*/^(":
                continue  # a piece of a longer expression, not a whole side
            if not (_OPERATION.search(left) or _OPERATION.search(right)):
                continue  # "LCM 2 = 8", "Step 2 = ...": two bare numbers are a label, not a sum
            result = _matches(left, right)
            if result and not result[0]:
                slips.append(Slip(f"{left.strip()} = {right.strip()}", result[1], result[2]))
    return slips


def arithmetic_feedback(slips: list[Slip]) -> str:
    return "Arithmetic errors:\n" + "\n".join(f"- {s.describe()}" for s in slips)
