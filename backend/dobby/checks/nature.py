"""What a file is, whatever it was called.

The agent names the kind of each deliverable. A report that is registered as a design, or a
workbook that is registered as a document, still gets the checks that its file needs.
"""

from dobby.contract import DeliverableKind
from dobby.core.office import DECKS, WORD_FILES
from dobby.deliverables.formats import WEB_PAGES, ending

# Statements in these need no citation. A page to learn from is judged by its questions and says so.
WITHOUT_WORDS = frozenset(
    {DeliverableKind.DESIGN, DeliverableKind.SOFTWARE, DeliverableKind.INTERACTIVE}
)
_ITS_OWN_CODE = frozenset({DeliverableKind.ANALYSIS, DeliverableKind.EXPERIMENT})
WORKBOOKS = frozenset({".xlsx", ".xlsm", ".xls", ".ods"})
PROGRAMS = frozenset(
    {".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx"}
    | {".go", ".rs", ".java", ".kt", ".c", ".h", ".cpp", ".cs", ".rb", ".php", ".r", ".swift"}
    | {".sh", ".ps1", ".sql", ".lua", ".pl", ".scala"}
)
_TEXTS = WORD_FILES | {".md", ".markdown", ".txt", ".doc", ".odt", ".rtf", ".pdf"}


def kinds_of(kind: DeliverableKind, filename: str) -> frozenset[DeliverableKind]:
    """The kind it was given, and what the file says it is."""
    suffix = ending(filename)
    kinds = {kind}
    if suffix in WORKBOOKS:
        kinds.add(DeliverableKind.SPREADSHEET)
    elif suffix in DECKS | {".ppt", ".odp"}:
        kinds.add(DeliverableKind.SLIDES)
    elif suffix in WEB_PAGES:
        kinds.add(DeliverableKind.DESIGN)
    elif suffix in PROGRAMS and kind not in _ITS_OWN_CODE:
        kinds.add(DeliverableKind.SOFTWARE)
    elif suffix in _TEXTS and kind in WITHOUT_WORDS:
        kinds.add(DeliverableKind.DOCUMENT)
    return frozenset(kinds)
