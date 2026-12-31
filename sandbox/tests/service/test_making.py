"""What the agent's Python can make: each library makes one small thing, and pages come alive."""

import json
from pathlib import Path

import pytest
from conftest import Job

SHAPES = """
import mapbox_vector_tile, pyproj, shapefile, shapely
square = shapely.box(0, 0, 10, 10)
shapely.unary_union([square, shapely.box(5, 0, 20, 10)]).area == 200 or exit("shapely")
zurich = pyproj.Transformer.from_crs(4326, 2056, always_xy=True).transform(7.43864, 46.95108)
max(abs(zurich[0] - 2600000), abs(zurich[1] - 1200000)) < 5 or exit(f"pyproj {zurich}")
layer = {"name": "a", "features": [{"geometry": square, "properties": {}}]}
tile = mapbox_vector_tile.encode(layer)
len(mapbox_vector_tile.decode(tile)["a"]["features"]) == 1 or exit("mapbox_vector_tile")
with shapefile.Writer("towns") as towns:
    towns.field("name"); towns.point(1, 2); towns.record("Bern")
shapefile.Reader("towns").record(0)["name"] == "Bern" or exit("shapefile")
"""
SOLID = """
import shapely, trimesh
from dobby_check.solids import check_solid
plate = trimesh.creation.extrude_polygon(shapely.box(0, 0, 20, 20) - shapely.box(5, 5, 9, 9), 3)
post = trimesh.creation.box([4, 4, 20], trimesh.transformations.translation_matrix([15, 15, 9]))
for file in ("part.stl", "part.3mf", "part.glb"):
    trimesh.boolean.union([plate, post]).export(file)
    check_solid(file)
"""
SOUND = """
import base64, pathlib, numpy as np, soundfile, verovio
from dobby_check.scores import check_score
tune = "X:1\\nT:Tune\\nM:3/4\\nL:1/8\\nK:G\\nG2 B2 d2|G6|]\\n"
check_score(tune)
toolkit = verovio.toolkit()
toolkit.loadData(tune)
toolkit.renderToSVG(1).count('class="note"') == 4 or exit("verovio")
base64.b64decode(toolkit.renderToMIDI())[:4] == b"MThd" or exit("MIDI")
wave = np.sin(np.arange(22050) / 8)
for name, kind in (("tune.mp3", "MP3"), ("tune.ogg", "OGG")):
    soundfile.write(name, wave, 22050, format=kind)
    abs(soundfile.info(name).duration - 1) < 0.1 or exit(name)
"""
CALENDAR_AND_CODE = """
import datetime, zoneinfo, icalendar, zxingcpp
from PIL import Image
from dobby_check.codes import check_code
start = datetime.datetime(2027, 3, 1, 9, tzinfo=zoneinfo.ZoneInfo("Europe/Berlin"))
calendar = icalendar.Calendar()
calendar.add_component(icalendar.Event.new(summary="Müll", start=start))
calendar.add_missing_timezones()
read = icalendar.Calendar.from_ical(calendar.to_ical())
read.events[0].start == start or exit("icalendar")
code = zxingcpp.create_barcode("https://a.example/", zxingcpp.BarcodeFormat.QRCode)
Image.fromarray(code.to_image(scale=6)).save("code.png")
check_code("code.png", "https://a.example/")
"""


@pytest.mark.parametrize("program", [SHAPES, SOLID, SOUND, CALENDAR_AND_CODE])
def test_each_library_makes_something(job: Job, program: str) -> None:
    done = job.python(program)
    assert (done["exit_code"], done["stderr"]) == (0, "")


@pytest.mark.parametrize(
    "family",
    [
        "Anton",
        "Bangers",
        "Caveat",
        "Abril Fatface",
        "Shrikhand",
        "Pacifico",
        "Monoton",
        "Press Start 2P",
        "Playfair Display",
    ],
)
def test_a_font_for_posters_is_there_with_its_licence(job: Job, family: str) -> None:
    found = job.shell(
        f'file=$(fc-match -f "%{{file}}" "{family}:charset=df 141 17e"); echo "$file"'
    )
    path = found["stdout"].strip()
    folder, _, name = path.rpartition("/")
    assert name.lower().startswith(family.lower().replace(" ", "")), path
    licence = f"{folder}/{family.lower().replace(' ', '')}-OFL.txt"
    assert "SIL OPEN FONT LICENSE" in job.shell(f"cat '{licence}'")["stdout"]


PAGE = """
import json
from dobby_page import page

def work(n, cost, tax):
    return {"sum": round(n * cost * (1.2 if tax else 1), 2), "much": n * cost > 6}

page("page.html", '''<main><h1>It costs €<output name="sum" data-places="2"></output></h1>
<p data-when="much">That is much.</p>
<label>How many <input type="range" name="n" min="1" max="5" step="1" value="2"></label>
<label>For each <input type="range" name="cost" min="0.5" max="2.5" step="0.5" value="1"></label>
<label><input type="checkbox" name="tax"> With tax</label></main>''', work=work)
every = [(n, cost, tax) for n in range(1, 6) for cost in (.5, 1, 1.5, 2, 2.5) for tax in (0, 1)]
print(json.dumps([[*at, work(*at)["sum"], work(*at)["much"]] for at in every]))
"""
LOOK = """
import json, sys
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    browser = p.chromium.launch()
    tab = browser.new_page()
    tab.goto("file://" + sys.argv[1])
    print(json.dumps(tab.evaluate('''every => [dobby.faults, every.map(([n, cost, tax]) => {
      dobby.set({n, cost, tax: Boolean(tax)});
      return [n, cost, tax, Number(document.querySelector('h1 output').textContent),
        !document.querySelector('p').hidden];
    })]''', json.loads(sys.stdin.read()))))
"""


def test_a_page_shows_what_python_worked_out(job: Job) -> None:
    made = job.python(PAGE)
    assert made["exit_code"] == 0, made["stderr"]
    said, worked_out = made["stdout"].splitlines()
    assert "put in" in said and len(json.loads(worked_out)) == 50
    job.put("look.py", LOOK)
    seen = job.shell('python look.py "$PWD/page.html"', stdin=worked_out)
    assert seen["exit_code"] == 0, seen["stderr"]
    assert json.loads(seen["stdout"]) == [[], json.loads(worked_out)]


def test_the_example_of_the_reference_and_a_look_at_it(job: Job) -> None:
    made = job.python(Path(__file__).with_name("example.py").read_text(encoding="utf-8"))
    assert (made["exit_code"], made["stderr"]) == (0, "")
    seen = job.shell("python -m dobby_check.pages order.html")
    pictures = [f"order-{each}.png" for each in ("1440", "1440-changed", "390", "390-changed")]
    assert (seen["exit_code"], seen["stdout"]) == (0, f"LOOK AT: {', '.join(pictures)}\n"), seen
    files = job.files()
    assert all(files[picture]["size"] > 10_000 for picture in pictures)


DRAWING = """
from dobby_draw import Box, Picture
picture = Picture("tall", "#0e2a3b")
picture.text("Moon over Bern", Box(80, 60, 900, 300), "Anton", "#ffffff")
picture.save("moon.png", "moon.svg", "moon.pdf")
"""


def test_a_picture_is_drawn(job: Job) -> None:
    done = job.python(DRAWING)
    assert (done["exit_code"], done["stderr"]) == (0, "")
    assert done["stdout"] == "LOOK AT: moon.png, moon.svg, moon.pdf\n"
    assert {"moon.png", "moon.svg", "moon.pdf"} <= job.files().keys()
