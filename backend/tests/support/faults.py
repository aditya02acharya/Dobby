"""Programs of people with a fault in them, and what they saw when it broke."""

from .documents import zipped

_HEAD = '''"""Fares of the ferry, by zone."""

import sys

RATES = {"Z1": 210, "Z2": 340, "Z4": 520}


'''
_FILLER = "def step_{n}(value):\n    return value + {n}\n\n\n"
_RATE = '''def rate(zone):
    """Cents for one ride."""
    return RATES[zone]


'''
_MAIN = """def main():
    total = 0
    for line in sys.stdin:
        total += rate(line.rstrip("\\n"))
    print(total)


if __name__ == "__main__":
    main()
"""
FAULTY_LINE = "    return RATES[zone]\n"
REPAIRED_LINE = "    return RATES[zone.strip()]\n"
COMMAND = "printf 'Z1\\nZ4 \\n' | python rates.py"
TEST = """from rates import rate


def test_a_space_after_the_zone():
    assert rate("Z4 ") == 520
"""
TEST_COMMAND = "python -m pytest -q test_zone.py"


def long_program(lines: int = 3_000) -> str:
    """Its fault is in the middle: `rate` does not know a zone with a space after it."""
    fillers = [_FILLER.format(n=n) for n in range(lines // 4)]
    half = len(fillers) // 2
    return "".join([_HEAD, *fillers[:half], _RATE, *fillers[half:], _MAIN])


def repaired(program: str) -> str:
    assert program.count(FAULTY_LINE) == 1
    return program.replace(FAULTY_LINE, REPAIRED_LINE)


def line_of_the_fault(program: str) -> int:
    return program[: program.index(FAULTY_LINE)].count("\n") + 1


def trace(program: str, name: str = "C:\\\\ferry\\\\rates.py") -> str:
    """As a person on Windows would paste it."""
    lines = program.splitlines()
    called = next(n for n, line in enumerate(lines, 1) if "total += rate" in line)
    return (
        "Traceback (most recent call last):\n"
        f'  File "{name}", line {len(lines)}, in <module>\n    main()\n'
        f'  File "{name}", line {called}, in main\n    total += rate(line.rstrip("\\n"))\n'
        f'  File "{name}", line {line_of_the_fault(program)}, in rate\n    return RATES[zone]\n'
        "           ~~~~~^^^^^^\nKeyError: 'Z4 '\n"
    )


def django_project(view: str = "    return HttpResponse(str(RATES[zone]))\n") -> bytes:
    """Nothing here can run it."""
    return zipped(
        {
            "ferry/requirements.txt": "Django>=5\n",
            "ferry/ferry/views.py": (
                "from django.http import HttpResponse\n\nRATES = {'Z1': 210}\n\n\n"
                f"def fare(request, zone):\n{view}"
            ),
            "ferry/ferry/test_views.py": (
                "from ferry.views import fare\n\n\ndef test_fare():\n"
                "    assert fare(None, 'Z1').status_code == 200\n"
            ),
        }
    )
