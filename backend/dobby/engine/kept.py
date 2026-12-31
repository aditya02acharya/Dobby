"""What the lead asked to keep in view, at a cut. Nothing stays for ever because it was once
useful: after three cuts, and with a new round, it has to be asked for again.
"""

from dobby.core.errors import DobbyError
from dobby.store.tables.base import JsonDict
from dobby.tools.references import References
from dobby.tools.viewing import KEPT_SHARE, KeepInView

from .agreement import KEPT, Part
from .equipment import Equipped
from .kit import Hold

_MOST_CUTS = 3


async def load_kept(
    hold: Hold, agent: Equipped, *, new_round: bool
) -> tuple[list[JsonDict], list[Part]]:
    """The rows to store with the cut, and the texts as they stand now. A file may have grown since
    it was asked for, and a smaller model may have taken over: then the newest that fit."""
    rows: list[JsonDict] = []
    parts: list[Part] = []
    if new_round or KeepInView.name not in agent.turn.box.by_name:
        return rows, parts
    kit, left = hold.kit, int(agent.working * KEPT_SHARE)
    references = References(kit.database, kit.sources, kit.deliverables)
    for row in reversed(agent.strand.kept):
        if row["cuts"] >= _MOST_CUTS:
            continue
        try:
            found = await references.open(agent.turn.ctx, row["ref"])
        except DobbyError:  # taken away, or not readable any more
            continue
        why = f", kept for: {row['why']}" if row["why"] else ""
        text = f"### {found.ref}, {found.what}{why}\n{found.marked}"
        part = Part("kept", text, found.ref, found.what, row["why"], KEPT)
        if part.tokens <= left:
            left -= part.tokens
            rows.insert(0, row | {"cuts": row["cuts"] + 1, "tokens": part.tokens})
            parts.insert(0, part)
    return rows, parts
