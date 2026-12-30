"""What later jobs go by, and how Dobby finds out whether that and its prompts are any good.

- `KeptSentences`: what people keep. They can read, correct, go back, share and forget it.
- `KeptInJobs`: brings those that fit into a job, where each is seen.
- `Suggesting`: offers one to keep after a job. It never puts one in use.
- `Trials`: compares work with and without a sentence before everybody's jobs go by it.
- `PromptTrials`: what the optimiser found out about other wordings of the prompts.
- `Reports`: what the records say about how well jobs go.
- `Upkeep`: the one call the worker makes regularly.

Nothing here can change a limit, a permission or a check: the code that enforces them never reads
what is kept, whatever it says.
"""

from .kept import KeptSentences
from .prompt_trials import PromptTrials
from .report import Reports
from .suggesting import Suggesting
from .trials import Trials
from .upkeep import Upkeep
from .using import KeptInJobs

__all__ = [
    "KeptInJobs",
    "KeptSentences",
    "PromptTrials",
    "Reports",
    "Suggesting",
    "Trials",
    "Upkeep",
]
