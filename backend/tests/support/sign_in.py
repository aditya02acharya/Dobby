"""Acting as a person whose session token the test holds."""

import httpx2

from dobby.api.dependencies import SESSION_COOKIE


def use_session(client: httpx2.AsyncClient, token: str) -> None:
    """Replaces the cookie jar, which does not send cookies for the host `localhost`."""
    client.cookies.clear()
    client.headers["Cookie"] = f"{SESSION_COOKIE}={token}"
