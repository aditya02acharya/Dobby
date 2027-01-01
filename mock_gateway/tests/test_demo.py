"""The demonstration models, driven by a stand-in engine whose words differ from Dobby's.

They must find their way by the tools on offer and by what the results hold: an address, a source
number, a citation marker. The real engine plays the same job in Dobby's own tests.
"""

import json
from dataclasses import dataclass, field
from typing import Any

import pytest
from conftest import Client, chat

from mock_gateway.scenarios.demo import story

ANY = {"type": "object"}
EVERY_TOOL = (
    "search_web", "open_page", "cite", "record_conflict", "record_progress", "run_code",
    "register_file", "write_deliverable", "edit_deliverable", "read_file", "propose_email",
    "submit",
)  # fmt: skip
JOB = "<request>\nWrite a briefing on the electric buses of Velmora, with a workbook.\n</request>"
QUESTION = "<request>\nHow many electric buses run in Velmora?\n</request>"
FLEET = "\n".join(
    f"2026-Q3 ; {depot} ; {fleet} ; {delivered} ; {running}"
    for depot, fleet, delivered, running in [
        ("Kestrel Road", 120, 72, 72), ("Harrow Lane", 110, 40, 24), ("Millgate", 80, 8, 8)
    ]
)  # fmt: skip


@dataclass
class World:
    """Answers tool calls in its own words, and remembers what was called."""

    client: Client
    tools: tuple[str, ...] = EVERY_TOOL
    broken: tuple[str, ...] = ()  # tools that always fail
    files: tuple[str, ...] = ("Bus briefing.md",)  # as this engine lists them
    made: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    claims: int = 0

    def result(self, tool: str, arguments: dict[str, Any]) -> str:
        self.made.append((tool, arguments))
        if tool in self.broken:
            return "That did not work."
        match tool:
            case "search_web":
                found = self.client.http.get(
                    "/search", params={"q": arguments["query"], "format": "json"}
                ).json()
                return " | ".join(f"{hit['title']} <{hit['url']}>" for hit in found["results"])
            case "open_page":
                if arguments["url"] not in self.sources:
                    self.sources.append(arguments["url"])
                number = self.sources.index(arguments["url"]) + 1
                text = FLEET if arguments["url"].endswith(".csv") else "(the page)"
                return f"Kept as source {number} of this job.\n{text}"
            case "cite":
                self.claims += 1
                return f"Write [^c{self.claims}] behind it."
            case "run_code":
                wrote = "fleet-workbook.xlsx" if "book.save" in arguments["code"] else "nothing"
                return f"Finished without an error. New: {wrote}"
        return "Done."

    def names(self) -> list[str]:
        return [tool for tool, _ in self.made]

    def play(self, said: str, steps: int = 40) -> list[dict[str, Any]]:
        """Until the model hands in or stops calling. Returns the conversation."""
        listed = "\n".join(f"* {name}: to be written" for name in self.files)
        messages: list[dict[str, Any]] = [{"role": "user", "content": f"{said}\nFiles:\n{listed}"}]
        return self.go_on(messages, steps)

    def go_on(self, messages: list[dict[str, Any]], steps: int = 40) -> list[dict[str, Any]]:
        tools = [
            {"type": "function", "function": {"name": name, "parameters": ANY}}
            for name in self.tools
        ]
        for _ in range(steps):
            body = chat("demo/lead") | {"messages": messages, "tools": tools}
            message = self.client.chat(body).json()["choices"][0]["message"]
            messages.append(message)
            calls = message.get("tool_calls") or []
            for call in calls:
                name = call["function"]["name"]
                text = self.result(name, json.loads(call["function"]["arguments"]))
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": text})
            if not calls or any(call["function"]["name"] == "submit" for call in calls):
                return messages
        raise AssertionError(f"It did not come to an end: {self.names()}")


def written(world: World, tool: str = "write_deliverable") -> dict[str, Any]:
    return next(arguments for name, arguments in world.made if name == tool)


def test_the_whole_job_is_played_by_what_the_results_hold(client: Client) -> None:
    world = World(client)
    messages = world.play(JOB)
    names = world.names()
    assert names[-1] == "submit"
    assert names.count("open_page") == 5 and names.count("cite") == 7
    for early, late in [
        ("search_web", "open_page"), ("open_page", "cite"), ("cite", "record_conflict"),
        ("run_code", "register_file"), ("register_file", "write_deliverable"),
        ("write_deliverable", "read_file"), ("read_file", "submit"),
    ]:  # fmt: skip
        assert names.index(early) < names.index(late), names
    briefing = written(world)["text"]
    assert briefing.count("[^c") == 7 and story.UNFINISHED in briefing
    assert "propose_email" not in names, "nothing goes out before the checks have had their say"
    workbook = next(
        a["code"] for name, a in world.made if name == "run_code" and "book" in a["code"]
    )
    assert "('Harrow Lane', 110, 40, 24)" in workbook, "the figures come from the page it opened"

    # The engine sends the work back, quoting what a check found.
    messages.append({"role": "user", "content": "A check objects: “TODO” is still in the text."})
    world.go_on(messages)
    after = world.names()[len(names) :]
    assert after == ["cite", "edit_deliverable", "propose_email", "submit"]
    edit = written(world, "edit_deliverable")
    assert edit["passage"] == story.UNFINISHED and edit["replacement"].endswith("[^c8]")
    assert written(world, "propose_email")["attachments"] == [{"filename": "Bus briefing.md"}]

    # Asked again, for whatever reason, it has nothing to add and hands in once more.
    messages.append({"role": "user", "content": "The email was approved and sent."})
    world.go_on(messages)
    assert world.names()[len(names) + len(after) :] == ["submit"]


def test_tools_that_are_not_offered_are_done_without(client: Client) -> None:
    few = ("search_web", "open_page", "cite", "write_deliverable", "submit")
    world = World(client, tools=few)
    world.play(JOB)
    assert set(world.names()) == set(few) and world.names()[-1] == "submit"
    assert "104 electric buses" in written(world)["text"]
    assert "no mail server" in written(world, "submit")["report"], "and it says what is missing"


@pytest.mark.parametrize("broken", ["search_web", "open_page", "cite"])
def test_a_tool_that_keeps_failing_is_given_up_and_nothing_is_made_up(
    client: Client, broken: str
) -> None:
    world = World(client, broken=(broken,))
    world.play(JOB)
    names = world.names()
    assert names[-1] == "submit"
    tries: dict[str, int] = {}
    for name, arguments in world.made:
        key = f"{name} {json.dumps(arguments, sort_keys=True)}"
        tries[key] = tries.get(key, 0) + 1
    assert max(tries.values()) <= 2, tries
    text = written(world)["text"]
    assert "nothing was looked up" in text and "104" not in text


def test_in_a_later_round_the_script_does_not_begin_again(client: Client) -> None:
    world = World(client)
    world.play(f"{JOB}\n\nEarlier rounds, by the numbers of what was said:\n- Round 1: i1")
    assert world.names() == ["submit"]


def test_a_question_gets_a_short_cited_answer(client: Client) -> None:
    world = World(client, files=("answer.md",))
    world.play(QUESTION)
    assert world.names() == [
        "search_web", "open_page", "open_page", "cite", "cite", "cite", "write_deliverable",
        "submit",
    ]  # fmt: skip
    answer = written(world)
    assert answer["filename"] == "answer.md"
    assert answer["text"].startswith("On 30 September 2026 the city auditor counted 104 electric")


@pytest.mark.parametrize("files", [("answer.md",), ("Bus briefing.md",)])
def test_another_request_is_told_first_that_it_cannot_be_done(
    client: Client, files: tuple[str, ...]
) -> None:
    world = World(client, files=files)
    world.play("<request>\nWhat is the capital of France?\n</request>\nTitle: Velmora")
    tool, arguments = world.made[0]
    assert tool == "record_progress"
    assert arguments["text"] == story.OTHER_REQUEST
    assert len(story.OTHER_REQUEST) <= 500, "the most that Dobby's tool takes"


# --- the parts that fill in a form -----------------------------------------------------------


def form(client: Client, model: str, said: str, **fields: Any) -> dict[str, Any]:
    properties = {name: kind for name, kind in fields.items()}
    schema = {"type": "object", "properties": properties, "required": list(properties)}
    wanted = {"type": "json_schema", "json_schema": {"name": "form", "schema": schema}}
    body = chat(model, said) | {"response_format": wanted}
    return json.loads(client.chat(body).json()["choices"][0]["message"]["content"])


TEXT, LIST = {"type": "string"}, {"type": "array"}
TRIAGE: dict[str, Any] = dict(
    mode=TEXT, title=TEXT, deliverables=LIST, clauses=LIST, open_points=LIST, limits=LIST
)
JUDGEMENT: dict[str, Any] = dict(seen=TEXT, quote=TEXT, verdict=TEXT, missing=TEXT)
SUPPORT: dict[str, Any] = dict(missing=TEXT, verdict=TEXT, narrower=TEXT)
BRIEFING = (
    "On 30 September 2026 the city auditor counted 104 electric buses in passenger "
    "service.[^c2] The forecast is high."
)


def test_a_request_is_read_as_a_question_or_as_a_job(client: Client) -> None:
    question = form(client, "demo/lead", QUESTION, **TRIAGE)
    assert (question["mode"], question["clauses"]) == ("direct", [])
    job = form(client, "demo/lead", JOB, **TRIAGE)
    assert job["mode"] == "substantial" and "demonstration" in job["title"]
    assert [each["kind"] for each in job["deliverables"]] == ["document", "spreadsheet"]
    assert len(job["clauses"]) == 2
    assert all(clause["words"] in JOB for clause in job["clauses"])
    receiver, *others = job["open_points"]
    assert receiver["changes"] == "recipient" and receiver["assumption"]
    assert receiver["options"] == [story.NO_RECEIVER], "the assumption is an answer already"
    assert [each["changes"] for each in others] == ["little"] * 3


def test_a_request_about_something_else_is_told_so_at_once(client: Client) -> None:
    other = "<request>\nReport how many penguins there are, with sources and a cost.\n</request>"
    job = form(client, "demo/lead", other, **TRIAGE)
    assert job["title"].startswith("Not your request: this demonstration knows only")
    assert job["clauses"] == [], "nobody said any of it"
    asked = [each["question"] for each in job["open_points"]]
    assert len(set(asked)) == 1 + len(story.CLAUSES), "Dobby asks the same thing only once"
    assert not [each for each in job["open_points"] if each["assumption"] in each["question"]]


@pytest.mark.parametrize(
    ("said", "receivers"),
    [
        ("[not answered yet] Until then: {assumed}", [story.CLERK]),
        ("Answer from Ann: The committee clerk", [story.CLERK]),
        (f"Answer from Ann: {story.NO_RECEIVER}", []),
        ("Answer from Ann: send it to bo@council.example.", ["bo@council.example"]),
    ],
)
def test_the_answer_about_the_email_is_followed(
    client: Client, said: str, receivers: list[str]
) -> None:
    world = World(client)
    said = said.format(assumed=story.RECEIVER_ASSUMED)
    messages = world.play(f"{JOB}\n- {story.RECEIVER_QUESTION} {said}")
    messages.append({"role": "user", "content": "A check objects: “TODO” is still in the text."})
    world.go_on(messages)
    sent = [arguments["to"] for name, arguments in world.made if name == "propose_email"]
    assert sent == ([receivers] if receivers else [])


@pytest.mark.parametrize(
    ("requirement", "verdict", "quote"),
    [
        (story.CLAUSES[0].text, "met", BRIEFING.partition(" The forecast")[0]),
        (story.CLAUSES[1].text, "not_met", ""),
        (story.EVERY_FIGURE_CITED.text, "met", BRIEFING.partition(" The forecast")[0]),
        ("The result is written in French", "cannot_tell", ""),
        ("It does all of this.\nRequest: A note on buses in Velmora", "met", None),
        ("It does all of this.\nRequest: A poem about the sea", "not_met", ""),
        ("It does all of this.\nRequest: A business plan for a bakery", "not_met", ""),
        ("It does all of this.\nRequest: The electric buses of Oslo", "not_met", ""),
        (
            "It does all of this.\nRequest: The buses of Velmora\nSaid afterwards, and it counts "
            "more:\nLater instruction: Add those of Oslo",
            "cannot_tell",
            "",
        ),
    ],
)
def test_the_reviewer_judges_by_what_is_in_the_result(
    client: Client, requirement: str, verdict: str, quote: str | None
) -> None:
    said = f"What is wanted: {requirement}\n\nThe result:\n<content>\n{BRIEFING}\n</content>"
    judged = form(client, "demo/reviewer", said, **JUDGEMENT)
    assert judged["verdict"] == verdict, judged
    assert quote is None or judged["quote"] == quote
    assert judged["quote"] in BRIEFING


def test_a_figure_without_a_citation_is_found(client: Client) -> None:
    bare = f"{BRIEFING} The programme costs €217 million."
    said = f"{story.EVERY_FIGURE_CITED.text}\n<content>\n{bare}\n</content>"
    judged = form(client, "demo/reviewer", said, **JUDGEMENT)
    assert (judged["verdict"], judged["quote"]) == ("not_met", "The programme costs €217 million.")


@pytest.mark.parametrize(
    ("claim", "verdict"),
    [
        ("104 electric buses ran in September 2026.", "supported"),
        ("105 buses ran.", "insufficient"),
    ],
)
def test_a_claim_is_supported_when_the_passage_has_its_numbers(
    client: Client, claim: str, verdict: str
) -> None:
    passage = "On 30 September 2026 there were 104 electric buses in passenger service"
    said = f"<claim>\n{claim}\n</claim>\n<passage>\n{passage}\n</passage>"
    assert form(client, "demo/reviewer", said, **SUPPORT)["verdict"] == verdict


def test_tools_of_somebody_else_are_called_as_asked(client: Client) -> None:
    """Dobby tries a model with a tool of its own before it trusts it with a job."""
    weather = {"type": "function", "function": {"name": "get_weather", "parameters": ANY}}
    clock = {"type": "function", "function": {"name": "get_time", "parameters": ANY}}
    body = chat("demo/lead", "Call get_weather for Lisbon and also get_time.")
    message = client.chat(body | {"tools": [weather, clock]}).json()["choices"][0]["message"]
    assert [call["function"]["name"] for call in message["tool_calls"]] == [
        "get_weather",
        "get_time",
    ]


def test_the_three_models_are_listed_as_what_they_are(client: Client) -> None:
    cards = {card["id"]: card for card in client.http.get("/v1/models").json()["data"]}
    for name in ("demo/lead", "demo/reviewer"):
        assert "Scripted, not a model" in cards[name]["description"]
        assert "tools" in cards[name]["supported_parameters"]
        assert float(cards[name]["pricing"]["prompt"]) > 0
