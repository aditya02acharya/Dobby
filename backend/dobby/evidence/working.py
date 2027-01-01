"""Checks the arithmetic an agent writes down for a calculation, such as `104 / 120 = 86.7 %`."""

import ast
import operator
import re
from collections.abc import Callable, Sequence
from decimal import Decimal, DivisionByZero, InvalidOperation, localcontext
from itertools import pairwise

from .figures import Figure, figures

_SYMBOLS = str.maketrans({"×": "*", "÷": "/", "−": "-", "–": "-", "^": " ** "})
_SEPARATORS = re.compile(r"[\n;]|(?<=\D),\s|\.\s+(?=\D)")
_NUMBER = re.compile(r"\d[\d,.\u00a0\u202f'’]*(?<![,.'’])")
_WORDS = re.compile(r"[^\W\d_][\w'’-]*|[$€£¥:≈~]")
_ARITHMETIC = re.compile(r"[\d.\s()+\-*/]+")
_OPERATIONS: dict[type[ast.operator], Callable[[Decimal, Decimal], Decimal]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}
_LARGEST_POWER = 100
_SCALES = {"thousand": 3, "million": 6, "billion": 9, "m": 6, "bn": 9, "k": 3}


def working_warnings(working: str, inputs: str) -> list[str]:
    """`inputs` is the text of the claims and passages that the calculation starts from."""
    return _warnings(working, figures(inputs) if inputs.strip() else None)


def _warnings(working: str, inputs: Sequence[Figure] | None) -> list[str]:
    warnings = []
    known = list(inputs or ())
    strangers: list[str] = []
    for part in _SEPARATORS.split(working):
        steps = part.split("=")
        for left, right in pairwise(steps):
            if warning := _sum_warning(left, right):
                warnings.append(warning)
        if inputs is not None:
            strangers += [f.text for f in figures(steps[0]) if not _is_known(f, known)]
        known += [figure for step in steps[1:] for figure in figures(step)]
    if strangers:
        listed = ", ".join(dict.fromkeys(strangers))
        warnings.append(f"Not in the inputs: the working uses {listed}, which no input states.")
    return warnings


def is_worked_out(working: str, inputs: Sequence[Figure]) -> bool:
    """Whether every result in it follows from the inputs by a sum that code has done itself."""
    parts = [part.split("=") for part in _SEPARATORS.split(working) if part.strip()]
    return (
        bool(parts)
        and all(len(steps) > 1 and _evaluate(steps[0]) is not None for steps in parts)
        and not _warnings(working, inputs)
    )


def _is_known(figure: Figure, known: list[Figure]) -> bool:
    if figure.values & {Decimal(1), Decimal(12), Decimal(100), Decimal(1000)}:
        return True  # conversions, not findings
    return any(figure.agrees(other) or figure.bare & other.bare for other in known)


def _sum_warning(left: str, right: str) -> str:
    result = next(iter(figures(right)), None)
    value = _evaluate(left)
    is_a_sum = re.search(r"[-+*/]", left.strip()[1:].translate(_SYMBOLS))
    if result is None or value is None or not is_a_sum:
        return ""
    given = result.values | result.bare
    if any(_same(value, reading) or _same(value, reading / 100) for reading in given):
        return ""
    shown = f"{value.normalize():.6g}"
    return f"The working does not add up: {left.strip()} is {shown}, not {result.text}."


def _same(value: Decimal, given: Decimal) -> bool:
    """Equal up to the digits that `given` shows, or half a percent."""
    exponent = given.as_tuple().exponent
    digit = Decimal(1).scaleb(exponent if isinstance(exponent, int) else 0)
    return abs(abs(value) - abs(given)) <= max(digit / 2, abs(given) * Decimal("0.005"))


def _evaluate(text: str) -> Decimal | None:
    """The value of plain arithmetic, or None for anything else. Words are left out of it."""
    text = _with_scales(text.translate(_SYMBOLS)).replace("%", "/100")
    text = _WORDS.sub(" ", text)
    if not _ARITHMETIC.fullmatch(text) or not re.search(r"\d", text):
        return None
    try:
        tree = ast.parse(text.strip(), mode="eval")
        with localcontext(prec=40):
            return _value(tree.body, text.strip())
    except SyntaxError, ValueError, InvalidOperation, DivisionByZero, RecursionError:
        return None


def _with_scales(text: str) -> str:
    """Numbers the way Python reads them: "1.2 million" becomes 1200000."""

    def rewrite(match: re.Match[str]) -> str:
        found = figures(match.group())
        if len(found) != 1:  # years, which `figures` leaves out, or a list of numbers
            return match.group()
        return format(max(found[0].values), "f")

    scale = "|".join(_SCALES)
    return re.sub(rf"{_NUMBER.pattern}(?:\s?(?:{scale})\b)?", rewrite, text, flags=re.IGNORECASE)


def _value(node: ast.expr, text: str) -> Decimal:
    match node:
        case ast.Constant():
            return Decimal(ast.get_source_segment(text, node) or "")
        case ast.UnaryOp(op=ast.USub()):
            return -_value(node.operand, text)
        case ast.BinOp():
            left, right = _value(node.left, text), _value(node.right, text)
            if isinstance(node.op, ast.Pow) and abs(right) > _LARGEST_POWER:
                raise ValueError("the power is too large")
            if operation := _OPERATIONS.get(type(node.op)):
                return operation(left, right)
    raise ValueError("not plain arithmetic")
