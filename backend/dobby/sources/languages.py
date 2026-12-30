"""Which language a file is written in, by its name."""

from pathlib import PurePosixPath

_LANGUAGES = {
    "Python": "py pyi pyw",
    "TypeScript": "ts tsx mts cts",
    "JavaScript": "js jsx mjs cjs",
    "Java": "java",
    "Kotlin": "kt kts",
    "Go": "go",
    "Rust": "rs",
    "C": "c h",
    "C++": "cc cpp cxx hpp hh",
    "C#": "cs",
    "Ruby": "rb",
    "PHP": "php",
    "Swift": "swift",
    "Scala": "scala",
    "R": "r",
    "Julia": "jl",
    "Lua": "lua",
    "Perl": "pl pm",
    "Dart": "dart",
    "Elixir": "ex exs",
    "Haskell": "hs",
    "SQL": "sql",
    "Vue": "vue",
    "Svelte": "svelte",
    "shell": "sh bash zsh",
    "PowerShell": "ps1",
}
# Not programs, though somebody may well ask for changes in them.
_MARKUP = {
    "HTML": "html htm xhtml",
    "CSS": "css scss sass less",
    "JSON": "json jsonl ndjson",
    "YAML": "yaml yml",
    "TOML": "toml",
    "XML": "xml",
    "SVG": "svg",
    "LaTeX": "tex bib",
    "Markdown": "md markdown",
}


def _by_ending(names: dict[str, str]) -> dict[str, str]:
    return {f".{ending}": name for name, endings in names.items() for ending in endings.split()}


_PROGRAMS = _by_ending(_LANGUAGES)
_ALL = _PROGRAMS | _by_ending(_MARKUP)


def language_of(filename: str) -> str:
    """Of a program. Empty for anything else."""
    return _PROGRAMS.get(PurePosixPath(filename).suffix.lower(), "")


def format_of(filename: str) -> str:
    """Of a program, or of text that has a form. Empty for plain text."""
    return _ALL.get(PurePosixPath(filename).suffix.lower(), "")
