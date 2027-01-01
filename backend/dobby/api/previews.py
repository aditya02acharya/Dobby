"""Running a website that a job delivers inside a frame of the web app."""

import asyncio

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response

from dobby.core.errors import Invalid, NotFound
from dobby.core.preview_policy import policy
from dobby.deliverables.content_block import Content, content_of
from dobby.deliverables.formats import WEB_PAGES, ending, media_type
from dobby.deliverables.preview import leads_to, prepared

from .dependencies import ServicesDep, job_viewer

router = APIRouter(prefix="/jobs/{job_id}/deliverables/{deliverable_id}", tags=["deliverables"])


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
    kind = media_type(name) if "." in name else "text/html"
    data = site.file(name)
    return Response(
        prepared(data) if kind == "text/html" else data,
        media_type=kind,
        headers={
            "Content-Security-Policy": policy(f"{request.headers['host']}{folder}"),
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
    dependencies=[Depends(job_viewer)],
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


@router.get("/versions/{version}/links", dependencies=[Depends(job_viewer)])
async def links(job_id: str, deliverable_id: str, version: int, services: ServicesDep) -> list[str]:
    """The addresses outside that the pages lead to. The app opens these for them, after a press."""
    await services.deliverables.require(job_id, deliverable_id)
    site = await services.sites.open(deliverable_id, version)
    pages = [data for name, data in site.files.items() if ending(name) in WEB_PAGES]
    found = await asyncio.to_thread(lambda: [link for page in pages for link in leads_to(page)])
    return list(dict.fromkeys(found))


@router.get("/versions/{version}/content-block", dependencies=[Depends(job_viewer)])
async def content_block(
    job_id: str, deliverable_id: str, version: int, services: ServicesDep
) -> Content:
    """The questions and answers that an interactive page carries, for a person to look through."""
    await services.deliverables.require(job_id, deliverable_id)
    site = await services.sites.open(deliverable_id, version)
    try:
        content = content_of(site.file(site.start).decode("utf-8", "replace"))
    except Invalid as error:
        raise NotFound(error.message) from error
    if content is None:
        raise NotFound("This page has no list of its questions.")
    return content
