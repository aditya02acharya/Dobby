"""The endings of slides and Word documents. Templates, slide shows and files with macros are the
same inside as the ordinary ones, so whatever takes one of them takes all."""

DECKS = frozenset({".pptx", ".pptm", ".potx", ".potm", ".ppsx", ".ppsm"})
WORD_FILES = frozenset({".docx", ".docm", ".dotx", ".dotm"})
