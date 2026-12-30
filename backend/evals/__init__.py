"""Measuring prompts and improving them.

`python -m evals --help` lists what can be done. Cases are in `cases/`, one file for each suite.
They are split into train, dev and held-out by topic, so that a prompt cannot do well on held-out
cases by having been fitted to their subject.
"""
