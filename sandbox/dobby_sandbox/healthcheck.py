"""Container health check. Exits with an error when the service does not answer."""

import os
import urllib.request

PORT = os.environ.get("DOBBY_SANDBOX_PORT") or "8070"

if __name__ == "__main__":
    urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=4).read()
