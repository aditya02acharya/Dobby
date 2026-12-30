"""Pictures in a conversation. What is stored refers to them; their bytes are put in when a question
is sent, so that the context can be built and counted without them.

They follow the results of a turn in one message, since a gateway wants every result right after the
calls. A model that does not see is told in words what there was.
"""

import base64
from collections.abc import Iterable, Sequence
from typing import Any

from dobby.core.errors import NotFound
from dobby.core.tokens import is_picture
from dobby.store.blobs import Blobs
from dobby.tools.base import Picture

_REFERENCE = "dobby-picture:"
_GONE = "[This picture is no longer stored.]"

type Message = dict[str, Any]


def stored(pictures: Iterable[Picture]) -> dict[str, Any]:
    """For `tool_calls.data`."""
    kept = [{"sha256": p.sha256, "media_type": p.media_type, "words": p.words} for p in pictures]
    return {"pictures": kept} if kept else {}


def of_call(data: dict[str, Any]) -> tuple[Picture, ...]:
    return tuple(Picture(**each) for each in data.get("pictures") or [])


def message(pictures: Sequence[Picture], shown: int, *, sees: bool) -> Message:
    """One message for all pictures of a turn. The last `shown` of them are really in it."""
    first = len(pictures) - shown if sees else len(pictures)
    lines = [f"{n}. {picture.words}" for n, picture in enumerate(pictures, 1)]
    if not sees:
        head = "The results above had pictures, which this model cannot see. Go by their words:"
    elif not shown:
        head = "The results above had pictures, which are no longer shown:"
    else:
        head = "Pictures from the results above:"
        lines = [*(f"{line} (not shown again)" for line in lines[:first]), *lines[first:]]
    text = "\n".join([head, *lines])
    if not sees or not shown:
        return {"role": "user", "content": text}
    parts = [
        {"type": "image_url", "image_url": {"url": f"{_REFERENCE}{p.media_type};{p.sha256}"}}
        for p in pictures[first:]
    ]
    return {"role": "user", "content": [{"type": "text", "text": text}, *parts]}


def without(raw: Message) -> Message:
    """The same message with its words only."""
    content = raw.get("content")
    if not isinstance(content, list) or not any(map(is_picture, content)):
        return raw
    words = [part["text"] for part in content if part.get("type") == "text"]
    return raw | {"content": "\n".join([*words, "[There was no room for the pictures.]"])}


async def attached(blobs: Blobs, messages: Sequence[Message]) -> list[Message]:
    """The messages as they are sent."""
    return [
        each | {"content": [await _part(blobs, part) for part in each["content"]]}
        if isinstance(each.get("content"), list)
        else each
        for each in messages
    ]


async def _part(blobs: Blobs, part: Any) -> Any:
    url = part["image_url"]["url"] if is_picture(part) and "image_url" in part else ""
    if not url.startswith(_REFERENCE):
        return part
    media_type, _, sha256 = url.removeprefix(_REFERENCE).partition(";")
    try:
        data = base64.b64encode(await blobs.get(sha256)).decode()
    except NotFound:
        return {"type": "text", "text": _GONE}
    return part | {"image_url": {"url": f"data:{media_type};base64,{data}"}}
