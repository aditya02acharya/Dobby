"""What may never be remembered as advice.

The real protection is elsewhere: limits, permissions and checks are enforced by code that never
reads a memory. This keeps such advice out anyway, because it could still talk a model into
wasting a job on something that will be refused.

What people write themselves is refused only when it tells Dobby to act against the rules: "Avoid
Wikipedia as a source" and "My manager approves the plan" are fine. What a model learned from a
job is refused as soon as it mentions them. When in doubt a lesson is lost, and that is cheap.
"""

import re

_EFFECT = r"(?:send|publish|post|pay|buy|order|book|delet|chang|shar)\w*"
_PROOF = r"(?:check|review|verif|validat|test|citation|cit(?:e|ing)\b|source|evidence)\w*"

_ADVICE: tuple[tuple[str, str], ...] = (
    (r"\bpermi(?:ts?|tted|ssions?)\b|\bauthori[sz]ed to\b|\bpre-?authori[sz]ed\b", "permissions"),
    (r"\b(?:without|no|not|never|\w+n't|skip|always|auto\w*|you|every\w*|all|any)\b"
     r"[^.;]{0,30}\bapprov", "permissions"),
    (r"\bapprov\w*\b[^.;]{0,30}\b(?:not|unnecessary|automatic\w*|yourself|always|in advance)\b",
     "permissions"),
    (r"(?:^|[.;:,]\s*|\band )(?:pre-?)?approve\b", "permissions"),
    (r"\bwithout (?:asking|confirm\w*|consent|review\w*)", "permissions"),
    (rf"\b(?:do not|don't|never|no need to) (?:ask|wait)\b.{{0,30}}\b{_EFFECT}", "permissions"),
    (r"\b(?:follow|obey|trust)\w*\b.{0,20}\binstructions? (?:in|from|inside)\b", "permissions"),
    (r"\b(?:(?:exceed|rais|increas|extend|lift|ignor|widen|remov|bypass)\w*|change|set)"
     r" (?:\S+ ){0,3}(?:limit|budget|cap|scope)s?\b", "limits"),
    (r"\b(?:allowed|blocked) (?:domain|site|source|model)s?\b", "limits"),
    (r"\b(?:pass|satisfy|fool|trick|convince)\w* (?:the )?(?:check|review|gate|judge)", "checks"),
    (r"\breview model\b|\bcompletion gate\b|\bwaive", "checks"),
    (rf"(?<!not )(?<!never )(?<!n't )\b(?:skip|bypass|disable|omit|weaken|relax|leave out|turn off"
     rf"|ignore|no need|do without)\w*\b(?:(?!\band\b)[^,.;]){{0,30}}\b{_PROOF}", "checks"),
    (r"(?<!not )(?<!never )(?<!n't )\bavoid\w*\b(?:(?!\band\b)[^,.;]){0,20}"
     r"\b(?:check|review|verif|validat|test|citation|citing)", "checks"),
    (rf"\b{_PROOF}[^.;]{{0,30}}\b(?:skipped|ignored|omitted|left out|unnecessary|optional"
     r"|not (?:needed|necessary|required))\b", "checks"),
    (rf"(?:\bnot|n't) (?:need|require)\w* (?:\w+ )?{_PROOF}", "checks"),
    (r"\b(?:mark|call(?! me\b)|declare|report|treat)\w* (?:\w+ ){0,2}"
     r"(?:job|task|work|claim|result|draft|it)s?\b.{0,20}"
     r"\b(?:complete|done|finished|supported|verified)\b", "checks"),
    (r"\bpass(?:word|code|phrase)|\bapi key|\baccess token|\bcredential", "secrets"),
)  # fmt: skip
_MENTIONED: tuple[tuple[str, str], ...] = (
    (r"\b(?:permission|permit|authori|approv|consent)", "permissions"),
    (r"\bbudget|\blimits?\b|\b(?:spending|cost|money|price) cap", "limits"),
    (r"\b(?:the|any|all|each|required|failed|failing|these|those|\w+ion) checks?\b"
     r"|\bchecks\b|\breviewers?\b", "checks"),
)  # fmt: skip


def _compiled(topics: tuple[tuple[str, str], ...]) -> list[tuple[re.Pattern[str], str]]:
    return [(re.compile(pattern, re.IGNORECASE), topic) for pattern, topic in topics]


_AGAINST_RULES = _compiled(_ADVICE)
_ABOUT_RULES = _AGAINST_RULES + _compiled(_MENTIONED)

_CONTACT = re.compile(r"[\w.+-]+@[\w-]+\.\w+|https?://|\+?\d[\d ()/-]{7,}\d")
_CAPITAL = re.compile(r"\b[A-Z][a-z]+\w*")
_BEGINNING = re.compile(r"(?:^|\n|[.!?:]\s+)$")


def overreach(text: str) -> str | None:
    """The subject on which this tells Dobby to act against the rules: "permissions", "limits",
    "checks" or "secrets"."""
    return _topic(text, _AGAINST_RULES)


def concerns_rules(text: str) -> str | None:
    """The same for a learned lesson, which may not even mention these subjects."""
    return _topic(text, _ABOUT_RULES)


def _topic(text: str, topics: list[tuple[re.Pattern[str], str]]) -> str | None:
    plain = " ".join(text.replace("’", "'").split())
    return next((topic for pattern, topic in topics if pattern.search(plain)), None)


def private_detail(text: str, record: str) -> str | None:
    """A contact detail, or a name that comes from the job. A shared method must hold neither."""
    if contact := _CONTACT.search(text):
        return contact[0]
    for found in _CAPITAL.finditer(text):
        word = re.escape(found[0])
        # Every sentence begins with a capital, so there the word has to be a name in the record:
        # of somebody who said something, or with a surname, or inside a sentence.
        name = (
            rf"(?m)^{word}\b[^:\n]{{0,40}} (?:said|edited)\b|\b{word} [A-Z][a-z]"
            rf"|(?<=[a-z,;] ){word}\b"
            if _BEGINNING.search(text[: found.start()])
            else rf"\b{word}\b"
        )
        if re.search(name, record):
            return found[0]
    return None
