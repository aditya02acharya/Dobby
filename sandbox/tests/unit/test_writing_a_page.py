"""The page that Python writes: every state worked out, and refused where it would mislead."""

import datetime
import json
import re
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from dobby_page import page

RANGE = '<input type="range" name="n" min="1" max="3" step="1" value="2">'
BODY = "<main><h1>It is <output name='twice'></output></h1>{}</main>"


@pytest.fixture
def target(shelf: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(sys, "prefix", str(shelf))
    return shelf / "page.html"


def _twice(n: int) -> dict[str, Any]:
    return {"twice": np.int64(2 * n), "late": n > 2}


def _table(target: Path) -> dict[str, Any]:
    text = target.read_text(encoding="utf-8")
    return json.loads(text.split("const worked_out = ")[1].split("</script>")[0])


def _block(target: Path, name: str) -> Any:
    text = target.read_text(encoding="utf-8")
    return json.loads(text.split(f'application/json" id="{name}">')[1].split("</script>")[0])


def test_every_combination_stands_in_the_page(target: Path) -> None:
    fields = (
        '<input type="range" name="rate" min="0.1" max="0.4" step="0.1">'
        '<input type="checkbox" name="tax">'
        '<select name="town"><option>New \n York\N{NO-BREAK SPACE}2'
        '<option value="B">Bern</select><input type="radio" name="way" value="bus">'
        '<input type="radio" name="way" value="tram">'
    )

    def work(rate: float, tax: bool, town: str, way: str) -> dict[str, Any]:
        return {"twice": f"{rate} {tax} {town} {way}"}

    page(target, BODY.format(fields), work=work, lang="de")
    table = _table(target)
    assert dict(table["fields"]) == {
        "rate": [0.1, 0.2, 0.3, 0.4],
        "tax": [False, True],
        "town": ["New York\N{NO-BREAK SPACE}2", "B"],
        "way": ["", "bus", "tram"],
    }
    assert (len(table["rows"]), table["rows"][0], table["rows"][-1]) == (
        48,
        ["0.1 False New York\N{NO-BREAK SPACE}2 "],
        ["0.4 True B tram"],
    )
    text = target.read_text(encoding="utf-8")
    assert '<html lang="de">' in text and "<title>It is</title>" in text
    assert "shelf/dobby" not in text and "p{color:red}" in text


def test_records_and_sources(target: Path) -> None:
    day = datetime.date(2026, 12, 31)
    records = {
        "sold": pd.DataFrame({"day": [pd.Timestamp(day)], "n": np.array([3])}),
        "mean": pd.Series({"a": 1.5}),
        "price": [Decimal("2.40"), day, "</script><script>steal()"],
    }
    page(target, "<main><h1>A & B</h1></main>", records=records, sources={"c1": {"says": "Yes"}})
    assert _block(target, "sold") == [{"day": "2026-12-31T00:00:00", "n": 3}]
    assert _block(target, "mean") == {"a": 1.5}
    assert _block(target, "price") == [2.4, "2026-12-31", "</script><script>steal()"]
    assert _block(target, "sources") == {"c1": {"says": "Yes"}}
    text = target.read_text(encoding="utf-8")
    assert "<title>A &amp; B</title>" in text and "worked_out" not in text


@pytest.mark.parametrize(
    ("body", "named"),
    [
        ("<main><p>Buses</p></main>", "no <h1>. Begin <main>"),
        ("<main><h1> </h1></main>", "no <h1>. Begin <main>"),
        ("<html><body><h1>Buses</h1></body></html>", "writes <html itself"),
        ('<script src="shelf/dobby.js"></script><h1>Buses</h1>', "writes shelf/dobby.js itself"),
        ('<h1>A</h1><svg><path d="M1 2MZ"/></svg>', "drawn only up to “MZ”"),
        ('<h1>A</h1><p id="sold">', "The id sold stands in the page already"),
        ('<h1>A</h1><img src="https://a.example/b.png">', "still loads https://a.example/b.png"),
    ],
)
def test_a_body_that_would_not_work(target: Path, body: str, named: str) -> None:
    with pytest.raises(ValueError, match=re.escape(named)):
        page(target, body, records={"sold": [1]})
    assert not target.exists()


@pytest.mark.parametrize(
    ("fields", "named"),
    [
        ('<input type="range" name="n" min="1" max="3">', "n needs min, max and step"),
        ('<input type="range" name="n" min="1" max="x" step="1">', "n needs min, max and step"),
        ('<input type="range" name="n" min="1" max="9" step="0">', "and a step above 0"),
        ('<input type="range" name="n" min="3" max="1" step="1">', "a max above its min"),
        ('<input type="range" name="n" min="0" max="9" step="0.001">', "9001 steps, at most 3000"),
        ('<input type="range" name="n" min="1" max="9" step="2" value="4">', "begins with 4"),
        ('<input type="number" name="n" value="1">', "n needs min, max and step"),
        (
            RANGE.replace("range", "number") + '<output name="n" data-step="0.5"></output>',
            "between the steps",
        ),
        ('<input name="n">', "cannot be listed"),
        ('<textarea name="n"></textarea>', "cannot be listed"),
        (RANGE + RANGE, "Two fields are called n"),
        (f"</main><footer>{RANGE}</footer><main>", "outside of <main>"),
        ('<select name="n"></select>', "no option"),
        (RANGE + '<input type="checkbox" name="tax">', "The fields of the page are n, tax"),
        (RANGE + '<input type="radio" name="n" value="a">', "Two fields are called n"),
        ('<select multiple name="n"><option>1</select>', "cannot be listed"),
        # What HTML does not take for a number, the browser replaces without a word.
        (
            '<input type="range" name="n" min="\u0661" max="3" step="1">',
            "n needs min, max and step",
        ),
        ('<input type="range" name="n" min="1" max="9.5" step="2">', "Make it 9."),
        ("", "The fields of the page are none"),
        (RANGE + '<output name="thrice"></output>', "shows thrice, but work() returns only"),
        (RANGE + '<output name="n" data-step="0.5"></output>', "between the steps"),
        (RANGE + '<output name="n" data-step="half"></output>', "half is not a number"),
        (RANGE + """<b data-show='{"n": 2.5}'>""", "sets n to 2.5"),
        (RANGE + "<b data-show='{n: 2}'>", "data-show='{n: 2}' is not JSON"),
        (RANGE + "<b data-show='[1]'>", "data-show='[1]' is not JSON"),
        (
            RANGE.replace('step="1"', 'step="0.5"') + '<output name="n"></output>',
            "n would show 1.5 without its decimals",
        ),
    ],
)
def test_fields_that_a_table_cannot_follow(target: Path, fields: str, named: str) -> None:
    with pytest.raises(ValueError, match=re.escape(named)):
        page(target, BODY.format(fields), work=_twice)
    assert not target.exists()


def test_work_that_forgets_that_a_number_can_be_taken_out(target: Path) -> None:
    with pytest.raises(TypeError) as failed:
        page(target, BODY.format(RANGE.replace("range", "number")), work=_twice)
    where, what = failed.value.__notes__
    assert where == "This happened in work() for n=None."
    assert "nothing stands in the field n" in what and 'use type="range"' in what
    assert not target.exists()


@pytest.mark.parametrize("value", ["", ' value=""', ' value="2"'])
def test_a_number_field_may_be_empty(target: Path, value: str) -> None:
    field = f'<input type="number" name="n" min="1" max="3" step="1"{value}>'
    page(target, BODY.format(field), work=lambda n: {"twice": n and 2 * n, "late": n is None})
    table = _table(target)
    assert table["fields"] == [["n", [None, 1, 2, 3]]]
    assert table["rows"] == [[None, True], [2, False], [4, False], [6, False]]


def test_too_many_combinations(target: Path) -> None:
    fields = "".join(
        f'<input type="range" name="{name}" min="0" max="99" step="1">' for name in "ab"
    )
    with pytest.raises(ValueError, match=r"10000 combinations are too many \(a 100, b 100\)"):
        page(target, BODY.format(fields), work=lambda a, b: {"twice": a + b})


@pytest.mark.parametrize(
    ("result", "named"),
    [
        (lambda n: {"twice": float("nan") if n == 2 else 1}, "twice is nan for n=2"),
        (lambda n: {"twice": np.float64("inf")}, "for n=1"),
        (lambda n: {"twice": pd.NaT}, "twice is NaT for n=1"),
        (lambda n: {"twice": print}, "for n=1"),
        (lambda n: {"twice": 2**53 + 2 * n}, "A browser would round 9007199254740994"),
        (lambda n: {"twice": np.float32(n / 2)}, "would show 0.5 without its decimals"),
        (lambda n: 2 * n, "has to return a dict, and returns 2 for n=1"),
        (lambda n: {"twice": 1, "n": n}, "returns n, which is a field"),
        (lambda n: {"twice": 1} | ({"late": 1} if n > 1 else {}), "returns late for some values"),
    ],
)
def test_results_that_no_page_can_show(target: Path, result: Any, named: str) -> None:
    with pytest.raises(ValueError, match=re.escape(named)):
        page(target, BODY.format(RANGE), work=result)


def test_decimals_that_somebody_asked_for(target: Path) -> None:
    fields = RANGE + '<output name="half" data-places="1"></output><output name="n"></output>'
    page(target, BODY.format(fields), work=lambda n: {"twice": 2.0 * n, "half": n / 2})
    assert _table(target)["rows"] == [[2.0, 0.5], [4.0, 1.0], [6.0, 1.5]]


def test_work_that_fails_for_one_value(target: Path) -> None:
    with pytest.raises(ZeroDivisionError) as failed:
        page(target, BODY.format(RANGE), work=lambda n: {"twice": 1 // (n - 2)})
    assert failed.value.__notes__ == ["This happened in work() for n=2."]


def test_a_result_that_work_goes_on_changing(target: Path) -> None:
    so_far: list[int] = []

    def work(n: int) -> dict[str, Any]:
        so_far.append(n)
        return {"twice": 2 * n, "so_far": so_far}

    page(target, BODY.format(RANGE), work=work)
    assert _table(target)["rows"] == [[2, [1]], [4, [1, 2]], [6, [1, 2, 3]]]


@pytest.mark.parametrize(
    ("headline", "title"),
    [
        ('Order <output name="twice"></output> <b data-when="late">too late</b> now', "Order now"),
        ('<output name="twice"></output>', "page"),
    ],
)
def test_the_title_says_what_always_holds(target: Path, headline: str, title: str) -> None:
    page(target, f"<main><h1>{headline}</h1>{RANGE}</main>", work=_twice)
    assert f"<title>{title}</title>" in target.read_text(encoding="utf-8")


SOLD = pd.DataFrame({"town": ["Bern", "Bern", "Genf"], "n": [1, 2, 3]})


def test_the_labels_of_a_table_stay(target: Path) -> None:
    records = {
        "towns": SOLD.groupby("town").sum(),
        "labelled": pd.DataFrame({"n": [1]}, index=["Bern"]),
        "some": SOLD[SOLD.n > 2],
    }
    page(target, "<main><h1>A</h1></main>", records=records)
    assert _block(target, "towns") == [{"town": "Bern", "n": 3}, {"town": "Genf", "n": 3}]
    assert _block(target, "labelled") == [{"index": "Bern", "n": 1}]
    assert _block(target, "some") == [{"town": "Genf", "n": 3}]


@pytest.mark.parametrize(
    ("record", "named"),
    [
        (pd.DataFrame({"n": [1, None]}), "not JSON compliant"),
        (pd.DataFrame([[1, 2]], columns=["n", "n"]), "Two columns have the same name"),
        (SOLD.set_index("town").n, "Several values have the same label"),
        ([12345678901234567], "A browser would round 12345678901234567"),
    ],
)
def test_a_record_that_would_lose_something(target: Path, record: Any, named: str) -> None:
    with pytest.raises(ValueError, match=f"The record sold cannot be put in: .*{named}"):
        page(target, "<main><h1>A</h1></main>", records={"sold": record})


def test_sources_given_twice(target: Path) -> None:
    given = {"c1": {"says": "Yes"}}
    with pytest.raises(ValueError, match="Give the sources once"):
        page(target, "<main><h1>A</h1></main>", records={"sources": given}, sources=given)
