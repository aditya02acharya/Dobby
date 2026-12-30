"""The three APIs, as interchangeable sets of functions."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

from .errors import GatewayError
from .exchange import Exchange
from .parse_chat import parse_chat
from .parse_messages import parse_messages
from .parse_responses import parse_responses
from .render_chat import chat_body, chat_stream, chat_stream_error
from .render_messages import messages_body, messages_stream, messages_stream_error
from .render_responses import responses_body, responses_stream, responses_stream_error
from .request import ModelRequest


@dataclass(frozen=True)
class WireFormat:
    parse: Callable[[dict[str, Any]], ModelRequest]
    body: Callable[[Exchange], dict[str, Any]]
    stream: Callable[[Exchange], Iterator[str]]
    stream_error: Callable[[GatewayError], str]


CHAT = WireFormat(parse_chat, chat_body, chat_stream, chat_stream_error)
RESPONSES = WireFormat(parse_responses, responses_body, responses_stream, responses_stream_error)
MESSAGES = WireFormat(parse_messages, messages_body, messages_stream, messages_stream_error)
