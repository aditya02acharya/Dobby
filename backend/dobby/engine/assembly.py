"""Building the engine from the services."""

import os
import socket

from dobby.actions.tools import ProposeEmail, ProposeRequest
from dobby.core.ids import new_id
from dobby.services import Services
from dobby.tools.base import Tool
from dobby.tools.browsing import BrowseLocal
from dobby.tools.evidence import Cite, RecordConflict, RecordFact
from dobby.tools.files import ListFiles, ReadFile
from dobby.tools.finishing import Submit
from dobby.tools.keeping import OpenPoint, Recall, RecordProgress, TakeNote
from dobby.tools.reading import OpenPage, ReadSource, SearchWeb
from dobby.tools.registering import RegisterFile
from dobby.tools.running import RunCode
from dobby.tools.workspace import Workspace
from dobby.tools.writing import EditDeliverable, WriteDeliverable

from .kit import Kit
from .lease import Leases


def build_kit(services: Services, *, lease_seconds: float = 45) -> Kit:
    worker = f"{socket.gethostname()}:{os.getpid()}:{new_id('wrk')}"
    database, clock = services.database, services.clock
    return Kit(
        database=database,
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
        checks=services.checks,
        gate=services.gate,
        memory=services.recall,
        tools=built_in_tools(services),
    )


def built_in_tools(services: Services) -> tuple[Tool, ...]:
    """All of them except `delegate`, which belongs to one job at a time."""
    database, events, clock = services.database, services.events, services.clock
    workspace = Workspace(database, services.blobs, services.sandbox, services.sources)
    return (
        SearchWeb(services.search, services.sources),
        OpenPage(services.sources, services.actions),
        ReadSource(services.sources),
        ListFiles(database, workspace),
        ReadFile(database, services.sources, services.deliverables, workspace),
        WriteDeliverable(services.deliverables),
        EditDeliverable(services.deliverables),
        RegisterFile(services.deliverables),
        RunCode(workspace, services.deliverables),
        BrowseLocal(workspace),
        Cite(services.evidences),
        RecordFact(services.facts),
        RecordConflict(database, services.conflicts),
        OpenPoint(database, events, clock),
        RecordProgress(database, events, clock),
        TakeNote(database, events, clock),
        Recall(database),
        ProposeEmail(services.actions, services.mailer),
        ProposeRequest(services.actions),
        Submit(database),
    )
