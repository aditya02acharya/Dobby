"""Fetches the fonts of display.toml with their licences: `fetch.py display.toml <folder>`.

Runs while the image is built, and stops when a file is not the one that was chosen.
"""

import hashlib
import sys
import tomllib
import urllib.request
from pathlib import Path
from urllib.parse import quote

_FONTS = "https://raw.githubusercontent.com/google/fonts"


def main(chosen: Path, folder: Path) -> None:
    listed = tomllib.loads(chosen.read_text(encoding="utf-8"))
    folder.mkdir(parents=True)
    for font in listed["font"]:
        family, _, name = font["file"].partition("/")
        address = f"{_FONTS}/{listed['commit']}/ofl/{family}"
        (folder / name).write_bytes(_fetched(f"{address}/{quote(name)}", font["sha256"]))
        licence = _fetched(f"{address}/OFL.txt", font["licence_sha256"])
        (folder / f"{family}-OFL.txt").write_bytes(licence)


def _fetched(address: str, sha256: str) -> bytes:
    with urllib.request.urlopen(address, timeout=60) as response:
        content = response.read()
    if (found := hashlib.sha256(content).hexdigest()) != sha256:
        raise SystemExit(f"{address} is not the file that was chosen: {found}")
    return content


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
