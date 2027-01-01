"""Everything the API and the worker share, built once in each process.

To add a service: add a field, and build it in `build_services` from the ones above it.
"""

from dataclasses import dataclass
from functools import partial

import httpx2

from dobby.actions.email import EmailExecutor
from dobby.actions.executors import Executors
from dobby.actions.ledger import Actions
from dobby.actions.mail import Mailer, demonstration_mail
from dobby.actions.mcp_call import McpExecutor
from dobby.actions.opening import OpeningExecutor
from dobby.actions.policy import Policy
from dobby.actions.web_request import WebRequestExecutor, build_public_transport
from dobby.budget.ledger import Budget
from dobby.checks import Checks, Gate
from dobby.checks.catalogue import REGISTRY
from dobby.checks.context import Bench
from dobby.checks.digest import Digests
from dobby.choices.reading import ChoiceReader
from dobby.connections.client import McpClient
from dobby.connections.servers import Servers
from dobby.connections.service import Connections
from dobby.core.answers import limited
from dobby.core.clock import Clock, SystemClock
from dobby.core.config import Settings
from dobby.core.crypto import KeyRing, SecretBox
from dobby.core.logs import Redactor
from dobby.deliverables.changes import Changes
from dobby.deliverables.facts import Facts
from dobby.deliverables.looks.service import Looks
from dobby.deliverables.originals import Originals
from dobby.deliverables.service import Deliverables
from dobby.deliverables.sites import Sites
from dobby.engine.said import SaidShare
from dobby.evidence.claims import Evidences
from dobby.evidence.conflicts import Conflicts
from dobby.gateway.admission import Admission
from dobby.gateway.client import ModelClient
from dobby.gateway.credentials import Credentials
from dobby.gateway.environment import EnvironmentGateways
from dobby.gateway.gateways import Gateways
from dobby.gateway.hiding import Hiding
from dobby.gateway.journal import Journal
from dobby.gateway.payments import Payments
from dobby.gateway.probe import Probe
from dobby.gateway.receipts import Receipts
from dobby.gateway.registry import ModelRegistry
from dobby.gateway.sign_in.tokens import Tokens
from dobby.gateway.starter import StarterModels
from dobby.gateway.transport import Transport
from dobby.jobs.answering import Answers
from dobby.jobs.brief import Briefs
from dobby.jobs.choices import ChoiceChanges
from dobby.jobs.commands import Commands
from dobby.jobs.creation import JobCreation
from dobby.jobs.departure import Departures
from dobby.jobs.desk import Desks
from dobby.jobs.detail import JobReader
from dobby.jobs.history import RoundHistory
from dobby.jobs.models import ModelChoices
from dobby.jobs.removal import Removal
from dobby.jobs.rounds import Rounds
from dobby.jobs.service import Jobs
from dobby.jobs.sharing import Sharing
from dobby.jobs.terms import Terms
from dobby.jobs.verdicts import Verdicts
from dobby.jobs.why import Whys
from dobby.jobs.workspaces import Workspaces
from dobby.learning import (
    KeptInJobs,
    KeptSentences,
    PromptTrials,
    Reports,
    Suggesting,
    Trials,
    Upkeep,
)
from dobby.learning.comparison import Comparison
from dobby.organisation.people import People
from dobby.organisation.preferences import Preferences
from dobby.organisation.sessions import Sessions
from dobby.prompts.registry import Prompts
from dobby.sandbox.client import Sandbox
from dobby.sources.extraction.extractor import Extractor
from dobby.sources.fetch import Fetcher
from dobby.sources.files import Files
from dobby.sources.library import Sources
from dobby.sources.materials import Materials
from dobby.sources.pages import Pages
from dobby.sources.search.search import Search
from dobby.sources.setup import build_connection_transport, build_fetcher, build_search
from dobby.standing.ending import Endings
from dobby.standing.hooks import Hooks
from dobby.standing.records import StandingReader
from dobby.standing.reports import RunReports
from dobby.standing.runs import Runs
from dobby.standing.scheduler import Scheduler
from dobby.standing.service import StandingWorks
from dobby.standing.watching import PageWatch
from dobby.store.blobs import Blobs
from dobby.store.events import EventLog
from dobby.store.files import FileStore
from dobby.store.garbage import GarbageCollector
from dobby.store.pairing import Pairing
from dobby.store.session import Database
from dobby.system.heartbeat import Heartbeat
from dobby.system.status import SystemReader
from dobby.tools.workcopy import WorkCopies

_LARGEST_TOKEN_ANSWER = 1024 * 1024  # bytes


@dataclass(frozen=True)
class Services:
    settings: Settings
    redactor: Redactor
    clock: Clock
    secrets: SecretBox
    database: Database
    events: EventLog
    blobs: Blobs
    pairing: Pairing
    garbage: GarbageCollector
    files: Files
    materials: Materials
    sandbox: Sandbox
    fetcher: Fetcher
    search: Search
    sources: Sources
    pages: Pages
    people: People
    sessions: Sessions
    preferences: Preferences
    prompts: Prompts
    kept: KeptSentences
    kept_in_jobs: KeptInJobs
    suggesting: Suggesting
    learning_reports: Reports
    prompt_trials: PromptTrials
    upkeep: Upkeep
    policy: Policy
    budget: Budget
    transport: Transport
    tokens: Tokens
    credentials: Credentials
    gateways: Gateways
    environment_gateways: EnvironmentGateways
    starter_models: StarterModels
    models: ModelRegistry
    model_client: ModelClient
    probe: Probe
    receipts: Receipts
    mailer: Mailer
    actions: Actions
    connections: Connections
    deliverables: Deliverables
    changes: Changes
    looks: Looks
    work_copies: WorkCopies
    sites: Sites
    facts: Facts
    conflicts: Conflicts
    evidences: Evidences
    checks: Checks
    gate: Gate
    digests: Digests
    jobs: Jobs
    commands: Commands
    rounds: Rounds
    round_history: RoundHistory
    whys: Whys
    briefs: Briefs
    answers: Answers
    choices: ChoiceChanges
    choice_reader: ChoiceReader
    terms: Terms
    verdicts: Verdicts
    workspaces: Workspaces
    desks: Desks
    standing: StandingWorks
    scheduler: Scheduler
    hooks: Hooks
    system: SystemReader
    heartbeat: Heartbeat

    async def prepare(self) -> None:
        """What a fresh installation needs before it can answer. Harmless to repeat."""
        self.secrets.prepare()
        await self.pairing.prepare()
        await self.people.ensure_owner()
        await self.environment_gateways.ensure()

    async def close(self) -> None:
        await self.actions.close()  # an effect under way ends and is recorded first
        await self.fetcher.close()
        await self.search.close()
        await self.sandbox.close()
        await self.tokens.close()
        await self.transport.close()
        await self.events.close()
        await self.database.close()


def build_services(settings: Settings, clock: Clock | None = None) -> Services:
    """Connects nothing and writes nothing: that happens on first use."""
    clock = clock or SystemClock()
    redactor = Redactor()
    for secret in settings.secrets():
        redactor.learn(secret)
    keys = KeyRing(settings.key_file)
    secrets = SecretBox(keys, on_open=redactor.learn)
    database = Database(settings.database_url.get_secret_value())
    events = EventLog(database, clock)
    blobs = Blobs(settings.blob_dir)
    pairing = Pairing(database, blobs, clock)
    extractor = Extractor(clock)
    fetcher = build_fetcher(settings, clock)
    sources = Sources(database, events, blobs, clock, fetcher, extractor)
    preferences = Preferences(database, events, clock)
    policy = Policy(database, preferences)
    budget = Budget(database, events, clock, preferences, policy)
    transport = Transport(build_connection_transport(settings))
    asks_for_tokens = httpx2.AsyncClient(
        transport=build_connection_transport(settings),
        event_hooks=limited(lambda _: _LARGEST_TOKEN_ANSWER),
    )
    tokens = Tokens(asks_for_tokens, clock)
    credentials = Credentials(secrets, tokens, clock)
    models = ModelRegistry(database, events, clock)
    starter_models = StarterModels(database, preferences, models)
    gateways = Gateways(
        database,
        events,
        clock,
        credentials,
        transport,
        models,
        settings.demo_gateway_url,
        starter_models,
    )
    admission = Admission(preferences, policy)
    prompts = Prompts(database, events, clock)
    model_client = ModelClient(
        transport,
        gateways,
        models,
        admission,
        Payments(budget, clock),
        Journal(database, events),
        Hiding(database, blobs),
        prompts,
        clock,
    )
    kept = KeptSentences(database, events, clock, preferences)
    suggesting = Suggesting(
        database, events, blobs, clock, preferences, prompts, model_client, kept
    )
    comparison = Comparison(database, prompts, model_client)
    sandbox = Sandbox(settings.sandbox_url, settings.read_sandbox_token)
    looks = Looks(database, blobs, clock)
    originals = Originals(database, blobs, looks)
    deliverables = Deliverables(database, events, blobs, clock, sandbox, extractor, originals)
    changes = Changes(database, events, blobs, clock, sandbox, extractor)
    facts = Facts(database, events, blobs, clock)
    conflicts = Conflicts(database, events, clock)
    evidences = Evidences(database, events, blobs, clock, prompts, model_client, conflicts)
    mailer = Mailer(demonstration_mail(settings))
    servers = Servers(
        database, events, clock, secrets, McpClient(partial(build_connection_transport, settings))
    )
    executors = Executors.of(
        [
            EmailExecutor(mailer, deliverables, blobs, database, clock, settings),
            WebRequestExecutor(partial(build_public_transport, settings), secrets, settings),
            McpExecutor(servers, settings, sources, policy),
            OpeningExecutor(sources, policy, settings),
        ]
    )
    actions = Actions(database, events, clock, policy, executors)
    files = Files(FileStore(database, blobs, clock), blobs, extractor)
    search = build_search(settings, clock, database, preferences)
    pages = Pages(fetcher, extractor, blobs)
    bench = Bench(
        database=database,
        blobs=blobs,
        changes=changes,
        clock=clock,
        looks=looks,
        conflicts=conflicts,
        deliverables=deliverables,
        evidences=evidences,
        fetcher=fetcher,
        models=model_client,
        prompts=prompts,
        sandbox=sandbox,
    )
    gate = Gate(database, events, preferences, REGISTRY, clock, blobs)
    checks = Checks(database, events, preferences, REGISTRY, gate, bench)
    model_choices = ModelChoices(models)
    choice_reader = ChoiceReader(database, blobs)
    materials = Materials(database, events, clock)
    creation = JobCreation(database, events, clock, preferences, model_choices, materials)
    rounds = Rounds(database, events, clock, blobs, preferences, policy, model_choices)
    round_history = RoundHistory(database, clock, blobs)
    job_reader = JobReader(
        database=database,
        clock=clock,
        preferences=preferences,
        policy=policy,
        budget=budget,
        gate=gate,
        checks=checks,
        actions=actions,
        evidences=evidences,
        conflicts=conflicts,
        deliverables=deliverables,
        facts=facts,
        materials=materials,
        rounds=round_history,
        choices=choice_reader,
        said=SaidShare(models),
    )
    commands = Commands(database, events, clock, materials, rounds, actions, checks)
    removal = Removal(database, events, clock, preferences, files, budget, commands)
    endings = Endings(events)
    runs = Runs(database, events, clock, creation, commands, files, endings)
    watch = PageWatch(database, events, clock, preferences, pages, runs, endings)
    run_reports = RunReports(database, events, clock, preferences, deliverables, endings)
    standing_reader = StandingReader(secrets)
    return Services(
        settings=settings,
        redactor=redactor,
        clock=clock,
        secrets=secrets,
        database=database,
        events=events,
        blobs=blobs,
        pairing=pairing,
        garbage=GarbageCollector(database, blobs, clock, pairing),
        files=files,
        materials=materials,
        sandbox=sandbox,
        fetcher=fetcher,
        search=search,
        sources=sources,
        pages=pages,
        people=People(database, events, clock, Departures(events, clock, commands, endings)),
        sessions=Sessions(database, clock),
        preferences=preferences,
        prompts=prompts,
        kept=kept,
        kept_in_jobs=KeptInJobs(database, events, clock, kept),
        suggesting=suggesting,
        learning_reports=Reports(database),
        prompt_trials=PromptTrials(database),
        upkeep=Upkeep(kept, suggesting, Trials(database, events, clock, comparison)),
        policy=policy,
        budget=budget,
        transport=transport,
        tokens=tokens,
        credentials=credentials,
        gateways=gateways,
        environment_gateways=EnvironmentGateways(
            settings, database, gateways, models, preferences, starter_models
        ),
        starter_models=starter_models,
        models=models,
        model_client=model_client,
        probe=Probe(model_client, models),
        receipts=Receipts(database, transport, gateways, budget, clock),
        mailer=mailer,
        actions=actions,
        connections=Connections(database, events, clock, servers, sources, actions),
        deliverables=deliverables,
        changes=changes,
        looks=looks,
        work_copies=WorkCopies(database, blobs, sandbox),
        sites=Sites(originals, clock, keys),
        facts=facts,
        conflicts=conflicts,
        evidences=evidences,
        checks=checks,
        gate=gate,
        digests=Digests(gate, model_client, prompts, preferences, blobs, clock),
        jobs=Jobs(database, preferences, creation, job_reader, removal, Sharing(database, events)),
        commands=commands,
        rounds=rounds,
        round_history=round_history,
        whys=Whys(database, preferences, REGISTRY),
        briefs=Briefs(database, events, clock, checks, materials, gate),
        answers=Answers(database, events, clock, checks, gate, commands, rounds, materials),
        choices=ChoiceChanges(database, events, clock, checks, gate, choice_reader),
        choice_reader=choice_reader,
        terms=Terms(database, events, clock, preferences, policy, actions, checks, model_choices),
        verdicts=Verdicts(database, events, clock),
        workspaces=Workspaces(database, clock, sandbox),
        desks=Desks(database, clock, preferences),
        standing=StandingWorks(
            database, events, clock, secrets, preferences, model_choices, standing_reader, runs
        ),
        scheduler=Scheduler(database, clock, runs, watch, run_reports, endings),
        hooks=Hooks(database, clock),
        system=SystemReader(database, clock, pairing, can_send_email=mailer.ready),
        heartbeat=Heartbeat(database, clock, sandbox, search),
    )
