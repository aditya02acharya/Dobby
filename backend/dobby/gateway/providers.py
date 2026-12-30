"""Companies that serve models directly, reached with a person's own key or account.

Every line here comes from the provider's documentation as it stood on 30 December 2026. What a
privacy note says is what the provider says, and nobody has checked it.
"""

from dobby.contract import PresetField, SignInMethod

from .preset import Listing, Preset, Route

_KEY, _ENTRA = SignInMethod.KEY, SignInMethod.ENTRA
_LISTED = (
    "Dobby reads its prices from LiteLLM's public price list. Compare them with your contract."
)
_READ = "(read on 30 December 2026)"
_REGION = PresetField(name="region", label="AWS region", example="us-east-1")
_AREAS = ("", "global.", "us.", "eu.", "jp.", "au.")  # where AWS may run a model
_BEDROCK_PRIVACY = (
    f"Its documentation says {_READ} that Amazon does not use your content to train models, and "
    "that some models are subject to limited retention against abuse."
)

PROVIDERS = (
    Preset(
        "anthropic",
        "Anthropic",
        "https://api.anthropic.com/v1",
        note=f"Claude models, through Anthropic's own Messages API. {_LISTED}",
        warning="A key that works in several workspaces also needs the header "
        "anthropic-workspace-id.",
        privacy=f"Its documentation says {_READ} that by default it does not train on what is "
        "sent through the API, and that some models, such as Claude Opus 5.6, require that it is "
        "kept for 30 days.",
        key_header="x-api-key",
        headers=(("anthropic-version", "2026-10-21"),),
        wire="messages",
        list_query="limit=1000",  # it gives 20 at a time otherwise
        maker="anthropic",
        price_lists=("anthropic",),
        streams_arguments=True,
    ),
    Preset(
        "openai",
        "OpenAI",
        "https://api.openai.com/v1",
        note=f"Uses the Responses API, which OpenAI recommends. {_LISTED}",
        privacy=f"Its documentation says {_READ} that it does not train on what is sent through "
        "the API unless you agree to it, and that logs against abuse are kept for up to 30 days.",
        wire="responses",
        maker="openai",
        price_lists=("openai",),
        output_field="max_completion_tokens",
        cache_key_field="prompt_cache_key",
    ),
    Preset(
        "gemini",
        "Google Gemini",
        "https://generativelanguage.googleapis.com/v1beta/openai",
        note=f"With an API key from Google AI Studio. {_LISTED}",
        warning="On Google's free tier, what you send may be used to improve its products and be "
        "read by people. Turn on billing for the key's project first.",
        privacy=f"Its terms say {_READ} that what is sent with a key of a project without billing "
        "may be used to improve Google's products and be read by people. With billing it is not, "
        "and logs against abuse are kept for a limited time.",
        may_train=True,
        id_prefix="models/",
        maker="google",
        price_lists=("gemini",),
        wants_signatures=True,
    ),
    Preset(
        "azure",
        "Azure OpenAI or Microsoft Foundry",
        "",
        address_example="https://RESOURCE.openai.azure.com/openai/v1",
        note="A model's name is the name you gave its deployment, so add each deployment by that "
        f"name under Models. {_LISTED} It finds a price only for a deployment that is named like "
        "its model.",
        warning="Claude models are served only at the address that ends in services.ai.azure.com, "
        "and are recognised when the deployment's name begins with “claude”.",
        privacy=f"Its documentation says {_READ} that prompts and answers are not used to train "
        "the models, and that a sample may be selected for review when abuse is suspected.",
        sign_ins=(_KEY, _ENTRA),
        key_header="api-key",
        headers=(("anthropic-version", "2026-10-21"),),
        routes=(Route(("claude",), wire="messages"),),
        paths=(("messages", "/anthropic/v1"),),
        listing=Listing.ONLY_A_TEST,
        price_lists=("azure", "azure_ai"),
        output_field="max_completion_tokens",
        streams_arguments=True,
    ),
    Preset(
        "bedrock",
        "Amazon Bedrock",
        "https://bedrock-mantle.{region}.api.aws/v1",
        fields=(_REGION,),
        note=f"Open models, GPT and Claude in your AWS account. {_LISTED}",
        warning="This is the newer of Bedrock's two endpoints (bedrock-mantle). Some models are "
        "only at the other one: see “Amazon Bedrock, runtime endpoint”. Claude models that are "
        "only there, such as Claude Opus 5.6, cannot be used with Dobby through AWS yet.",
        privacy=_BEDROCK_PRIVACY,
        sign_ins=(_KEY, SignInMethod.AWS),
        aws_service="bedrock-mantle",
        # Models before Claude 4.7 refuse the newer version there, and nothing we send differs.
        headers=(("anthropic-version", "2023-06-01"),),
        routes=(
            Route(tuple(f"{area}anthropic." for area in _AREAS), wire="messages"),
            Route(("openai.gpt-oss",)),
            Route(("openai.",), wire="responses", path="/openai/v1"),
        ),
        paths=(("messages", "/anthropic/v1"),),
        price_lists=("bedrock_mantle",),
    ),
    Preset(
        "bedrock-runtime",
        "Amazon Bedrock, runtime endpoint",
        "https://bedrock-runtime.{region}.amazonaws.com/openai/v1",
        fields=(_REGION,),
        note="For models that only this endpoint serves in the OpenAI format. It lists no models, "
        f"so add them by the ids in the AWS documentation. {_LISTED}",
        warning="Claude models do not work here: this endpoint serves them in a format of its own.",
        privacy=_BEDROCK_PRIVACY,
        sign_ins=(_KEY, SignInMethod.AWS),
        aws_service="bedrock",
        listing=Listing.NONE,
        price_lists=("bedrock_converse", "bedrock"),
    ),
    Preset(
        "vertex",
        "Google Cloud (Vertex AI)",
        "https://{location}-aiplatform.googleapis.com/v1/projects/{project}/locations/{location}"
        "/endpoints/openapi",
        fields=(
            PresetField(
                name="project",
                label="Project id",
                example="my-project-123",
                required=False,  # the service account's file names one
            ),
            PresetField(name="location", label="Location", example="global", default="global"),
        ),
        note="Needs the JSON key of a service account with the role Vertex AI User. It lists no "
        "models, so add them by name, with the maker in front, such as google/gemini-3.8-flash. "
        f"{_LISTED}",
        warning="An API key does not work here. With one, choose “Google Gemini”. Claude models "
        "are not served in this format.",
        privacy="What Google Cloud's terms say about training and retention was not checked for "
        "this note. Read them before you send anything confidential.",
        sign_ins=(SignInMethod.GOOGLE,),
        listing=Listing.NONE,
        price_lists=("vertex_ai",),
        price_prefix="google/",
        wants_signatures=True,
    ),
    Preset(
        "mistral",
        "Mistral",
        "https://api.mistral.ai/v1",
        note=_LISTED,
        warning="Mistral may train on what you send until you turn that off in its Admin panel, "
        "under Privacy.",
        privacy=f"Its help pages say {_READ} that input and output are used for training unless "
        "you opt out, and its privacy policy that they are kept for 30 days against abuse.",
        may_train=True,
        maker="mistralai",
        price_lists=("mistral",),
    ),
    Preset(
        "deepseek",
        "DeepSeek",
        "https://api.deepseek.com",
        note=_LISTED,
        privacy="No clear statement was found on whether what is sent through the API is used for "
        "training, or how long it is kept. News reports say that it is stored in China. Assume "
        "the worst until you have read the terms.",
        may_train=True,
        maker="deepseek",
        price_lists=("deepseek",),
    ),
    Preset(
        "xai",
        "xAI",
        "https://api.x.ai/v1",
        note=_LISTED,
        privacy=f"Its documentation says {_READ} that it does not train on requests and answers, "
        "and that they are kept for 30 days against abuse.",
        maker="x-ai",
        price_lists=("xai",),
    ),
    Preset(
        "cerebras",
        "Cerebras",
        "https://api.cerebras.ai/v1",
        note=_LISTED,
        privacy=f"Its privacy policy says {_READ} that inputs and outputs of inference are not "
        "retained.",
        output_field="max_completion_tokens",
        price_lists=("cerebras",),
    ),
    Preset(
        "fireworks",
        "Fireworks AI",
        "https://api.fireworks.ai/inference/v1",
        note=_LISTED,
        privacy="What its terms say about training and retention was not checked for this note.",
        price_lists=("fireworks_ai",),
    ),
)
