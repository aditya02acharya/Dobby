"""Writing a request for one model at one gateway."""

from typing import Any

from dobby.contract import Limits

from . import chat, responses, structured, tool_text
from .conversation import for_reader
from .plan import Plan, Rung
from .transport import Connection
from .types import ModelCall


def write_request(
    call: ModelCall, plan: Plan, connection: Connection, limits: Limits
) -> tuple[str, dict[str, Any]]:
    """The path and the body.

    What stays the same between calls comes first: providers charge less for a known beginning.
    """
    system, messages = call.system, for_reader(call.messages, call.model_ref)
    if not (call.tools and plan.native_tools) or plan.shape:
        # Several providers refuse tool messages in a request without tools.
        messages = tool_text.as_text(messages)
        if call.tools and call.tool_choice != "none" and not plan.shape:
            system = f"{system}\n\n{tool_text.instructions(call)}".strip()
    if plan.shape and plan.rung in (Rung.JSON, Rung.PROMPT):
        system = f"{system}\n\n{structured.instructions(plan.shape)}".strip()
    if plan.wire == "responses":
        path, body = responses.PATH, responses.write_request(call, plan, system, messages)
    else:
        path = chat.PATH
        body = chat.write_request(call, plan, connection.preset, system, messages)
    body["stream"] = True  # a long answer without it looks like a connection that died
    return path, body | _gateway_extras(call, connection, limits, body)


def _gateway_extras(
    call: ModelCall, connection: Connection, limits: Limits, body: dict[str, Any]
) -> dict[str, Any]:
    preset = connection.preset
    extras: dict[str, Any] = {}
    if preset.cache_key_field and (conversation := call.strand_id or call.job_id):
        extras[preset.cache_key_field] = conversation
    if not preset.routes_providers:
        return extras
    private = connection.no_training or limits.require_no_training
    provider: dict[str, Any] = {"data_collection": "deny" if private else "allow"}
    if connection.zero_retention:
        provider["zdr"] = True
    if {"tools", "response_format", "text"} & body.keys():
        # Otherwise a provider that does not know these would silently leave them out.
        provider["require_parameters"] = True
    return extras | {
        "provider": provider,
        "cache_control": {"type": "ephemeral"},
        # On by default there: it takes out the middle of what is too long, and does not say so.
        "plugins": [{"id": "context-compression", "enabled": False}],
    }
