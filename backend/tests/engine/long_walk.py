"""A job of many rounds, walked step by step with the real records and a model that says nothing
new, so that every question it is asked can be looked at.
"""

import json
import random
from collections.abc import AsyncGenerator, Sequence
from dataclasses import dataclass, field, replace
from itertools import pairwise
from typing import Any

from dobby.contract import (
    CheckMethod,
    CheckStatus,
    ClaimKind,
    ClauseOrigin,
    CommandKind,
    CommandStatus,
    CommandTiming,
    Effect,
    JobMode,
    Phase,
    SpendPurpose,
)
from dobby.core.tokens import message_tokens, text_tokens
from dobby.engine.agents import lead_strand
from dobby.engine.assembly import build_kit
from dobby.engine.calls import run_calls
from dobby.engine.equipment import Equipped, equip
from dobby.engine.kit import Hold
from dobby.engine.log import tell
from dobby.engine.turn import ask
from dobby.engine.wording import instruction
from dobby.gateway.types import Finish, ModelCall, ModelTurn, ToolCall, Usage
from dobby.store.tables import (
    CheckRow,
    ClaimRow,
    ClauseRow,
    CommandRow,
    CutRow,
    DecisionRow,
    MessageKind,
    NoteKind,
    NoteRow,
    QuestionRow,
    RoundRow,
)
from dobby.tools.base import ToolContext, ToolResult, outside
from dobby.tools.builtin import Arguments, BuiltIn

from .harness import Engine

_TOOLS = ("read_source", "run_code", "open_page")
_AGES = 6  # times that one fact of every kind is planted
_VOCABULARY = """
bus depot charging battery diesel route tender operator council fleet range winter heating
contract supplier cost capital maintenance grid connection capacity vehicle driver passenger
timetable service electric hydrogen report figure annual average total estimate survey region
budget grant delivery warranty mileage efficiency station converter transformer planning the
of and in for with from that was were has have been will may could under over between
during
"""
_FACTS = {
    "instruction": "Never name operator CODE in any report; its bid is secret.",
    "answer": "The discount rate is that of treasury circular CODE.",
    "decision": "Use the 2024 mileage of register CODE, not the 2023 one.",
    "claim": "The grid operator confirms 11.4 MW for depot 9, file CODE.",
    "read": "Chargers of series CODE fail below minus 14 degrees.",
    "computed": "Net present value, scenario CODE: 37.2 million.",
    "failed": "The archive CODE is behind a sign-in and could not be opened.",
    "note": "Next: compare table CODE with the operator's own count.",
    "remark": "Remark: depot 4 has no room for a second transformer, survey CODE.",
    "check": "Table 3 omits depot 7; the reviewer's proof is CODE.",
}


@dataclass(frozen=True)
class Fact:
    kind: str
    code: str  # found nowhere else
    text: str


@dataclass(frozen=True)
class Asked:
    """One question to the model."""

    step: int
    round: int
    call: ModelCall
    tokens: int
    said: int  # of them, what people have said
    last_results: tuple[str, ...]  # what the tools returned to the last answer
    cuts: int  # of the view until now


class _WhatArguments(Arguments):
    what: str = ""


class _Scripted(BuiltIn):
    """Stands in for a tool that finds something."""

    schema = _WhatArguments

    def __init__(self, walk: Walk) -> None:
        self._walk = walk

    async def __call__(self, ctx: ToolContext, args: _WhatArguments) -> ToolResult:
        return self._walk.result_of(args.what)


@dataclass
class Walk:
    engine: Engine
    model: str  # such as "mock/32k"
    rounds: int = 100
    steps: int = 5  # in each
    words: int = 55  # of one instruction
    result: int = 40_000  # characters, of the largest
    vocabulary: Sequence[str] = field(default_factory=_VOCABULARY.split)
    chance: random.Random = field(default_factory=lambda: random.Random(7))
    facts: list[Fact] = field(default_factory=list)
    instructions: list[str] = field(default_factory=list)  # as they are shown
    history: int = 0  # tokens
    results: list[str] = field(default_factory=list)  # of the last answer
    planted: bool = False  # in this step
    hold: Hold = field(init=False)
    agent: Equipped = field(init=False)
    call: ModelCall = field(init=False)

    async def begin(self) -> None:
        engine = self.engine
        self.job_id = await engine.add_job(
            "Work out, depot by depot, whether the buses can be electric by 2032.",
            model=f"{engine.gateway_id}/{self.model}",
            mode=JobMode.SUBSTANTIAL,
            phase=Phase.WORK,
        )
        kit = build_kit(engine.services)
        lease = await kit.leases.claim(5)
        assert lease
        self.hold = Hold(replace(kit, models=self), lease)
        await self.hold.prepare()
        self.strand = await lead_strand(self.hold)
        async with self.hold.write() as (session, job):
            now = engine.clock.now()
            session.add(
                RoundRow(job_id=job.id, number=1, by="Owner", opened_at=now, model=job.model)
            )
            for number in range(1, 9):
                origin = ClauseOrigin.WRITTEN if number < 5 else ClauseOrigin.ASSUMED
                text = self.prose(130)
                session.add(ClauseRow(job_id=job.id, number=number, text=text, origin=origin))

    async def asked(self) -> AsyncGenerator[Asked]:
        """Every question, one after the other."""
        await self.begin()
        every = self.rounds * self.steps // _AGES or 1
        for step in range(1, self.rounds * self.steps + 1):
            yield await self._step(step, plants=step % every == every // 2 > 0)

    async def _step(self, step: int, *, plants: bool) -> Asked:
        self.engine.clock.advance(60)
        number = (step - 1) // self.steps + 1
        async with self.hold.write() as (session, job):
            job.step, job.progress_step = step, step
            now = self.engine.clock.now()
            if job.round < number:
                job.round = number
                said = self.prose(self.words * 6)
                row = await self._instruct(session, job, CommandKind.REVISE, said)
                session.add(
                    RoundRow(
                        job_id=job.id, number=number, by="Owner", opened_at=now, model=job.model,
                        first_step=step, command_id=row.id,
                    )
                )  # fmt: skip
            if plants:
                await self._plant(session, job)
        self.strand = await lead_strand(self.hold)
        self.planted = plants
        self.agent = await equip(self.hold, job, self.strand, "lead")
        before = self.results
        answered = await ask(self.hold, self.agent, SpendPurpose.WORK)
        call = self.call
        box = replace(self.agent.turn.box, by_name=dict.fromkeys(_TOOLS, _Scripted(self)))
        turn = replace(self.agent.turn, box=box)
        self.results = []
        done = await run_calls(self.hold, turn, answered.calls, answered.room)
        self.history += message_tokens(answered.said.raw) + sum(text_tokens(c.result) for c in done)
        tokens = self.agent.fixed + sum(message_tokens(each) for each in call.messages)
        said = sum(text_tokens(each) for each in self.instructions)
        cuts = len(await self.engine.rows(CutRow, self.job_id))
        return Asked(step, number, call, tokens, said, tuple(before), cuts)

    # --- the scripted model ---

    async def complete(self, call: ModelCall, *_: Any) -> ModelTurn:
        roles = [each["role"] for each in call.messages]
        assert ("user", "user") not in pairwise(roles), "some models refuse that"
        if call.purpose != SpendPurpose.WORK:
            text = "FOUND: The grid is the limit [r3].\nNEXT: Compare the depots."
            return self._turn(text, [])
        self.call = call
        calls = [self._wanted() for _ in range(self.chance.randint(2, 4))]
        text = self.prose(200)
        if self.planted:
            text += "\n" + self._fact("remark")
            calls += [("read_source", "read"), ("run_code", "computed"), ("open_page", "failed")]
        return self._turn(text, calls)

    def _wanted(self) -> tuple[str, str]:
        return self.chance.choice(_TOOLS), ""

    def _turn(self, text: str, calls: Sequence[tuple[str, str]]) -> ModelTurn:
        made = [
            ToolCall(f"call_{self.chance.randrange(16**12):012x}", name, {"what": what})
            for name, what in calls
        ]
        raw: dict[str, Any] = {"role": "assistant", "content": text, "reasoning": "Hm."}
        if made:
            raw["tool_calls"] = [
                {
                    "id": each.id,
                    "type": "function",
                    "function": {"name": each.name, "arguments": json.dumps(each.arguments)},
                }
                for each in made
            ]
        finish = Finish.TOOL_CALLS if made else Finish.STOP
        return ModelTurn(text, made, raw, finish, Usage(), self.model, "test")

    # --- what is recorded ---

    def prose(self, characters: int) -> str:
        words, size = list[str](), 0
        while size < characters:
            word = self.chance.choice(self.vocabulary)
            words.append(word if self.chance.random() < 0.95 else f"{self.chance.randint(2, 9999)}")
            size += len(words[-1]) + 1
        return " ".join(words).capitalize() + "."

    def _fact(self, kind: str) -> str:
        code = (
            f"{self.chance.choice('BCDFGHJKL')}{len(self.facts):02d}Z-{self.chance.randint(9, 99)}"
        )
        text = _FACTS[kind].replace("CODE", code)
        self.facts.append(Fact(kind, code, text))
        return text

    def result_of(self, what: str) -> ToolResult:
        text = self.prose(self.chance.choice((900, self.result // 3, self.result)))
        if what:
            text = f"{text}\n{self._fact(what)}\n{self.prose(3_000)}"
        text = outside("source 3", text)
        self.results.append(text)
        return ToolResult(text, failed=what == "failed")

    async def _instruct(self, session: Any, job: Any, kind: CommandKind, text: str) -> CommandRow:
        now = self.engine.clock.now()
        row = CommandRow(
            job_id=job.id, number=len(self.instructions) + 1, round=job.round, kind=kind, text=text,
            timing=CommandTiming.AFTER_STEP, status=CommandStatus.APPLIED, by="Owner", at=now,
            applied_at=now, applied_at_step=job.step, lines_read_at=now,
        )  # fmt: skip
        session.add(row)
        await session.flush()
        shown = instruction(row, [])
        self.instructions.append(text)
        await tell(session, self.strand, shown, MessageKind.NEWS, step=job.step, at=now)
        return row

    async def _plant(self, session: Any, job: Any) -> None:
        now, about = self.engine.clock.now(), {"job_id": job.id}
        await self._instruct(session, job, CommandKind.STEER, self._fact("instruction"))
        session.add_all(
            [
                QuestionRow(
                    **about, number=len(self.facts), text="Which discount rate applies?",
                    why="It changes the result.", changes=Effect.RESULT, asked=True,
                    answer=self._fact("answer"),
                    answered_by="Owner", asked_at=now, answered_at=now,
                ),
                DecisionRow(
                    **about, text=self._fact("decision"), rationale="Two depots are missing.",
                    by="agent", at=now,
                ),
                ClaimRow(
                    **about, number=len(self.facts), text=self._fact("claim"),
                    kind=ClaimKind.FINDING, strand_id=self.strand.id, created_at=now,
                ),
                NoteRow(
                    **about, strand_id=self.strand.id, text=self._fact("note"), created_at=now,
                    kind=NoteKind.RUNNING,
                    round=job.round,
                ),
                CheckRow(
                    **about, runner="requirement_met", name="Every depot is in the table",
                    method=CheckMethod.REVIEW, status=CheckStatus.FAILED,
                    summary=self._fact("check"), created_at=now, ran_at=now,
                ),
            ]
        )  # fmt: skip
