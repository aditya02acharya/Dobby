"""Reading what git wrote about two folders."""

from dobby.deliverables import comparing
from dobby.deliverables.comparing import LONGEST_PARAGRAPH, changed_files
from dobby.sandbox.patches import Compared

HEAD = b"diff --git a/f b/f\nindex 1..2 100644\n--- a/f\n+++ b/f\n"


def test_lines_have_their_numbers_on_both_sides():
    drawn = (
        HEAD
        + b"@@ -1,3 +1,4 @@\n one\r\n-two\r\n+2\r\n+2b\r\n three\n\\ No newline at end of file\n"
    )
    [file], shortened = changed_files([Compared("f", "changed", 2, 1)], drawn)
    assert [(line.kind, line.before, line.after, line.text) for line in file.lines] == [
        ("same", 1, 1, "one"),
        ("removed", 2, None, "two"),
        ("added", None, 2, "2"),
        ("added", None, 3, "2b"),
        ("same", 3, 4, "three"),
    ]
    assert not shortened


def test_a_line_that_looks_like_one_of_gits_own_is_a_line():
    text = b"@@ -1 +1,3 @@\n-x\n+diff --git a/x b/x\n+@@ -9 +9 @@\n+-- a/x\n"
    [file], _ = changed_files([Compared("f", "changed", 3, 1)], HEAD + text)
    assert [line.text for line in file.lines] == [
        "x",
        "diff --git a/x b/x",
        "@@ -9 +9 @@",
        "-- a/x",
    ]


def test_of_many_lines_only_those_near_a_change_are_kept(monkeypatch):
    monkeypatch.setattr(comparing, "MOST_LINES", 20)
    same = b"".join(b" %d\n" % number for number in range(1, 41))
    drawn = HEAD + b"@@ -1,41 +1,41 @@\n" + same + b"-old\n+new\n"
    files, shortened = changed_files([Compared("f", "changed", 1, 1)], drawn)
    assert [line.text for line in files[0].lines] == ["38", "39", "40", "old", "new"]
    assert not shortened
    drawn = HEAD + b"@@ -0,0 +1,30 @@\n" + b"+x\n" * 30
    files, shortened = changed_files([Compared("f", "added", 30, 0)], drawn)
    assert len(files[0].lines) == 20
    assert shortened


def test_a_change_far_into_a_long_paragraph_is_there():
    start = b"The tenant pays. " * 500
    drawn = HEAD + b"@@ -1 +1 @@\n-" + start + b"In June.\n+" + start + b"In July.\n"
    [file], shortened = changed_files([Compared("f", "changed", 1, 1)], drawn, LONGEST_PARAGRAPH)
    assert [line.text[-8:] for line in file.lines] == ["In June.", "In July."]
    assert not shortened


def test_what_was_too_much_to_fetch_is_said_to_be_left_out():
    files, shortened = changed_files([Compared("f", "changed", 9, 9)], b"")
    assert files[0].lines == []
    assert shortened
    assert changed_files([Compared("logo.png", "changed", 0, 0)], b"")[1] is False


def test_files_that_run_without_anybody_starting_them():
    def alone(path: str, line: bytes = b"+x\n") -> bool:
        drawn = HEAD + b"@@ -0,0 +1 @@\n" + line
        return changed_files([Compared(path, "added", 1, 0)], drawn)[0][0].runs_by_itself

    for path in ("setup.py", "tests/conftest.py", ".github/workflows/ci.yml", "lib/a.pth"):
        assert alone(path), path
    for path in ("app.py", "docs/setup.py.md", "github/workflows.md", "package.json"):
        assert not alone(path), path
    assert alone("web/package.json", b'+    "postinstall": "node x.js",\n')


def test_one_endless_line_is_cut():
    """A program packed into one line would otherwise be sent twice, whole."""
    drawn = HEAD + b"@@ -1 +1 @@\n-" + b"x" * 90_000 + b'"postinstall": "y"\n+' + b"y" * 90_000
    drawn += b'"postinstall": "z"\n'
    [file], shortened = changed_files([Compared("package.json", "changed", 1, 1)], drawn)
    assert all(len(line.text) <= 2_001 for line in file.lines)
    assert shortened
    assert file.runs_by_itself
