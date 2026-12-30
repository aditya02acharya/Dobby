"""Running GEPA on one prompt. DSPy is an extra: `uv sync --extra optimise`."""

import asyncio
import json
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from threading import Event
from typing import Any

import dspy
from dspy.teleprompt.gepa.gepa_utils import ScoreWithFeedback
from gepa.utils.stop_condition import ScoreThresholdStopper

from dobby.core.errors import DobbyError
from dobby.prompts.files import PromptFile
from evals.asking import Answerer
from evals.cases import Case, Split
from evals.grading import Grade
from evals.runner import Result, answer
from evals.suites import Question, Suite

from .proposer import Improvement, Proposer, longest_allowed, with_instructions

_AT_A_TIME = 4  # cases behind each new wording
_THREADS = 4


@dataclass(frozen=True)
class Found:
    prompt: PromptFile  # the best wording, which may be the original
    changed: bool
    stopped_by: str = ""  # why the search ended early


class _Program(dspy.Module):
    """One prompt as DSPy sees it. Only the instructions are DSPy's to change: the question is built
    and sent by the same code as in every other evaluation, so results can be compared."""

    def __init__(self, instructions: str, attempt: Callable[[str, str], Result]) -> None:
        super().__init__()
        self.prompt = dspy.Predict(dspy.make_signature("case -> answer", instructions))
        self._attempt = attempt

    def forward(self, case: str, shown: str) -> dspy.Prediction:
        result = self._attempt(_words(self.prompt), case)
        said = result.answer
        text = said if isinstance(said, str) else json.dumps(said, ensure_ascii=False)
        if dspy.settings.trace is not None:
            told = dspy.Prediction(answer=text)
            dspy.settings.trace.append((self.prompt, {"case": shown}, told))
        feedback = result.feedback or ("Right." if result.passed else result.error)
        return dspy.Prediction(answer=text, score=result.score, feedback=feedback)


class Search:
    """GEPA works in threads, and our client in the event loop. This connects the two."""

    def __init__(
        self,
        suite: Suite,
        original: PromptFile,
        answerer: Answerer,
        writer: Answerer,
        loop: asyncio.AbstractEventLoop,
    ) -> None:
        self._suite = suite
        self._original = original
        self._answerer = answerer
        self._writer = writer
        self._loop = loop
        self._cases = {case.id: case for case in suite.of(Split.TRAIN)}
        self._over = Event()
        self.stopped_by = ""

    def __deepcopy__(self, _: object) -> Search:
        return self  # GEPA copies the program for every wording, and all of them ask through this

    def run(self, calls: int, seed: int) -> str:
        """The best instructions. Blocks, so it runs in a thread of its own."""
        examples = [
            dspy.Example(case=case.id, shown=_shown(case)).with_inputs("case", "shown")
            for case in self._cases.values()
        ]
        gepa = dspy.GEPA(
            metric=_metric,
            max_metric_calls=calls,
            reflection_minibatch_size=min(_AT_A_TIME, len(examples)),
            instruction_proposer=Proposer(
                self._original, self._write, longest_allowed(self._original)
            ),
            use_merge=False,  # there is only one part, so nothing could be merged
            num_threads=_THREADS,
            seed=seed,
            gepa_kwargs={
                "stop_callbacks": [lambda _: self._over.is_set(), ScoreThresholdStopper(1.0)]
            },
        )
        program = _Program(self._original.system, self._attempt)
        # Scored on the train cases, so that the dev cases remain a fair test for the gate.
        best = gepa.compile(program, trainset=examples, valset=examples)
        return _words(best.prompt)

    def _attempt(self, instructions: str, case_id: str) -> Result:
        if self._over.is_set():  # GEPA finishes its round, and that must cost nothing more
            case = self._cases[case_id]
            return Result.of(case, Grade(0.0, passed=False), error=self.stopped_by)
        prompt = with_instructions(self._original, instructions)
        result = self._wait(
            answer(self._answerer, self._suite, prompt, self._cases[case_id], side="search")
        )
        if result.error:
            self.stop(result.error)
        return result

    def _write(self, question: Question) -> Improvement:
        try:
            return self._wait(self._writer.ask(question, Improvement, side="writer"))
        except DobbyError as problem:
            self.stop(problem.message)
            return Improvement(cause="", instructions="")

    def stop(self, reason: str) -> None:
        """End with the best wording so far. The gateway client has tried again before this."""
        self.stopped_by = self.stopped_by or reason
        self._over.set()

    def _wait[T](self, work: Coroutine[Any, Any, T]) -> T:
        return asyncio.run_coroutine_threadsafe(work, self._loop).result()


async def optimise(
    suite: Suite,
    original: PromptFile,
    answerer: Answerer,
    writer: Answerer,
    *,
    calls: int,
    seed: int = 0,
) -> Found:
    dspy.disable_logging()  # its lines are about its own workings; the progress bar remains
    search = Search(suite, original, answerer, writer, asyncio.get_running_loop())
    try:
        words = await asyncio.to_thread(search.run, calls, seed)
    except asyncio.CancelledError:
        search.stop("It was interrupted.")  # the thread would go on asking and paying
        raise
    changed = words.strip() != original.system
    best = with_instructions(original, words) if changed else original
    return Found(best, changed, search.stopped_by)


def _words(prompt: dspy.Predict) -> str:
    signature: Any = prompt.signature  # typed as possibly None, which ours never is
    return signature.instructions


def _metric(
    gold: dspy.Example,  # noqa: ARG001  DSPy decides the arguments
    pred: dspy.Prediction,
    *_: object,
    **__: object,
) -> ScoreWithFeedback:
    return ScoreWithFeedback(score=pred.score, feedback=pred.feedback)


def _shown(case: Case) -> str:
    """A case for the model that writes instructions, without what is the same for every case."""
    parts = [f"{name}: {value}" for name, value in case.input.items() if name != "tests" and value]
    return "\n".join(parts)
