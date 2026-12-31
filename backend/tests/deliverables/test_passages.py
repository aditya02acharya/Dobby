"""What changed between two versions of a text, for whoever has to answer for it."""

from dobby.deliverables.passages import changed_paragraphs, missing

TEXT = "The roof is old.\n\nThe pipes leak.\n\nThe pool is closed."


def test_only_the_paragraphs_that_changed_are_counted_and_named() -> None:
    after = TEXT.replace("leak", "leak in two places")
    changed, total, first = changed_paragraphs(TEXT, after)
    assert (changed, total) == (1, 3)
    assert first[0].startswith("The pipes leak in")
    assert changed_paragraphs(TEXT, TEXT) == (0, 3, [])


def test_a_paragraph_that_is_gone_is_named_as_it_was() -> None:
    changed, total, first = changed_paragraphs(TEXT, "The roof is old.\n\nThe pool is closed.")
    assert (changed, total) == (1, 3)
    assert first == ["The pipes leak."]


def test_sentences_that_did_not_get_into_the_file_are_named() -> None:
    stored = "The roof is old. The pipes leak at the joint."
    assert missing("The roof is old. The pipes leak in the hall.", stored) == [
        "The pipes leak in the hall."
    ]
    assert missing("The roof is old.", stored) == []
