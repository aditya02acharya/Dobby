"""Building the engine from the services."""

import os
import socket

from dobby.actions.tools import ProposeEmail, ProposeRequest
from dobby.choices.setting_out import Choices
from dobby.core.ids import new_id
from dobby.services import Services
from dobby.tools.base import Tool
from dobby.tools.browsing import BrowseLocal
from dobby.tools.evidence import Cite, RecordConflict, RecordFact
from dobby.tools.files import ListFiles, ReadFile
from dobby.tools.finishing import Submit
from dobby.tools.keeping import OpenPoint, RecordProgress, TakeNote
from dobby.tools.looking import LookAt
from dobby.tools.looking_back import Recall
from dobby.tools.reading import OpenPage, ReadSource, SearchWeb
from dobby.tools.references import References
from dobby.tools.registering import RegisterFile
from dobby.tools.repairing import Reproduce
from dobby.tools.running import RunCode
from dobby.tools.viewing import KeepInView
from dobby.tools.weighing import WeighOptions
from dobby.tools.workspace import Workspace
from dobby.tools.writing import EditDeliverable, WriteDeliverable, WriteInALook

from .kit import Kit
from .lease import Leases


def build_kit(services: Services, *, lease_seconds: float = 45) -> Kit:
    worker = f"{socket.gethostname()}:{os.getpid()}:{new_id('wrk')}"
    database, clock = services.database, services.clock
    return Kit(
        database=database,
        blobs=services.blobs,
        events=services.events,
        clock=clock,
        leases=Leases(database, clock, worker, seconds=lease_seconds),
        preferences=services.preferences,
        prompts=services.prompts,
        models=services.model_client,
        catalogue=services.models,
        budget=services.budget,
        policy=services.policy,
        actions=services.actions,
        connections=services.connections,
        deliverables=services.deliverables,
        looks=services.looks,
        checks=services.checks,
        gate=services.gate,
        digests=services.digests,
        rounds=services.rounds,
        kept=services.kept_in_jobs,
        sources=services.sources,
        work_copies=services.work_copies,
        tools=built_in_tools(services),
    )


def built_in_tools(services: Services) -> tuple[Tool, ...]:
    """All of them except those about assistants, which belong to one job at a time."""
    database, events, clock = services.database, services.events, services.clock
    copies = services.work_copies
    workspace = Workspace(
        database,
        services.blobs,
        services.sandbox,
        services.sources,
        looks=services.looks,
        copies=copies,
    )
    references = References(database, services.sources, services.deliverables)
    return (
        SearchWeb(services.search, services.sources),
        OpenPage(services.sources, services.actions),
        ReadSource(services.sources),
        ListFiles(database, workspace),
        ReadFile(database, services.sources, services.deliverables, workspace),
        WriteDeliverable(services.deliverables),
        WriteInALook(services.deliverables, database, services.looks),
        EditDeliverable(services.deliverables),
        RegisterFile(database, services.blobs, services.deliverables, copies),
        Reproduce(database, events, services.blobs, clock, services.sandbox, services.sources),
        RunCode(workspace, services.deliverables, copies),
        BrowseLocal(workspace, services.blobs),
        LookAt(
            database,
            services.blobs,
            services.sources,
            services.deliverables,
            workspace,
            services.model_client,
            services.models,
            services.prompts,
        ),
        Cite(database, services.evidences),
        RecordFact(services.facts),
        RecordConflict(database, services.conflicts),
        WeighOptions(Choices(database, events, clock, services.evidences)),
        OpenPoint(database, events, clock),
        RecordProgress(database, events, clock),
        TakeNote(database, events, clock),
        Recall(database, references),
        KeepInView(database, references),
        ProposeEmail(services.actions, services.mailer),
        ProposeRequest(services.actions),
        Submit(database, services.deliverables, services.sandbox),
    )
