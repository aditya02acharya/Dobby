"""A mail server for tests: it accepts every message, prints who it was for and keeps nothing."""

import asyncio
import sys

PORT = 2525


async def serve(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    async def say(line: str) -> None:
        writer.write(f"{line}\r\n".encode())
        await writer.drain()

    await say("220 mail ESMTP test sink")
    recipients: list[str] = []
    while line := (await reader.readline()).decode(errors="replace").strip():
        command = line.upper()
        if command.startswith(("EHLO", "HELO")):
            await say("250 mail")
        elif command.startswith("RCPT TO:"):
            recipients.append(line[8:].strip(" <>"))
            await say("250 OK")
        elif command == "DATA":
            await say("354 End with a line that holds only a dot")
            await reader.readuntil(b"\r\n.\r\n")
            sys.stdout.write(f"accepted for {', '.join(recipients)}\n")
            sys.stdout.flush()
            recipients.clear()
            await say("250 OK: kept nothing")
        elif command == "QUIT":
            await say("221 Bye")
            break
        else:  # MAIL FROM, RSET, NOOP
            await say("250 OK")
    writer.close()


async def main() -> None:
    server = await asyncio.start_server(serve, "0.0.0.0", PORT)  # noqa: S104 - inside its network
    async with server:
        await server.serve_forever()


asyncio.run(main())
