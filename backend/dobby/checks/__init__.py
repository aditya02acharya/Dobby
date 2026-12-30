"""Checks and the completion gate: the only basis for calling a job complete.

`Checks` plans, runs, waives and lists checks. `Gate` turns what was recorded into an outcome.
`catalogue.REGISTRY` holds every check there is. Neither service reads anything an agent says about
its own work: they look at stored files, rows and what a program or an independent reviewer found.
"""

from .gate import Gate
from .service import Checks

__all__ = ["Checks", "Gate"]
