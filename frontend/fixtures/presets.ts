// Generated from backend/dobby/gateway/presets.py by `npm run codegen`. Do not edit.

import type { GatewayPreset } from "../src/api/contract.ts";

export const presets: GatewayPreset[] = [
  {
    "key": "openrouter",
    "name": "OpenRouter",
    "base_url": "https://openrouter.ai/api/v1",
    "address_example": "",
    "needs_key": true,
    "sign_ins": [
      "key"
    ],
    "fields": [],
    "lists_models": true,
    "privacy": "",
    "may_train": false,
    "note": "One key for models of many providers. Publishes prices and reports real costs. Dobby asks it to use only providers that do not train on your data.",
    "warning": "",
    "suggested_model": "",
    "asked_each_time": true,
    "on_own_machine": false
  },
  {
    "key": "agentrouter",
    "name": "AgentRouter",
    "base_url": "https://agentrouter.org/v1",
    "address_example": "",
    "needs_key": true,
    "sign_ins": [
      "key"
    ],
    "fields": [],
    "lists_models": true,
    "privacy": "",
    "may_train": false,
    "note": "Publishes no prices, so enter them under Models before setting a firm budget.",
    "warning": "AgentRouter admits only programs it has approved. It may refuse Dobby with \"unauthorized client detected\" even when your key is valid. Ask AgentRouter to admit Dobby, or use another gateway. Dobby does not pretend to be another program. People also report that it answers \"content blocked\" to requests that are not in Chinese, English, French, German or Russian.",
    "suggested_model": "",
    "asked_each_time": false,
    "on_own_machine": false
  },
  {
    "key": "litellm",
    "name": "LiteLLM",
    "base_url": "http://host.docker.internal:4000/v1",
    "address_example": "",
    "needs_key": true,
    "sign_ins": [
      "key",
      "entra",
      "oauth",
      "none"
    ],
    "fields": [],
    "lists_models": true,
    "privacy": "",
    "may_train": false,
    "note": "Your own LiteLLM proxy. Prices and abilities come from its model settings.",
    "warning": "",
    "suggested_model": "",
    "asked_each_time": false,
    "on_own_machine": false
  },
  {
    "key": "vercel",
    "name": "Vercel AI Gateway",
    "base_url": "https://ai-gateway.vercel.sh/v1",
    "address_example": "",
    "needs_key": true,
    "sign_ins": [
      "key"
    ],
    "fields": [],
    "lists_models": true,
    "privacy": "",
    "may_train": false,
    "note": "One key for models of many providers. Publishes prices.",
    "warning": "",
    "suggested_model": "",
    "asked_each_time": false,
    "on_own_machine": false
  },
  {
    "key": "anthropic",
    "name": "Anthropic",
    "base_url": "https://api.anthropic.com/v1",
    "address_example": "",
    "needs_key": true,
    "sign_ins": [
      "key"
    ],
    "fields": [],
    "lists_models": true,
    "privacy": "Its documentation says (read on 30 December 2026) that by default it does not train on what is sent through the API, and that some models, such as Claude Opus 5.6, require that it is kept for 30 days.",
    "may_train": false,
    "note": "Claude models, through Anthropic's own Messages API. Dobby reads its prices from LiteLLM's public price list. Compare them with your contract.",
    "warning": "A key that works in several workspaces also needs the header anthropic-workspace-id.",
    "suggested_model": "",
    "asked_each_time": false,
    "on_own_machine": false
  },
  {
    "key": "openai",
    "name": "OpenAI",
    "base_url": "https://api.openai.com/v1",
    "address_example": "",
    "needs_key": true,
    "sign_ins": [
      "key"
    ],
    "fields": [],
    "lists_models": true,
    "privacy": "Its documentation says (read on 30 December 2026) that it does not train on what is sent through the API unless you agree to it, and that logs against abuse are kept for up to 30 days.",
    "may_train": false,
    "note": "Uses the Responses API, which OpenAI recommends. Dobby reads its prices from LiteLLM's public price list. Compare them with your contract.",
    "warning": "",
    "suggested_model": "",
    "asked_each_time": false,
    "on_own_machine": false
  },
  {
    "key": "gemini",
    "name": "Google Gemini",
    "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
    "address_example": "",
    "needs_key": true,
    "sign_ins": [
      "key"
    ],
    "fields": [],
    "lists_models": true,
    "privacy": "Its terms say (read on 30 December 2026) that what is sent with a key of a project without billing may be used to improve Google's products and be read by people. With billing it is not, and logs against abuse are kept for a limited time.",
    "may_train": true,
    "note": "With an API key from Google AI Studio. Dobby reads its prices from LiteLLM's public price list. Compare them with your contract.",
    "warning": "On Google's free tier, what you send may be used to improve its products and be read by people. Turn on billing for the key's project first.",
    "suggested_model": "",
    "asked_each_time": false,
    "on_own_machine": false
  },
  {
    "key": "azure",
    "name": "Azure OpenAI or Microsoft Foundry",
    "base_url": "",
    "address_example": "https://RESOURCE.openai.azure.com/openai/v1",
    "needs_key": true,
    "sign_ins": [
      "key",
      "entra"
    ],
    "fields": [],
    "lists_models": false,
    "privacy": "Its documentation says (read on 30 December 2026) that prompts and answers are not used to train the models, and that a sample may be selected for review when abuse is suspected.",
    "may_train": false,
    "note": "A model's name is the name you gave its deployment, so add each deployment by that name under Models. Dobby reads its prices from LiteLLM's public price list. Compare them with your contract. It finds a price only for a deployment that is named like its model.",
    "warning": "Claude models are served only at the address that ends in services.ai.azure.com, and are recognised when the deployment's name begins with “claude”.",
    "suggested_model": "",
    "asked_each_time": false,
    "on_own_machine": false
  },
  {
    "key": "bedrock",
    "name": "Amazon Bedrock",
    "base_url": "https://bedrock-mantle.{region}.api.aws/v1",
    "address_example": "",
    "needs_key": true,
    "sign_ins": [
      "key",
      "aws"
    ],
    "fields": [
      {
        "name": "region",
        "label": "AWS region",
        "example": "us-east-1",
        "default": "",
        "required": true
      }
    ],
    "lists_models": true,
    "privacy": "Its documentation says (read on 30 December 2026) that Amazon does not use your content to train models, and that some models are subject to limited retention against abuse.",
    "may_train": false,
    "note": "Open models, GPT and Claude in your AWS account. Dobby reads its prices from LiteLLM's public price list. Compare them with your contract.",
    "warning": "This is the newer of Bedrock's two endpoints (bedrock-mantle). Some models are only at the other one: see “Amazon Bedrock, runtime endpoint”. Claude models that are only there, such as Claude Opus 5.6, cannot be used with Dobby through AWS yet.",
    "suggested_model": "",
    "asked_each_time": false,
    "on_own_machine": false
  },
  {
    "key": "bedrock-runtime",
    "name": "Amazon Bedrock, runtime endpoint",
    "base_url": "https://bedrock-runtime.{region}.amazonaws.com/openai/v1",
    "address_example": "",
    "needs_key": true,
    "sign_ins": [
      "key",
      "aws"
    ],
    "fields": [
      {
        "name": "region",
        "label": "AWS region",
        "example": "us-east-1",
        "default": "",
        "required": true
      }
    ],
    "lists_models": false,
    "privacy": "Its documentation says (read on 30 December 2026) that Amazon does not use your content to train models, and that some models are subject to limited retention against abuse.",
    "may_train": false,
    "note": "For models that only this endpoint serves in the OpenAI format. It lists no models, so add them by the ids in the AWS documentation. Dobby reads its prices from LiteLLM's public price list. Compare them with your contract.",
    "warning": "Claude models do not work here: this endpoint serves them in a format of its own.",
    "suggested_model": "",
    "asked_each_time": false,
    "on_own_machine": false
  },
  {
    "key": "vertex",
    "name": "Google Cloud (Vertex AI)",
    "base_url": "https://{location}-aiplatform.googleapis.com/v1/projects/{project}/locations/{location}/endpoints/openapi",
    "address_example": "",
    "needs_key": true,
    "sign_ins": [
      "google"
    ],
    "fields": [
      {
        "name": "project",
        "label": "Project id",
        "example": "my-project-123",
        "default": "",
        "required": false
      },
      {
        "name": "location",
        "label": "Location",
        "example": "global",
        "default": "global",
        "required": true
      }
    ],
    "lists_models": false,
    "privacy": "What Google Cloud's terms say about training and retention was not checked for this note. Read them before you send anything confidential.",
    "may_train": false,
    "note": "Needs the JSON key of a service account with the role Vertex AI User. It lists no models, so add them by name, with the maker in front, such as google/gemini-3.8-flash. Dobby reads its prices from LiteLLM's public price list. Compare them with your contract.",
    "warning": "An API key does not work here. With one, choose “Google Gemini”. Claude models are not served in this format.",
    "suggested_model": "",
    "asked_each_time": false,
    "on_own_machine": false
  },
  {
    "key": "mistral",
    "name": "Mistral",
    "base_url": "https://api.mistral.ai/v1",
    "address_example": "",
    "needs_key": true,
    "sign_ins": [
      "key"
    ],
    "fields": [],
    "lists_models": true,
    "privacy": "Its help pages say (read on 30 December 2026) that input and output are used for training unless you opt out, and its privacy policy that they are kept for 30 days against abuse.",
    "may_train": true,
    "note": "Dobby reads its prices from LiteLLM's public price list. Compare them with your contract.",
    "warning": "Mistral may train on what you send until you turn that off in its Admin panel, under Privacy.",
    "suggested_model": "",
    "asked_each_time": false,
    "on_own_machine": false
  },
  {
    "key": "deepseek",
    "name": "DeepSeek",
    "base_url": "https://api.deepseek.com",
    "address_example": "",
    "needs_key": true,
    "sign_ins": [
      "key"
    ],
    "fields": [],
    "lists_models": true,
    "privacy": "No clear statement was found on whether what is sent through the API is used for training, or how long it is kept. News reports say that it is stored in China. Assume the worst until you have read the terms.",
    "may_train": true,
    "note": "Dobby reads its prices from LiteLLM's public price list. Compare them with your contract.",
    "warning": "",
    "suggested_model": "",
    "asked_each_time": false,
    "on_own_machine": false
  },
  {
    "key": "xai",
    "name": "xAI",
    "base_url": "https://api.x.ai/v1",
    "address_example": "",
    "needs_key": true,
    "sign_ins": [
      "key"
    ],
    "fields": [],
    "lists_models": true,
    "privacy": "Its documentation says (read on 30 December 2026) that it does not train on requests and answers, and that they are kept for 30 days against abuse.",
    "may_train": false,
    "note": "Dobby reads its prices from LiteLLM's public price list. Compare them with your contract.",
    "warning": "",
    "suggested_model": "",
    "asked_each_time": false,
    "on_own_machine": false
  },
  {
    "key": "cerebras",
    "name": "Cerebras",
    "base_url": "https://api.cerebras.ai/v1",
    "address_example": "",
    "needs_key": true,
    "sign_ins": [
      "key"
    ],
    "fields": [],
    "lists_models": true,
    "privacy": "Its privacy policy says (read on 30 December 2026) that inputs and outputs of inference are not retained.",
    "may_train": false,
    "note": "Dobby reads its prices from LiteLLM's public price list. Compare them with your contract.",
    "warning": "",
    "suggested_model": "",
    "asked_each_time": false,
    "on_own_machine": false
  },
  {
    "key": "fireworks",
    "name": "Fireworks AI",
    "base_url": "https://api.fireworks.ai/inference/v1",
    "address_example": "",
    "needs_key": true,
    "sign_ins": [
      "key"
    ],
    "fields": [],
    "lists_models": true,
    "privacy": "What its terms say about training and retention was not checked for this note.",
    "may_train": false,
    "note": "Dobby reads its prices from LiteLLM's public price list. Compare them with your contract.",
    "warning": "",
    "suggested_model": "",
    "asked_each_time": false,
    "on_own_machine": false
  },
  {
    "key": "groq",
    "name": "Groq",
    "base_url": "https://api.groq.com/openai/v1",
    "address_example": "",
    "needs_key": true,
    "sign_ins": [
      "key"
    ],
    "fields": [],
    "lists_models": true,
    "privacy": "",
    "may_train": false,
    "note": "Dobby reads its prices from LiteLLM's public price list.",
    "warning": "",
    "suggested_model": "",
    "asked_each_time": false,
    "on_own_machine": false
  },
  {
    "key": "together",
    "name": "Together AI",
    "base_url": "https://api.together.xyz/v1",
    "address_example": "",
    "needs_key": true,
    "sign_ins": [
      "key"
    ],
    "fields": [],
    "lists_models": true,
    "privacy": "",
    "may_train": false,
    "note": "Dobby reads its prices from LiteLLM's public price list.",
    "warning": "",
    "suggested_model": "",
    "asked_each_time": false,
    "on_own_machine": false
  },
  {
    "key": "ollama",
    "name": "Ollama",
    "base_url": "http://host.docker.internal:11434/v1",
    "address_example": "",
    "needs_key": false,
    "sign_ins": [
      "key",
      "entra",
      "oauth",
      "none"
    ],
    "fields": [],
    "lists_models": true,
    "privacy": "",
    "may_train": false,
    "note": "Runs on your own machine. Models that call tools well work best. Those whose name ends in “cloud” run at Ollama, so enter their prices under Models.",
    "warning": "Ollama cuts long conversations without saying so. Start it with OLLAMA_CONTEXT_LENGTH=32768 or more, and enter the same number under Models.",
    "suggested_model": "",
    "asked_each_time": false,
    "on_own_machine": true
  },
  {
    "key": "lmstudio",
    "name": "LM Studio",
    "base_url": "http://host.docker.internal:1234/v1",
    "address_example": "",
    "needs_key": false,
    "sign_ins": [
      "key",
      "entra",
      "oauth",
      "none"
    ],
    "fields": [],
    "lists_models": true,
    "privacy": "",
    "may_train": false,
    "note": "Runs on your own machine. Models that call tools well work best. Turn on the server in LM Studio, and let it serve on the network.",
    "warning": "",
    "suggested_model": "",
    "asked_each_time": false,
    "on_own_machine": true
  },
  {
    "key": "vllm",
    "name": "vLLM",
    "base_url": "http://host.docker.internal:8000/v1",
    "address_example": "",
    "needs_key": false,
    "sign_ins": [
      "key",
      "entra",
      "oauth",
      "none"
    ],
    "fields": [],
    "lists_models": true,
    "privacy": "",
    "may_train": false,
    "note": "Runs on your own machine. Models that call tools well work best. For tools, start vLLM with --enable-auto-tool-choice and the tool parser of the model.",
    "warning": "",
    "suggested_model": "",
    "asked_each_time": false,
    "on_own_machine": true
  },
  {
    "key": "custom",
    "name": "Another gateway",
    "base_url": "",
    "address_example": "https://gateway.example/v1",
    "needs_key": false,
    "sign_ins": [
      "key",
      "entra",
      "oauth",
      "none"
    ],
    "fields": [],
    "lists_models": true,
    "privacy": "",
    "may_train": false,
    "note": "Anything that speaks the OpenAI API. Paste its address in any form.",
    "warning": "",
    "suggested_model": "",
    "asked_each_time": false,
    "on_own_machine": false
  },
  {
    "key": "demo",
    "name": "Demonstration",
    "base_url": "http://mock-gateway:9000/v1",
    "address_example": "",
    "needs_key": false,
    "sign_ins": [
      "key",
      "entra",
      "oauth",
      "none"
    ],
    "fields": [],
    "lists_models": true,
    "privacy": "",
    "may_train": false,
    "note": "Scripted answers for trying Dobby without a key.",
    "warning": "No model runs here. The answers are written in advance and are not real: every job is the same rehearsed one, about an invented town.",
    "suggested_model": "demo/lead",
    "asked_each_time": true,
    "on_own_machine": false
  }
];
