import pytest

from mock_gateway.settings import DEFAULT_RELAY_MODELS, RelayModel, Settings


def test_empty_variables_mean_the_default() -> None:
    """Compose passes `${RELAY_TIMEOUT:-}` as an empty string."""
    names = ("MOCK_PORT", "RELAY_TIMEOUT", "RELAY_STRICTNESS", "RELAY_MODELS", "RELAY_DIR")
    assert Settings.from_env(dict.fromkeys(names, "")) == Settings()


def test_relay_models_are_read_with_their_prices() -> None:
    listed = Settings.from_env({"RELAY_MODELS": "lead, tiny:0.1:0.4"}).relay_models
    assert listed == (DEFAULT_RELAY_MODELS[0], RelayModel("tiny", "0.1", "0.4"))


@pytest.mark.parametrize(
    "env",
    [
        {"RELAY_STRICTNESS": "Provider"},  # would otherwise turn every check off
        {"RELAY_MODELS": "../elsewhere"},
        {"RELAY_MODELS": "relay/lead"},
        {"RELAY_MODELS": "lead:3"},
    ],
)
def test_mistakes_stop_the_gateway(env: dict[str, str]) -> None:
    with pytest.raises(ValueError, match=next(iter(env.values()))):
        Settings.from_env(env)
