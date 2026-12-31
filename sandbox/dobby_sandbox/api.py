"""The HTTP interface. CLIENT.md is its reference."""

import asyncio
import hmac
import os
from collections.abc import Coroutine
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import StreamingResponse
from starlette.exceptions import HTTPException

from .browser_models import BrowseRequest, BrowseResult
from .confinement import Program
from .errors import CallerLeft, SandboxError, TooLarge
from .models import (
    ArchiveResult,
    CancelResult,
    ExecRequest,
    ExecResult,
    FileInfo,
    FileList,
    Health,
    Name,
    RecalculateRequest,
    RecalculateResult,
    RenderRequest,
    RenderResult,
)
from .service import Service
from .tree import Tree, chunks, new_name, split
from .workspace import Workspace

_DISCONNECT_CHECK_S = 0.5


def _service(request: Request) -> Service:
    return request.app.state.service


type Shared = Annotated[Service, Depends(_service)]


async def _authorise(service: Shared, authorization: Annotated[str, Header()] = "") -> None:
    expected = f"Bearer {service.settings.token}".encode()
    if not hmac.compare_digest(authorization.encode(), expected):
        raise HTTPException(401, "The sandbox token is missing or wrong.")


health_routes = APIRouter()
job_routes = APIRouter(prefix="/jobs/{job}", dependencies=[Depends(_authorise)])


@health_routes.get("/health")
async def health(service: Shared) -> Health:
    return Health(
        status="ok",
        running=service.runner.running,
        waiting=service.runner.waiting,
        free_bytes=service.workspaces.free_bytes(),
        max_file_bytes=service.settings.max_file_bytes,
        isolation=service.isolation,
    )


# --- Files ------------------------------------------------------------------


@job_routes.get("/files")
async def list_files(job: Name, service: Shared) -> FileList:
    return await asyncio.to_thread(service.workspaces.open(job).listing)


@job_routes.put("/files/{path:path}")
async def put_file(job: Name, path: str, request: Request, service: Shared) -> FileInfo:
    split(path)
    workspace = service.workspaces.open(job)
    partial = service.workspaces.upload_path()
    try:
        size = await _receive(request, service, workspace, partial)
        await asyncio.to_thread(workspace.files.move_in, partial, path)
    finally:
        partial.unlink(missing_ok=True)
    digest = await asyncio.to_thread(workspace.files.sha256, path)
    return FileInfo(path="/".join(split(path)), size=size, sha256=digest)


@job_routes.get("/files/{path:path}")
async def get_file(job: Name, path: str, service: Shared) -> StreamingResponse:
    return _send(service.workspaces.existing(job).files, path)


@job_routes.delete("/files/{path:path}", status_code=204)
async def delete_file(job: Name, path: str, service: Shared) -> None:
    await asyncio.to_thread(service.workspaces.existing(job).files.delete, path)


@job_routes.put("/archives/{folder:path}")
async def put_archive(job: Name, folder: str, request: Request, service: Shared) -> ArchiveResult:
    """Unpack a zip as `folder`, in the place of whatever is there."""
    split(folder)
    workspace = service.workspaces.open(job)
    partial = service.workspaces.upload_path()
    try:
        await _receive(request, service, workspace, partial)
        unpacked = await asyncio.to_thread(service.workspaces.unpack_in, workspace, partial, folder)
    finally:
        partial.unlink(missing_ok=True)
    return ArchiveResult(files=unpacked.files, total_bytes=unpacked.size)


@job_routes.get("/results/{result_id}/{name}")
async def get_result(job: Name, result_id: Name, name: str, service: Shared) -> StreamingResponse:
    return _send(service.workspaces.existing(job).results, f"{result_id}/{name}")


# --- Programs ---------------------------------------------------------------


@job_routes.post("/exec")
async def execute(job: Name, body: ExecRequest, request: Request, service: Shared) -> ExecResult:
    settings = service.settings
    if (body.argv is None) == (body.shell is None):
        raise SandboxError("Give either `argv` or `shell`.")
    workspace = service.workspaces.open(job)
    # In a full workspace programs still run, because only they can say which files may go.
    has_space = await asyncio.to_thread(service.workspaces.has_space, workspace)
    root = workspace.files.root
    cwd = root if body.cwd in (".", "") else root.joinpath(*split(body.cwd))
    run_id = body.run_id or new_name()
    before = await asyncio.to_thread(workspace.snapshot)
    program = Program(
        argv=body.argv or [],
        script=body.shell or "",
        cwd=cwd,
        timeout_s=min(body.timeout_s or settings.default_timeout_s, settings.max_timeout_s),
        write=[root],
        env=body.env,
        stdin=body.stdin.encode(),
        loopback=body.loopback,
        may_write=has_space,
    )
    outcome = await _while_connected(request, service.runner.run(job, run_id, program))
    after = service.workspaces.existing(job)  # it may have been deleted meanwhile
    disk_full = outcome.stopped_by == "disk"
    if outcome.exit_code != 0 and not disk_full:  # it may have failed for want of space
        disk_full = not has_space or not await asyncio.to_thread(
            service.workspaces.has_space, after
        )
    changed, left_out = await asyncio.to_thread(after.changes_since, before)
    return ExecResult(
        run_id=run_id,
        exit_code=outcome.exit_code,
        stdout=outcome.stdout.text,
        stderr=outcome.stderr.text,
        truncated=outcome.stdout.truncated or outcome.stderr.truncated,
        timed_out=outcome.stopped_by == "timeout",
        cancelled=outcome.stopped_by == "cancel",
        disk_full=disk_full,
        out_of_memory=outcome.out_of_memory,
        too_many_processes=outcome.stopped_by == "processes",
        duration_ms=outcome.duration_ms,
        changed_files=changed,
        changes_left_out=left_out,
        processes_left=outcome.processes_left,
    )


@job_routes.post("/exec/{run_id}/cancel")
async def cancel(job: Name, run_id: Name, service: Shared) -> CancelResult:
    return CancelResult(run_id=run_id, processes_left=await service.runner.cancel(job, run_id))


# --- Inspection -------------------------------------------------------------


@job_routes.post("/render")
async def render(job: Name, body: RenderRequest, request: Request, service: Shared) -> RenderResult:
    workspace = await _for_inspection(service, job)
    return await _while_connected(request, service.inspector.render(job, workspace, body))


@job_routes.post("/recalculate")
async def recalculate(
    job: Name, body: RecalculateRequest, request: Request, service: Shared
) -> RecalculateResult:
    workspace = await _for_inspection(service, job)
    return await _while_connected(request, service.inspector.recalculate(job, workspace, body))


@job_routes.post("/browse")
async def browse(job: Name, body: BrowseRequest, request: Request, service: Shared) -> BrowseResult:
    workspace = await _for_inspection(service, job)
    return await _while_connected(request, service.inspector.browse(job, workspace, body))


@job_routes.delete("", status_code=204)
async def delete_job(job: Name, service: Shared) -> None:
    await service.runner.cancel_all(job)
    await asyncio.to_thread(service.workspaces.remove, job)


# --- Shared by the routes ---------------------------------------------------


async def _receive(request: Request, service: Service, workspace: Workspace, target: Path) -> int:
    """Write the body to a file, and return its size once there is room for it."""
    limit = service.settings.max_file_bytes
    await asyncio.to_thread(service.workspaces.check_space, workspace)
    size = 0
    with target.open("wb") as stream:
        async for chunk in request.stream():
            size += len(chunk)
            if size > limit:
                raise TooLarge(f"A file may have at most {limit // 2**20} MB.")
            await asyncio.to_thread(stream.write, chunk)
    await asyncio.to_thread(service.workspaces.check_space, workspace, size)
    return size


async def _for_inspection(service: Service, job: str) -> Workspace:
    workspace = service.workspaces.existing(job)
    await asyncio.to_thread(service.workspaces.check_space, workspace)
    return workspace


def _send(tree: Tree, path: str) -> StreamingResponse:
    stream = tree.open(path)
    size = os.fstat(stream.fileno()).st_size
    return StreamingResponse(
        chunks(stream, size),
        media_type="application/octet-stream",
        headers={"Content-Length": str(size)},
    )


async def _while_connected[T](request: Request, work: Coroutine[None, None, T]) -> T:
    """Do the work, but end it when the caller hangs up: nobody would read the answer."""
    task = asyncio.create_task(work)
    try:
        while not task.done():
            await asyncio.wait({task}, timeout=_DISCONNECT_CHECK_S)
            if not task.done() and await request.is_disconnected():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                raise CallerLeft("The caller hung up, so the work was ended.")
        return await task
    except asyncio.CancelledError:
        task.cancel()
        raise
