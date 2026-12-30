"""Reading, editing, previewing and downloading what a job delivers."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import FileResponse, RedirectResponse, Response

from dobby.contract import (
    Deliverable,
    DeliverableContent,
    PassageLock,
    Person,
    VersionCreate,
    VersionDiff,
)
from dobby.deliverables.formats import media_type
from dobby.organisation.access import Authority, require_job
from dobby.store.blobs import Blobs

from .dependencies import CurrentPerson, ServicesDep

router = APIRouter(prefix="/jobs/{job_id}/deliverables/{deliverable_id}", tags=["deliverables"])

_INERT = {"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"}


async def _viewer(job_id: str, services: ServicesDep, person: CurrentPerson) -> Person:
    async with services.database.session() as session:
        await require_job(session, person, job_id)
    return person


async def _editor(job_id: str, services: ServicesDep, person: CurrentPerson) -> Person:
    async with services.database.session() as session:
        await require_job(session, person, job_id, Authority.CHANGE)
    return person


Viewer = Annotated[Person, Depends(_viewer)]
Editor = Annotated[Person, Depends(_editor)]


@router.post("/versions", status_code=201)
async def edit(
    job_id: str, deliverable_id: str, wanted: VersionCreate, services: ServicesDep, person: Editor
) -> Deliverable:
    """Your own edit. What Dobby wrote meanwhile is merged with it, and your words win.

    The passages you changed are locked, so that Dobby keeps them word for word.
    """
    edited = await services.deliverables.edit(job_id, deliverable_id, wanted, person)
    await services.gate.reconsider(job_id)  # a finished job was checked without this
    return edited


@router.post("/locks", status_code=201)
async def settle(
    job_id: str, deliverable_id: str, passage: PassageLock, services: ServicesDep, person: Editor
) -> Deliverable:
    """Words of the current version that Dobby has to keep. A finished job stays finished."""
    return await services.deliverables.settle(job_id, deliverable_id, passage.text, person)


@router.delete("/locks/{lock_id}")
async def unlock(
    job_id: str, deliverable_id: str, lock_id: str, services: ServicesDep, person: Editor
) -> Deliverable:
    return await services.deliverables.unlock(job_id, deliverable_id, lock_id, person)


@router.get("/versions/{version}", dependencies=[Depends(_viewer)])
async def read_version(
    job_id: str, deliverable_id: str, version: int, services: ServicesDep
) -> DeliverableContent:
    return await services.deliverables.content(job_id, deliverable_id, version)


@router.get("/versions/{version}/diff", dependencies=[Depends(_viewer)])
async def compare(
    job_id: str,
    deliverable_id: str,
    version: int,
    before: Annotated[int, Query(description="Number of the older version.")],
    services: ServicesDep,
) -> VersionDiff:
    return await services.deliverables.diff(job_id, deliverable_id, before, version)


@router.get(
    "/versions/{version}/pages/{page}",
    response_class=FileResponse,
    dependencies=[Depends(_viewer)],
)
async def read_page(
    job_id: str,
    deliverable_id: str,
    version: int,
    page: int,
    services: ServicesDep,
    if_none_match: Annotated[str | None, Header()] = None,
) -> Response:
    """A picture of one page, counted from 1."""
    sha = await services.deliverables.page(job_id, deliverable_id, version, page)
    return _file(services.blobs, sha, "image/png", if_none_match)


@router.get(
    "/versions/{version}/pictures/{name:path}",
    response_class=FileResponse,
    dependencies=[Depends(_viewer)],
)
async def read_picture(
    job_id: str,
    deliverable_id: str,
    version: int,
    name: str,
    services: ServicesDep,
    if_none_match: Annotated[str | None, Header()] = None,
) -> Response:
    """A picture that the Markdown of this version refers to by `name`."""
    sha = await services.deliverables.picture(job_id, deliverable_id, version, name)
    return _file(services.blobs, sha, media_type(name), if_none_match)


@router.get(
    "/versions/{version}/download", response_class=FileResponse, dependencies=[Depends(_viewer)]
)
async def download(
    job_id: str,
    deliverable_id: str,
    version: int,
    services: ServicesDep,
    format: Annotated[str, Query(max_length=10)] = "",  # noqa: A002
    if_none_match: Annotated[str | None, Header()] = None,
) -> Response:
    """The finished file. Without `format`, in the one that suits it best."""
    await services.deliverables.require(job_id, deliverable_id)
    file = await services.deliverables.export(deliverable_id, version, format.lower())
    return _file(services.blobs, file.sha256, file.media_type, if_none_match, file.filename)


def _file(
    blobs: Blobs, sha: str, kind: str, known: str | None, filename: str | None = None
) -> Response:
    """With a tag made from the content, so that a browser fetches it once. Parts can be asked for,
    which lets a download that broke off go on.
    """
    headers = _INERT | {"ETag": f'"{sha}"', "Cache-Control": "private, no-cache"}
    if known and any(
        tag.strip().removeprefix("W/") in (f'"{sha}"', "*") for tag in known.split(",")
    ):
        return Response(status_code=304, headers=headers)
    return FileResponse(blobs.path(sha), media_type=kind, filename=filename, headers=headers)


# --- Websites ----------------------------------------------------------------------------------


@router.get("/versions/{version}/site/~{token}/{path:path}", include_in_schema=False)
async def site_file(
    job_id: str,
    deliverable_id: str,
    version: int,
    token: str,
    path: str,
    request: Request,
    services: ServicesDep,
) -> Response:
    """A file of the site. The token stands in for the cookie, which its frame cannot send."""
    services.sites.check(token, deliverable_id, version)
    await services.deliverables.require(job_id, deliverable_id)
    site = await services.sites.open(deliverable_id, version)
    name = path or site.start
    folder = str(request.url_for("site_file", **request.path_params | {"path": ""}).path)
    return Response(
        site.file(name),
        media_type=media_type(name) if "." in name else "text/html",
        headers={
            "Content-Security-Policy": _policy(request, folder),
            # The policy does not cover WebRTC, which could carry data to any host.
            "Connection-Allowlist": "(response-origin)",
            "Access-Control-Allow-Origin": "*",  # its scripts and fonts come from no origin
            "Cache-Control": "private, no-cache",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get(
    "/versions/{version}/site/{path:path}",
    response_class=RedirectResponse,
    dependencies=[Depends(_viewer)],
)
async def open_site(
    job_id: str,
    deliverable_id: str,
    version: int,
    path: str,
    request: Request,
    services: ServicesDep,
) -> RedirectResponse:
    """Leads to the site under an address that works inside a sandboxed frame."""
    await services.deliverables.require(job_id, deliverable_id)
    site = await services.sites.open(deliverable_id, version)
    found = path if path in site.files else site.start
    parts = request.path_params | {
        "token": services.sites.token(deliverable_id, version),
        "path": found,
    }
    target = request.url_for("site_file", **parts).path
    return RedirectResponse(target, headers={"Cache-Control": "no-store"})


def _policy(request: Request, folder: str) -> str:
    """The site may use its own files. It cannot reach Dobby, the network or the page around it."""
    own = f"{request.headers['host']}{folder}"
    return "; ".join(
        [
            "sandbox allow-scripts",
            "default-src 'none'",
            f"script-src {own} 'unsafe-inline' 'unsafe-eval' blob:",
            f"style-src {own} 'unsafe-inline'",
            f"img-src {own} data: blob:",
            f"font-src {own} data:",
            f"media-src {own} data: blob:",
            f"connect-src {own}",
            "worker-src blob:",
            "form-action 'none'",
            "base-uri 'none'",
            "frame-ancestors 'self'",
        ]
    )
