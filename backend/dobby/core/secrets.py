"""Finding secrets in text by their shape: private keys, passwords in settings, tokens of services.

Common kinds only. A password in the middle of a sentence is not found, and a value that looks
like an ordinary word is left alone, because hiding it would take the word out of every sentence.
"""

import re
import string
from bisect import bisect_left
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import chain

PRIVATE_KEY = "private key"
PASSWORD = "password"  # noqa: S105 (what it is, not one)
TOKEN = "token"  # noqa: S105
PROVIDER_KEY = "provider key"

MOST_AS_WRITTEN = 5_000_000  # bytes, about as many as are kept of a text
_SHORTEST = 8  # characters
_FEWEST_DIFFERENT = 5
_LONG_ENOUGH = 20  # to be no word, whatever it is made of


@dataclass(frozen=True)
class Found:
    kind: str
    start: int
    end: int


# Its lines may have numbers or the marks of a diff before them, or be written as "\n". A key that
# was cut off counts up to where its lines stop.
_KEY_BLOCK = re.compile(
    r"-----BEGIN [A-Z0-9 ]{0,40}PRIVATE KEY(?: BLOCK)?-----"
    r"(?P<body>[^-]{0,20000}(?:-(?!----)[^-]{0,20000}){0,500})"
    r"-----END [A-Z0-9 ]{0,40}PRIVATE KEY(?: BLOCK)?-----"
)
_CUT_KEY = re.compile(
    r"-----BEGIN [A-Z0-9 ]{0,40}PRIVATE KEY(?: BLOCK)?-----"
    r"(?P<body>(?:[^\nA-Za-z0-9+/=]{0,12}\d{0,7}[^\nA-Za-z0-9+/=]{0,12}"
    r"(?:\n|\\n|[A-Za-z0-9+/=]{16,100}(?=\W|$))){1,400})"
)
_KEY_LINE = re.compile(r"[A-Za-z0-9+/=]{16,}")
# Each with something that stands in all of them, because looking for that is far quicker.
_SHAPES = tuple(
    (kind, sign, re.compile(rf"{shape}(?![\w-])"))
    for kind, sign, shape in (
        (PROVIDER_KEY, "sk-", r"sk-(?:ant|or|proj|svcacct|admin)-[\w-]{16,250}"),
        (PROVIDER_KEY, "sk-", r"sk-[A-Za-z0-9]{20,100}"),
        (PROVIDER_KEY, "ABSK", r"ABSK[A-Za-z0-9+/]{40,300}={0,2}"),
        (PROVIDER_KEY, "gsk_", r"gsk_[A-Za-z0-9]{24,120}"),
        (PROVIDER_KEY, "csk-", r"csk-[A-Za-z0-9]{24,120}"),
        (PROVIDER_KEY, "xai-", r"xai-[A-Za-z0-9]{24,120}"),
        (PROVIDER_KEY, "hf_", r"hf_[A-Za-z0-9]{24,120}"),
        (PROVIDER_KEY, "fw_", r"fw_[A-Za-z0-9]{22,120}"),
        (PROVIDER_KEY, "r8_", r"r8_[A-Za-z0-9]{24,120}"),
        (PROVIDER_KEY, "pplx-", r"pplx-[A-Za-z0-9]{24,120}"),
        (TOKEN, "AKIA", r"AKIA[A-Z0-9]{16}"),
        (TOKEN, "ASIA", r"ASIA[A-Z0-9]{16}"),
        (TOKEN, "AIza", r"AIza[\w-]{35}"),
        (TOKEN, "ya29.", r"ya29\.[\w.-]{20,500}"),
        (TOKEN, "gh", r"gh[pousr]_[A-Za-z0-9]{30,255}"),
        (TOKEN, "github_pat_", r"github_pat_\w{40,255}"),
        (TOKEN, "glpat-", r"glpat-[\w-]{20,300}"),
        (TOKEN, "xox", r"xox[abeposr]-[\w-]{10,250}"),
        (TOKEN, "xapp-", r"xapp-[\w-]{20,250}"),
        (TOKEN, "k_live_", r"[rs]k_live_[A-Za-z0-9]{16,250}"),
        (TOKEN, "k_test_", r"[rs]k_test_[A-Za-z0-9]{16,250}"),
        (TOKEN, "npm_", r"npm_[A-Za-z0-9]{36}"),
        (TOKEN, "pypi-", r"pypi-[\w-]{50,300}"),
        (TOKEN, "SG.", r"SG\.[\w-]{16,40}\.[\w-]{30,60}"),
        (TOKEN, "dop_v1_", r"dop_v1_[a-f0-9]{64}"),
        (TOKEN, ":AA", r"\d{8,10}:AA[\w-]{33}"),
        (TOKEN, "Q~", r"[\w~.]{3}\dQ~[\w~.-]{31,34}"),
        (TOKEN, "eyJ", r"eyJ[\w-]{8,4000}\.eyJ[\w-]{8,8000}\.[\w-]{0,2000}"),
    )
)
_PART = re.compile(r"[\w-]")  # before a shape, it makes it the end of a longer word
_HOOK = re.compile(r"https://hooks\.slack\.com/services/(?P<value>[\w/]{20,100})")
_IN_ADDRESS = re.compile(r"[a-z][\w+.-]{0,20}://[^\s/:@\"']{0,100}:(?P<value>[^\s/@\"']{3,200})@")
_IN_HEADER = re.compile(
    r"(?i)\b(?:authorization[\"']?\s{0,3}[:=]\s{0,3}[\"']?(?:basic|token)|bearer)\s{1,3}"
    r"(?P<value>[\w.~+/=-]{16,4000})"
)
# The second of two values without a name: smtp.login("me@example.com", "...").
_IN_LOGIN = re.compile(
    r"(?i)\blogin\(\s{0,20}[^,()\n]{1,200},\s{0,20}(?P<quote>[\"'])(?P<value>[^\s\"']{8,200})(?P=quote)"
)
# A pair without names, for `requests` in Python and what is like it.
_IN_AUTH = re.compile(
    r"(?i)(?:\bauth[\"']?\s{0,3}[:=]\s{0,3}|\bHTTP(?:Basic|Digest)Auth|\bBasicAuth)[(\[]\s{0,20}"
    r"(?:username\s{0,3}=\s{0,3})?(?:[\"'][^\"'\n]{0,200}[\"']|[\w.]{1,60}),\s{0,20}(?:password\s{0,3}=\s{0,3})?"
    r"(?P<quote>[\"'])(?P<value>[^\s\"']{8,200})(?P=quote)"
)
# curl -u me:..., also on a line of its own behind a backslash. Quotes stand round the pair or round
# the password alone. What they, or a backslash, protect may be a blank or a quote too.
_USER = r"[^\s:\"']{1,100}"
_FOR_CURL = tuple(
    re.compile(r"(?<![\w-])(?:-[a-zA-Z]{0,6}u\s{0,3}|--(?:proxy-)?user[\s=]\s{0,3})" + pair)
    for pair in (
        rf"(?:'{_USER}:|{_USER}:')(?P<value>[^'\n]{{8,200}})'",
        rf"(?:\"{_USER}:|{_USER}:\")(?P<value>(?:\\.|[^\"\\\n]){{8,200}})\"",
        rf"{_USER}:(?P<value>(?:\\.|[^\s\"'\\]){{8,200}})",
    )
)
# A line of an .env file, whose value goes to its end whatever is in it.
_SETTING = re.compile(
    r"^[+-]?\s{0,8}(?:export\s)?(?!\w*PUBLIC)[A-Z][A-Z0-9_]{0,60}?"
    r"(?P<word>PASSWORD|PASSWD|PASSPHRASE|PWD|SECRET|TOKEN|KEY)\d{0,2}="
    r"(?P<value>[^\s\"']\S{7,2000})[ \t]*(?:#.*)?$",
    re.MULTILINE,
)
_WITHIN = (
    (TOKEN, "hooks.slack.com", _HOOK),
    (PASSWORD, "://", _IN_ADDRESS),
    (TOKEN, "earer", _IN_HEADER),
    (TOKEN, "uthorization", _IN_HEADER),
    (PASSWORD, "ogin(", _IN_LOGIN),
    (PASSWORD, "uth", _IN_AUTH),
    *((PASSWORD, "curl", each) for each in _FOR_CURL),
)
_SMALL_LETTERS = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)
# NAME=value, name: value, "name": "value", <name>value</name>, in small letters. The name has to
# end in the word:
# PASSWORD_LENGTH holds no password.
_ASSIGNED = re.compile(
    r"(?P<word>passw(?:or)?d|passwort|passphrase|passcode|(?<![a-z])pass|pwd|secret"
    r"|kennwort|mot_?de_?passe|contrase(?:ñ|n)a|(?<![a-zà-ÿ])(?<!palabra )(?<!palabras )clave"
    r"|token|credentials?"
    r"|(?:api|access|secret|private|account|auth|signing|encryption|master|service|shared|storage)"
    r"[_.-]?key)\d{0,2}"
    r"(?:[\"']?\s{0,20}(?::=|=>|[:=])\s{0,20}|>)"
    r"(?:(?P<escape>\\)?(?P<quote>[\"'`])(?P<quoted>(?:(?!(?P=quote))\S){8,2000})(?P=quote)"
    r"|(?P<plain>[^\s\"'`<>,;]{8,2000}))"
)
_PASSWORDS = ("pass", "pwd", "kennwort", "mot", "contrase", "clave")
_PLACEHOLDER = re.compile(
    # "my-secret-key-1", and not "my_S3cr3t!": only words, with a number at the most behind them.
    # With blanks between them, those that begin with "my" or "the" may be a passphrase.
    r"(?i)(?:your|my|the|some|insert|change|replace|enter|put|add)[-_.][a-z_.-]*\d{0,4}$"
    r"|(?:your|insert|change|replace|enter|put|add) [a-z_. -]*\d{0,4}$"
    r"|(?:change|replace)me"
    r"|(?:todo|dummy|none|null|undefined|process\.env|os\.environ|env\.|https?:)|.*(?:\$\{|\{\{|%\(|\$\(|\.\.\.|xxxx|\*\*\*)"
    r"|<|\$[a-z_]\w*$|%[a-z_]\w*%$|@\w+@$|@microsoft\."
)
# In a program, what stands there without quotes is mostly a name and not a value.
_NAME = re.compile(
    r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+|[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+|[a-z][a-z0-9]*(?:_[a-z0-9]+)+"
    r"|_*[A-Za-z][a-z0-9]*(?:[A-Z][a-z0-9]+)+[A-Z]?"
)
_CALL = re.compile(r"[\w.]*[(\[{]")
_WORDS = re.compile(r"(?:[A-Z]?[a-z]+|[A-Z]+(?![a-z])|[-_./:])+")
_WORD = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])")
_SHORT_WORD = 3.5  # letters on average: random ones change between large and small more often


def find_secrets(text: str) -> list[Found]:
    """In the order of the text. None of them overlaps another."""
    kept: list[Found] = []
    for found in _candidates(text):
        at = bisect_left(kept, found.start, key=lambda each: each.start)
        before, after = kept[at - 1 : at] if at else [], kept[at : at + 1]
        if any(each.end > found.start for each in before):
            continue
        if any(each.start < found.end for each in after):
            continue
        kept.insert(at, found)
    return kept


def as_written(data: bytes) -> str:
    """The source of a page, a notebook or a message, which holds more than the text read from it,
    such as a key in a script. Empty for files that are not written as text."""
    if b"\x00" in data[:8192] or data.startswith((b"%PDF-", b"PK")):
        return ""
    source = data[:MOST_AS_WRITTEN].decode("utf-8", "replace")
    return source.replace("\r\n", "\n").replace("\r", "\n")


def key_lines(block: str) -> list[str]:
    """What is secret in a private key: its lines, without what stands before them."""
    lines = _KEY_LINE.findall(re.sub(r"\\+[nr]", "\n", block))
    if all(line.startswith("+") for line in lines):  # by chance only one in 64 does
        return [line[1:] for line in lines]  # so these are lines that a diff adds
    return lines


def _candidates(text: str) -> Iterator[Found]:
    """Those whose shape says the most come first, and keep their place."""
    if "PRIVATE KEY" in text:
        for match in chain(_KEY_BLOCK.finditer(text), _CUT_KEY.finditer(text)):
            if key_lines(match["body"]):
                yield Found(PRIVATE_KEY, *match.span("body"))
    for kind, sign, shape in _SHAPES:
        for match in shape.finditer(text) if sign in text else ():
            is_inside = _PART.match(text, max(0, match.start() - 1), match.start())
            if not is_inside and is_varied(match[0]):
                yield Found(kind, *match.span())
    for kind, sign, shape in _WITHIN:
        for match in shape.finditer(text) if sign in text else ():
            if _is_secret(match["value"]):
                yield Found(kind, *match.span("value"))
    yield from _in_settings(text)


def _in_settings(text: str) -> Iterator[Found]:
    for match in _SETTING.finditer(text) if "=" in text else ():
        if _is_secret(match["value"]):
            yield Found(_kind(match["word"]), *match.span("value"))
    lowered = text.lower()
    if len(lowered) != len(text):  # a few letters of other scripts become two
        lowered = text.translate(_SMALL_LETTERS)
    for match in _ASSIGNED.finditer(lowered):
        if found := _assigned(text, match):
            yield found


def _assigned(text: str, match: re.Match[str]) -> Found | None:
    """`match` was made in the text in small letters, so only its places count."""
    kind = _kind(match["word"])
    if match["quote"]:
        start, end = match.span("quoted")
        if match["escape"]:  # it stands inside a string itself, as in a notebook
            end = start + len(text[start:end].removesuffix("\\"))
        return Found(kind, start, end) if _is_secret(text[start:end]) else None
    start, end = match.span("plain")
    value = text[start:end].rstrip(")]}")
    # As in an .env file, where names are in capitals.
    is_setting = text[slice(*match.span("word"))].isupper() and text[start - 1] == "="
    if _CALL.match(value) or (not is_setting and _NAME.fullmatch(value)):
        return None
    return Found(kind, start, start + len(value)) if _is_secret(value) else None


def _kind(word: str) -> str:
    return PASSWORD if word.lower().startswith(_PASSWORDS) else TOKEN


def _is_secret(value: str) -> bool:
    return not _PLACEHOLDER.match(value) and is_varied(value)


def is_varied(value: str) -> bool:
    """Whether it can hardly be an ordinary word, such as "admin" or "new-password"."""
    if len(value) < _SHORTEST or len(set(value)) < _FEWEST_DIFFERENT:
        return False
    if not _WORDS.fullmatch(value):
        return True
    words = _WORD.findall(value)
    lengths = [len(word) for word in words]
    return max(lengths) >= _LONG_ENOUGH or sum(lengths) / len(lengths) < _SHORT_WORD
