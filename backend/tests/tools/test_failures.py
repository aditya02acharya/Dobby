"""Which failed runs show a fault, and which only show that the test does not suit the program."""

from dobby.sandbox.models import ExecResult
from dobby.sources.traces import traces_in
from dobby.tools.failures import Failure, Target, failure_of, is_same, reported_in

ONE = Target(paths=["rates.py"], added=["test_new.py"], alone=True)


def run(printed: str, code: int | None = 1, **more) -> ExecResult:
    return ExecResult(run_id="r", exit_code=code, stdout="", stderr=printed, **more)


def trace(name: str, *places: tuple[str, int, str]) -> str:
    frames = "".join(f'  File "{f}", line {n}, in {w}\n    x\n' for f, n, w in places)
    return f"Traceback (most recent call last):\n{frames}{name}\n"


def test_a_crash_in_the_program_counts_and_is_named_with_its_place():
    printed = trace("KeyError: 'Z4 '", ("/w/test_new.py", 5, "test"), ("/w/rates.py", 88, "rate"))
    failure = failure_of(run(printed), ONE, [])
    assert failure is not None
    assert (failure.words(), failure.why_not) == ("KeyError in rates.py, line 88", "")
    assert failure.words(with_file=False) == "KeyError in line 88"


def test_a_test_of_something_new_does_not_count():
    for said in ("ImportError: cannot import name 'clean'", "AttributeError: no attribute 'clean'"):
        failure = failure_of(run(trace(said, ("/w/test_new.py", 1, "<module>"))), ONE, [])
        assert failure is not None
        assert said.partition(":")[0] in failure.why_not
    new_module = trace(
        "ModuleNotFoundError: No module named 'zones'", ("/w/test_new.py", 1, "<module>")
    )
    failure = failure_of(run(new_module), ONE, [])
    assert failure is not None
    assert failure.why_not
    assert not failure.needs


def test_an_expectation_of_the_test_counts():
    printed = trace("AssertionError: 3 != 4", ("/w/test_new.py", 5, "test"))
    failure = failure_of(run(printed), ONE, [])
    assert failure is not None
    assert failure.own_assertion
    assert not failure.why_not


def test_what_is_missing_here_is_named_as_its_makers_write_it():
    printed = trace("ModuleNotFoundError: No module named 'django'", ("/w/rates.py", 1, "<module>"))
    failure = failure_of(run(printed), ONE, [])
    assert failure is not None
    assert failure.needs == "Django"
    in_test = printed.replace("rates.py", "test_new.py")
    known = Target(paths=["rates.py"], added=["test_new.py"], not_here=["django"])
    failure = failure_of(run(in_test), known, [])
    assert failure is not None
    assert failure.needs == "Django"
    failure = failure_of(run("bash: line 1: cargo: command not found", 127), ONE, [])
    assert failure is not None
    assert failure.needs == "cargo"


def test_a_command_that_did_not_begin_shows_nothing():
    for said in (
        "python: can't open file '/w/fix.py': [Errno 2] No such file or directory",
        "ERROR: file or directory not found: test_x.py",
    ):
        failure = failure_of(run(said, 2), ONE, [])
        assert failure is not None
        assert failure.why_not, said


def test_the_reported_failure_is_chosen_among_several():
    reported = traces_in(trace("KeyError: 'Z4'", ("C:\\x\\rates.py", 88, "rate")))
    other = trace("TypeError: no", ("/w/rates.py", 12, "f"))
    wanted = trace("KeyError: 'Z4'", ("/w/rates.py", 88, "rate"))
    failure = failure_of(run(other + wanted), ONE, reported)
    assert failure is not None
    assert failure.line == 88
    assert is_same(failure, reported[0], ONE)


def test_the_same_function_is_the_same_place():
    """The person ran a version with a few more lines above."""
    [reported] = traces_in(trace("KeyError: 'Z4'", ("rates.py", 91, "rate")))
    assert is_same(Failure("KeyError", "", "rates.py", 88, "rate"), reported, ONE)
    assert not is_same(Failure("KeyError", "", "rates.py", 88, "main"), reported, ONE)
    assert not is_same(Failure("ValueError", "", "rates.py", 91, "rate"), reported, ONE)
    [outside] = traces_in(trace("KeyError: 'Z4'", ("rates.py", 91, "<module>")))
    assert not is_same(Failure("KeyError", "", "rates.py", 88, "<module>"), outside, ONE)


def test_what_was_pasted_has_no_name_of_its_own():
    text = trace("KeyError: 'Z4'", ("C:\\x\\rates.py", 88, "rate"))
    pasted = Target(paths=["pasted-code.py"], alone=True)
    [reported] = reported_in([text], pasted)
    assert is_same(Failure("KeyError", "", "pasted-code.py", 88), reported, pasted)
    assert reported_in([text], Target(paths=["pasted-code.py"])) == []


def test_a_run_without_an_end_is_a_failure():
    failure = failure_of(run("", None, timed_out=True), ONE, [])
    assert failure is not None
    assert not failure.why_not


def test_a_run_with_too_many_processes_shows_no_fault():
    failure = failure_of(run("", -9, too_many_processes=True), ONE, [])
    assert failure is not None
    assert "too many processes" in failure.why_not
