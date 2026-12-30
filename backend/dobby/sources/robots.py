"""Reading robots.txt as RFC 9309 describes it.

Python's own parser takes the first rule that matches where the standard, and every site's author,
expects the longest, and it does not know the `*` and `$` that most files use.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from urllib.parse import quote, unquote, urlsplit

_LONGEST_FILE = 500_000  # the standard asks for at least this much to be read


@dataclass(frozen=True)
class _Rule:
    allow: bool
    path: str

    def matches(self, path: str) -> bool:
        """`*` stands for anything and a final `$` for the end.

        Not as a regular expression: a file with many `*` could keep one busy for hours.
        """
        start, *others = self.path.removesuffix("$").split("*")
        last = others.pop() if others and self.path.endswith("$") else None
        if not path.startswith(start):
            return False
        position = len(start)
        for part in others:
            position = path.find(part, position)
            if position < 0:
                return False
            position += len(part)
        if last is not None:
            return path.endswith(last) and len(path) - len(last) >= position
        return position == len(path) or not self.path.endswith("$")


@dataclass(frozen=True)
class Robots:
    rules: tuple[_Rule, ...] = ()

    @classmethod
    def parse(cls, text: str, agent: str) -> Robots:
        """The rules for `agent` when the file names it, and otherwise those for everyone."""
        named: list[_Rule] = []
        common: list[_Rule] = []
        is_named = False
        for agents, rule in _rules(text[:_LONGEST_FILE]):
            if agent.lower() in agents:
                is_named = True
                named += rule
            elif "*" in agents:
                common += rule
        return cls(tuple(named if is_named else common))

    def allow(self, url: str) -> bool:
        parts = urlsplit(url)
        path = _plain(f"{parts.path or '/'}{f'?{parts.query}' if parts.query else ''}")
        matching = [rule for rule in self.rules if rule.matches(path)]
        # The longest rule decides, and between equals the one that allows.
        best = max(matching, key=lambda rule: (len(rule.path), rule.allow), default=None)
        return best is None or best.allow


def _rules(text: str) -> Iterator[tuple[set[str], list[_Rule]]]:
    """Groups: one or more agents, then their rules."""
    agents: set[str] = set()
    rules: list[_Rule] = []
    in_rules = False
    for line in text.removeprefix("\ufeff").splitlines():
        name, _, value = line.partition("#")[0].partition(":")
        name, value = name.strip().lower(), value.strip()
        if name == "user-agent":
            if in_rules:
                yield agents, rules
                agents, rules, in_rules = set(), [], False
            agents.add(value.lower())
        elif name in {"allow", "disallow"} and agents:
            in_rules = True
            if value:  # an empty Disallow forbids nothing
                rules.append(_Rule(name == "allow", _plain(value)))
    yield agents, rules


def _plain(path: str) -> str:
    """One spelling for paths that are escaped differently."""
    return quote(unquote(path), safe="/*$?&=;,:@+!~'()%")
