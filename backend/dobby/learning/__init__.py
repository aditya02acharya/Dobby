"""What Dobby remembers, and how it finds out whether a lesson really helps.

- `Memories`: preferences, personal facts and methods, which people can read, correct and delete.
- `Recall`: chooses the ones that fit a job, and words them as advice.
- `Lessons`: proposes candidates from finished jobs. It never puts one in use.
- `Trials`: compares work with and without a lesson, on tasks it was not learned from.
- `PromptTrials`: what the optimiser found out about other wordings of the prompts.
- `Reports`: what the records say about how well jobs go.
- `Upkeep`: the one call the worker makes regularly.

Nothing here can change a limit, a permission or a check. Lessons that try are refused, and the
rest reach a model only as advice next to rules that other code enforces.
"""

from .lessons import Lessons
from .memories import Memories
from .prompt_trials import PromptTrials
from .recall import Recall
from .report import Reports
from .trials import Trials
from .upkeep import Upkeep

__all__ = ["Lessons", "Memories", "PromptTrials", "Recall", "Reports", "Trials", "Upkeep"]
