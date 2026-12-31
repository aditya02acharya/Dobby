import io
import json
import zipfile
from typing import Any

import openpyxl
import pytest
from conftest import Job
from docx import Document
from openpyxl.workbook.defined_name import DefinedName
from PIL import Image
from pptx import Presentation


def _png(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data)).convert("RGB")


def _saved(document: Any) -> bytes:
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue()


def _workbook() -> bytes:
    book = openpyxl.Workbook()
    inputs = book.active
    inputs.title = "Inputs"
    for row in (("Growth", 0.1), ("Base", 100), ("Fixed", 7)):
        inputs.append(row)
    model = book.create_sheet("My Model")
    model["A1"] = "=Inputs!B2*(1+Inputs!B1)"
    model["A2"] = "=SUM(A1:A1,Rate)"
    model["A3"] = 110  # typed in, so it cannot follow its inputs
    model["A4"] = "=Inputs!B3*2"
    model["A5"] = '=IF(A1>150,"high","low")'
    model["A6"] = "=1/(Inputs!B2-200)"
    book.defined_names["Rate"] = DefinedName("Rate", attr_text="Inputs!$B$1")
    return _saved(book)


def test_recalculate_follows_changed_inputs(job: Job) -> None:
    original = _workbook()
    job.put("model.xlsx", original)
    done = job.post("recalculate", path="model.xlsx", set={"Inputs!B2": 200})
    cells = {cell["cell"]: cell for cell in done["formulas"]}
    assert set(cells) == {f"'My Model'!A{row}" for row in (1, 2, 4, 5, 6)}
    first = cells["'My Model'!A1"]
    assert first["formula"] == "=Inputs!B2*(1+Inputs!B1)"
    assert first["before"] == pytest.approx(110) and first["after"] == pytest.approx(220)
    changed = {name[-2:] for name, cell in cells.items() if cell["changed"]}
    dependent = {name[-2:] for name, cell in cells.items() if cell["depends_on_set"]}
    assert changed == dependent == {"A1", "A2", "A5", "A6"}
    assert cells["'My Model'!A5"]["after"] == "high"
    assert cells["'My Model'!A6"]["error"] == "#DIV/0!" and done["error_count"] == 1
    assert done["inputs"] == [
        {"cell": "Inputs!B2", "before": 100, "after": 200, "was_formula": False}
    ]
    copy = job.result(done["result_id"], done["file"]["name"])
    values = openpyxl.load_workbook(io.BytesIO(copy), data_only=True)["My Model"]
    assert values["A1"].value == pytest.approx(220)
    assert job.get("model.xlsx") == original
    assert list(job.files()) == ["model.xlsx"]


def test_recalculate_accepts_every_kind_of_value(job: Job) -> None:
    job.put("m.xlsx", _workbook())
    settings = {"Inputs!B1": None, "Inputs!B3": "=SUM(Inputs!B2,'My Model'!A3)", "Inputs!C1": True}
    done = job.post("recalculate", path="m.xlsx", set=settings)
    assert [cell["after"] for cell in done["inputs"]] == [None, 210, True]
    status, message = job.refusal("recalculate", path="m.xlsx", set={"Nope!A1": 1})
    assert status == 422 and "Inputs, My Model" in message
    for cell in ("A1", "Inputs!ZZZ1"):
        status, message = job.refusal("recalculate", path="m.xlsx", set={cell: 1})
        assert status == 422 and "Sheet!A1" in message
    done = job.post("recalculate", path="m.xlsx", set={"inputs!B2": 200})
    assert any(cell["depends_on_set"] for cell in done["formulas"])


def test_recalculate_a_consolidation_and_running_totals(job: Job) -> None:
    book = openpyxl.Workbook()
    book.active.title = "Jan"
    for month in ("Jan", "Feb", "Mar"):
        sheet = book[month] if month == "Jan" else book.create_sheet(month)
        sheet["A1"] = 1
    book.create_sheet("Year")["A1"] = "=SUM(Jan:Mar!A1)"
    long = book.create_sheet("Long")
    for row in range(1, 10_001):
        long.append([row, f"=SUM($A$1:A{row})", f"=B{row}+C{row - 1}" if row > 1 else "=B1"])
    job.put("m.xlsx", _saved(book))
    done = job.post("recalculate", path="m.xlsx", set={"Feb!A1": 5, "Long!A1": 0}, timeout_s=60)
    total = done["formulas"][0]
    assert (total["formula"], total["after"]) == ("=SUM(Jan:Mar!A1)", 7)
    assert all(cell["depends_on_set"] and cell["changed"] for cell in done["formulas"])
    assert done["formula_count"] == 20_001 and done["truncated"]


def test_the_sheet_of_a_csv_file_has_its_name(job: Job) -> None:
    job.put("Prices 1.csv", "price,double\n1,=A2*2\n")
    done = job.post("recalculate", path="Prices 1.csv", set={"'Prices 1'!A2": 5})
    assert [(cell["before"], cell["after"]) for cell in done["formulas"]] == [(2, 10)]


def test_modern_excel_functions(job: Job) -> None:
    book = openpyxl.Workbook()
    book.active.append([1, 10, "=_xlfn.XLOOKUP(2,A1:A2,B1:B2)"])
    book.active.append([2, 20, "=_xlfn.LET(_xlpm.x,A2,_xlpm.x*3)"])
    job.put("modern.xlsx", _saved(book))
    done = job.post("recalculate", path="modern.xlsx")
    assert [cell["after"] for cell in done["formulas"]] == [20, 6]


def _document() -> bytes:
    document = Document()
    document.add_heading("Report", 1)
    document.add_paragraph("First page")
    document.add_page_break()
    document.add_paragraph("第二ページ 😀")
    return _saved(document)


def _picture() -> bytes:
    stream = io.BytesIO()
    Image.new("RGB", (40, 30), "blue").save(stream, "PNG")
    return stream.getvalue()


def _of_kind(data: bytes, usual: str, kind: str) -> bytes:
    """A template or a slide show differs from an ordinary file by one word inside."""
    made = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as old, zipfile.ZipFile(made, "w") as new:
        for name in old.namelist():
            content = old.read(name)
            if name == "[Content_Types].xml":
                assert usual.encode() in content
                content = content.replace(usual.encode(), kind.encode())
            new.writestr(name, content)
    return made.getvalue()


def _slides() -> bytes:
    deck = Presentation()
    for title in ("One", "Two", "Three"):
        deck.slides.add_slide(deck.slide_layouts[5]).shapes.title.text = title
    return _saved(deck)


SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="300" height="200"><rect width="300" \
height="200" fill="red"/></svg>'


@pytest.mark.parametrize(
    ("name", "content", "engine", "pages"),
    [
        ("a.docx", _document(), "libreoffice", 2),
        ("a.pptx", _slides(), "libreoffice", 3),
        ("a.dotx", _of_kind(_document(), "document.main", "template.main"), "libreoffice", 2),
        ("a.potx", _of_kind(_slides(), "presentation.main", "template.main"), "libreoffice", 3),
        ("a.ppsx", _of_kind(_slides(), "presentation.main", "slideshow.main"), "libreoffice", 3),
        ("a.xlsx", _workbook(), "libreoffice", 2),
        ("a.csv", "name,value\nü,1\n", "libreoffice", 1),
        ("a.html", "<h1>Hi</h1><p style='break-before:page'>Two", "chromium", 2),
        (
            "a.md",
            "# Hi\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\nX[^1]\n\n[^1]: Y",
            "chromium",
            1,
        ),
        ("sub/a #1 50%.svg", SVG, "chromium", 1),
        ("a.txt", "plain <text>", "chromium", 1),
        ("a.png", _picture(), "pillow", 1),
        ("scan.pdf", _picture(), "pillow", 1),
    ],
)
def test_render(job: Job, name: str, content: str | bytes, engine: str, pages: int) -> None:
    job.put(name, content)
    done = job.post("render", path=name)
    assert (done["engine"], done["page_count"], len(done["pages"])) == (engine, pages, pages), done
    assert job.result(done["result_id"], done["pdf"]["name"]).startswith(b"%PDF")
    for page in done["pages"]:
        image = _png(job.result(done["result_id"], page["name"]))
        assert image.size == (page["width"], page["height"])
        assert len(image.getcolors(10**7) or []) > 0
        blank = image.getcolors(1) == [(image.width * image.height, (255, 255, 255))]
        assert not blank, page
    assert list(job.files()) == [name]


def test_render_a_pdf_and_limit_its_pages(job: Job) -> None:
    job.put("a.pptx", _slides())
    first = job.post("render", path="a.pptx")
    job.put("b.pdf", job.result(first["result_id"], "document.pdf"))
    done = job.post("render", path="b.pdf", max_pages=2, dpi=50)
    assert (done["page_count"], len(done["pages"]), done["engine"]) == (3, 2, "original")
    assert "first 2 of 3" in done["notes"][0]
    job.put("photo.jpg", job.result(first["result_id"], "document.pdf"))
    assert job.post("render", path="photo.jpg")["page_count"] == 3


def test_render_explains_what_it_cannot_do(job: Job) -> None:
    job.put("broken.docx", b"PK\x03\x04 nothing")
    job.put("broken.pdf", b"nothing")
    job.put("broken.png", b"nothing")
    job.put("really-markdown.docx", "# Report")
    reasons = {
        "broken.pdf": "could not be read",
        "a.bin": "cannot be shown",
        "broken.png": "not an image",
        "really-markdown.docx": "not a real .docx",
    }
    job.put("a.bin", b"x")
    for name, reason in reasons.items():
        status, message = job.refusal("render", path=name)
        assert status == 422 and reason in message, message
    assert job.refusal("render", path="missing.docx")[0] == 404
    assert job.refusal("render", path="broken.docx")[0] == 422


def test_renders_run_side_by_side(job: Job) -> None:
    from concurrent.futures import ThreadPoolExecutor

    job.put("a.docx", _document())
    with ThreadPoolExecutor() as pool:
        done = list(pool.map(lambda _: job.post("render", path="a.docx"), range(4)))
    assert [result["page_count"] for result in done] == [2] * 4
    assert len({result["result_id"] for result in done}) == 4


PAGE = """<!doctype html><html lang="en"><title>Shop</title>
<meta name="viewport" content="width=device-width">
<link rel="stylesheet" href="css/style.css"><script src="https://cdn.example.com/lib.js"></script>
<h1>Shop</h1><img src="logo.png"><img src="missing.png" alt="gone">
<label>Name <input id="name"></label><button onclick="greet()">Greet</button><p id="out"></p>
<div class="wide">wide</div>
<script type="module">
  import { hello } from './js/hello.js';
  window.greet = () => { document.querySelector('#out').textContent = hello(name.value); };
  const data = await (await fetch('data.json')).json();
  console.error('from the page ' + data.value);
  setTimeout(() => { throw new Error('late problem') }, 50);
</script></html>"""


def _site(job: Job) -> None:
    job.put("site/index.html", PAGE)
    job.put("site/css/style.css", ".wide { width: 700px; background: #eee }")
    job.put("site/js/hello.js", "export const hello = n => 'Hello ' + document.title + n;")
    job.put("site/data.json", json.dumps({"value": 42}))
    stream = io.BytesIO()
    Image.new("RGB", (40, 30), "blue").save(stream, "PNG")
    job.put("site/logo.png", stream.getvalue())


def test_browse_reports_what_a_visitor_meets(job: Job) -> None:
    _site(job)
    done = job.post(
        "browse",
        path="site/index.html",
        root="site",
        steps=[
            {"do": "fill", "target": "#name", "value": "Ann"},
            {"do": "click", "target": "text=Greet"},
            {"do": "expect_text", "target": "#out", "value": "Hello Shop"},
            {"do": "expect_text", "target": "#out", "value": "Goodbye"},
            {"do": "read_text", "target": "h1"},
            {"do": "screenshot"},
            {"do": "click", "target": "#not-there"},
            {"do": "read_text", "target": "h1"},
        ],
    )
    desktop, phone = done["visits"]
    assert desktop["title"] == "Shop"
    assert [step["ok"] for step in desktop["steps"]] == [True] * 3 + [False] + [True] * 2 + [
        False,
        False,
    ]
    assert desktop["steps"][4]["text"] == "Shop"
    assert desktop["steps"][7]["error"] == "Not tried, because step 6 failed."
    levels = {(message["level"], message["text"]) for message in desktop["console"]}
    assert ("error", "from the page 42") in levels
    assert any(level == "exception" and "late problem" in text for level, text in levels)
    assert {(failure["url"], failure["reason"]) for failure in desktop["failed_requests"]} == {
        ("https://cdn.example.com/lib.js", "offline"),
        ("http://localhost/missing.png", "missing"),
    }
    assert desktop["broken_images"] == ["http://localhost/missing.png"]
    assert not desktop["overflows_sideways"] and phone["overflows_sideways"]
    assert "image-alt" in {finding["rule"] for finding in desktop["accessibility"]}
    assert desktop["accessibility_error"] == ""
    names = [shot["name"] for shot in desktop["screenshots"]]
    assert names == ["desktop-loaded.png", "desktop-step-5.png", "desktop-after-steps.png"]
    assert _png(job.result(done["result_id"], names[0])).width == 1280
    assert _png(job.result(done["result_id"], "phone-loaded.png")).width >= 390


def test_browse_goes_to_other_pages(job: Job) -> None:
    job.put("a.html", "<h1>A</h1>")
    job.put("b c.html", "<h1 id=x>B</h1><script>document.title = location.search</script>")
    done = job.post(
        "browse",
        path="a.html",
        viewports=[{"name": "only", "width": 800, "height": 600}],
        steps=[
            {"do": "goto", "value": "b c.html?tab=2#x"},
            {"do": "read_text", "target": "h1"},
            {"do": "goto", "value": "missing.html"},
            {"do": "read_text", "target": "h1"},
        ],
    )
    visit = done["visits"][0]
    assert [step["ok"] for step in visit["steps"]] == [True, True, False, False]
    assert visit["steps"][1]["text"] == "B" and "missing.html" in visit["steps"][2]["error"]


def test_browse_ends_a_page_that_never_yields(job: Job) -> None:
    job.put("loop.html", "<h1>x</h1><script>while (true) {}</script>")
    status, message = job.refusal("browse", path="loop.html", timeout_s=15)
    assert status == 422 and "finish" in message


def test_the_agent_can_use_the_browser_itself(job: Job) -> None:
    code = """
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(); g = b.new_page(); g.set_content('<h1>hey</h1>')
    print(g.inner_text('h1')); g.screenshot(path='x.png'); b.close()
"""
    done = job.python(code)
    assert done["stdout"] == "hey\n", done["stderr"]


def test_the_agent_can_use_libreoffice_itself(job: Job) -> None:
    job.put("a.docx", _document())
    done = job.shell("soffice --headless --convert-to pdf a.docx")
    assert [file["path"] for file in done["changed_files"]] == ["a.pdf"], done
