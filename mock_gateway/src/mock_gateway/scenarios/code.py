"""A model that changes what a person hands over. It repairs a Python program that stops with a
KeyError because of spaces around a key, and it replaces words in a document, a deck or a page.

That is all it understands of programs, but it goes the way that every repair has to go: read the
trace, see the fault on the version that was given, change the copy, hand it over. It says that
nothing was run when a package is missing.
"""

import re
from dataclasses import dataclass

from ..model import Model
from ..reply import Reply
from ..request import ModelRequest, ToolResult
from ..scripting import answer, use
from ..settings import Settings

# "A rates.py, change (chosen), 3,012 lines of Python."
_ITEM = re.compile(r"(?m)^([A-Z]{1,2}) (.+?), (facts|change|look|follow|background)\b")
_REQUEST = re.compile(r"<request>\n?(.*?)\n?</request>", re.DOTALL)
_CONTENT = re.compile(r"<content>\n?(.*?)\n?</content>", re.DOTALL)
_PLACE = re.compile(r'File "(?P<file>[^"\n]+)", line \d+, in (?P<function>\w+)')
_KEY = re.compile(r"KeyError: '([^'\n]*)'")
_WORDS = re.compile(r"[“\"]([^”\"]+)[”\"] (?:to|into|by|with) [“\"]([^”\"]+)[”\"]")
_TEST = "test_reported.py"
_TEST_CODE = """
import importlib.util
from pathlib import Path

path = next(Path(".").rglob({file!r}))
spec = importlib.util.spec_from_file_location("it", path)
it = importlib.util.module_from_spec(spec)
spec.loader.exec_module(it)


def test_reported():
    it.{function}({key!r})
"""
_REPAIR = """
import re
from pathlib import Path

[path] = [each for each in Path("work").rglob({file!r}) if "test" not in each.parts]
text = path.read_bytes().decode()
start = text.index("def {function}(")
end = text.find("\\ndef ", start) + 1 or len(text)
body = re.sub(r"\\[(\\w+)\\]", r"[\\1.strip()]", text[start:end], count=1)
path.write_bytes((text[:start] + body + text[end:]).encode())
print("changed", path)
"""
_REPLACE = """
from pathlib import Path

path, before, after = Path({path!r}), {before!r}, {after!r}

def replace(paragraphs):
    found = 0
    for paragraph in paragraphs:
        for run in paragraph.runs:
            if before in run.text:
                run.text, found = run.text.replace(before, after), found + 1
    return found

if path.suffix == ".docx":
    import docx
    document = docx.Document(path)
    found = replace(document.paragraphs)
    document.save(path)
elif path.suffix == ".pptx":
    import pptx
    deck = pptx.Presentation(path)
    frames = [s.text_frame for slide in deck.slides for s in slide.shapes if s.has_text_frame]
    found = sum(replace(frame.paragraphs) for frame in frames)
    deck.save(path)
else:
    text = path.read_bytes().decode()
    found = text.count(before)
    path.write_bytes(text.replace(before, after).encode())
print(found, "places changed")
"""


@dataclass(frozen=True)
class Item:
    letter: str
    name: str
    use: str

    @property
    def is_project(self) -> bool:
        return self.name.endswith(".zip")

    @property
    def copy(self) -> str:
        return f"work/{self.name.removesuffix('.zip')}"


def respond(request: ModelRequest) -> Reply:
    if request.wants("mode", "deliverables"):
        return _read_request(request)
    if request.wants("verdict", "quote"):
        return answer(request, verdict="met", seen="It is there.", quote=_a_line(request))
    if request.wanted_schema is not None or request.output:
        return answer(request)
    if request.free_to_call:
        return _work(request)
    return Reply(text="The fault and its cause are in the record of the job.")


def _read_request(request: ModelRequest) -> Reply:
    asked = _asked(request)
    items = _items(request)
    chosen = next((each for each in items if each.use == "change"), None)
    target = chosen or next((each for each in items if not _is_report(each)), None)
    is_repair = _WORDS.search(asked) is None
    return answer(
        request,
        mode="substantial",
        title="Repair" if is_repair else "Change",
        deliverables=[
            {
                "kind": _kind(target),
                "title": "Repaired" if is_repair else "Changed",
                "changes": target.letter if target else "",
                "repairs": is_repair,
            }
        ],
        clauses=[
            {
                "text": "It works for what was reported."
                if is_repair
                else "The words are changed.",
                "words": "",
                "how_checked": "Compare it with the original.",
            }
        ],
        limits=[],
        uses=[{"letter": target.letter, "use": "change", "words": ""}] if target else [],
        open_points=[],
    )


def _kind(item: Item | None) -> str:
    ending = item.name.rpartition(".")[2] if item else ""
    kinds = {"docx": "document", "pptx": "slides", "html": "interactive"}
    return kinds.get(ending, "software")


def _work(request: ModelRequest) -> Reply:
    items = _items(request)
    target = next((each for each in items if each.use == "change"), None)
    if target is None:
        return use(request, "submit", headline="Nothing was handed over to be changed.")
    if words := _WORDS.search(_asked(request)):
        code = _REPLACE.format(path=target.copy, before=words[1], after=words[2])
        return _change_and_hand_over(request, target, code, f"“{words[1]}” is now “{words[2]}”.")
    for report in [each for each in items if _is_report(each)]:
        if not _of(request, "read_file", name=report.letter):
            return use(request, "read_file", name=report.letter)
    return _repair(request, target)


def _repair(request: ModelRequest, target: Item) -> Reply:
    told = _told(request)
    places, keys = list(_PLACE.finditer(told)), _KEY.findall(told)
    if not places or not keys:
        return use(request, "submit", headline="Without a trace the fault was not found.")
    function = places[-1]["function"]
    file = re.split(r"[/\\]", places[-1]["file"])[-1]
    tried = _since_it_read(request, "reproduce")
    if not tried:
        test = _TEST_CODE.format(
            file=file if target.is_project else target.name, function=function, key=keys[-1]
        )
        return use(
            request,
            "reproduce",
            item=target.letter,
            command=f"python -m pytest -q {_TEST}",
            files=[{"path": _TEST, "text": test}],
        )
    code = _REPAIR.format(file=file if target.is_project else target.name, function=function)
    could_run = "could not run" not in tried[-1].text
    said = f"{function} no longer stops at a space after the key."
    if not could_run:
        said = f"{function} stopped at a space after the key. The repair was not run."
    return _change_and_hand_over(request, target, code, said)


def _change_and_hand_over(request: ModelRequest, target: Item, code: str, said: str) -> Reply:
    if not _since_it_read(request, "run_code"):
        return use(request, "run_code", code=code, purpose="Changing the copy")
    if not _since_it_read(request, "register_file"):
        return use(request, "register_file", path=target.copy, note=said)
    return use(request, "submit", headline=said)


def _items(request: ModelRequest) -> list[Item]:
    found = {
        letter: Item(letter, name, use_) for letter, name, use_ in _ITEM.findall(request.last_user)
    }
    return list(found.values())


def _asked(request: ModelRequest) -> str:
    """It stands at the beginning, and how things are now at the end."""
    said = (m.text for m in request.messages if m.role == "user")
    return next(filter(None, (_first(_REQUEST, each) for each in said)), "")


def _is_report(item: Item) -> bool:
    return item.use != "change" and item.name.endswith((".txt", ".log"))


def _of(request: ModelRequest, tool: str, **arguments: str) -> list[ToolResult]:
    return [
        each
        for each in request.results(tool)
        if all(each.arguments.get(name) == value for name, value in arguments.items())
    ]


def _since_it_read(request: ModelRequest, tool: str) -> list[ToolResult]:
    """What was done for the last report. Somebody who hands over another one starts it anew."""
    done = request.results()
    read = [number for number, each in enumerate(done) if each.name == "read_file"]
    return [each for each in done[read[-1] + 1 if read else 0 :] if each.name == tool]


def _told(request: ModelRequest) -> str:
    """The request, and what was read since."""
    read = [each.text for each in request.results("read_file")]
    return "\n".join([_asked(request), *read])


def _a_line(request: ModelRequest) -> str:
    content = _first(_CONTENT, "\n".join(m.text for m in request.messages if m.role == "user"))
    lines = [each.strip() for each in content.splitlines() if not each.startswith("=== ")]
    return max(lines, key=len, default="")


def _first(pattern: re.Pattern[str], text: str) -> str:
    found = pattern.search(text)
    return found[1].strip() if found else ""


def models(_: Settings) -> list[Model]:
    return [
        Model(
            id="mock/code",
            name="Mock: Code",
            description="Repairs a program from its trace, and changes words in a file.",
            respond=respond,
        )
    ]
