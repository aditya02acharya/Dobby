"""Draws the pages of a deliverable in the sandbox, as its recipient would see them."""

import asyncio
import logging
from collections import Counter
from dataclasses import dataclass
from pathlib import PurePosixPath
from secrets import token_hex
from typing import ClassVar
from weakref import WeakValueDictionary

from sqlalchemy import select

from dobby.core.clock import Clock
from dobby.core.errors import Conflict, DobbyError, Invalid
from dobby.sandbox.client import Sandbox
from dobby.sandbox.errors import SandboxUnavailable
from dobby.store.blobs import Blobs
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import DeliverableRow, DeliverableVersionRow

from .exports.packages import read_package
from .formats import WEB_PAGES, WITH_PAGES, ending
from .originals import Loaded, Originals, Printable, printable

log = logging.getLogger(__name__)

_WAITING_AT_ONCE = 20
_STRIKES = 3  # a file that breaks a sandbox which is otherwise well is not tried for ever
_NOT_DRAWN = "The pages could not be drawn."

type _Key = tuple[str, int]  # deliverable and version


class NotReady(Conflict):
    """The file is being made. The same request succeeds a little later."""

    code: ClassVar[str] = "not_ready"


@dataclass(frozen=True)
class _Drawn:
    pages: list[str]  # blob names
    pdf: str | None
    note: str


@dataclass(frozen=True)
class Pdf:
    data: bytes
    notes: int


class Pages:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        blobs: Blobs,
        clock: Clock,
        sandbox: Sandbox,
        originals: Originals,
    ) -> None:
        self._database = database
        self._events = events
        self._blobs = blobs
        self._clock = clock
        self._sandbox = sandbox
        self._originals = originals
        self._drawing: WeakValueDictionary[_Key, asyncio.Lock] = WeakValueDictionary()
        self._strikes: Counter[_Key] = Counter()

    async def render(self, deliverable_id: str, number: int) -> int:
        """Harmless to repeat: pages are drawn again only if the file, or its notes, changed, or if
        they could not be drawn: a person who asks for that check again wants another try."""
        key = (deliverable_id, number)
        async with self._drawing.setdefault(key, asyncio.Lock()):
            loaded = await self._originals.load(deliverable_id, number)
            file = await printable(loaded.original)
            failed = bool(loaded.version.render_note) and not loaded.version.pages
            if _is_drawn(loaded.version, file) and not failed:
                if loaded.version.pdf_asked_at:
                    await self._answer(key)
                return loaded.version.page_count
            drawn = await self._draw(key, file)
            await self._store(key, drawn, file.sha256)
            return len(drawn.pages)

    async def pdf(self, loaded: Loaded) -> Pdf:
        """The pages as a PDF, if they are drawn. If not, the worker is asked to do that: the web
        server cannot reach the sandbox.
        """
        file = await printable(loaded.original)
        version = loaded.version
        if not _is_drawn(version, file):
            await self._ask((version.deliverable_id, version.number))
            raise NotReady(
                "The PDF is being made. Try again in a minute, or download another format."
            )
        if version.pdf_sha256 is None:
            raise Invalid(f"No PDF could be made of this file. {version.render_note}".strip())
        return Pdf(await self._blobs.get(version.pdf_sha256), file.file.notes)

    async def render_waiting(self) -> int:
        """Pages for new versions, and for older ones that somebody wants as a PDF."""
        # What went wrong before goes last, so that one bad file does not hold up all others.
        waiting = sorted(await self._waiting(), key=lambda key: self._strikes[key])
        done = 0
        for key in waiting:
            try:
                await self.render(*key)
            except SandboxUnavailable as problem:
                if not (await self._sandbox.status()).ok:
                    break  # the others would fare no better
                self._strikes[key] += 1
                if self._strikes[key] < _STRIKES:
                    continue
                file = await printable((await self._originals.load(*key)).original)
                await self._store(key, _Drawn([], None, problem.message), file.sha256)
            except DobbyError as problem:
                await self._store(key, _Drawn([], None, problem.message), "")
            except Exception:
                log.exception("Could not print %s, version %s", *key)
                await self._store(key, _Drawn([], None, _NOT_DRAWN), "")
            self._strikes.pop(key, None)
            done += 1
        return done

    async def _waiting(self) -> list[_Key]:
        async with self._database.session() as session:
            rows = await session.execute(
                select(DeliverableVersionRow.deliverable_id, DeliverableVersionRow.number)
                .join(DeliverableRow, DeliverableRow.id == DeliverableVersionRow.deliverable_id)
                .where(
                    DeliverableVersionRow.pdf_asked_at.is_not(None)
                    | (
                        DeliverableVersionRow.rendered_at.is_(None)
                        & (DeliverableRow.current_version == DeliverableVersionRow.number)
                    )
                )
                .order_by(DeliverableVersionRow.pdf_asked_at, DeliverableVersionRow.created_at)
                .limit(_WAITING_AT_ONCE)
            )
            return [(deliverable_id, number) for deliverable_id, number in rows]

    async def _draw(self, key: _Key, file: Printable) -> _Drawn:
        if ending(file.file.filename) not in WITH_PAGES:
            return _Drawn([], None, "")
        # Another worker may be drawing the same version, and each clears up after itself.
        workspace = f"pages-{key[0]}-{key[1]}-{token_hex(4)}"
        try:
            return await self._in_sandbox(workspace, file)
        except SandboxUnavailable:
            raise
        except DobbyError as problem:
            return _Drawn([], None, problem.message)
        except Exception:
            log.exception("Could not draw the pages of %s, version %s", *key)
            return _Drawn([], None, _NOT_DRAWN)
        finally:
            await self._clear(workspace)

    async def _in_sandbox(self, workspace: str, file: Printable) -> _Drawn:
        path = await self._upload(workspace, file)
        if path is None:
            return _Drawn([], None, "")
        answer = await self._sandbox.render(workspace, path)
        pages = [
            await self._blobs.put(
                await self._sandbox.result(workspace, answer.result_id, page.name)
            )
            for page in answer.pages
        ]
        pdf = await self._sandbox.result(workspace, answer.result_id, answer.pdf.name)
        notes = list(answer.notes)
        if answer.page_count > len(pages):
            notes.append(f"Only the first {len(pages)} of {answer.page_count} pages are shown.")
        return _Drawn(pages, await self._blobs.put(pdf), " ".join(notes))

    async def _upload(self, workspace: str, file: Printable) -> str | None:
        """Returns the path to draw. Of a site, that is its first page, with its files beside it."""
        suffix = ending(file.file.filename)
        if suffix != ".zip":
            path = f"file{suffix}"
            await self._sandbox.put(workspace, path, file.file.data)
            return path
        files = read_package(file.file.data)
        start = start_page(list(files))
        if start is None:
            return None
        for path, content in files.items():
            await self._sandbox.put(workspace, path, content)
        return start

    async def _clear(self, workspace: str) -> None:
        try:
            await self._sandbox.clear(workspace)
        except SandboxUnavailable:
            pass  # it removes unused workspaces by itself

    async def _store(self, key: _Key, drawn: _Drawn, drawn_from: str) -> None:
        async with self._database.session() as session:
            row = await session.get(DeliverableVersionRow, key, with_for_update=True)
            owner = await session.get(DeliverableRow, key[0])
            if row is None or owner is None:
                return  # the job was deleted meanwhile
            row.pages, row.pdf_sha256, row.render_note = drawn.pages, drawn.pdf, drawn.note
            row.rendered_at, row.rendered_from = self._clock.now(), drawn_from
            row.pdf_asked_at = None
            data = {
                "deliverable_id": row.deliverable_id,
                "version": row.number,
                "pages": len(drawn.pages),
                "note": drawn.note,
            }
            await self._events.append(session, owner.job_id, "deliverable.rendered", data)

    async def _ask(self, key: _Key) -> None:
        async with self._database.session() as session:
            row = await session.get(DeliverableVersionRow, key, with_for_update=True)
            if row and row.pdf_asked_at is None:
                row.pdf_asked_at = self._clock.now()

    async def _answer(self, key: _Key) -> None:
        async with self._database.session() as session:
            if row := await session.get(DeliverableVersionRow, key, with_for_update=True):
                row.pdf_asked_at = None


def _is_drawn(version: DeliverableVersionRow, file: Printable) -> bool:
    return version.rendered_at is not None and version.rendered_from == file.sha256


def start_page(paths: list[str]) -> str | None:
    """Where a site begins: the index closest to the top, or its only page."""
    web = [path for path in paths if ending(path) in WEB_PAGES]
    indexes = [path for path in web if PurePosixPath(path).stem.lower() == "index"]
    found = sorted(indexes, key=lambda path: (path.count("/"), path)) or (
        web if len(web) == 1 else []
    )
    return found[0] if found else None
