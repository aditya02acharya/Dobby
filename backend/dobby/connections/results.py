"""The answer of a tool as text. It was written by somebody else and may be very long."""

from typing import Any

from mcp.types import CallToolResult, EmbeddedResource, ResourceLink, TextContent

from dobby.contract import SourceKind
from dobby.core.canonical import canonical_json, fingerprint
from dobby.sources.opened import NewSource

from .servers import AcceptedTool

_LONGEST = 200_000  # characters


def result_text(result: CallToolResult) -> str:
    parts = [text for block in result.content if (text := _block_text(block))]
    structured = result.structured_content
    if structured is not None and not any(isinstance(b, TextContent) for b in result.content):
        parts.append(canonical_json(structured).decode())
    text = "\n\n".join(parts) or "The tool returned nothing."
    if len(text) <= _LONGEST:
        return text
    return (
        f"{text[:_LONGEST]}\n\n[Cut here: {len(text) - _LONGEST:,} more characters were returned.]"
    )


def _block_text(block: Any) -> str:
    match block:
        case TextContent():
            return block.text
        case ResourceLink():
            return f"[Link: {block.name}, {block.uri}]"
        case EmbeddedResource():
            inside = getattr(block.resource, "text", None)
            return inside or f"[File not shown: {block.resource.uri}]"
    return f"[{getattr(block, 'type', 'content')} not shown]"


def as_source(tool: AcceptedTool, arguments: dict[str, Any], text: str) -> NewSource:
    """The answer as something claims can cite. It names the system, which already knows it."""
    return NewSource(
        kind=SourceKind.TOOL,
        title=f"{tool.definition.name} in {tool.connection}",
        text=text,
        asked=fingerprint([tool.connection_id, tool.definition.name, arguments]),
        publisher=tool.connection,
        # Private, because it comes from a system that only this organisation's token opens.
        private=True,
    )
