"""The fixture web's pages: a small, fictional, internally consistent set of sources."""

import re
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from functools import cached_property
from html import escape
from pathlib import Path
from string import Template

CONTENT = Path(__file__).parent / "content"
MEDIA_TYPES = {".html": "text/html", ".csv": "text/csv", ".pdf": "application/pdf"}
LINK = re.compile(r"\{\{([^/}]+)/([^}]+)\}\}")
TAG = re.compile(r"<[^>]+>")

# Where a page lives, given its site and path. Depends on how the reader reached us.
Locate = Callable[[str, str], str]


@dataclass(frozen=True)
class Page:
    site: str
    site_name: str
    path: str
    file: str
    title: str
    author: str
    published: str  # ISO date
    summary: str

    @property
    def media_type(self) -> str:
        return MEDIA_TYPES[Path(self.file).suffix]

    @cached_property
    def words(self) -> str:
        """Text for the search index. The PDF is found by its title and summary."""
        body = "" if self.file.endswith(".pdf") else self._source.decode()
        return f"{self.title} {self.summary} {TAG.sub(' ', LINK.sub(' ', body))}"

    def content(self, locate: Locate) -> bytes:
        if not self.file.endswith(".html"):
            return self._source
        day = date.fromisoformat(self.published)
        article = LINK.sub(lambda link: escape(locate(link[1], link[2])), self._source.decode())
        layout = Template((CONTENT / "layout.html").read_text())
        return layout.substitute(
            title=escape(self.title),
            site_name=escape(self.site_name),
            summary=escape(self.summary),
            author=escape(self.author),
            published=self.published,
            published_long=f"{day.day} {day:%B %Y}",
            article=article,
        ).encode()

    @property
    def _source(self) -> bytes:
        return (CONTENT / self.file).read_bytes()


def load_pages() -> list[Page]:
    listed = tomllib.loads((CONTENT / "pages.toml").read_text())
    sites = listed["sites"]
    return [Page(site_name=sites[page["site"]], **page) for page in listed["pages"]]
