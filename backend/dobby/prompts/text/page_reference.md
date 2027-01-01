---
name: page_reference
version: 1
purpose: How pages, sheets and pictures are made with Python. The agent opens it as guides/pages.md.
inputs:
---
# Making pages and pictures with Python

You write HTML and an ordinary Python function. `page()` works out every state beforehand and writes one file that needs no internet.
The look comes by itself: light, dark, phone, print. It needs a browser from 2024 or later: for an older one, write
plain HTML without `page()`.

```python
from dobby_page import page

sold = [41, 48, 39, 52, 44, 57, 46, 38, 50, 61]  # from the person's file


def work(order: int, cost: float) -> dict:
    def earned(n: int) -> float:
        return sum(2.40 * min(n, each) - cost * n for each in sold) / len(sold)

    gain = earned(order) - earned(60)
    best = max(range(20, 81), key=earned)
    return {"best": best, "gain": round(gain, 2), "size": abs(round(gain, 2)), "more": gain >= 0}


page(
    "order.html",
    """
<aside><p>Two Saturdays were left out, because the shop was closed.</p></aside>
<main><div class="dobby-beside"><div>
<h1>Order <output name="best"></output> croissants for Saturday</h1>
<p>With <output name="order"></output> you earn
<b>€<output name="size" data-places="2" data-why="The mean of ten Saturdays."></output></b>
<span data-when="more">more</span><span data-when="!more">less</span> than with the 60 of today.
That rests on <span data-c="c1">what you sold</span>.</p></div>
<figure class="dobby-stay" data-chart="across" data-x="order" data-y="gain" data-unit="€"
 data-title="Against 60, €" data-up="Better than 60" data-down="Worse than 60">
<label>Ordered <input type="range" name="order" min="20" max="80" step="1" value="48"></label>
</figure>
<label>One costs you €<output name="cost" data-places="2"></output>
<input type="range" name="cost" min="0.5" max="1.5" step="0.1" value="1.1"></label></div></main>""",
    work=work,
    sources={"c1": {"says": "Sold on ten Saturdays", "who": "sales.csv", "read": "31 December"}},
)
```

Then look at it:

```bash
python -m dobby_check.pages order.html
```

It opens the page at 1440 and 390 wide, tries the values of each field, and prints `MEND: …` for each fault, with the values at which it was seen. `LOOK AT: …` is for you to decide.
Open the pictures that it names, `order-1440.png`, `order-390.png` and the same with `-changed`. A sheet is printed too: `order-print.pdf`, with a picture of each side.
Then register_file, under the name of the promised file with `.html`.

## page(path, body, work=None, records=None, sources=None, lang="en")

- `body` is what stands in `<body>`: `<main>` with the thing itself, beginning with an `<h1>` that says the answer. Before it, if needed, one line in
  `<aside>`. It is never printed or copied.
- `work` gets every field by its name and returns a dict with everything that follows, with the same names each time, and none of them the name of a field. Leave it out if nothing can be changed.
- `records={"rain": rows}` puts data into the page: dicts, lists, tables of pandas.
- `sources` belongs to `<span data-c="c1 c2">words</span>`. Each has `says`, `who`, `read`, and `wrong` if it matters: what would change.
  Its name is the number that cite returned: `c12` for `[^c12]`.

Fields together may have 3,000 combinations.

The few words of the shelf itself follow `lang`, or the check names those to give.

## What stands in it when it opens

**A value that stands there is an answer.**

- What the material settles, you decide, and say why. It is no setting, and the wrong side is not on offer. What was agreed stays: if it cannot, they decide, not you.
- What only the person can know at that moment begins empty, and no result stands there until it is given. If they do it again, it does not
  open on the last case, and one press clears all of that: amounts, ticks, delays.
- What they want to trade against each other, they can set, each by itself. The result stays in sight while they do.
- With everything else, the whole answer is there before anything is pressed, except what they want to find out for themselves.

## What you can write in the HTML

**Fields:** `range` and `number` (with `min max step value`), `checkbox`, `radio`, or a `select`, whose value is text: `int(months)`. Each needs a `<label>` or `aria-label`.

**What only the person can know begins empty:** a `number` without `value`, `radio` with none checked, a `select` whose first option is `<option value="">Choose</option>`.
`work` then gets `None` or `""`, also for a figure beyond `min` and `max`. So does a `number` with a `value` once it is emptied; a `range` never. Give a result all the same, and let only the question stand there:

```python
def work(weight, kind):  # <input type="number" name="weight" min="40" max="200" step="1">
    known = weight is not None and kind != ""
    return {"known": known, "dose": weight * 2 if known else 0}
# <p data-when="known">Give <output name="dose"></output> ml.</p><p data-when="!known">Fill in both.</p>
# <button class="dobby-box" data-show='{"weight": null, "kind": null}'>Next</button>  null: as it was at first
```

| Written | Does |
|---|---|
| `<output name="gap">` | Shows a result or a field. `data-places="2"` for decimals, or it is refused; `data-plain` for years, times and codes |
| `<output name="order" data-step="1" data-unit=" g">` | A field with − and + beside it. The field itself has to be there too |
| `data-why="…"` on an output | How it was worked out. Opens when pressed |
| `data-when="late"`, `"!late"`, `"best=a"` | Stands there only then. Several with spaces: all have to hold |
| `<button class="dobby-line" data-show='{"order": 60}'>` | A sentence that sets the values it speaks of; `null` sets one back |
| `<button class="dobby-box" data-copy="#letter">` | Copies the words of that part. `data-print` prints |

Every sentence, the headline too, has to be true at every value, also where two things are equal: bind it with `data-when` or an output.

The same `<output>` may stand in several places. On a long page, put the result beside each field that changes it.

**Layout:** `<div class="dobby-beside">` holds words, then the thing with `class="dobby-stay"`, then at most one more block. Classes: `dobby-box`, `dobby-line` (buttons), `dobby-blank` (a field
in a sentence), `dobby-n` (a figure in a table), `dobby-scroll` (around a wide table), `dobby-small`, `dobby-words` (a text to send), `dobby-call` (a telephone link),
`dobby-unsure` (a paragraph of doubt), `dobby-noprint`.

**A sheet for paper:** `<main class="dobby-paper">`, A4. `dobby-paper dobby-whole` if its layout matters, such as a board: it has to fit one page. In North America add
`<style>@page{size:letter}</style>`. For labels and the like, `@page{size:A4;margin:0}` and millimetres in your own styles are exact; say that it is printed at 100 %.

**Colours**, written as `var(--text)`: `--text --text-2 --sheet --tint --rule`, for figures
`--a3 --a2 --a1 --mid --b1 --b2 --b3 --one --two --quiet`.
Blue is taken: it marks what you guessed and what the person set.

A page that asks questions which have a right answer keeps them in one block with their key: before you write one, read_file `guides/questions.md`.

## Figures

**A result over one field** is in the example. `data-y` is a number from `work`, above nought on one side and below on the other. It draws the steps of the field.
`data-xunit=" %"` is the unit of the field; `data-plain` if it is a year.

**Places on a map.** Only if you were given the record `streets`: put it into `records` as it is. Places never come from you. `place` is the one that is chosen, and
`work` gives the first. If the page has no field, write `work=lambda: {"place": "oak"}`.

```html
<figure class="dobby-stay" data-map="#places" data-ground="streets" data-from="Your hotel"></figure>
<ol class="dobby-places" id="places" data-pick="place">
<li data-place="oak"><h3>The oak</h3><p>…</p><p class="dobby-unsure" data-note="closed by then" data-when="late">It has closed.</p></li></ol>
```

**How things hang together.** Put `{"things": {"ada": ["Ada", "died 1911"], …}}` into the record `data`. `data-as` is `beside` or `over`. An item with `dobby-unsure` in it is dashed.
`link` is the number of the chosen item, as text: `work=lambda: {"link": "1"}`.

```html
<figure data-links="#links"></figure>
<ol class="dobby-places" id="links" data-pick="link">
<li data-link="ada otto" data-as="beside"><h3>Ada and Otto were married</h3></li>
<li data-link="ada+otto rosa" data-as="over" data-word="mother?"><h3>Rosa</h3><p class="dobby-unsure">The doubt.</p></li></ol>
```

**Any other drawing** is SVG that Python writes into `body`: `<svg viewBox="0 0 360 …" role="img" aria-label="…">`, about 360 wide and as tall as it needs, or
its words are too small on a phone. Colours as above, words as `<text>`, with `class="dobby-halo"` where they stand on lines.

## Pictures

For a poster, a card, a sticker or a short film, write SVG. `dobby_draw` sets the words, saves, and prints what to mend.

```python
from dobby_draw import Box, Picture, animate

p = Picture("a4", "#0e2a3b")  # for a screen: square tall phone wide, or (w, h). None instead of a colour: cut out
  # for paper: a5 a4 a3 a2 letter tabloid, or a4-wide …; the short side is 1000
p.add('<circle cx="500" cy="900" r="300" fill="#f2b46c"/>')  # any SVG, over what is there
p.text("Moon over Bern", Box(80, 60, 840, 200), "Lato:bold", "#ffffff")  # as large as the box allows. edge="#000", align="left" (middle, right), size=90
p.image("photo.jpg", Box(0, 500, 500, 500))  # cut to fill the box. The only way to put a file in
p.save("moon.png", "moon.pdf")  # .png .jpg .webp .svg .pdf
animate(draw, 3, "film.webp")  # draw(t) gives a Picture for t from 0 to 1, and draw(1) is draw(0)
```

`fc-list : family | grep -v Noto | sort -u` lists the fonts, and Noto has every other script. Paper is not checked
for words too small on a phone: if it will also be sent round, look at it 360 wide. An `.svg` brings its fonts along for a browser; for a cutter or a drawing program
turn the letters into shapes: `pdftocairo -svg moon.pdf moon.svg`. Open the picture and look at it; of a film, its `-moments.png`.

## Other things you make

Read them back before you hand them over. Each raises an error that says what to mend.

```python
from dobby_check.drawings import check_drawing  # check_drawing("plan.svg")
from dobby_check.scores import check_score  # check_score(abc_or_musicxml)
from dobby_check.solids import check_solid  # check_solid("part.stl")
from dobby_check.codes import check_code  # check_code("poster.png", "https://…")
```

## When a table of all states is not enough

Things that move, are typed freely or follow the clock need a script of your own. Leave out `work` and write `<script>function calc(now, data) { return {…}; }</script>` into `body`:
it gets the fields (an empty `number` is `null`) and the record `data`, and returns what `work` would. `dobby.on((values) => …)` is called after each change and `dobby.set({order: 5})` changes a value.
`calc` and `on` run only when a field changes: for a clock, read `dobby.values()` and draw again with `setInterval`. Begin on `DOMContentLoaded`.
`inline-libs` without a page lists the libraries at hand. Nothing loads from outside. Storage does not work, but fields stay in the address and come back
after a reload, so clear what belongs to one case or day.

## Checking it

Check the finished file, after your last change. `MEND` says what to mend. `LOOK AT` fails nothing: read it and decide. Then open the pictures, wide, on a phone and each
printed sheet, as the person who gets it:

- Is the thing in sight at once, and can all of it be read? Is anything cut off, empty, or alone on another sheet?
- Read the few words around the main figure aloud. Would a stranger do the right thing?
- Follow a drawing from beginning to end: does each part touch what it moves, does everything fall and point the right way, are the sizes in proportion?

The check cannot tell whether what you say is true. If it still fails after you have mended it twice, hand over the words instead.
