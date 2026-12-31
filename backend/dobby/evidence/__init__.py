"""What the agent claims, the passages behind each claim, and how well they support it.

`Evidences` records claims and has them reviewed. `Conflicts` keeps disagreements between sources.
Finding a quote is done by code (`locate`, `guards`); judging support is done by a reviewer model
(`review`). The two results are stored side by side and never merged into one tick.

Import from the modules themselves: a process that makes one file needs no more than the records.
"""
