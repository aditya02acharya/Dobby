"""Calculations written out in a text, done again."""

import re
from decimal import Decimal, DivisionByZero, InvalidOperation

from dobby.evidence.figures import Figure, figures

# Bounded everywhere, so that a long row of digits does not hold up everything else.
_NUMBER = r"[$€£]?\s?\d[\d,]{0,30}(?:\.\d{1,20})?\s?%?"
_SUM = re.compile(
    rf"(?<![\d,.])(?P<left>{_NUMBER}(?:\s{{0,3}}[+\-−–×x*·/÷]\s{{0,3}}{_NUMBER}){{1,40}})\s{{0,3}}"
    rf"(?:=|≈|equals|is)\s{{0,3}}(?P<right>{_NUMBER})"
)
_TERM = re.compile(rf"(?P<sign>[+\-−–×x*·/÷])?\s*(?P<number>{_NUMBER})")


def figures_worked_out(text: str) -> list[Figure]:
    """The results of calculations that are shown and right."""
    return [
        result
        for match in _SUM.finditer(text)
        for result in figures(match["right"])
        if _is_right(match["left"], match["right"])
    ]


def _is_right(left: str, right: str) -> bool:
    try:
        worked, stated = _evaluate(left), _value(right)
    except InvalidOperation, DivisionByZero:
        return False
    digits = -int(stated.normalize().as_tuple().exponent)
    return abs(worked - stated) <= Decimal(1).scaleb(-max(digits, 0)) / 2


def _evaluate(expression: str) -> Decimal:
    """Multiplication and division first, then the rest from left to right."""
    total, product, sign = Decimal(0), Decimal(0), 1
    for match in _TERM.finditer(expression):
        value = _value(match["number"])
        operator = match["sign"] or "+"
        if operator in "×x*·":
            product *= value
        elif operator in "/÷":
            product /= value
        else:
            total += sign * product
            product, sign = value, -1 if operator in "-−–" else 1
    return total + sign * product


def _value(number: str) -> Decimal:
    value = Decimal(re.sub(r"[^\d.]", "", number))
    return value / 100 if number.strip().endswith("%") else value
