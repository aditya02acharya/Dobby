import pytest

from dobby.evidence.carried import carried_by

REQUEST = (
    "Which buses fit our fleet budget? Two pages in German by 12 January, within 2 hours, and do "
    "not name the suppliers. Do not search the web\nInclude a map"
)


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("Say which buses fit the fleet budget", "Which buses fit our\nfleet budget"),
        ("2 pages, in German", "Two pages in German"),
        ("Deliver by 12 January", "by 12 January"),
        ("Do not name suppliers", "do not name the suppliers"),
        ("One table of the buses", "Which buses"),
        ("Leave the web alone, do not search it", "search the web"),
        ("Include a map", "Include a map"),
    ],
)
def test_words_that_carry_the_line(text: str, words: str):
    assert carried_by(text, words, REQUEST)


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("Use the approved fleet budget of $4.2 million", "fleet budget"),
        ("Three pages in German", "Two pages in German"),
        ("Deliver by 12 February", "by 12 January"),
        ("Take at most 2 days", "within 2 hours"),
        ("Do not include old buses", "Which buses"),
        ("In German", "in Swedish"),  # which nobody wrote
        ("In German", ""),
        ("Name the suppliers", "do not name the suppliers"),
        ("Search the web", "search the web"),  # the "not" was left behind
        ("Say which", "hich bus"),
    ],
)
def test_lines_that_say_more_are_guesses(text: str, words: str):
    assert not carried_by(text, words, REQUEST)


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("Names how much each plant gets", "cactus nothing"),
        ("Names how much each plant gets", "Fern 200 ml, nothing for the cactus."),
        ("Nennt, wie viel jede Pflanze bekommt", "der Kaktus nichts"),
        ("Names how much each plant gets", "Say how much each gets. Fern: 200 ml\nCactus: nothing"),
    ],
)
def test_nothing_is_an_amount_where_a_line_asks_how_much(text: str, words: str):
    assert carried_by(text, words, words)


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("Say how much it costs", "Nothing about the cost"),
        ("Say how much it costs", "do not say what it costs"),
        ("Say how much it costs", "nothing for the press, and never name the cost"),
        ("Say how much it costs", "About the cost say nothing"),
        ("Say how much it costs", "About the cost: nothing"),
        ("Nennt die Menge", "Zur Menge sagt ihr nichts"),
        ("Name the amounts", "None"),
        ("Change the layout", "Change nothing"),
    ],
)
def test_a_wish_for_nothing_is_still_denied(text: str, words: str):
    assert not carried_by(text, words, words)


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("Auf Deutsch, ohne Fachwörter", "Auf Deutsch, u. bitte keine Fachwörter"),
        ("Rédiger sans jargon", "pas de jargon"),
        ("In het Nederlands, zonder jargon", "In het Nederlands en geen jargon"),
    ],
)
def test_a_not_in_other_words_and_languages_is_the_same_wish(text: str, words: str):
    assert carried_by(text, words, words)
    assert not carried_by(
        text.replace("ohne ", "").replace("sans ", "").replace("zonder ", ""), words, words
    )
