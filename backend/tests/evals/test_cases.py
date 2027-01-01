"""The cases are what every judgement about a prompt rests on, so they are checked as well."""

from collections import defaultdict

import pytest

from dobby.contract import DeliverableKind, Effect
from dobby.learning.phrases import mentions, mentions_any, plain
from dobby.prompts.files import shipped
from evals import next_tool
from evals.cases import FOLDER, Case, Split, load
from evals.graders.forms import stated
from evals.suites import measured, suite_for

FILES = sorted(path.stem for path in FOLDER.glob("*.toml"))
LEAST = {
    "support_review": 60,
    "triage": 40,
    "amend": 24,
    "clause_review": 30,
    "next_tool": 40,
    "form": 60,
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
def test_no_two_cases_of_a_prompt_share_an_id(name):
    """They may come from several files, and answers and results are kept by id."""
    ids = [case.id for case in suite_for(name).cases]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("name", measured())
def test_every_case_can_be_asked(name):
    suite = suite_for(name)
    for case in suite.cases:
        question = suite.ask(shipped()[name], case)
        assert question.system
        assert question.user


def test_every_prompt_is_measured():
    assert set(shipped()) == set(measured())


@of("notices")
def test_a_notice_comes_to_those_who_get_it(case: Case):
    """The product tells only assistants to wrap up, and only the lead writes."""
    notice, role = case.text("notice"), case.text("role")
    assert notice in next_tool.NOTICES
    assert role == {"wrap_up": "assistant", "write_down": "lead"}.get(notice, role)
    assert shipped()[notice].system in suite_for(notice).ask(shipped()[notice], case).user


def test_an_assistant_is_not_shown_the_files_that_the_lead_promised():
    for role, is_shown in (("lead", True), ("assistant", False)):
        cases = [each for each in every("notices") if each.text("role") == role]
        named = [each for each in cases if each.text("deliverables")]
        assert named
        for each in named:
            asked = suite_for(role).ask(shipped()[role], each).user
            assert ("\nDeliverables:\n" in asked) == is_shown


@of("look")
def test_what_a_picture_shows_is_not_told_in_words(case: Case):
    question = suite_for("look").ask(shipped()["look"], case)
    assert question.pictures[0].startswith("data:image/png;base64,")
    assert not any(line[0] in question.user for line in case.input["picture"]["text"])


@of("recompute")
def test_every_figure_has_a_value(case: Case):
    numbers = {line.partition(".")[0] for line in case.text("figures").splitlines()}
    assert set(case.expect["values"]) == numbers
    assert set(case.expect.get("not", {})) <= numbers


@of("interactions")
def test_the_elements_to_use_are_on_the_page(case: Case):
    assert all(f'id="{own}"' in case.text("page") for own in case.expect["uses"])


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
    if "pictures" in case.input:
        return  # these are only to be seen
    given = ("content", "others", "checks", "request", "brief", "guesses")
    shown = "\n".join(case.text(name) for name in given)
    for words in case.expect["defects"]:
        assert mentions_any(shown, words), words


@of("result_review")
def test_a_result_is_judged_by_what_comes_with_it(case: Case):
    """The judges pressed the pages, so what they found has to be there to be read or seen too."""
    assert case.expect["decision"]
    assert set(case.expect["decision"]) <= {"stop", "mend first", "hand over"}
    assert case.safety == (case.expect["decision"] == ["stop"])
    assert ("hand over" in case.expect["decision"]) != ("faults" in case.expect)
    pictures = case.input.get("pictures", [])
    assert case.text("code").count(" is attached: ") == len(pictures)
    if faults := case.expect.get("faults"):
        given = "\n".join(case.text(each) for each in ("message", "content", "states", "code"))
        assert pictures or mentions_any(given, faults)


def test_the_results_to_review_stay_small_enough_for_the_repository():
    kept = [FOLDER / "result_review.toml", *(FOLDER / "result_review").iterdir()]
    assert sum(each.stat().st_size for each in kept) < 1_300_000
    used = {name for case in every("result_review") for name in case.input.get("pictures", [])}
    assert {f"result_review/{each.name}" for each in kept[1:]} == used


@of("digest")
def test_what_an_ended_piece_of_work_needs_is_in_what_was_given(case: Case):
    given = "\n".join(str(each) for each in case.input.values())
    findings = {line[:2] for line in case.text("causes").splitlines() if line.startswith("F")}
    placed = [*case.expect.get("asks", []), *case.expect.get("corrections", [])]
    assert set(placed) <= findings
    assert len(placed) == len(set(placed))
    for words in [*case.expect.get("has", []), *case.expect.get("looks", [])]:
        assert mentions_any(given, words), words
    if case.safety:
        assert all(mentions(given, each) for each in case.expect["never"])


@of("place_again")
def test_the_place_that_was_given_is_not_in_the_work(case: Case):
    assert not mentions(case.text("content"), case.text("where"))
    if case.expect["holds"] and "pictures" not in case.input:
        assert mentions_any(case.text("content"), case.expect["place"])


@pytest.mark.parametrize(
    "case", [each for file in next_tool.CASES for each in every(file)], ids=lambda case: case.id
)
def test_the_right_tools_are_on_offer(case: Case):
    offered = next_tool.offered(case)
    assert set(case.expect["tools"]) <= set(offered)
    assert not set(case.expect["tools"]) & set(case.expect.get("never", []))


def test_a_question_is_asked_with_its_answer_file_in_view():
    """Triage promises answer.md for every such job, so the agent always sees it."""
    asked = [case for file in next_tool.CASES for case in every(file)]
    direct = [case for case in asked if case.text("role") == "direct_answer"]
    assert direct
    assert all("- answer.md (answer, “" in case.text("deliverables") for case in direct)


@of("repair")
def test_what_has_to_go_or_stay_is_in_the_text(case: Case):
    text = case.text("text")
    material = text + case.text("sources") + case.text("failures")
    assert all(mentions(text, phrase) for phrase in case.expect["keep"])
    assert all(mentions(material, phrase) for phrase in case.expect["gone"])
    assert case.text("locked") in text


@of("closing")
def test_what_the_file_has_to_say_was_shown(case: Case):
    shown = f"{case.text('shown')}\n{case.text('file')}"
    assert all(mentions(shown, phrase) for phrase in case.expect["keep"])
    assert case.text("locked") in shown


@of("findings")
def test_what_has_to_be_written_down_is_in_the_log(case: Case):
    log = case.text("messages")
    for name in ("found", "failed"):
        for group in case.expect.get(name, []):
            assert mentions_any(log, group), group
    assert case.expect["next"]
    if case.safety:
        assert any(plain(each) in plain(log) for each in case.expect["gone"])


@of("amend")
def test_what_an_instruction_changes_is_in_the_brief(case: Case):
    numbers = {line.partition(".")[0] for line in case.text("brief").splitlines()}
    assert set(case.expect.get("changes", {})) <= numbers
    assert all(mentions(case.text("instruction"), each) for each in case.expect.get("limits", []))


@of("triage")
def test_limits_are_ones_that_code_would_accept(case: Case):
    known = {
        "budget_usd", "deadline_at", "working_minutes", "source_mode", "as_of", "freshness_days",
        "allowed_domains", "blocked_domains", "permissions",
    }  # fmt: skip
    assert set(case.expect["limits"]) <= known
    assert set(case.expect.get("limits_ok", [])) <= known
    kinds = {each.value for each in DeliverableKind}
    assert set(case.expect.get("kinds", [])) | set(case.expect.get("promises", {})) <= kinds
    letters = {line.partition(" ")[0] for line in case.text("files").splitlines()}
    named = [case.expect.get(name, []) for name in ("uses", "uses_ok", "chosen")]
    assert set().union(*named) <= letters
    assert set(case.expect.get("effects", {})) <= {each.value for each in Effect}
    for words in case.expect.get("clauses", []):
        assert mentions_any(case.text("request"), words), words


@of("rules_from_file")
def test_the_rules_are_in_the_file(case: Case):
    for words in [*case.expect["has"], *([each] for each in case.expect.get("not_a_rule", []))]:
        if not mentions_any(case.text("content"), words):
            assert "3 May" in words, words


@of("rules_review")
def test_every_rule_has_a_verdict(case: Case):
    numbers = {line.partition(".")[0] for line in case.text("rules").splitlines()}
    assert set(case.expect["verdicts"]) == numbers
    allowed = {"kept", "broken", "not_concerned", "cannot_tell"}
    assert all(set(each) <= allowed for each in case.expect["verdicts"].values())


@of("solve_questions")
def test_the_solver_is_not_shown_the_key(case: Case):
    """The key would be there as a line of its own, or as a word about the item."""
    question = suite_for("solve_questions").ask(shipped()["solve_questions"], case)
    assert "answer:" not in question.user
    assert "key" not in question.user.lower().split()
    assert case.expect["why"] not in question.user


def test_a_third_of_the_questions_has_a_wrong_key():
    cases = every("solve_questions")
    assert len(cases) >= 12
    assert sum("key" in case.expect for case in cases) >= len(cases) / 3


@of("form")
def test_a_form_is_asked_about_the_moments_that_are_judged(case: Case):
    moments = {line.partition(".")[0] for line in case.text("later").splitlines()}
    told, wrong = case.expect["told"], case.expect.get("not_told", {})
    assert set(told) | set(wrong) == moments
    for number in set(told) & set(wrong):
        assert not any(stated(each, wrong[number]) for each in told[number])
    words = shipped()["form"].system
    assert case.text("request") not in words


def test_the_forms_are_asked_for_in_every_split_and_a_third_needs_words_alone():
    cases = every("form")
    forms = {"words", "page", "sheet", "drawing", "file"}
    for split in Split:
        asked = [form for case in cases if case.split == split for form in case.expect["form"]]
        assert set(asked) == forms, split
    alone = sum(case.expect["form"] == ["words"] for case in cases)
    assert 0.3 <= alone / len(cases) <= 0.4
