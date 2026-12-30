"""The exact bytes an approval is bound to, and what can be read back from them."""

import json
from dataclasses import asdict
from typing import Any

from dobby.contract import ActionChange
from dobby.core.canonical import canonical_json, sha256
from dobby.core.errors import DobbyError
from dobby.store.tables import ActionRow

from .executors import Attachment, Order, Prepared


class Altered(DobbyError):
    """The stored action is not the one that was fingerprinted."""

    code = "action_altered"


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
    """Whether the two ask for the same thing. A credential is compared by what is shown of it,
    because sealing it twice gives different text."""
    return _without_secrets(row.canonical) == _without_secrets(canonical)


def _without_secrets(canonical: bytes) -> dict[str, Any]:
    return _content(canonical) | {"secrets": {}}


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
