"""The two checks of the Messages API that a client meets only after several turns.

Signatures: a thinking block comes back unchanged, and newer models also want everything before it
unchanged. Caching: a conversation is recognised up to a mark, byte for byte.
"""

import base64
import hashlib
import hmac
import json
from collections.abc import Iterator
from typing import Any

from ..errors import GatewayError, bad_request
from ..usage import count_tokens

_SECRET = b"only this imitation knows it"
_LOOK_BACK = 20  # blocks before a mark
_MOST_MARKS = 4
BINDING = "thinking-binding-controls-2026-08-01"
STRANGER = (
    "{where}: Invalid `signature` in `thinking` block. The block is bound to a different "
    "conversation. Remove the block, or set "
    '`thinking.block_binding.prefix_mismatch_behavior` to "drop_block".'
)


def seal(thought: str, body: dict[str, Any]) -> str:
    """The signature of a thought that follows this whole request."""
    return _signature(thought, _digest(body, body["messages"]))


def check_thoughts(body: dict[str, Any], beta: str, *, binds: bool) -> list[str]:
    """Where thoughts were dropped. Refuses changed ones, and by default those out of place."""
    binding = (body.get("thinking") or {}).get("block_binding")
    if binding and BINDING not in beta:
        raise bad_request("thinking.adaptive.block_binding: Extra inputs are not permitted")
    dropped = []
    for turn_index, turn in enumerate(body["messages"]):
        for index, block in enumerate(turn["content"]):
            if block.get("type") != "thinking":
                continue
            where = f"messages.{turn_index}.content.{index}"
            signature = str(block.get("signature"))
            before = signature.partition(".")[0]
            if signature != _signature(str(block.get("thinking")), before):
                raise bad_request(f"{where}: Invalid `signature` in `thinking` block")
            if not binds or before == _digest(body, body["messages"][:turn_index]):
                continue
            if (binding or {}).get("prefix_mismatch_behavior") != "drop_block":
                raise bad_request(STRANGER.format(where=where))
            dropped.append(where)
    return dropped


def _signature(thought: str, before: str) -> str:
    sealed = hmac.new(_SECRET, f"{before}.{thought}".encode(), hashlib.sha256).digest()
    return f"{before}.{base64.b64encode(sealed).decode()}"


def _digest(body: dict[str, Any], messages: list[dict[str, Any]]) -> str:
    said = [
        [turn["role"], [_plain(b) for b in turn["content"] if b.get("type") != "thinking"]]
        for turn in messages
    ]
    system = [_plain(block) for block in body.get("system") or []]
    content = json.dumps([system, body.get("tools"), said], sort_keys=True)
    return hashlib.sha256(content.encode()).hexdigest()[:24]


def _plain(block: dict[str, Any]) -> dict[str, Any]:
    return {name: value for name, value in block.items() if name != "cache_control"}


class PromptCache:
    """What was marked before, and how much of a request it covers."""

    def __init__(self) -> None:
        self._known: set[tuple[str, str]] = set()

    def use(self, body: dict[str, Any]) -> tuple[int, int]:
        """Tokens read from the cache and tokens written to it."""
        positions = list(_positions(body))
        marks = [at for at, (_, _, marked) in enumerate(positions) if marked]
        if len(marks) > _MOST_MARKS:
            raise GatewayError(400, f"A maximum of {_MOST_MARKS} blocks may have cache_control")
        if not marks:
            return 0, 0
        model = body["model"]
        hit = max(
            (
                positions[at][1]
                for mark in marks
                for at in range(max(mark - _LOOK_BACK, 0), mark + 1)
                if (model, positions[at][0]) in self._known
            ),
            default=0,
        )
        self._known |= {(model, positions[mark][0]) for mark in marks}
        return hit, positions[marks[-1]][1] - hit


def _positions(body: dict[str, Any]) -> Iterator[tuple[str, int, bool]]:
    """After each block: a digest of everything so far, its tokens, and whether it is marked."""
    digest, tokens = hashlib.sha256(), 0
    blocks = [("tool", tool) for tool in body.get("tools") or []]
    blocks += [("system", block) for block in body.get("system") or []]
    blocks += [(turn["role"], block) for turn in body["messages"] for block in turn["content"]]
    for role, block in blocks:
        text = json.dumps([role, _plain(block)], sort_keys=True)
        digest.update(text.encode())
        tokens += count_tokens(text)
        yield digest.hexdigest(), tokens, "cache_control" in block
