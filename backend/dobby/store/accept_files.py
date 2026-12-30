"""Says that the stored files belong to this database, when Dobby cannot tell.

`python -m dobby.store.accept_files` says what that would delete, and `--yes` does it. When this
is right is in docs/OPERATIONS.md.
"""

import asyncio
import sys

from dobby.core.clock import SystemClock
from dobby.core.config import Settings

from .blobs import Blobs
from .garbage import GarbageCollector
from .pairing import Pairing
from .session import Database


async def accept(database: Database, blobs: Blobs, *, sure: bool) -> str:
    """What was done, or would be."""
    clock = SystemClock()
    pairing = Pairing(database, blobs, clock)
    async with database.session() as session:
        if not await pairing.problem(session):
            return "The stored files belong to this database. There is nothing to accept."
    unused, stored = await GarbageCollector(database, blobs, clock, pairing).unused()
    count = f"{unused} of the {stored} stored files belong to nothing in this database"
    if not sure:
        return (
            f"{count}. After accepting, Dobby deletes them for good within an hour, or once they "
            "are a day old. To accept, run this again with --yes at the end."
        )
    await pairing.accept()
    return f"Accepted. {count}, and are deleted within an hour, or once they are a day old."


async def _main() -> None:
    settings = Settings()
    database = Database(settings.database_url.get_secret_value())
    try:
        said = await accept(database, Blobs(settings.blob_dir), sure=sys.argv[1:] == ["--yes"])
    finally:
        await database.close()
    sys.stdout.write(f"{said}\n")


if __name__ == "__main__":
    asyncio.run(_main())
