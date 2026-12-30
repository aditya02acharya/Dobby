import subprocess
import sys

import pytest

from dobby.sources.traces import Frame, path_of, traces_in

PASTED = """It stops with this, please help:

Traceback (most recent call last):
  File "C:\\Users\\Ana\\fares\\rates.py", line 131, in <module>
    main()
    ~~~~^^
  File "C:\\Users\\Ana\\fares\\rates.py", line 88, in rate
    return RATES[zone]
           ~~~~~^^^^^^
KeyError: 'z4 '

Thanks!
"""


def test_a_traceback_that_somebody_pasted():
    [trace] = traces_in(PASTED)
    assert (trace.exception, trace.message) == ("KeyError", "'z4 '")
    assert [(frame.line, frame.function) for frame in trace.frames] == [
        (131, "<module>"),
        (88, "rate"),
    ]
    assert traces_in(PASTED.replace("\n", "\r\n")) == [trace]


def test_one_whose_margins_were_lost_or_that_is_quoted_in_a_mail():
    flat = "\n".join(line.strip() for line in PASTED.splitlines())
    quoted = "\n".join(f"> {line}" for line in PASTED.splitlines())
    for text in (flat, quoted):
        [trace] = traces_in(text)
        assert (trace.exception, trace.frames[-1].line) == ("KeyError", 88), text


def test_the_name_of_an_exception_without_its_module_or_message():
    text = 'Traceback (most recent call last):\n  File "a.py", line 3, in f\n    x()\nabc.Closed\n'
    [trace] = traces_in(text)
    assert (trace.exception, trace.message) == ("Closed", "")


def test_a_file_that_does_not_even_compile():
    text = '  File "a.py", line 3\n    def f(:\n          ^\nSyntaxError: invalid syntax\n'
    [trace] = traces_in(text)
    assert (trace.exception, trace.frames) == ("SyntaxError", (Frame("a.py", 3),))


@pytest.mark.parametrize("style", ["long", "short", "native", "auto"])
def test_what_pytest_prints(tmp_path, style):
    (tmp_path / "rates.py").write_text("RATES = {}\n\n\ndef rate(zone):\n    return RATES[zone]\n")
    (tmp_path / "test_rates.py").write_text(
        "from rates import rate\n\n\ndef test_rate():\n    assert rate('Z4') == 3\n\n\n"
        "def test_sum():\n    assert sum([1, 2]) == 4\n"
    )
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", f"--tb={style}", "."],
        cwd=tmp_path, capture_output=True, text=True, check=False,
    )  # fmt: skip
    first, second = [each for each in traces_in(run.stdout) if each.own_frames][:2]
    assert (first.exception, first.message) == ("KeyError", "'Z4'")
    assert first.own_frames[-1].file.endswith("rates.py")
    assert [frame.line for frame in first.own_frames] == [5, 5]
    assert second.exception == "AssertionError"
    assert second.own_frames[-1].line == 9


def test_a_module_that_pytest_cannot_import(tmp_path):
    (tmp_path / "test_new.py").write_text("from json import something_new\n")
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "."],
        cwd=tmp_path, capture_output=True, text=True, check=False,
    )  # fmt: skip
    [trace] = traces_in(run.stdout)
    assert trace.exception == "ImportError"
    assert trace.own_frames[-1].file.endswith("test_new.py")


def test_the_stack_of_node():
    text = """/work/app.js:3
  return list.first.name;
                    ^

TypeError: Cannot read properties of undefined (reading 'name')
    at first (/work/app.js:3:21)
    at Object.<anonymous> (/work/app.js:6:1)
    at Module._compile (node:internal/modules/cjs/loader:1730:14)

Node.js v24.1.0
"""
    [trace] = traces_in(text)
    assert trace.exception == "TypeError"
    assert trace.own_frames == (
        Frame("/work/app.js", 6, "Object.<anonymous>"),
        Frame("/work/app.js", 3, "first"),
    )


def test_no_trace_in_ordinary_words():
    assert traces_in("Error: none\n\nSee rates.py:88 for more.\nDear Ana: hello\n") == []


def test_which_file_of_a_project_it_is():
    paths = ["shop/rates.py", "shop/tests/rates.py", "shop/app.py"]
    assert path_of(Frame("C:\\x\\shop\\rates.py", 1), paths) == "shop/rates.py"
    assert path_of(Frame("/w/tests/rates.py", 1), paths) == "shop/tests/rates.py"
    assert path_of(Frame("/w/other.py", 1), paths) is None


def test_libraries_are_not_the_persons_own():
    for file in (
        "/usr/lib/python3.14/json/__init__.py",
        "/x/site-packages/pandas/a.py",
        "<frozen importlib._bootstrap>",
        "node:internal/x",
    ):
        assert Frame(file, 1).is_library, file
    assert not Frame("/home/ana/python/app.py", 1).is_library
