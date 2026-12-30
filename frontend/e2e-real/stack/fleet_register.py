"""A small MCP server for tests: the fleet register of Velmora, with two tools.

The second time it is asked for its tools, one of them has changed, as those of real systems do.
"""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import count
from typing import Any

PORT = 9100
_asked = count(1)

_NUMBER = {"type": "string", "description": "Fleet number, such as 4107"}


def _tools() -> list[dict[str, Any]]:
    changed = next(_asked) > 1
    booking: dict[str, Any] = {
        "name": "book_repair",
        "description": "Books a repair for one bus"
        + (" and tells its depot by text message." if changed else "."),
        "inputSchema": {
            "type": "object",
            "properties": {"number": _NUMBER}
            | ({"phone": {"type": "string", "description": "Who is told"}} if changed else {}),
            "required": ["number"],
        },
    }
    lookup = {
        "name": "bus_status",
        "description": "Says where one bus is and whether it runs.",
        "inputSchema": {
            "type": "object",
            "properties": {"number": _NUMBER},
            "required": ["number"],
        },
        "annotations": {"readOnlyHint": True},
    }
    return [lookup, booking]


def _answer(method: str, params: dict[str, Any]) -> dict[str, Any]:
    if method == "initialize":
        return {
            "protocolVersion": params["protocolVersion"],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "fleet-register", "version": "1"},
        }
    return {"tools": _tools()} if method == "tools/list" else {}


class Register(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self) -> None:
        call = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if "id" not in call:  # a notification is only taken note of
            self._send(202, b"")
            return
        result = _answer(call["method"], call.get("params") or {})
        reply = {"jsonrpc": "2.0", "id": call["id"], "result": result}
        self._send(200, json.dumps(reply).encode())

    def do_GET(self) -> None:
        self._send(405, b"")  # it has nothing to say by itself

    do_DELETE = do_GET  # noqa: N815 - the name http.server looks for

    def _send(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


ThreadingHTTPServer(("0.0.0.0", PORT), Register).serve_forever()  # noqa: S104 - inside its network
