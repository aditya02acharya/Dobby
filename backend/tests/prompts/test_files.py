import re
from pathlib import Path

import pytest

from dobby.prompts.files import parse, shipped
from dobby.prompts.registry import render
from dobby.prompts.template import BadPrompt

PROMPT = """---
name: judge
version: 3
purpose: Judge.
inputs: claim, passage
---
Judge the claim.
=== user ===
{{claim}} / {{passage}}
"""


def test_instructions_and_material_go_into_different_messages():
    rendered = render(parse(PROMPT), {"claim": "A", "passage": "B"})
    assert (rendered.text, rendered.version) == ("Judge the claim.", "3")
    assert rendered.messages() == [{"role": "user", "content": "A / B"}]


@pytest.mark.parametrize(
    ("values", "named"),
    [({"claim": "A"}, "missing: passage"), ({"claim": "", "passage": "", "x": ""}, "unknown: x")],
)
def test_wrong_inputs_are_an_error_and_not_a_gap_in_the_prompt(values, named):
    with pytest.raises(BadPrompt, match=named):
        render(parse(PROMPT), values)


@pytest.mark.parametrize(
    "broken",
    [
        PROMPT.replace("inputs: claim, passage", "inputs: claim"),
        PROMPT.replace("inputs: claim, passage", "inputs: claim, passage, date"),
        PROMPT.replace("version: 3\n", ""),
        PROMPT.replace("version: 3", "version: 3/../4"),
        PROMPT.replace("---\n", "", 1),
        PROMPT.replace("Judge the claim.\n", ""),
    ],
)
def test_a_file_that_does_not_fit_together_is_refused(broken):
    with pytest.raises(BadPrompt):
        parse(broken)


def test_other_words_must_use_the_same_inputs():
    prompt = parse(PROMPT)
    changed = prompt.with_body("Be strict.\n=== user ===\n{{passage}} {{claim}}", "4")
    assert (changed.version, changed.system) == ("4", "Be strict.")
    assert parse(PROMPT).with_body(changed.body, "5").body == changed.body
    with pytest.raises(BadPrompt, match="passage"):
        prompt.with_body("Be strict. {{claim}}", "4")


def test_other_words_cannot_move_a_source_into_the_instructions():
    with pytest.raises(BadPrompt, match="into the instructions: passage"):
        parse(PROMPT).with_body("Judge {{passage}}.\n=== user ===\n{{claim}} {{passage}}", "4")


def test_text_from_outside_never_reaches_the_system_message():
    """What these inputs hold was written by somebody else, or by a model that read such text."""
    foreign = {"passage", "context", "text", "content", "messages", "record", "files", "claims"}
    for prompt in shipped().values():
        if not prompt.user:
            continue  # shown as a message as a whole
        used = set(re.findall(r"\{\{(\w+)\}\}", prompt.system))
        assert not used & foreign, prompt.name


# Only a model that may make pages is sent these. What one call of read_file returns bounds them.
_FOR_LARGE_ONES = {"form": 5_000, "page_reference": 12_000, "drawing": 12_000}


def test_every_prompt_that_ships_is_short_enough_for_small_models():
    for prompt in shipped().values():
        most = _FOR_LARGE_ONES.get(prompt.name, 4_000)
        assert len(prompt.system) <= most, f"{prompt.name}: {len(prompt.system)}"


def test_the_example_of_the_guide_is_the_one_that_the_sandbox_is_tried_with():
    """Word for word, so that the guide cannot promise what the tools no longer do."""
    example = Path(__file__).parents[3] / "sandbox" / "tests" / "service" / "example.py"
    first = shipped()["page_reference"].system.partition("```python\n")[2].partition("```")[0]
    assert first == example.read_text(encoding="utf-8")
