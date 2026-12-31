"""Material: whatever a person hands over, what Dobby read of it, and what it may be used for."""

from typing import Annotated

from pydantic import Field

from .base import Contract, Timestamp
from .enums import MaterialUse, UseOrigin

# --- What was read --------------------------------------------------------------


class Missing(Contract):
    """Something in the file that Dobby could not read or use."""

    text: str  # "Pages 40 to 55 are scans."
    act: str = ""  # what would help: "" | "look" | "transcript" | "setup" | "unlock" | "packages"
    # | "calculate": a formula was read, and its result is not in the file


class Secret(Contract):
    """Where something stands that looks like a secret. Never the value."""

    kind: str  # "private key" | "password" | "token" | "provider key"
    member: str = ""  # path inside a project
    line: int
    last: str = ""  # its last four characters; empty when it has fewer than 12


class Receipt(Contract):
    """What Dobby found in a file when it arrived."""

    what: str = ""  # "3,012 lines of Python" | "312 pages" | "3 sheets, 1 hidden, 412 formulas"
    unit: str = ""  # "line" | "page" | "row" | "table" | "slide" | "file": what coverage counts
    total: int = 0
    missing: list[Missing] = []
    not_runnable: list[str] = []  # packages that a project needs and the sandbox does not have
    secrets: list[Secret] = []


class FileOrigin(Contract):
    how: str = "uploaded"  # "uploaded" | "pasted" | "folder" | "result" | "webhook"
    job_id: str | None = None  # for "result", as are the rest
    job_title: str = ""
    deliverable_id: str | None = None
    version: int | None = None
    partial: bool = False  # that result was not complete


class FileInfo(Contract):
    id: str
    name: str
    media_type: str
    size_bytes: int
    sha256: str
    private: bool = True
    readable: bool = True  # False when no text could be extracted
    note: str = ""
    uploaded_at: Timestamp
    receipt: Receipt = Receipt()
    origin: FileOrigin = FileOrigin()
    has_look: bool = False  # slides or a Word document, whose colours and layouts can be taken
    with_it: list["FileInfo"] = []  # attachments of a mail; only in the answer to an upload


class Coverage(Contract):
    """How much of an item was read, counted from the records."""

    words: str = ""  # "Pages 1 to 140 of 312"; empty when nothing was read
    shown: int = 0  # units that were in text sent to a model
    of: int = 0
    by_program: bool = False  # a program opened it


class SheetPreview(Contract):
    name: str
    rows: list[list[str | None]]
    formulas: dict[str, str] = {}  # cell reference to formula
    truncated: bool = False


class Member(Contract):
    """A file inside a project."""

    path: str
    size_bytes: int


class Peek(Contract):
    """The beginning of a file, for a person who opens its row."""

    kind: str  # "code" | "text" | "table" | "project" | "picture" | "pages" | "nothing"
    text: str = ""  # the first 60 lines
    sheets: list[SheetPreview] = []  # the first 5 rows of each
    members: list[Member] = []  # at most 500, folders last
    more: int = 0  # how much is not shown


# --- An item of a job -----------------------------------------------------------


class Rule(Contract):
    text: str
    quote: str  # its exact words, located in the file by code
    place: str = ""  # "page 3"


class Material(FileInfo):
    """A file as one item of a job. Its letter never changes and is never given to another one."""

    letter: str  # "A" to "Z", then "AA"
    path: str  # its name in the job, which no other item has: "contract (2).docx"
    group: str = ""  # items that arrived together
    use: MaterialUse
    use_origin: UseOrigin
    quotable: bool
    show_secrets: bool = False
    rules: list[Rule] = []
    covered: Coverage = Coverage()
    replaced_by: str | None = None  # the letter of the item that is used instead
    added_at: Timestamp
    command_id: str | None = None  # the instruction it came with


class MaterialIn(Contract):
    """A file that is handed over to a job."""

    file_id: str
    use: MaterialUse | None = None  # chosen by the person; None: `guess`, or facts
    guess: MaterialUse | None = None
    quotable: bool | None = None  # None: as the use has it
    group: str = Field(default="", max_length=200)
    replaces: str | None = None  # a letter of this job
    # The one it had where the person wrote about it, before there was a job. Refused when another
    # item has it. None: the next that is free.
    letter: str | None = Field(default=None, pattern=r"^[A-Z]{1,3}$")
    show_secrets: bool | None = None  # only a person says so; None: they stay hidden


class MaterialChange(Contract):
    """None leaves it as it is."""

    use: MaterialUse | None = None
    quotable: bool | None = None
    show_secrets: bool | None = None
    removed: bool | None = None  # only True; refused for something that is cited


class Place(Contract):
    """Something a person pointed at in a result."""

    kind: str = Field(max_length=20)  # "lines" | "cells" | "element" | "page"
    words: str = Field(default="", max_length=500)  # "The Check button"
    path: str = Field(default="", max_length=500)  # a file in a project
    start: int | None = None  # of lines, or the page
    end: int | None = None
    cells: str = Field(default="", max_length=200)  # "Costs!B4:C9"
    selector: str = Field(default="", max_length=1000)
    # What the person did before, in a few words each.
    steps: list[Annotated[str, Field(max_length=200)]] = Field(default=[], max_length=20)


# --- The look of slides or a Word document --------------------------------------


class Letters(Contract):
    face: str
    installed: bool = True


class LookColour(Contract):
    name: str  # "accent1"
    value: str  # "#0B3C49"


class LookBox(Contract):
    """Where a layout puts something, as shares of its width and height."""

    role: str  # "title" | "body" | "picture" | "footer"
    x: float
    y: float
    w: float
    h: float


class LookLayout(Contract):
    name: str
    background: str
    boxes: list[LookBox]


class Look(Contract):
    kind: str  # "slides" | "word"
    way: str  # "fill": its own layouts are used | "borrow": only its colours and letters
    colours: list[LookColour] = []
    heading: Letters
    body: Letters
    ratio: float = 0  # width by height
    layouts: list[LookLayout] = []
    notes: list[str] = []  # "A picture from another address was left out."


# --- What was changed in it -----------------------------------------------------


class ChangedLine(Contract):
    kind: str  # "same" | "added" | "removed"
    before: int | None  # line numbers
    after: int | None
    text: str


class ChangedFile(Contract):
    path: str
    status: str  # "changed" | "added" | "removed"
    added: int  # lines
    removed: int
    lines: list[ChangedLine] = []
    runs_by_itself: bool = False  # on installation or in CI, without anybody starting it


class CodeChanges(Contract):
    against: str  # "A" or "version 2"
    files: list[ChangedFile]
    shortened: bool = False  # lines past the first 5,000 are left out


class ProjectText(Contract):
    path: str
    text: str | None  # None for a file that is not text
    size_bytes: int
