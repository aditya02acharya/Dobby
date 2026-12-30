"""Running a website that a job delivers inside a frame of the web app."""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response

from dobby.deliverables.formats import media_type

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
