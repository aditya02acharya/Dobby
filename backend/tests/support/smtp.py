"""A mail server under a test's control, on a real socket."""

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from email import message_from_bytes, policy
from email.message import EmailMessage


@dataclass
class MailServer:
    port: int = 0
    refuse: set[str] = field(default_factory=set)  # recipients it does not accept
    offers: tuple[str, ...] = ()  # what it says it can do, such as "AUTH PLAIN"
    after_data: str = "250 2.0.0 queued as 1A2B"  # "" closes the connection without an answer
    hang_up_after: int = 0  # when set, closes the connection after that many bytes of a message
    envelopes: list[tuple[str, list[str]]] = field(default_factory=list)
    raw: list[bytes] = field(default_factory=list)

    @property
    def messages(self) -> list[EmailMessage]:
        return [message_from_bytes(data, policy=policy.default) for data in self.raw]

    async def serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        def say(line: str) -> None:
            writer.write(f"{line}\r\n".encode())

        say("220 test")
        sender, recipients = "", []
        while line := (await reader.readline()).decode().strip():
            command = line.upper()
            if command.startswith("EHLO"):
                for offer in ("test", *self.offers):
                    say(f"250-{offer}")
            if command.startswith("MAIL FROM"):
                sender = _address(line)
                say("250 ok")
            elif command.startswith("RCPT TO"):
                recipient = _address(line)
                known = recipient not in self.refuse
                recipients += [recipient] if known else []
                say("250 ok" if known else "550 5.1.1 no such user")
            elif command == "DATA":
                say("354 go on")
                if self.hang_up_after:
                    await reader.readexactly(self.hang_up_after)
                    writer.transport.abort()
                    return
                data = await reader.readuntil(b"\r\n.\r\n")
                self.raw.append(data.removesuffix(b".\r\n").replace(b"\r\n..", b"\r\n."))
                self.envelopes.append((sender, recipients))
                if not self.after_data:
                    break
                say(self.after_data)
            else:
                say("250 ok")
        writer.close()


@asynccontextmanager
async def running_mail_server() -> AsyncGenerator[MailServer]:
    mail = MailServer()
    server = await asyncio.start_server(mail.serve, "127.0.0.1", 0)
    mail.port = server.sockets[0].getsockname()[1]
    async with server:
        yield mail


def _address(line: str) -> str:
    return line.partition("<")[2].partition(">")[0]
