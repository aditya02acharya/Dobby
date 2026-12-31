"""What an ended or waiting job asks of a person, and where in the work to look.

Made from the same records as `Outcome.gaps`, which stay the exact account. Every sentence stands
alone: `text`, `look_for`, `follows`, `reason`, `names`, `does`, `note` and those of `LookAt` are in
the language of the request, `says`, `becomes` and `adds` in that of the work.

`covers` names the records that something settles: "check:<id>", "conflict:<id>", "question:<id>",
"action:<id>", "matter:<key>" for what else keeps a job from being complete, and "told:<key>" for
what is told with the result.
"""

from datetime import date

from .base import Contract, Timestamp
from .enums import Act
from .material import Place


class Spot(Place):
    """A place in one version of a file.

    `kind` is that of `Place`, or "words", or "file" for all of it. Code has looked up everything
    but `part`: `text_start` and `text_end` are offsets into `DeliverableContent.text`, in UTF-16
    units, and None where the place is not in a text.
    """

    deliverable_id: str
    version: int
    text_start: int | None = None
    text_end: int | None = None
    part: str = ""  # of a picture, a page or a recording, in words. Nobody has verified it


class Shows(Contract):
    """What an answer would put into the work at one of the places."""

    spot: int  # index in `Ask.spots`
    becomes: str | None = None  # stands there instead; "" when it goes
    adds: str = ""  # stands after it


class ReadyAnswer(Contract):
    label: str
    follows: str  # what it leads to
    act: Act
    does: str = ""  # the instruction for the next round; empty when it needs none
    says: str = ""  # the exact words that would stand in the work
    shows: list[Shows] = []
    reason: str = ""  # only on the first, and only when Dobby would choose it


class Passage(Contract):
    """Something to compare before answering, word for word."""

    title: str
    about: str = ""  # who published it and when
    text: str = ""  # empty when Dobby could not read it
    lit: list[tuple[int, int]] = []  # from and to in `text`, in UTF-16 units
    source_id: str | None = None
    action_id: str | None = None  # it is what this action sends
    url: str = ""


class Given(Contract):
    """The answer that somebody gave."""

    answer: int | None = None  # index in `Ask.answers`; None: their own words or files
    words: str = ""
    files: list[str] = []  # names of what they handed over with it
    by: str
    at: Timestamp
    command_id: str | None = None  # the revision that took it up; None: nothing has started yet


class Ask(Contract):
    """A question that only a person can settle."""

    # Hash of what it covers, what was found, and the answers. An answer is given by its number, so
    # one to a page that shows others has to be refused.
    id: str
    text: str
    look_for: str = ""  # what the choice hangs on
    run: str = ""  # a command to try where Dobby cannot
    answers: list[ReadyAnswer] = []  # none to four
    only_they_have_it: bool = False  # what is missing, so it takes their words or files
    spots: list[Spot] = []  # what it is about, and all that an answer would change
    passages: list[Passage] = []
    clause_ids: list[str] = []
    covers: list[str]
    may_answer: list[str] = []  # names of those who may, when the reader may not
    given: Given | None = None


class StillToDo(Contract):
    """What Dobby has to do before the job is complete, and needs nobody's decision for."""

    id: str  # as that of an `Ask`
    # What is wrong or unfinished: "the grant", or files. The first stands at the first of
    # `spots`, and so on.
    names: list[str]
    does: str  # "Correct the grant to what the guidance for 2027 says."
    note: str = ""  # beside the place. No right value while a question can change it
    unchecked: bool = False  # nothing is known to be wrong: it was not checked, or changed since
    may_leave: bool = False  # the reader may accept it as it is
    spots: list[Spot] = []
    clause_ids: list[str] = []
    covers: list[str]


class LookAt(Contract):
    """What a person must not read past. Nothing is wrong there."""

    head: str
    short: str = ""
    note: str = ""  # beside the place
    act_by: date | None = None  # code read it in the work or in a source
    spot: Spot | None = None  # None: worth knowing, and nowhere in the work
    covers: list[str] = []  # empty: a model or a comparison chose it


class Minor(Contract):
    """Nothing anybody has to do."""

    text: str
    findings: list[str] = []  # exactly as the checks worded them
    covers: list[str] = []


class Digest(Contract):
    asks: list[Ask] = []  # with those that were answered in this round
    still_to_do: list[StillToDo] = []
    look_at: list[LookAt] = []
    minor: list[Minor] = []
    # One sentence for the head of the page: what stays true whatever is decided, or what the
    # agent found where the work cannot say it itself. Empty when nothing was recorded.
    came_of_it: str = ""
