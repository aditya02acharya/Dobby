"""What an agent is offered, and how it is described."""

from dataclasses import replace

import pytest
from pydantic import BaseModel

from dobby.contract import Permission, SourceMode, StrandRole, Verb
from dobby.core.tokens import json_tokens
from dobby.engine.assembly import built_in_tools
from dobby.tools.schema import short_schema
from dobby.tools.toolbox import Toolbox, spec_tokens

LARGE = 128_000


@pytest.fixture
def offered(services, context):
    def names(window: int = LARGE, **limits) -> set[str]:
        box = Toolbox.for_agent(
            built_in_tools(services), context(**limits), services.prompts, "m", window
        )
        assert [spec.name for spec in box.specs] == sorted(box.by_name)
        assert not set(box.left_out) & set(box.by_name)
        return set(box.by_name)

    return names


def test_the_lead_has_everything_the_limits_allow(offered) -> None:
    assert {"search_web", "write_deliverable", "open_point", "submit", "run_code"} <= offered()


def test_only_supplied_files_means_no_web(offered) -> None:
    names = offered(source_mode=SourceMode.SUPPLIED_ONLY)
    assert not names & {"search_web", "open_page"}
    assert {"read_file", "read_source", "cite"} <= names


def test_what_is_forbidden_is_not_offered(offered) -> None:
    allowed = dict.fromkeys(Verb, Permission.DENY) | {
        Verb.INSPECT: Permission.ALLOW,
        Verb.DRAFT: Permission.ALLOW,
    }
    assert not offered(permissions=allowed) & {"propose_email", "propose_request"}


def test_an_assistant_reads_and_reports_only(offered) -> None:
    names = offered(role=StrandRole.ASSISTANT)
    assert {"search_web", "open_page", "read_source", "cite", "submit"} <= names
    assert not names & {
        "write_deliverable", "edit_deliverable", "register_file", "open_point", "propose_email",
        "propose_request", "run_code",
    }  # fmt: skip


@pytest.mark.parametrize("has_look", [False, True])
def test_a_small_window_gets_the_tools_it_needs_most(services, context, has_look) -> None:
    ctx = replace(context(), has_look=has_look)
    box = Toolbox.for_agent(built_in_tools(services), ctx, services.prompts, "m", 8_192)
    room = 0.35 * 8_192
    assert sum(map(spec_tokens, box.specs)) <= room
    needed = {
        "submit", "recall", "write_deliverable", "read_file", "list_files", "search_web",
        "open_page", "cite", "read_source", "open_point",
    }  # fmt: skip
    assert needed | {"edit_deliverable"} <= set(box.by_name), "the closing steps correct with it"
    assert "browse_local" in box.left_out
    # So that a sentence more in one of them does not take away a tool without anybody noticing.
    spare = room - sum(spec_tokens(spec) for spec in box.specs if spec.name in needed)
    assert spare >= 380


def test_a_small_window_can_build_what_only_a_program_can_make(services, context) -> None:
    tools = built_in_tools(services)

    def offered(**facts: bool) -> set[str]:
        ctx = replace(context(), to_build=True, **facts)
        return set(Toolbox.for_agent(tools, ctx, services.prompts, "m", 8_192).by_name)

    hands_over = {"read_file", "run_code", "register_file", "submit", "recall"}
    evidence = {"search_web", "open_page", "cite", "write_deliverable"}
    assert hands_over | evidence <= offered()
    assert hands_over | {"reproduce", "write_deliverable", "cite"} <= offered(to_change=True)


def test_every_description_says_something(services, context) -> None:
    box = Toolbox.for_agent(built_in_tools(services), context(), services.prompts, "m", LARGE)
    assert all(len(spec.description) > 30 for spec in box.specs)


class Part(BaseModel):
    title: str
    size: int | None = None


class Whole(BaseModel):
    """`title` is an argument here, and a keyword of JSON schema elsewhere."""

    title: str
    parts: list[Part] = []


class Tree(BaseModel):
    children: list[Tree] = []


def test_short_schemas_say_the_same() -> None:
    assert short_schema(Whole.model_json_schema()) == {
        "description": Whole.__doc__,
        "type": "object",
        "required": ["title"],
        "properties": {
            "title": {"type": "string"},
            "parts": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["title"],
                    "properties": {"title": {"type": "string"}, "size": {"type": "integer"}},
                },
            },
        },
    }


def test_a_recursive_schema_is_left_as_it_is() -> None:
    assert short_schema(Tree.model_json_schema()) == Tree.model_json_schema()


@pytest.mark.parametrize(
    "properties",
    [
        {"anything": True},
        {"map": {"type": "object", "patternProperties": {"^x": {"$ref": "#/$defs/Part"}}}},
        {"part": {"$ref": "#/definitions/Part"}},
    ],
)
def test_unusual_schemas_of_other_systems_stay_whole(properties) -> None:
    schema = {"type": "object", "properties": properties, "$defs": {"Part": {"type": "string"}}}
    short = short_schema(schema)
    assert short["properties"] == properties
    assert "$defs" in short or "$ref" not in str(short)


def test_short_schemas_are_shorter(tools) -> None:
    for tool in tools.values():
        full = tool.schema.model_json_schema()
        assert json_tokens(short_schema(full)) < json_tokens(full)
