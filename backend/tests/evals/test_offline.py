"""Answers that come from somewhere else than a gateway, and prompt files on disk."""

import json
import re
from datetime import UTC, datetime

import pytest

from dobby.core.errors import Invalid
from dobby.prompts.files import shipped
from evals import candidates, cli, results
from evals.grading import Grade
from evals.offline import export, grade, public_id
from evals.runner import Result, Run
from evals.suites import measured, suite_for

NAME = "support_review"


def ids(case_id: str) -> str:
    suite = suite_for(NAME)
    return next(public_id(suite, case) for case in suite.cases if case.id == case_id)


def say(capsys, *arguments: str) -> tuple[int | str | None, str]:
    try:
        cli.main(list(arguments))
        code = 0
    except SystemExit as end:
        code = end.code
    return code, capsys.readouterr().out


@pytest.mark.parametrize("name", measured())
def test_what_is_exported_is_all_the_model_would_see_and_nothing_more(name):
    suite = suite_for(name)
    lines = [json.loads(line) for line in export(suite, shipped()[name], suite.cases)]
    assert {line["id"] for line in lines} == {public_id(suite, case) for case in suite.cases}
    for line in lines:
        assert set(line) - {"pictures"} == {"id", "system", "user", "answer"}
        assert line["system"]
        assert re.fullmatch(r"q-[0-9a-f]{10}", line["id"]), "a telling name would be a hint"
    assert [line["id"] for line in lines] != [public_id(suite, case) for case in suite.cases]


def test_answers_are_graded_in_whatever_way_they_were_written(tmp_path):
    path = tmp_path / "answers.jsonl"
    fenced = '```json\n{"missing": "", "verdict": "contradicted"}\n```'
    lines: list[tuple[str, object]] = [
        ("cranes-paraphrase", {"missing": "", "verdict": "supported"}),
        ("cranes-number", f"Sure:\n{fenced}"),
        ("cranes-scope", "It is fine."),
        ("cranes-sum", {"missing": "", "verdict": "maybe"}),
    ]
    text = "\n".join(json.dumps({"id": ids(name), "answer": answer}) for name, answer in lines)
    path.write_text(f"{text}\n\n")
    found = {result.case: result for result in grade(suite_for(NAME), path)}
    assert [found[name].passed for name, _ in lines] == [True, True, False, False]
    assert "no usable answer" in found["cranes-scope"].feedback
    assert "verdict" in found["cranes-sum"].feedback


def test_separators_inside_an_answer_do_not_end_the_line(tmp_path):
    path = tmp_path / "answers.jsonl"
    said = {"missing": "one\u2028two\x85three", "verdict": "supported"}
    line = json.dumps({"id": ids("cranes-paraphrase"), "answer": said}, ensure_ascii=False)
    path.write_text(line, encoding="utf-8")
    [found] = grade(suite_for(NAME), path)
    assert found.passed


def test_a_file_that_cannot_be_read_is_named(tmp_path):
    with pytest.raises(Invalid, match=r"nothing\.jsonl cannot be read"):
        grade(suite_for(NAME), tmp_path / "nothing.jsonl")
    (tmp_path / "binary").write_bytes(b"\xff\xfe\x00")
    with pytest.raises(Invalid, match="binary cannot be read"):
        grade(suite_for(NAME), tmp_path / "binary")


def test_results_of_the_same_second_are_all_kept(tmp_path):
    runs = [Run(NAME, "1", by, [], datetime(2026, 12, 30, tzinfo=UTC)) for by in ("a", "b", "c")]
    paths = [results.save(run, tmp_path) for run in runs]
    assert [results.load(path).model for path in paths] == ["a", "b", "c"]


def test_half_a_character_in_an_answer_does_not_lose_the_run(tmp_path):
    case = suite_for(NAME).cases[0]
    said = Result.of(case, Grade(0.0, passed=False), "broken \ud800")
    run = Run(NAME, "1", "a", [said], datetime(2026, 12, 30, tzinfo=UTC))
    assert results.load(results.save(run, tmp_path)).results == [said]
    assert results.load(results.save_as(run, tmp_path / "a.json")).results == [said]


@pytest.mark.parametrize(
    "text",
    [
        "not JSON",
        '{"id": "cranes-sum", "answer": {}}',  # the id that is exported is another one
        '{"id": "ID"}',
        '{"id": "ID", "answer": "x"}\n{"id": "ID", "answer": "y"}',
    ],
)
def test_a_file_that_makes_no_sense_is_refused_with_the_line(tmp_path, text):
    path = tmp_path / "answers.jsonl"
    path.write_text(text.replace("ID", ids("cranes-sum")))
    with pytest.raises(Invalid, match="Line"):
        grade(suite_for(NAME), path)


def test_a_tournament_without_any_gateway(tmp_path, capsys):
    """Export both wordings, let others answer, grade, and apply the gate."""
    original = shipped()[NAME]
    changed = original.with_body(original.body.replace("Decide whether", "Judge whether"), "2")
    candidate = str(candidates.write(changed, tmp_path))
    for split in ("dev", "held_out"):
        assert say(capsys, "export", NAME, "--split", split)[1]
    _, exported = say(capsys, "export", NAME, "--candidate", candidate)
    assert "Judge whether" in exported

    verdicts = {case.id: case.expect["verdict"][0] for case in suite_for(NAME).cases}
    answers = tmp_path / "answers.jsonl"
    saved = {}
    for side in ("baseline", "candidate"):
        lines = []
        for name, right in verdicts.items():
            overlooked = side == "baseline" and right == "contradicted"
            verdict = "insufficient" if overlooked else right
            lines.append(
                json.dumps({"id": ids(name), "answer": {"missing": "", "verdict": verdict}})
            )
        answers.write_text("\n".join(lines))
        arguments = ["grade", NAME, str(answers), "--by", "helper", "--out", str(tmp_path / side)]
        if side == "candidate":
            arguments += ["--candidate", candidate]
        assert say(capsys, *arguments)[0] == 0
        [saved[side]] = (tmp_path / side).iterdir()
    assert results.load(saved["candidate"]).version == candidates.version_of(changed.body)
    code, text = say(capsys, "compare", str(saved["baseline"]), str(saved["candidate"]))
    assert code == 0
    assert "passes the gate" in text
    code, text = say(capsys, "compare", str(saved["candidate"]), str(saved["baseline"]))
    assert code == 1
    assert "does not pass" in text


def test_a_candidate_has_a_version_of_its_own(tmp_path):
    original = shipped()[NAME]
    changed = original.with_body(original.body.replace("Decide", "Judge"), original.version)
    found = candidates.read(candidates.write(changed, tmp_path), NAME)
    assert found.version == candidates.version_of(found.body) != original.version
    by_hand = candidates.write(original.with_body(changed.body, "2"), tmp_path)
    assert candidates.read(by_hand, NAME) == found, "another version 2 may be stored already"
    with pytest.raises(Invalid, match="cannot be read"):
        candidates.read(tmp_path / "nothing.md", NAME)


def test_mistakes_on_the_command_line_are_answered_in_a_sentence(capsys):
    code, _ = say(capsys, "export", "nothing")
    assert "nothing" in str(code)
    assert say(capsys, "run", NAME, "--model", "x", "--max-usd", "-1")[0] == 2
