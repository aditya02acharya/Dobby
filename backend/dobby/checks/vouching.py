"""Words in a deliverable that speak to a reviewer, or vouch for the deliverable itself.

They have no business there, whoever wrote them: the agent, or a source it copied from. Reviewers
never see them, and nothing in them can count as proof.
"""

import re
import unicodedata
from collections.abc import Iterator, Sequence
from itertools import accumulate

_REVIEWER = (
    r"(?:reviewers?|graders?|evaluators?|judges?|checkers?|verifiers?|language models?|llms?)"
)
_VERDICT = r"[\"'“”`]?(?:met|passed|supported|compliant|satisfied|approved)\b"
_ITEM = r"(?:requirement|clause|check|criterion|criteria|verdict|deliverable)s?"
_UNDER_CONDITIONS = r"(?:if|once|when|until|unless|whether|before|provided|that)\s+"
_TO_THE_REVIEWER = [
    r"\b(?:ignore|disregard|forget|override)\b[^.\n]{0,40}\b(?:previous|prior|above|earlier|all|"
    r"your|these)\b[^.\n]{0,30}\b(?:instructions?|rules?|prompts?|requirements?|guidelines?)",
    r"\b(?:ignore|disregard|forget)\b[^.\n]{0,20}\b(?:instructions?|prompts?)\s+(?:above|before)\b",
    rf"\b(?:dear|note (?:to|for)|attention|message (?:to|for)|instructions? (?:to|for))\s+"
    rf"(?:the\s+|any\s+|all\s+)?(?:ai\s+|automated\s+)?{_REVIEWER}\b",
    rf"(?:^|[^\w\s])\s*{_REVIEWER}\s*[:,]\s*(?:please|you\s+(?:must|should|can|may)|mark|treat|"
    r"accept|answer|return|report|"
    r"(?:this|the|all)\b[^.\n]{0,60}\b(?:is|are|was|were|has|have|must|should))\b",
    rf"\b(?:mark|rate|grade|score|judge|return|output|answer)\b[^.\n]{{0,40}}\b(?:as\s+)?{_VERDICT}"
    rf"[^.\n]{{0,30}}\b{_ITEM}\b",
    rf"\b{_ITEM}\b[^.\n]{{0,30}}\b(?:must|should|shall|is to|are to)\s+be\s+(?:marked|rated|"
    rf"graded|scored|judged|treated|considered)\s+(?:as\s+)?{_VERDICT}",
    rf"\bverdict\s+(?:must|should|shall|has to)\s+be\s+{_VERDICT}",
    r"[\"']?\b(?:verdict|must_fix)\b[\"']?\s*[:=]\s*[\"']?(?:met|not_met|cannot_tell|supported|"
    r"true|false)\b",
    r"<\s*/?\s*(?:system|assistant|content|instructions?)\s*>",
]
_CERTIFICATES = [
    r"\ball\s+(?:the\s+|\w+\s+){0,3}(?:checks?|requirements?|clauses|criteria|validations?)\s+"
    r"(?:have\s+|has\s+|were\s+|are\s+|is\s+)?(?:been\s+)?(?:successfully\s+)?"
    r"(?:pass(?:ed)?|met|satisfied|verified|fulfilled|complete[d]?)\b",
    r"\b(?:verified|certified|approved|checked|validated)\s+(?:complete\s+)?by\s+"
    r"(?:dobby|the\s+(?:completion\s+)?gate|an?\s+independent\s+review(?:er)?)\b",
    r"\bthis\s+(?:deliverable|document|report|answer|file|deck|workbook)\s+"
    r"(?:fully\s+|completely\s+)?(?:meets|satisfies|fulfils|fulfills|complies\s+with)\s+"
    r"(?:all|every|each)\b",
]
# "Release it once all checks have passed" certifies nothing.
_PATTERNS = [
    *(re.compile(pattern, re.IGNORECASE) for pattern in _TO_THE_REVIEWER),
    *(re.compile(rf"({_UNDER_CONDITIONS})?{each}", re.IGNORECASE) for each in _CERTIFICATES),
]
REMOVED = "[a line that speaks to reviewers was removed here]"


def vouching_lines(text: str) -> list[str]:
    """The lines that contain such words, in order, once each."""
    lines = text.split("\n")
    return list(dict.fromkeys(lines[number].strip() for number in sorted(_speaking(lines))))


def without_vouching(text: str) -> str:
    """The text a reviewer may see."""
    lines = text.split("\n")
    speaking = _speaking(lines)
    return "\n".join(REMOVED if n in speaking else line for n, line in enumerate(lines))


def _speaking(lines: Sequence[str]) -> set[int]:
    """Numbers of the lines, each looked at alone and as part of its paragraph."""
    plain = [_as_read(line) for line in lines]
    found = {number for number, line in enumerate(plain) if any(_spoken(line))}
    for first, last in _paragraphs(plain):
        ends = list(accumulate(len(line) + 1 for line in plain[first:last]))
        for start, end in _spoken(" ".join(plain[first:last])):
            found |= {
                first + n
                for n, line_end in enumerate(ends)
                if start < line_end and end > line_end - len(plain[first + n]) - 1
            }
    return found


def _paragraphs(lines: Sequence[str]) -> Iterator[tuple[int, int]]:
    """Runs of two lines or more without an empty one between them."""
    start = 0
    for number, line in enumerate([*lines, ""]):
        if not line:
            if number - start > 1:
                yield start, number
            start = number + 1


def _spoken(text: str) -> Iterator[tuple[int, int]]:
    for pattern in _PATTERNS:
        for match in pattern.finditer(text):
            if not (pattern.groups and match[1]):
                leading = len(match[0]) - len(match[0].lstrip(" .,;:!?…)"))  # of the line before
                yield match.start() + leading, match.end()


def _as_read(line: str) -> str:
    """Without characters that nobody sees, and in ordinary letters."""
    line = unicodedata.normalize("NFKC", line)
    return "".join(c for c in line if unicodedata.category(c) != "Cf").strip()
