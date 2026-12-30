"""Gateways we know something about, told honestly."""

from dataclasses import dataclass

from dobby.contract import GatewayPreset

from .addresses import for_this_machine


@dataclass(frozen=True)
class Helpers:
    """Models to begin with beside `first_model`, when nobody has chosen any."""

    reviewer: str
    small: str


@dataclass(frozen=True)
class Preset:
    key: str
    name: str
    base_url: str
    needs_key: bool = True
    note: str = ""
    warning: str = ""
    first_model: str = ""  # the one to start with, where a gateway has an obvious one

    is_local: bool = False  # runs on the person's own machines, so a call costs them nothing
    price_list: str = ""  # its name in the public price list, for gateways that publish no prices
    routes_providers: bool = False  # understands OpenRouter's `provider`, `reasoning` and caching
    output_field: str = "max_tokens"
    cache_key_field: str = ""  # keeps the calls of one conversation on one cache
    helpers: Helpers | None = None

    def public(self) -> GatewayPreset:
        return GatewayPreset(
            key=self.key,
            name=self.name,
            base_url=for_this_machine(self.base_url),
            needs_key=self.needs_key,
            note=self.note,
            warning=self.warning,
            suggested_model=self.first_model,
        )


CUSTOM, DEMO = "custom", "demo"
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
        ),
        Preset(
            "vercel",
            "Vercel AI Gateway",
            "https://ai-gateway.vercel.sh/v1",
            note="One key for models of many providers. Publishes prices.",
        ),
        Preset(
            "openai",
            "OpenAI",
            "https://api.openai.com/v1",
            note="Publishes no prices itself, so Dobby reads them from LiteLLM's public price "
            "list. Compare them with your contract.",
            price_list="openai",
            output_field="max_completion_tokens",
            cache_key_field="prompt_cache_key",
        ),
        Preset(
            "groq",
            "Groq",
            "https://api.groq.com/openai/v1",
            note="Dobby reads its prices from LiteLLM's public price list.",
            price_list="groq",
        ),
        Preset(
            "together",
            "Together AI",
            "https://api.together.xyz/v1",
            note="Dobby reads its prices from LiteLLM's public price list.",
            price_list="together_ai",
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
        ),
        Preset(
            "lmstudio",
            "LM Studio",
            "http://localhost:1234/v1",
            needs_key=False,
            note=f"{_OWN_SERVER} Turn on the server in LM Studio, and let it serve on the network.",
            is_local=True,
        ),
        Preset(
            "vllm",
            "vLLM",
            "http://localhost:8000/v1",
            needs_key=False,
            note=f"{_OWN_SERVER} For tools, start vLLM with --enable-auto-tool-choice and the "
            "tool parser of the model.",
            is_local=True,
        ),
        Preset(
            CUSTOM,
            "Another gateway",
            "",
            needs_key=False,
            note="Anything that speaks the OpenAI API. Paste its address in any form.",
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
        ),
    )
}


def preset_named(key: str) -> Preset:
    """Unknown keys are treated as a custom gateway, which assumes nothing."""
    return PRESETS.get(key, PRESETS[CUSTOM])
