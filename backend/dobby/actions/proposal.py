"""The exact bytes an approval is bound to, and what can be read back from them."""

import json
import unicodedata
from dataclasses import asdict, replace
from typing import Any

from dobby.contract import ActionChange
from dobby.core.canonical import canonical_json, sha256
from dobby.core.errors import DobbyError
from dobby.store.tables import ActionRow

from .addresses import places
from .executors import Attachment, Order, Prepared

_ONCE_MORE = ", once more"  # ends the title of what a person is asked to let happen again
# Fields of a payload that are no content: who we are, who gets it, our notes about the files, and
# where we look afterwards. Receivers and files are compared by themselves.
_BESIDE = frozenset({"from", "to", "cc", "bcc", "attachments", "check_url", "check_text"})


class Altered(DobbyError):
    """The stored action is not the one that was fingerprinted."""

    code = "action_altered"


def as_repeat(prepared: Prepared) -> Prepared:
    """The same as something that has happened. Its name says so wherever a person meets it."""
    return replace(prepared, title=f"{prepared.title}{_ONCE_MORE}")


def without_once_more(title: str) -> str:
    return title.removesuffix(_ONCE_MORE)


def canonical_action(tool: str, prepared: Prepared, terms: str) -> bytes:
    """Everything a person agrees to. The preview is included, so what they read is bound too."""
    return canonical_json(
        {
            "tool": tool,
            "definition": prepared.definition,
            "verb": prepared.verb,
            "title": prepared.title,
            "destination": prepared.destination,
            "terms": terms,
            "payload": prepared.payload,
            "attachments": [asdict(attachment) for attachment in prepared.attachments],
            "secrets": prepared.secrets,
            "preview_sha256": sha256(prepared.preview.encode()),
        }
    )


def read_order(row: ActionRow) -> Order:
    """The order in the approved bytes, once the whole record has been checked against them."""
    content = _content(row.canonical)
    intact = (
        sha256(row.canonical) == row.fingerprint
        and content.get("tool") == row.tool
        and content.get("verb") == row.verb
        and content.get("title") == row.title
        and content.get("destination") == row.destination
        and content.get("terms") == row.terms
        and content.get("preview_sha256") == sha256(row.preview.encode())
    )
    order = _order(row, content) if intact else None
    if order is None:
        raise Altered(
            "The stored action no longer matches what was fingerprinted, so it was not carried "
            "out. Propose it again."
        )
    return order


def _order(row: ActionRow, content: dict[str, Any]) -> Order | None:
    try:
        return Order(
            action_id=row.id,
            job_id=row.job_id,
            payload=content["payload"],
            definition=content["definition"],
            attachments=tuple(Attachment(**attachment) for attachment in content["attachments"]),
            secrets=content["secrets"],
        )
    except KeyError, TypeError:
        return None


def signs_in(row: ActionRow) -> bool:
    """Whether it goes to a system that knows us, whose answer is therefore not for everyone."""
    return row.tool == "mcp" or bool(_content(row.canonical).get("secrets"))


def _content(canonical: bytes) -> dict[str, Any]:
    """What the stored bytes say. Damaged bytes say nothing, which no record matches."""
    try:
        content = json.loads(canonical)
    except ValueError:  # also bytes that are not text
        return {}
    return content if isinstance(content, dict) else {}


def is_same_action(row: ActionRow, canonical: bytes) -> bool:
    """Whether the two ask a person for the same thing. A credential is compared by what is shown
    of it, because sealing it twice gives different text. The title only names what is in it."""
    leaving_out = {"secrets": {}, "title": ""}
    return _content(row.canonical) | leaving_out == _content(canonical) | leaving_out


def has_same_effect(row: ActionRow, canonical: bytes) -> bool:
    """Whether everybody whom this one reaches would get the same once more from it."""
    return set(gets_it_again(row, canonical)) == set(places(_destination(canonical)))


def gets_it_again(row: ActionRow, canonical: bytes) -> dict[str, str]:
    """The `places` where the same content would arrive a second time, whatever was said about it
    here: the agent words the terms anew each time, and an upgrade can change what a tool is."""
    had = places(row.destination)
    shared = {key: each for key, each in places(_destination(canonical)).items() if key in had}
    if not shared:
        return {}
    before = _sent(_content(row.canonical))
    return shared if before is not None and before == _sent(_content(canonical)) else {}


def _destination(canonical: bytes) -> str:
    return str(_content(canonical).get("destination", ""))


def _sent(content: dict[str, Any]) -> bytes | None:
    """What the other side gets, in one spelling. None: damaged bytes are like nothing else."""
    try:
        payload = content["payload"]
        said = {name: _plain(value) for name, value in payload.items() if name not in _BESIDE}
        return canonical_json([content["tool"], said, _files(content)])
    except AttributeError, KeyError, TypeError:
        return None


def _files(content: dict[str, Any]) -> list[Any]:
    """The version of the work that goes with it, not its bytes: a newer Dobby may lay the same
    version out in another way."""
    notes = content["payload"].get("attachments") if content["attachments"] else None
    if not notes:
        return sorted(each["sha256"] for each in content["attachments"])
    return sorted([each["deliverable_id"], each["version"], each["format"]] for each in notes)


def _plain(value: Any) -> Any:
    """Without what a model writes differently each time and nobody means anything by: spaces at the
    end, how an accent is stored, the order of the fields in JSON."""
    if not isinstance(value, str):
        return value
    text = unicodedata.normalize("NFC", value).rstrip()
    if not text.startswith(("{", "[")):
        return text
    try:
        return canonical_json(json.loads(text)).decode()
    except ValueError, RecursionError:  # it only looks like JSON
        return text


def changes(before: ActionRow, after: ActionRow) -> list[ActionChange]:
    """How a proposal differs from the one it replaces, worked out from the stored records."""
    pairs = {
        "content": (before.preview, after.preview),
        "destination": (before.destination, after.destination),
        "terms": (before.terms, after.terms),
        "attachments": (_attachments(before), _attachments(after)),
    }
    found = [
        ActionChange(field=field, before=old, after=new)
        for field, (old, new) in pairs.items()
        if old != new
    ]
    if not found and _content(after.canonical).get("secrets"):
        hidden = "A hidden value"
        found.append(ActionChange(field="content", before=hidden, after=f"{hidden}, given again"))
    return found


def _attachments(row: ActionRow) -> str:
    """A line for each file. The start of its hash shows a swap that keeps name and size."""
    try:
        return "\n".join(
            f"{item['name']} ({item['size_bytes']:,} bytes, {item['sha256'][:12]})"
            for item in _content(row.canonical).get("attachments", [])
        )
    except KeyError, TypeError:
        return "(the record of the attachments is damaged)"
