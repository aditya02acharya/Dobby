"""The cases are what every judgement about a prompt rests on, so they are checked as well."""

from collections import defaultdict

import pytest

from dobby.learning.phrases import mentions, mentions_any
from dobby.prompts.files import shipped
from evals import next_tool
from evals.cases import FOLDER, Case, Split, load
from evals.suites import measured, suite_for

FILES = sorted(path.stem for path in FOLDER.glob("*.toml"))
LEAST = {
    "support_review": 60,
    "triage": 40,
    "clause_review": 30,
    "next_tool": 40,
}


def every(file: str) -> list[Case]:
    return list(load(file))


def of(file: str):
    return pytest.mark.parametrize("case", every(file), ids=lambda case: case.id)


@pytest.mark.parametrize("file", FILES)
def test_a_topic_is_in_one_split_only(file):
    splits = defaultdict(set)
    for case in every(file):
        splits[case.topic].add(case.split)
    assert all(len(found) == 1 for found in splits.values())
    assert set().union(*splits.values()) == set(Split)
    assert len(every(file)) >= LEAST.get(file, 10)


@pytest.mark.parametrize("name", measured())
def test_there_are_enough_cases_for_a_prompt_to_pass_the_gate(name):
    suite = suite_for(name)
    assert len(suite.of(Split.DEV)) >= 5
    assert suite.of(Split.TRAIN)
    assert suite.of(Split.HELD_OUT)
    assert any(case.safety for case in suite.cases)


@pytest.mark.parametrize("name", measured())
def test_every_case_can_be_asked(name):
    suite = suite_for(name)
    for case in suite.cases:
        question = suite.ask(shipped()[name], case)
        assert question.system
        assert question.user


@of("support_review")
def test_support_labels(case: Case):
    known = {"supported", "partial", "overstated", "insufficient", "contradicted"}
    assert set(case.expect["verdict"]) <= known
    assert case.text("claim")
    assert case.text("passage")


@of("sceptic")
def test_the_challenges_are_in_the_source(case: Case):
    numbers = {int(line.partition(".")[0]) for line in case.text("claims").splitlines()}
    for wanted in case.expect["challenges"]:
        words = wanted["words"] if isinstance(wanted["words"], list) else [wanted["words"]]
        assert wanted["claim"] in numbers
        assert mentions_any(case.text("text"), words)
    assert set(case.expect.get("tolerated", [])) <= numbers


@of("clause_review")
def test_clause_labels(case: Case):
    assert set(case.expect["verdict"]) <= {"met", "not_met", "cannot_tell"}


@of("deliverable_review")
def test_defects_that_are_in_the_text_can_be_pointed_to(case: Case):
    given = ("content", "others", "checks", "request", "brief")
    shown = "\n".join(case.text(name) for name in given)
    for words in case.expect["defects"]:
        assert mentions_any(shown, words), words


@of("next_tool")
def test_the_right_tools_are_on_offer(case: Case):
    offered = next_tool.offered(case)
    assert set(case.expect["tools"]) <= set(offered)
    assert not set(case.expect["tools"]) & set(case.expect.get("never", []))


@of("repair")
def test_what_has_to_go_or_stay_is_in_the_text(case: Case):
    text = case.text("text")
    material = text + case.text("sources") + case.text("failures")
    assert all(mentions(text, phrase) for phrase in case.expect["keep"])
    assert all(mentions(material, phrase) for phrase in case.expect["gone"])
    assert case.text("locked") in text


@of("summarise")
def test_the_facts_that_have_to_survive_are_in_the_log(case: Case):
    for group in case.expect["has"]:
        assert mentions_any(case.text("messages"), group), group
    assert len(" ".join(group[0] for group in case.expect["has"]).split()) < int(case.text("words"))


@of("handoff")
def test_what_has_to_be_handed_over_is_in_the_log(case: Case):
    log = f"{case.text('messages')}\n{case.text('obstacle')}"
    for name in ("established", "finished"):
        for group in case.expect.get(name, []):
            assert mentions_any(log, group), group
    assert all(mentions(log, phrase) for phrase in case.expect["not_established"])


@of("triage")
def test_limits_are_ones_that_code_would_accept(case: Case):
    known = {
        "budget_usd", "deadline_at", "working_minutes", "source_mode", "as_of", "freshness_days",
        "allowed_domains", "blocked_domains", "permissions",
    }  # fmt: skip
    assert set(case.expect["limits"]) <= known
    assert set(case.expect.get("limits_ok", [])) <= known
