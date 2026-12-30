"""Improving a prompt with DSPy's GEPA: `optimise.py` runs it, `proposer.py` writes new wordings.

GEPA keeps a set of wordings that are each best at something. It takes one, looks at how it did on a
few train cases and why they went wrong, has a model write a better one, and keeps that if it does
better. It never sees the dev and held-out cases, which decide afterwards whether to use the result.
"""
