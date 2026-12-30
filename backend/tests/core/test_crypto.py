import json
import multiprocessing
from pathlib import Path

import pytest

from dobby.core.crypto import KeyRing, SecretBox, SecretUnreadable


@pytest.fixture
def key_file(tmp_path: Path) -> Path:
    return tmp_path / "keys" / "master.json"


def test_a_sealed_value_opens_only_where_it_was_sealed_for(key_file: Path):
    box = SecretBox(KeyRing(key_file))
    token = box.seal("sk-very-secret", context="gateway:1:openrouter.ai")
    assert "very-secret" not in token
    assert box.open(token, context="gateway:1:openrouter.ai") == "sk-very-secret"
    with pytest.raises(SecretUnreadable):
        box.open(token, context="gateway:1:evil.example")


def test_the_same_value_never_looks_the_same_twice(key_file: Path):
    box = SecretBox(KeyRing(key_file))
    assert box.seal("key", context="a") != box.seal("key", context="a")


@pytest.mark.parametrize("token", ["", "v1.", "v1.AAAA", "nonsense", "v9.AAAA", "vx.AAAA"])
def test_a_damaged_token_gives_a_clear_error(key_file: Path, token: str):
    with pytest.raises(SecretUnreadable):
        SecretBox(KeyRing(key_file)).open(token, context="a")


def test_the_key_file_is_private_and_reused(key_file: Path):
    token = SecretBox(KeyRing(key_file)).seal("key", context="a")
    assert key_file.stat().st_mode & 0o777 == 0o600
    assert list(key_file.parent.iterdir()) == [key_file]
    assert SecretBox(KeyRing(key_file)).open(token, context="a") == "key"


def test_old_secrets_open_after_the_key_is_rotated_by_another_process(key_file: Path):
    old = SecretBox(KeyRing(key_file))
    before = old.seal("key", context="a")
    content = json.loads(key_file.read_text())
    other = json.loads(_fresh_key_file(key_file.with_name("other.json")).read_text())
    content["keys"]["2"] = other["keys"]["1"]
    content["current"] = 2
    key_file.write_text(json.dumps(content))

    rotated = SecretBox(KeyRing(key_file))
    after = rotated.seal("key", context="a")
    assert after.startswith("v2.")
    assert rotated.open(before, context="a") == "key"
    assert old.open(after, context="a") == "key"  # it had only read version 1


def test_a_damaged_key_file_is_never_replaced(key_file: Path):
    key_file.parent.mkdir()
    key_file.write_text("{}")
    with pytest.raises(SecretUnreadable, match="damaged"):
        SecretBox(KeyRing(key_file)).seal("key", context="a")
    assert key_file.read_text() == "{}"


def test_processes_that_start_together_agree_on_one_key(key_file: Path):
    context = multiprocessing.get_context("spawn")
    with context.Pool(4) as pool:
        tokens = pool.map(_seal, [key_file] * 16, chunksize=1)
    box = SecretBox(KeyRing(key_file))
    assert {box.open(token, context="a") for token in tokens} == {"key"}


def _seal(key_file: Path) -> str:
    return SecretBox(KeyRing(key_file)).seal("key", context="a")


def _fresh_key_file(path: Path) -> Path:
    KeyRing(path).current()
    return path
