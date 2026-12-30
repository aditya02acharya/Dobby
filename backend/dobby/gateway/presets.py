"""Gateways we know something about, told honestly."""

from dobby.contract import SignInMethod
from dobby.core.config import Settings
from dobby.core.errors import Invalid

from .addresses import host_of, normalise
from .preset import Helpers, Preset
from .providers import PROVIDERS

CUSTOM, DEMO = "custom", "demo"
_ANY_SIGN_IN = (SignInMethod.KEY, SignInMethod.ENTRA, SignInMethod.OAUTH, SignInMethod.NONE)
_OWN_SERVER = "Runs on your own machine. Models that call tools well work best."

PRESETS: dict[str, Preset] = {
    preset.key: preset
    for preset in (
        Preset(
            "openrouter",
            "OpenRouter",
            "https://openrouter.ai/api/v1",
            note="One key for models of many providers. Publishes prices and reports real costs. "
            "Dobby asks it to use only providers that do not train on your data.",
            routes_providers=True,
            cache_key_field="session_id",
        ),
        Preset(
            "agentrouter",
            "AgentRouter",
            "https://agentrouter.org/v1",
            note="Publishes no prices, so enter them under Models before setting a firm budget.",
            warning="AgentRouter admits only programs it has approved. It may refuse Dobby with "
            '"unauthorized client detected" even when your key is valid. Ask AgentRouter to admit '
            "Dobby, or use another gateway. Dobby does not pretend to be another program. People "
            'also report that it answers "content blocked" to requests that are not in Chinese, '
            "English, French, German or Russian.",
        ),
        Preset(
            "litellm",
            "LiteLLM",
            "http://localhost:4000/v1",
            note="Your own LiteLLM proxy. Prices and abilities come from its model settings.",
            sign_ins=_ANY_SIGN_IN,
        ),
        Preset(
            "vercel",
            "Vercel AI Gateway",
            "https://ai-gateway.vercel.sh/v1",
            note="One key for models of many providers. Publishes prices.",
        ),
        *PROVIDERS,
        Preset(
            "groq",
            "Groq",
            "https://api.groq.com/openai/v1",
            note="Dobby reads its prices from LiteLLM's public price list.",
            price_lists=("groq",),
        ),
        Preset(
            "together",
            "Together AI",
            "https://api.together.xyz/v1",
            note="Dobby reads its prices from LiteLLM's public price list.",
            price_lists=("together_ai",),
        ),
        Preset(
            "ollama",
            "Ollama",
            "http://localhost:11434/v1",
            needs_key=False,
            note=f"{_OWN_SERVER} Those whose name ends in “cloud” run at Ollama, so enter their "
            "prices under Models.",
            warning="Ollama cuts long conversations without saying so. Start it with "
            "OLLAMA_CONTEXT_LENGTH=32768 or more, and enter the same number under Models.",
            is_local=True,
            sign_ins=_ANY_SIGN_IN,
        ),
        Preset(
            "lmstudio",
            "LM Studio",
            "http://localhost:1234/v1",
            needs_key=False,
            note=f"{_OWN_SERVER} Turn on the server in LM Studio, and let it serve on the network.",
            is_local=True,
            sign_ins=_ANY_SIGN_IN,
        ),
        Preset(
            "vllm",
            "vLLM",
            "http://localhost:8000/v1",
            needs_key=False,
            note=f"{_OWN_SERVER} For tools, start vLLM with --enable-auto-tool-choice and the "
            "tool parser of the model.",
            is_local=True,
            sign_ins=_ANY_SIGN_IN,
        ),
        Preset(
            CUSTOM,
            "Another gateway",
            "",
            needs_key=False,
            address_example="https://gateway.example/v1",
            note="Anything that speaks the OpenAI API. Paste its address in any form.",
            sign_ins=_ANY_SIGN_IN,
        ),
        Preset(
            DEMO,
            "Demonstration",
            "http://mock-gateway:9000/v1",
            needs_key=False,
            note="Scripted answers for trying Dobby without a key.",
            warning="No model runs here. The answers are written in advance and are not real: "
            "every job is the same rehearsed one, about an invented town.",
            first_model="demo/lead",  # its other models are for tests and fail on purpose
            routes_providers=True,
            cache_key_field="session_id",
            helpers=Helpers(reviewer="demo/reviewer", small="demo/small"),
            sign_ins=_ANY_SIGN_IN,
        ),
    )
}


def preset_named(key: str) -> Preset:
    """Unknown keys are treated as a custom gateway, which assumes nothing."""
    return PRESETS.get(key, PRESETS[CUSTOM])


def preset_wanted(settings: Settings) -> str:
    """What the environment names, which need not be a preset we know.

    The demonstration only where it really runs. Whoever adds a real address and forgets to change
    the preset would otherwise see real answers under the label of invented ones.
    """
    wanted = (settings.gateway_preset or CUSTOM).strip().lower()
    address, its_own = settings.gateway_url, settings.demo_gateway_url
    elsewhere = address and its_own and _host(address) != _host(its_own)
    return CUSTOM if wanted == DEMO and elsewhere else wanted


def _host(address: str) -> str:
    try:
        return host_of(normalise(address))
    except Invalid:
        return ""
