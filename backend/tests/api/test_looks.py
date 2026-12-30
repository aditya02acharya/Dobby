"""What a person sees of the look of a file before the work starts."""

import pytest

from tests.support import looks
from tests.support.company import owner, people

__all__ = ["owner", "people"]


@pytest.fixture
def look_of(client):
    async def send(name: str, content: bytes):
        file = (await client.post("/files", files={"file": (name, content)})).json()
        return await client.get(f"/files/{file['id']}/look")

    return send


async def test_the_look_of_a_deck(look_of) -> None:
    found = (await look_of("brand.pptx", looks.deck())).json()
    assert (found["kind"], found["way"], found["heading"]["face"]) == ("slides", "fill", "Georgia")
    assert {"name": "accent1", "value": "#E4572E"} in found["colours"]
    text = str(found)
    assert not [what for what, words in looks.PLANTED.items() if words in text]


async def test_a_template_that_only_lends_its_colours_says_so_before_the_start(look_of) -> None:
    found = (await look_of("blank.pptx", looks.deck(only="Blank"))).json()
    assert found["way"] == "borrow"
    assert "Its logo and background are not taken over." in found["notes"]


@pytest.mark.parametrize(
    ("name", "content"), [("notes.txt", b"Hello"), ("broken.pptx", b"no presentation")]
)
async def test_a_file_without_a_look_answers_with_words(look_of, name, content) -> None:
    answer = await look_of(name, content)
    assert answer.status_code == 404
    assert answer.json()["error"]["message"].endswith(".")
