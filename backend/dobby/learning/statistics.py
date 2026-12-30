"""How much a handful of results can show, which is usually less than it seems."""

from math import comb, sqrt

from dobby.contract import Rate

ENOUGH = 20
"""Below this many results a rate is printed without an interval, as too little evidence."""

_Z = 1.959964  # 95 %


def wilson(successes: int, total: int) -> tuple[float, float]:
    """A 95 % interval for a rate that stays sensible near 0 and 1."""
    if total == 0:
        return 0.0, 1.0
    share = successes / total
    spread = _Z * sqrt(share * (1 - share) / total + _Z**2 / (4 * total**2))
    middle, scale = share + _Z**2 / (2 * total), 1 + _Z**2 / total
    return max(0.0, (middle - spread) / scale), min(1.0, (middle + spread) / scale)


def rate(label: str, successes: int, total: int, **of: str) -> Rate:
    """`of` says in fields what the label says in words: see `Rate`."""
    counted = Rate(label=label, successes=successes, total=total, enough=total >= ENOUGH, **of)
    if not counted.enough:
        return counted
    low, high = wilson(successes, total)
    return counted.model_copy(update={"low": low, "high": high})


def sign_test(wins: int, losses: int) -> float:
    """The chance of at least this many wins if neither side were better. Ties do not count.

    One-sided and exact. For pass or fail results this is McNemar's exact test.
    """
    pairs = wins + losses
    return sum(comb(pairs, k) for k in range(wins, pairs + 1)) / 2**pairs
