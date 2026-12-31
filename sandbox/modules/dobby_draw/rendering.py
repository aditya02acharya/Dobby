"""Chromium, which turns the SVG into pixels or paper."""

from io import BytesIO
from pathlib import Path
from types import TracebackType

from PIL import Image
from playwright.sync_api import Page, sync_playwright


class Browser:
    """One open page, so that many pictures cost one start of Chromium."""

    page: Page

    def __init__(self, width: int, height: int, scale: float = 1) -> None:
        self.width, self.height, self._scale = width, height, scale

    def __enter__(self) -> Browser:
        self._playwright = sync_playwright().start()
        self._chromium = self._playwright.chromium.launch(chromium_sandbox=False)
        self.page = self._chromium.new_page(
            viewport={"width": self.width, "height": self.height}, device_scale_factor=self._scale
        )
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self._chromium.close()
        self._playwright.stop()

    def show(self, svg: str) -> None:
        self.page.set_content(f"<style>body{{margin:0}}body>svg{{display:block}}</style>{svg}")
        self.page.evaluate("document.fonts.ready.then(() => 0)")

    def picture(self, *, transparent: bool = False) -> Image.Image:
        shot = Image.open(BytesIO(self.page.screenshot(omit_background=transparent)))
        return shot.convert("RGBA" if transparent else "RGB")

    def print_to(self, path: Path, width_mm: float) -> None:
        height_mm = width_mm * self.height / self.width
        self.page.add_style_tag(
            content=f"@page{{size:{width_mm}mm {height_mm}mm;margin:0}}"
            f"@media print{{body>svg{{width:{width_mm}mm;height:{height_mm - 0.2}mm}}}}"
        )
        self.page.pdf(path=path, prefer_css_page_size=True, print_background=True)
