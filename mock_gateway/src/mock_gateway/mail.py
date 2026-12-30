"""A mail server for the demonstration. It delivers nothing, and says so in its answers.

It accepts only addresses that cannot exist (RFC 2606), so nobody can take an email for sent that
was meant to arrive somewhere.
"""

import asyncio
import re

_NOBODY = re.compile(r"[@.]example(\.(com|net|org))?$", re.IGNORECASE)
_ACCEPTED = "250 Demonstration: accepted, and delivered to nobody"
_REFUSED = "550 Demonstration: only invented addresses, such as ann@velmora.example, are accepted"


async def start_mail_server(host: str, port: int) -> asyncio.Server:
    return await asyncio.start_server(_converse, host, port)


async def _converse(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    async def say(line: str) -> None:
        writer.write(f"{line}\r\n".encode())
        await writer.drain()

    has_recipient = False
    try:
        await say("220 Demonstration mail server")
        while line := (await reader.readline()).decode(errors="replace").strip():
            command = line.upper()
            if command.startswith("RCPT TO:"):
                invented = _NOBODY.search(line.partition("<")[2].partition(">")[0])
                has_recipient = has_recipient or invented is not None
                await say("250 OK" if invented else _REFUSED)
            elif command == "DATA" and has_recipient:
                await say("354 End with a line that holds only a dot")
                while await reader.readline() not in (b".\r\n", b""):
                    pass  # nothing of it is kept
                has_recipient = False
                await say(_ACCEPTED)
            elif command == "DATA":
                await say("503 Name a recipient first")
            elif command == "QUIT":
                await say("221 Goodbye")
                break
            elif command.startswith(("EHLO", "HELO", "MAIL FROM:", "RSET", "NOOP")):
                await say("250 OK")
            else:
                await say("502 Not known here")
    except ConnectionError, ValueError:  # the client left, or sent a line without an end
        pass
    finally:
        writer.close()
